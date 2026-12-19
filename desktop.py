"""Offline native conversation browser. Qt is optional for CLI and MCP clients."""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import tempfile
from contextlib import closing, redirect_stdout
from datetime import datetime, timedelta
from io import StringIO
from pathlib import Path

from PyQt5.QtCore import Qt, QSize, QRectF, QTimer, QThread, pyqtSignal
from PyQt5.QtGui import QFont, QColor, QIcon, QPainter, QPixmap, QKeySequence
from PyQt5.QtSvg import QSvgRenderer
from PyQt5.QtWidgets import (
    QApplication,
    QWidget,
    QMainWindow,
    QFrame,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QLineEdit,
    QComboBox,
    QVBoxLayout,
    QHBoxLayout,
    QPushButton,
    QDialog,
    QMessageBox,
    QCheckBox,
    QScrollArea,
    QPlainTextEdit,
    QStyle,
    QStyledItemDelegate,
    QSplitter,
    QShortcut,
    QFileDialog,
    QSizePolicy,
    QAbstractItemView,
)
from bridge import snippets, projects, source_path
from membridge.catalog import Catalog, SOURCES, short_title
from membridge.library import prefs, profiles, edit_item, update, label, overview, add_profile, NAMES
from membridge.samples import populate
from membridge.library import assign

INK = "#202638"
GRAY = "#737d91"
BLUE = "#5752d9"
PALETTE = [BLUE, "#27866e", "#ca7c31", "#bd5983", "#3680c5"]
COLORS = {
    "claude": "#cc653c",
    "codex": "#268073",
    "antigravity": "#477ed2",
    "dsh": "#5657d8",
    "kimi": "#222c40",
    "workbuddy": "#258a92",
}
PATHS = {
    "logo": "M3 19V8q0-4 4-4t4 4v8q0 4 3 4t3-4V8q0-4 4-4v15",
    "plus": "M5 12h14M12 5v14",
    "clock": "M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0M12 7v5l3 2",
    "folder": "M2 7V6q0-2 2-2h5l3 3h8q2 0 2 2v9q0 2-2 2H4q-2 0-2-2V7ZM3 10h18",
    "star": "M12 2.5l3 6 6.7 1-4.9 4.7 1.2 6.6-6-3.1-6 3.1 1.2-6.6L2.3 9.5l6.7-1Z",
    "search": "M17 10a7 7 0 1 1-14 0 7 7 0 1 1 14 0M15 15l6 6",
    "refresh": "M21 4v6h-6M3 20v-6h6M20 9a8.5 8.5 0 0 0-16-1M4 15a8.5 8.5 0 0 0 16 1",
    "link": "M10 13a5 5 0 0 0 7 0l3-3a5 5 0 0 0-7-7l-2 2M14 11a5 5 0 0 0-7 0l-3 3a5 5 0 1 0 7 7l2-2",
    "edit": "M16 4l4 4M4 16L17 3q1-1 2 0l2 2q1 1 0 2L8 20l-5 1Z",
    "copy": "M9 8h10q2 0 2 2v9q0 2-2 2h-9q-2 0-2-2V10q0-2 1-2M4 15H3V4q0-1 1-1h11v1",
    "lock": "M5 10h14v11H5ZM8 10V7a4 4 0 0 1 8 0v3M12 14v3",
    "chat": "M5 4h14q2 0 2 2v10q0 2-2 2H9l-5 4v-4q-1 0-1-2V6q0-2 2-2ZM8 9h8M8 13h5",
    "person": "M16 8a4 4 0 1 1-8 0 4 4 0 1 1 8 0M5 20a7 7 0 0 1 14 0",
    "layers": "M2 7l10-5 10 5-10 5ZM2 12l10 5 10-5M2 17l10 5 10-5",
    "down": "M6 9l6 6 6-6",
    "pin": "M6 3h12l-2 7 4 4H4l4-4ZM12 14v7",
    "arrow": "M4 12h16M14 6l6 6-6 6",
    "check": "M4 12l5 5L20 6",
}


def icon(key, color=GRAY, solid=False):
    fill = color if solid else "none"
    raw = f'<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24"><path d="{PATHS[key]}" stroke="{color}" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" fill="{fill}"/></svg>'
    pic = QPixmap(64, 64)
    pic.fill(Qt.transparent)
    pen = QPainter(pic)
    QSvgRenderer(raw.encode()).render(pen)
    pen.end()
    return QIcon(pic)


