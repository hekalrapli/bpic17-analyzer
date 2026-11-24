"""F02: Event log overview and basic descriptive statistics."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pm4py

from core.models import EventLogData, OverviewStats, format_int_id


def compute_overview(log: EventLogData) -> OverviewStats:
    """Compute overview metrics, activity frequencies, and case duration summary."""
    df = log.df
    cd = log.case_durations_df

    # Use PM4Py to extract activity frequencies (event level) and case durations
    act_freq_dict: dict[str, int] = pm4py.get_event_attribute_values(df, "concept:name")
    try:
        pm4py_durations_sec = pm4py.get_all_case_durations(df)
    except Exception:
        pm4py_durations_sec = cd["duration_seconds"].tolist()

    if len(pm4py_durations_sec) > 0:
        arr = np.asarray(pm4py_durations_sec, dtype=np.float64)
        mean_sec = float(np.mean(arr))
        median_sec = float(np.median(arr))
    else:
        mean_sec = 0.0
        median_sec = 0.0

    # Per-activity unique case counts
    act_case_counts = (
        df.groupby("concept:name", sort=False)["case:concept:name"].nunique().to_dict()
    )

    # Optional lifecycle summary per activity
    has_lc = log.validation.has_lifecycle
    lc_breakdown: dict[str, str] = {}
    if has_lc:
        lc_counts = (
            df.assign(_lc=df["lifecycle:transition"].fillna("(kosong)").astype(str).str.strip())
            .groupby(["concept:name", "_lc"], sort=False)
            .size()
        )
        temp: dict[str, list[str]] = {}
        for (act, lc_val), cnt in lc_counts.items():
            temp.setdefault(str(act), []).append(f"{lc_val}: {format_int_id(int(cnt))}")
        lc_breakdown = {k: ", ".join(v) for k, v in temp.items()}

    rows = []
    for act, ev_cnt in sorted(act_freq_dict.items(), key=lambda x: (-x[1], x[0])):
        case_cnt = int(act_case_counts.get(act, 0))
        pct_cases = (case_cnt / log.total_cases * 100.0) if log.total_cases > 0 else 0.0
        row = {
            "Aktivitas": str(act),
            "Event": int(ev_cnt),
            "Case": case_cnt,
            "% Case": round(pct_cases, 2),
        }
        if has_lc:
            row["Lifecycle"] = lc_breakdown.get(str(act), "-")
        rows.append(row)

    activity_df = pd.DataFrame(rows)

    start_time = df["time:timestamp"].min() if len(df) > 0 else None
    end_time = df["time:timestamp"].max() if len(df) > 0 else None

    return OverviewStats(
        total_cases=log.total_cases,
        total_events=log.total_events,
        total_activities=len(act_freq_dict),
        start_time=start_time,
        end_time=end_time,
        mean_duration_days=mean_sec / 86400.0,
        median_duration_days=median_sec / 86400.0,
        mean_duration_hours=mean_sec / 3600.0,
        median_duration_hours=median_sec / 3600.0,
        activity_df=activity_df,
        case_durations_df=cd.copy(),
    )
