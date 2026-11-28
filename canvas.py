"""عرض الصفحات: يرسم الظاهر فقط على شكل مربعات ويحتفظ بها في ذاكرة محدودة."""
import time
from bisect import bisect_right
from collections import OrderedDict

import pymupdf
from PySide6.QtCore import (QEasingCurve, QPoint, QPointF, QRect, QRectF, QSize,
                            Qt, QTimer, QVariantAnimation, Signal)
from PySide6.QtGui import QColor, QImage, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (QAbstractScrollArea, QListView, QListWidget,
                               QListWidgetItem, QStyle, QStyledItemDelegate)

from ui import THEMES

BASE_SCALE = 96 / 72  # 100%
GAP = 18
TILE = 768                          # بكسل
TILE_BUDGET = 220 * 1024 * 1024     # أقصى ذاكرة للمربعات
PREVIEW_WIDTH = 420                 # صورة خفيفة تظهر فوراً قبل الصورة الحادة


def to_qimage(pix):
    return QImage(pix.samples, pix.width, pix.height, pix.stride, QImage.Format_RGB888).copy()


class LRU(OrderedDict):
    def hit(self, key):
        value = self.get(key)
        if value is not None:
            self.move_to_end(key)
        return value


class Canvas(QAbstractScrollArea):
    tool_used = Signal(int, object, object, object)  # صفحة، مستطيل، نقطة، مسار
    page_changed = Signal(int)
    zoom_changed = Signal(float)

    def __init__(self):
        super().__init__()
        self.setLayoutDirection(Qt.LeftToRight)
        self.setFrameShape(QAbstractScrollArea.NoFrame)
        self.theme = "light"
        self.doc = None
        self.mode = "select"
        self.zoom = 1.0
        self.sizes, self.tops, self.versions = [], [], []
        self.content = QSize()
        self.tiles, self.previews, self.lists = LRU(), LRU(), LRU()
        self.tile_bytes = 0
        self.jobs = []
        self.hits, self.hit_index = [], -1
        self.drag = None
        self.current = -1
        self.worker = QTimer(self, singleShot=True, interval=0)
        self.worker.timeout.connect(self.render_next)
        self.anim = QVariantAnimation(self, duration=160, easingCurve=QEasingCurve.OutCubic)
        self.anim.valueChanged.connect(lambda v: self.verticalScrollBar().setValue(int(v)))
        self.verticalScrollBar().setSingleStep(40)
        self.horizontalScrollBar().setSingleStep(40)

    # ---------- التخطيط ----------
    @property
    def scale(self):
        return self.zoom * BASE_SCALE

    def set_document(self, doc, page=0):
        self.doc = doc
        self.tiles.clear()
        self.previews.clear()
        self.lists.clear()
        self.tile_bytes = 0
        self.jobs, self.hits, self.hit_index, self.drag = [], [], -1, None
        self.sizes = [(r.width, r.height) for r in (p.rect for p in doc)]
        self.versions = [0] * len(self.sizes)
        self.current = -1
        self.relayout()
        self.go_to(page)

    def invalidate(self, i):
        """الصورة القديمة تظل ظاهرة إلى أن تجهز الجديدة (بدون وميض)."""
        self.versions[i] += 1
        self.lists.pop(i, None)
        self.viewport().update()

    def relayout(self):
        y, tops = GAP, []
        s = self.scale
        for _, h in self.sizes:
            tops.append(y)
            y += round(h * s) + GAP
        self.tops = tops
        widest = max((w for w, _ in self.sizes), default=0)
        self.content = QSize(round(widest * s) + 2 * GAP, y)
        self.update_bars()
        self.viewport().update()

    def update_bars(self):
        view = self.viewport().size()
        for bar, total, page in ((self.horizontalScrollBar(), self.content.width(), view.width()),
                                 (self.verticalScrollBar(), self.content.height(), view.height())):
            bar.setPageStep(page)
            bar.setRange(0, max(0, total - page))

    def page_rect(self, i):
        """مكان الصفحة بإحداثيات النافذة."""
        w, h = (round(v * self.scale) for v in self.sizes[i])
        total = max(self.content.width(), self.viewport().width())
        return QRect((total - w) // 2 - self.horizontalScrollBar().value(),
                     self.tops[i] - self.verticalScrollBar().value(), w, h)

    def index_at(self, y):
        """رقم الصفحة عند ارتفاع y داخل المحتوى."""
        return max(0, bisect_right(self.tops, y + GAP) - 1)

    def visible_pages(self):
        if not self.sizes:
            return range(0)
        top = self.verticalScrollBar().value()
        first = self.index_at(top - GAP)
        last = self.index_at(top + self.viewport().height())
        return range(first, min(last + 1, len(self.sizes)))

    def current_page(self):
        if not self.sizes:
            return 0
        return self.index_at(self.verticalScrollBar().value() + self.viewport().height() // 3)

    def go_to(self, i):
        if 0 <= i < len(self.sizes):
            self.anim.stop()
            self.verticalScrollBar().setValue(self.tops[i] - GAP)
            bar = self.horizontalScrollBar()
            bar.setValue(bar.maximum() // 2)
            self.notify_page(i)

    def notify_page(self, i=None):
        i = self.current_page() if i is None else i
        if i != self.current:
            self.current = i
            self.page_changed.emit(i)

    def set_zoom(self, zoom, anchor=None):
        """التكبير مع تثبيت النقطة التي تحت المؤشر."""
        zoom = max(0.2, min(zoom, 6.0))
        if not self.sizes or abs(zoom - self.zoom) < 1e-6:
            return
        anchor = anchor or QPointF(self.viewport().width() / 2, self.viewport().height() / 3)
        i = self.index_at(self.verticalScrollBar().value() + anchor.y())
        r = self.page_rect(i)
        fx = (anchor.x() - r.x()) / r.width()
        fy = (anchor.y() - r.y()) / r.height()
        self.anim.stop()
        self.zoom = zoom
        self.relayout()
        w, h = (round(v * self.scale) for v in self.sizes[i])
        total = max(self.content.width(), self.viewport().width())
        self.horizontalScrollBar().setValue(round((total - w) // 2 + fx * w - anchor.x()))
        self.verticalScrollBar().setValue(round(self.tops[i] + fy * h - anchor.y()))
        self.jobs = []
        self.worker.start(70)  # انتظار قصير حتى يتوقف التكبير
        self.zoom_changed.emit(zoom)

    def fit_width(self):
        if self.sizes:
            width = self.sizes[self.current_page()][0]
            self.set_zoom(min(2.0, (self.viewport().width() - 2 * GAP - 4) / (width * BASE_SCALE)))

    def fit_page(self):
        if self.sizes:
            i = self.current_page()
            w, h = self.sizes[i]
            view = self.viewport().size()
            self.set_zoom(min((view.width() - 2 * GAP) / (w * BASE_SCALE),
                              (view.height() - 2 * GAP) / (h * BASE_SCALE)))
            self.go_to(i)

    def show_hit(self):
        pno, rect = self.hits[self.hit_index]
        r = rect * self.doc[pno].rotation_matrix
        s = self.scale
        self.anim.stop()
        self.verticalScrollBar().setValue(int(self.tops[pno] + r.y0 * s - self.viewport().height() / 3))
        page = self.page_rect(pno)
        x = page.x() + r.x0 * s
        if not 0 <= x <= self.viewport().width() - 60:
            bar = self.horizontalScrollBar()
            bar.setValue(int(bar.value() + x - self.viewport().width() / 2))
        self.viewport().update()

    # ---------- الرسم ----------
    def display_list(self, i):
        dl = self.lists.hit(i)
        if dl is None:
            dl = self.lists[i] = self.doc[i].get_displaylist()
            while len(self.lists) > 12:
                self.lists.popitem(last=False)
        return dl

    def paintEvent(self, _):
        p = QPainter(self.viewport())
        view = self.viewport().rect()
        p.fillRect(view, QColor(THEMES[self.theme]["canvas"]))
        if self.doc is None:
            return
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        dpr = self.viewport().devicePixelRatioF()
        px = self.scale * dpr               # بكسل لكل نقطة PDF
        key_scale = round(px, 4)
        side = TILE / dpr
        jobs_preview, jobs_tiles = [], []
        for i in self.visible_pages():
            r = self.page_rect(i)
            for k, alpha in ((3, 10), (1, 22)):  # ظل خفيف
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(0, 0, 0, alpha))
                p.drawRoundedRect(r.adjusted(-k, -k + 1, k, k + 1), 3, 3)
            p.fillRect(r, Qt.white)
            preview = self.previews.hit(i)
            if preview:
                p.drawPixmap(r, preview[1])
            if not preview or preview[0] != self.versions[i]:
                jobs_preview.append(("preview", i))
            shown = r.intersected(view)
            if shown.isEmpty():
                continue
            local = shown.translated(-r.topLeft())
            for ty in range(int(local.top() // side), int(local.bottom() // side) + 1):
                for tx in range(int(local.left() // side), int(local.right() // side) + 1):
                    key = (i, key_scale, tx, ty)
                    tile = self.tiles.hit(key)
                    if tile:
                        pm = tile[1]
                        p.drawPixmap(QRectF(r.x() + tx * side, r.y() + ty * side,
                                            pm.width() / dpr, pm.height() / dpr),
                                     pm, QRectF(pm.rect()))
                    if not tile or tile[0] != self.versions[i]:
                        jobs_tiles.append(("tile", i, key, px))
            self.paint_overlay(p, i, r)
        self.jobs = jobs_preview + jobs_tiles
        visible = self.visible_pages()
        for i in (visible.stop, visible.start - 1):  # تجهيز الصفحتين المجاورتين
            if 0 <= i < len(self.sizes) and i not in self.previews:
                self.jobs.append(("preview", i))
        if self.jobs and not self.worker.isActive():
            self.worker.start(0)

    def paint_overlay(self, p, i, r):
        s = self.scale
        if self.hits:
            matrix = None
            for n, (pno, rect) in enumerate(self.hits):
                if pno == i:
                    matrix = matrix or self.doc[i].rotation_matrix
                    q = rect * matrix
                    color = QColor(255, 130, 0, 120) if n == self.hit_index else QColor(255, 214, 0, 80)
                    p.fillRect(QRectF(r.x() + q.x0 * s, r.y() + q.y0 * s, q.width * s, q.height * s), color)
        d = self.drag
        if not d or d["page"] != i:
            return
        accent = QColor(THEMES["light"]["accent"])
        if self.mode == "draw":
            p.setRenderHint(QPainter.Antialiasing)
            p.setPen(QPen(QColor(220, 38, 38), 2 * s, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            p.drawPolyline([QPointF(r.x() + x * s, r.y() + y * s) for x, y in d["points"]])
            return
        a, b = d["points"][0], d["points"][-1]
        box = pymupdf.Rect(min(a[0], b[0]), min(a[1], b[1]), max(a[0], b[0]), max(a[1], b[1]))
        if self.mode in ("select", "highlight", "underline") and d["words"]:
            fill = QColor(255, 214, 0, 90) if self.mode == "highlight" else QColor(accent.red(), accent.green(), accent.blue(), 60)
            for w in d["words"]:
                if w.intersects(box):
                    p.fillRect(QRectF(r.x() + w.x0 * s, r.y() + w.y0 * s, w.width * s, w.height * s), fill)
        elif self.mode in ("highlight", "image"):
            p.setPen(QPen(accent, 1, Qt.DashLine))
            p.setBrush(QColor(accent.red(), accent.green(), accent.blue(), 35))
            p.drawRect(QRectF(r.x() + box.x0 * s, r.y() + box.y0 * s, box.width * s, box.height * s))

    def render_next(self):
        """مهمة رسم في كل دورة حتى تظل الواجهة مستجيبة."""
        if self.doc is None:
            return
        start = time.perf_counter()
        while self.jobs and time.perf_counter() - start < 0.012:
            job = self.jobs.pop(0)
            i = job[1]
            if i >= len(self.sizes):
                continue
            width, height = self.sizes[i]
            if job[0] == "preview":
                z = min(PREVIEW_WIDTH / width, 2.0)
                pix = self.display_list(i).get_pixmap(matrix=pymupdf.Matrix(z, z), alpha=False)
                self.previews[i] = (self.versions[i], QPixmap.fromImage(to_qimage(pix)))
                while len(self.previews) > 60:
                    self.previews.popitem(last=False)
            else:
                _, _, key, px = job
                step = TILE / px
                clip = pymupdf.Rect(key[2] * step, key[3] * step,
                                    min((key[2] + 1) * step, width), min((key[3] + 1) * step, height))
                if clip.is_empty:
                    continue
                pix = self.display_list(i).get_pixmap(matrix=pymupdf.Matrix(px, px), clip=clip, alpha=False)
                self.store_tile(key, QPixmap.fromImage(to_qimage(pix)), self.versions[i])
        self.viewport().update()  # الرسم يعيد حساب المهام المتبقية

    def store_tile(self, key, pm, version):
        old = self.tiles.pop(key, None)
        if old:
            self.tile_bytes -= old[1].width() * old[1].height() * 4
        self.tiles[key] = (version, pm)
        self.tile_bytes += pm.width() * pm.height() * 4
        while self.tile_bytes > TILE_BUDGET and len(self.tiles) > 1:
            _, (_, gone) = self.tiles.popitem(last=False)
            self.tile_bytes -= gone.width() * gone.height() * 4

    # ---------- الأحداث ----------
    def scrollContentsBy(self, dx, dy):
        self.viewport().update()
        self.notify_page()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.update_bars()

    def wheelEvent(self, e):
        if e.modifiers() & Qt.ControlModifier:
            self.set_zoom(self.zoom * 1.0015 ** e.angleDelta().y(), e.position())
        elif e.pixelDelta().isNull() and e.angleDelta().y() and not e.modifiers():
            bar = self.verticalScrollBar()  # تمرير ناعم بعجلة الماوس
            running = self.anim.state() == QVariantAnimation.Running
            target = self.anim.endValue() if running else bar.value()
            target = max(0, min(bar.maximum(), target - e.angleDelta().y()))
            self.anim.stop()
            self.anim.setStartValue(float(bar.value()))
            self.anim.setEndValue(float(target))
            self.anim.start()
        else:
            super().wheelEvent(e)

    def page_point(self, i, pos):
        r = self.page_rect(i)
        w, h = self.sizes[i]
        return (max(0.0, min(w, (pos.x() - r.x()) / self.scale)),
                max(0.0, min(h, (pos.y() - r.y()) / self.scale)))

    def mousePressEvent(self, e):
        if e.button() != Qt.LeftButton or self.doc is None:
            return
        pos = e.position()
        for i in self.visible_pages():
            if self.page_rect(i).contains(pos.toPoint()):
                words = []
                if self.mode in ("select", "highlight", "underline"):
                    page = self.doc[i]
                    words = [pymupdf.Rect(w[:4]) * page.rotation_matrix for w in page.get_text("words")]
                self.drag = {"page": i, "points": [self.page_point(i, pos)], "words": words}
                return

    def mouseMoveEvent(self, e):
        if self.drag:
            self.drag["points"].append(self.page_point(self.drag["page"], e.position()))
            self.viewport().update()

    def mouseReleaseEvent(self, e):
        if not self.drag or e.button() != Qt.LeftButton:
            return
        i, points = self.drag["page"], self.drag["points"]
        points.append(self.page_point(i, e.position()))
        self.drag = None
        self.viewport().update()
        a, b = points[0], points[-1]
        area = pymupdf.Rect(min(a[0], b[0]), min(a[1], b[1]), max(a[0], b[0]), max(a[1], b[1]))
        QTimer.singleShot(0, lambda: self.tool_used.emit(i, area, pymupdf.Point(b), points))

    def set_mode(self, mode):
        self.mode = mode
        shape = {"select": Qt.IBeamCursor, "highlight": Qt.IBeamCursor, "underline": Qt.IBeamCursor,
                 "erase": Qt.PointingHandCursor}.get(mode, Qt.CrossCursor)
        self.viewport().setCursor(shape)


class ThumbDelegate(QStyledItemDelegate):
    def __init__(self, view):
        super().__init__(view)
        self.view = view

    def sizeHint(self, *_):
        return QSize(150, 200)

    def paint(self, p, option, index):
        t = THEMES[self.view.theme]
        p.save()
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        selected = bool(option.state & QStyle.State_Selected)
        card = option.rect.adjusted(8, 4, -8, -4)
        if selected or option.state & QStyle.State_MouseOver:
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(t["soft" if selected else "hover"]))
            p.drawRoundedRect(card, 10, 10)
        entry = self.view.images.get(index.row())
        size = entry.size() / entry.devicePixelRatio() if entry else QSize(110, 150)
        box = QRect(QPoint(card.center().x() - size.width() // 2, card.top() + 8 + (150 - size.height()) // 2), size)
        if entry:
            p.drawPixmap(box, entry)
        else:
            p.fillRect(box, QColor("#ffffff"))
        p.setPen(QPen(QColor(t["accent" if selected else "border"]), 2 if selected else 1))
        p.setBrush(Qt.NoBrush)
        p.drawRect(box)
        p.setPen(QColor(t["accent" if selected else "muted"]))
        p.drawText(QRect(card.left(), card.bottom() - 28, card.width(), 24), Qt.AlignCenter, str(index.row() + 1))
        p.restore()


class Thumbnails(QListWidget):
    """المصغرات تُرسم فقط عندما تظهر على الشاشة."""

    def __init__(self):
        super().__init__()
        self.theme = "light"
        self.doc = None
        self.images = {}
        self.setItemDelegate(ThumbDelegate(self))
        self.setUniformItemSizes(True)
        self.setMouseTracking(True)
        self.setVerticalScrollMode(QListView.ScrollPerPixel)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.timer = QTimer(self, singleShot=True, interval=15)
        self.timer.timeout.connect(self.render_next)
        self.verticalScrollBar().valueChanged.connect(lambda _: self.timer.start())

    def set_document(self, doc):
        self.doc, self.images = doc, {}
        self.blockSignals(True)
        self.clear()
        for _ in range(doc.page_count):
            self.addItem(QListWidgetItem())
        self.blockSignals(False)
        self.timer.start()

    def refresh(self, i):
        self.render(i)
        self.viewport().update()

    def render(self, i):
        page = self.doc[i]
        dpr = self.devicePixelRatioF()
        z = min(110 / page.rect.width, 150 / page.rect.height) * dpr
        pm = QPixmap.fromImage(to_qimage(page.get_pixmap(matrix=pymupdf.Matrix(z, z), alpha=False)))
        pm.setDevicePixelRatio(dpr)
        self.images[i] = pm

    def render_next(self):
        if self.doc is None or not self.isVisible():
            return
        view = self.viewport().rect()
        first = self.indexAt(QPoint(view.center().x(), 6)).row()
        for i in range(max(0, first), self.count()):
            rect = self.visualItemRect(self.item(i))
            if rect.top() > view.bottom():
                break
            if i not in self.images:
                self.render(i)
                self.viewport().update()
                self.timer.start()
                return

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.timer.start()

    def showEvent(self, e):
        super().showEvent(e)
        self.timer.start()
