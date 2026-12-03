"""F07 & Stage 2: Halaman Ekspor — batch CSV export for filter analyses and discovery evaluations."""

from __future__ import annotations

import os

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from core.models import AnalysisResult, DiscoveryResult, EvaluationResult, EventLogData, format_int_id
from gui.style import COLORS, MONO_FONT_FAMILY, wrap_empty_state


class EksporPage(QWidget):
    """Halaman Ekspor: pilih jenis file CSV (hasil filter & hasil discovery/evaluasi) dan folder tujuan."""

    export_requested = Signal(str, bool, bool, bool, bool)  # dir, summary, cases, evidence, discovery

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._log: EventLogData | None = None
        self._results: dict[str, AnalysisResult] = {}
        self._discovery: DiscoveryResult | None = None
        self._evaluation: EvaluationResult | None = None

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        outer.addWidget(scroll)

        body = QWidget()
        body.setProperty("surface", "true")
        body.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        scroll.setWidget(body)

        root = QVBoxLayout(body)
        root.setContentsMargins(32, 28, 32, 28)
        root.setAlignment(Qt.AlignmentFlag.AlignTop)

        self.empty_label = QLabel(
            "Terapkan filter di tab Filter & Analisis atau jalankan model di tab Discovery & Evaluasi terlebih dahulu."
        )
        self.empty_label.setProperty("role", "muted")
        self._empty_wrap = wrap_empty_state(self.empty_label)
        root.addWidget(self._empty_wrap)

        self.content = QWidget()
        self.content.setMaximumWidth(920)
        lay = QVBoxLayout(self.content)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(16)
        root.addWidget(self.content)

        hdr_box = QVBoxLayout()
        hdr_box.setSpacing(4)
        title = QLabel("Ekspor hasil")
        title.setProperty("role", "pageTitle")
        hdr_box.addWidget(title)

        sub = QLabel(
            "Setiap CSV menyertakan metadata event log, parameter analisis, dan versi PM4Py."
        )
        sub.setProperty("role", "pageDesc")
        sub.setWordWrap(True)
        hdr_box.addWidget(sub)
        lay.addLayout(hdr_box)

        self.lbl_ready = QLabel("")
        self.lbl_ready.setProperty("role", "muted")
        lay.addWidget(self.lbl_ready)

        card = QFrame()
        card.setProperty("card", "true")
        card.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        c_lay = QVBoxLayout(card)
        c_lay.setContentsMargins(16, 12, 16, 16)
        c_lay.setSpacing(12)

        self.chk_summary = self._add_option_row(
            c_lay, "Ringkasan hasil filter", "jawaban_ringkas.csv", True
        )
        self.chk_cases = self._add_option_row(
            c_lay, "Daftar case per filter", "case_<filter>.csv", True
        )
        self.chk_evidence = self._add_option_row(
            c_lay, "Event bukti per filter", "bukti_<filter>.csv", False
        )
        self.chk_discovery = self._add_option_row(
            c_lay, "Metrik Discovery && Evaluasi Model", "evaluasi_<algoritma>.csv", True
        )

        dir_row = QHBoxLayout()
        dir_row.setSpacing(10)
        lbl_dir = QLabel("Folder tujuan")
        lbl_dir.setProperty("role", "muted")
        default_out = os.path.join(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "hasil_ekspor"
        )
        self.txt_dir = QLineEdit(default_out)
        self.txt_dir.setStyleSheet(
            f"font-family:'{MONO_FONT_FAMILY}',Consolas,monospace;font-size:12px;"
        )
        self.btn_browse = QPushButton("Ubah…")
        self.btn_browse.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_browse.clicked.connect(self._browse_dir)
        dir_row.addWidget(lbl_dir)
        dir_row.addWidget(self.txt_dir, stretch=1)
        dir_row.addWidget(self.btn_browse)
        c_lay.addLayout(dir_row)

        act_row = QHBoxLayout()
        self.btn_export = QPushButton("Ekspor CSV")
        self.btn_export.setProperty("primary", "true")
        self.btn_export.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_export.clicked.connect(self._trigger_export)
        act_row.addWidget(self.btn_export)
        act_row.addStretch()
        c_lay.addLayout(act_row)

        lay.addWidget(card)

        self.lbl_feedback = QLabel("")
        self.lbl_feedback.setWordWrap(True)
        self.lbl_feedback.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Minimum)
        self.lbl_feedback.setVisible(False)
        lay.addWidget(self.lbl_feedback)

        lay.addStretch()
        self.content.setVisible(False)

    def _add_option_row(
        self, parent_lay: QVBoxLayout, label: str, filename_hint: str, checked: bool
    ) -> QCheckBox:
        row_w = QFrame()
        row_w.setObjectName("exportOptionRow")
        row_w.setStyleSheet(
            f"QFrame#exportOptionRow {{ border: none; border-bottom: 1px solid {COLORS['border']}; }}"
        )
        rl = QHBoxLayout(row_w)
        rl.setContentsMargins(0, 10, 0, 10)
        chk = QCheckBox(label)
        chk.setChecked(checked)
        hint = QLabel(filename_hint)
        hint.setStyleSheet(
            f"color: {COLORS['text_muted']}; "
            f"font-family:'{MONO_FONT_FAMILY}',Consolas,monospace; font-size:12px;"
        )
        rl.addWidget(chk)
        rl.addStretch()
        rl.addWidget(hint)
        parent_lay.addWidget(row_w)
        return chk

    def set_state(
        self,
        log: EventLogData | None,
        results: dict[str, AnalysisResult],
        discovery: DiscoveryResult | None = None,
        evaluation: EvaluationResult | None = None,
    ) -> None:
        self._log = log
        self._results = dict(results)
        self._discovery = discovery
        self._evaluation = evaluation

        has_filters = len(self._results) > 0
        has_disc = discovery is not None
        has_any = log is not None and (has_filters or has_disc)

        self._empty_wrap.setVisible(not has_any)
        self.content.setVisible(has_any)

        self.chk_summary.setEnabled(has_filters)
        self.chk_cases.setEnabled(has_filters)
        self.chk_evidence.setEnabled(has_filters)
        self.chk_discovery.setEnabled(has_disc)
        if not has_filters:
            self.chk_summary.setChecked(False)
            self.chk_cases.setChecked(False)
            self.chk_evidence.setChecked(False)
        elif not self.chk_summary.isChecked() and not self.chk_cases.isChecked():
            self.chk_summary.setChecked(True)
            self.chk_cases.setChecked(True)
        self.chk_discovery.setChecked(has_disc)

        if has_any and log is not None:
            parts = []
            if has_filters:
                parts.append(f"{format_int_id(len(self._results))} hasil filter")
            if has_disc:
                st = "dievaluasi" if evaluation is not None else "belum dievaluasi"
                parts.append(f"model {discovery.algorithm_name} ({st})")
            self.lbl_ready.setText(f"Siap diekspor: {' · '.join(parts)}  |  {log.file_name}")

    def _set_feedback_role(self, role: str) -> None:
        self.lbl_feedback.setProperty("role", role)
        self.lbl_feedback.style().unpolish(self.lbl_feedback)
        self.lbl_feedback.style().polish(self.lbl_feedback)

    def show_export_result(self, files: list[str]) -> None:
        names = "\n".join(f"• {os.path.basename(p)}" for p in files)
        self._set_feedback_role("feedbackSuccess")
        self.lbl_feedback.setText(
            f"Ekspor berhasil ({len(files)} file disimpan ke {self.txt_dir.text()}):\n{names}"
        )
        self.lbl_feedback.setVisible(True)

    def show_export_error(self, message: str) -> None:
        self._set_feedback_role("error")
        self.lbl_feedback.setText(f"Gagal mengekspor CSV: {message}")
        self.lbl_feedback.setVisible(True)

    def _browse_dir(self) -> None:
        chosen = QFileDialog.getExistingDirectory(self, "Pilih Folder Tujuan Ekspor", self.txt_dir.text())
        if chosen:
            self.txt_dir.setText(chosen)

    def _trigger_export(self) -> None:
        out_dir = self.txt_dir.text().strip()
        if not out_dir:
            self.show_export_error("Tentukan folder tujuan terlebih dahulu.")
            return
        do_sum = self.chk_summary.isEnabled() and self.chk_summary.isChecked()
        do_cas = self.chk_cases.isEnabled() and self.chk_cases.isChecked()
        do_ev = self.chk_evidence.isEnabled() and self.chk_evidence.isChecked()
        do_disc = self.chk_discovery.isEnabled() and self.chk_discovery.isChecked()
        if not (do_sum or do_cas or do_ev or do_disc):
            self.show_export_error("Centang minimal satu jenis file ekspor.")
            return
        self.lbl_feedback.setVisible(False)
        self.export_requested.emit(out_dir, do_sum, do_cas, do_ev, do_disc)
