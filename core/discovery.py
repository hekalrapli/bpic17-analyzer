"""F09, F11, F12: Process Discovery (Alpha & Inductive Miner), Soundness, and 4 Quality Metrics via PM4Py.

Strictly invokes PM4Py built-in functions with default evaluation parameters:
  - pm4py.discover_petri_net_alpha(log)
  - pm4py.discover_petri_net_inductive(log, noise_threshold=...)
  - pm4py.check_soundness(net, im, fm)
  - pm4py.fitness_token_based_replay(log, net, im, fm)  -> log_fitness
  - pm4py.precision_token_based_replay(log, net, im, fm)
  - pm4py.generalization_tbr(log, net, im, fm)
  - pm4py.simplicity_petri_net(net, im, fm)
"""

from __future__ import annotations

import math
import os
import pickle
import subprocess
import sys
import tempfile
import time
import warnings
from datetime import datetime
from typing import Any

import pm4py

from core.loader import CancelCheck, LoadCancelledError, ProgressCallback
from core.models import (
    DiscoveryResult,
    EvaluationResult,
    EventLogData,
    MetricValue,
    SoundnessResult,
    format_float_id,
    format_int_id,
)

ALGORITHMS: list[tuple[str, str]] = [
    ("alpha", "Alpha Miner"),
    ("inductive", "Inductive Miner"),
]


def _ensure_streams() -> None:
    """Prevent tqdm inside PM4Py from crashing under pythonw.exe (no console)."""
    if sys.stdout is None:
        sys.stdout = open(os.devnull, "w", encoding="utf-8")
    if sys.stderr is None:
        sys.stderr = open(os.devnull, "w", encoding="utf-8")


def format_marking(marking: Any) -> str:
    """Format a PM4Py Marking cleanly, e.g. '{start: 1}'."""
    if not marking:
        return "{}"
    items = sorted(((str(p.name), int(cnt)) for p, cnt in marking.items()), key=lambda x: x[0])
    return "{" + ", ".join(f"{name}: {cnt}" for name, cnt in items) + "}"


def parse_soundness_output(raw: Any) -> tuple[bool | None, list[str]]:
    """Safely parse pm4py.check_soundness return value across PM4Py versions.

    IMPORTANT: On PM4Py 2.x, check_soundness returns a tuple `(is_sound: bool, diagnostics: dict)`.
    We MUST extract `raw[0]` rather than evaluating `bool(raw)` (a non-empty tuple is always True!).
    """
    is_sound: bool | None = None
    diagnostics: list[str] = []

    if isinstance(raw, bool):
        is_sound = raw
    elif isinstance(raw, tuple) and len(raw) >= 1:
        first = raw[0]
        if isinstance(first, bool):
            is_sound = first
        elif first is not None:
            is_sound = bool(first)
        if len(raw) >= 2 and isinstance(raw[1], dict):
            diag_dict = raw[1]
            # Extract diagnostic_messages whether keyed by string or WOFLAN Outputs enum
            for k, v in diag_dict.items():
                k_name = getattr(k, "value", str(k))
                if k_name == "diagnostic_messages" and isinstance(v, (list, tuple)):
                    diagnostics.extend(str(msg) for msg in v if str(msg).strip())
            # Add structured details if present and helpful
            for k, v in diag_dict.items():
                k_name = getattr(k, "value", str(k))
                if k_name == "dead_tasks" and v:
                    diagnostics.append(f"Dead tasks terdeteksi: {len(v)} transisi.")
                elif k_name == "uncovered_places_s_component" and v:
                    diagnostics.append(
                        f"Place tidak tercakup S-component: {len(v)} place."
                    )
                elif k_name == "locking_scenarios" and v:
                    diagnostics.append(f"Skenario deadlock/livelock ditemukan: {len(v)}.")
    return is_sound, diagnostics


