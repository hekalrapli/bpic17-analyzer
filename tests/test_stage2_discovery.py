"""Stage 2 & General-Purpose Filter unit test suite (F08–F12 + Tahap 1 revision)."""

from __future__ import annotations

import os
from enum import Enum

import pytest

from core.discovery import (
    evaluate_model,
    evaluate_soundness,
    parse_soundness_output,
    run_discovery,
    summarize_evaluation_interpretation,
)
from core.engine import AnalysisEngine
from core.exporter import export_batch, export_evaluation_csv
from core.loader import load_xes_file
from core.petri_layout import compute_petri_net_layout
from tests.synthetic_log import write_synthetic_xes

SEPSIS_PATH = r"C:\Data Mining\Sepsis Cases - Event Log_1_all\Sepsis Cases - Event Log.xes.gz"


@pytest.fixture(scope="module")
def synthetic_log(tmp_path_factory: pytest.TempPathFactory):
    tmp_dir = tmp_path_factory.mktemp("stage2_xes")
    path = os.path.join(str(tmp_dir), "synthetic_edge_cases.xes")
    write_synthetic_xes(path)
    return load_xes_file(path)


def test_generic_filters_without_hardcoded_bpic17(synthetic_log) -> None:
    """Revised Tahap 1: generic filters run dynamically on any loaded log & appear only when applied."""
    eng = AnalysisEngine()
    eng.set_log(synthetic_log)
    assert eng.results == {}  # Starts empty until user applies filters!

    r_contains = eng.run_filter("contains", {"activity": "O_Accepted"})
    assert r_contains.metrics["case_count"] == 4

    r_end = eng.run_filter("endpoint_end", {"activity": "O_Cancelled"})
    assert r_end.metrics["case_count"] == 2

    r_start = eng.run_filter("endpoint_start", {"activity": "A_Create Application"})
    assert r_start.metrics["case_count"] == 10

    r_rework = eng.run_filter(
        "rework",
        {"activity": "W_Assess Potential Fraud", "lifecycle": "complete", "min_occurrences": 2},
    )
    assert r_rework.metrics["case_count"] == 3

    r_rework_any = eng.run_filter(
        "rework",
        {"activity": "W_Assess Potential Fraud", "lifecycle": "semua", "min_occurrences": 2},
    )
    assert r_rework_any.metrics["case_count"] == 4  # includes Case_04 (scheduled twice)

    r_same = eng.run_filter(
        "same_resource",
        {"activity": "W_Assess Potential Fraud", "lifecycle": "complete", "min_occurrences": 2},
    )
    assert r_same.metrics["case_count"] == 1

    r_ef = eng.run_filter(
        "eventually_follows",
        {"first_activity": "O_Cancelled", "second_activity": "O_Accepted"},
    )
    assert r_ef.metrics["case_count"] == 1
    assert pytest.approx(r_ef.metrics["percentage"], abs=1e-6) == 10.0

    # All 7 applied filters exist dynamically in eng.results
    assert len(eng.results) == 7


def test_soundness_tuple_parsing_never_reads_tuple_as_true() -> None:
    """Section 5 technical note: (False, {...}) must parse as False, not truthy tuple."""

    class _FakeEnum(Enum):
        DIAG = "diagnostic_messages"

    is_s, msgs = parse_soundness_output((False, {_FakeEnum.DIAG: ["Petri Net is not a workflow net."]}))
    assert is_s is False
    assert "Petri Net is not a workflow net." in msgs

    is_s2, msgs2 = parse_soundness_output((True, {"diagnostic_messages": ["All tasks are live."]}))
    assert is_s2 is True
    assert "All tasks are live." in msgs2


