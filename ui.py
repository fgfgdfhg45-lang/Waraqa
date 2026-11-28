"""المظهر: الألوان والخط والأيقونات."""
import os

from PySide6.QtCore import QByteArray, QRectF, Qt
from PySide6.QtGui import (QColor, QFont, QFontDatabase, QIcon, QPainter,
                           QPalette, QPixmap)
from PySide6.QtSvg import QSvgRenderer

HERE = os.path.dirname(os.path.abspath(__file__))

THEMES = {
    "light": dict(bg="#f6f7f9", surface="#ffffff", canvas="#e9ebf0", text="#1c2130",
                  muted="#6b7385", border="#e3e6ec", hover="#eef0f5",
                  accent="#4f5bd5", soft="#e8eafd", disabled="#b8bdc9"),
    "dark": dict(bg="#16181d", surface="#1e2128", canvas="#121317", text="#e7e9ee",
                 muted="#969daf", border="#2c303a", hover="#2a2e38",
                 accent="#8b95ff", soft="#2d3158", disabled="#545a68"),
}

# أيقونات خطية على شبكة 24×24
ICONS = {
    "open": '<path d="M3 7a2 2 0 012-2h4l2 2.5h8a2 2 0 012 2V17a2 2 0 01-2 2H5a2 2 0 01-2-2z"/>',
    "save": '<path d="M12 4v11M7.5 10.5L12 15l4.5-4.5M5 20h14"/>',
    "print": '<path d="M7 8V4h10v4M7 17H5a2 2 0 01-2-2v-5a2 2 0 012-2h14a2 2 0 012 2v5a2 2 0 01-2 2h-2"/><rect x="7" y="14" width="10" height="6" rx="1"/>',
    "undo": '<path d="M8.5 5L4 9.5 8.5 14M4 9.5h10.5a5.25 5.25 0 010 10.5H11"/>',
    "minus": '<path d="M6 12h12"/>',
    "plus": '<path d="M6 12h12M12 6v12"/>',
    "up": '<path d="M6 15l6-6 6 6"/>',
    "down": '<path d="M6 9l6 6 6-6"/>',
    "search": '<circle cx="11" cy="11" r="6.5"/><path d="M16 16l4 4"/>',
    "sidebar": '<rect x="3.5" y="4.5" width="17" height="15" rx="2.5"/><path d="M15 4.5v15"/>',
    "moon": '<path d="M20 14.5A8 8 0 019.5 4a8 8 0 1010.5 10.5z"/>',
    "sun": '<circle cx="12" cy="12" r="4"/><path d="M12 2.5v2M12 19.5v2M2.5 12h2M19.5 12h2M5.3 5.3l1.4 1.4M17.3 17.3l1.4 1.4M18.7 5.3l-1.4 1.4M6.7 17.3l-1.4 1.4"/>',
    "more": '<circle cx="5" cy="12" r="1"/><circle cx="12" cy="12" r="1"/><circle cx="19" cy="12" r="1"/>',
    "select": '<path d="M9 4h6M9 20h6M12 4v16"/>',
    "highlight": '<path d="M9 14l-2-2 9-8 4 4-8 9-2-2M9 14l-3 3h4l1-1M4 21h16"/>',
    "underline": '<path d="M7 4v7a5 5 0 0010 0V4M5 20h14"/>',
    "text": '<path d="M5 7V5h14v2M12 5v14M9 19h6"/>',
    "draw": '<path d="M4 20l1-4.5L16 4.5a2.1 2.1 0 013 3L8 18.5zM14 6.5l3 3"/>',
    "image": '<rect x="3.5" y="4.5" width="17" height="15" rx="2.5"/><circle cx="9" cy="10" r="1.6"/><path d="M4 17l5-4 4 3 3-3 4.5 4"/>',
    "erase": '<path d="M8 19l-4.5-4.5a2 2 0 010-2.8l7.7-7.7a2 2 0 012.8 0l5 5a2 2 0 010 2.8L12 19zM8 8l7.5 7.5M8 19h12"/>',
    "rotate": '<path d="M19.5 12a7.5 7.5 0 11-2.5-5.6M18 3v4h-4"/>',
    "delete": '<path d="M4 7h16M9 7V4h6v3M6 7l1 13h10l1-13M10 11v5M14 11v5"/>',
    "merge": '<path d="M13 3H6a2 2 0 00-2 2v14a2 2 0 002 2h12a2 2 0 002-2v-9zM13 3v7h7M12 13v5M9.5 15.5h5"/>',
    "extract": '<path d="M13 3H6a2 2 0 00-2 2v14a2 2 0 002 2h12a2 2 0 002-2v-9zM13 3v7h7M12 18v-5M9.5 15.5L12 13l2.5 2.5"/>',
}


def pixmap(name, color, size=22, dpr=3):
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{color}" '
           f'stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round">{ICONS[name]}</svg>')
    pm = QPixmap(size * dpr, size * dpr)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    QSvgRenderer(QByteArray(svg.encode())).render(p, QRectF(pm.rect()))
    p.end()
    pm.setDevicePixelRatio(dpr)
    return pm


