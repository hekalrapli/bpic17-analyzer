"""Main desktop window implementing the 6-page general-purpose Process Mining Analyzer."""

from __future__ import annotations

import os

from PySide6.QtCore import QSize, Qt, QThreadPool
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from core.discovery import evaluate_model, run_discovery
from core.engine import AnalysisEngine
from core.exporter import export_batch, export_evaluation_csv, export_single_question_csv
from core.loader import load_xes_file
from core.models import (
    AnalysisResult,
    DiscoveryResult,
    EvaluationResult,
    EventLogData,
    OverviewStats,
    format_int_id,
)
from core.overview import compute_overview
from gui.dialog_about import AboutDialog
from gui.icons import make_nav_icon
from gui.page_data import DataPage
from gui.page_discovery import DiscoveryPage
from gui.page_ekspor import EksporPage
from gui.page_filter import FilterPage
from gui.page_kasus import KasusPage
from gui.page_overview import OverviewPage
from gui.workers import FunctionWorker


class MainWindow(QMainWindow):
    """Main desktop window: Data · Ringkasan · Filter & Analisis · Discovery & Evaluasi · Kasus · Ekspor."""

    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("Process Mining Analyzer — Tahap 1 & Tahap 2")
        self.resize(1320, 820)
        self.setMinimumSize(1060, 680)

        self.engine = AnalysisEngine()
        self.thread_pool = QThreadPool.globalInstance()
        self._active_worker: FunctionWorker | None = None

        central = QWidget()
        central.setObjectName("centralRoot")
        central.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setCentralWidget(central)

        outer_lay = QVBoxLayout(central)
        outer_lay.setContentsMargins(0, 0, 0, 0)
        outer_lay.setSpacing(0)

        shell = QFrame()
        shell.setObjectName("appShell")
        shell.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        shell_lay = QHBoxLayout(shell)
        shell_lay.setContentsMargins(0, 0, 0, 0)
        shell_lay.setSpacing(0)
        outer_lay.addWidget(shell)

        # ---- Left Sidebar (224px fixed) ----
        sidebar = QFrame()
        sidebar.setObjectName("sidebar")
        sidebar.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        sidebar.setFixedWidth(224)
        sb_lay = QVBoxLayout(sidebar)
        sb_lay.setContentsMargins(12, 16, 12, 12)
        sb_lay.setSpacing(2)

        app_title = QLabel("Process Mining")
        app_title.setObjectName("appTitle")
        app_title.setContentsMargins(10, 4, 10, 14)
        sb_lay.addWidget(app_title)

        self._nav_buttons: list[QPushButton] = []
        nav_items = [
            ("Data", "data"),
            ("Ringkasan", "ringkasan"),
            ("Filter && Analisis", "filter"),
            ("Discovery && Evaluasi", "discovery"),
            ("Kasus", "kasus"),
            ("Ekspor", "ekspor"),
        ]
        for idx, (text, icon_key) in enumerate(nav_items):
            btn = QPushButton(text)
            btn.setProperty("navItem", "true")
            btn.setCheckable(True)
            btn.setIcon(make_nav_icon(icon_key, size=16))
            btn.setIconSize(QSize(16, 16))
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(lambda _checked=False, i=idx: self.switch_page(i))
            sb_lay.addWidget(btn)
            self._nav_buttons.append(btn)

        sb_lay.addStretch()

        self.btn_about = QPushButton("Tentang")
        self.btn_about.setObjectName("aboutBtn")
        self.btn_about.setProperty("navItem", "true")
        self.btn_about.setIcon(make_nav_icon("tentang", size=16))
        self.btn_about.setIconSize(QSize(16, 16))
        self.btn_about.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_about.clicked.connect(self._show_about)
        sb_lay.addWidget(self.btn_about)
        shell_lay.addWidget(sidebar)

        # ---- Right Content Area + Status Bar ----
        content_area = QWidget()
        content_area.setObjectName("contentArea")
        content_area.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        content_lay = QVBoxLayout(content_area)
        content_lay.setContentsMargins(0, 0, 0, 0)
        content_lay.setSpacing(0)

        self.stack = QStackedWidget()
        self.stack.setObjectName("pageStack")
        self.page_data = DataPage()
        self.page_overview = OverviewPage()
        self.page_filter = FilterPage()
        self.page_discovery = DiscoveryPage()
        self.page_kasus = KasusPage()
        self.page_ekspor = EksporPage()

        self.stack.addWidget(self.page_data)       # 0
        self.stack.addWidget(self.page_overview)   # 1
        self.stack.addWidget(self.page_filter)     # 2
        self.stack.addWidget(self.page_discovery)  # 3
        self.stack.addWidget(self.page_kasus)      # 4
        self.stack.addWidget(self.page_ekspor)     # 5
        content_lay.addWidget(self.stack, stretch=1)

        status_bar = QWidget()
        status_bar.setObjectName("statusBar")
        status_bar.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        status_bar.setFixedHeight(36)
        st_lay = QHBoxLayout(status_bar)
        st_lay.setContentsMargins(24, 0, 24, 0)
        st_lay.setSpacing(12)

        self.lbl_file_info = QLabel("Belum ada file")
        self.lbl_file_info.setProperty("role", "metaMuted")
        st_lay.addWidget(self.lbl_file_info)
        st_lay.addStretch()

        self.lbl_status = QLabel("Siap")
        self.lbl_status.setProperty("role", "metaMuted")
        st_lay.addWidget(self.lbl_status)

        self.progress_bar = QProgressBar()
        self.progress_bar.setFixedWidth(160)
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setTextVisible(False)
        self.progress_bar.setVisible(False)
        st_lay.addWidget(self.progress_bar)

        self.btn_cancel = QPushButton("Batal")
        self.btn_cancel.setProperty("link", "true")
        self.btn_cancel.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_cancel.setVisible(False)
        self.btn_cancel.clicked.connect(self._cancel_active_task)
        st_lay.addWidget(self.btn_cancel)
        content_lay.addWidget(status_bar)

        shell_lay.addWidget(content_area, stretch=1)

        # ---- Wire signals ----
        self.page_data.file_selected.connect(self._start_load_file)
        self.page_overview.open_case_requested.connect(self._open_case_from_overview)

        self.page_filter.run_filter_requested.connect(self._start_run_filter)
        self.page_filter.run_preset_requested.connect(self._start_run_preset)
        self.page_filter.run_all_presets_requested.connect(self._start_run_all_presets)
        self.page_filter.reset_results_requested.connect(self._reset_results)
        self.page_filter.export_single_requested.connect(self._export_single_filter)
        self.page_filter.open_in_explorer_requested.connect(self._open_case_from_filter)

        self.page_discovery.discover_requested.connect(self._start_discovery)
        self.page_discovery.evaluate_requested.connect(self._start_evaluation)
        self.page_discovery.reset_requested.connect(self._reset_discovery)
        self.page_discovery.export_eval_csv_requested.connect(self._export_eval_csv)

        self.page_ekspor.export_requested.connect(self._export_batch)

        # ---- Keyboard shortcuts ----
        QShortcut(QKeySequence("Ctrl+O"), self, self.page_data._open_file_dialog)
        QShortcut(QKeySequence("Ctrl+E"), self, lambda: self.switch_page(5))
        for idx in range(6):
            QShortcut(QKeySequence(f"Ctrl+{idx + 1}"), self, lambda i=idx: self.switch_page(i))

        self.switch_page(0)

    def switch_page(self, index: int) -> None:
        self.stack.setCurrentIndex(index)
        for i, btn in enumerate(self._nav_buttons):
            btn.setChecked(i == index)

    def _set_busy(self, busy: bool, message: str = "Siap", indeterminate: bool = False) -> None:
        self.page_data.set_busy(busy)
        self.page_filter.set_busy(busy)
        self.page_discovery.set_busy(busy)
        self.lbl_status.setText(message)
        self.progress_bar.setVisible(busy)
        self.btn_cancel.setVisible(busy)
        if busy:
            if indeterminate:
                self.progress_bar.setRange(0, 0)
            else:
                self.progress_bar.setRange(0, 100)
                self.progress_bar.setValue(0)
        else:
            self._active_worker = None

    def _cancel_active_task(self) -> None:
        if self._active_worker is not None:
            self._active_worker.cancel()
            self.lbl_status.setText("Membatalkan…")
            self.btn_cancel.setEnabled(False)

    def _on_progress(self, pct: int, msg: str) -> None:
        self.lbl_status.setText(msg)
        if pct <= 0:
            self.progress_bar.setRange(0, 0)
        else:
            self.progress_bar.setRange(0, 100)
            self.progress_bar.setValue(min(100, pct))

    def _refresh_export_page(self) -> None:
        self.page_ekspor.set_state(
            self.engine.log,
            self.engine.results,
            discovery=self.engine.active_discovery,
            evaluation=self.engine.active_evaluation,
        )

    # ---- Loading XES (F01 / F08) ----
    def _load_and_prepare(self, file_path: str, progress_cb=None, cancel_check=None):
        log = load_xes_file(file_path, progress_cb=progress_cb, cancel_check=cancel_check)
        if progress_cb:
            progress_cb(94, "Menghitung statistik ringkasan log…")
        overview = compute_overview(log)
        if progress_cb:
            progress_cb(100, "Siap dianalisis.")
        return (log, overview)

    def _start_load_file(self, file_path: str) -> None:
        if self._active_worker is not None:
            return
        self.page_data.clear_error()
        self.btn_cancel.setEnabled(True)
        self._set_busy(True, f"Membaca {os.path.basename(file_path)}…", indeterminate=True)

        worker = FunctionWorker(self._load_and_prepare, file_path, pass_progress=True)
        worker.signals.progress.connect(self._on_progress)
        worker.signals.finished.connect(self._on_load_finished)
        worker.signals.error.connect(self._on_load_error)
        worker.signals.cancelled.connect(self._on_task_cancelled)
        self._active_worker = worker
        self.thread_pool.start(worker)

    def _on_load_finished(self, payload: tuple[EventLogData, OverviewStats] | EventLogData) -> None:
        if isinstance(payload, tuple):
            log, overview = payload
            overview = self.engine.set_log(log, precomputed_overview=overview)
        else:
            log = payload
            overview = self.engine.set_log(log)

        self.page_data.set_log(log)
        self.page_overview.set_overview(overview)
        self.page_filter.set_log(log)
        self.page_discovery.set_log(log)
        self.page_kasus.set_log(log)
        self._refresh_export_page()

        self.lbl_file_info.setText(
            f"{log.file_name}  ·  {format_int_id(log.total_cases)} case  ·  "
            f"{format_int_id(log.total_events)} event  ·  "
            f"{format_int_id(len(log.get_unique_activities()))} aktivitas"
        )
        self._set_busy(False, f"File dimuat dalam {log.load_seconds:.2f} detik")

    def _on_load_error(self, message: str, detail: str) -> None:
        self.page_data.show_error(message, detail)
        self._set_busy(False, "Gagal memuat file")

    def _on_task_cancelled(self) -> None:
        self.btn_cancel.setEnabled(True)
        self._set_busy(False, "Operasi dibatalkan")

    # ---- Filter & Analisis (General-Purpose + Tahap 1 Presets) ----
    def _start_run_filter(self, filter_type: str, params: dict) -> None:
        if self.engine.log is None or self._active_worker is not None:
            return
        self.btn_cancel.setEnabled(True)
        self._set_busy(True, "Menerapkan filter…", indeterminate=True)

        worker = FunctionWorker(
            self.engine.run_filter, filter_type, params, pass_progress=False
        )
        worker.signals.finished.connect(self._on_single_filter_finished)
        worker.signals.error.connect(self._on_analysis_error)
        worker.signals.cancelled.connect(self._on_task_cancelled)
        self._active_worker = worker
        self.thread_pool.start(worker)

    def _start_run_preset(self, code: str, params: dict) -> None:
        if self.engine.log is None or self._active_worker is not None:
            return
        self.btn_cancel.setEnabled(True)
        self._set_busy(True, f"Menghitung preset {code}…", indeterminate=True)

        worker = FunctionWorker(self.engine.run_question, code, params, pass_progress=False)
        worker.signals.finished.connect(self._on_single_filter_finished)
        worker.signals.error.connect(self._on_analysis_error)
        worker.signals.cancelled.connect(self._on_task_cancelled)
        self._active_worker = worker
        self.thread_pool.start(worker)

    def _start_run_all_presets(self) -> None:
        if self.engine.log is None or self._active_worker is not None:
            return
        self.btn_cancel.setEnabled(True)
        self._set_busy(True, "Menghitung seluruh preset BPIC17 (Tahap 1)…", indeterminate=False)

        worker = FunctionWorker(self.engine.run_all, pass_progress=True)
        worker.signals.progress.connect(self._on_progress)
        worker.signals.finished.connect(self._on_all_presets_finished)
        worker.signals.error.connect(self._on_analysis_error)
        worker.signals.cancelled.connect(self._on_task_cancelled)
        self._active_worker = worker
        self.thread_pool.start(worker)

    def _on_single_filter_finished(self, res: AnalysisResult) -> None:
        self.page_filter.update_single_result(res)
        self.page_kasus.update_results(self.engine.results)
        self._refresh_export_page()
        self._set_busy(False, f"Filter '{res.code}' selesai · {res.elapsed_seconds:.2f} detik")

    def _on_all_presets_finished(self, _results: dict[str, AnalysisResult]) -> None:
        self.page_filter.set_results(self.engine.results)
        self.page_kasus.update_results(self.engine.results)
        self._refresh_export_page()
        self._set_busy(False, f"{len(self.engine.results)} preset selesai")

    def _on_analysis_error(self, message: str, _detail: str) -> None:
        self._set_busy(False, "Analisis gagal")
        QMessageBox.critical(self, "Kesalahan Analisis", message)

    def _reset_results(self) -> None:
        self.engine.clear_results()
        self.page_filter.set_results({})
        self.page_kasus.update_results({})
        self._refresh_export_page()
        self.lbl_status.setText("Hasil filter direset")

    # ---- Stage 2: Process Discovery (F09–F10) & Evaluation (F11–F12) ----
    def _start_discovery(self, algo_key: str, noise_threshold: float, max_cases: int) -> None:
        if self.engine.log is None or self._active_worker is not None:
            return
        # Strictly clear old model & evaluation before running new discovery
        self.engine.clear_discovery()
        self._refresh_export_page()
        self.btn_cancel.setEnabled(True)
        algo_lbl = "Alpha Miner" if algo_key == "alpha" else f"Inductive Miner (noise={noise_threshold:.2f})"
        self._set_busy(True, f"Menjalankan {algo_lbl}…", indeterminate=False)

        worker = FunctionWorker(
            run_discovery,
            self.engine.log,
            algo_key,
            noise_threshold,
            max_cases if max_cases > 0 else None,
            pass_progress=True,
        )
        worker.signals.progress.connect(self._on_progress)
        worker.signals.finished.connect(self._on_discovery_finished)
        worker.signals.error.connect(self._on_discovery_error)
        worker.signals.cancelled.connect(self._on_task_cancelled)
        self._active_worker = worker
        self.thread_pool.start(worker)

    def _on_discovery_finished(self, disc: DiscoveryResult) -> None:
        self.engine.set_discovery(disc)
        self.page_discovery.set_discovery_result(disc)
        self._refresh_export_page()
        self._set_busy(
            False,
            f"{disc.algorithm_name} selesai ({disc.discovery_seconds:.3f} detik) · "
            f"{disc.place_count} place, {disc.transition_count} transisi",
        )

    def _on_discovery_error(self, message: str, _detail: str) -> None:
        self.engine.clear_discovery()
        self.page_discovery.clear_model()
        self.page_discovery.show_error(message)
        self._refresh_export_page()
        self._set_busy(False, "Process discovery gagal")

    def _start_evaluation(self, soundness_timeout: float) -> None:
        if (
            self.engine.log is None
            or self.engine.active_discovery is None
            or self._active_worker is not None
        ):
            return
        self.engine.set_evaluation(None)
        self._refresh_export_page()
        self.btn_cancel.setEnabled(True)
        self._set_busy(
            True,
            f"Mengevaluasi {self.engine.active_discovery.algorithm_name}…",
            indeterminate=False,
        )

        worker = FunctionWorker(
            evaluate_model,
            self.engine.log,
            self.engine.active_discovery,
            soundness_timeout,
            pass_progress=True,
        )
        worker.signals.progress.connect(self._on_progress)
        worker.signals.finished.connect(self._on_evaluation_finished)
        worker.signals.error.connect(self._on_evaluation_error)
        worker.signals.cancelled.connect(self._on_task_cancelled)
        self._active_worker = worker
        self.thread_pool.start(worker)

    def _on_evaluation_finished(self, ev: EvaluationResult) -> None:
        self.engine.set_evaluation(ev)
        self.page_discovery.set_evaluation_result(ev)
        self._refresh_export_page()
        self._set_busy(
            False,
            f"Evaluasi {ev.discovery.algorithm_name} selesai · "
            f"Soundness: {ev.soundness.status} · Fitness: {ev.fitness.display}",
        )

    def _on_evaluation_error(self, message: str, _detail: str) -> None:
        self.engine.set_evaluation(None)
        self.page_discovery.show_error(message)
        self._refresh_export_page()
        self._set_busy(False, "Evaluasi model gagal")

    def _reset_discovery(self) -> None:
        self.engine.clear_discovery()
        self.page_discovery.clear_model()
        self._refresh_export_page()
        self.lbl_status.setText("Model discovery direset")

    # ---- Navigation helpers ----
    def _open_case_from_overview(self, case_id: str) -> None:
        self.switch_page(4)
        self.page_kasus.focus_case("ALL", case_id)

    def _open_case_from_filter(self, source_code: str, case_id: str) -> None:
        self.switch_page(4)
        self.page_kasus.focus_case(source_code, case_id)

    # ---- Exporting ----
    def _export_single_filter(self, code: str, path: str) -> None:
        if self.engine.log is None or code not in self.engine.results:
            return
        try:
            written = export_single_question_csv(
                path, self.engine.log, self.engine.results[code], include_evidence=True
            )
            self.lbl_status.setText(
                f"Ekspor '{code}' selesai ({len(written)} file CSV disimpan)"
            )
        except Exception as exc:
            QMessageBox.critical(self, "Gagal Ekspor CSV", str(exc))

    def _export_eval_csv(self, path: str) -> None:
        if self.engine.log is None or self.engine.active_discovery is None:
            return
        try:
            out = export_evaluation_csv(
                path, self.engine.log, self.engine.active_discovery, self.engine.active_evaluation
            )
            self.lbl_status.setText(f"Metrik evaluasi disimpan ke {os.path.basename(out)}")
            QMessageBox.information(self, "Ekspor CSV Berhasil", f"Metrik evaluasi disimpan ke:\n{out}")
        except Exception as exc:
            QMessageBox.critical(self, "Gagal Ekspor CSV", str(exc))

    def _export_batch(
        self,
        out_dir: str,
        do_summary: bool,
        do_cases: bool,
        do_evidence: bool,
        do_discovery: bool,
    ) -> None:
        if self.engine.log is None:
            return
        try:
            written = export_batch(
                output_dir=out_dir,
                log=self.engine.log,
                results=self.engine.results,
                export_summary=do_summary,
                export_cases=do_cases,
                export_evidence=do_evidence,
                discovery=self.engine.active_discovery,
                evaluation=self.engine.active_evaluation,
                export_discovery=do_discovery,
            )
            self.page_ekspor.show_export_result(written)
            self.lbl_status.setText(f"{len(written)} file CSV diekspor ke {out_dir}")
        except Exception as exc:
            self.page_ekspor.show_export_error(str(exc))

    def _show_about(self) -> None:
        dlg = AboutDialog(parent=self)
        dlg.exec()
