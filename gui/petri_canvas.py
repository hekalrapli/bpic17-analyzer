"""F10: Interactive Petri net QGraphicsView canvas with zoom, pan, fit-to-view, and PNG/SVG export."""

from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QImage,
    QPainter,
    QPainterPath,
    QPen,
    QPolygonF,
    QWheelEvent,
)
from PySide6.QtSvg import QSvgGenerator
from PySide6.QtWidgets import (
    QGraphicsEllipseItem,
    QGraphicsPathItem,
    QGraphicsPolygonItem,
    QGraphicsRectItem,
    QGraphicsScene,
    QGraphicsSimpleTextItem,
    QGraphicsView,
)

from core.petri_layout import EdgeLayout, NodeLayout, PetriNetLayout, compute_petri_net_layout
from gui.style import resolve_font_family


def _boundary_point(node: NodeLayout, target: QPointF) -> QPointF:
    """Compute intersection point on node's circle or rounded rectangle border facing target."""
    cx, cy = node.x, node.y
    dx = target.x() - cx
    dy = target.y() - cy
    dist = math.hypot(dx, dy)
    if dist < 1e-6:
        return QPointF(cx, cy)
    ux, uy = dx / dist, dy / dist

    if node.kind == "place":
        r = node.width / 2.0 + 1.0
        return QPointF(cx + ux * r, cy + uy * r)

    # Rectangle intersection
    hw = node.width / 2.0 + 1.0
    hh = node.height / 2.0 + 1.0
    tx = hw / abs(ux) if abs(ux) > 1e-6 else float("inf")
    ty = hh / abs(uy) if abs(uy) > 1e-6 else float("inf")
    t = min(tx, ty)
    return QPointF(cx + ux * t, cy + uy * t)


def _draw_arrowhead(
    scene: QGraphicsScene,
    tip: QPointF,
    from_pt: QPointF,
    color: QColor,
    size: float = 8.0,
) -> None:
    dx = tip.x() - from_pt.x()
    dy = tip.y() - from_pt.y()
    length = math.hypot(dx, dy)
    if length < 1e-6:
        return
    angle = math.atan2(dy, dx)
    spread = math.radians(26.0)
    p1 = QPointF(
        tip.x() - size * math.cos(angle - spread),
        tip.y() - size * math.sin(angle - spread),
    )
    p2 = QPointF(
        tip.x() - size * math.cos(angle + spread),
        tip.y() - size * math.sin(angle + spread),
    )
    poly = QPolygonF([tip, p1, p2])
    item = QGraphicsPolygonItem(poly)
    item.setBrush(QBrush(color))
    item.setPen(QPen(Qt.PenStyle.NoPen))
    item.setZValue(3.0)
    scene.addItem(item)


