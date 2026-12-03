"""F07 & Stage 2: CSV export for filter analyses, case lists, evidence, and process discovery evaluations."""

from __future__ import annotations

import csv
import os
import re
import sys
from datetime import datetime

import pandas as pd
import pm4py

from core.engine import QUESTION_ORDER
from core.models import AnalysisResult, DiscoveryResult, EvaluationResult, EventLogData


def _safe_slug(code: str) -> str:
    slug = re.sub(r"[^a-zA-Z0-9]+", "_", code.strip().lower()).strip("_")
    return slug or "hasil"


def _ordered_result_keys(results: dict[str, AnalysisResult]) -> list[str]:
    """Return keys with Tahap 1 preset codes first in canonical order, followed by generic filters."""
    ordered = [c for c in QUESTION_ORDER if c in results]
    for k in results.keys():
        if k not in ordered:
            ordered.append(k)
    return ordered


def _write_csv_with_metadata(
    file_path: str,
    metadata_lines: list[tuple[str, str]],
    df: pd.DataFrame,
    summary_section: list[tuple[str, str]] | None = None,
    table_heading: str | None = None,
) -> None:
    """Write a UTF-8 BOM CSV with metadata, optional structured answer summary, and data table."""
    os.makedirs(os.path.dirname(os.path.abspath(file_path)), exist_ok=True)
    with open(file_path, "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f)
        for key, val in metadata_lines:
            writer.writerow([f"# {key}", str(val)])
        writer.writerow([])

        if summary_section:
            writer.writerow(["RINGKASAN JAWABAN", ""])
            writer.writerow(["Metrik", "Nilai"])
            for label, value in summary_section:
                writer.writerow([label, value])
            writer.writerow([])

        if table_heading:
            writer.writerow([table_heading])

        if df is not None and not df.empty:
            writer.writerow(list(df.columns))
            for row in df.itertuples(index=False, name=None):
                writer.writerow(list(row))
        elif df is not None:
            writer.writerow(list(df.columns))


def _common_metadata(log: EventLogData) -> list[tuple[str, str]]:
    return [
        ("File Log", log.file_name),
        ("Path File", log.file_path),
        ("Waktu Ekspor", datetime.now().strftime("%Y-%m-%d %H:%M:%S")),
        ("Total Case pada Log", str(log.total_cases)),
        ("Total Event pada Log", str(log.total_events)),
        ("Aturan Urutan Event", log.ordering_policy),
        ("Versi Python", sys.version.split()[0]),
        ("Versi PM4Py", getattr(pm4py, "__version__", "unknown")),
        ("Versi Pandas", pd.__version__),
    ]


def _question_summary_rows(result: AnalysisResult) -> list[tuple[str, str]]:
    """Build structured answer rows (case count, cycle time, percentage, rule) for per-filter CSV."""
    m = result.metrics
    rows: list[tuple[str, str]] = [
        ("Kode / Filter", result.code),
        ("Judul", result.title),
        ("Mode", "Eksplorasi" if result.is_exploration else result.group),
        ("Jawaban Utama", f"{result.primary_value_display} {result.primary_unit}"),
        ("Ringkasan", result.secondary_display),
    ]
    if "case_count" in m:
        rows.append(("Jumlah Case Terpilih", str(m["case_count"])))
    rows.append(("Total Case pada Log", str(result.denominator)))
    if "mean_cycle_time_days" in m:
        rows.append(("Rata-rata Cycle Time (hari)", f"{m['mean_cycle_time_days']:.4f}"))
    if "median_cycle_time_days" in m:
        rows.append(("Median Cycle Time (hari)", f"{m['median_cycle_time_days']:.4f}"))
    if "mean_cycle_time_hours" in m:
        rows.append(("Rata-rata Cycle Time (jam)", f"{m['mean_cycle_time_hours']:.4f}"))
    if "percentage" in m:
        rows.append(("Persentase (%)", f"{m['percentage']:.4f}"))
    rows.append(("Aturan Filter", result.rule_description))
    if result.parameters:
        param_str = ", ".join(f"{k}={v}" for k, v in result.parameters.items())
        rows.append(("Parameter", param_str))
    if result.extra_notes:
        rows.append(("Catatan", result.extra_notes))
    return rows


def export_summary_csv(
    output_dir: str,
    log: EventLogData,
    results: dict[str, AnalysisResult],
) -> str:
    """Export summary table of all executed filters/exercises to jawaban_ringkas.csv."""
    rows = []
    for code in _ordered_result_keys(results):
        res = results[code]
        m = res.metrics
        rows.append(
            {
                "Kode": res.code,
                "Kelompok": res.group,
                "Pertanyaan": res.question_text,
                "Mode": "Eksplorasi" if res.is_exploration else res.group,
                "Nilai Utama": res.primary_value_display,
                "Satuan": res.primary_unit,
                "Keterangan": res.secondary_display,
                "Jumlah Case": m.get("case_count", ""),
                "Rata-rata Cycle Time (hari)": (
                    f"{m['mean_cycle_time_days']:.4f}"
                    if "mean_cycle_time_days" in m
                    else ""
                ),
                "Persentase (%)": (
                    f"{m['percentage']:.4f}" if "percentage" in m else ""
                ),
                "Total Case pada Log": res.denominator,
                "Aturan Filter": res.rule_description,
                "Catatan Tambahan": res.extra_notes,
            }
        )

    summary_df = pd.DataFrame(rows)
    out_path = os.path.join(output_dir, "jawaban_ringkas.csv")
    _write_csv_with_metadata(out_path, _common_metadata(log), summary_df)
    return out_path


def export_single_question_csv(
    output_path: str,
    log: EventLogData,
    result: AnalysisResult,
    include_evidence: bool = False,
) -> list[str]:
    """Export structured answer summary + case list (and optionally evidence) for a single filter."""
    meta = _common_metadata(log)
    summary_rows = _question_summary_rows(result)

    _write_csv_with_metadata(
        output_path,
        meta,
        result.cases_df,
        summary_section=summary_rows,
        table_heading="DAFTAR CASE TERPILIH",
    )
    written = [output_path]

    if include_evidence and not result.evidence_df.empty:
        base, ext = os.path.splitext(output_path)
        ev_path = f"{base}_bukti{ext or '.csv'}"
        _write_csv_with_metadata(
            ev_path,
            meta,
            result.evidence_df,
            summary_section=summary_rows,
            table_heading="EVENT BUKTI",
        )
        written.append(ev_path)

    return written


def export_evaluation_csv(
    output_path: str,
    log: EventLogData,
    discovery: DiscoveryResult,
    evaluation: EvaluationResult | None = None,
) -> str:
    """Export Stage 2 discovery configuration, Petri net structure, soundness, and 4 quality metrics."""
    meta = _common_metadata(log)
    param_str = ", ".join(f"{k}={v}" for k, v in discovery.parameters.items()) if discovery.parameters else "default"
    rows: list[dict[str, str]] = [
        {"Komponen": "Algoritma", "Nilai": discovery.algorithm_name, "Keterangan": f"Parameter: {param_str}"},
        {"Komponen": "Cakupan Data", "Nilai": discovery.subset_label, "Keterangan": f"{discovery.evaluated_cases} case · {discovery.evaluated_events} event · {discovery.evaluated_activities} aktivitas"},
        {"Komponen": "Waktu Discovery (detik)", "Nilai": f"{discovery.discovery_seconds:.4f}", "Keterangan": "Tidak termasuk impor dan render"},
        {"Komponen": "Struktur Petri Net", "Nilai": f"{discovery.place_count} place, {discovery.transition_count} transisi, {discovery.arc_count} arc", "Keterangan": f"Visible: {discovery.visible_transition_count}, Silent (tau): {discovery.silent_transition_count}"},
        {"Komponen": "Initial Marking", "Nilai": discovery.initial_marking_text, "Keterangan": ""},
        {"Komponen": "Final Marking", "Nilai": discovery.final_marking_text, "Keterangan": ""},
    ]

    if evaluation is not None:
        snd = evaluation.soundness
        rows.append(
            {
                "Komponen": "Correctness · Soundness",
                "Nilai": snd.status,
                "Keterangan": snd.reason or "; ".join(snd.diagnostics) or f"Waktu: {snd.elapsed_seconds:.3f} dtk",
            }
        )
        for m in (evaluation.fitness, evaluation.precision, evaluation.generalization, evaluation.simplicity):
            val_str = f"{m.value:.6f}" if m.value is not None else "N/A"
            note = m.error if m.status == "N/A" else (m.detail or f"Waktu: {m.elapsed_seconds:.3f} dtk")
            rows.append({"Komponen": m.name, "Nilai": val_str, "Keterangan": note})

    df = pd.DataFrame(rows)
    _write_csv_with_metadata(output_path, meta, df, table_heading="HASIL DISCOVERY DAN EVALUASI MODEL")
    return output_path


def export_batch(
    output_dir: str,
    log: EventLogData,
    results: dict[str, AnalysisResult],
    export_summary: bool = True,
    export_cases: bool = True,
    export_evidence: bool = False,
    discovery: DiscoveryResult | None = None,
    evaluation: EvaluationResult | None = None,
    export_discovery: bool = False,
) -> list[str]:
    """Export selected CSV artifacts into output_dir and return list of created paths."""
    os.makedirs(output_dir, exist_ok=True)
    written: list[str] = []

    if export_summary and results:
        written.append(export_summary_csv(output_dir, log, results))

    for code in _ordered_result_keys(results):
        res = results[code]
        slug = _safe_slug(code)
        if export_cases:
            p = os.path.join(output_dir, f"case_{slug}.csv")
            written.extend(export_single_question_csv(p, log, res, include_evidence=False))
        if export_evidence and not res.evidence_df.empty:
            p_ev = os.path.join(output_dir, f"bukti_{slug}.csv")
            _write_csv_with_metadata(
                p_ev,
                _common_metadata(log),
                res.evidence_df,
                summary_section=_question_summary_rows(res),
                table_heading="EVENT BUKTI",
            )
            written.append(p_ev)

    if export_discovery and discovery is not None:
        slug = _safe_slug(discovery.algorithm_key)
        p_eval = os.path.join(output_dir, f"evaluasi_{slug}.csv")
        written.append(export_evaluation_csv(p_eval, log, discovery, evaluation))

    return written