STYLE = """
QWidget {color:#24293b;font-size:14px;}
QMainWindow,QDialog,QFrame#page,QWidget#body {background:white;}
QFrame#rail {background:#f5f6fa;}
QSplitter::handle{background:#e7e9f0;}
QPushButton{background:#fff; border:1px solid #e1e4ec; border-radius:8px;padding:7px 12px;font-size:13px;font-weight:500;}
QPushButton:hover{background:#f4f3ff;color:#433dba;border-color:#c6c2f6;}
QPushButton:disabled{color:#9297a6;background:#eceef3;border-color:#eceef3;}
QPushButton#primary{background:#5b54d9;color:white;border:1px solid #5b54d9;padding:9px 15px;font-weight:600;}
QPushButton#primary:hover{background:#4842c3;}
QPushButton#primary:disabled{background:#aba9d8;border-color:#aba9d8;}
QPushButton#flat{background:transparent;border:0;padding:6px;border-radius:7px;}
QPushButton#flat:hover{background:#eaebf3;}
QPushButton#tint{background:#eeedff;color:#5146c9;border:1px solid #e4e1ff;}
QPushButton#tint:hover{background:#e2e0ff;}
QListWidget,QScrollArea{background:transparent;border:none;outline:0;}
QLineEdit,QComboBox,QPlainTextEdit{border:1px solid #dfe3ed;background:#fafbfc;border-radius:8px;padding:7px 10px;selection-background-color:#6961e2;selection-color:white;}
QLineEdit:focus,QComboBox:focus{border-color:#9d95e8;background:white;}
QPlainTextEdit{font-size:12px;font-family:Menlo,monospace;}
QComboBox{font-size:13px;padding-right:19px;} QComboBox::drop-down{border:none;width:18px;}
QComboBox QAbstractItemView{background:white;selection-background-color:#ecebff;selection-color:#4841be;}
QScrollBar:vertical{background:transparent;width:7px;margin:1px;}
QScrollBar::handle:vertical{background:#d4d7e2;min-height:28px;border-radius:3px;}
QScrollBar::add-line:vertical,QScrollBar::sub-line:vertical{height:0px;}
QScrollBar::add-page:vertical,QScrollBar::sub-page:vertical{background:transparent;}
QCheckBox{spacing:7px;padding:3px;}
QToolTip{color:white;background:#252839;border:0;}
"""


def box(horizontal=False, margin=0, gap=0, parent=None):
    layout = (QHBoxLayout if horizontal else QVBoxLayout)(parent)
    layout.setContentsMargins(margin, margin, margin, margin)
    layout.setSpacing(gap)
    return layout


def text(value="", size=14, color=INK, bold=False, wrap=False):
    w = QLabel()
    w.setTextFormat(Qt.PlainText)
    w.setText(value)
    w.setWordWrap(wrap)
    w.setStyleSheet(
        f"color:{color};font-size:{size}px;font-weight:{600 if bold else 400};background:transparent;"
    )
    return w


def button(name, action, ico=None, style="", color=GRAY):
    w = QPushButton(name)
    w.setObjectName(style)
    if ico:
        w.setIcon(icon(ico, "white" if style == "primary" else color))
        w.setIconSize(QSize(17, 17))
    w.clicked.connect(lambda checked=False: action())
    w.setCursor(Qt.PointingHandCursor)
    w.setAutoDefault(False)
    return w


def rule():
    line = QFrame()
    line.setFixedHeight(1)
    line.setStyleSheet("background:#e9ebf2;")
    return line


def chip(title, fg=BLUE, bg="#efeeff"):
    c = text(title)
    c.setStyleSheet(
        f"font-size:12px;color:{fg};background:{bg};padding:4px 8px;border-radius:6px;font-weight:500;"
    )
    return c


def mark(name, color, size=18):
    w = QLabel()
    w.setPixmap(icon(name, color).pixmap(size, size))
    w.setFixedSize(size, size)
    return w


def hrow(parent, *widgets, gap=8):
    l = box(True, gap=gap)
    parent.addLayout(l)
    for w in widgets:
        if w is None:
            l.addStretch()
        else:
            l.addWidget(w)
    return l


def daykey(stamp):
    d = datetime.fromisoformat(stamp).astimezone()
    delta = (datetime.now().date() - d.date()).days
    return (
        "今天"
        if delta == 0
        else "昨天"
        if delta == 1
        else "过去 7 天"
        if delta < 7
        else d.strftime("%Y 年 %m 月")
    ), d.strftime("%H:%M" if delta < 2 else "%m/%d")


def addrow(view, data, height):
    item = QListWidgetItem()
    item.setData(Qt.UserRole, data)
    item.setSizeHint(QSize(1, height))
    view.addItem(item)
    if data.get("heading"):
        item.setFlags(Qt.NoItemFlags)
    if data.get("tip"):
        item.setToolTip(data["tip"])
    return item