def run_discovery(
    log: EventLogData,
    algorithm_key: str,
    noise_threshold: float = 0.0,
    max_cases: int | None = None,
    progress_cb: ProgressCallback | None = None,
    cancel_check: CancelCheck | None = None,
) -> DiscoveryResult:
    """Execute Alpha Miner or Inductive Miner via PM4Py on the active event log."""
    if log is None:
        raise RuntimeError("Belum ada event log yang dimuat.")
    if cancel_check and cancel_check():
        raise LoadCancelledError("Proses discovery dibatalkan.")

    _ensure_streams()

    algo = algorithm_key.strip().lower()
    if algo not in ("alpha", "inductive"):
        raise ValueError(f"Algoritma discovery tidak dikenal: {algorithm_key}")

    if progress_cb:
        progress_cb(15, "Menyiapkan event log untuk discovery…")

    use_subset = max_cases is not None and 0 < int(max_cases) < log.total_cases
    df = log.get_clean_pm4py_df(max_cases=int(max_cases) if use_subset else None)
    eval_cases = int(df["case:concept:name"].nunique())
    eval_events = int(len(df))
    eval_acts = int(df["concept:name"].nunique())
    subset_label = (
        f"Subset ({format_int_id(eval_cases)} case pertama)"
        if use_subset
        else "Seluruh log"
    )

    if cancel_check and cancel_check():
        raise LoadCancelledError("Proses discovery dibatalkan.")

    if algo == "alpha":
        algo_name = "Alpha Miner"
        params: dict[str, Any] = {}
        if progress_cb:
            progress_cb(45, "Menjalankan Alpha Miner (PM4Py)…")
        t0 = time.perf_counter()
        net, im, fm = pm4py.discover_petri_net_alpha(df)
        discovery_sec = time.perf_counter() - t0
    else:
        nt = max(0.0, min(1.0, float(noise_threshold)))
        algo_name = "Inductive Miner"
        params = {"noise_threshold": nt}
        if progress_cb:
            progress_cb(45, f"Menjalankan Inductive Miner (noise_threshold={nt:.2f})…")
        t0 = time.perf_counter()
        net, im, fm = pm4py.discover_petri_net_inductive(df, noise_threshold=nt)
        discovery_sec = time.perf_counter() - t0

    if cancel_check and cancel_check():
        raise LoadCancelledError("Proses discovery dibatalkan.")

    if progress_cb:
        progress_cb(90, "Merangkum struktur Petri net dan marking…")

    vis_count = sum(1 for t in net.transitions if t.label is not None)
    tau_count = sum(1 for t in net.transitions if t.label is None)

    result = DiscoveryResult(
        algorithm_key=algo,
        algorithm_name=algo_name,
        parameters=params,
        pm4py_version=getattr(pm4py, "__version__", "unknown"),
        log_file_name=log.file_name,
        subset_label=subset_label,
        evaluated_cases=eval_cases,
        evaluated_events=eval_events,
        evaluated_activities=eval_acts,
        discovery_seconds=discovery_sec,
        net=net,
        initial_marking=im,
        final_marking=fm,
        place_count=len(net.places),
        transition_count=len(net.transitions),
        visible_transition_count=vis_count,
        silent_transition_count=tau_count,
        arc_count=len(net.arcs),
        initial_marking_text=format_marking(im),
        final_marking_text=format_marking(fm),
        created_at=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        max_cases=int(max_cases) if use_subset else None,
    )

    if progress_cb:
        progress_cb(100, f"{algo_name} selesai ({discovery_sec:.2f} detik).")
    return result


# Child-process helper script executed by evaluate_soundness so WOFLAN timeouts/cancellations
# terminate cleanly without leaking zombie CPU threads.
_SOUNDNESS_CHILD_CODE = r"""
import pickle, sys, warnings
warnings.filterwarnings("ignore")
import pm4py

in_path, out_path = sys.argv[1], sys.argv[2]
try:
    with open(in_path, "rb") as f:
        net, im, fm = pickle.load(f)
    raw = pm4py.check_soundness(net, im, fm)
    # Extract only pickle-safe primitives (bool + list[str]) to avoid graph serialization issues
    is_sound = None
    diagnostics = []
    if isinstance(raw, bool):
        is_sound = raw
    elif isinstance(raw, tuple) and len(raw) >= 1:
        is_sound = bool(raw[0]) if raw[0] is not None else None
        if len(raw) >= 2 and isinstance(raw[1], dict):
            d = raw[1]
            for k, v in d.items():
                kn = getattr(k, "value", str(k))
                if kn == "diagnostic_messages" and isinstance(v, (list, tuple)):
                    diagnostics.extend(str(x) for x in v if str(x).strip())
            for k, v in d.items():
                kn = getattr(k, "value", str(k))
                if kn == "dead_tasks" and v:
                    diagnostics.append(f"Dead tasks terdeteksi: {len(v)} transisi.")
                elif kn == "uncovered_places_s_component" and v:
                    diagnostics.append(f"Place tidak tercakup S-component: {len(v)} place.")
                elif kn == "locking_scenarios" and v:
                    diagnostics.append(f"Skenario deadlock/livelock ditemukan: {len(v)}.")
    payload = {"ok": True, "is_sound": is_sound, "diagnostics": diagnostics, "error": ""}
except Exception as exc:
    payload = {"ok": False, "is_sound": None, "diagnostics": [], "error": f"{type(exc).__name__}: {exc}"}

with open(out_path, "wb") as f:
    pickle.dump(payload, f)
"""


