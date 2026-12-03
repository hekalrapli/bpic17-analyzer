"""Stage 2 Page (F09–F12): Process Discovery (Alpha & Inductive Miner), Petri Net Viewer, Soundness & 4 Quality Metrics."""

from __future__ import annotations

import os

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QSplitter,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from core.discovery import summarize_evaluation_interpretation
from core.models import (
    DiscoveryResult,
    EvaluationResult,
    EventLogData,
    MetricValue,
    SoundnessResult,
    format_float_id,
    format_int_id,
)
from gui.petri_canvas import PetriNetCanvas
from gui.style import COLORS, MONO_FONT_FAMILY, apply_card_shadow, wrap_empty_state


class MetricCard(QFrame):
    """Crisp single-metric card for Soundness, Fitness, Precision, Generalization, Simplicity."""

    def __init__(self, title: str, func_hint: str, parent=None) -> None:
        super().__init__(parent)
        self.setProperty("card", "true")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        apply_card_shadow(self)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 12, 14, 12)
        lay.setSpacing(4)

        self.lbl_title = QLabel(title)
        self.lbl_title.setProperty("role", "statTitle")
        lay.addWidget(self.lbl_title)

        self.lbl_val = QLabel("—")
        self.lbl_val.setStyleSheet(
            f"font-size: 20px; font-weight: 700; color: {COLORS['text_primary']};"
        )
        lay.addWidget(self.lbl_val)

        self.lbl_sub = QLabel(func_hint)
        self.lbl_sub.setProperty("role", "metaMuted")
        self.lbl_sub.setWordWrap(True)
        lay.addWidget(self.lbl_sub)
        lay.addStretch()

        self._default_hint = func_hint

    def reset(self) -> None:
        self.lbl_val.setText("—")
        self.lbl_val.setStyleSheet(
            f"font-size: 20px; font-weight: 700; color: {COLORS['text_muted']};"
        )
        self.lbl_sub.setText(self._default_hint)

    def set_soundness(self, snd: SoundnessResult) -> None:
        self.lbl_val.setText(snd.status)
        if snd.status == "Sound":
            color = COLORS["success"]
        elif snd.status == "Not Sound":
            color = COLORS["danger"]
        else:
            color = COLORS["warning"]
        self.lbl_val.setStyleSheet(f"font-size: 20px; font-weight: 700; color: {color};")
        note = f"Waktu: {format_float_id(snd.elapsed_seconds, 2)} dtk"
        if snd.timed_out:
            note += " · timeout WOFLAN"
        elif snd.diagnostics:
            conclusive = snd.diagnostics[-1]
            note += f" · {conclusive[:58]}"
        self.lbl_sub.setText(note)

    def set_metric(self, m: MetricValue) -> None:
        self.lbl_val.setText(m.display)
        if m.status == "OK":
            color = COLORS["text_primary"]
            sub = m.detail or f"Waktu: {format_float_id(m.elapsed_seconds, 2)} dtk"
        else:
            color = COLORS["warning"]
            sub = f"Gagal: {m.error[:70]}" if m.error else "Gagal dihitung"
        self.lbl_val.setStyleSheet(f"font-size: 20px; font-weight: 700; color: {color};")
        self.lbl_sub.setText(sub)


