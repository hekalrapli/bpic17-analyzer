"""Data models for the Process Mining Analyzer (Tahap 1 & Tahap 2)."""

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
    """Loaded and indexed event log ready for fast, consistent case-level analysis & discovery."""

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

    def get_clean_pm4py_df(self, max_cases: int | None = None) -> pd.DataFrame:
        """Return a clean DataFrame without internal helper columns, optionally limited to first N cases."""
        cols = [c for c in self.df.columns if not c.startswith("_")]
        if max_cases is None or max_cases <= 0 or max_cases >= self.total_cases:
            return self.df[cols].copy()
        selected_ids = self.case_durations_df["case_id"].iloc[:max_cases].tolist()
        selected_set = set(selected_ids)
        return self.df.loc[self.df["case:concept:name"].isin(selected_set), cols].copy()

    def get_unique_activities(self) -> list[str]:
        """Return sorted unique activity names present in the loaded event log."""
        if self.df.empty:
            return []
        vals = self.df["concept:name"].dropna().astype(str).unique().tolist()
        return sorted(vals)


@dataclass
class OverviewStats:
    """Basic event log statistics (F02 / F08)."""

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
    """Unified output structure for filter & exercise analyses."""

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
    filter_type: str = ""


@dataclass
class MetricValue:
    """Single evaluated metric value with explicit N/A failure tracking (never substitutes 0)."""

    name: str
    value: float | None = None
    status: str = "N/A"  # "OK", "N/A"
    display: str = "N/A"
    detail: str = ""
    error: str = ""
    elapsed_seconds: float = 0.0


@dataclass
class SoundnessResult:
    """Result of pm4py.check_soundness(net, im, fm) with explicit Sound / Not Sound / N/A status."""

    status: str = "N/A"  # "Sound", "Not Sound", "N/A"
    is_sound: bool | None = None
    diagnostics: list[str] = field(default_factory=list)
    reason: str = ""
    elapsed_seconds: float = 0.0
    timed_out: bool = False


@dataclass
class DiscoveryResult:
    """Result of process discovery (F09) for a single model (Alpha Miner or Inductive Miner)."""

    algorithm_key: str  # "alpha" or "inductive"
    algorithm_name: str  # "Alpha Miner" or "Inductive Miner"
    parameters: dict[str, Any]
    pm4py_version: str
    log_file_name: str
    subset_label: str  # "Seluruh log" or "Subset (N case pertama)"
    evaluated_cases: int
    evaluated_events: int
    evaluated_activities: int
    discovery_seconds: float  # Strictly discovery time (excluding import & render)
    net: Any  # pm4py PetriNet
    initial_marking: Any  # pm4py Marking
    final_marking: Any  # pm4py Marking
    place_count: int
    transition_count: int
    visible_transition_count: int
    silent_transition_count: int
    arc_count: int
    initial_marking_text: str
    final_marking_text: str
    created_at: str
    max_cases: int | None = None


@dataclass
class EvaluationResult:
    """Result of correctness (F11) and 4 quality dimensions (F12) for a discovered Petri net."""

    discovery: DiscoveryResult
    soundness: SoundnessResult
    fitness: MetricValue
    precision: MetricValue
    generalization: MetricValue
    simplicity: MetricValue
    total_eval_seconds: float = 0.0
    pm4py_version: str = ""
    evaluated_at: str = ""


def format_int_id(value: int) -> str:
    """Format integer with Indonesian thousand separator (dot)."""
    return f"{int(value):,}".replace(",", ".")


def format_float_id(value: float, decimals: int = 1) -> str:
    """Format float with Indonesian thousand separator (dot) and decimal comma."""
    formatted = f"{float(value):,.{decimals}f}"
    return formatted.replace(",", "_").replace(".", ",").replace("_", ".")
