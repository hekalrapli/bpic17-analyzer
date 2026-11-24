"""Pytest unit test suite covering all Section 8 edge cases, XES round-trip, and reproducibility."""

from __future__ import annotations

import os
import tempfile

import pandas as pd
import pytest

from core.engine import AnalysisEngine
from core.exporter import export_batch
from core.loader import EventLogLoadError, load_xes_file, prepare_log_data
from tests.synthetic_log import build_synthetic_dataframe, write_synthetic_xes


@pytest.fixture(scope="module")
def synthetic_xes_path(tmp_path_factory: pytest.TempPathFactory) -> str:
    tmp_dir = tmp_path_factory.mktemp("xes")
    path = os.path.join(str(tmp_dir), "synthetic_edge_cases.xes")
    return write_synthetic_xes(path)


@pytest.fixture(scope="module")
def engine_from_xes(synthetic_xes_path: str) -> AnalysisEngine:
    log = load_xes_file(synthetic_xes_path)
    eng = AnalysisEngine()
    eng.set_log(log)
    eng.run_all()
    return eng


def test_loader_validation_and_overview(engine_from_xes: AnalysisEngine) -> None:
    log = engine_from_xes.log
    assert log is not None
    assert log.validation.is_valid
    assert log.validation.has_lifecycle
    assert log.validation.has_resource
    assert log.total_cases == 10
    assert engine_from_xes.overview is not None
    assert engine_from_xes.overview.total_cases == 10
    # Mean duration across [10, 8, 12, 6, 14, 20, 16, 18, 4, 2] = 110 / 10 = 11.0 days
    assert pytest.approx(engine_from_xes.overview.mean_duration_days, abs=1e-6) == 11.0


def test_11_7_a_total_cases(engine_from_xes: AnalysisEngine) -> None:
    res = engine_from_xes.results["11.7 A"]
    assert res.metrics["case_count"] == 10
    assert res.denominator == 10


def test_11_7_b_mean_cycle_time(engine_from_xes: AnalysisEngine) -> None:
    res = engine_from_xes.results["11.7 B"]
    assert pytest.approx(res.metrics["mean_cycle_time_days"], abs=1e-6) == 11.0


def test_11_7_c_successful_counts_double_accepted_once_and_non_exclusive(
    engine_from_xes: AnalysisEngine,
) -> None:
    """Edge cases 1 & 3: double O_Accepted counted once; O_Refused + O_Accepted allowed."""
    res = engine_from_xes.results["11.7 C"]
    ids = set(res.cases_df["Case ID"].tolist())
    assert ids == {
        "Case_01_DoubleAccepted",
        "Case_03_RefusedAndAccepted",
        "Case_07_CancelEventuallyAccept",
        "Case_08_AcceptBeforeCancelEnd",
    }
    assert res.metrics["case_count"] == 4
    # Mean duration of [10, 12, 16, 18] = 56 / 4 = 14.0 days (intact traces!)
    assert pytest.approx(res.metrics["mean_cycle_time_days"], abs=1e-6) == 14.0
    # Case_01 has 2 O_Accepted events -> both highlighted, but counted as 1 case
    assert len(res.trigger_indices["Case_01_DoubleAccepted"]) == 2


def test_11_7_d_unsuccessful_non_exclusive(engine_from_xes: AnalysisEngine) -> None:
    """Edge case 3: Case_03 passes BOTH C and D."""
    res = engine_from_xes.results["11.7 D"]
    ids = set(res.cases_df["Case ID"].tolist())
    assert ids == {"Case_03_RefusedAndAccepted"}
    assert res.metrics["case_count"] == 1
    assert pytest.approx(res.metrics["mean_cycle_time_days"], abs=1e-6) == 12.0


def test_11_7_e_canceled_endpoint_only(engine_from_xes: AnalysisEngine) -> None:
    """Edge case 2: O_Cancelled in middle does NOT count; only LAST event counts."""
    res = engine_from_xes.results["11.7 E"]
    ids = set(res.cases_df["Case ID"].tolist())
    assert ids == {"Case_08_AcceptBeforeCancelEnd", "Case_10_PureCanceledEnd"}
    assert "Case_02_CancelMiddle" not in ids
    assert "Case_07_CancelEventuallyAccept" not in ids
    assert res.metrics["case_count"] == 2
    # Mean duration of [18, 2] = 10.0 days
    assert pytest.approx(res.metrics["mean_cycle_time_days"], abs=1e-6) == 10.0