class Rows(QStyledItemDelegate):
    def paint(self, p, opt, index):
        p.save()
        p.setRenderHint(QPainter.Antialiasing)
        r = opt.rect
        w = r.width()
        h = r.height()
        p.translate(r.topLeft())
        d = index.data(Qt.UserRole)

        def words(value, x, y, width, size=14, color=INK, weight=False, right=False):
            f = QFont(QApplication.font())
            f.setPixelSize(size)
            f.setWeight(QFont.DemiBold if weight else QFont.Normal)
            p.setFont(f)
            p.setPen(QColor(color))
            p.drawText(
                QRectF(x, y - 13, width, 26),
                int((Qt.AlignRight if right else Qt.AlignLeft) | Qt.AlignVCenter),
                p.fontMetrics().elidedText(str(value), Qt.ElideRight, max(1, int(width))),
            )

        def draw(k, x, y, c, size=17, fill=False):
            icon(k, c, fill).paint(p, x, y, size, size)

        if d.get("heading"):
            words(d["heading"], 12, h / 2 + 2, w - 26, 12, GRAY, True)
            p.restore()
            return
        chosen = bool(opt.state & QStyle.State_Selected)
        if chosen or opt.state & QStyle.State_MouseOver:
            p.setPen(Qt.NoPen)
            p.setBrush(QColor("#e9e8fe" if chosen else "#eceef5" if d.get("nav") else "#f5f6fa"))
            p.drawRoundedRect(QRectF(2, 2, w - 4, h - 4), 9, 9)
        if d.get("nav"):
            draw(d["icon"], 13, h // 2 - 9, d["color"], 18)
            words(d["name"], 41, h / 2, w - 86, 14, "#423bb0" if chosen else INK, chosen)
            words(d["count"], w - 46, h / 2, 31, 12, BLUE if chosen else GRAY, False, True)
        else:
            words(d["title"], 15, 22, w - (53 if d.get("star") else 32), 15, INK, True)
            if d.get("star"):
                draw("star", w - 30, 14, "#df962c", 15, True)
            c = COLORS.get(d["source"], "#77869b")
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(c))
            p.drawEllipse(QRectF(16, 45, 7, 7))
            words(NAMES[d["source"]], 29, 48, w - 102, 12, "#616b81")
            words(daykey(d["updated"])[1], w - 70, 48, 54, 12, GRAY, False, True)
        p.restore()


def listbox():
    obj = QListWidget()
    obj.setItemDelegate(Rows(obj))
    obj.setMouseTracking(True)
    obj.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
    obj.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
    obj.setCursor(Qt.PointingHandCursor)
    return obj


class Job(QThread):
    done = pyqtSignal(object)
    failed = pyqtSignal(str)

    def __init__(self, fn, parent):
        super().__init__(parent)
        self.fn = fn

    def run(self):
        try:
            self.done.emit(self.fn())
        except Exception as e:
            self.failed.emit(str(e))


class Sheet(QDialog):
    def __init__(self, parent, title, hint, width=460):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setMinimumWidth(width)
        self.v = box(margin=24, gap=14, parent=self)
        self.v.addWidget(text(title, 20, INK, True))
        self.v.addWidget(text(hint, 13, GRAY, wrap=True))

    def actions(self, caption, action):
        self.go = button(caption, action, None, "primary")
        hrow(self.v, None, button("取消", self.reject), self.go)


class ImportSheet(Sheet):
    def __init__(self, parent):
        super().__init__(parent, "导入本机项目", "先选择应用，再按工作目录归类。查找时会检查日志元数据，部分格式需要读取文件头尾。索引不保存聊天正文。", 535)
        self.flags = {}
        self.jobs = None
        grid = box(True, gap=12)
        self.v.addLayout(grid)
        cols = [box(gap=3), box(gap=3)]
        for col in cols:
            grid.addLayout(col)
        for i, (value, name) in enumerate(NAMES.items()):
            cb = QCheckBox(name)
            cb.setEnabled(source_path(value).is_dir())
            cb.setToolTip(str(source_path(value)))
            cb.toggled.connect(self.invalidate)
            cols[i % 2].addWidget(cb)
            self.flags[value] = cb
        hrow(
            self.v,
            button("查找项目", self.discover, "search", "tint", BLUE),
            None,
            button("手动选择目录", self.pick, "folder"),
        )
        self.hint = text("灰色表示本机未发现默认目录。", 12, GRAY, wrap=True)
        self.v.addWidget(self.hint)
        self.items = QListWidget()
        self.items.setMinimumHeight(100)
        self.items.setMaximumHeight(195)
        self.items.setStyleSheet(
            "QListWidget{border:1px solid #e6e7ee;border-radius:8px;}QListWidget::item{padding:6px;}"
        )
        self.v.addWidget(self.items)
        self.actions("导入所选项目", self.commit)

    def keys(self):
        return [k for k, c in self.flags.items() if c.isChecked()]

    def invalidate(self):
        self.items.clear()
        self.hint.setText("请选择查找项目或手动添加目录。")

    def insert(self, path, desc):
        if any(self.items.item(i).data(Qt.UserRole) == path for i in range(self.items.count())):
            return
        item = QListWidgetItem(f"{Path(path).name or path}   {desc}\n{path}")
        item.setToolTip(path)
        item.setData(Qt.UserRole, path)
        item.setCheckState(Qt.Unchecked if desc else Qt.Checked)
        self.items.addItem(item)

    def discover(self):
        keys = self.keys()
        if not keys:
            self.hint.setText("先勾选至少一个应用。")
            return
        self.items.clear()
        self.hint.setText("正在按项目路径整理…")
        self.setEnabled(False)
        self.jobs = Job(lambda: projects(keys), self)
        self.jobs.done.connect(self.ready)
        self.jobs.failed.connect(self.problem)
        self.jobs.start()

    def problem(self, s):
        self.setEnabled(True)
        self.hint.setText(s)

    def reject(self):
        if not self.jobs or not self.jobs.isRunning():
            super().reject()

    def ready(self, result):
        self.setEnabled(True)
        for p, counts in sorted(result["projects"].items(), key=lambda x: -sum(x[1].values())):
            if Path(p).is_dir():
                self.insert(p, f"·  {sum(counts.values())} 条")
        n = sum(result["unassigned"].values())
        self.hint.setText(
            f"找到 {self.items.count()} 个可用目录，{n} 条未归属。勾选需要的项目。" + " ".join(result["warnings"].values())
        )

    def pick(self):
        p = QFileDialog.getExistingDirectory(self, "添加本机项目")
        if p:
            self.insert(p, "")

    def commit(self):
        keys = self.keys()
        paths = [
            it.data(Qt.UserRole)
            for it in (self.items.item(i) for i in range(self.items.count()))
            if it.checkState() == Qt.Checked
        ]
        if not keys or not paths:
            self.hint.setText("请勾选来源和项目。")
            return
        try:
            self.added = [add_profile(self.parent().real, p, keys) for p in paths]
        except Exception as e:
            self.problem(str(e))
            return
        self.accept()