def icon(name, theme, color=None):
    t = THEMES[theme]
    result = QIcon()
    result.addPixmap(pixmap(name, color or t["text"]), QIcon.Normal, QIcon.Off)
    result.addPixmap(pixmap(name, color or t["accent"]), QIcon.Normal, QIcon.On)
    result.addPixmap(pixmap(name, t["disabled"]), QIcon.Disabled, QIcon.Off)
    result.addPixmap(pixmap(name, t["disabled"]), QIcon.Disabled, QIcon.On)
    return result


def app_icon():
    return QIcon(os.path.join(HERE, "app.ico"))


def load_fonts(app):
    family = None
    for weight in ("Regular", "Medium", "SemiBold"):
        n = QFontDatabase.addApplicationFont(os.path.join(HERE, "fonts", f"IBMPlexSansArabic-{weight}.ttf"))
        if n >= 0 and family is None:
            family = QFontDatabase.applicationFontFamilies(n)[0]
    font = QFont(family) if family else app.font()
    font.setPixelSize(14)
    font.setHintingPreference(QFont.PreferNoHinting)
    app.setFont(font)


def apply_theme(app, name):
    t = THEMES[name]
    if hasattr(app.styleHints(), "setColorScheme"):  # شريط العنوان في ويندوز
        app.styleHints().setColorScheme(Qt.ColorScheme.Dark if name == "dark" else Qt.ColorScheme.Light)
    pal = QPalette()
    for role, key in [(QPalette.Window, "bg"), (QPalette.Base, "surface"), (QPalette.Button, "surface"),
                      (QPalette.Text, "text"), (QPalette.WindowText, "text"), (QPalette.ButtonText, "text"),
                      (QPalette.PlaceholderText, "muted"), (QPalette.Highlight, "accent"),
                      (QPalette.AlternateBase, "bg"), (QPalette.ToolTipBase, "surface"),
                      (QPalette.ToolTipText, "text")]:
        pal.setColor(role, QColor(t[key]))
    pal.setColor(QPalette.HighlightedText, QColor("#ffffff"))
    app.setPalette(pal)
    app.setStyleSheet("""
    QMainWindow, QDialog {{ background: {bg}; }}
    #topbar {{ background: {surface}; border-bottom: 1px solid {border}; }}
    #rail, #sidebar {{ background: {surface}; border-left: 1px solid {border}; }}
    #sideTitle {{ font-weight: 600; padding: 12px 14px 4px 14px; }}
    #muted {{ color: {muted}; }}
    QToolButton {{ border: none; border-radius: 9px; padding: 7px; background: transparent; }}
    QToolButton:hover {{ background: {hover}; }}
    QToolButton:checked {{ background: {soft}; }}
    QToolButton::menu-indicator {{ image: none; width: 0; }}
    #separator {{ background: {border}; }}
    QLineEdit, QSpinBox, QPlainTextEdit {{ background: {bg}; border: 1px solid {border};
        border-radius: 9px; padding: 5px 10px; selection-background-color: {accent}; }}
    QLineEdit:focus, QSpinBox:focus, QPlainTextEdit:focus {{ border-color: {accent}; }}
    QPushButton {{ background: {surface}; border: 1px solid {border}; border-radius: 9px;
        padding: 7px 18px; min-width: 64px; }}
    QPushButton:hover {{ background: {hover}; }}
    QPushButton:default, #primary {{ background: {accent}; border-color: {accent}; color: {surface}; font-weight: 600; }}
    #primary {{ padding: 11px 34px; font-size: 15px; }}
    #welcome {{ background: {canvas}; }}
    #welcomeTitle {{ font-size: 24px; font-weight: 600; }}
    #toast {{ background: {text}; color: {surface}; border-radius: 16px; padding: 7px 18px; }}
    QMenu {{ background: {surface}; border: 1px solid {border}; padding: 6px; }}
    QMenu::item {{ padding: 8px 22px; border-radius: 7px; }}
    QMenu::item:selected {{ background: {soft}; }}
    QMenu::item:disabled {{ color: {disabled}; }}
    QMenu::separator {{ height: 1px; background: {border}; margin: 5px 8px; }}
    QToolTip {{ background: {surface}; color: {text}; border: 1px solid {border}; padding: 5px 9px; }}
    QListWidget {{ background: {surface}; border: none; outline: none; }}
    QScrollBar:vertical {{ background: transparent; width: 11px; margin: 2px; }}
    QScrollBar:horizontal {{ background: transparent; height: 11px; margin: 2px; }}
    QScrollBar::handle {{ background: {disabled}; border-radius: 3px; min-height: 36px; min-width: 36px; }}
    QScrollBar::handle:hover {{ background: {muted}; }}
    QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
    QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}
    """.format(**t))
