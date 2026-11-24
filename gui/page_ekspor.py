"""F07: Halaman Ekspor — batch CSV export with metadata headers."""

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

from core.models import AnalysisResult, EventLogData, format_int_id
from gui.style import COLORS, MONO_FONT_FAMILY, wrap_empty_state


class EksporPage(QWidget):
    """Halaman Ekspor (F07): pilih jenis file CSV dan folder tujuan."""

    export_requested = Signal(str, bool, bool, bool)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._log: EventLogData | None = None
        self._results: dict[str, AnalysisResult] = {}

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

        self.empty_label = QLabel("Jalankan analisis di tab Soal terlebih dahulu.")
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
            "Setiap CSV menyertakan ringkasan jawaban, total case, aturan filter, dan versi PM4Py."
        )
        sub.setProperty("role", "pageDesc")
        sub.setWordWrap(True)
        hdr_box.addWidget(sub)
        lay.addLayout(hdr_box)

        self.lbl_ready = QLabel("")
        self.lbl_ready.setProperty("role", "muted")
        lay.addWidget(self.lbl_ready)

        # Card container for options + destination + export button
        card = QFrame()
        card.setProperty("card", "true")
        card.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        c_lay = QVBoxLayout(card)
        c_lay.setContentsMargins(16, 12, 16, 16)
        c_lay.setSpacing(12)

        self.chk_summary = self._add_option_row(
            c_lay, "Ringkasan jawaban", "jawaban_ringkas.csv", True
        )
        self.chk_cases = self._add_option_row(
            c_lay, "Daftar case per soal", "case_<soal>.csv", True
        )
        self.chk_evidence = self._add_option_row(
            c_lay, "Event bukti per soal", "bukti_<soal>.csv", False
        )

        dir_row = QHBoxLayout()
        dir_row.setSpacing(10)
        lbl_dir = QLabel("Folder tujuan")
        lbl_dir.setProperty("role", "muted")
        default_out = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "hasil_ekspor")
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

    def set_state(self, log: EventLogData | None, results: dict[str, AnalysisResult]) -> None:
        self._log = log
        self._results = dict(results)
        has_any = log is not None and len(results) > 0
        self._empty_wrap.setVisible(not has_any)
        self.content.setVisible(has_any)
        if has_any:
            self.lbl_ready.setText(
                f"{format_int_id(len(results))} soal siap diekspor · {log.file_name}"
            )

    def _set_feedback_role(self, role: str) -> None:
        self.lbl_feedback.setProperty("role", role)
        self.lbl_feedback.style().unpolish(self.lbl_feedback)
        self.lbl_feedback.style().polish(self.lbl_feedback)

    def show_export_result(self, files: list[str]) -> None:
        names = "\n".join(f"• {os.path.basename(p)}" for p in files)
        self._set_feedback_role("feedbackSuccess")
        self.lbl_feedback.setText(
            f"Berhasil menyimpan {len(files)} file CSV ke {self.txt_dir.text()}:\n{names}"
        )
        self.lbl_feedback.setVisible(True)

    def show_export_error(self, message: str) -> None:
        self._set_feedback_role("feedbackError")
        self.lbl_feedback.setText(f"Gagal mengekspor: {message}")
        self.lbl_feedback.setVisible(True)

    def _browse_dir(self) -> None:
        chosen = QFileDialog.getExistingDirectory(self, "Pilih Folder Tujuan", self.txt_dir.text())
        if chosen:
            self.txt_dir.setText(chosen)

    def _trigger_export(self) -> None:
        if not (
            self.chk_summary.isChecked()
            or self.chk_cases.isChecked()
            or self.chk_evidence.isChecked()
        ):
            self.show_export_error("Pilih minimal satu jenis ekspor terlebih dahulu.")
            return
        self.lbl_feedback.setVisible(False)
        self.export_requested.emit(
            self.txt_dir.text().strip(),
            self.chk_summary.isChecked(),
            self.chk_cases.isChecked(),
            self.chk_evidence.isChecked(),
        )