def test_discovery_and_evaluation_alpha_and_inductive_on_synthetic(synthetic_log, tmp_path) -> None:
    """F09–F12: Alpha Miner & Inductive Miner discovery, soundness, 4 metrics, layout, & CSV export."""
    disc_alpha = run_discovery(synthetic_log, "alpha")
    assert disc_alpha.algorithm_key == "alpha"
    assert disc_alpha.evaluated_cases == 10
    assert disc_alpha.place_count > 0
    assert disc_alpha.transition_count > 0
    assert disc_alpha.discovery_seconds >= 0.0

    ev_alpha = evaluate_model(
        synthetic_log, disc_alpha, soundness_timeout=20.0, use_soundness_subprocess=True
    )
    assert ev_alpha.soundness.status == "Not Sound"
    assert ev_alpha.soundness.is_sound is False
    assert ev_alpha.fitness.status == "OK" and 0.0 <= (ev_alpha.fitness.value or -1) <= 1.0
    assert ev_alpha.precision.status == "OK" and 0.0 <= (ev_alpha.precision.value or -1) <= 1.0
    assert ev_alpha.generalization.status == "OK" and 0.0 <= (ev_alpha.generalization.value or -1) <= 1.0
    assert ev_alpha.simplicity.status == "OK" and 0.0 <= (ev_alpha.simplicity.value or -1) <= 1.0

    disc_im = run_discovery(synthetic_log, "inductive", noise_threshold=0.0)
    assert disc_im.algorithm_key == "inductive"
    assert disc_im.parameters["noise_threshold"] == 0.0
    ev_im = evaluate_model(
        synthetic_log, disc_im, soundness_timeout=20.0, use_soundness_subprocess=True
    )
    assert ev_im.soundness.status == "Sound"
    assert ev_im.soundness.is_sound is True
    assert pytest.approx(ev_im.fitness.value, abs=1e-6) == 1.0
    assert ev_im.precision.status == "OK"
    assert ev_im.generalization.status == "OK"
    assert ev_im.simplicity.status == "OK"

    # Interpretation text is populated cleanly
    summary_text = summarize_evaluation_interpretation(ev_im)
    assert "Sound" in summary_text and "Fitness" in summary_text

    # Layout contains initial & final marking places
    layout = compute_petri_net_layout(disc_im.net, disc_im.initial_marking, disc_im.final_marking)
    assert any(n.is_initial for n in layout.nodes.values())
    assert any(n.is_final for n in layout.nodes.values())
    assert len(layout.edges) == disc_im.arc_count

    # Evaluation CSV export works cleanly
    csv_path = os.path.join(str(tmp_path), "evaluasi_inductive.csv")
    export_evaluation_csv(csv_path, synthetic_log, disc_im, ev_im)
    with open(csv_path, encoding="utf-8-sig") as f:
        content = f.read()
    assert "Inductive Miner" in content
    assert "Sound" in content
    assert "Fitness" in content

    # Batch export includes both generic filter results and discovery evaluation
    eng = AnalysisEngine()
    eng.set_log(synthetic_log)
    eng.run_filter("contains", {"activity": "O_Accepted"})
    eng.set_discovery(disc_im)
    eng.set_evaluation(ev_im)
    batch_files = export_batch(
        output_dir=str(tmp_path / "batch"),
        log=synthetic_log,
        results=eng.results,
        export_summary=True,
        export_cases=True,
        export_evidence=False,
        discovery=disc_im,
        evaluation=ev_im,
        export_discovery=True,
    )
    assert any(os.path.basename(p) == "evaluasi_inductive.csv" for p in batch_files)
    assert any(os.path.basename(p) == "jawaban_ringkas.csv" for p in batch_files)


def test_metric_failure_reports_na_never_zero(synthetic_log, monkeypatch) -> None:
    """Section 5: Failed metric computation must display N/A + error reason, NEVER 0."""
    import pm4py

    disc = run_discovery(synthetic_log, "alpha")

    def _boom(*_args, **_kwargs):
        raise RuntimeError("Simulated PM4Py precision error")

    monkeypatch.setattr(pm4py, "precision_token_based_replay", _boom)
    ev = evaluate_model(
        synthetic_log, disc, soundness_timeout=15.0, use_soundness_subprocess=False
    )
    assert ev.precision.status == "N/A"
    assert ev.precision.value is None
    assert ev.precision.display == "N/A"
    assert "Simulated PM4Py precision error" in ev.precision.error
    # Other metrics still succeed independently
    assert ev.fitness.status == "OK"
    assert ev.simplicity.status == "OK"


@pytest.mark.skipif(not os.path.isfile(SEPSIS_PATH), reason="Sepsis Cases XES not present on disk")
def test_sepsis_real_dataset_filters_and_discovery() -> None:
    """End-to-end verification on real Sepsis Cases Event Log (Exercise 11.10)."""
    log = load_xes_file(SEPSIS_PATH)
    assert log.total_cases == 1050
    assert log.total_events == 15214
    assert len(log.get_unique_activities()) == 16

    # General-purpose filters work dynamically on Sepsis activities
    eng = AnalysisEngine()
    eng.set_log(log)
    r_ic = eng.run_filter("contains", {"activity": "Admission IC"})
    assert r_ic.metrics["case_count"] > 0
    r_rel = eng.run_filter("endpoint_end", {"activity": "Release A"})
    assert r_rel.metrics["case_count"] > 0
    r_ef = eng.run_filter(
        "eventually_follows",
        {"first_activity": "ER Sepsis Triage", "second_activity": "IV Antibiotics"},
    )
    assert r_ef.metrics["case_count"] > 0

    # Alpha Miner baseline on full Sepsis log
    disc_a = run_discovery(log, "alpha")
    assert disc_a.evaluated_cases == 1050
    assert disc_a.place_count == 6
    assert disc_a.transition_count == 16
    ev_a = evaluate_model(log, disc_a, soundness_timeout=20.0, use_soundness_subprocess=True)
    assert ev_a.soundness.status == "Not Sound"
    assert pytest.approx(ev_a.fitness.value, abs=1e-3) == 0.2659
    assert pytest.approx(ev_a.precision.value, abs=1e-3) == 0.4426
    assert pytest.approx(ev_a.generalization.value, abs=1e-3) == 0.9132
    assert pytest.approx(ev_a.simplicity.value, abs=1e-3) == 0.4783

    # Inductive Miner baseline (noise_threshold=0.0) on full Sepsis log
    disc_im = run_discovery(log, "inductive", noise_threshold=0.0)
    assert disc_im.evaluated_cases == 1050
    assert disc_im.place_count == 39
    assert disc_im.transition_count == 50
    # Verify subset protocol consistency (identical case count for both algorithms)
    disc_sub_a = run_discovery(log, "alpha", max_cases=100)
    disc_sub_i = run_discovery(log, "inductive", noise_threshold=0.0, max_cases=100)
    assert disc_sub_a.evaluated_cases == disc_sub_i.evaluated_cases == 100
    assert disc_sub_a.evaluated_events == disc_sub_i.evaluated_events
