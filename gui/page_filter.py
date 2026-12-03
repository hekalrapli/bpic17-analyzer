"""Revised Tahap 1 Page: General-Purpose Filter & Analisis (results appear dynamically when filters are applied)."""

from __future__ import annotations

import os
from typing import Any

import pandas as pd

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QAction
from PySide6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMenu,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QSplitter,
    QTableView,
    QVBoxLayout,
    QWidget,
)

from core.generic_filter import BPIC17_PRESETS, FILTER_TYPES
from core.models import AnalysisResult, EventLogData, format_float_id, format_int_id
from gui.style import COLORS, MONO_FONT_FAMILY, wrap_empty_state
from gui.table_models import DataFrameTableModel, configure_fast_table, format_trace_for_display


class FilterResultListItem(QFrame):
    """Clickable row card representing an applied filter result in the left panel."""

    clicked = Signal(str)

    def __init__(self, result: AnalysisResult, parent=None) -> None:
        super().__init__(parent)
        self.code = result.code
        self.setProperty("soalItem", "true")
        self.setProperty("selected", "false")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

        lay = QHBoxLayout(self)
        lay.setContentsMargins(10, 8, 10, 8)
        lay.setSpacing(8)

        left_col = QVBoxLayout()
        left_col.setSpacing(1)
        self.lbl_code = QLabel(result.code)
        self.lbl_code.setStyleSheet(
            f"font-family: '{MONO_FONT_FAMILY}', Consolas, monospace; "
            f"font-size: 11px; font-weight: 600; color: {COLORS['text_primary']};"
        )
        sub_txt = result.secondary_display if result.code == result.short_label else result.short_label
        self.lbl_short = QLabel(sub_txt)
        self.lbl_short.setStyleSheet(f"font-size: 11px; color: {COLORS['text_secondary']};")
        left_col.addWidget(self.lbl_code)
        left_col.addWidget(self.lbl_short)
        lay.addLayout(left_col, stretch=1)

        self.lbl_val = QLabel(f"{result.primary_value_display} {result.primary_unit}".strip())
        self.lbl_val.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.lbl_val.setStyleSheet(
            f"font-size: 12px; font-weight: 600; color: {COLORS['text_primary']};"
        )
        lay.addWidget(self.lbl_val)

    def update_result(self, result: AnalysisResult) -> None:
        self.lbl_short.setText(result.short_label)
        self.lbl_val.setText(f"{result.primary_value_display} {result.primary_unit}".strip())

    def set_selected(self, selected: bool) -> None:
        self.setProperty("selected", "true" if selected else "false")
        self.style().unpolish(self)
        self.style().polish(self)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit(self.code)
        super().mousePressEvent(event)


