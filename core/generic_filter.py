"""General-purpose event log filter engine (reusable on any XES event log: BPIC17, Sepsis, etc.).

Implements dynamic case-level filters without hard-coded activity names:
  - overview_count: unique case count
  - overview_cycle_time: mean/median cycle time across intact traces
  - contains: cases containing >= 1 occurrence of a selected activity (PM4Py case-level)
  - endpoint_end: cases whose LAST trace event equals a selected activity (PM4Py end filter)
  - endpoint_start: cases whose FIRST trace event equals a selected activity (PM4Py start filter)
  - rework: cases where a selected activity occurs >= N times (optionally filtered by lifecycle)
  - same_resource: cases where a selected activity occurs >= N times by the SAME non-empty resource
  - eventually_follows: cases where activity A occurs before activity B (position i < j, PM4Py)
"""

from __future__ import annotations

import time
from typing import Any

import numpy as np
import pandas as pd
import pm4py

from core.analyzer_11_7 import (
    _analyze_contains,
    analyze_11_7_a,
    analyze_11_7_b,
    analyze_11_7_e,
    resolve_activity_name,
)
from core.analyzer_11_15_18 import analyze_11_15, analyze_11_18
from core.analyzer_11_22 import analyze_11_22
from core.loader import _is_empty_resource
from core.models import AnalysisResult, EventLogData, format_float_id, format_int_id

FILTER_TYPES: list[tuple[str, str]] = [
    ("contains", "Contains (ada aktivitas)"),
    ("endpoint_end", "Endpoint Akhir (event terakhir)"),
    ("endpoint_start", "Endpoint Awal (event pertama)"),
    ("rework", "Pengulangan Aktivitas (≥ N×)"),
    ("same_resource", "Resource Sama (≥ N×)"),
    ("eventually_follows", "Urutan Aktivitas (A → B)"),
    ("overview_count", "Statistik: Jumlah Case"),
    ("overview_cycle_time", "Statistik: Cycle Time"),
]

# Mapping of Tahap 1 BPIC17 exercise presets onto the exact same generic filter model
BPIC17_PRESETS: list[dict[str, Any]] = [
    {
        "code": "11.7 A",
        "label": "11.7 A — Jumlah keseluruhan case",
        "filter_type": "overview_count",
        "params": {},
    },
    {
        "code": "11.7 B",
        "label": "11.7 B — Rata-rata cycle time seluruh case",
        "filter_type": "overview_cycle_time",
        "params": {},
    },
    {
        "code": "11.7 C",
        "label": "11.7 C — Successful (contains O_Accepted)",
        "filter_type": "contains",
        "params": {"activity": "O_Accepted"},
    },
    {
        "code": "11.7 D",
        "label": "11.7 D — Unsuccessful (contains O_Refused)",
        "filter_type": "contains",
        "params": {"activity": "O_Refused"},
    },
    {
        "code": "11.7 E",
        "label": "11.7 E — Canceled (event terakhir O_Cancelled)",
        "filter_type": "endpoint_end",
        "params": {"activity": "O_Cancelled"},
    },
    {
        "code": "11.15",
        "label": "11.15 — W_Assess potential fraud complete ≥ 2×",
        "filter_type": "rework",
        "params": {
            "activity": "W_Assess potential fraud",
            "lifecycle": "complete",
            "min_occurrences": 2,
        },
    },
    {
        "code": "11.18",
        "label": "11.18 — W_Assess potential fraud complete ≥ 2× resource sama",
        "filter_type": "same_resource",
        "params": {
            "activity": "W_Assess potential fraud",
            "lifecycle": "complete",
            "min_occurrences": 2,
        },
    },
    {
        "code": "11.22",
        "label": "11.22 — Urutan O_Cancelled → O_Accepted",
        "filter_type": "eventually_follows",
        "params": {
            "first_activity": "O_Cancelled",
            "second_activity": "O_Accepted",
        },
    },
]