def _resolve_python_executable() -> str:
    """Return python.exe (rather than pythonw.exe) if available for clean subprocess execution."""
    exe = sys.executable
    if exe.lower().endswith("pythonw.exe"):
        candidate = exe[:-11] + "python.exe"
        if os.path.isfile(candidate):
            return candidate
    return exe


def evaluate_soundness(
    discovery: DiscoveryResult,
    timeout_seconds: float = 30.0,
    cancel_check: CancelCheck | None = None,
    use_subprocess: bool = True,
) -> SoundnessResult:
    """Check soundness via pm4py.check_soundness(net, im, fm) with safe tuple parsing & timeout."""
    t0 = time.perf_counter()

    if not use_subprocess:
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                raw = pm4py.check_soundness(
                    discovery.net, discovery.initial_marking, discovery.final_marking
                )
            is_sound, diagnostics = parse_soundness_output(raw)
            elapsed = time.perf_counter() - t0
            if is_sound is True:
                return SoundnessResult(
                    status="Sound",
                    is_sound=True,
                    diagnostics=diagnostics,
                    reason="; ".join(diagnostics) if diagnostics else "Model adalah Workflow Net yang sound (WOFLAN).",
                    elapsed_seconds=elapsed,
                )
            if is_sound is False:
                return SoundnessResult(
                    status="Not Sound",
                    is_sound=False,
                    diagnostics=diagnostics,
                    reason="; ".join(diagnostics) if diagnostics else "Model tidak memenuhi syarat soundness WF-net (WOFLAN).",
                    elapsed_seconds=elapsed,
                )
            return SoundnessResult(
                status="N/A",
                is_sound=None,
                diagnostics=diagnostics,
                reason="Hasil pemeriksaan check_soundness tidak dapat ditentukan.",
                elapsed_seconds=elapsed,
            )
        except Exception as exc:
            return SoundnessResult(
                status="N/A",
                is_sound=None,
                diagnostics=[],
                reason=f"Pemeriksaan check_soundness gagal: {type(exc).__name__}: {exc}",
                elapsed_seconds=time.perf_counter() - t0,
            )

    # Subprocess execution: allows hard timeout & user cancellation if WOFLAN hits state-space explosion
    in_fd, in_path = tempfile.mkstemp(prefix="pm_snd_in_", suffix=".pkl")
    out_fd, out_path = tempfile.mkstemp(prefix="pm_snd_out_", suffix=".pkl")
    os.close(in_fd)
    os.close(out_fd)

    proc: subprocess.Popen | None = None
    try:
        with open(in_path, "wb") as f:
            pickle.dump((discovery.net, discovery.initial_marking, discovery.final_marking), f)

        kwargs: dict[str, Any] = {
            "stdout": subprocess.DEVNULL,
            "stderr": subprocess.DEVNULL,
        }
        if os.name == "nt":
            kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)

        proc = subprocess.Popen(
            [_resolve_python_executable(), "-c", _SOUNDNESS_CHILD_CODE, in_path, out_path],
            **kwargs,
        )

        deadline = time.perf_counter() + max(5.0, float(timeout_seconds))
        while proc.poll() is None:
            if cancel_check and cancel_check():
                proc.kill()
                proc.wait(timeout=3)
                raise LoadCancelledError("Evaluasi model dibatalkan oleh pengguna.")
            if time.perf_counter() >= deadline:
                proc.kill()
                proc.wait(timeout=3)
                elapsed = time.perf_counter() - t0
                reason = (
                    f"Pemeriksaan pm4py.check_soundness (WOFLAN) melebihi batas waktu "
                    f"{int(timeout_seconds)} detik karena kompleksitas ruang keadaan "
                    f"(state-space explosion) pada model dengan {discovery.place_count} place, "
                    f"{discovery.transition_count} transisi ({discovery.silent_transition_count} senyap/tau), "
                    f"dan {discovery.arc_count} arc."
                )
                if discovery.algorithm_key == "inductive":
                    reason += (
                        " Catatan: Inductive Miner membangun Petri net dari Process Tree yang secara "
                        "konstruksi block-structured, namun verifikasi coverability graph WOFLAN "
                        "tidak selesai dalam batas waktu pada log ini."
                    )
                return SoundnessResult(
                    status="N/A",
                    is_sound=None,
                    diagnostics=[reason],
                    reason=reason,
                    elapsed_seconds=elapsed,
                    timed_out=True,
                )
            time.sleep(0.15)

        elapsed = time.perf_counter() - t0
        if not os.path.isfile(out_path) or os.path.getsize(out_path) == 0:
            return SoundnessResult(
                status="N/A",
                is_sound=None,
                diagnostics=[],
                reason=f"Subproses check_soundness berakhir tanpa output (exit code {proc.returncode}).",
                elapsed_seconds=elapsed,
            )

        with open(out_path, "rb") as f:
            payload = pickle.load(f)

        if not payload.get("ok"):
            err = payload.get("error") or "Kesalahan tidak diketahui."
            return SoundnessResult(
                status="N/A",
                is_sound=None,
                diagnostics=[],
                reason=f"pm4py.check_soundness gagal: {err}",
                elapsed_seconds=elapsed,
            )

        is_sound = payload.get("is_sound")
        diagnostics = payload.get("diagnostics") or []
        if is_sound is True:
            return SoundnessResult(
                status="Sound",
                is_sound=True,
                diagnostics=diagnostics,
                reason="; ".join(diagnostics) if diagnostics else "Model merupakan Workflow Net yang sound (WOFLAN).",
                elapsed_seconds=elapsed,
            )
        if is_sound is False:
            return SoundnessResult(
                status="Not Sound",
                is_sound=False,
                diagnostics=diagnostics,
                reason="; ".join(diagnostics) if diagnostics else "Model tidak memenuhi syarat soundness WF-net (WOFLAN).",
                elapsed_seconds=elapsed,
            )
        return SoundnessResult(
            status="N/A",
            is_sound=None,
            diagnostics=diagnostics,
            reason="Hasil pemeriksaan check_soundness tidak menghasilkan status Boolean.",
            elapsed_seconds=elapsed,
        )
    finally:
        if proc is not None and proc.poll() is None:
            try:
                proc.kill()
            except Exception:
                pass
        for p in (in_path, out_path):
            try:
                if os.path.exists(p):
                    os.remove(p)
            except Exception:
                pass


