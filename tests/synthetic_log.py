"""Synthetic event log generator covering all 8 PDF edge cases + empty-resource check.

Can also be executed directly (`python -m tests.synthetic_log`) to generate
`tests/synthetic_edge_cases.xes` for live GUI demonstration (Lampiran A checklist).
"""

from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone

import pandas as pd
import pm4py


def build_synthetic_dataframe() -> pd.DataFrame:
    """Create a deterministic 10-case synthetic event log with known ground truth.

    Expected ground truth on this 10-case log:
      - Total cases (11.7 A): 10
      - 11.7 B (Mean cycle time): exact average of known case durations (in days)
      - 11.7 C (Contains O_Accepted): 4 cases -> Case_01, Case_03, Case_07, Case_08
        (Case_01 has O_Accepted twice, still counted ONCE!)
      - 11.7 D (Contains O_Refused): 1 case -> Case_03
        (Case_03 is in BOTH C and D!)
      - 11.7 E (Ends with O_Cancelled): 2 cases -> Case_08, Case_10
        (Case_02 and Case_07 have O_Cancelled in the middle, NOT at the end!)
      - 11.15 (W_Assess Potential Fraud complete >= 2): 3 cases -> Case_05, Case_06, Case_09
        (Case_04 has 2 schedule + 1 complete -> NOT included!)
      - 11.18 (Same non-empty resource complete >= 2): 1 case -> Case_06
        (Case_05 has different resources; Case_09 has 2 empty resources -> NOT included!)
      - 11.22 (O_Cancelled eventually followed by O_Accepted): 1 case -> Case_07 (10.0%)
        (Case_08 has O_Accepted BEFORE O_Cancelled -> NOT included!)
    """
    base = datetime(2026, 1, 1, 8, 0, 0, tzinfo=timezone.utc)
    rows: list[dict] = []

    def add_case(case_id: str, events: list[tuple[float, str, str, str | None]]) -> None:
        """events: list of (day_offset, activity, lifecycle, resource)."""
        for day_off, act, lc, res in events:
            rows.append(
                {
                    "case:concept:name": case_id,
                    "concept:name": act,
                    "time:timestamp": base + timedelta(days=day_off),
                    "lifecycle:transition": lc,
                    "org:resource": res if res is not None else "",
                }
            )

    # Case_01: O_Accepted appears TWICE (duration = 10 days). Must count as 1 case in 11.7 C.
    add_case(
        "Case_01_DoubleAccepted",
        [
            (0.0, "A_Create Application", "complete", "User_1"),
            (3.0, "O_Accepted", "complete", "User_2"),
            (6.0, "O_Accepted", "complete", "User_2"),
            (10.0, "A_Pending", "complete", "User_1"),
        ],
    )

    # Case_02: O_Cancelled in the MIDDLE, followed by another event (duration = 8 days).
    # Must NOT be counted in 11.7 E.
    add_case(
        "Case_02_CancelMiddle",
        [
            (0.0, "A_Create Application", "complete", "User_1"),
            (4.0, "O_Cancelled", "complete", "User_3"),
            (8.0, "W_Call after offers", "complete", "User_3"),
        ],
    )

    # Case_03: Has BOTH O_Refused and O_Accepted (duration = 12 days).
    # Must pass BOTH 11.7 C and 11.7 D (non-exclusive).
    add_case(
        "Case_03_RefusedAndAccepted",
        [
            (0.0, "A_Create Application", "complete", "User_1"),
            (5.0, "O_Refused", "complete", "User_4"),
            (9.0, "O_Accepted", "complete", "User_4"),
            (12.0, "A_Pending", "complete", "User_1"),
        ],
    )

    # Case_04: W_Assess Potential Fraud scheduled TWICE, completed ONLY ONCE (duration = 6 days).
    # Must NOT pass 11.15.
    add_case(
        "Case_04_FraudScheduledTwiceCompleteOnce",
        [
            (0.0, "A_Create Application", "complete", "User_1"),
            (1.0, "W_Assess Potential Fraud", "schedule", "User_5"),
            (2.0, "W_Assess Potential Fraud", "start", "User_5"),
            (3.0, "W_Assess Potential Fraud", "complete", "User_5"),
            (4.0, "W_Assess Potential Fraud", "schedule", "User_5"),
            (6.0, "A_Complete", "complete", "User_1"),
        ],
    )

    # Case_05: W_Assess Potential Fraud completed TWICE by DIFFERENT resources (duration = 14 days).
    # Passes 11.15, fails 11.18.
    add_case(
        "Case_05_FraudTwiceDiffResource",
        [
            (0.0, "A_Create Application", "complete", "User_1"),
            (3.0, "W_Assess Potential Fraud", "start", "User_A"),
            (5.0, "W_Assess Potential Fraud", "complete", "User_A"),
            (9.0, "W_Assess Potential Fraud", "start", "User_B"),
            (12.0, "W_Assess Potential Fraud", "complete", "User_B"),
            (14.0, "A_Complete", "complete", "User_1"),
        ],
    )

    # Case_06: W_Assess Potential Fraud completed TWICE by SAME resource User_A (duration = 20 days).
    # Passes BOTH 11.15 and 11.18.
    add_case(
        "Case_06_FraudTwiceSameResource",
        [
            (0.0, "A_Create Application", "complete", "User_1"),
            (2.0, "W_Assess Potential Fraud", "schedule", "User_A"),
            (5.0, "W_Assess Potential Fraud", "complete", "User_A"),
            (11.0, "W_Assess Potential Fraud", "start", "User_A"),
            (15.0, "W_Assess Potential Fraud", "complete", "User_A"),
            (20.0, "A_Complete", "complete", "User_1"),
        ],
    )

    # Case_07: O_Cancelled followed by OTHER activity then O_Accepted (duration = 16 days).
    # Passes 11.22 (non-adjacent) and 11.7 C; fails 11.7 E.
    add_case(
        "Case_07_CancelEventuallyAccept",
        [
            (0.0, "A_Create Application", "complete", "User_1"),
            (4.0, "O_Cancelled", "complete", "User_2"),
            (8.0, "O_Create Offer", "complete", "User_2"),
            (12.0, "O_Accepted", "complete", "User_2"),
            (16.0, "A_Pending", "complete", "User_1"),
        ],
    )

    # Case_08: O_Accepted BEFORE O_Cancelled, ending with O_Cancelled (duration = 18 days).
    # Fails 11.22; passes 11.7 C and 11.7 E.
    add_case(
        "Case_08_AcceptBeforeCancelEnd",
        [
            (0.0, "A_Create Application", "complete", "User_1"),
            (6.0, "O_Accepted", "complete", "User_3"),
            (12.0, "W_Validate application", "complete", "User_3"),
            (18.0, "O_Cancelled", "complete", "User_3"),
        ],
    )

    # Case_09: W_Assess Potential Fraud completed TWICE with EMPTY resources (duration = 4 days).
    # Passes 11.15; MUST FAIL 11.18 (empty != same resource!).
    add_case(
        "Case_09_FraudTwiceEmptyResource",
        [
            (0.0, "A_Create Application", "complete", "User_1"),
            (1.0, "W_Assess Potential Fraud", "complete", ""),
            (3.0, "W_Assess Potential Fraud", "complete", None),
            (4.0, "A_Complete", "complete", "User_1"),
        ],
    )

    # Case_10: Pure canceled case ending with O_Cancelled (duration = 2 days).
    # Passes 11.7 E only.
    add_case(
        "Case_10_PureCanceledEnd",
        [
            (0.0, "A_Create Application", "complete", "User_1"),
            (2.0, "O_Cancelled", "complete", "User_6"),
        ],
    )

    df = pd.DataFrame(rows)
    df["time:timestamp"] = pd.to_datetime(df["time:timestamp"], utc=True)
    return df


def write_synthetic_xes(output_path: str) -> str:
    """Write the synthetic edge-case event log to an XES file via PM4Py."""
    df = build_synthetic_dataframe()
    os.makedirs(os.path.dirname(os.path.abspath(output_path)), exist_ok=True)
    pm4py.write_xes(df, output_path)
    return output_path


if __name__ == "__main__":
    here = os.path.dirname(os.path.abspath(__file__))
    out = os.path.join(here, "synthetic_edge_cases.xes")
    write_synthetic_xes(out)
    print(f"Synthetic XES generated at: {out}")