def _analyze_endpoint_start(log: EventLogData, activity: str, code: str) -> AnalysisResult:
    """Case-level start endpoint filter using PM4Py (first event in trace == activity)."""
    t0 = time.perf_counter()
    resolved = resolve_activity_name(log.df, activity)
    filtered_df = pm4py.filter_start_activities(log.df, [resolved], retain=True)
    matched_ids = set(filtered_df["case:concept:name"].unique().tolist())

    # Deterministic first activity per case from case_slices
    first_indices = [log.case_slices[cid][0] for cid in log.case_durations_df["case_id"]]
    first_acts = log.df["concept:name"].iloc[first_indices].to_numpy()
    mask = log.case_durations_df["case_id"].isin(matched_ids).to_numpy() & (first_acts == resolved)
    cd_sub = log.case_durations_df.loc[mask].copy()
    case_count = len(cd_sub)

    if case_count > 0:
        mean_days = float(cd_sub["duration_days"].mean())
        median_days = float(cd_sub["duration_days"].median())
    else:
        mean_days = median_days = 0.0

    trigger_indices: dict[str, set[int]] = {str(cid): {0} for cid in cd_sub["case_id"]}
    cases_df = pd.DataFrame(
        {
            "Case ID": cd_sub["case_id"].tolist(),
            "Event": cd_sub["event_count"].astype(int).tolist(),
            "Durasi (hari)": cd_sub["duration_days"].round(2).tolist(),
            "Event Pertama": [resolved] * case_count,
        }
    )

    first_row_indices = [log.case_slices[cid][0] for cid in cd_sub["case_id"]]
    ev_cols = ["case:concept:name", "_pos_in_case", "time:timestamp", "concept:name"]
    if log.validation.has_lifecycle:
        ev_cols.append("lifecycle:transition")
    if log.validation.has_resource:
        ev_cols.append("org:resource")
    evidence_df = log.df.iloc[first_row_indices][ev_cols].copy().rename(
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
        code=code,
        group="Filter Umum",
        short_label=f"Awal: {resolved}",
        title=f"Endpoint Awal — {resolved}",
        question_text=f"Case dengan event pertama '{resolved}' beserta rata-rata cycle time.",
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
            f"Endpoint awal (PM4Py filter_start_activities): event pertama trace = '{resolved}'."
        ),
        denominator=int(log.total_cases),
        parameters={"activity": resolved},
        is_exploration=False,
        cases_df=cases_df,
        trigger_indices=trigger_indices,
        evidence_df=evidence_df,
        elapsed_seconds=elapsed,
        filter_type="endpoint_start",
    )


def _analyze_rework_any_lifecycle(
    log: EventLogData,
    activity: str,
    min_occurrences: int,
    code: str,
) -> AnalysisResult:
    """Count cases where activity occurs >= N times regardless of lifecycle attribute."""
    t0 = time.perf_counter()
    resolved = resolve_activity_name(log.df, activity)
    min_occ = max(1, int(min_occurrences))

    cand_df = pm4py.filter_event_attribute_values(
        log.df, attribute_key="concept:name", values=[resolved], level="case", retain=True
    )
    act_events = cand_df.loc[cand_df["concept:name"] == resolved]
    counts = act_events.groupby("case:concept:name", sort=False).size()
    matched_ids = set(counts[counts >= min_occ].index.astype(str).tolist())
    cd_sub = log.case_durations_df[log.case_durations_df["case_id"].isin(matched_ids)].copy()
    case_count = len(cd_sub)

    matched_ev = act_events[act_events["case:concept:name"].isin(matched_ids)]
    trigger_indices: dict[str, set[int]] = {}
    if not matched_ev.empty:
        for cid, grp in matched_ev.groupby("case:concept:name", sort=False):
            trigger_indices[str(cid)] = set(grp["_pos_in_case"].astype(int).tolist())

    cases_df = pd.DataFrame(
        {
            "Case ID": cd_sub["case_id"].tolist(),
            "Event": cd_sub["event_count"].astype(int).tolist(),
            "Durasi (hari)": cd_sub["duration_days"].round(2).tolist(),
            f"Jumlah {resolved}": [int(counts.get(cid, 0)) for cid in cd_sub["case_id"]],
        }
    )

    ev_cols = ["case:concept:name", "_pos_in_case", "time:timestamp", "concept:name"]
    if log.validation.has_lifecycle:
        ev_cols.append("lifecycle:transition")
    if log.validation.has_resource:
        ev_cols.append("org:resource")
    evidence_df = matched_ev[ev_cols].copy().rename(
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
        code=code,
        group="Filter Umum",
        short_label=f"Rework: {resolved} ≥{min_occ}×",
        title=f"Pengulangan Aktivitas — {resolved} (≥{min_occ}×)",
        question_text=f"Case dengan '{resolved}' muncul minimal {min_occ}× (semua lifecycle).",
        primary_value_display=format_int_id(case_count),
        primary_unit="case",
        secondary_display=f"{format_float_id(pct, 2)}% · {format_int_id(len(matched_ev))} event cocok",
        metrics={
            "case_count": case_count,
            "percentage": pct,
            "denominator": int(log.total_cases),
            "activity": resolved,
            "lifecycle": "semua",
            "min_occurrences": min_occ,
        },
        rule_description=(
            f"Pengulangan aktivitas (semua lifecycle): concept:name = '{resolved}' ≥{min_occ}× per case."
        ),
        denominator=int(log.total_cases),
        parameters={"activity": resolved, "lifecycle": "semua", "min_occurrences": min_occ},
        is_exploration=False,
        cases_df=cases_df,
        trigger_indices=trigger_indices,
        evidence_df=evidence_df,
        elapsed_seconds=elapsed,
        filter_type="rework",
    )