def _valid_float(val: Any) -> float | None:
    try:
        f = float(val)
        if math.isnan(f) or math.isinf(f):
            return None
        return f
    except Exception:
        return None


def evaluate_model(
    log: EventLogData,
    discovery: DiscoveryResult,
    soundness_timeout: float = 30.0,
    progress_cb: ProgressCallback | None = None,
    cancel_check: CancelCheck | None = None,
    use_soundness_subprocess: bool = True,
) -> EvaluationResult:
    """Run F11 (soundness) and F12 (fitness, precision, generalization, simplicity) via PM4Py defaults."""
    _ensure_streams()
    t_total = time.perf_counter()

    df = log.get_clean_pm4py_df(max_cases=discovery.max_cases)
    net = discovery.net
    im = discovery.initial_marking
    fm = discovery.final_marking

    # 1. Soundness (F11)
    if cancel_check and cancel_check():
        raise LoadCancelledError("Evaluasi dibatalkan oleh pengguna.")
    if progress_cb:
        progress_cb(10, "Memeriksa soundness model (pm4py.check_soundness)…")
    soundness = evaluate_soundness(
        discovery,
        timeout_seconds=soundness_timeout,
        cancel_check=cancel_check,
        use_subprocess=use_soundness_subprocess,
    )

    # 2. Fitness (F12 — pm4py.fitness_token_based_replay -> log_fitness)
    if cancel_check and cancel_check():
        raise LoadCancelledError("Evaluasi dibatalkan oleh pengguna.")
    if progress_cb:
        progress_cb(32, "Menghitung Fitness (token-based replay)…")
    t1 = time.perf_counter()
    try:
        fit_raw = pm4py.fitness_token_based_replay(df, net, im, fm)
        fit_val = _valid_float(fit_raw.get("log_fitness") if isinstance(fit_raw, dict) else fit_raw)
        if fit_val is None:
            raise ValueError(f"Nilai log_fitness tidak valid: {fit_raw}")
        perc_fit = _valid_float(fit_raw.get("percentage_of_fitting_traces") if isinstance(fit_raw, dict) else None)
        avg_trace = _valid_float(fit_raw.get("average_trace_fitness") if isinstance(fit_raw, dict) else None)
        parts = []
        if perc_fit is not None:
            parts.append(f"fitting traces: {format_float_id(perc_fit, 1)}%")
        if avg_trace is not None:
            parts.append(f"avg trace: {format_float_id(avg_trace, 4)}")
        fitness = MetricValue(
            name="Fitness",
            value=fit_val,
            status="OK",
            display=format_float_id(fit_val, 4),
            detail=" · ".join(parts),
            elapsed_seconds=time.perf_counter() - t1,
        )
    except Exception as exc:
        fitness = MetricValue(
            name="Fitness",
            value=None,
            status="N/A",
            display="N/A",
            error=f"{type(exc).__name__}: {exc}",
            elapsed_seconds=time.perf_counter() - t1,
        )

    # 3. Precision (F12 — pm4py.precision_token_based_replay)
    if cancel_check and cancel_check():
        raise LoadCancelledError("Evaluasi dibatalkan oleh pengguna.")
    if progress_cb:
        progress_cb(55, "Menghitung Precision (token-based replay — mungkin memakan beberapa detik)…")
    t1 = time.perf_counter()
    try:
        prec_raw = pm4py.precision_token_based_replay(df, net, im, fm)
        prec_val = _valid_float(prec_raw)
        if prec_val is None:
            raise ValueError(f"Nilai precision tidak valid: {prec_raw}")
        precision = MetricValue(
            name="Precision",
            value=prec_val,
            status="OK",
            display=format_float_id(prec_val, 4),
            detail="ETC precision (token-based replay)",
            elapsed_seconds=time.perf_counter() - t1,
        )
    except Exception as exc:
        precision = MetricValue(
            name="Precision",
            value=None,
            status="N/A",
            display="N/A",
            error=f"{type(exc).__name__}: {exc}",
            elapsed_seconds=time.perf_counter() - t1,
        )

    # 4. Generalization (F12 — pm4py.generalization_tbr)
    if cancel_check and cancel_check():
        raise LoadCancelledError("Evaluasi dibatalkan oleh pengguna.")
    if progress_cb:
        progress_cb(82, "Menghitung Generalization (TBR)…")
    t1 = time.perf_counter()
    try:
        gen_raw = pm4py.generalization_tbr(df, net, im, fm)
        gen_val = _valid_float(gen_raw)
        if gen_val is None:
            raise ValueError(f"Nilai generalization tidak valid: {gen_raw}")
        generalization = MetricValue(
            name="Generalization",
            value=gen_val,
            status="OK",
            display=format_float_id(gen_val, 4),
            detail="Token-based replay generalization",
            elapsed_seconds=time.perf_counter() - t1,
        )
    except Exception as exc:
        generalization = MetricValue(
            name="Generalization",
            value=None,
            status="N/A",
            display="N/A",
            error=f"{type(exc).__name__}: {exc}",
            elapsed_seconds=time.perf_counter() - t1,
        )

    # 5. Simplicity (F12 — pm4py.simplicity_petri_net)
    if cancel_check and cancel_check():
        raise LoadCancelledError("Evaluasi dibatalkan oleh pengguna.")
    if progress_cb:
        progress_cb(94, "Menghitung Simplicity (Petri net)…")
    t1 = time.perf_counter()
    try:
        simp_raw = pm4py.simplicity_petri_net(net, im, fm)
        simp_val = _valid_float(simp_raw)
        if simp_val is None:
            raise ValueError(f"Nilai simplicity tidak valid: {simp_raw}")
        simplicity = MetricValue(
            name="Simplicity",
            value=simp_val,
            status="OK",
            display=format_float_id(simp_val, 4),
            detail="Inverse arc degree (parameter default)",
            elapsed_seconds=time.perf_counter() - t1,
        )
    except Exception as exc:
        simplicity = MetricValue(
            name="Simplicity",
            value=None,
            status="N/A",
            display="N/A",
            error=f"{type(exc).__name__}: {exc}",
            elapsed_seconds=time.perf_counter() - t1,
        )

    total_sec = time.perf_counter() - t_total
    if progress_cb:
        progress_cb(100, f"Evaluasi selesai ({total_sec:.1f} detik).")

    return EvaluationResult(
        discovery=discovery,
        soundness=soundness,
        fitness=fitness,
        precision=precision,
        generalization=generalization,
        simplicity=simplicity,
        total_eval_seconds=total_sec,
        pm4py_version=getattr(pm4py, "__version__", "unknown"),
        evaluated_at=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    )


