"""Data models for the BPIC17 Event Log Analyzer."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import pandas as pd


@dataclass
class ValidationInfo:
    """Validation results for an imported XES event log."""

    has_case_id: bool
    has_activity: bool
    has_timestamp: bool
    has_lifecycle: bool
    lifecycle_values: list[str] = field(default_factory=list)
    has_resource: bool = False
    resource_count: int = 0
    missing_resource_events: int = 0
    all_attributes: list[tuple[str, str, int]] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def is_valid(self) -> bool:
        return self.has_case_id and self.has_activity and self.has_timestamp and not self.errors


@dataclass
class EventLogData:
    """Loaded and indexed event log ready for fast, consistent case-level analysis."""

    file_path: str
    file_name: str
    file_size_bytes: int
    load_seconds: float
    df: pd.DataFrame
    case_durations_df: pd.DataFrame
    case_slices: dict[str, tuple[int, int]]
    case_meta: dict[str, tuple[int, pd.Timestamp, pd.Timestamp, float]]
    total_cases: int
    total_events: int
    validation: ValidationInfo
    ordering_policy: str
    loaded_at: str

    def get_case_trace(self, case_id: str) -> pd.DataFrame:
        """Return ordered events for a single case in O(1) slice time (zero-copy view)."""
        bounds = self.case_slices.get(case_id)
        if bounds is None:
            return self.df.iloc[0:0]
        start, end = bounds
        return self.df.iloc[start:end]


@dataclass
class OverviewStats:
    """Basic event log statistics (F02)."""

    total_cases: int
    total_events: int
    total_activities: int
    start_time: pd.Timestamp | None
    end_time: pd.Timestamp | None
    mean_duration_days: float
    median_duration_days: float
    mean_duration_hours: float
    median_duration_hours: float
    activity_df: pd.DataFrame
    case_durations_df: pd.DataFrame


@dataclass
class AnalysisResult:
    """Unified output structure for every exercise analysis (11.7 A-E, 11.15, 11.18, 11.22)."""

    code: str
    group: str
    short_label: str
    title: str
    question_text: str
    primary_value_display: str
    primary_unit: str
    secondary_display: str
    metrics: dict[str, Any]
    rule_description: str
    denominator: int
    parameters: dict[str, Any]
    is_exploration: bool
    cases_df: pd.DataFrame
    trigger_indices: dict[str, set[int]]
    evidence_df: pd.DataFrame
    extra_notes: str = ""
    elapsed_seconds: float = 0.0


def format_int_id(value: int) -> str:
    """Format integer with Indonesian thousand separator (dot)."""
    return f"{int(value):,}".replace(",", ".")


def format_float_id(value: float, decimals: int = 1) -> str:
    """Format float with Indonesian thousand separator (dot) and decimal comma."""
    formatted = f"{float(value):,.{decimals}f}"
    return formatted.replace(",", "_").replace(".", ",").replace("_", ".")