def _analyze_same_resource_any_lifecycle(
    log: EventLogData,
    activity: str,
    min_occurrences: int,
    code: str,
) -> AnalysisResult:
    """Count cases where activity occurs >= N times by the SAME non-empty resource (any lifecycle)."""
    t0 = time.perf_counter()
    resolved = resolve_activity_name(log.df, activity)
    min_occ = max(1, int(min_occurrences))

    if not log.validation.has_resource:
        elapsed = time.perf_counter() - t0
        return AnalysisResult(
            code=code,
            group="Filter Umum",
            short_label=f"Same resource: {resolved}",
            title=f"Pengulangan Resource Sama — {resolved}",
            question_text=f"Case dengan '{resolved}' ≥{min_occ}× oleh resource yang sama.",
            primary_value_display="0",
            primary_unit="case",
            secondary_display="Atribut org:resource tidak ditemukan pada log",
            metrics={
                "case_count": 0,
                "denominator": int(log.total_cases),
                "activity": resolved,
                "lifecycle": "semua",
                "min_occurrences": min_occ,
            },
            rule_description="Membutuhkan atribut org:resource untuk mengidentifikasi resource identik.",
            denominator=int(log.total_cases),
            parameters={"activity": resolved, "lifecycle": "semua", "min_occurrences": min_occ},
            is_exploration=False,
            cases_df=pd.DataFrame(columns=["Case ID", "Event", "Resource Sama", "Total Cocok"]),
            trigger_indices={},
            evidence_df=pd.DataFrame(columns=["Case ID", "Posisi", "Timestamp", "Aktivitas", "Resource"]),
            extra_notes="Atribut 'org:resource' tidak tersedia pada file XES ini.",
            elapsed_seconds=elapsed,
            filter_type="same_resource",
        )

    cand_df = pm4py.filter_event_attribute_values(
        log.df, attribute_key="concept:name", values=[resolved], level="case", retain=True
    )
    act_ev = cand_df.loc[cand_df["concept:name"] == resolved].copy()
    empty_mask = _is_empty_resource(act_ev["org:resource"])
    empty_ignored = int(empty_mask.sum())
    valid_ev = act_ev.loc[~empty_mask].copy()
    valid_ev["_res_clean"] = valid_ev["org:resource"].astype(str).str.strip()

    res_counts = valid_ev.groupby(["case:concept:name", "_res_clean"], sort=False).size()
    qualifying = res_counts[res_counts >= min_occ]
    case_res_map: dict[str, list[tuple[str, int]]] = {}
    for (cid, res_name), cnt in qualifying.items():
        case_res_map.setdefault(str(cid), []).append((str(res_name), int(cnt)))

    matched_ids = set(case_res_map.keys())
    cd_sub = log.case_durations_df[log.case_durations_df["case_id"].isin(matched_ids)].copy()
    case_count = len(cd_sub)

    qual_pairs = set(qualifying.index.tolist())
    qual_mask = valid_ev.apply(lambda r: (r["case:concept:name"], r["_res_clean"]) in qual_pairs, axis=1) if not valid_ev.empty else pd.Series(dtype=bool)
    matched_ev = valid_ev.loc[qual_mask].copy() if not valid_ev.empty else valid_ev

    trigger_indices: dict[str, set[int]] = {}
    if not matched_ev.empty:
        for cid, grp in matched_ev.groupby("case:concept:name", sort=False):
            trigger_indices[str(cid)] = set(grp["_pos_in_case"].astype(int).tolist())

    cases_df = pd.DataFrame(
        {
            "Case ID": cd_sub["case_id"].tolist(),
            "Event": cd_sub["event_count"].astype(int).tolist(),
            "Resource Sama": [", ".join(r for r, _ in case_res_map[cid]) for cid in cd_sub["case_id"]],
            "Total Cocok": [sum(c for _, c in case_res_map[cid]) for cid in cd_sub["case_id"]],
        }
    )

    ev_cols = ["case:concept:name", "_pos_in_case", "time:timestamp", "concept:name", "org:resource"]
    if log.validation.has_lifecycle:
        ev_cols.append("lifecycle:transition")
    evidence_df = matched_ev[ev_cols].copy().rename(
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
        code=code,
        group="Filter Umum",
        short_label=f"Same res: {resolved} ≥{min_occ}×",
        title=f"Resource Sama — {resolved} (≥{min_occ}×)",
        question_text=f"Case dengan '{resolved}' ≥{min_occ}× oleh org:resource yang sama (semua lifecycle).",
        primary_value_display=format_int_id(case_count),
        primary_unit="case",
        secondary_display=f"{format_float_id(pct, 2)}% · resource kosong diabaikan ({format_int_id(empty_ignored)})",
        metrics={
            "case_count": case_count,
            "percentage": pct,
            "denominator": int(log.total_cases),
            "activity": resolved,
            "lifecycle": "semua",
            "min_occurrences": min_occ,
            "empty_resource_events_ignored": empty_ignored,
        },
        rule_description=(
            f"Same-resource (semua lifecycle): ≥{min_occ}× '{resolved}' oleh org:resource identik & tidak kosong."
        ),
        denominator=int(log.total_cases),
        parameters={"activity": resolved, "lifecycle": "semua", "min_occurrences": min_occ},
        is_exploration=False,
        cases_df=cases_df,
        trigger_indices=trigger_indices,
        evidence_df=evidence_df,
        extra_notes=f"Resource kosong diabaikan ({format_int_id(empty_ignored)} event).",
        elapsed_seconds=elapsed,
        filter_type="same_resource",
    )