class DiscoveryPage(QWidget):
    """F09–F12: Process Discovery (Alpha & Inductive Miner), Petri Net viewer, Soundness & 4 Quality Metrics."""

    discover_requested = Signal(str, float, int)  # (algo_key, noise_threshold, max_cases_or_0)
    evaluate_requested = Signal(float)  # (soundness_timeout_seconds)
    reset_requested = Signal()
    export_eval_csv_requested = Signal(str)  # (output_path)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._log: EventLogData | None = None
        self._discovery: DiscoveryResult | None = None
        self._evaluation: EvaluationResult | None = None

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)

        self.empty_label = QLabel(
            "Belum ada event log. Buka file XES di tab Data (misalnya Sepsis Cases atau BPIC17)."
        )
        self.empty_label.setProperty("role", "muted")
        self._empty_wrap = wrap_empty_state(self.empty_label)
        root.addWidget(self._empty_wrap)

        self.content = QWidget()
        self.content.setProperty("surface", "true")
        self.content.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        lay = QVBoxLayout(self.content)
        lay.setContentsMargins(24, 18, 24, 14)
        lay.setSpacing(12)
        root.addWidget(self.content)

        # ---- Top Control Card ----
        ctrl_card = QFrame()
        ctrl_card.setProperty("card", "true")
        ctrl_card.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        cc_lay = QVBoxLayout(ctrl_card)
        cc_lay.setContentsMargins(16, 12, 16, 12)
        cc_lay.setSpacing(10)

        row1 = QHBoxLayout()
        row1.setSpacing(10)

        lbl_algo = QLabel("Algoritma")
        lbl_algo.setProperty("role", "muted")
        self.cmb_algo = QComboBox()
        self.cmb_algo.addItem("Alpha Miner (default)", "alpha")
        self.cmb_algo.addItem("Inductive Miner", "inductive")
        self.cmb_algo.setMinimumWidth(175)
        self.cmb_algo.currentIndexChanged.connect(self._on_algo_changed)

        self.lbl_noise = QLabel("Noise threshold")
        self.lbl_noise.setProperty("role", "muted")
        self.spin_noise = QDoubleSpinBox()
        self.spin_noise.setRange(0.0, 1.0)
        self.spin_noise.setSingleStep(0.05)
        self.spin_noise.setDecimals(2)
        self.spin_noise.setValue(0.0)
        self.spin_noise.setFixedWidth(74)
        self.spin_noise.setToolTip("Baseline Exercise 11.10: noise_threshold = 0.00")

        lbl_scope = QLabel("Cakupan")
        lbl_scope.setProperty("role", "muted")
        self.cmb_scope = QComboBox()
        self.cmb_scope.addItem("Seluruh log", "all")
        self.cmb_scope.addItem("Subset (N case pertama)", "subset")
        self.cmb_scope.currentIndexChanged.connect(self._on_scope_changed)

        self.spin_subset = QSpinBox()
        self.spin_subset.setRange(5, 100000)
        self.spin_subset.setValue(200)
        self.spin_subset.setSuffix(" case")
        self.spin_subset.setFixedWidth(104)
        self.spin_subset.setVisible(False)

        lbl_to = QLabel("Timeout soundness")
        lbl_to.setProperty("role", "muted")
        self.spin_timeout = QSpinBox()
        self.spin_timeout.setRange(5, 180)
        self.spin_timeout.setValue(30)
        self.spin_timeout.setSuffix(" dtk")
        self.spin_timeout.setFixedWidth(80)
        self.spin_timeout.setToolTip(
            "Batas waktu pemeriksaan WOFLAN (pm4py.check_soundness). "
            "Jika melebihi batas waktu, status ditampilkan N/A beserta alasannya."
        )

        row1.addWidget(lbl_algo)
        row1.addWidget(self.cmb_algo)
        row1.addWidget(self.lbl_noise)
        row1.addWidget(self.spin_noise)
        row1.addSpacing(6)
        row1.addWidget(lbl_scope)
        row1.addWidget(self.cmb_scope)
        row1.addWidget(self.spin_subset)
        row1.addSpacing(6)
        row1.addWidget(lbl_to)
        row1.addWidget(self.spin_timeout)
        row1.addStretch()
        cc_lay.addLayout(row1)

        row2 = QHBoxLayout()
        row2.setSpacing(8)
        self.btn_discover = QPushButton("1. Jalankan Discovery")
        self.btn_discover.setProperty("primary", "true")
        self.btn_discover.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_discover.clicked.connect(self._emit_discover)

        self.btn_evaluate = QPushButton("2. Evaluasi Soundness && Metrik")
        self.btn_evaluate.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_evaluate.setEnabled(False)
        self.btn_evaluate.clicked.connect(self._emit_evaluate)

        self.btn_reset = QPushButton("Reset")
        self.btn_reset.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_reset.setEnabled(False)
        self.btn_reset.clicked.connect(self.reset_requested.emit)

        self.btn_export_csv = QPushButton("Ekspor metrik CSV")
        self.btn_export_csv.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_export_csv.setEnabled(False)
        self.btn_export_csv.clicked.connect(self._export_csv_dialog)

        row2.addWidget(self.btn_discover)
        row2.addWidget(self.btn_evaluate)
        row2.addWidget(self.btn_reset)
        row2.addWidget(self.btn_export_csv)
        row2.addStretch()

        self.lbl_meta = QLabel("Pilih algoritma lalu klik '1. Jalankan Discovery'.")
        self.lbl_meta.setProperty("role", "metaMuted")
        self.lbl_meta.setWordWrap(True)
        row2.addWidget(self.lbl_meta)
        cc_lay.addLayout(row2)

        lay.addWidget(ctrl_card)

        # Error feedback banner (hidden unless error)
        self.lbl_error = QLabel("")
        self.lbl_error.setProperty("role", "error")
        self.lbl_error.setWordWrap(True)
        self.lbl_error.setVisible(False)
        lay.addWidget(self.lbl_error)

        # ---- Main Vertical Splitter: Petri Net Viewer (top) + Soundness & 4 Quality Metrics (bottom) ----
        self.splitter = QSplitter(Qt.Orientation.Vertical)

        # Top: Petri net card
        vis_card = QFrame()
        vis_card.setProperty("card", "true")
        vis_card.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        vc_lay = QVBoxLayout(vis_card)
        vc_lay.setContentsMargins(14, 10, 14, 12)
        vc_lay.setSpacing(8)

        vis_hdr = QHBoxLayout()
        vis_hdr.setSpacing(8)
        lbl_vis = QLabel("Visualisasi Petri Net")
        lbl_vis.setProperty("role", "sectionTitle")

        self.btn_zoom_out = QPushButton("−")
        self.btn_zoom_out.setFixedWidth(34)
        self.btn_zoom_out.setStyleSheet("padding: 0px;")
        self.btn_zoom_out.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_zoom_out.clicked.connect(lambda: self.canvas.zoom_out())

        self.lbl_zoom = QLabel("100%")
        self.lbl_zoom.setFixedWidth(44)
        self.lbl_zoom.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_zoom.setProperty("role", "metaMuted")

        self.btn_zoom_in = QPushButton("+")
        self.btn_zoom_in.setFixedWidth(34)
        self.btn_zoom_in.setStyleSheet("padding: 0px;")
        self.btn_zoom_in.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_zoom_in.clicked.connect(lambda: self.canvas.zoom_in())

        self.btn_fit = QPushButton("Pas layar")
        self.btn_fit.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_fit.clicked.connect(lambda: self.canvas.fit_to_view())

        self.btn_100 = QPushButton("1:1")
        self.btn_100.setFixedWidth(44)
        self.btn_100.setStyleSheet("padding: 0px;")
        self.btn_100.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_100.clicked.connect(lambda: self.canvas.reset_zoom())

        self.btn_export_png = QPushButton("Ekspor PNG")
        self.btn_export_png.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_export_png.setEnabled(False)
        self.btn_export_png.clicked.connect(self._export_png_dialog)

        self.btn_export_svg = QPushButton("Ekspor SVG")
        self.btn_export_svg.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_export_svg.setEnabled(False)
        self.btn_export_svg.clicked.connect(self._export_svg_dialog)

        vis_hdr.addWidget(lbl_vis)
        vis_hdr.addStretch()
        vis_hdr.addWidget(self.btn_zoom_out)
        vis_hdr.addWidget(self.lbl_zoom)
        vis_hdr.addWidget(self.btn_zoom_in)
        vis_hdr.addWidget(self.btn_fit)
        vis_hdr.addWidget(self.btn_100)
        vis_hdr.addSpacing(6)
        vis_hdr.addWidget(self.btn_export_png)
        vis_hdr.addWidget(self.btn_export_svg)
        vc_lay.addLayout(vis_hdr)

        self.lbl_marking = QLabel("")
        self.lbl_marking.setStyleSheet(
            f"font-family:'{MONO_FONT_FAMILY}',Consolas,monospace;font-size:11px;color:{COLORS['text_secondary']};"
        )
        self.lbl_marking.setWordWrap(True)
        self.lbl_marking.setVisible(False)
        vc_lay.addWidget(self.lbl_marking)

        canvas_wrap = QFrame()
        canvas_wrap.setProperty("tableCard", "true")
        canvas_wrap.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        cw_lay = QVBoxLayout(canvas_wrap)
        cw_lay.setContentsMargins(2, 2, 2, 2)
        self.canvas = PetriNetCanvas()
        self.canvas.zoom_changed.connect(lambda pct: self.lbl_zoom.setText(f"{int(round(pct))}%"))
        cw_lay.addWidget(self.canvas)
        vc_lay.addWidget(canvas_wrap, stretch=1)

        legend = QLabel(
            "● M₀ Initial  ·  ◎ Mf Final  ·  ○ Place  ·  ▭ Transisi  ·  ▪ Silent (τ)  ·  "
            "Garis putus = Loop  ·  Scroll = zoom, seret = geser"
        )
        legend.setProperty("role", "metaMuted")
        vc_lay.addWidget(legend)
        self.splitter.addWidget(vis_card)

        # Bottom: Correctness + 4 Quality Dimensions + Diagnostics
        eval_panel = QWidget()
        ep_lay = QVBoxLayout(eval_panel)
        ep_lay.setContentsMargins(0, 8, 0, 0)
        ep_lay.setSpacing(10)

        cards_row = QHBoxLayout()
        cards_row.setSpacing(10)
        self.card_soundness = MetricCard("Soundness (F11)", "pm4py.check_soundness")
        self.card_fitness = MetricCard("Fitness (F12)", "fitness_token_based_replay")
        self.card_precision = MetricCard("Precision (F12)", "precision_token_based_replay")
        self.card_generalization = MetricCard("Generalization (F12)", "generalization_tbr")
        self.card_simplicity = MetricCard("Simplicity (F12)", "simplicity_petri_net")

        for c in (
            self.card_soundness,
            self.card_fitness,
            self.card_precision,
            self.card_generalization,
            self.card_simplicity,
        ):
            cards_row.addWidget(c, stretch=1)
        ep_lay.addLayout(cards_row)

        diag_card = QFrame()
        diag_card.setProperty("card", "true")
        diag_card.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        dc_lay = QVBoxLayout(diag_card)
        dc_lay.setContentsMargins(14, 10, 14, 10)
        dc_lay.setSpacing(6)

        diag_hdr = QHBoxLayout()
        lbl_diag = QLabel("Diagnostik Soundness & Ringkasan Interpretasi")
        lbl_diag.setProperty("role", "sectionTitle")
        self.lbl_eval_meta = QLabel("")
        self.lbl_eval_meta.setProperty("role", "metaMuted")
        diag_hdr.addWidget(lbl_diag)
        diag_hdr.addStretch()
        diag_hdr.addWidget(self.lbl_eval_meta)
        dc_lay.addLayout(diag_hdr)

        self.txt_diagnostics = QTextEdit()
        self.txt_diagnostics.setReadOnly(True)
        self.txt_diagnostics.setMinimumHeight(88)
        self.txt_diagnostics.setMaximumHeight(160)
        self.txt_diagnostics.setPlaceholderText(
            "Klik '2. Evaluasi Soundness & Metrik' setelah discovery selesai untuk melihat diagnostik dan ringkasan kualitas model."
        )
        dc_lay.addWidget(self.txt_diagnostics)
        ep_lay.addWidget(diag_card, stretch=1)

        self.splitter.addWidget(eval_panel)
        self.splitter.setSizes([430, 260])
        lay.addWidget(self.splitter, stretch=1)

        self._on_algo_changed()
        self.content.setVisible(False)

    def _on_algo_changed(self) -> None:
        is_ind = self.cmb_algo.currentData() == "inductive"
        self.lbl_noise.setVisible(is_ind)
        self.spin_noise.setVisible(is_ind)

    def _on_scope_changed(self) -> None:
        is_sub = self.cmb_scope.currentData() == "subset"
        self.spin_subset.setVisible(is_sub)

    def set_busy(self, busy: bool) -> None:
        has_log = self._log is not None
        has_disc = self._discovery is not None
        self.btn_discover.setEnabled(not busy and has_log)
        self.btn_evaluate.setEnabled(not busy and has_log and has_disc)
        self.btn_reset.setEnabled(not busy and has_disc)
        self.btn_export_csv.setEnabled(not busy and has_disc)
        self.btn_export_png.setEnabled(not busy and self.canvas.has_model)
        self.btn_export_svg.setEnabled(not busy and self.canvas.has_model)
        self.cmb_algo.setEnabled(not busy)
        self.spin_noise.setEnabled(not busy)
        self.cmb_scope.setEnabled(not busy)
        self.spin_subset.setEnabled(not busy)
        self.spin_timeout.setEnabled(not busy)

    def set_log(self, log: EventLogData) -> None:
        self._log = log
        self._empty_wrap.setVisible(False)
        self.content.setVisible(True)
        self.spin_subset.setMaximum(max(5, log.total_cases))
        self.spin_subset.setValue(min(200, max(5, log.total_cases)))
        self.clear_model()
        self.lbl_meta.setText(
            f"Log siap: {log.file_name} ({format_int_id(log.total_cases)} case · "
            f"{format_int_id(log.total_events)} event)"
        )
        self.set_busy(False)

    def clear_log(self) -> None:
        self._log = None
        self.clear_model()
        self.content.setVisible(False)
        self._empty_wrap.setVisible(True)

    def clear_model(self) -> None:
        """Clear previous discovery & evaluation outputs so stale results are never shown as new."""
        self._discovery = None
        self._evaluation = None
        self.lbl_error.setVisible(False)
        self.lbl_marking.setText("")
        self.lbl_marking.setVisible(False)
        self.canvas.clear_model()
        self._reset_eval_cards()
        self.set_busy(False)

    def _reset_eval_cards(self) -> None:
        for c in (
            self.card_soundness,
            self.card_fitness,
            self.card_precision,
            self.card_generalization,
            self.card_simplicity,
        ):
            c.reset()
        self.txt_diagnostics.clear()
        self.lbl_eval_meta.setText("")

    def show_error(self, message: str) -> None:
        """Display informative error and guarantee stale previous results are cleared."""
        self.lbl_error.setText(f"Gagal: {message}")
        self.lbl_error.setVisible(True)

    def set_discovery_result(self, disc: DiscoveryResult) -> None:
        self._discovery = disc
        self._evaluation = None
        self.lbl_error.setVisible(False)
        self._reset_eval_cards()

        param_str = (
            f"noise_threshold = {disc.parameters['noise_threshold']:.2f}"
            if "noise_threshold" in disc.parameters
            else "default"
        )
        self.lbl_meta.setText(
            f"{disc.algorithm_name} ({param_str})  ·  {disc.subset_label}: "
            f"{format_int_id(disc.evaluated_cases)} case, {format_int_id(disc.evaluated_events)} event  ·  "
            f"Discovery: {format_float_id(disc.discovery_seconds, 3)} dtk  ·  PM4Py {disc.pm4py_version}"
        )
        self.lbl_marking.setText(
            f"{disc.place_count} place · {disc.transition_count} transisi "
            f"({disc.visible_transition_count} visible, {disc.silent_transition_count} τ) · "
            f"{disc.arc_count} arc   |   Initial Marking M₀ = {disc.initial_marking_text}   ·   "
            f"Final Marking Mf = {disc.final_marking_text}"
        )
        self.lbl_marking.setVisible(True)

        self.canvas.render_petri_net(disc.net, disc.initial_marking, disc.final_marking)
        self.set_busy(False)

    def set_evaluation_result(self, ev: EvaluationResult) -> None:
        self._evaluation = ev
        self.lbl_error.setVisible(False)
        self.card_soundness.set_soundness(ev.soundness)
        self.card_fitness.set_metric(ev.fitness)
        self.card_precision.set_metric(ev.precision)
        self.card_generalization.set_metric(ev.generalization)
        self.card_simplicity.set_metric(ev.simplicity)

        self.lbl_eval_meta.setText(
            f"Dievaluasi pada {ev.evaluated_at} · Total waktu evaluasi: "
            f"{format_float_id(ev.total_eval_seconds, 2)} dtk · PM4Py {ev.pm4py_version}"
        )
        summary = summarize_evaluation_interpretation(ev)
        self.txt_diagnostics.setPlainText(summary)
        self.set_busy(False)

    def _emit_discover(self) -> None:
        if self._log is None:
            return
        # Clear stale results BEFORE starting new discovery (PDF Section 4 requirement)
        self.clear_model()
        algo = str(self.cmb_algo.currentData() or "alpha")
        noise = float(self.spin_noise.value())
        max_cases = int(self.spin_subset.value()) if self.cmb_scope.currentData() == "subset" else 0
        self.discover_requested.emit(algo, noise, max_cases)

    def _emit_evaluate(self) -> None:
        if self._discovery is None:
            return
        self._reset_eval_cards()
        self.lbl_error.setVisible(False)
        self.evaluate_requested.emit(float(self.spin_timeout.value()))

    def _default_export_dir(self) -> str:
        out = os.path.join(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "hasil_ekspor"
        )
        os.makedirs(out, exist_ok=True)
        return out

    def _export_png_dialog(self) -> None:
        if self._discovery is None or not self.canvas.has_model:
            return
        default_path = os.path.join(
            self._default_export_dir(), f"petri_net_{self._discovery.algorithm_key}.png"
        )
        path, _ = QFileDialog.getSaveFileName(
            self, "Simpan Petri Net (PNG)", default_path, "PNG Image (*.png)"
        )
        if not path:
            return
        try:
            self.canvas.export_png(path, scale=2.0)
            QMessageBox.information(self, "Ekspor PNG Berhasil", f"Gambar Petri net disimpan ke:\n{path}")
        except Exception as exc:
            QMessageBox.critical(self, "Gagal Ekspor PNG", str(exc))

    def _export_svg_dialog(self) -> None:
        if self._discovery is None or not self.canvas.has_model:
            return
        default_path = os.path.join(
            self._default_export_dir(), f"petri_net_{self._discovery.algorithm_key}.svg"
        )
        path, _ = QFileDialog.getSaveFileName(
            self, "Simpan Petri Net (SVG)", default_path, "SVG Vector Image (*.svg)"
        )
        if not path:
            return
        try:
            self.canvas.export_svg(path)
            QMessageBox.information(self, "Ekspor SVG Berhasil", f"Vektor Petri net disimpan ke:\n{path}")
        except Exception as exc:
            QMessageBox.critical(self, "Gagal Ekspor SVG", str(exc))

    def _export_csv_dialog(self) -> None:
        if self._discovery is None:
            return
        default_path = os.path.join(
            self._default_export_dir(), f"evaluasi_{self._discovery.algorithm_key}.csv"
        )
        path, _ = QFileDialog.getSaveFileName(
            self, "Simpan Metrik Evaluasi (CSV)", default_path, "CSV Files (*.csv)"
        )
        if path:
            self.export_eval_csv_requested.emit(path)