class ConnectSheet(Sheet):
    def __init__(self, parent, home):
        super().__init__(
            parent,
            "接入 AI · " + label(prefs(home)),
            "仅在此项目及其子目录匹配 Skill。工具返回的内容可能发送给云端模型。MCP 的权限由各客户端启动参数单独控制。",
            545,
        )
        cfg = prefs(home)
        self.access = QComboBox()
        for label_, value in (("关闭 Skill 访问", "off"), ("仅查标题和标签", "titles"), ("按需检索并读取正文", "read")):
            self.access.addItem(label_, value)
        self.access.setCurrentIndex(max(0, self.access.findData(cfg.get("skill_access"))))
        self.v.addWidget(text("当前项目的 Skill 权限", 14, INK, True))
        self.v.addWidget(self.access)
        self.v.addWidget(text("已安装技能时，可在新会话中说「用 MemBridge 查找上次讨论的方案」。", 13, GRAY, wrap=True))
        self.v.addWidget(rule())
        self.v.addWidget(text("或使用 MCP 配置", 14, INK, True))
        self.client = QComboBox()
        self.client.addItems(["Codex", "Claude Code / Antigravity / WorkBuddy", "DeepSeek Harness"])
        self.body = QCheckBox("生成允许读正文的配置")
        self.output = QPlainTextEdit()
        self.output.setReadOnly(True)
        self.output.setFixedHeight(142)
        self.v.addWidget(self.client)
        self.v.addWidget(self.body)
        self.v.addWidget(self.output)
        self.client.currentIndexChanged.connect(self.snip)
        self.body.toggled.connect(self.snip)
        self.home = home
        self.snip()
        self.copy = button("复制 MCP 配置", self.copy_cmd, "copy")
        hrow(
            self.v,
            self.copy,
            None,
            button("取消", self.reject),
            button("保存 Skill 权限", self.accept, None, "primary"),
        )

    def copy_cmd(self):
        QApplication.clipboard().setText(self.output.toPlainText())
        self.copy.setText("已复制")

    def snip(self):
        f = StringIO()
        with redirect_stdout(f):
            snippets(self.home, self.body.isChecked())
        pieces = f.getvalue().strip().split("\n\n")
        self.output.setPlainText(pieces[self.client.currentIndex()].split("\n", 1)[1])
        if hasattr(self, "copy"):
            self.copy.setText("复制 MCP 配置")


