"""Main desktop window implementing the 5-page top navigation & responsive worker orchestration."""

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

from core.engine import AnalysisEngine
from core.exporter import export_batch, export_single_question_csv
from core.loader import load_xes_file
from core.models import AnalysisResult, EventLogData, OverviewStats, format_int_id
from core.overview import compute_overview
from gui.dialog_about import AboutDialog
from gui.icons import make_nav_icon
from gui.page_data import DataPage
from gui.page_ekspor import EksporPage
from gui.page_kasus import KasusPage
from gui.page_overview import OverviewPage
from gui.page_soal import SoalPage
from gui.workers import FunctionWorker


class MainWindow(QMainWindow):
    """Main application window following design.md v2 ('Lembar Jawaban')."""

    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("BPIC17 Analyzer — Proyek Tahap 1")
        self.resize(1260, 780)
        self.setMinimumSize(1024, 660)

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

        # ---- Left Sidebar (220px fixed) ----
        sidebar = QFrame()
        sidebar.setObjectName("sidebar")
        sidebar.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        sidebar.setFixedWidth(220)
        sb_lay = QVBoxLayout(sidebar)
        sb_lay.setContentsMargins(12, 16, 12, 12)
        sb_lay.setSpacing(2)

        app_title = QLabel("BPIC17 Analyzer")
        app_title.setObjectName("appTitle")
        app_title.setContentsMargins(10, 4, 10, 14)
        sb_lay.addWidget(app_title)

        self._nav_buttons: list[QPushButton] = []
        nav_items = [
            ("Data", "data"),
            ("Ringkasan", "ringkasan"),
            ("Soal", "soal"),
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
        self.page_soal = SoalPage()
        self.page_kasus = KasusPage()
        self.page_ekspor = EksporPage()

        self.stack.addWidget(self.page_data)      # 0
        self.stack.addWidget(self.page_overview)  # 1
        self.stack.addWidget(self.page_soal)      # 2
        self.stack.addWidget(self.page_kasus)     # 3
        self.stack.addWidget(self.page_ekspor)    # 4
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
        self.page_soal.run_all_requested.connect(self._start_run_all)
        self.page_soal.run_single_requested.connect(self._start_run_single)
        self.page_soal.reset_results_requested.connect(self._reset_results)
        self.page_soal.export_single_requested.connect(self._export_single_question)
        self.page_soal.open_in_explorer_requested.connect(self._open_case_from_soal)
        self.page_ekspor.export_requested.connect(self._export_batch)

        # ---- Keyboard shortcuts (design.md section 7) ----
        QShortcut(QKeySequence("Ctrl+O"), self, self.page_data._open_file_dialog)
        QShortcut(QKeySequence("Ctrl+R"), self, self._shortcut_run_all)
        QShortcut(QKeySequence("Ctrl+E"), self, lambda: self.switch_page(4))
        for idx in range(5):
            QShortcut(QKeySequence(f"Ctrl+{idx + 1}"), self, lambda i=idx: self.switch_page(i))

        self.switch_page(0)

    def switch_page(self, index: int) -> None:
        self.stack.setCurrentIndex(index)
        for i, btn in enumerate(self._nav_buttons):
            btn.setChecked(i == index)

    def _set_busy(self, busy: bool, message: str = "Siap", indeterminate: bool = False) -> None:
        self.page_data.set_busy(busy)
        self.page_soal.set_busy(busy)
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

    # ---- Loading XES ----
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
        self.page_soal.set_log(log)
        self.page_kasus.set_log(log)
        self.page_ekspor.set_state(log, {})

        self.lbl_file_info.setText(
            f"{log.file_name}  ·  {format_int_id(log.total_cases)} case  ·  "
            f"{format_int_id(log.total_events)} event"
        )
        self._set_busy(False, f"File dimuat dalam {log.load_seconds:.1f} detik")

    def _on_load_error(self, message: str, detail: str) -> None:
        self.page_data.show_error(message, detail)
        self._set_busy(False, "Gagal memuat file")

    def _on_task_cancelled(self) -> None:
        self.btn_cancel.setEnabled(True)
        self._set_busy(False, "Operasi dibatalkan")

    # ---- Running Analysis ----
    def _shortcut_run_all(self) -> None:
        if self.engine.log is not None:
            self.switch_page(2)
            self._start_run_all()

    def _start_run_all(self) -> None:
        if self.engine.log is None or self._active_worker is not None:
            return
        self.btn_cancel.setEnabled(True)
        self._set_busy(True, "Menghitung seluruh soal…", indeterminate=False)

        worker = FunctionWorker(self.engine.run_all, pass_progress=True)
        worker.signals.progress.connect(self._on_progress)
        worker.signals.finished.connect(self._on_run_all_finished)
        worker.signals.error.connect(self._on_analysis_error)
        worker.signals.cancelled.connect(self._on_task_cancelled)
        self._active_worker = worker
        self.thread_pool.start(worker)

    def _on_run_all_finished(self, results: dict[str, AnalysisResult]) -> None:
        self.page_soal.set_results(results)
        self.page_kasus.update_results(results)
        self.page_ekspor.set_state(self.engine.log, results)
        total_sec = sum(r.elapsed_seconds for r in results.values())
        self._set_busy(False, f"Seluruh 8 soal selesai · {total_sec:.2f} detik")

    def _start_run_single(self, code: str, params: dict) -> None:
        if self.engine.log is None or self._active_worker is not None:
            return
        self.btn_cancel.setEnabled(True)
        self._set_busy(True, f"Menghitung {code}…", indeterminate=True)

        worker = FunctionWorker(self.engine.run_question, code, params, pass_progress=False)
        worker.signals.finished.connect(self._on_run_single_finished)
        worker.signals.error.connect(self._on_analysis_error)
        worker.signals.cancelled.connect(self._on_task_cancelled)
        self._active_worker = worker
        self.thread_pool.start(worker)

    def _on_run_single_finished(self, res: AnalysisResult) -> None:
        self.page_soal.update_single_result(res)
        self.page_kasus.update_results(self.engine.results)
        self.page_ekspor.set_state(self.engine.log, self.engine.results)
        self._set_busy(False, f"{res.code} selesai · {res.elapsed_seconds:.2f} detik")

    def _on_analysis_error(self, message: str, _detail: str) -> None:
        self._set_busy(False, "Analisis gagal")
        QMessageBox.critical(self, "Kesalahan Analisis", message)

    def _reset_results(self) -> None:
        self.engine.clear_results()
        self.page_soal.set_results({})
        self.page_kasus.update_results({})
        self.page_ekspor.set_state(self.engine.log, {})
        self.lbl_status.setText("Hasil analisis direset")

    # ---- Navigation helpers ----
    def _open_case_from_overview(self, case_id: str) -> None:
        self.switch_page(3)
        self.page_kasus.focus_case("ALL", case_id)

    def _open_case_from_soal(self, source_code: str, case_id: str) -> None:
        self.switch_page(3)
        self.page_kasus.focus_case(source_code, case_id)

    # ---- Exporting ----
    def _export_single_question(self, code: str, path: str) -> None:
        if self.engine.log is None or code not in self.engine.results:
            return
        try:
            written = export_single_question_csv(
                path, self.engine.log, self.engine.results[code], include_evidence=True
            )
            self.lbl_status.setText(
                f"Ekspor {code} selesai ({len(written)} file CSV disimpan)"
            )
        except Exception as exc:
            QMessageBox.critical(self, "Gagal Ekspor CSV", str(exc))

    def _export_batch(
        self, out_dir: str, do_summary: bool, do_cases: bool, do_evidence: bool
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
            )
            self.page_ekspor.show_export_result(written)
            self.lbl_status.setText(f"{len(written)} file CSV diekspor ke {out_dir}")
        except Exception as exc:
            self.page_ekspor.show_export_error(str(exc))

    def _show_about(self) -> None:
        dlg = AboutDialog(parent=self)
        dlg.exec()
