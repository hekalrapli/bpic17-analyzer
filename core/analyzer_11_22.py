"""F06: Exercise 11.22 — Eventually follows (O_Cancelled followed by O_Accepted)."""

from __future__ import annotations

import time

import pandas as pd
import pm4py

from core.analyzer_11_7 import resolve_activity_name
from core.models import AnalysisResult, EventLogData, format_float_id, format_int_id

DEFAULT_FIRST_ACT = "O_Cancelled"
DEFAULT_SECOND_ACT = "O_Accepted"


def analyze_11_22(
    log: EventLogData,
    first_activity: str | None = None,
    second_activity: str | None = None,
) -> AnalysisResult:
    """11.22: Cases where O_Cancelled is eventually followed by O_Accepted (position i < j)."""
    t0 = time.perf_counter()
    first_in = first_activity if first_activity else DEFAULT_FIRST_ACT
    second_in = second_activity if second_activity else DEFAULT_SECOND_ACT
    act_a = resolve_activity_name(log.df, first_in)
    act_b = resolve_activity_name(log.df, second_in)

    is_exploration = (
        first_in.strip().lower() != DEFAULT_FIRST_ACT.lower()
        or second_in.strip().lower() != DEFAULT_SECOND_ACT.lower()
    )

    # PM4Py eventually-follows filter (case-level)
    try:
        pm4py_filtered = pm4py.filter_eventually_follows_relation(
            log.df, [(act_a, act_b)], retain=True
        )
        pm4py_case_ids = set(pm4py_filtered["case:concept:name"].unique().tolist())
    except Exception:
        pm4py_case_ids = set(log.df["case:concept:name"].unique().tolist())

    # Exact trace-order verification (i < j) & extraction of proving event pairs
    relevant_mask = log.df["concept:name"].isin([act_a, act_b])
    if pm4py_case_ids:
        relevant_mask = relevant_mask & log.df["case:concept:name"].isin(pm4py_case_ids)
    rel_df = log.df.loc[relevant_mask]

    has_offer_col = "OfferID" in log.df.columns
    has_lc = log.validation.has_lifecycle
    has_res = log.validation.has_resource

    matched_records: list[dict] = []
    trigger_indices: dict[str, set[int]] = {}
    evidence_rows: list[dict] = []

    same_offer_cases = 0
    diff_offer_cases = 0

    for cid, grp in rel_df.groupby("case:concept:name", sort=False):
        cid_str = str(cid)
        a_rows = grp.loc[grp["concept:name"] == act_a]
        b_rows = grp.loc[grp["concept:name"] == act_b]
        if a_rows.empty or b_rows.empty:
            continue

        min_a_pos = int(a_rows["_pos_in_case"].iloc[0])
        max_b_pos = int(b_rows["_pos_in_case"].iloc[-1])

        if min_a_pos >= max_b_pos:
            continue

        # Earliest A and earliest B strictly after that A
        first_a = a_rows.iloc[0]
        b_after_a = b_rows.loc[b_rows["_pos_in_case"] > min_a_pos]
        if b_after_a.empty:
            continue
        first_b = b_after_a.iloc[0]

        # Highlight all participating A (pos < max_b_pos) and B (pos > min_a_pos)
        valid_a = a_rows.loc[a_rows["_pos_in_case"] < max_b_pos]
        valid_b = b_rows.loc[b_rows["_pos_in_case"] > min_a_pos]
        pos_set = set(valid_a["_pos_in_case"].astype(int).tolist()) | set(
            valid_b["_pos_in_case"].astype(int).tolist()
        )
        trigger_indices[cid_str] = pos_set

        t_a = first_a["time:timestamp"]
        t_b = first_b["time:timestamp"]
        gap_days = (t_b - t_a).total_seconds() / 86400.0
        pos_a = int(first_a["_pos_in_case"]) + 1
        pos_b = int(first_b["_pos_in_case"]) + 1

        matched_records.append(
            {
                "case_id": cid_str,
                "pair_pos": f"#{pos_a} → #{pos_b}",
                "time_a": t_a.strftime("%Y-%m-%d %H:%M:%S"),
                "time_b": t_b.strftime("%Y-%m-%d %H:%M:%S"),
                "gap_days": round(gap_days, 2),
            }
        )

        # Record evidence pair rows
        for role, ev_row in (("Pertama (" + act_a + ")", first_a), ("Diikuti (" + act_b + ")", first_b)):
            er = {
                "Case ID": cid_str,
                "Peran": role,
                "Posisi": int(ev_row["_pos_in_case"]) + 1,
                "Timestamp": ev_row["time:timestamp"],
                "Aktivitas": ev_row["concept:name"],
            }
            if has_lc:
                er["Lifecycle"] = ev_row["lifecycle:transition"]
            if has_res:
                er["Resource"] = ev_row["org:resource"]
            if has_offer_col:
                er["OfferID"] = ev_row["OfferID"]
            evidence_rows.append(er)

        # Optional separated offer-level inspection (Section 7.3)
        if has_offer_col:
            a_offers = set(valid_a["OfferID"].dropna().astype(str).tolist())
            b_offers = set(valid_b["OfferID"].dropna().astype(str).tolist())
            if a_offers and b_offers and (a_offers & b_offers):
                same_offer_cases += 1
            else:
                diff_offer_cases += 1

    matched_map = {r["case_id"]: r for r in matched_records}
    cd_sub = log.case_durations_df[
        log.case_durations_df["case_id"].isin(matched_map.keys())
    ].copy()
    case_count = len(cd_sub)
    denominator = int(log.total_cases)
    percentage = (case_count / denominator * 100.0) if denominator > 0 else 0.0

    cases_df = pd.DataFrame(
        {
            "Case ID": cd_sub["case_id"].tolist(),
            "Event": cd_sub["event_count"].astype(int).tolist(),
            "Posisi Pasangan": [matched_map[c]["pair_pos"] for c in cd_sub["case_id"]],
            f"Waktu {act_a}": [matched_map[c]["time_a"] for c in cd_sub["case_id"]],
            f"Waktu {act_b}": [matched_map[c]["time_b"] for c in cd_sub["case_id"]],
            "Selisih (hari)": [matched_map[c]["gap_days"] for c in cd_sub["case_id"]],
        }
    )

    evidence_df = pd.DataFrame(evidence_rows)
    elapsed = time.perf_counter() - t0

    status_answer = "Ada" if case_count > 0 else "Tidak ada"
    extra_notes = ""
    if has_offer_col and case_count > 0:
        extra_notes = (
            f"Tambahan terpisah (level OfferID): {format_int_id(diff_offer_cases)} case OfferID berbeda · "
            f"{format_int_id(same_offer_cases)} case OfferID sama."
        )

    return AnalysisResult(
        code="11.22",
        group="Exercise 11.22",
        short_label="O_Cancelled → O_Accepted",
        title="11.22 — Urutan O_Cancelled diikuti O_Accepted",
        question_text="Case dengan O_Cancelled yang kemudian diikuti O_Accepted (jumlah dan persentase).",
        primary_value_display=format_int_id(case_count),
        primary_unit="case",
        secondary_display=(
            f"{status_answer} · {format_float_id(percentage, 2)}% "
            f"({format_int_id(case_count)} / {format_int_id(denominator)} case)"
        ),
        metrics={
            "exists": case_count > 0,
            "case_count": case_count,
            "percentage": percentage,
            "denominator": denominator,
            "first_activity": act_a,
            "second_activity": act_b,
            "offer_level_different_offer_cases": diff_offer_cases if has_offer_col else None,
            "offer_level_same_offer_cases": same_offer_cases if has_offer_col else None,
        },
        rule_description=(
            f"Eventually follows (PM4Py, posisi i < j): '{act_a}' diikuti '{act_b}' "
            f"(tidak harus bersebelahan). Dari total {format_int_id(denominator)} case."
        ),
        denominator=denominator,
        parameters={
            "first_activity": act_a,
            "second_activity": act_b,
        },
        is_exploration=is_exploration,
        cases_df=cases_df,
        trigger_indices=trigger_indices,
        evidence_df=evidence_df,
        extra_notes=extra_notes,
        elapsed_seconds=elapsed,
    )
