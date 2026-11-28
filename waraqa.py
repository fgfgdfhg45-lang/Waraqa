"""ورقة PDF - قارئ ومحرر PDF بسيط ومجاني (AGPL-3.0)."""
import html
import os
import sys
import time

import pymupdf
from PySide6.QtCore import (QLibraryInfo, QPoint, QRect, QSettings, QSize, Qt,
                            QTimer, QTranslator)
from PySide6.QtGui import (QAction, QActionGroup, QIntValidator, QKeySequence,
                           QPainter)
from PySide6.QtPrintSupport import QPrintDialog, QPrinter
from PySide6.QtWidgets import (QApplication, QDialog, QDialogButtonBox,
                               QFileDialog, QFrame, QHBoxLayout, QInputDialog,
                               QLabel, QLineEdit, QMainWindow, QMenu,
                               QMessageBox, QPlainTextEdit, QPushButton,
                               QSpinBox, QStackedWidget, QToolButton,
                               QVBoxLayout, QWidget)

import ui
from canvas import Canvas, Thumbnails, to_qimage

APP_NAME = "ورقة PDF"
UNDO_LIMIT = 30
SNAPSHOT_BUDGET = 400 * 1024 * 1024

TOOLS = [("select", "تحديد ونسخ النص", "V"), ("highlight", "تظليل", "H"),
         ("underline", "خط تحت النص", "U"), ("text", "إضافة نص", "T"),
         ("draw", "رسم بالقلم", "P"), ("image", "صورة أو توقيع", "I"),
         ("erase", "مسح تعليق", "E")]


