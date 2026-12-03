"""F07: Halaman Kasus (Case Explorer) — search any case, inspect full trace & trigger highlights."""

from __future__ import annotations

import pandas as pd
from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QSplitter,
    QTableView,
    QVBoxLayout,
    QWidget,
)

from core.engine import QUESTION_META, QUESTION_ORDER
from core.models import AnalysisResult, EventLogData, format_float_id, format_int_id
from gui.style import COLORS, MONO_FONT_FAMILY, wrap_empty_state
from gui.table_models import DataFrameTableModel, configure_fast_table, format_trace_for_display


class KasusPage(QWidget):
    """Halaman Kasus (F07): pilih sumber (Semua / hasil soal), cari case ID, lihat trace lengkap."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._log: EventLogData | None = None
        self._results: dict[str, AnalysisResult] = {}
        self._current_case_id: str | None = None
        self._active_triggers: dict[str, set[int]] = {}

        root = QVBoxLayout(self)
        root.setContentsMargins(32, 28, 32, 20)
        root.setSpacing(16)

        self.empty_label = QLabel("Belum ada log. Buka file di tab Data.")
        self.empty_label.setProperty("role", "muted")
        self._empty_wrap = wrap_empty_state(self.empty_label)
        root.addWidget(self._empty_wrap)

        self.content = QWidget()
        lay = QVBoxLayout(self.content)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(16)
        root.addWidget(self.content)

        # Top controls bar
        bar = QHBoxLayout()
        bar.setSpacing(12)

        lbl_src = QLabel("Sumber")
        lbl_src.setProperty("role", "muted")
        self.cmb_source = QComboBox()
        self.cmb_source.setMinimumWidth(230)
        self.cmb_source.currentIndexChanged.connect(self._on_source_changed)

        lbl_search = QLabel("Cari")
        lbl_search.setProperty("role", "muted")
        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("Cari Case ID…")
        self.search_input.setFixedWidth(240)
        self.search_input.textChanged.connect(self._on_search)

        self.lbl_count = QLabel("0 case")
        self.lbl_count.setProperty("role", "countPill")

        bar.addWidget(lbl_src)
        bar.addWidget(self.cmb_source)
        bar.addSpacing(8)
        bar.addWidget(lbl_search)
        bar.addWidget(self.search_input)
        bar.addStretch()
        bar.addWidget(self.lbl_count)
        lay.addLayout(bar)

        # Horizontal splitter: Case list card (left) + Trace detail card (right)
        split = QSplitter(Qt.Orientation.Horizontal)

        self._case_model = DataFrameTableModel(parent=self)
        self._search_timer = QTimer(self)
        self._search_timer.setSingleShot(True)
        self._search_timer.setInterval(150)
        self._search_timer.timeout.connect(self._apply_search)

        left_wrap = QWidget()
        lw_lay = QVBoxLayout(left_wrap)
        lw_lay.setContentsMargins(0, 0, 8, 0)
        case_card = QFrame()
        case_card.setProperty("tableCard", "true")
        case_card.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        cc_lay = QVBoxLayout(case_card)
        cc_lay.setContentsMargins(6, 6, 6, 6)

        self.case_table = QTableView()
        self.case_table.setModel(self._case_model)
        self.case_table.setSortingEnabled(True)
        self.case_table.setSelectionBehavior(QTableView.SelectionBehavior.SelectRows)
        self.case_table.setSelectionMode(QTableView.SelectionMode.SingleSelection)
        self.case_table.selectionModel().currentRowChanged.connect(self._on_case_selected)
        cc_lay.addWidget(self.case_table)
        lw_lay.addWidget(case_card)
        split.addWidget(left_wrap)

        right_wrap = QWidget()
        rw_lay = QVBoxLayout(right_wrap)
        rw_lay.setContentsMargins(8, 0, 0, 0)

        right = QFrame()
        right.setProperty("card", "true")
        right.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        r_lay = QVBoxLayout(right)
        r_lay.setContentsMargins(16, 16, 16, 14)
        r_lay.setSpacing(12)

        hdr_row = QHBoxLayout()
        hdr_text = QVBoxLayout()
        hdr_text.setSpacing(2)
        self.lbl_case_id = QLabel("Pilih case di sebelah kiri")
        self.lbl_case_id.setProperty("role", "mono")
        self.lbl_case_id.setStyleSheet(
            f"font-family:'{MONO_FONT_FAMILY}',Consolas,monospace;font-size:13px;font-weight:600;"
        )
        self.lbl_case_meta = QLabel("")
        self.lbl_case_meta.setProperty("role", "muted")
        hdr_text.addWidget(self.lbl_case_id)
        hdr_text.addWidget(self.lbl_case_meta)
        hdr_row.addLayout(hdr_text)
        hdr_row.addStretch()

        self.lbl_hl_legend = QWidget()
        hl_lay = QHBoxLayout(self.lbl_hl_legend)
        hl_lay.setContentsMargins(0, 0, 0, 0)
        hl_lay.setSpacing(6)
        swatch = QFrame()
        swatch.setFixedSize(13, 13)
        swatch.setStyleSheet(
            f"background:{COLORS['trace_highlight']};border:1px solid {COLORS['border_strong']};border-radius:3px;"
        )
        hl_txt = QLabel("event pemicu")
        hl_txt.setProperty("role", "muted")
        hl_lay.addWidget(swatch)
        hl_lay.addWidget(hl_txt)
        self.lbl_hl_legend.setVisible(False)
        hdr_row.addWidget(self.lbl_hl_legend, alignment=Qt.AlignmentFlag.AlignTop)
        r_lay.addLayout(hdr_row)

        trace_wrap = QFrame()
        trace_wrap.setProperty("tableCard", "true")
        trace_wrap.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        tw_lay = QVBoxLayout(trace_wrap)
        tw_lay.setContentsMargins(6, 6, 6, 6)

        self._trace_model = DataFrameTableModel(parent=self)
        self.trace_table = QTableView()
        self.trace_table.setModel(self._trace_model)
        self.trace_table.setSelectionBehavior(QTableView.SelectionBehavior.SelectRows)
        self.trace_table.verticalHeader().setVisible(False)
        self.trace_table.verticalHeader().setDefaultSectionSize(34)
        tw_lay.addWidget(self.trace_table)
        r_lay.addWidget(trace_wrap, stretch=1)

        footer = QHBoxLayout()
        self.chk_extra_attrs = QCheckBox("Tampilkan atribut tambahan XES")
        self.chk_extra_attrs.toggled.connect(self._reload_current_trace)
        footer.addWidget(self.chk_extra_attrs)
        footer.addStretch()
        r_lay.addLayout(footer)

        rw_lay.addWidget(right)
        split.addWidget(right_wrap)
        split.setSizes([450, 620])
        lay.addWidget(split, stretch=1)

        self.content.setVisible(False)

    def set_log(self, log: EventLogData) -> None:
        self._log = log
        self._results.clear()
        self._current_case_id = None
        self._empty_wrap.setVisible(False)
        self.content.setVisible(True)
        self._rebuild_source_dropdown()
        self._load_source("ALL")

    def clear_log(self) -> None:
        self._log = None
        self._results.clear()
        self.content.setVisible(False)
        self._empty_wrap.setVisible(True)

    def update_results(self, results: dict[str, AnalysisResult]) -> None:
        self._results = dict(results)
        prev_key = self.cmb_source.currentData()
        self._rebuild_source_dropdown(select_key=prev_key)

    def focus_case(self, source_key: str, case_id: str) -> None:
        """Jump directly to a specific source filter and select case_id."""
        if self._log is None:
            return
        idx = self.cmb_source.findData(source_key)
        if idx < 0:
            idx = 0
        self.cmb_source.blockSignals(True)
        self.cmb_source.setCurrentIndex(idx)
        self.cmb_source.blockSignals(False)
        self._load_source(self.cmb_source.currentData())

        self.search_input.blockSignals(True)
        self.search_input.setText(case_id)
        self.search_input.blockSignals(False)
        self._case_model.set_search_text(case_id, search_cols=[0])
        self._update_count_label()
        if self._case_model.rowCount() > 0:
            self.case_table.selectRow(0)
            self._on_case_selected(self._case_model.index(0, 0), None)

    def _rebuild_source_dropdown(self, select_key: str | None = None) -> None:
        self.cmb_source.blockSignals(True)
        self.cmb_source.clear()
        self.cmb_source.addItem("Semua case", "ALL")
        seen: set[str] = set()
        for code in QUESTION_ORDER:
            if code in self._results:
                meta = QUESTION_META[code]
                cnt = len(self._results[code].cases_df)
                self.cmb_source.addItem(
                    f"{code} — {meta['short']} ({format_int_id(cnt)})", code
                )
                seen.add(code)
        for code, res in self._results.items():
            if code in seen:
                continue
            cnt = len(res.cases_df)
            self.cmb_source.addItem(f"{res.short_label} ({format_int_id(cnt)})", code)
        target_idx = 0
        if select_key:
            found = self.cmb_source.findData(select_key)
            if found >= 0:
                target_idx = found
        self.cmb_source.setCurrentIndex(target_idx)
        self.cmb_source.blockSignals(False)

    def _on_source_changed(self) -> None:
        key = self.cmb_source.currentData()
        if key:
            self._load_source(str(key))

    def _load_source(self, source_key: str) -> None:
        if self._log is None:
            return
        self.search_input.clear()
        if source_key == "ALL" or source_key not in self._results:
            cd = self._log.case_durations_df
            df = pd.DataFrame(
                {
                    "Case ID": cd["case_id"],
                    "Event": cd["event_count"].astype(int),
                    "Durasi (hari)": cd["duration_days"].round(2),
                }
            )
            self._active_triggers = {}
        else:
            res = self._results[source_key]
            df = res.cases_df.copy()
            self._active_triggers = res.trigger_indices

        self.case_table.setSortingEnabled(False)
        self._case_model.set_dataframe(df, float_decimals=2)
        configure_fast_table(self.case_table, self._case_model, row_height=34)
        if self._case_model.columnCount() > 0 and self.case_table.columnWidth(0) > 220:
            self.case_table.setColumnWidth(0, 220)
        self.case_table.setSortingEnabled(True)
        self._update_count_label()

        if len(df) > 0:
            self.case_table.selectRow(0)
            self._on_case_selected(self._case_model.index(0, 0), None)
        else:
            self._current_case_id = None
            self.lbl_case_id.setText("Tidak ada case")
            self.lbl_case_meta.setText("")
            self._trace_model.set_dataframe(pd.DataFrame())

    def _on_search(self, _text: str) -> None:
        self._search_timer.start()

    def _apply_search(self) -> None:
        self._case_model.set_search_text(self.search_input.text(), search_cols=[0])
        self._update_count_label()
        if self._case_model.rowCount() > 0:
            self.case_table.selectRow(0)
            self._on_case_selected(self._case_model.index(0, 0), None)

    def _update_count_label(self) -> None:
        shown = self._case_model.rowCount()
        total = self._case_model.total_unfiltered_rows
        if shown == total:
            self.lbl_count.setText(f"{format_int_id(total)} case")
        else:
            self.lbl_count.setText(f"{format_int_id(shown)} dari {format_int_id(total)} case")

    def _on_case_selected(self, current, _previous) -> None:
        if self._log is None or not current.isValid():
            return
        row = current.row()
        if row < 0 or row >= self._case_model.rowCount():
            return
        self._current_case_id = str(self._case_model.get_cell_raw(row, 0))
        self._reload_current_trace()

    def _reload_current_trace(self) -> None:
        if self._log is None or not self._current_case_id:
            return
        cid = self._current_case_id
        trace_df = self._log.get_case_trace(cid)
        disp_df = format_trace_for_display(trace_df, show_extra_attrs=self.chk_extra_attrs.isChecked())
        hl_rows = self._active_triggers.get(cid, set())

        self.lbl_case_id.setText(cid)
        meta = self._log.case_meta.get(cid)
        if meta is not None:
            _cnt, st_ts, en_ts, dur_d = meta
            st = st_ts.strftime("%Y-%m-%d %H:%M")
            en = en_ts.strftime("%Y-%m-%d %H:%M")
            dur = format_float_id(dur_d, 2)
            self.lbl_case_meta.setText(f"{format_int_id(len(trace_df))} event · {st} → {en} · {dur} hari")
        else:
            self.lbl_case_meta.setText(f"{format_int_id(len(trace_df))} event")

        self.lbl_hl_legend.setVisible(bool(hl_rows))
        self._trace_model.set_dataframe(disp_df, highlight_rows=hl_rows)
        configure_fast_table(self.trace_table, self._trace_model, row_height=34)
