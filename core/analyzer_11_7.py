"""F03: Exercise 11.7 (A-E) analysis using PM4Py case-level filters."""

from __future__ import annotations

import time
from typing import Any

import numpy as np
import pandas as pd
import pm4py

from core.models import AnalysisResult, EventLogData, format_float_id, format_int_id

DEFAULT_ACCEPTED = "O_Accepted"
DEFAULT_REFUSED = "O_Refused"
DEFAULT_CANCELLED = "O_Cancelled"


def resolve_activity_name(df: pd.DataFrame, target: str) -> str:
    """Resolve target activity name exactly, or fall back to case-insensitive match in log."""
    if df.empty or not target:
        return target
    uniques = df["concept:name"].unique().tolist()
    if target in uniques:
        return target
    low = target.strip().lower()
    for name in uniques:
        if str(name).strip().lower() == low:
            return str(name)
    return target


def _format_case_table_all(log: EventLogData) -> pd.DataFrame:
    cd = log.case_durations_df
    return pd.DataFrame(
        {
            "Case ID": cd["case_id"],
            "Event": cd["event_count"].astype(int),
            "Durasi (hari)": cd["duration_days"].round(2),
        }
    )


def analyze_11_7_a(log: EventLogData) -> AnalysisResult:
    """11.7 A: Total unique cases in the event log."""
    t0 = time.perf_counter()
    total = int(log.total_cases)
    cases_df = _format_case_table_all(log)
    elapsed = time.perf_counter() - t0

    return AnalysisResult(
        code="11.7 A",
        group="Exercise 11.7",
        short_label="Jumlah case",
        title="11.7 A — Jumlah keseluruhan case",
        question_text="Jumlah case unik pada log.",
        primary_value_display=format_int_id(total),
        primary_unit="case",
        secondary_display=f"Total {format_int_id(log.total_events)} event",
        metrics={
            "case_count": total,
            "event_count": int(log.total_events),
            "denominator": total,
        },
        rule_description="Hitung case:concept:name unik (1 case dihitung 1×).",
        denominator=total,
        parameters={},
        is_exploration=False,
        cases_df=cases_df,
        trigger_indices={},
        evidence_df=pd.DataFrame(columns=["Case ID", "Event", "Durasi (hari)"]),
        elapsed_seconds=elapsed,
    )


def analyze_11_7_b(log: EventLogData) -> AnalysisResult:
    """11.7 B: Mean cycle time of all cases (days)."""
    t0 = time.perf_counter()
    total = int(log.total_cases)

    try:
        durations_sec = pm4py.get_all_case_durations(log.df)
    except Exception:
        durations_sec = log.case_durations_df["duration_seconds"].tolist()

    if len(durations_sec) > 0:
        arr = np.asarray(durations_sec, dtype=np.float64)
        mean_days = float(np.mean(arr)) / 86400.0
        median_days = float(np.median(arr)) / 86400.0
        mean_hours = float(np.mean(arr)) / 3600.0
    else:
        mean_days = median_days = mean_hours = 0.0

    cases_df = _format_case_table_all(log)
    elapsed = time.perf_counter() - t0

    return AnalysisResult(
        code="11.7 B",
        group="Exercise 11.7",
        short_label="Rata-rata cycle time",
        title="11.7 B — Rata-rata cycle time seluruh case",
        question_text="Rata-rata cycle time seluruh case.",
        primary_value_display=format_float_id(mean_days, 1),
        primary_unit="hari",
        secondary_display=(
            f"{format_float_id(mean_days, 2)} hari · {format_float_id(mean_hours, 1)} jam · "
            f"median {format_float_id(median_days, 1)} hari"
        ),
        metrics={
            "case_count": total,
            "mean_cycle_time_days": mean_days,
            "median_cycle_time_days": median_days,
            "mean_cycle_time_hours": mean_hours,
            "denominator": total,
        },
        rule_description=(
            "Durasi = timestamp terakhir − pertama pada trace utuh "
            "(PM4Py get_all_case_durations), mean dalam hari."
        ),
        denominator=total,
        parameters={},
        is_exploration=False,
        cases_df=cases_df,
        trigger_indices={},
        evidence_df=pd.DataFrame(columns=["Case ID", "Event", "Durasi (hari)"]),
        elapsed_seconds=elapsed,
    )