def test_11_15_repeated_complete_only(engine_from_xes: AnalysisEngine) -> None:
    """Edge cases 4, 5, 6: schedule twice + complete once fails; 2 complete passes."""
    res = engine_from_xes.results["11.15"]
    ids = set(res.cases_df["Case ID"].tolist())
    assert ids == {
        "Case_05_FraudTwiceDiffResource",
        "Case_06_FraudTwiceSameResource",
        "Case_09_FraudTwiceEmptyResource",
    }
    assert "Case_04_FraudScheduledTwiceCompleteOnce" not in ids
    assert res.metrics["case_count"] == 3


def test_11_18_same_resource_excludes_different_and_empty(
    engine_from_xes: AnalysisEngine,
) -> None:
    """Edge cases 5, 6, and empty-resource: only identical non-empty resource passes."""
    res = engine_from_xes.results["11.18"]
    ids = set(res.cases_df["Case ID"].tolist())
    assert ids == {"Case_06_FraudTwiceSameResource"}
    assert "Case_05_FraudTwiceDiffResource" not in ids
    assert "Case_09_FraudTwiceEmptyResource" not in ids
    assert res.metrics["case_count"] == 1


def test_11_22_eventually_follows_non_adjacent_and_order_strict(
    engine_from_xes: AnalysisEngine,
) -> None:
    """Edge cases 7 & 8: non-adjacent Cancel->Accept passes; Accept->Cancel fails."""
    res = engine_from_xes.results["11.22"]
    ids = set(res.cases_df["Case ID"].tolist())
    assert ids == {"Case_07_CancelEventuallyAccept"}
    assert "Case_08_AcceptBeforeCancelEnd" not in ids
    assert res.metrics["case_count"] == 1
    assert res.denominator == 10
    assert pytest.approx(res.metrics["percentage"], abs=1e-6) == 10.0


def test_reproducibility_reload(synthetic_xes_path: str, engine_from_xes: AnalysisEngine) -> None:
    """Criterion 3: Reloading the same XES produces bit-for-bit identical metrics."""
    log2 = load_xes_file(synthetic_xes_path)
    eng2 = AnalysisEngine()
    eng2.set_log(log2)
    eng2.run_all()
    for code, r1 in engine_from_xes.results.items():
        r2 = eng2.results[code]
        assert r1.primary_value_display == r2.primary_value_display
        assert r1.metrics["case_count"] == r2.metrics["case_count"]


def test_csv_export(engine_from_xes: AnalysisEngine, tmp_path) -> None:
    """F07: Exporting summary, cases, and evidence produces readable CSV files with metadata."""
    files = export_batch(
        output_dir=str(tmp_path),
        log=engine_from_xes.log,
        results=engine_from_xes.results,
        export_summary=True,
        export_cases=True,
        export_evidence=True,
    )
    assert len(files) >= 9
    summary_path = os.path.join(str(tmp_path), "jawaban_ringkas.csv")
    assert os.path.isfile(summary_path)
    with open(summary_path, encoding="utf-8-sig") as f:
        text = f.read()
    assert "# File Log" in text
    assert "11.7 C" in text
    assert "11.22" in text


def test_invalid_xes_raises_clear_error(tmp_path) -> None:
    """F01: Corrupt or missing attributes raise EventLogLoadError clearly."""
    bad = tmp_path / "broken.xes"
    bad.write_text("not xml at all", encoding="utf-8")
    with pytest.raises(EventLogLoadError):
        load_xes_file(str(bad))

    bad_df = pd.DataFrame({"concept:name": ["A"], "time:timestamp": ["2026-01-01"]})
    with pytest.raises(EventLogLoadError, match="case:concept:name"):
        prepare_log_data(bad_df, "dummy.xes", 0.0)
