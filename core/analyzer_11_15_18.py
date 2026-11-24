"""F04 & F05: Exercise 11.15 (repeated complete >= 2x) and 11.18 (same resource >= 2x)."""

from __future__ import annotations

import time

import pandas as pd
import pm4py

from core.analyzer_11_7 import resolve_activity_name
from core.loader import _is_empty_resource
from core.models import AnalysisResult, EventLogData, format_float_id, format_int_id

DEFAULT_FRAUD_ACTIVITY = "W_Assess potential fraud"
DEFAULT_LIFECYCLE = "complete"
DEFAULT_MIN_OCCURRENCES = 2


def analyze_11_15(
    log: EventLogData,
    activity: str | None = None,
    lifecycle: str = DEFAULT_LIFECYCLE,
    min_occurrences: int = DEFAULT_MIN_OCCURRENCES,
) -> AnalysisResult:
    """11.15: Cases where target activity (W_Assess Potential Fraud) completes >= 2 times."""
    t0 = time.perf_counter()
    target_input = activity if activity else DEFAULT_FRAUD_ACTIVITY
    resolved = resolve_activity_name(log.df, target_input)
    lc_target = (lifecycle or DEFAULT_LIFECYCLE).strip().lower()
    min_occ = max(1, int(min_occurrences))

    is_exploration = (
        target_input.strip().lower() != DEFAULT_FRAUD_ACTIVITY.lower()
        or lc_target != DEFAULT_LIFECYCLE
        or min_occ != DEFAULT_MIN_OCCURRENCES
    )

    if not log.validation.has_lifecycle:
        elapsed = time.perf_counter() - t0
        return AnalysisResult(
            code="11.15",
            group="Exercise 11.15",
            short_label="Fraud selesai ≥ 2×",
            title="11.15 — Pengulangan aktivitas complete (W_Assess Potential Fraud)",
            question_text=(
                "Berapa jumlah case di mana W_Assess Potential Fraud diselesaikan "
                "(status complete) minimal dua kali?"
            ),
            primary_value_display="0",
            primary_unit="case",
            secondary_display="Atribut lifecycle:transition tidak ditemukan pada log",
            metrics={
                "case_count": 0,
                "denominator": int(log.total_cases),
                "activity": resolved,
                "lifecycle": lc_target,
                "min_occurrences": min_occ,
            },
            rule_description=(
                "Analisis membutuhkan atribut lifecycle:transition untuk membedakan "
                "kejadian complete dari schedule/start/abort."
            ),
            denominator=int(log.total_cases),
            parameters={
                "activity": resolved,
                "lifecycle": lc_target,
                "min_occurrences": min_occ,
            },
            is_exploration=is_exploration,
            cases_df=pd.DataFrame(
                columns=["Case ID", "Event", "Jumlah Complete", "Non-Complete", "Lifecycle Terdeteksi"]
            ),
            trigger_indices={},
            evidence_df=pd.DataFrame(
                columns=["Case ID", "Posisi", "Timestamp", "Aktivitas", "Lifecycle", "Resource"]
            ),
            extra_notes="Peringatan: atribut 'lifecycle:transition' tidak tersedia di file XES ini.",
            elapsed_seconds=elapsed,
        )

    # PM4Py case-level filter to narrow down to candidate cases containing target activity
    cand_df = pm4py.filter_event_attribute_values(
        log.df,
        attribute_key="concept:name",
        values=[resolved],
        level="case",
        retain=True,
    )

    act_events = cand_df.loc[cand_df["concept:name"] == resolved].copy()
    act_events["_lc_norm"] = (
        act_events["lifecycle:transition"].fillna("").astype(str).str.strip().str.lower()
    )

    # Diagnostic comparison: how many cases had >= min_occ occurrences regardless of lifecycle
    total_occ_per_case = act_events.groupby("case:concept:name", sort=False).size()
    cases_without_lc_filter = int((total_occ_per_case >= min_occ).sum())

    complete_events = act_events.loc[act_events["_lc_norm"] == lc_target]
    non_complete_events = act_events.loc[act_events["_lc_norm"] != lc_target]

    complete_counts = complete_events.groupby("case:concept:name", sort=False).size()
    non_complete_counts = non_complete_events.groupby("case:concept:name", sort=False).size().to_dict()

    matched_ids = set(complete_counts[complete_counts >= min_occ].index.astype(str).tolist())
    cd_sub = log.case_durations_df[log.case_durations_df["case_id"].isin(matched_ids)].copy()
    case_count = len(cd_sub)

    # Lifecycle summary per matched case
    matched_act_events = act_events[act_events["case:concept:name"].isin(matched_ids)]
    lc_summary_map: dict[str, str] = {}
    if not matched_act_events.empty:
        lc_grp = matched_act_events.groupby(["case:concept:name", "_lc_norm"], sort=False).size()
        tmp: dict[str, list[str]] = {}
        for (cid, lcv), cnt in lc_grp.items():
            tmp.setdefault(str(cid), []).append(f"{lcv or '(kosong)'}:{int(cnt)}")
        lc_summary_map = {k: ", ".join(v) for k, v in tmp.items()}

    # Evidence & trigger positions (ONLY the matching complete events)
    matched_complete = complete_events[complete_events["case:concept:name"].isin(matched_ids)].copy()
    trigger_indices: dict[str, set[int]] = {}
    if not matched_complete.empty:
        for cid, grp in matched_complete.groupby("case:concept:name", sort=False):
            trigger_indices[str(cid)] = set(grp["_pos_in_case"].astype(int).tolist())

    cases_df = pd.DataFrame(
        {
            "Case ID": cd_sub["case_id"].tolist(),
            "Event": cd_sub["event_count"].astype(int).tolist(),
            "Jumlah Complete": [int(complete_counts.get(cid, 0)) for cid in cd_sub["case_id"]],
            "Non-Complete": [int(non_complete_counts.get(cid, 0)) for cid in cd_sub["case_id"]],
            "Lifecycle Terdeteksi": [lc_summary_map.get(cid, "-") for cid in cd_sub["case_id"]],
        }
    )

    ev_cols = ["case:concept:name", "_pos_in_case", "time:timestamp", "concept:name", "lifecycle:transition"]
    if log.validation.has_resource:
        ev_cols.append("org:resource")
    evidence_df = matched_complete[ev_cols].copy()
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
    total_complete_events_matched = int(len(matched_complete))
    elapsed = time.perf_counter() - t0

    extra_notes = (
        f"Pembanding lifecycle: tanpa filter '{lc_target}' = {format_int_id(cases_without_lc_filter)} case · "
        f"complete-only = {format_int_id(case_count)} case."
    )

    return AnalysisResult(
        code="11.15",
        group="Exercise 11.15",
        short_label="Fraud selesai ≥ 2×",
        title="11.15 — Pengulangan aktivitas complete (W_Assess Potential Fraud)",
        question_text="Case dengan W_Assess Potential Fraud berstatus complete ≥2×.",
        primary_value_display=format_int_id(case_count),
        primary_unit="case",
        secondary_display=(
            f"{format_float_id(pct, 2)}% · "
            f"{format_int_id(total_complete_events_matched)} event complete"
        ),
        metrics={
            "case_count": case_count,
            "percentage": pct,
            "denominator": int(log.total_cases),
            "cases_without_lifecycle_filter": cases_without_lc_filter,
            "total_complete_events_in_matched_cases": total_complete_events_matched,
            "activity": resolved,
            "lifecycle": lc_target,
            "min_occurrences": min_occ,
        },
        rule_description=(
            f"Repeated complete: concept:name = '{resolved}' dan "
            f"lifecycle:transition = '{lc_target}' ≥{min_occ}× per case."
        ),
        denominator=int(log.total_cases),
        parameters={
            "activity": resolved,
            "lifecycle": lc_target,
            "min_occurrences": min_occ,
        },
        is_exploration=is_exploration,
        cases_df=cases_df,
        trigger_indices=trigger_indices,
        evidence_df=evidence_df,
        extra_notes=extra_notes,
        elapsed_seconds=elapsed,
    )