def _analyze_contains(
    log: EventLogData,
    code: str,
    short_label: str,
    title: str,
    question_text: str,
    default_activity: str,
    activity: str | None = None,
    extra_rule_note: str = "",
) -> AnalysisResult:
    """Case-level CONTAINS filter using PM4Py (keeps intact trace for accurate cycle time)."""
    t0 = time.perf_counter()
    target_input = activity if activity else default_activity
    resolved = resolve_activity_name(log.df, target_input)
    is_exploration = target_input.strip().lower() != default_activity.lower()

    # PM4Py case-level filter: keeps ALL events of matching cases so cycle time is preserved
    filtered_df = pm4py.filter_event_attribute_values(
        log.df,
        attribute_key="concept:name",
        values=[resolved],
        level="case",
        retain=True,
    )

    matched_ids = set(filtered_df["case:concept:name"].unique().tolist())
    cd_sub = log.case_durations_df[log.case_durations_df["case_id"].isin(matched_ids)].copy()
    case_count = len(cd_sub)

    if case_count > 0:
        # Cross-verified with PM4Py on intact filtered_df
        try:
            durs = pm4py.get_all_case_durations(filtered_df)
            mean_days = float(np.mean(durs)) / 86400.0
            median_days = float(np.median(durs)) / 86400.0
        except Exception:
            mean_days = float(cd_sub["duration_days"].mean())
            median_days = float(cd_sub["duration_days"].median())
    else:
        mean_days = median_days = 0.0

    # Trigger events & counts per case
    trig_mask = filtered_df["concept:name"] == resolved
    trig_df = filtered_df.loc[trig_mask]
    trig_counts = trig_df.groupby("case:concept:name", sort=False).size().to_dict()

    trigger_indices: dict[str, set[int]] = {}
    if not trig_df.empty:
        for cid, grp in trig_df.groupby("case:concept:name", sort=False):
            trigger_indices[str(cid)] = set(grp["_pos_in_case"].astype(int).tolist())

    count_col = f"Jumlah {resolved}"
    cases_df = pd.DataFrame(
        {
            "Case ID": cd_sub["case_id"].tolist(),
            "Event": cd_sub["event_count"].astype(int).tolist(),
            "Durasi (hari)": cd_sub["duration_days"].round(2).tolist(),
            count_col: [int(trig_counts.get(cid, 0)) for cid in cd_sub["case_id"]],
        }
    )

    ev_cols = ["case:concept:name", "_pos_in_case", "time:timestamp", "concept:name"]
    if log.validation.has_lifecycle:
        ev_cols.append("lifecycle:transition")
    if log.validation.has_resource:
        ev_cols.append("org:resource")
    evidence_df = trig_df[ev_cols].copy()
    rename_map = {
        "case:concept:name": "Case ID",
        "_pos_in_case": "Posisi",
        "time:timestamp": "Timestamp",
        "concept:name": "Aktivitas",
        "lifecycle:transition": "Lifecycle",
        "org:resource": "Resource",
    }
    evidence_df = evidence_df.rename(columns=rename_map)
    if "Posisi" in evidence_df.columns:
        evidence_df["Posisi"] = evidence_df["Posisi"].astype(int) + 1

    pct = (case_count / log.total_cases * 100.0) if log.total_cases > 0 else 0.0
    elapsed = time.perf_counter() - t0

    rule_desc = (
        f"Contains (PM4Py level='case'): ≥1 '{resolved}'. "
        f"Durasi dari trace utuh."
    )
    if extra_rule_note:
        rule_desc += " " + extra_rule_note

    return AnalysisResult(
        code=code,
        group="Exercise 11.7",
        short_label=short_label,
        title=title,
        question_text=question_text,
        primary_value_display=format_int_id(case_count),
        primary_unit="case",
        secondary_display=(
            f"rata-rata {format_float_id(mean_days, 1)} hari "
            f"({format_float_id(mean_days, 2)} hari · {format_float_id(pct, 2)}% dari total)"
        ),
        metrics={
            "case_count": case_count,
            "mean_cycle_time_days": mean_days,
            "median_cycle_time_days": median_days,
            "percentage": pct,
            "denominator": int(log.total_cases),
            "activity": resolved,
        },
        rule_description=rule_desc,
        denominator=int(log.total_cases),
        parameters={"activity": resolved},
        is_exploration=is_exploration,
        cases_df=cases_df,
        trigger_indices=trigger_indices,
        evidence_df=evidence_df,
        elapsed_seconds=elapsed,
    )


def analyze_11_7_c(log: EventLogData, activity: str | None = None) -> AnalysisResult:
    """11.7 C: Successful cases (contains >= 1 O_Accepted) and mean cycle time."""
    return _analyze_contains(
        log=log,
        code="11.7 C",
        short_label="Successful",
        title="11.7 C — Successful cases (O_Accepted)",
        question_text="Case memuat ≥1 O_Accepted beserta rata-rata cycle time.",
        default_activity=DEFAULT_ACCEPTED,
        activity=activity,
        extra_rule_note="Tidak eksklusif terhadap O_Refused.",
    )