class FilterPage(QWidget):
    """General-purpose filter & analysis workspace (replaces hardcoded Tahap 1 Soal tab).

    - Users build and apply any process-mining filter dynamically using activities/lifecycles
      loaded from the active XES file (BPIC17, Sepsis, synthetic, or any valid XES).
    - Filter results appear dynamically in the left list ONLY after being applied.
    - Optional 'Preset BPIC17' menu preserves full Tahap 1 exercise compatibility.
    """

    run_filter_requested = Signal(str, dict)  # (filter_type, params)
    run_preset_requested = Signal(str, dict)  # (preset_code, params)
    run_all_presets_requested = Signal()
    reset_results_requested = Signal()
    export_single_requested = Signal(str, str)  # (result_code, output_path)
    open_in_explorer_requested = Signal(str, str)  # (result_code, case_id)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._log: EventLogData | None = None
        self._results: dict[str, AnalysisResult] = {}
        self._items: dict[str, FilterResultListItem] = {}
        self._current_code: str | None = None
        self._current_case_id: str | None = None

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)

        self.empty_label = QLabel("Belum ada log. Buka file XES di tab Data.")
        self.empty_label.setProperty("role", "muted")
        self._empty_wrap = wrap_empty_state(self.empty_label)
        root.addWidget(self._empty_wrap)

        self.splitter = QSplitter(Qt.Orientation.Horizontal)
        root.addWidget(self.splitter)

        # ---- LEFT PANE: Filter Builder + Applied Results List ----
        left_pane = QWidget()
        left_pane.setProperty("surface", "true")
        left_pane.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        left_pane.setMinimumWidth(320)
        left_pane.setMaximumWidth(420)
        left_lay = QVBoxLayout(left_pane)
        left_lay.setContentsMargins(16, 16, 16, 0)
        left_lay.setSpacing(12)

        # Filter Builder Card
        builder_card = QFrame()
        builder_card.setProperty("card", "true")
        builder_card.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        bc_lay = QVBoxLayout(builder_card)
        bc_lay.setContentsMargins(14, 12, 14, 12)
        bc_lay.setSpacing(10)

        b_hdr = QHBoxLayout()
        lbl_builder = QLabel("Filter analisis")
        lbl_builder.setProperty("role", "sectionTitle")
        b_hdr.addWidget(lbl_builder)
        b_hdr.addStretch()

        self.btn_presets = QPushButton("Preset BPIC17")
        self.btn_presets.setProperty("link", "true")
        self.btn_presets.setToolTip("Muat preset filter Latihan Bab 11 (Tahap 1 — BPIC17)")
        self.btn_presets.setCursor(Qt.CursorShape.PointingHandCursor)
        self._preset_menu = QMenu(self)
        self._build_preset_menu()
        self.btn_presets.setMenu(self._preset_menu)
        b_hdr.addWidget(self.btn_presets)
        bc_lay.addLayout(b_hdr)

        form = QFormLayout()
        form.setContentsMargins(0, 0, 0, 0)
        form.setSpacing(8)
        form.setLabelAlignment(Qt.AlignmentFlag.AlignLeft)

        self.cmb_filter_type = QComboBox()
        for key, label in FILTER_TYPES:
            self.cmb_filter_type.addItem(label, key)
        self.cmb_filter_type.currentIndexChanged.connect(self._update_param_visibility)
        form.addRow("Jenis", self.cmb_filter_type)

        self.lbl_act1 = QLabel("Aktivitas")
        self.cmb_act1 = QComboBox()
        self.cmb_act1.setEditable(True)
        self.cmb_act1.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        form.addRow(self.lbl_act1, self.cmb_act1)

        self.lbl_act2 = QLabel("Diikuti")
        self.cmb_act2 = QComboBox()
        self.cmb_act2.setEditable(True)
        self.cmb_act2.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        form.addRow(self.lbl_act2, self.cmb_act2)

        self.lbl_lc = QLabel("Lifecycle")
        self.cmb_lc = QComboBox()
        form.addRow(self.lbl_lc, self.cmb_lc)

        self.lbl_min = QLabel("Minimal")
        self.spin_min = QSpinBox()
        self.spin_min.setRange(1, 100)
        self.spin_min.setValue(2)
        self.spin_min.setSuffix("× per case")
        form.addRow(self.lbl_min, self.spin_min)

        bc_lay.addLayout(form)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(8)
        self.btn_apply = QPushButton("Terapkan filter")
        self.btn_apply.setProperty("primary", "true")
        self.btn_apply.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_apply.clicked.connect(self._emit_apply_filter)
        btn_row.addWidget(self.btn_apply, stretch=1)
        bc_lay.addLayout(btn_row)
        left_lay.addWidget(builder_card)

        # Applied results list header
        res_hdr = QHBoxLayout()
        self.lbl_list_title = QLabel("Hasil filter aktif")
        self.lbl_list_title.setProperty("role", "sectionTitle")
        self.lbl_list_count = QLabel("0 hasil")
        self.lbl_list_count.setProperty("role", "metaMuted")
        res_hdr.addWidget(self.lbl_list_title)
        res_hdr.addStretch()
        res_hdr.addWidget(self.lbl_list_count)
        left_lay.addLayout(res_hdr)

        list_scroll = QScrollArea()
        list_scroll.setObjectName("soalListScroll")
        list_scroll.setWidgetResizable(True)
        list_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        list_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self._list_inner = QWidget()
        self._list_inner.setObjectName("soalListInner")
        self._list_inner.setProperty("surface", "true")
        self._list_inner.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self._list_lay = QVBoxLayout(self._list_inner)
        self._list_lay.setContentsMargins(0, 0, 0, 12)
        self._list_lay.setSpacing(6)

        self.lbl_list_empty = QLabel("Belum ada filter diterapkan.\nPilih filter di atas lalu klik Terapkan filter.")
        self.lbl_list_empty.setProperty("role", "muted")
        self.lbl_list_empty.setWordWrap(True)
        self.lbl_list_empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_list_empty.setContentsMargins(8, 20, 8, 20)
        self._list_lay.addWidget(self.lbl_list_empty)
        self._list_lay.addStretch()
        list_scroll.setWidget(self._list_inner)
        left_lay.addWidget(list_scroll, stretch=1)

        # Footer
        left_footer = QWidget()
        left_footer.setObjectName("soalFooter")
        left_footer.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        left_footer.setStyleSheet(
            f"QWidget#soalFooter {{ border-top: 1px solid {COLORS['border']}; background: {COLORS['bg_shell']}; }}"
        )
        lf_lay = QHBoxLayout(left_footer)
        lf_lay.setContentsMargins(2, 8, 2, 10)
        self.lbl_footer_hint = QLabel("Hasil muncul sesuai filter")
        self.lbl_footer_hint.setProperty("role", "metaMuted")
        self.btn_reset = QPushButton("Reset hasil")
        self.btn_reset.setProperty("link", "true")
        self.btn_reset.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_reset.clicked.connect(self.reset_results_requested.emit)
        lf_lay.addWidget(self.lbl_footer_hint)
        lf_lay.addStretch()
        lf_lay.addWidget(self.btn_reset)
        left_lay.addWidget(left_footer)

        self.splitter.addWidget(left_pane)

        # ---- RIGHT PANE: Detail Hasil Filter + Case Terpilih + Trace ----
        right_pane = QWidget()
        right_pane.setProperty("surface", "true")
        right_pane.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        r_lay = QVBoxLayout(right_pane)
        r_lay.setContentsMargins(24, 16, 24, 12)
        r_lay.setSpacing(8)

        self.lbl_no_result = QLabel(
            "Pilih jenis filter di sebelah kiri lalu klik 'Terapkan filter' "
            "untuk melihat jawaban, daftar case terpilih, dan bukti trace.\n\n"
            "Untuk memverifikasi soal Latihan Bab 11 pada BPIC17 (Tahap 1), "
            "Anda juga dapat menggunakan menu 'Preset BPIC17'."
        )
        self.lbl_no_result.setProperty("role", "muted")
        self._no_result_wrap = wrap_empty_state(self.lbl_no_result)
        r_lay.addWidget(self._no_result_wrap)

        self.detail_body = QWidget()
        db_lay = QVBoxLayout(self.detail_body)
        db_lay.setContentsMargins(0, 0, 0, 0)
        db_lay.setSpacing(8)

        top_hdr = QHBoxLayout()
        top_hdr.setSpacing(10)
        self.lbl_title = QLabel("")
        self.lbl_title.setProperty("role", "pageTitle")
        self.lbl_title.setWordWrap(True)
        top_hdr.addWidget(self.lbl_title, stretch=1)

        self.btn_rerun = QPushButton("Jalankan ulang")
        self.btn_rerun.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_rerun.clicked.connect(self._rerun_current)
        self.btn_export_one = QPushButton("Ekspor CSV")
        self.btn_export_one.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_export_one.clicked.connect(self._export_current)
        top_hdr.addWidget(self.btn_rerun)
        top_hdr.addWidget(self.btn_export_one)
        db_lay.addLayout(top_hdr)

        self.lbl_question = QLabel("")
        self.lbl_question.setProperty("role", "pageDesc")
        self.lbl_question.setWordWrap(True)
        db_lay.addWidget(self.lbl_question)

        # Answer & Rule cards
        ans_rule = QHBoxLayout()
        ans_rule.setSpacing(12)

        ans_card = QFrame()
        ans_card.setProperty("card", "true")
        ans_card.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        ans_card.setMinimumWidth(190)
        ans_card.setMaximumWidth(250)
        ans_col = QVBoxLayout(ans_card)
        ans_col.setContentsMargins(14, 10, 14, 10)
        ans_col.setSpacing(3)
        ans_hdr = QLabel("Hasil")
        ans_hdr.setProperty("role", "sectionTitle")
        ans_val_row = QHBoxLayout()
        ans_val_row.setSpacing(6)
        self.lbl_answer_val = QLabel("—")
        self.lbl_answer_val.setProperty("role", "answerValue")
        self.lbl_answer_unit = QLabel("")
        self.lbl_answer_unit.setProperty("role", "muted")
        ans_val_row.addWidget(self.lbl_answer_val)
        ans_val_row.addWidget(self.lbl_answer_unit, alignment=Qt.AlignmentFlag.AlignBottom)
        ans_val_row.addStretch()
        self.lbl_answer_sub = QLabel("")
        self.lbl_answer_sub.setProperty("role", "muted")
        self.lbl_answer_sub.setWordWrap(True)
        ans_col.addWidget(ans_hdr)
        ans_col.addLayout(ans_val_row)
        ans_col.addWidget(self.lbl_answer_sub)
        ans_col.addStretch()
        ans_rule.addWidget(ans_card)

        rule_card = QFrame()
        rule_card.setProperty("card", "true")
        rule_card.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        rule_col = QVBoxLayout(rule_card)
        rule_col.setContentsMargins(14, 10, 14, 10)
        rule_col.setSpacing(4)
        rule_hdr = QLabel("Aturan filter")
        rule_hdr.setProperty("role", "sectionTitle")
        self.lbl_rule = QLabel("")
        self.lbl_rule.setWordWrap(True)
        self.lbl_denom = QLabel("")
        self.lbl_denom.setProperty("role", "metaMuted")
        self.lbl_denom.setWordWrap(True)
        rule_col.addWidget(rule_hdr)
        rule_col.addWidget(self.lbl_rule)
        rule_col.addWidget(self.lbl_denom)
        ans_rule.addWidget(rule_card, stretch=1)
        db_lay.addLayout(ans_rule)

        self.lbl_notes = QLabel("")
        self.lbl_notes.setProperty("role", "notesBox")
        self.lbl_notes.setWordWrap(True)
        self.lbl_notes.setVisible(False)
        db_lay.addWidget(self.lbl_notes)

        # Vertical splitter: Case list + Trace
        v_split = QSplitter(Qt.Orientation.Vertical)

        case_box = QWidget()
        cb_lay = QVBoxLayout(case_box)
        cb_lay.setContentsMargins(0, 2, 0, 8)
        cb_lay.setSpacing(8)

        case_hdr = QHBoxLayout()
        case_hdr.setSpacing(8)
        self.lbl_case_hdr = QLabel("Case terpilih")
        self.lbl_case_hdr.setProperty("role", "sectionTitle")
        self.case_search = QLineEdit()
        self.case_search.setPlaceholderText("Cari Case ID…")
        self.case_search.setFixedWidth(210)
        self.case_search.textChanged.connect(self._on_case_search)
        self.btn_open_explorer = QPushButton("Buka rincian di Kasus")
        self.btn_open_explorer.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_open_explorer.setEnabled(False)
        self.btn_open_explorer.clicked.connect(self._open_selected_in_explorer)
        case_hdr.addWidget(self.lbl_case_hdr)
        case_hdr.addStretch()
        case_hdr.addWidget(self.case_search)
        case_hdr.addWidget(self.btn_open_explorer)
        cb_lay.addLayout(case_hdr)

        self._case_model = DataFrameTableModel(parent=self)
        self._case_search_timer = QTimer(self)
        self._case_search_timer.setSingleShot(True)
        self._case_search_timer.setInterval(150)
        self._case_search_timer.timeout.connect(self._apply_case_search)

        case_table_card = QFrame()
        case_table_card.setProperty("tableCard", "true")
        case_table_card.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        ctc_lay = QVBoxLayout(case_table_card)
        ctc_lay.setContentsMargins(6, 6, 6, 6)

        self.case_table = QTableView()
        self.case_table.setModel(self._case_model)
        self.case_table.setSortingEnabled(True)
        self.case_table.setSelectionBehavior(QTableView.SelectionBehavior.SelectRows)
        self.case_table.setSelectionMode(QTableView.SelectionMode.SingleSelection)
        self.case_table.selectionModel().currentRowChanged.connect(self._on_case_selected)
        ctc_lay.addWidget(self.case_table)
        cb_lay.addWidget(case_table_card)
        v_split.addWidget(case_box)

        trace_box = QWidget()
        tb_lay = QVBoxLayout(trace_box)
        tb_lay.setContentsMargins(0, 8, 0, 0)
        tb_lay.setSpacing(6)

        tr_hdr = QHBoxLayout()
        self.lbl_trace_hdr = QLabel("Trace event")
        self.lbl_trace_hdr.setProperty("role", "sectionTitle")
        self.lbl_trace_meta = QLabel("Klik salah satu baris case di atas untuk melihat urutan event")
        self.lbl_trace_meta.setProperty("role", "muted")
        tr_hdr.addWidget(self.lbl_trace_hdr)
        tr_hdr.addSpacing(8)
        tr_hdr.addWidget(self.lbl_trace_meta, stretch=1)

        hl_legend = QWidget()
        hl_lay = QHBoxLayout(hl_legend)
        hl_lay.setContentsMargins(0, 0, 0, 0)
        hl_lay.setSpacing(5)
        swatch = QFrame()
        swatch.setFixedSize(12, 12)
        swatch.setStyleSheet(
            f"background:{COLORS['trace_highlight']};border:1px solid {COLORS['border_strong']};border-radius:3px;"
        )
        hl_txt = QLabel("event pemicu")
        hl_txt.setProperty("role", "metaMuted")
        hl_lay.addWidget(swatch)
        hl_lay.addWidget(hl_txt)
        tr_hdr.addWidget(hl_legend)
        tb_lay.addLayout(tr_hdr)

        trace_table_card = QFrame()
        trace_table_card.setProperty("tableCard", "true")
        trace_table_card.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        ttc_lay = QVBoxLayout(trace_table_card)
        ttc_lay.setContentsMargins(6, 6, 6, 6)

        self._trace_model = DataFrameTableModel(parent=self)
        self.trace_table = QTableView()
        self.trace_table.setModel(self._trace_model)
        self.trace_table.setSelectionBehavior(QTableView.SelectionBehavior.SelectRows)
        ttc_lay.addWidget(self.trace_table)
        tb_lay.addWidget(trace_table_card)
        v_split.addWidget(trace_box)

        v_split.setSizes([250, 220])
        db_lay.addWidget(v_split, stretch=1)
        r_lay.addWidget(self.detail_body, stretch=1)
        self.splitter.addWidget(right_pane)
        self.splitter.setSizes([350, 880])

        self._update_param_visibility()
        self.detail_body.setVisible(False)
        self.splitter.setVisible(False)

    def _build_preset_menu(self) -> None:
        self._preset_menu.clear()
        act_all = QAction("Jalankan semua preset Tahap 1 (8 soal BPIC17)", self)
        act_all.triggered.connect(self.run_all_presets_requested.emit)
        self._preset_menu.addAction(act_all)
        self._preset_menu.addSeparator()
        for preset in BPIC17_PRESETS:
            act = QAction(preset["label"], self)
            act.triggered.connect(
                lambda _checked=False, p=preset: self._apply_preset(p)
            )
            self._preset_menu.addAction(act)

    def _apply_preset(self, preset: dict[str, Any]) -> None:
        """Populate generic filter controls from preset and trigger Tahap 1 preset computation."""
        ftype = preset["filter_type"]
        params = dict(preset["params"])
        idx = self.cmb_filter_type.findData(ftype)
        if idx >= 0:
            self.cmb_filter_type.setCurrentIndex(idx)
        if "activity" in params:
            self.cmb_act1.setCurrentText(str(params["activity"]))
        if "first_activity" in params:
            self.cmb_act1.setCurrentText(str(params["first_activity"]))
        if "second_activity" in params:
            self.cmb_act2.setCurrentText(str(params["second_activity"]))
        if "lifecycle" in params:
            lc_idx = self.cmb_lc.findData(str(params["lifecycle"]).lower())
            if lc_idx >= 0:
                self.cmb_lc.setCurrentIndex(lc_idx)
        if "min_occurrences" in params:
            self.spin_min.setValue(int(params["min_occurrences"]))
        self.run_preset_requested.emit(preset["code"], params)

    def _update_param_visibility(self) -> None:
        ftype = self.cmb_filter_type.currentData()
        show_act1 = ftype in ("contains", "endpoint_end", "endpoint_start", "rework", "same_resource", "eventually_follows")
        show_act2 = ftype == "eventually_follows"
        show_lc = ftype in ("rework", "same_resource")
        show_min = ftype in ("rework", "same_resource")

        self.lbl_act1.setText("Aktivitas A" if ftype == "eventually_follows" else "Aktivitas")
        for w, vis in (
            (self.lbl_act1, show_act1),
            (self.cmb_act1, show_act1),
            (self.lbl_act2, show_act2),
            (self.cmb_act2, show_act2),
            (self.lbl_lc, show_lc),
            (self.cmb_lc, show_lc),
            (self.lbl_min, show_min),
            (self.spin_min, show_min),
        ):
            w.setVisible(vis)

    def set_busy(self, busy: bool) -> None:
        self.btn_apply.setEnabled(not busy and self._log is not None)
        self.btn_presets.setEnabled(not busy and self._log is not None)
        self.btn_rerun.setEnabled(not busy and self._current_code is not None)
        self.btn_reset.setEnabled(not busy and len(self._results) > 0)

    def set_log(self, log: EventLogData) -> None:
        self._log = log
        self._empty_wrap.setVisible(False)
        self.splitter.setVisible(True)

        # Populate activities dynamically from loaded log (zero hard-coded activities!)
        activities = log.get_unique_activities()
        self.cmb_act1.clear()
        self.cmb_act2.clear()
        self.cmb_act1.addItems(activities)
        self.cmb_act2.addItems(activities)
        if len(activities) >= 2:
            self.cmb_act2.setCurrentIndex(1)

        # Populate lifecycle options dynamically from loaded log
        self.cmb_lc.clear()
        lc_vals = log.validation.lifecycle_values
        if lc_vals:
            for v in lc_vals:
                self.cmb_lc.addItem(v, v.lower())
            self.cmb_lc.addItem("Semua lifecycle", "semua")
            comp_idx = self.cmb_lc.findData("complete")
            self.cmb_lc.setCurrentIndex(comp_idx if comp_idx >= 0 else 0)
        else:
            self.cmb_lc.addItem("Semua lifecycle", "semua")

        self.set_results({})
        self.set_busy(False)

    def clear_log(self) -> None:
        self._log = None
        self.set_results({})
        self.splitter.setVisible(False)
        self._empty_wrap.setVisible(True)

    def _clear_list_widgets(self) -> None:
        for item in self._items.values():
            self._list_lay.removeWidget(item)
            item.deleteLater()
        self._items.clear()

    def set_results(self, results: dict[str, AnalysisResult]) -> None:
        self._results = dict(results)
        self._clear_list_widgets()
        self._current_code = None
        self._current_case_id = None

        for code, res in self._results.items():
            self._add_or_update_item(res)

        has_any = len(self._results) > 0
        self.lbl_list_empty.setVisible(not has_any)
        self.lbl_list_count.setText(f"{len(self._results)} hasil")
        self.btn_reset.setEnabled(has_any)

        if has_any:
            first_code = next(iter(self._results.keys()))
            self._select_result(first_code)
        else:
            self._no_result_wrap.setVisible(True)
            self.detail_body.setVisible(False)
            self._case_model.set_dataframe(pd.DataFrame())
            self._trace_model.set_dataframe(pd.DataFrame())

    def update_single_result(self, res: AnalysisResult) -> None:
        self._results[res.code] = res
        self._add_or_update_item(res)
        self.lbl_list_empty.setVisible(False)
        self.lbl_list_count.setText(f"{len(self._results)} hasil")
        self.btn_reset.setEnabled(True)
        self._select_result(res.code)

    def _add_or_update_item(self, res: AnalysisResult) -> None:
        if res.code in self._items:
            self._items[res.code].update_result(res)
        else:
            item = FilterResultListItem(res, parent=self._list_inner)
            item.clicked.connect(self._select_result)
            # Insert before the bottom stretch
            insert_pos = max(0, self._list_lay.count() - 1)
            self._list_lay.insertWidget(insert_pos, item)
            self._items[res.code] = item

    def _select_result(self, code: str) -> None:
        if code not in self._results:
            return
        self._current_code = code
        self._current_case_id = None
        for k, item in self._items.items():
            item.set_selected(k == code)
        self._render_current()

    def _emit_apply_filter(self) -> None:
        if self._log is None:
            return
        ftype = str(self.cmb_filter_type.currentData() or "contains")
        params: dict[str, Any] = {}
        if ftype in ("contains", "endpoint_end", "endpoint_start"):
            params["activity"] = self.cmb_act1.currentText().strip()
        elif ftype in ("rework", "same_resource"):
            params["activity"] = self.cmb_act1.currentText().strip()
            params["lifecycle"] = str(self.cmb_lc.currentData() or "semua")
            params["min_occurrences"] = int(self.spin_min.value())
        elif ftype == "eventually_follows":
            params["first_activity"] = self.cmb_act1.currentText().strip()
            params["second_activity"] = self.cmb_act2.currentText().strip()
        self.run_filter_requested.emit(ftype, params)

    def _rerun_current(self) -> None:
        if self._log is None or not self._current_code or self._current_code not in self._results:
            return
        res = self._results[self._current_code]
        preset_codes = {p["code"] for p in BPIC17_PRESETS}
        if res.code in preset_codes:
            self.run_preset_requested.emit(res.code, dict(res.parameters))
        elif res.filter_type:
            self.run_filter_requested.emit(res.filter_type, dict(res.parameters))

    def _render_current(self) -> None:
        res = self._results.get(self._current_code or "")
        if res is None:
            self._no_result_wrap.setVisible(True)
            self.detail_body.setVisible(False)
            return

        self._no_result_wrap.setVisible(False)
        self.detail_body.setVisible(True)
        self.lbl_title.setText(res.title)
        self.lbl_question.setText(res.question_text)
        self.lbl_answer_val.setText(res.primary_value_display)
        self.lbl_answer_unit.setText(res.primary_unit)
        self.lbl_answer_sub.setText(res.secondary_display)
        self.lbl_rule.setText(res.rule_description)
        self.lbl_denom.setText(
            f"Total case pada log: {format_int_id(res.denominator)} case  ·  "
            f"Waktu hitung: {res.elapsed_seconds:.2f} detik"
        )
        if res.extra_notes:
            self.lbl_notes.setText(res.extra_notes)
            self.lbl_notes.setVisible(True)
        else:
            self.lbl_notes.setVisible(False)

        self.lbl_case_hdr.setText(f"Case terpilih ({format_int_id(len(res.cases_df))})")
        self.case_search.blockSignals(True)
        self.case_search.clear()
        self.case_search.blockSignals(False)

        self.case_table.setSortingEnabled(False)
        self._case_model.set_dataframe(res.cases_df, float_decimals=2)
        configure_fast_table(self.case_table, self._case_model, row_height=34)
        self.case_table.setSortingEnabled(True)

        self.btn_open_explorer.setEnabled(False)
        self._trace_model.set_dataframe(pd.DataFrame())
        self.lbl_trace_meta.setText("Klik salah satu baris case di atas untuk melihat urutan event")

        if self._case_model.rowCount() > 0:
            self.case_table.selectRow(0)
            self._on_case_selected(self._case_model.index(0, 0), None)

    def _on_case_search(self, _text: str) -> None:
        self._case_search_timer.start()

    def _apply_case_search(self) -> None:
        self._case_model.set_search_text(self.case_search.text(), search_cols=[0])

    def _on_case_selected(self, current, _previous) -> None:
        if self._log is None or not current.isValid():
            return
        res = self._results.get(self._current_code or "")
        if res is None:
            return
        case_id = str(self._case_model.get_cell_raw(current.row(), 0))
        self._current_case_id = case_id
        self.btn_open_explorer.setEnabled(True)

        trace_df = self._log.get_case_trace(case_id)
        disp_df = format_trace_for_display(trace_df, show_extra_attrs=False)
        hl_rows = res.trigger_indices.get(case_id, set())

        self._trace_model.set_dataframe(disp_df, highlight_rows=hl_rows, float_decimals=2)
        configure_fast_table(self.trace_table, self._trace_model, row_height=34)

        meta = self._log.case_meta.get(case_id)
        dur_str = f" · durasi {format_float_id(meta[3], 2)} hari" if meta is not None else ""
        self.lbl_trace_meta.setText(
            f"{case_id} · {len(trace_df)} event{dur_str} · {len(hl_rows)} event pemicu"
        )

    def _open_selected_in_explorer(self) -> None:
        if self._current_case_id and self._current_code:
            self.open_in_explorer_requested.emit(self._current_code, self._current_case_id)

    def _export_current(self) -> None:
        if self._log is None or not self._current_code or self._current_code not in self._results:
            return
        safe_code = "".join(c if c.isalnum() else "_" for c in self._current_code.lower()).strip("_")
        default_dir = os.path.join(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "hasil_ekspor"
        )
        os.makedirs(default_dir, exist_ok=True)
        default_path = os.path.join(default_dir, f"filter_{safe_code}.csv")
        path, _ = QFileDialog.getSaveFileName(
            self,
            f"Simpan CSV — {self._current_code}",
            default_path,
            "CSV Files (*.csv);;All Files (*)",
        )
        if path:
            self.export_single_requested.emit(self._current_code, path)