class TextDialog(QDialog):
    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle("إضافة نص")
        self.resize(420, 240)
        layout = QVBoxLayout(self)
        self.edit = QPlainTextEdit(placeholderText="اكتب النص هنا…")
        layout.addWidget(self.edit)
        row = QHBoxLayout()
        row.addWidget(QLabel("حجم الخط"))
        self.size_box = QSpinBox()
        self.size_box.setRange(6, 96)
        self.size_box.setValue(14)
        row.addWidget(self.size_box)
        row.addStretch()
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Ok).setText("إضافة")
        buttons.button(QDialogButtonBox.Cancel).setText("إلغاء")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        row.addWidget(buttons)
        layout.addLayout(row)


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.settings = QSettings("Waraqa", "WaraqaPDF")
        self.theme = self.settings.value("theme") or self.system_theme()
        if self.theme not in ui.THEMES:
            self.theme = "light"
        self.doc = None
        self.path = self.password = None
        self.dirty = False
        self.undo_stack = []  # (دالة التراجع، حالة الحفظ السابقة، حجم اللقطة)
        self.query = ""
        self.setAcceptDrops(True)
        self.setWindowIcon(ui.app_icon())
        self.setMinimumSize(940, 560)
        self.resize(1240, 820)

        self.canvas = Canvas()
        self.canvas.tool_used.connect(self.apply_tool)
        self.canvas.page_changed.connect(self.on_page)
        self.canvas.zoom_changed.connect(self.on_zoom)
        self.thumbs = Thumbnails()
        self.thumbs.currentRowChanged.connect(self.canvas.go_to)
        self.search_timer = QTimer(self, interval=0)
        self.search_timer.timeout.connect(self.search_step)

        self.doc_widgets, self.icon_targets = [], []
        self.build_ui()
        self.set_theme(self.theme)
        self.set_enabled(False)
        self.sidebar.hide()
        self.rail.hide()
        self.refresh_title()

    # ---------- الواجهة ----------
    @staticmethod
    def system_theme():
        hints = QApplication.styleHints()
        dark = hasattr(hints, "colorScheme") and hints.colorScheme() == Qt.ColorScheme.Dark
        return "dark" if dark else "light"

    def action(self, icon, text, slot, shortcut=None, needs_doc=True, checkable=False):
        a = QAction(text, self)
        if shortcut:
            a.setShortcut(QKeySequence(shortcut))
        a.setCheckable(checkable)
        a.triggered.connect(lambda _=False: slot())
        tip = a.shortcut().toString(QKeySequence.NativeText)
        a.setToolTip(f"{text}  ({tip})" if tip else text)
        self.addAction(a)
        if icon:
            self.icon_targets.append((a, icon))
        if needs_doc:
            self.doc_widgets.append(a)
        return a

    def button(self, action, size=20):
        b = QToolButton()
        b.setDefaultAction(action)
        b.setIconSize(QSize(size, size))
        b.setFocusPolicy(Qt.NoFocus)
        b.setCursor(Qt.PointingHandCursor)
        return b

    @staticmethod
    def separator(vertical=True):
        line = QFrame(objectName="separator")
        line.setFixedSize(1, 22) if vertical else line.setFixedSize(26, 1)
        return line

    def build_ui(self):
        A = self.action
        self.open_a = A("open", "فتح ملف", self.open_dialog, QKeySequence.Open, False)
        self.save_a = A("save", "حفظ", self.save, QKeySequence.Save)
        self.print_a = A("print", "طباعة", self.print_doc, QKeySequence.Print)
        self.undo_a = A("undo", "تراجع", self.undo, QKeySequence.Undo)
        save_as = A(None, "حفظ باسم…", self.save_as, "Ctrl+Shift+S")
        zoom_out = A("minus", "تصغير", lambda: self.canvas.set_zoom(self.canvas.zoom / 1.2), QKeySequence.ZoomOut)
        zoom_in = A("plus", "تكبير", lambda: self.canvas.set_zoom(self.canvas.zoom * 1.2), QKeySequence.ZoomIn)
        zoom_in.setShortcuts([QKeySequence(QKeySequence.ZoomIn), QKeySequence("Ctrl+=")])
        fit_w = A(None, "ملاءمة العرض", self.canvas.fit_width, "Ctrl+0")
        fit_p = A(None, "ملاءمة الصفحة", self.canvas.fit_page, "Ctrl+9")
        A(None, "بحث", lambda: (self.search_box.setFocus(), self.search_box.selectAll()), QKeySequence.Find)
        find_prev = A("up", "النتيجة السابقة", lambda: self.search_next(-1), "Shift+F3")
        find_next = A("down", "النتيجة التالية", lambda: self.search_next(1), "F3")
        side = A("sidebar", "الصفحات", lambda: self.sidebar.setVisible(not self.sidebar.isVisible()), "F4")
        self.theme_a = A("moon", "الوضع الداكن / الفاتح", self.toggle_theme, "Ctrl+D", False)
        rotate = A("rotate", "تدوير الصفحة", self.rotate_page, "Ctrl+R")
        up = A("up", "نقل الصفحة لأعلى", lambda: self.move_page(-1), "Ctrl+Up")
        down = A("down", "نقل الصفحة لأسفل", lambda: self.move_page(1), "Ctrl+Down")
        delete = A("delete", "حذف الصفحة", self.delete_page)
        merge = A("merge", "دمج ملف PDF", self.merge)
        extract = A("extract", "استخراج صفحات", self.extract)

        root = QWidget()
        outer = QVBoxLayout(root)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        # الشريط العلوي
        top = QFrame(objectName="topbar")
        bar = QHBoxLayout(top)
        bar.setContentsMargins(10, 7, 10, 7)
        bar.setSpacing(3)
        for a in (self.open_a, self.save_a, self.print_a, self.undo_a):
            bar.addWidget(self.button(a))
        more = QToolButton()
        more.setPopupMode(QToolButton.InstantPopup)
        more.setIconSize(QSize(20, 20))
        more.setToolTip("المزيد")
        menu = QMenu(more)
        menu.addActions([save_as])
        menu.addSeparator()
        menu.addActions([rotate, up, down, delete])
        menu.addSeparator()
        menu.addActions([merge, extract])
        more.setMenu(menu)
        self.icon_targets.append((more, "more"))
        self.doc_widgets.append(more)
        bar.addWidget(more)
        bar.addStretch()

        self.page_edit = QLineEdit()
        self.page_edit.setFixedWidth(56)
        self.page_edit.setAlignment(Qt.AlignCenter)
        self.page_edit.setValidator(QIntValidator(1, 999999, self))
        self.page_edit.returnPressed.connect(self.jump)
        self.doc_widgets.append(self.page_edit)
        self.page_total = QLabel("من 0", objectName="muted")
        bar.addWidget(self.page_edit)
        bar.addWidget(self.page_total)
        bar.addSpacing(8)
        bar.addWidget(self.separator())
        bar.addSpacing(8)
        # مجموعة التكبير تظل من اليسار لليمين: − 100% +
        zoom_box = QWidget()
        zoom_box.setLayoutDirection(Qt.LeftToRight)
        row = QHBoxLayout(zoom_box)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(2)
        self.zoom_button = QToolButton()
        self.zoom_button.setPopupMode(QToolButton.InstantPopup)
        self.zoom_button.setFixedWidth(64)
        zoom_menu = QMenu(self.zoom_button)
        zoom_menu.setLayoutDirection(Qt.RightToLeft)
        zoom_menu.addActions([fit_w, fit_p])
        zoom_menu.addSeparator()
        for z in (50, 75, 100, 125, 150, 200, 300):
            zoom_menu.addAction(f"{z}%", lambda z=z: self.canvas.set_zoom(z / 100))
        self.zoom_button.setMenu(zoom_menu)
        self.zoom_button.setText("100%")
        self.doc_widgets.append(self.zoom_button)
        row.addWidget(self.button(zoom_out, 18))
        row.addWidget(self.zoom_button)
        row.addWidget(self.button(zoom_in, 18))
        bar.addWidget(zoom_box)
        bar.addStretch()

        self.search_box = QLineEdit(placeholderText="ابحث في المستند")
        self.search_box.setFixedWidth(220)
        self.search_box.setClearButtonEnabled(True)
        self.search_box.returnPressed.connect(lambda: self.search_next(
            -1 if QApplication.keyboardModifiers() & Qt.ShiftModifier else 1))
        self.search_box.textChanged.connect(lambda t: t or self.clear_search())
        self.search_icon = self.search_box.addAction(ui.icon("search", self.theme), QLineEdit.LeadingPosition)
        self.search_count = QLabel("", objectName="muted")
        self.search_count.setMinimumWidth(52)
        self.search_count.setAlignment(Qt.AlignCenter)
        self.doc_widgets.append(self.search_box)
        bar.addWidget(self.search_box)
        bar.addWidget(self.search_count)
        bar.addWidget(self.button(find_prev, 16))
        bar.addWidget(self.button(find_next, 16))
        bar.addWidget(self.separator())
        bar.addWidget(self.button(side))
        bar.addWidget(self.button(self.theme_a))
        outer.addWidget(top)

        body = QHBoxLayout()
        body.setSpacing(0)
        outer.addLayout(body, 1)

        # لوحة الصفحات
        self.sidebar = QFrame(objectName="sidebar")
        self.sidebar.setFixedWidth(188)
        side_layout = QVBoxLayout(self.sidebar)
        side_layout.setContentsMargins(1, 0, 0, 6)
        side_layout.addWidget(QLabel("الصفحات", objectName="sideTitle"))
        side_layout.addWidget(self.thumbs, 1)
        row = QHBoxLayout()
        row.setSpacing(0)
        row.setContentsMargins(4, 0, 4, 0)
        for a in (rotate, up, down, delete, merge, extract):
            b = self.button(a, 17)
            b.setStyleSheet("padding: 5px;")
            row.addWidget(b)
        side_layout.addLayout(row)
        body.addWidget(self.sidebar)

        # شريط الأدوات
        rail = self.rail = QFrame(objectName="rail")
        column = QVBoxLayout(rail)
        column.setContentsMargins(7, 10, 7, 10)
        column.setSpacing(5)
        group = QActionGroup(self)
        self.tool_actions = {}
        for key, text, shortcut in TOOLS:
            a = A(key, text, lambda k=key: self.set_mode(k), shortcut, checkable=True)
            group.addAction(a)
            self.tool_actions[key] = a
            column.addWidget(self.button(a, 22))
            if key in ("select", "underline"):
                column.addWidget(self.separator(False), 0, Qt.AlignHCenter)
        column.addStretch()
        body.addWidget(rail)

        # شاشة البداية والعرض
        self.stack = QStackedWidget()
        welcome = QWidget(objectName="welcome")
        welcome.setAttribute(Qt.WA_StyledBackground)
        v = QVBoxLayout(welcome)
        v.setAlignment(Qt.AlignCenter)
        v.setSpacing(12)
        logo = QLabel()
        logo.setPixmap(ui.app_icon().pixmap(96, 96))
        title = QLabel(APP_NAME, objectName="welcomeTitle")
        hint = QLabel("اسحب ملف PDF وأفلته هنا، أو اضغط Ctrl+O", objectName="muted")
        start = QPushButton("فتح ملف", objectName="primary")
        start.setCursor(Qt.PointingHandCursor)
        start.clicked.connect(lambda _=False: self.open_dialog())
        for w in (logo, title, hint):
            v.addWidget(w, 0, Qt.AlignHCenter)
        v.addSpacing(8)
        v.addWidget(start, 0, Qt.AlignHCenter)
        self.stack.addWidget(welcome)
        self.stack.addWidget(self.canvas)
        body.addWidget(self.stack, 1)
        self.setCentralWidget(root)

        self.toast = QLabel(self, objectName="toast")
        self.toast.hide()
        self.toast_timer = QTimer(self, singleShot=True)
        self.toast_timer.timeout.connect(self.toast.hide)
        self.set_mode("select")

    def set_theme(self, name):
        self.theme = name
        ui.apply_theme(QApplication.instance(), name)
        for target, icon in self.icon_targets:
            if target is self.theme_a:
                icon = "sun" if name == "dark" else "moon"
            target.setIcon(ui.icon(icon, name))
        self.search_icon.setIcon(ui.icon("search", name, ui.THEMES[name]["muted"]))
        self.canvas.theme = self.thumbs.theme = name
        self.canvas.viewport().update()
        self.thumbs.viewport().update()

    def toggle_theme(self):
        self.set_theme("light" if self.theme == "dark" else "dark")
        self.settings.setValue("theme", self.theme)

    def set_enabled(self, on):
        for w in self.doc_widgets:
            w.setEnabled(on)

    def set_mode(self, mode):
        self.canvas.set_mode(mode)
        self.tool_actions[mode].setChecked(True)

    @property
    def mode(self):
        return self.canvas.mode

    def message(self, text, ms=2600):
        self.toast.setText(text)
        self.toast.adjustSize()
        centre = self.stack.mapTo(self, QPoint(self.stack.width() // 2, self.stack.height() - 52))
        self.toast.move(centre.x() - self.toast.width() // 2, centre.y())
        self.toast.show()
        self.toast.raise_()
        self.toast_timer.start(ms)

    def on_page(self, i):
        self.page_edit.setText(str(i + 1))
        if self.thumbs.currentRow() != i and i < self.thumbs.count():
            self.thumbs.blockSignals(True)
            self.thumbs.setCurrentRow(i)
            self.thumbs.blockSignals(False)
            self.thumbs.scrollToItem(self.thumbs.item(i))

    def on_zoom(self, z):
        self.zoom_button.setText(f"{round(z * 100)}%")

    def jump(self):
        if self.doc:
            n = max(1, min(int(self.page_edit.text() or 1), self.doc.page_count))
            self.canvas.go_to(n - 1)
            self.page_edit.setText(str(n))
            self.canvas.setFocus()

    def refresh_title(self):
        name = os.path.basename(self.path) if self.path else ""
        star = " •" if self.dirty else ""
        self.setWindowTitle(f"{name}{star} - {APP_NAME}" if name else APP_NAME)
        self.undo_a.setEnabled(bool(self.undo_stack))
        self.save_a.setEnabled(self.doc is not None)

    def error(self, text):
        QMessageBox.warning(self, APP_NAME, text)

    # ---------- فتح وحفظ ----------
    def confirm_discard(self):
        if not self.dirty:
            return True
        box = QMessageBox(QMessageBox.Question, APP_NAME, "هل تريد حفظ التغييرات؟", parent=self)
        yes = box.addButton("حفظ", QMessageBox.AcceptRole)
        no = box.addButton("عدم الحفظ", QMessageBox.DestructiveRole)
        box.addButton("إلغاء", QMessageBox.RejectRole)
        box.exec()
        if box.clickedButton() == yes:
            return self.save()
        return box.clickedButton() == no

    def open_dialog(self):
        folder = os.path.dirname(self.path) if self.path else self.settings.value("folder", "")
        path, _ = QFileDialog.getOpenFileName(self, "فتح", folder, "PDF (*.pdf)")
        if path:
            self.open_file(path)

    def load_bytes(self, data):
        doc = pymupdf.open(stream=data, filetype="pdf")
        if doc.needs_pass:
            while True:
                if self.password and doc.authenticate(self.password):
                    break
                pw, ok = QInputDialog.getText(self, APP_NAME, "الملف محمي، اكتب كلمة السر:", QLineEdit.Password)
                if not ok:
                    return None
                self.password = pw
        return doc

    def open_file(self, path):
        if not self.confirm_discard():
            return
        old_password, self.password = self.password, None
        try:
            # القراءة إلى الذاكرة حتى لا يظل الملف مقفولاً على ويندوز
            with open(path, "rb") as f:
                doc = self.load_bytes(f.read())
            if doc is not None and doc.page_count == 0:
                raise ValueError("الملف لا يحتوي على صفحات")
        except Exception as e:
            self.password = old_password
            return self.error(f"تعذر فتح الملف:\n{e}")
        if doc is None:
            self.password = old_password
            return
        self.doc, self.path = doc, os.path.abspath(path)
        self.settings.setValue("folder", os.path.dirname(self.path))
        self.dirty, self.undo_stack = False, []
        self.set_enabled(True)
        if self.stack.currentWidget() is not self.canvas:
            self.sidebar.show()
            self.rail.show()
            self.stack.setCurrentWidget(self.canvas)
        QApplication.processEvents()  # لمعرفة العرض الحقيقي قبل الملاءمة
        self.reload(0)
        QApplication.processEvents()  # حتى يظهر شريط التمرير ويُحسب العرض
        self.canvas.fit_width()
        self.canvas.go_to(0)
        self.canvas.setFocus()

    def write(self, path):
        tmp = path + ".tmp"
        try:
            # الحفظ من نسخة حتى لا يغير التنظيف أرقام العناصر التي يعتمد عليها التراجع
            with pymupdf.open(stream=self.doc.tobytes(encryption=pymupdf.PDF_ENCRYPT_KEEP),
                              filetype="pdf") as copy:
                if copy.needs_pass:
                    copy.authenticate(self.password)
                copy.save(tmp, garbage=2, deflate=True, encryption=pymupdf.PDF_ENCRYPT_KEEP)
            os.replace(tmp, path)
        except Exception as e:
            if os.path.exists(tmp):
                os.remove(tmp)
            self.error(f"تعذر الحفظ:\n{e}")
            return False
        self.path, self.dirty = path, False
        self.refresh_title()
        self.message("تم الحفظ")
        return True

    def save(self):
        return self.write(self.path) if self.doc else False

    def save_as(self):
        path, _ = QFileDialog.getSaveFileName(self, "حفظ باسم", self.path, "PDF (*.pdf)")
        if path:
            self.write(path if path.lower().endswith(".pdf") else path + ".pdf")

    def reload(self, page=None):
        """بعد تغيير عدد الصفحات أو ترتيبها."""
        page = self.canvas.current_page() if page is None else page
        page = max(0, min(page, self.doc.page_count - 1))
        self.clear_search()
        self.thumbs.set_document(self.doc)
        self.canvas.set_document(self.doc, page)
        self.page_total.setText(f"من {self.doc.page_count}")
        self.on_page(page)
        self.refresh_title()

    # ---------- البحث (على دفعات حتى لا تتجمد الواجهة) ----------
    def clear_search(self):
        self.search_timer.stop()
        self.query = ""
        self.canvas.hits, self.canvas.hit_index = [], -1
        self.search_count.setText("")
        self.canvas.viewport().update()

    def search_next(self, step=1):
        text = self.search_box.text().strip()
        if not self.doc or not text:
            return
        if text != self.query:
            self.clear_search()
            self.query = text
            start = self.canvas.current_page()
            self.to_search = list(range(start, self.doc.page_count)) + list(range(start))
            self.to_search.reverse()
            self.search_timer.start()
            return self.search_step()
        c = self.canvas
        if c.hits:
            c.hit_index = (c.hit_index + step) % len(c.hits)
            c.show_hit()
            self.update_count()

    def search_step(self):
        c = self.canvas
        started = time.perf_counter()
        while self.to_search and time.perf_counter() - started < 0.03:
            n = self.to_search.pop()
            c.hits.extend((n, r) for r in self.doc[n].search_for(self.query))
            if c.hits and c.hit_index < 0:
                c.hit_index = 0
                c.show_hit()
                break
        if not self.to_search:
            self.search_timer.stop()
            if not c.hits:
                self.message("لا توجد نتائج (الصفحات المصورة لا يمكن البحث فيها)", 4000)
        self.update_count()
        c.viewport().update()

    def update_count(self):
        c = self.canvas
        more = "…" if self.to_search else ""
        self.search_count.setText(f"⁦{c.hit_index + 1} / {len(c.hits)}{more}⁩")

    # ---------- التراجع ----------
    def remember(self, inverse, size=0):
        """يسجل خطوة تراجع. تُستدعى قبل تعليم المستند كمعدل."""
        self.undo_stack.append((inverse, self.dirty, size))
        while len(self.undo_stack) > UNDO_LIMIT or (
                len(self.undo_stack) > 1 and sum(e[2] for e in self.undo_stack) > SNAPSHOT_BUDGET):
            self.undo_stack.pop(0)

    def snapshot(self):
        """نسخة كاملة، للعمليات التي لا يمكن عكسها مباشرة."""
        data = self.doc.tobytes(encryption=pymupdf.PDF_ENCRYPT_KEEP)

        def restore():
            self.doc = self.load_bytes(data)
        self.remember(restore, len(data))

    def changed(self, page=None):
        self.dirty = True
        if page is None:
            self.reload()
        else:
            self.clear_search()
            self.canvas.invalidate(page)
            self.thumbs.refresh(page)
            self.refresh_title()

    def undo(self):
        if not self.undo_stack:
            return self.message("لا يوجد ما يمكن التراجع عنه")
        current = self.canvas.current_page()
        inverse, dirty, _ = self.undo_stack.pop()
        page = inverse()
        self.dirty = dirty
        if page is None:
            self.reload(current)
        else:
            self.clear_search()
            self.canvas.invalidate(page)
            self.thumbs.refresh(page)
            self.refresh_title()

    # ---------- أدوات التعديل ----------
    def apply_tool(self, i, area, point, points):
        """area و point و points بإحداثيات العرض."""
        page = self.doc[i]
        derot = page.derotation_matrix
        raw = (area * derot).normalize()
        mode = self.mode

        if mode in ("select", "highlight", "underline"):
            if area.width < 3 and area.height < 3:
                return
            if mode == "select":
                text = page.get_text("text", clip=raw).strip()
                QApplication.clipboard().setText(text)
                return self.message("تم نسخ النص" if text else "لا يوجد نص قابل للنسخ هنا")
            lines = {}
            for w in page.get_text("words"):
                if pymupdf.Rect(w[:4]).intersects(raw):
                    key = (w[5], w[6])
                    lines[key] = lines.get(key, pymupdf.Rect(w[:4])) | pymupdf.Rect(w[:4])
            rects = list(lines.values())
            if not rects and mode == "highlight":
                rects = [raw]  # ملف مصور: ظلل المساحة المحددة
            if not rects:
                return
            add = page.add_highlight_annot if mode == "highlight" else page.add_underline_annot
            self.remember_annot(i, add(rects).xref)
        elif mode == "draw":
            if len(points) < 2 or (area.width < 2 and area.height < 2):
                return
            line = [tuple(pymupdf.Point(p) * derot) for p in points]
            annot = page.add_ink_annot([line])
            annot.set_colors(stroke=(0.86, 0.15, 0.15))
            annot.set_border(width=2)
            annot.update()
            self.remember_annot(i, annot.xref)
        elif mode == "text":
            dialog = TextDialog(self)
            if not dialog.exec() or not dialog.edit.toPlainText().strip():
                return
            self.remember_content(i)
            self.insert_text(self.doc[i], point, dialog.edit.toPlainText(), dialog.size_box.value())
        elif mode == "image":
            if area.width < 10 or area.height < 10:
                return self.message("اسحب مستطيلاً مكان الصورة")
            path, _ = QFileDialog.getOpenFileName(self, "اختر صورة", "", "Images (*.png *.jpg *.jpeg *.bmp)")
            if not path:
                return
            self.remember_content(i)
            try:
                self.doc[i].insert_image(raw, filename=path, rotate=page.rotation)
            except Exception as e:
                self.undo()
                return self.error(f"تعذرت إضافة الصورة:\n{e}")
        elif mode == "erase":
            p = point * derot
            found = [a.xref for a in page.annots() if a.rect.contains(p)]
            if not found:
                return self.message("لا يوجد تعليق هنا")
            self.snapshot()
            page = self.doc[i]
            page.delete_annot(page.load_annot(found[-1]))
        self.changed(i)

    def remember_annot(self, i, xref):
        def inverse():
            page = self.doc[i]
            page.delete_annot(page.load_annot(xref))
            return i
        self.remember(inverse)

    def remember_content(self, i):
        """إضافة نص أو صورة: يكفي حفظ مراجع محتوى الصفحة وقاموس مواردها."""
        xref = self.doc[i].xref
        keys = [(xref, "Contents"), (xref, "Resources")]
        objects = []
        # الموارد قد تكون كائناً منفصلاً يتم تعديله في مكانه
        kind, value = self.doc.xref_get_key(xref, "Resources")
        owner, prefix = xref, "Resources/"
        if kind == "xref":
            owner, prefix = int(value.split()[0]), ""
            objects.append(owner)
        kind, value = self.doc.xref_get_key(owner, prefix + "XObject")
        if kind == "xref":
            objects.append(int(value.split()[0]))
        old_keys = [(x, k, self.doc.xref_get_key(x, k)[1]) for x, k in keys]
        old_objects = [(x, self.doc.xref_object(x, compressed=True)) for x in objects]

        def inverse():
            for x, source in old_objects:
                self.doc.update_object(x, source)
            for x, key, old in old_keys:
                self.doc.xref_set_key(x, key, old)
            return i
        self.remember(inverse)

    def insert_text(self, page, point, text, size):
        """يدعم العربية (تشكيل الحروف والاتجاه) عبر insert_htmlbox."""
        rtl = any("֐" <= c <= "ࣿ" for c in text)
        bounds = page.rect
        if rtl:  # النقطة هي بداية السطر من اليمين
            box = pymupdf.Rect(bounds.x0, point.y, point.x, bounds.y1)
        else:
            box = pymupdf.Rect(point.x, point.y, bounds.x1, bounds.y1)
        body = html.escape(text).replace("\n", "<br>")
        # مع dir=rtl تكون المحاذاة الافتراضية لليمين، فلا نحدد text-align
        markup = f'<div dir="{"rtl" if rtl else "ltr"}">{body}</div>'
        css = f"* {{font-family: sans-serif; font-size: {size}px; margin: 0;}}"
        page.insert_htmlbox((box * page.derotation_matrix).normalize(), markup, css=css,
                            rotate=page.rotation)

    # ---------- الصفحات ----------
    def rotate_page(self):
        i = self.canvas.current_page()

        def turn(angle):
            self.doc[i].set_rotation((self.doc[i].rotation + angle) % 360)
        turn(90)
        self.remember(lambda: turn(270))
        self.changed()

    def delete_page(self):
        if self.doc.page_count == 1:
            return self.error("لا يمكن حذف الصفحة الوحيدة")
        i = self.canvas.current_page()
        self.snapshot()
        self.doc.delete_page(i)
        self.changed()
        self.message(f"تم حذف الصفحة {i + 1} — اضغط Ctrl+Z للتراجع", 4000)

    def move_page(self, step):
        i = self.canvas.current_page()
        j = i + step
        if not 0 <= j < self.doc.page_count:
            return

        def swap():
            self.doc.move_page(max(i, j), min(i, j))
        swap()
        self.remember(swap)
        self.dirty = True
        self.reload(j)

    def merge(self):
        paths, _ = QFileDialog.getOpenFileNames(self, "ملفات تضاف في آخر المستند", "", "PDF (*.pdf)")
        if not paths:
            return
        before = self.doc.page_count

        def remove_added():
            if self.doc.page_count > before:
                self.doc.delete_pages(from_page=before, to_page=self.doc.page_count - 1)
        try:
            for path in paths:
                with pymupdf.open(path) as other:
                    if other.needs_pass:
                        raise ValueError(f"الملف محمي بكلمة سر: {os.path.basename(path)}")
                    self.doc.insert_pdf(other)
        except Exception as e:
            remove_added()
            self.reload()
            return self.error(f"تعذر الدمج:\n{e}")
        self.remember(remove_added)
        self.changed()
        self.canvas.go_to(before)

    @staticmethod
    def parse_range(text, count):
        """'1-3,5' -> [0,1,2,4]"""
        pages = []
        for part in text.replace("،", ",").split(","):
            first, sep, last = part.strip().partition("-")
            a = int(first)
            b = int(last) if sep else a
            if not 1 <= a <= b <= count:
                raise ValueError
            pages.extend(range(a - 1, b))
        return pages

    def extract(self):
        text, ok = QInputDialog.getText(self, "استخراج صفحات", "أرقام الصفحات (مثال: 1-3,5):",
                                        text=str(self.canvas.current_page() + 1))
        if not ok:
            return
        try:
            pages = self.parse_range(text, self.doc.page_count)
        except ValueError:
            return self.error("أرقام صفحات غير صحيحة")
        path, _ = QFileDialog.getSaveFileName(self, "حفظ الصفحات", "pages.pdf", "PDF (*.pdf)")
        if not path:
            return
        if os.path.abspath(path) == self.path:
            return self.error("اختر اسماً مختلفاً عن الملف الأصلي")
        try:
            with pymupdf.open() as out:
                for n in pages:
                    out.insert_pdf(self.doc, from_page=n, to_page=n)
                out.save(path, garbage=2, deflate=True)
        except Exception as e:
            return self.error(f"تعذر الاستخراج:\n{e}")
        self.message("تم استخراج الصفحات")

    # ---------- الطباعة ----------
    def print_doc(self):
        printer = QPrinter(QPrinter.HighResolution)
        dialog = QPrintDialog(printer, self)
        dialog.setOption(QPrintDialog.PrintPageRange, True)
        dialog.setMinMax(1, self.doc.page_count)
        if dialog.exec():
            self.render_to_printer(printer)

    def render_to_printer(self, printer):
        first = printer.fromPage() or 1
        last = printer.toPage() or self.doc.page_count
        painter = QPainter()
        if not painter.begin(printer):
            return self.error("تعذر بدء الطباعة")
        dpi = min(printer.resolution(), 300)
        for n in range(first - 1, last):
            if n > first - 1:
                printer.newPage()
            image = to_qimage(self.doc[n].get_pixmap(dpi=dpi, alpha=False))
            view = painter.viewport()
            size = image.size().scaled(view.size(), Qt.KeepAspectRatio)
            painter.drawImage(QRect(QPoint((view.width() - size.width()) // 2,
                                           (view.height() - size.height()) // 2), size), image)
        painter.end()

    # ---------- أحداث النافذة ----------
    def dragEnterEvent(self, e):
        if any(u.toLocalFile().lower().endswith(".pdf") for u in e.mimeData().urls()):
            e.acceptProposedAction()

    def dropEvent(self, e):
        for u in e.mimeData().urls():
            if u.toLocalFile().lower().endswith(".pdf"):
                return self.open_file(u.toLocalFile())

    def closeEvent(self, e):
        e.accept() if self.confirm_discard() else e.ignore()


def create_app(argv):
    if sys.platform == "win32":  # أيقونة البرنامج في شريط المهام بدل أيقونة بايثون
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Waraqa.PDF")
    app = QApplication(argv)
    app.setApplicationName(APP_NAME)
    app.setStyle("Fusion")
    app.setLayoutDirection(Qt.RightToLeft)
    app.setWindowIcon(ui.app_icon())
    translator = QTranslator(app)  # أزرار النوافذ بالعربية
    if translator.load("qtbase_ar", QLibraryInfo.path(QLibraryInfo.TranslationsPath)):
        app.installTranslator(translator)
    ui.load_fonts(app)
    return app


def main():
    app = create_app(sys.argv)
    win = MainWindow()
    win.show()
    if len(sys.argv) > 1:
        QTimer.singleShot(0, lambda: win.open_file(sys.argv[1]))
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