def analyze_11_7_d(log: EventLogData, activity: str | None = None) -> AnalysisResult:
    """11.7 D: Unsuccessful cases (contains >= 1 O_Refused) and mean cycle time."""
    return _analyze_contains(
        log=log,
        code="11.7 D",
        short_label="Unsuccessful",
        title="11.7 D — Unsuccessful cases (O_Refused)",
        question_text="Case memuat ≥1 O_Refused beserta rata-rata cycle time.",
        default_activity=DEFAULT_REFUSED,
        activity=activity,
        extra_rule_note="Tidak eksklusif terhadap O_Accepted.",
    )


def analyze_11_7_e(log: EventLogData, activity: str | None = None) -> AnalysisResult:
    """11.7 E: Canceled cases (LAST event in trace is O_Cancelled) and mean cycle time."""
    t0 = time.perf_counter()
    target_input = activity if activity else DEFAULT_CANCELLED
    resolved = resolve_activity_name(log.df, target_input)
    is_exploration = target_input.strip().lower() != DEFAULT_CANCELLED.lower()

    # PM4Py endpoint filter on stably-sorted DataFrame
    filtered_df = pm4py.filter_end_activities(log.df, [resolved], retain=True)
    matched_ids = set(filtered_df["case:concept:name"].unique().tolist())

    # Verify strictly against deterministic last_activity in case_durations_df
    cd_sub = log.case_durations_df[
        (log.case_durations_df["case_id"].isin(matched_ids))
        & (log.case_durations_df["last_activity"] == resolved)
    ].copy()
    case_count = len(cd_sub)

    if case_count > 0:
        mean_days = float(cd_sub["duration_days"].mean())
        median_days = float(cd_sub["duration_days"].median())
    else:
        mean_days = median_days = 0.0

    trigger_indices: dict[str, set[int]] = {
        str(cid): {int(ev_cnt) - 1}
        for cid, ev_cnt in zip(cd_sub["case_id"], cd_sub["event_count"])
    }

    cases_df = pd.DataFrame(
        {
            "Case ID": cd_sub["case_id"].tolist(),
            "Event": cd_sub["event_count"].astype(int).tolist(),
            "Durasi (hari)": cd_sub["duration_days"].round(2).tolist(),
            "Event Terakhir": cd_sub["last_activity"].tolist(),
        }
    )

    # Extract last-event evidence rows
    last_row_indices = [log.case_slices[cid][1] - 1 for cid in cd_sub["case_id"]]
    ev_cols = ["case:concept:name", "_pos_in_case", "time:timestamp", "concept:name"]
    if log.validation.has_lifecycle:
        ev_cols.append("lifecycle:transition")
    if log.validation.has_resource:
        ev_cols.append("org:resource")
    evidence_df = log.df.iloc[last_row_indices][ev_cols].copy()
    evidence_df = evidence_df.rename(
        columns={
            "case:concept:name": "Case ID",
            "_pos_in_case": "Posisi",
            "time:timestamp": "Timestamp",
            "concept:name": "Aktivitas",
            "lifecycle:transition": "Lifecycle",
            "org:resource": "Resource",
        }
    )
    if "Posisi" in evidence_df.columns:
        evidence_df["Posisi"] = evidence_df["Posisi"].astype(int) + 1

    pct = (case_count / log.total_cases * 100.0) if log.total_cases > 0 else 0.0
    elapsed = time.perf_counter() - t0

    return AnalysisResult(
        code="11.7 E",
        group="Exercise 11.7",
        short_label="Canceled",
        title="11.7 E — Canceled cases (event terakhir O_Cancelled)",
        question_text="Case dengan event terakhir O_Cancelled beserta rata-rata cycle time.",
        primary_value_display=format_int_id(case_count),
        primary_unit="case",
        secondary_display=(
            f"rata-rata {format_float_id(mean_days, 1)} hari "
            f"({format_float_id(mean_days, 2)} hari · {format_float_id(pct, 2)}%)"
        ),
        metrics={
            "case_count": case_count,
            "mean_cycle_time_days": mean_days,
            "median_cycle_time_days": median_days,
            "percentage": pct,
            "denominator": int(log.total_cases),
            "activity": resolved,
        },
        rule_description=(
            f"Endpoint (PM4Py filter_end_activities): event terakhir trace = '{resolved}'. "
            f"Kemunculan di tengah trace tidak dihitung."
        ),
        denominator=int(log.total_cases),
        parameters={"activity": resolved},
        is_exploration=is_exploration,
        cases_df=cases_df,
        trigger_indices=trigger_indices,
        evidence_df=evidence_df,
        elapsed_seconds=elapsed,
    )
