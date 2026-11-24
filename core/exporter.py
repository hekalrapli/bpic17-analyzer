"""F07: CSV export with structured answer summary, case list, evidence, and metadata."""

from __future__ import annotations

import csv
import os
import sys
from datetime import datetime

import pandas as pd
import pm4py

from core.engine import QUESTION_ORDER
from core.models import AnalysisResult, EventLogData


def _safe_slug(code: str) -> str:
    return code.lower().replace(" ", "_").replace(".", "_")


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
    """Build structured answer rows (case count, cycle time, percentage, rule) for per-question CSV."""
    m = result.metrics
    rows: list[tuple[str, str]] = [
        ("Kode Soal", result.code),
        ("Judul", result.title),
        ("Mode", "Eksplorasi" if result.is_exploration else "Soal Wajib"),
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
    """Export summary table of all executed exercises to jawaban_ringkas.csv."""
    rows = []
    for code in QUESTION_ORDER:
        res = results.get(code)
        if res is None:
            continue
        m = res.metrics
        rows.append(
            {
                "Kode": res.code,
                "Kelompok": res.group,
                "Pertanyaan": res.question_text,
                "Mode": "Eksplorasi" if res.is_exploration else "Soal Wajib",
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
    """Export structured answer summary + case list (and optionally evidence) for a single exercise."""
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


def export_batch(
    output_dir: str,
    log: EventLogData,
    results: dict[str, AnalysisResult],
    export_summary: bool = True,
    export_cases: bool = True,
    export_evidence: bool = False,
) -> list[str]:
    """Export selected CSV artifacts into output_dir and return list of created paths."""
    os.makedirs(output_dir, exist_ok=True)
    written: list[str] = []

    if export_summary:
        written.append(export_summary_csv(output_dir, log, results))

    for code in QUESTION_ORDER:
        res = results.get(code)
        if res is None:
            continue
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

    return written