def execute_generic_filter(
    log: EventLogData,
    filter_type: str,
    params: dict[str, Any] | None = None,
    code: str | None = None,
) -> AnalysisResult:
    """Execute any general-purpose filter dynamically on the active event log."""
    p = params or {}

    if filter_type == "overview_count":
        res = analyze_11_7_a(log)
        res.code = code or "F-Count"
        res.group = "Filter Umum"
        res.title = f"{res.code} — Jumlah keseluruhan case" if code else "Jumlah keseluruhan case"
        res.filter_type = filter_type
        return res

    if filter_type == "overview_cycle_time":
        res = analyze_11_7_b(log)
        res.code = code or "F-CycleTime"
        res.group = "Filter Umum"
        res.title = f"{res.code} — Rata-rata cycle time" if code else "Rata-rata cycle time seluruh case"
        res.filter_type = filter_type
        return res

    if filter_type == "contains":
        act = str(p.get("activity") or "").strip()
        if not act:
            raise ValueError("Pilih aktivitas terlebih dahulu untuk filter Contains.")
        resolved = resolve_activity_name(log.df, act)
        res = _analyze_contains(
            log=log,
            code=code or f"Contains: {resolved}",
            short_label=f"Contains · {resolved}",
            title=f"{code} — Contains ({resolved})" if code else f"Contains — {resolved}",
            question_text=f"Case yang mengandung minimal satu event '{resolved}' beserta rata-rata cycle time.",
            default_activity=resolved,
            activity=resolved,
        )
        res.group = "Filter Umum"
        res.is_exploration = False
        res.filter_type = filter_type
        return res

    if filter_type == "endpoint_end":
        act = str(p.get("activity") or "").strip()
        if not act:
            raise ValueError("Pilih aktivitas terlebih dahulu untuk filter Endpoint Akhir.")
        resolved = resolve_activity_name(log.df, act)
        res = analyze_11_7_e(log, activity=resolved)
        res.code = code or f"Akhir: {resolved}"
        res.group = "Filter Umum"
        res.short_label = f"Akhir · {resolved}"
        res.title = f"{code} — Event terakhir ({resolved})" if code else f"Endpoint Akhir — {resolved}"
        res.question_text = f"Case dengan event terakhir '{resolved}' beserta rata-rata cycle time."
        res.is_exploration = False
        res.filter_type = filter_type
        return res

    if filter_type == "endpoint_start":
        act = str(p.get("activity") or "").strip()
        if not act:
            raise ValueError("Pilih aktivitas terlebih dahulu untuk filter Endpoint Awal.")
        return _analyze_endpoint_start(log, act, code=code or f"Awal: {act}")

    if filter_type == "rework":
        act = str(p.get("activity") or "").strip()
        if not act:
            raise ValueError("Pilih aktivitas terlebih dahulu untuk filter Pengulangan.")
        lc = str(p.get("lifecycle") or "complete").strip()
        min_occ = max(1, int(p.get("min_occurrences", 2)))
        if lc.lower() in ("", "semua", "all", "(semua)"):
            return _analyze_rework_any_lifecycle(log, act, min_occ, code=code or f"Rework: {act} ≥{min_occ}×")
        resolved = resolve_activity_name(log.df, act)
        res = analyze_11_15(log, activity=resolved, lifecycle=lc, min_occurrences=min_occ)
        res.code = code or f"Rework: {resolved} ({lc} ≥{min_occ}×)"
        res.group = "Filter Umum"
        res.short_label = f"Rework · {resolved} ≥{min_occ}×"
        res.title = (
            f"{code} — Pengulangan {resolved} ({lc} ≥{min_occ}×)"
            if code
            else f"Pengulangan — {resolved} ({lc} ≥{min_occ}×)"
        )
        res.question_text = f"Case dengan '{resolved}' berstatus '{lc}' minimal {min_occ}×."
        res.is_exploration = False
        res.filter_type = filter_type
        return res

    if filter_type == "same_resource":
        act = str(p.get("activity") or "").strip()
        if not act:
            raise ValueError("Pilih aktivitas terlebih dahulu untuk filter Resource Sama.")
        lc = str(p.get("lifecycle") or "complete").strip()
        min_occ = max(1, int(p.get("min_occurrences", 2)))
        if lc.lower() in ("", "semua", "all", "(semua)"):
            return _analyze_same_resource_any_lifecycle(
                log, act, min_occ, code=code or f"SameRes: {act} ≥{min_occ}×"
            )
        resolved = resolve_activity_name(log.df, act)
        res = analyze_11_18(log, activity=resolved, lifecycle=lc, min_occurrences=min_occ)
        res.code = code or f"SameRes: {resolved} ({lc} ≥{min_occ}×)"
        res.group = "Filter Umum"
        res.short_label = f"Same Res · {resolved} ≥{min_occ}×"
        res.title = (
            f"{code} — Resource sama: {resolved} ({lc} ≥{min_occ}×)"
            if code
            else f"Resource Sama — {resolved} ({lc} ≥{min_occ}×)"
        )
        res.question_text = (
            f"Case dengan '{resolved}' berstatus '{lc}' minimal {min_occ}× oleh resource yang sama."
        )
        res.is_exploration = False
        res.filter_type = filter_type
        return res

    if filter_type == "eventually_follows":
        act_a = str(p.get("first_activity") or "").strip()
        act_b = str(p.get("second_activity") or "").strip()
        if not act_a or not act_b:
            raise ValueError("Pilih Aktivitas A dan Aktivitas B untuk filter Eventually Follows.")
        res_a = resolve_activity_name(log.df, act_a)
        res_b = resolve_activity_name(log.df, act_b)
        res = analyze_11_22(log, first_activity=res_a, second_activity=res_b)
        res.code = code or f"{res_a} → {res_b}"
        res.group = "Filter Umum"
        res.short_label = f"{res_a} → {res_b}"
        res.title = (
            f"{code} — Urutan {res_a} → {res_b}"
            if code
            else f"Eventually Follows — {res_a} → {res_b}"
        )
        res.question_text = f"Case dengan '{res_a}' yang kemudian diikuti '{res_b}' (posisi i < j)."
        res.is_exploration = False
        res.filter_type = filter_type
        return res

    raise ValueError(f"Jenis filter tidak dikenal: {filter_type}")