class Window(QMainWindow):
    def __init__(self, base=None, force_demo=False):
        super().__init__()
        self.real = base or Path.home() / ".membridge"
        self.sandbox = None
        self.preview = force_demo or not profiles(self.real)
        if self.preview:
            self.sandbox = tempfile.TemporaryDirectory()
            self.base = Path(self.sandbox.name).resolve()
            populate(self.base)
        else:
            self.base = self.real
        self.setWindowTitle("MemBridge  ·  项目会话")
        self.setMinimumSize(940, 590)
        self.resize(1240, 805)
        self.setWindowIcon(icon("logo", BLUE))
        self.busy = False
        self.job = None
        self.active = None
        self.current = None
        self.rows = []
        self.cfg = {}
        split = QSplitter()
        split.setChildrenCollapsible(False)
        split.setHandleWidth(1)
        self.setCentralWidget(split)

        def column(name, minimum):
            page = QFrame()
            page.setObjectName(name)
            page.setMinimumWidth(minimum)
            split.addWidget(page)
            return box(parent=page)

        side = column("rail", 188)
        side.setContentsMargins(13, 18, 13, 14)
        brand = box(True, gap=10)
        brand.setContentsMargins(8, 4, 0, 22)
        side.addLayout(brand)
        badge = QLabel()
        badge.setFixedSize(33, 33)
        badge.setAlignment(Qt.AlignCenter)
        badge.setStyleSheet("border-radius:10px;background:#5b54d9;")
        badge.setPixmap(icon("logo", "white").pixmap(24, 24))
        brand.addWidget(badge)
        brand.addWidget(text("MemBridge", 19, INK, True))
        brand.addStretch()
        self.import_btn = button("  导入项目", self.import_now, "plus", "primary")
        side.addWidget(self.import_btn)
        side.addSpacing(16)
        self.nav = listbox()
        self.nav.currentItemChanged.connect(self.navigate)
        side.addWidget(self.nav, 1)
        side.addWidget(rule())
        side.addSpacing(12)
        self.foot = text("", 13, GRAY, True)
        self.extra = text("", 11, GRAY)
        hrow(side, mark("lock", "#368176", 16), self.foot, None)
        side.addSpacing(7)
        side.addWidget(self.extra)
        side.addSpacing(6)
        middle = column("page", 282)
        middle.setContentsMargins(12, 0, 12, 12)
        head = box(margin=8, gap=13)
        head.setContentsMargins(8, 23, 8, 6)
        middle.addLayout(head)
        self.heading = text("", 19, INK, True)
        self.heading.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.rename = button("", self.edit_project, "edit", "flat")
        self.rename.setToolTip("改项目名或置顶")
        self.refresh = button("", lambda: self.load(self.active), "refresh", "flat")
        self.refresh.setToolTip("刷新项目目录")
        hrow(head, self.heading, self.rename, self.refresh, gap=4).setStretch(0, 1)
        self.search = QLineEdit()
        self.search.setPlaceholderText("搜索标题或标签")
        self.search.setClearButtonEnabled(True)
        self.search.addAction(icon("search"), QLineEdit.LeadingPosition)
        self.search.setFixedHeight(38)
        self.search.textChanged.connect(self.filter)
        head.addWidget(self.search)
        self.source = QComboBox()
        self.source.currentIndexChanged.connect(self.filter)
        self.count = text("", 12, GRAY)
        hrow(head, self.source, None, self.count)
        self.list = listbox()
        self.list.currentItemChanged.connect(self.selected)
        middle.addWidget(self.list, 1)
        right = column("page", 398)
        header = box(True, gap=8)
        header.setContentsMargins(24, 20, 24, 17)
        right.addLayout(header)
        header.addWidget(mark("folder", GRAY))
        self.breadcrumb = text("", 13, GRAY)
        self.breadcrumb.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        header.addWidget(self.breadcrumb, 1)
        self.badge = chip("示例数据", "#925e1a", "#fff2d8")
        header.addWidget(self.badge)
        self.connect_btn = button(" 接入 AI", self.connect_ai, "link", "tint", BLUE)
        header.addWidget(self.connect_btn)
        right.addWidget(rule())
        self.area = QScrollArea()
        self.area.setWidgetResizable(True)
        self.area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        right.addWidget(self.area, 1)
        right.addWidget(rule())
        bottom = box(True, gap=10)
        bottom.setContentsMargins(20, 15, 20, 16)
        right.addLayout(bottom)
        self.status = text("", 12, GRAY)
        self.status.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        bottom.addWidget(self.status, 1)
        self.handoff = button(" 复制接续指令", self.copy_ref, "copy", "primary")
        self.handoff.setToolTip("只复制会话引用，不复制正文")
        bottom.addWidget(self.handoff)
        split.setSizes([230, 344, 666])
        for key, fn in [
            ("Ctrl+K", self.search.setFocus),
            ("Ctrl+F", self.search.setFocus),
            ("Ctrl+R", lambda: self.load(self.active)),
        ]:
            shortcut = QShortcut(QKeySequence(key), self)
            shortcut.activated.connect(fn)
        self.load()

    def start_job(self, fn, ok, status):
        if self.busy:
            return
        self.busy = True
        self.status.setText(status)
        self.centralWidget().setEnabled(False)
        self.job = Job(fn, self)

        def finish(res=None, error=False):
            self.busy = False
            self.centralWidget().setEnabled(True)
            self.status.setText("")
            if error:
                QMessageBox.warning(self, "操作失败", res)
                return
            try:
                ok(res)
            except Exception as exc:
                QMessageBox.warning(self, "操作失败", str(exc))

        self.job.done.connect(finish)
        self.job.failed.connect(lambda s: finish(s, True))
        self.job.start()

    def closeEvent(self, event):
        if self.busy or (self.job and self.job.isRunning()):
            event.ignore()
            return
        if self.sandbox:
            self.sandbox.cleanup()
        super().closeEvent(event)

    def load(self, focus=None):
        def scan():
            cfg = profiles(self.base)
            items = []
            reports = []
            batch = {}
            for home in cfg:
                try:
                    part, rep = overview(home, batch)
                except Exception as e:
                    reports.append({"warnings": [str(e)]})
                    continue
                items.extend(part)
                reports.append(rep)
            return cfg, sorted(items, key=lambda r: r["updated"], reverse=True), reports

        def ready(result):
            self.cfg, self.rows, reports = result
            self.badge.setVisible(self.preview)
            self.connect_btn.setText(" 接入 AI")
            self.foot.setText("示例工作区" if self.preview else "本机存储")
            warnings = [s for r in reports for s in r["warnings"]]
            self.extra.setText(
                "查看示例 · 导入后切换"
                if self.preview
                else f"{len(self.cfg)} 个项目   ·   {sum(r.get('index_bytes',0) for r in reports)//1024} KiB"
                + ("   ⚠" if warnings else "")
            )
            self.extra.setToolTip("\n".join(warnings))
            if warnings:
                self.status.setText("部分来源未成功读取")
            self.rebuild(focus or (next(iter(self.cfg), None) if self.preview else "recent"))
            if self.preview and self.list.count() > 1:
                self.list.setCurrentRow(1)

        self.start_job(scan, ready, "正在整理本机目录…")

    def rebuild(self, target, keep=False):
        self.nav.blockSignals(True)
        self.nav.clear()
        latest = {}
        for rec in self.rows:
            latest.setdefault(rec["home"], rec["updated"])

        def order(entry):
            h, cfg = entry
            return (
                cfg.get("inbox", False),
                cfg.get("pinned", False),
                Path(cfg["project"]).exists(),
                latest.get(h, ""),
            )

        def entry(k, title, ico, num, color=GRAY, tip=""):
            item = addrow(
                self.nav,
                {
                    "nav": True,
                    "key": k,
                    "icon": ico,
                    "name": title,
                    "color": color,
                    "count": num,
                    "tip": tip,
                },
                42,
            )
            if k == target:
                self.nav.setCurrentItem(item)

        entry("recent", "最近会话", "clock", len(self.rows))
        entry("stars", "星标会话", "star", sum(r["star"] for r in self.rows), "#c38a34")
        addrow(self.nav, {"heading": "项目"}, 46)
        for i, (h, cfg) in enumerate(sorted(self.cfg.items(), key=order, reverse=True)):
            gone = not Path(cfg["project"]).is_dir()
            entry(
                h,
                label(cfg),
                "layers" if cfg.get("inbox") else "pin" if cfg.get("pinned") else "folder",
                sum(r["home"] == h for r in self.rows),
                GRAY if gone else PALETTE[i % len(PALETTE)],
                ("历史目录 · " if gone else "") + cfg["project"],
            )
        self.nav.blockSignals(False)
        if not self.nav.currentItem():
            self.nav.setCurrentRow(0)
        elif not keep:
            self.navigate(self.nav.currentItem())

    def navigate(self, item, old=None):
        if not item:
            return
        data = item.data(Qt.UserRole)
        if not data.get("nav"):
            return
        self.active = data["key"]
        self.heading.setText(data["name"])
        self.heading.setToolTip(data.get("tip", ""))
        self.rename.setVisible(self.active in self.cfg and not self.cfg[self.active].get("inbox"))
        self.search.blockSignals(True)
        self.search.clear()
        self.search.blockSignals(False)
        self.source.blockSignals(True)
        self.source.clear()
        self.source.addItem("全部来源", "")
        for n in sorted({r["source"] for r in self.scope()}):
            self.source.addItem(NAMES[n], n)
        self.source.blockSignals(False)
        self.filter()

    def scope(self):
        return [
            r
            for r in self.rows
            if self.active == "recent"
            or r["home"] == self.active
            or (self.active == "stars" and r["star"])
        ]

    def filter(self, *args):
        self.list.blockSignals(True)
        self.list.clear()
        group = None
        count = 0
        q = self.search.text().strip().casefold()
        src = self.source.currentData()
        for r in self.scope():
            if src and r["source"] != src:
                continue
            keywords = " ".join([r["title"], label(self.cfg[r["home"]]), *r.get("tags", [])])
            if q not in keywords.casefold():
                continue
            day = daykey(r["updated"])[0]
            if group != day:
                group = day
                addrow(self.list, {"heading": day}, 34)
            addrow(self.list, {**r, "tip": label(self.cfg[r["home"]]) + " · " + r["title"]}, 70)
            count += 1
        self.list.blockSignals(False)
        self.count.setText(f"{count} 条会话")
        self.empty(count)

    def reader(self):
        obj = QWidget()
        obj.setObjectName("body")
        col = box(parent=obj, gap=12)
        col.setContentsMargins(29, 26, 29, 28)
        self.area.setWidget(obj)
        return col

    def empty(self, count):
        self.current = None
        self.breadcrumb.setText(self.heading.text())
        self.handoff.setDisabled(True)
        self.connect_btn.setEnabled(self.active in self.cfg and not self.cfg[self.active].get("inbox"))
        col = self.reader()
        col.addStretch()
        l = mark("chat", BLUE, 36)
        col.addWidget(l, 0, Qt.AlignHCenter)
        col.addWidget(text("选择一条会话" if count else "没有匹配的会话", 18, INK, True), 0, Qt.AlignHCenter)
        col.addWidget(text("选中后才会从原文件读取内容" if count else "可以切换来源或导入项目", 13, GRAY), 0, Qt.AlignHCenter)
        col.addStretch()
        self.status.setText("原文留在来源应用")

    def selected(self, item, old=None):
        if not item:
            return
        r = item.data(Qt.UserRole)
        if "id" not in r:
            return
        self.current = next(v for v in self.rows if r["id"] == v["id"] and r["home"] == v["home"])
        self.read()

    def read(self, start=0):
        r = self.current

        def get():
            with closing(Catalog(r["home"])) as c:
                return c.read(r["id"], start=start, limit=8, budget=6000)

        self.reader().addWidget(text("正在读取片段…", 13, GRAY))
        self.handoff.setEnabled(False)
        self.start_job(get, self.show_read, "按需读取…")

    def show_read(self, part):
        self.part = part
        r = self.current
        if not r or r["id"] != part["id"]:
            return
        self.breadcrumb.setText(label(self.cfg[r["home"]]))
        self.handoff.setEnabled(True)
        self.handoff.setText(" 复制接续指令")
        inbox = self.cfg[r["home"]].get("inbox")
        self.connect_btn.setEnabled(not inbox)
        if inbox:
            self.handoff.setText(" 归入项目")
            self.handoff.setToolTip("手动确认该会话的归属")
        else:
            self.handoff.setToolTip("只复制会话引用，不复制正文")
        col = self.reader()
        title = text(r["title"], 22, INK, True, True)
        star = button("", self.star, "star", "flat")
        if r["star"]:
            star.setIcon(icon("star", "#df962c", True))
        star.setToolTip("取消星标" if r["star"] else "加星标")
        edit = button("", self.edit_chat, "edit", "flat")
        edit.setToolTip("编辑本地标题和标签")
        hrow(col, title, star, edit, gap=4).setStretch(0, 1)
        c = COLORS.get(r["source"], GRAY)
        stamp = datetime.fromisoformat(r["updated"]).astimezone().strftime("%Y 年 %m 月 %d 日   %H:%M")
        hrow(col, text(NAMES[r["source"]], 13, c, True), text("·   " + stamp, 12, GRAY), None)
        if r.get("tags"):
            label_tags = text("    ".join("# " + tag for tag in r["tags"]), 13, BLUE, False, True)
            col.addWidget(label_tags)
        col.addSpacing(7)
        col.addWidget(rule())
        col.addSpacing(2)
        msgs = part["messages"]
        if msgs and msgs[0]["message"] > 1:
            earlier = max(1, msgs[0]["message"] - 8)
            col.addWidget(button("查看更早消息", lambda: self.read(earlier)), 0, Qt.AlignHCenter)
        for m in msgs:
            user = m["role"] == "user"
            fg = BLUE if user else c
            hrow(
                col,
                mark("person" if user else "layers", fg),
                text("你" if user else NAMES[r["source"]], 13, fg, True),
                None,
            )
            content = text(m["text"] + ("  … 〔片段已截短〕" if m["truncated"] else ""), 15, INK, False, True)
            content.setTextInteractionFlags(Qt.TextSelectableByMouse | Qt.TextSelectableByKeyboard)
            content.setStyleSheet(
                "font-size:15px;color:#30374a;"
                + (
                    "background:#f3f3fc;border-radius:10px;padding:12px 14px;"
                    if user
                    else "padding:1px 2px 1px 1px;"
                )
            )
            col.addWidget(content)
            col.addSpacing(7)
        if not msgs:
            col.addWidget(text("本页没有更多可见消息。", 13, GRAY))
        if len(msgs) == 8 or (msgs and msgs[-1]["truncated"]):
            hrow(
                col,
                button("继续查看", lambda: self.read(msgs[-1]["message"] + 1)),
                None,
                button("回到最新", self.read),
            )
        elif not msgs or msgs[0]["message"] > 1:
            col.addWidget(button("回到最新", self.read), 0, Qt.AlignRight)
        col.addStretch()
        self.status.setText(f"显示 {len(msgs)} 条消息  ·  仅在本机读取")

    def copy_ref(self):
        r = self.current
        if not r:
            return
        if self.cfg[r["home"]].get("inbox"):
            dlg = Sheet(self, "归入项目", "确认后将这条会话关联到目标目录，同时启用该应用在目标目录的索引。Skill 权限将关闭，需在接入 AI 中重新选择。")
            projects = QComboBox()
            for h, cfg in self.cfg.items():
                if not cfg.get("inbox"):
                    projects.addItem(label(cfg), h)
            path = text("", 12, GRAY, wrap=True)

            def selected():
                if projects.currentData():
                    path.setText(self.cfg[projects.currentData()]["project"])

            projects.currentIndexChanged.connect(selected)
            selected()
            dlg.v.addWidget(projects)
            dlg.v.addWidget(path)
            dlg.actions("确认归类", dlg.accept)
            if dlg.exec_() and projects.currentData():
                dest = projects.currentData()
                try:
                    assign(r["home"], dest, r["id"], r["source"])
                except Exception as e:
                    QMessageBox.warning(self, "无法归类", str(e))
                    return
                self.load(dest)
            return
        prompt = f"请用 MemBridge 读取当前项目中 {NAMES[r['source']]} 的会话 {r['id']}，核对最近的决定和未完成项，再继续上次的工作。"
        if self.preview:
            prompt = "【示例，非真实会话】" + prompt
        QApplication.clipboard().setText(prompt)
        self.handoff.setText(" 已复制引用")
        self.status.setText("仅复制引用 · 请在同项目内使用")

    def edit_project(self):
        h = self.active
        if h not in self.cfg:
            return
        dialog = Sheet(self, "整理项目", "项目别名和置顶仅在 MemBridge 生效。")
        name = QLineEdit(label(self.cfg[h]))
        name.setMaxLength(60)
        pin = QCheckBox("置顶项目")
        pin.setChecked(self.cfg[h].get("pinned", False))
        dialog.v.addWidget(name)
        dialog.v.addWidget(pin)
        dialog.actions("保存", dialog.accept)
        if dialog.exec_():
            self.cfg[h] = update(h, display_name=short_title(name.text()), pinned=pin.isChecked())
            self.rebuild(h)

    def star(self):
        r = self.current
        if r:
            edit_item(r["home"], r["id"], star=not r["star"])
            r["star"] = not r["star"]
            self.rebuild(self.active, True)
            if self.active == "stars" and not r["star"]:
                self.filter()
                return
            i = self.list.currentItem()
            if i:
                i.setData(Qt.UserRole, dict(r))
            self.show_read(self.part)

    def edit_chat(self):
        r = self.current
        if not r:
            return
        dialog = Sheet(self, "整理会话", "修改本地别名和标签。清空别名可恢复原始标题。")
        cfg = prefs(r["home"])
        title = QLineEdit(cfg.get("titles", {}).get(r["id"], ""))
        title.setPlaceholderText(r["title"])
        title.setMaxLength(120)
        tags = QLineEdit("，".join(r.get("tags", [])))
        dialog.v.addWidget(text("本地标题", 13, INK, True))
        dialog.v.addWidget(title)
        dialog.v.addWidget(text("标签 · 逗号分隔，最多 6 个", 13, INK, True))
        dialog.v.addWidget(tags)
        dialog.actions("保存", dialog.accept)
        if dialog.exec_():
            edit_item(r["home"], r["id"], title=title.text(), tags=re.split("[,，]", tags.text()))
            self.load(self.active)

    def connect_ai(self):
        if self.preview:
            tip = Sheet(
                self,
                "将项目接入 AI",
                "当前显示的是示例内容。导入自己的项目后，可以为每个项目开启 Skill，或复制 Codex、Claude Code、Antigravity、DeepSeek Harness 和 WorkBuddy 的 MCP 配置。",
            )
            tip.actions("导入本机项目", tip.accept)
            if tip.exec_():
                self.import_now()
            return
        h = self.current["home"] if self.current else self.active
        if h not in self.cfg or self.cfg[h].get("inbox"):
            return
        dialog = ConnectSheet(self, h)
        if dialog.exec_():
            self.cfg[h] = update(h, skill_access=dialog.access.currentData())
            self.status.setText("Skill 权限已保存")

    def import_now(self):
        dialog = ImportSheet(self)
        if dialog.exec_():
            self.base = self.real
            self.preview = False
            self.load(dialog.added[0])


def application():
    QApplication.setAttribute(Qt.AA_EnableHighDpiScaling, True)
    QApplication.setAttribute(Qt.AA_UseHighDpiPixmaps, True)
    app = QApplication(["MemBridge"])
    app.setApplicationName("MemBridge")
    app.setStyle("Fusion")
    if sys.platform == "darwin":
        app.setFont(QFont("PingFang SC"))
    app.setStyleSheet(STYLE)
    return app


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser()
    parser.add_argument("--demo", action="store_true", help="用临时示例会话启动")
    args = parser.parse_args()
    app = application()
    window = Window(force_demo=args.demo)
    window.show()
    sys.exit(app.exec_())