def summarize_evaluation_interpretation(ev: EvaluationResult) -> str:
    """Generate a concise, data-driven Indonesian interpretation of soundness & 4 quality metrics."""
    lines: list[str] = []
    algo = ev.discovery.algorithm_name

    # Soundness
    if ev.soundness.status == "Sound":
        lines.append(f"• Soundness (Sound): Model {algo} bebas deadlock/livelock dan selalu dapat mencapai final marking.")
    elif ev.soundness.status == "Not Sound":
        lines.append(f"• Soundness (Not Sound): Model {algo} belum memenuhi kriteria WF-net yang sound ({ev.soundness.reason}).")
    else:
        lines.append(f"• Soundness (N/A): {ev.soundness.reason}")

    # Fitness
    if ev.fitness.value is not None:
        v = ev.fitness.value
        lvl = "sangat tinggi (hampir semua/seluruh perilaku log dapat di-replay)" if v >= 0.9 else (
            "sedang (sebagian jejak membutuhkan token tambahan/sisa)" if v >= 0.6 else
            "rendah (banyak jejak log tidak dapat di-replay secara bersih oleh model)"
        )
        lines.append(f"• Fitness ({ev.fitness.display}): {lvl}.")
    else:
        lines.append(f"• Fitness (N/A): gagal dihitung ({ev.fitness.error}).")

    # Precision
    if ev.precision.value is not None:
        v = ev.precision.value
        lvl = "tinggi (model ketat, sedikit perilaku di luar log)" if v >= 0.75 else (
            "sedang (model masih mengizinkan sejumlah perilaku di luar log)" if v >= 0.45 else
            "rendah (model cenderung underfitting / terlalu longgar mengizinkan banyak jalur tambahan)"
        )
        lines.append(f"• Precision ({ev.precision.display}): {lvl}.")
    else:
        lines.append(f"• Precision (N/A): gagal dihitung ({ev.precision.error}).")

    # Generalization
    if ev.generalization.value is not None:
        v = ev.generalization.value
        lvl = "tinggi (bagian model sering dikunjungi ulang oleh banyak case)" if v >= 0.8 else (
            "sedang" if v >= 0.5 else "rendah (banyak bagian model jarang dikunjungi)"
        )
        lines.append(f"• Generalization ({ev.generalization.display}): {lvl}.")
    else:
        lines.append(f"• Generalization (N/A): gagal dihitung ({ev.generalization.error}).")

    # Simplicity
    if ev.simplicity.value is not None:
        v = ev.simplicity.value
        lvl = "cukup ringkas" if v >= 0.6 else "relatif kompleks berdasarkan rasio derajat arc"
        lines.append(
            f"• Simplicity ({ev.simplicity.display}): {lvl} "
            f"({ev.discovery.place_count} place, {ev.discovery.transition_count} transisi, {ev.discovery.arc_count} arc)."
        )
    else:
        lines.append(f"• Simplicity (N/A): gagal dihitung ({ev.simplicity.error}).")

    return "\n".join(lines)