def analyze_11_18(
    log: EventLogData,
    activity: str | None = None,
    lifecycle: str = DEFAULT_LIFECYCLE,
    min_occurrences: int = DEFAULT_MIN_OCCURRENCES,
) -> AnalysisResult:
    """11.18: Cases where target activity completes >= 2 times by the SAME valid resource."""
    t0 = time.perf_counter()
    target_input = activity if activity else DEFAULT_FRAUD_ACTIVITY
    resolved = resolve_activity_name(log.df, target_input)
    lc_target = (lifecycle or DEFAULT_LIFECYCLE).strip().lower()
    min_occ = max(1, int(min_occurrences))

    is_exploration = (
        target_input.strip().lower() != DEFAULT_FRAUD_ACTIVITY.lower()
        or lc_target != DEFAULT_LIFECYCLE
        or min_occ != DEFAULT_MIN_OCCURRENCES
    )

    if not log.validation.has_lifecycle or not log.validation.has_resource:
        missing = []
        if not log.validation.has_lifecycle:
            missing.append("lifecycle:transition")
        if not log.validation.has_resource:
            missing.append("org:resource")
        elapsed = time.perf_counter() - t0
        return AnalysisResult(
            code="11.18",
            group="Exercise 11.18",
            short_label="Fraud ≥ 2× resource sama",
            title="11.18 — Pengulangan complete oleh resource sama",
            question_text=(
                "Berapa jumlah case di mana W_Assess Potential Fraud diselesaikan "
                "minimal dua kali oleh resource yang sama?"
            ),
            primary_value_display="0",
            primary_unit="case",
            secondary_display=f"Atribut wajib ({', '.join(missing)}) tidak tersedia",
            metrics={
                "case_count": 0,
                "denominator": int(log.total_cases),
                "activity": resolved,
                "lifecycle": lc_target,
                "min_occurrences": min_occ,
            },
            rule_description=(
                "Analisis 11.18 memerlukan atribut lifecycle:transition dan org:resource."
            ),
            denominator=int(log.total_cases),
            parameters={
                "activity": resolved,
                "lifecycle": lc_target,
                "min_occurrences": min_occ,
            },
            is_exploration=is_exploration,
            cases_df=pd.DataFrame(
                columns=[
                    "Case ID",
                    "Event",
                    "Resource Sama",
                    "Complete oleh Resource",
                    "Total Complete Case",
                ]
            ),
            trigger_indices={},
            evidence_df=pd.DataFrame(
                columns=["Case ID", "Resource", "Posisi", "Timestamp", "Aktivitas", "Lifecycle"]
            ),
            extra_notes=f"Atribut tidak ditemukan: {', '.join(missing)}.",
            elapsed_seconds=elapsed,
        )

    # PM4Py case-level filter first
    cand_df = pm4py.filter_event_attribute_values(
        log.df,
        attribute_key="concept:name",
        values=[resolved],
        level="case",
        retain=True,
    )

    act_events = cand_df.loc[cand_df["concept:name"] == resolved].copy()
    act_events["_lc_norm"] = (
        act_events["lifecycle:transition"].fillna("").astype(str).str.strip().str.lower()
    )
    complete_events = act_events.loc[act_events["_lc_norm"] == lc_target].copy()

    # Explicitly exclude empty / missing resources (never treat empty == empty!)
    empty_res_mask = _is_empty_resource(complete_events["org:resource"])
    ignored_empty_events = int(empty_res_mask.sum())
    valid_complete = complete_events.loc[~empty_res_mask].copy()
    valid_complete["_res_clean"] = valid_complete["org:resource"].astype(str).str.strip()

    # Count complete per (case_id, resource)
    case_res_counts = (
        valid_complete.groupby(["case:concept:name", "_res_clean"], sort=False).size()
    )
    qualifying = case_res_counts[case_res_counts >= min_occ]

    # Map each qualifying case -> dict of {resource: count}
    case_qual_resources: dict[str, dict[str, int]] = {}
    for (cid, res_id), cnt in qualifying.items():
        case_qual_resources.setdefault(str(cid), {})[str(res_id)] = int(cnt)

    total_complete_per_case = (
        complete_events.groupby("case:concept:name", sort=False).size().to_dict()
    )

    matched_ids = set(case_qual_resources.keys())
    cd_sub = log.case_durations_df[log.case_durations_df["case_id"].isin(matched_ids)].copy()
    case_count = len(cd_sub)

    # Build trigger indices & evidence events (only complete events by qualifying same-resource)
    trigger_indices: dict[str, set[int]] = {}
    ev_rows = []
    if case_count > 0:
        sub_valid = valid_complete[valid_complete["case:concept:name"].isin(matched_ids)]
        for cid, grp in sub_valid.groupby("case:concept:name", sort=False):
            q_res = set(case_qual_resources[str(cid)].keys())
            q_grp = grp[grp["_res_clean"].isin(q_res)]
            trigger_indices[str(cid)] = set(q_grp["_pos_in_case"].astype(int).tolist())
            ev_rows.append(q_grp)

    if ev_rows:
        ev_concat = pd.concat(ev_rows, ignore_index=True)
        evidence_df = ev_concat[
            [
                "case:concept:name",
                "_res_clean",
                "_pos_in_case",
                "time:timestamp",
                "concept:name",
                "lifecycle:transition",
            ]
        ].copy()
        evidence_df = evidence_df.rename(
            columns={
                "case:concept:name": "Case ID",
                "_res_clean": "Resource",
                "_pos_in_case": "Posisi",
                "time:timestamp": "Timestamp",
                "concept:name": "Aktivitas",
                "lifecycle:transition": "Lifecycle",
            }
        )
        evidence_df["Posisi"] = evidence_df["Posisi"].astype(int) + 1
    else:
        evidence_df = pd.DataFrame(
            columns=["Case ID", "Resource", "Posisi", "Timestamp", "Aktivitas", "Lifecycle"]
        )

    res_label_list = []
    res_max_cnt_list = []
    tot_comp_list = []
    for cid in cd_sub["case_id"]:
        rmap = case_qual_resources[str(cid)]
        if len(rmap) == 1:
            r_name, r_cnt = next(iter(rmap.items()))
            res_label_list.append(r_name)
            res_max_cnt_list.append(r_cnt)
        else:
            sorted_items = sorted(rmap.items(), key=lambda x: (-x[1], x[0]))
            res_label_list.append(", ".join(f"{r} ({c}×)" for r, c in sorted_items))
            res_max_cnt_list.append(max(rmap.values()))
        tot_comp_list.append(int(total_complete_per_case.get(cid, 0)))

    cases_df = pd.DataFrame(
        {
            "Case ID": cd_sub["case_id"].tolist(),
            "Event": cd_sub["event_count"].astype(int).tolist(),
            "Resource Sama": res_label_list,
            "Complete oleh Resource": res_max_cnt_list,
            "Total Complete Case": tot_comp_list,
        }
    )

    distinct_qual_resources = sorted({r for rm in case_qual_resources.values() for r in rm})
    pct = (case_count / log.total_cases * 100.0) if log.total_cases > 0 else 0.0
    elapsed = time.perf_counter() - t0

    extra_notes = (
        f"Resource kosong diabaikan ({format_int_id(ignored_empty_events)} event) · "
        f"resource unik cocok: {format_int_id(len(distinct_qual_resources))}."
    )

    return AnalysisResult(
        code="11.18",
        group="Exercise 11.18",
        short_label="Fraud ≥ 2× resource sama",
        title="11.18 — Pengulangan complete oleh resource yang sama",
        question_text="Case dengan W_Assess Potential Fraud complete ≥2× oleh resource yang sama.",
        primary_value_display=format_int_id(case_count),
        primary_unit="case",
        secondary_display=(
            f"{format_float_id(pct, 2)}% · "
            f"{format_int_id(len(distinct_qual_resources))} resource unik"
        ),
        metrics={
            "case_count": case_count,
            "percentage": pct,
            "denominator": int(log.total_cases),
            "distinct_resources": len(distinct_qual_resources),
            "ignored_empty_resource_events": ignored_empty_events,
            "activity": resolved,
            "lifecycle": lc_target,
            "min_occurrences": min_occ,
        },
        rule_description=(
            f"Same-resource complete: ≥{min_occ}× '{resolved}' ({lc_target}) "
            f"oleh org:resource identik dan tidak kosong."
        ),
        denominator=int(log.total_cases),
        parameters={
            "activity": resolved,
            "lifecycle": lc_target,
            "min_occurrences": min_occ,
        },
        is_exploration=is_exploration,
        cases_df=cases_df,
        trigger_indices=trigger_indices,
        evidence_df=evidence_df,
        extra_notes=extra_notes,
        elapsed_seconds=elapsed,
    )