class PetriNetCanvas(QGraphicsView):
    """Interactive vector Petri net viewer supporting zoom, pan, fit-to-view, PNG & SVG export."""

    zoom_changed = Signal(float)  # percentage, e.g. 100.0

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._scene = QGraphicsScene(self)
        self.setScene(self._scene)
        self._layout: PetriNetLayout | None = None
        self._zoom_factor = 1.0

        self.setRenderHints(
            QPainter.RenderHint.Antialiasing
            | QPainter.RenderHint.TextAntialiasing
            | QPainter.RenderHint.SmoothPixmapTransform
        )
        self.setDragMode(QGraphicsView.DragMode.ScrollHandDrag)
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self.setResizeAnchor(QGraphicsView.ViewportAnchor.AnchorViewCenter)
        self.setBackgroundBrush(QBrush(QColor("#FCFCFE")))
        self.setFrameShape(QGraphicsView.Shape.NoFrame)
        self.setMinimumHeight(260)

    @property
    def has_model(self) -> bool:
        return self._layout is not None and len(self._layout.nodes) > 0

    def clear_model(self) -> None:
        self._layout = None
        self._scene.clear()
        self.resetTransform()
        self._zoom_factor = 1.0
        self.zoom_changed.emit(100.0)

    def render_petri_net(self, net, initial_marking, final_marking) -> PetriNetLayout:
        """Compute layout and draw all places, transitions, markings, and arcs into the scene."""
        layout = compute_petri_net_layout(net, initial_marking, final_marking)
        self._layout = layout
        self._populate_scene(layout)
        self.fit_to_view()
        return layout

    def _populate_scene(self, layout: PetriNetLayout) -> None:
        self._scene.clear()

        # Subtle background label if Alpha Miner produced isolated transitions
        if layout.isolated_header_y is not None and layout.isolated_count > 0:
            sep_pen = QPen(QColor("#E2E4EC"), 1.0, Qt.PenStyle.DashLine)
            self._scene.addLine(
                48.0,
                layout.isolated_header_y,
                max(layout.width - 48.0, 420.0),
                layout.isolated_header_y,
                sep_pen,
            )
            lbl = QGraphicsSimpleTextItem(
                f"Elemen tidak terhubung / isolated ({layout.isolated_count} node)"
            )
            f_hdr = QFont(resolve_font_family())
            f_hdr.setPixelSize(11)
            f_hdr.setWeight(QFont.Weight.Medium)
            lbl.setFont(f_hdr)
            lbl.setBrush(QBrush(QColor("#6E6E7A")))
            lbl.setPos(52.0, layout.isolated_header_y + 10.0)
            self._scene.addItem(lbl)

        # Draw edges first (z=1..3) so nodes sit cleanly on top (z=10)
        for edge in layout.edges:
            u = layout.nodes[edge.source_id]
            v = layout.nodes[edge.target_id]
            self._draw_edge(u, v, edge)

        # Draw nodes (places, transitions, silent tau)
        for node in layout.nodes.values():
            self._draw_node(node)

        # Compute tight scene rect with generous padding so curves & labels never clip
        br = self._scene.itemsBoundingRect()
        if br.isNull() or br.width() < 10:
            br = QRectF(0, 0, layout.width, layout.height)
        padded = br.adjusted(-48.0, -48.0, 48.0, 48.0)
        self._scene.setSceneRect(padded)

    def _draw_edge(self, u: NodeLayout, v: NodeLayout, edge: EdgeLayout) -> None:
        color = QColor("#7B8494") if edge.is_back_edge else QColor("#4A5568")
        pen = QPen(color, 1.45)
        if edge.is_back_edge:
            pen.setStyle(Qt.PenStyle.DashLine)

        p_u = QPointF(u.x, u.y)
        p_v = QPointF(v.x, v.y)

        path = QPainterPath()
        if edge.is_back_edge:
            # Smooth loop curve arching above or below
            ctrl_y = (u.y + v.y) / 2.0 + edge.lane_offset
            ctrl1 = QPointF(u.x + 28.0, ctrl_y)
            ctrl2 = QPointF(v.x - 28.0, ctrl_y)
            start = _boundary_point(u, ctrl1)
            end = _boundary_point(v, ctrl2)
            path.moveTo(start)
            path.cubicTo(ctrl1, ctrl2, end)
            arrow_ref = ctrl2
        elif edge.is_long_edge:
            mid_y = (u.y + v.y) / 2.0 + edge.lane_offset
            ctrl1 = QPointF(u.x + (v.x - u.x) * 0.32, mid_y)
            ctrl2 = QPointF(u.x + (v.x - u.x) * 0.68, mid_y)
            start = _boundary_point(u, ctrl1)
            end = _boundary_point(v, ctrl2)
            path.moveTo(start)
            path.cubicTo(ctrl1, ctrl2, end)
            arrow_ref = ctrl2
        else:
            dx = (v.x - u.x) * 0.45
            ctrl1 = QPointF(u.x + dx, u.y)
            ctrl2 = QPointF(v.x - dx, v.y)
            start = _boundary_point(u, ctrl1 if abs(dx) > 4 else p_v)
            end = _boundary_point(v, ctrl2 if abs(dx) > 4 else p_u)
            path.moveTo(start)
            path.cubicTo(ctrl1, ctrl2, end)
            arrow_ref = ctrl2 if math.hypot(end.x() - ctrl2.x(), end.y() - ctrl2.y()) > 2.0 else start

        item = QGraphicsPathItem(path)
        item.setPen(pen)
        item.setZValue(1.5 if edge.is_back_edge else 2.0)
        self._scene.addItem(item)
        _draw_arrowhead(self._scene, end, arrow_ref, color, size=7.5)

    def _draw_node(self, node: NodeLayout) -> None:
        x0 = node.x - node.width / 2.0
        y0 = node.y - node.height / 2.0

        if node.kind == "place":
            if node.is_initial:
                border = QColor("#15803D")
                fill = QColor("#ECFDF3")
                pen_w = 2.2
            elif node.is_final:
                border = QColor("#B91C1C")
                fill = QColor("#FEF2F2")
                pen_w = 2.0
            else:
                border = QColor("#64748B")
                fill = QColor("#FFFFFF")
                pen_w = 1.6

            circle = QGraphicsEllipseItem(x0, y0, node.width, node.height)
            circle.setBrush(QBrush(fill))
            circle.setPen(QPen(border, pen_w))
            circle.setZValue(10.0)
            tip = f"Place: {node.full_name}"
            if node.is_initial:
                tip += f"\nInitial Marking: {node.initial_tokens} token"
            if node.is_final:
                tip += f"\nFinal Marking: {node.final_tokens} token"
            circle.setToolTip(tip)
            self._scene.addItem(circle)

            # Final marking double ring (standard Petri net convention)
            if node.is_final:
                inner = QGraphicsEllipseItem(
                    x0 + 4.5, y0 + 4.5, node.width - 9.0, node.height - 9.0
                )
                inner.setBrush(QBrush(Qt.BrushStyle.NoBrush))
                inner.setPen(QPen(border, 1.5))
                inner.setZValue(11.0)
                self._scene.addItem(inner)

            # Initial marking token dot (or token count if > 1)
            if node.is_initial:
                if node.initial_tokens == 1:
                    r_tok = 5.5
                    dot = QGraphicsEllipseItem(
                        node.x - r_tok, node.y - r_tok, r_tok * 2.0, r_tok * 2.0
                    )
                    dot.setBrush(QBrush(QColor("#14532D")))
                    dot.setPen(QPen(Qt.PenStyle.NoPen))
                    dot.setZValue(12.0)
                    self._scene.addItem(dot)
                else:
                    t_item = QGraphicsSimpleTextItem(str(node.initial_tokens))
                    ft = QFont(resolve_font_family())
                    ft.setPixelSize(12)
                    ft.setWeight(QFont.Weight.Bold)
                    t_item.setFont(ft)
                    t_item.setBrush(QBrush(QColor("#14532D")))
                    tb = t_item.boundingRect()
                    t_item.setPos(node.x - tb.width() / 2.0, node.y - tb.height() / 2.0)
                    t_item.setZValue(12.0)
                    self._scene.addItem(t_item)

            # Small label underneath initial/final place
            if node.label:
                lbl = QGraphicsSimpleTextItem(node.label)
                fl = QFont(resolve_font_family())
                fl.setPixelSize(10)
                fl.setWeight(QFont.Weight.DemiBold)
                lbl.setFont(fl)
                lbl.setBrush(QBrush(border))
                lb = lbl.boundingRect()
                lbl.setPos(node.x - lb.width() / 2.0, y0 + node.height + 3.0)
                lbl.setZValue(12.0)
                self._scene.addItem(lbl)
            return

        if node.kind == "silent":
            rect = QGraphicsRectItem(x0, y0, node.width, node.height)
            rect.setBrush(QBrush(QColor("#1E293B")))
            rect.setPen(QPen(QColor("#0F172A"), 1.2))
            rect.setZValue(10.0)
            rect.setToolTip(node.full_name)
            self._scene.addItem(rect)
            return

        # Visible activity transition (crisp rounded rectangle)
        path = QPainterPath()
        path.addRoundedRect(QRectF(x0, y0, node.width, node.height), 7.0, 7.0)
        box = QGraphicsPathItem(path)
        if node.isolated:
            box.setBrush(QBrush(QColor("#F8FAFC")))
            box.setPen(QPen(QColor("#94A3B8"), 1.3, Qt.PenStyle.DashLine))
        else:
            box.setBrush(QBrush(QColor("#FFFFFF")))
            box.setPen(QPen(QColor("#334155"), 1.6))
        box.setZValue(10.0)
        box.setToolTip(f"Transisi: {node.full_name}")
        self._scene.addItem(box)

        txt = QGraphicsSimpleTextItem(node.label)
        f = QFont(resolve_font_family())
        f.setPixelSize(12)
        f.setWeight(QFont.Weight.Medium)
        txt.setFont(f)
        txt.setBrush(QBrush(QColor("#121214")))
        tb = txt.boundingRect()
        txt.setPos(node.x - tb.width() / 2.0, node.y - tb.height() / 2.0)
        txt.setZValue(11.0)
        self._scene.addItem(txt)

    # ---- Interactive Zoom / Fit controls ----
    def wheelEvent(self, event: QWheelEvent) -> None:
        if not self.has_model:
            super().wheelEvent(event)
            return
        delta = event.angleDelta().y()
        if delta > 0:
            self.zoom_by(1.15)
        elif delta < 0:
            self.zoom_by(1.0 / 1.15)
        event.accept()

    def zoom_by(self, factor: float) -> None:
        new_z = self._zoom_factor * factor
        if new_z < 0.15 or new_z > 4.5:
            return
        self.scale(factor, factor)
        self._zoom_factor = new_z
        self.zoom_changed.emit(self._zoom_factor * 100.0)

    def zoom_in(self) -> None:
        self.zoom_by(1.2)

    def zoom_out(self) -> None:
        self.zoom_by(1.0 / 1.2)

    def reset_zoom(self) -> None:
        self.resetTransform()
        self._zoom_factor = 1.0
        self.zoom_changed.emit(100.0)

    def fit_to_view(self) -> None:
        if not self.has_model:
            return
        rect = self._scene.sceneRect()
        if rect.isNull() or rect.width() <= 0:
            return
        self.resetTransform()
        self.fitInView(rect, Qt.AspectRatioMode.KeepAspectRatio)
        # Never zoom above 135% on tiny models so labels don't become gigantic
        current = self.transform().m11()
        if current > 1.35:
            self.resetTransform()
            self.scale(1.35, 1.35)
            current = 1.35
        self._zoom_factor = current
        self.zoom_changed.emit(self._zoom_factor * 100.0)

    # ---- High-DPI PNG & Vector SVG Export (F10) ----
    def export_png(self, output_path: str, scale: float = 2.0) -> str:
        """Render the complete Petri net scene to a crisp high-DPI PNG image."""
        if not self.has_model:
            raise RuntimeError("Belum ada model Petri net untuk diekspor.")
        rect = self._scene.sceneRect()
        w = max(1, int(math.ceil(rect.width() * scale)))
        h = max(1, int(math.ceil(rect.height() * scale)))
        # Cap extreme pixel dimensions while preserving aspect ratio
        max_dim = 8000
        if max(w, h) > max_dim:
            ratio = max_dim / float(max(w, h))
            w = max(1, int(w * ratio))
            h = max(1, int(h * ratio))

        img = QImage(w, h, QImage.Format.Format_ARGB32)
        img.fill(QColor("#FFFFFF"))
        painter = QPainter(img)
        painter.setRenderHints(
            QPainter.RenderHint.Antialiasing
            | QPainter.RenderHint.TextAntialiasing
            | QPainter.RenderHint.SmoothPixmapTransform
        )
        self._scene.render(painter, QRectF(0, 0, w, h), rect)
        painter.end()
        if not img.save(output_path, "PNG"):
            raise OSError(f"Gagal menyimpan file PNG ke {output_path}")
        return output_path

    def export_svg(self, output_path: str) -> str:
        """Render the complete Petri net scene to a scalable vector SVG file."""
        if not self.has_model:
            raise RuntimeError("Belum ada model Petri net untuk diekspor.")
        rect = self._scene.sceneRect()
        w = max(1, int(math.ceil(rect.width())))
        h = max(1, int(math.ceil(rect.height())))

        gen = QSvgGenerator()
        gen.setFileName(output_path)
        gen.setSize(QSize(w, h))
        gen.setViewBox(QRectF(0, 0, w, h))
        gen.setTitle("Petri Net — Process Mining Analyzer")

        painter = QPainter(gen)
        painter.setRenderHints(
            QPainter.RenderHint.Antialiasing | QPainter.RenderHint.TextAntialiasing
        )
        painter.fillRect(QRectF(0, 0, w, h), QColor("#FFFFFF"))
        self._scene.render(painter, QRectF(0, 0, w, h), rect)
        painter.end()
        return output_path
