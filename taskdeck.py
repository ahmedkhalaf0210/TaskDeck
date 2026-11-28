# -*- coding: utf-8 -*-
"""مهامي (TaskDeck): قائمة مهام عائمة تختبئ على حافة الشاشة."""
import json, os, sys, time, uuid
from datetime import date, datetime, timedelta
from pathlib import Path

from PySide6.QtCore import (Qt, QUrl, QTimer, QPoint, QRect, QRectF, QSize, QEventLoop, QDate, QTime, QLocale, QPropertyAnimation,
                            QParallelAnimationGroup, QEasingCurve, QEvent)
from PySide6.QtGui import (QDesktopServices, QColor, QPainter, QFont, QFontMetrics, QCursor, QIcon, QPixmap,
                           QPen, QPolygonF, QGuiApplication, QKeySequence, QShortcut)
from PySide6.QtCore import QPointF
from PySide6.QtWidgets import (QApplication, QWidget, QVBoxLayout, QHBoxLayout, QLabel,
    QPushButton, QLineEdit, QListWidget, QListWidgetItem, QStyledItemDelegate, QStyle,
    QAbstractItemView, QMenu, QSystemTrayIcon, QProgressBar,
    QTabBar, QSizeGrip, QFrame, QPlainTextEdit, QCalendarWidget, QScrollArea,
    QButtonGroup)
from PySide6.QtNetwork import QLocalServer, QLocalSocket

import appearance
import panels
import schedule
import winsys

APP_NAME = "TaskDeck"
ROW_H = 54
HANDLE_DELAY = 0.35      # ثانية يبقى فيها الماوس على الحافة قبل ظهور السهم
UNDO_MS = 7000
LOCK_GRACE = 30          # ثانية قفل قبل اعتبارك بعيداً
IDLE_CHOICES = (0, 3, 5, 10, 15, 30)
SUB_H = 28
NOTE_MAX = 76
SORTS = {"manual": "ترتيبي اليدوي", "stars": "حسب النجوم", "due": "حسب الموعد"}


def data_file():
    base = os.environ.get("TASKDECK_HOME") or os.path.join(
        os.environ.get("APPDATA") or str(Path.home() / ".config"), APP_NAME)
    Path(base).mkdir(parents=True, exist_ok=True)
    return Path(base) / "data.json"


def new_task(title):
    return {"id": uuid.uuid4().hex, "title": title, "done": False, "done_at": None,
            "stars": 0, "spent": 0, **schedule.defaults()}


class Store:
    def __init__(self):
        self.path = data_file()
        self.data = {"lists": [{"name": "عامة", "tasks": []}], "current": 0,
                     "side": "right", "y": None, "height": 720, "pinned": False,
                     "theme": "برتقالي",
                     "idle_minutes": 5, "quiet_fullscreen": True,
                     "sort": "manual", "hide_done": False, "min_stars": 0,
                     "mode": "dark", "font": "normal", "width": 330, "opacity": 100,
                     "mini": False, "mini_pos": None, "pomodoro": False,
                     "pomo_work": 25, "pomo_break": 5, "pomo_long": 15, "pomo_every": 4}
        if self.path.exists():
            try:
                loaded = json.loads(self.path.read_text(encoding="utf-8"))
                assert loaded["lists"]
                self.data.update(loaded)
            except Exception:
                # لا نمسح ملفاً تالفاً: نحتفظ بنسخة منه
                self.path.replace(self.path.with_name(f"data-damaged-{int(time.time())}.json"))
        self.upgrade()

    def upgrade(self):
        """يضيف الحقول الجديدة لمهام الإصدارات السابقة مع نسخة احتياطية."""
        tasks = [t for lst in self.data["lists"] for t in lst["tasks"]]
        if any("subs" not in t for t in tasks):
            backup = self.path.with_name("data-backup-before-update.json")
            if self.path.exists() and not backup.exists():
                backup.write_bytes(self.path.read_bytes())
        for t in tasks:
            for key, value in schedule.defaults().items():
                t.setdefault(key, value)

    def save(self):
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.data, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, self.path)


def clock(sec):
    h, rem = divmod(int(sec), 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02}:{s:02}" if h else f"{m:02}:{s:02}"


def app_icon(color):
    pm = QPixmap(64, 64); pm.fill(Qt.transparent)
    p = QPainter(pm); p.setRenderHint(QPainter.Antialiasing)
    p.setPen(Qt.NoPen); p.setBrush(QColor("#25272b")); p.drawRoundedRect(2, 2, 60, 60, 14, 14)
    p.setPen(QPen(QColor(color), 8, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    p.drawPolyline(QPolygonF([QPointF(17, 33), QPointF(28, 45), QPointF(48, 20)]))
    p.end()
    return QIcon(pm)


class Bars(QWidget):
    """أعمدة تشبه المعادل الصوتي: المهام المنجزة في آخر 14 يوماً."""
    def __init__(self):
        super().__init__()
        self.values = [0] * 14
        self.accent, self.off_color = "#ff9420", "#303338"
        self.setFixedHeight(42)
        self.setLayoutDirection(Qt.LeftToRight)

    def paintEvent(self, _):
        p = QPainter(self)
        n, gap = len(self.values), 3
        w = (self.width() - gap * (n - 1)) / n
        top = max(max(self.values), 5)
        for i, v in enumerate(self.values):
            lit = round(v / top * 10)
            for seg in range(10):
                c = QColor(self.accent) if seg < lit else QColor(self.off_color)
                p.fillRect(QRectF(i * (w + gap), self.height() - 4 * (seg + 1), w, 3), c)


class TaskDelegate(QStyledItemDelegate):
    def __init__(self, win):
        super().__init__(win)
        self.win = win

    @staticmethod
    def check_rect(r):   # الدائرة على اليمين
        return QRect(r.right() - 32, r.top() + 16, 22, 22)

    @staticmethod
    def stars_rect(r):   # النجوم أسفل اليسار
        return QRect(r.left() + 10, r.top() + 30, 75, 18)

    @staticmethod
    def expand_rect(r):  # زر + لفتح التفاصيل
        return QRect(r.left() + 9, r.top() + 8, 18, 18)

    def details(self, t, r):
        """أماكن عناصر القسم المفتوح: يستخدمها الرسم والضغط معاً."""
        parts, y = [], r.top() + ROW_H
        if not t["expanded"]:
            return parts, y
        left, width = r.left() + 8, r.width() - 16
        for sub in t["subs"]:
            parts.append(("sub", QRect(left, y, width - 28, SUB_H), sub))
            y += SUB_H
        if t["notes"]:
            font = QFont(self.win.list.font()); font.setPixelSize(12)
            need = QFontMetrics(font).boundingRect(
                QRect(0, 0, width - 40, 2000), Qt.TextWordWrap, t["notes"]).height()
            height = min(need, NOTE_MAX) + 10
            parts.append(("note", QRect(left, y + 2, width - 28, height), None))
            y += height + 4
        half = (width - 28) // 2
        parts.append(("edit", QRect(left, y, half, SUB_H), None))
        parts.append(("add", QRect(left + half, y, width - 28 - half, SUB_H), None))
        return parts, y + SUB_H + 4

    def sizeHint(self, opt, index):
        t = self.win.task_by_id(index.data(Qt.UserRole))
        width = self.win.list.viewport().width()
        if not t:
            return QSize(width, ROW_H)
        k = self.win.k
        return QSize(width, round(self.details(t, QRect(0, 0, round(width / k), ROW_H))[1] * k))

    def logical(self, r):
        """الصف بمقاييس الخط العادي؛ الرسم والضغط يكبّرانه حسب حجم الخط."""
        return QRect(0, 0, round(r.width() / self.win.k), round(r.height() / self.win.k))

    @staticmethod
    def delete_rect(row):   # علامة × بجوار المهمة الفرعية من جهة اليسار
        return QRect(row.left(), row.top() + 4, 20, 20)

    @staticmethod
    def check_mark(p, c, color, done):
        p.setPen(QPen(color, 2)); p.setBrush(color if done else Qt.NoBrush)
        p.drawEllipse(c)
        if done:
            x, y, k = c.x(), c.y(), c.width() / 18
            p.setPen(QPen(QColor("#1d1e21"), 2.2))
            p.drawPolyline(QPolygonF([QPointF(x + 5 * k, y + 9 * k), QPointF(x + 8 * k, y + 12 * k),
                                      QPointF(x + 14 * k, y + 6 * k)]))

    @staticmethod
    def text(p, rect, value, align=Qt.AlignRight):
        p.drawText(rect, Qt.AlignVCenter | Qt.AlignAbsolute | align, value)

    def paint(self, p, opt, index):
        t = self.win.task_by_id(index.data(Qt.UserRole))
        if not t:
            return
        C = self.win.C
        accent, ink = QColor(self.win.accent), QColor(self.win.ink)
        r = self.logical(opt.rect)
        head = QRect(r.left(), r.top(), r.width(), ROW_H)
        active = t["id"] == self.win.active_id
        late = schedule.is_overdue(t)
        p.save(); p.setRenderHint(QPainter.Antialiasing); p.setClipRect(opt.rect)
        p.translate(opt.rect.topLeft()); p.scale(self.win.k, self.win.k)
        if opt.state & QStyle.State_Selected:
            p.fillRect(head, QColor(C["sel"]))
        elif opt.state & QStyle.State_MouseOver:
            p.fillRect(head, QColor(C["hover"]))
        if late:
            tint = QColor(C["late"]); tint.setAlpha(30); p.fillRect(head, tint)
        if active or late:
            p.fillRect(QRect(r.right() - 2, r.top(), 3, r.height()),
                       QColor(C["late"]) if late else accent)
        p.setPen(QColor(C["sep"])); p.drawLine(r.bottomLeft(), r.bottomRight())

        self.check_mark(p, self.check_rect(r).adjusted(2, 2, -2, -2),
                        QColor(C["late"]) if late else accent, t["done"])

        has_details = bool(t["subs"] or t["notes"])
        e = self.expand_rect(r)
        p.setPen(QPen(accent if has_details else QColor(C["dim"]), 1))
        p.setBrush(Qt.NoBrush); p.drawRoundedRect(e, 4, 4)
        p.drawLine(e.center().x() - 4, e.center().y(), e.center().x() + 4, e.center().y())
        if not t["expanded"]:
            p.drawLine(e.center().x(), e.center().y() - 4, e.center().x(), e.center().y() + 4)

        f = QFont(opt.font); f.setFamily(opt.font.family()); f.setPixelSize(14); f.setStrikeOut(t["done"]); p.setFont(f)
        p.setPen(QColor(C["faint"]) if t["done"] else QColor(C["late"]) if late
                 else ink if active else QColor(C["text"]))
        tr = QRect(r.left() + 34, r.top() + 7, r.width() - 74, 22)
        self.text(p, tr, p.fontMetrics().elidedText(
            t["title"], Qt.ElideRight if is_rtl(t["title"]) else Qt.ElideLeft, tr.width()))

        # سطر المعلومات: الموعد ثم التكرار ثم عدد الفرعية ثم الوقت
        f.setStrikeOut(False); f.setPixelSize(11); p.setFont(f)
        info, color = [], ink if active else QColor(C["muted"])
        if t["done"] and t["reopen_on"]:
            info.append("↻ تعود " + schedule.friendly(
                t["next_due"] or t["reopen_on"] + "T00:00").rsplit(" ", 1)[0])
        else:
            if t["due"] and not t["done"]:
                info.append(("متأخرة: " if late else "⏰ ") + schedule.friendly(t["due"]))
                color = QColor(C["late"]) if late else color
            if t["repeat"]:
                info.append("↻" if info else "↻ " + schedule.REPEATS[t["repeat"]])
        if t["subs"]:
            info.append(f"☑ \u2066{sum(x['done'] for x in t['subs'])}/{len(t['subs'])}\u2069")
        if t["spent"] >= 1 or active:
            info.append("\u200e" + clock(t["spent"]))
        elif not info and t["done"]:
            info.append("منجزة")
        p.setPen(color)
        ir = QRect(r.left() + 90, r.top() + 29, r.width() - 130, 20)
        line = "   ".join(f"\u2067{part}\u2069" for part in info)     # عزل اتجاه كل جزء
        self.text(p, ir, p.fontMetrics().elidedText("\u200f" + line, Qt.ElideLeft, ir.width()))

        f.setPixelSize(14); p.setFont(f)
        s = self.stars_rect(r)
        for i in range(5):
            p.setPen(accent if i < t["stars"] else QColor(C["dim"]))
            p.drawText(QRect(s.left() + i * 15, s.top(), 15, s.height()), Qt.AlignCenter, "★")

        for kind, row, sub in self.details(t, r)[0]:
            f.setStrikeOut(False); f.setPixelSize(12)
            if kind == "sub":
                self.check_mark(p, QRect(row.right() - 17, row.top() + 7, 14, 14), accent, sub["done"])
                f.setStrikeOut(sub["done"]); p.setFont(f)
                p.setPen(QColor(C["faint"]) if sub["done"] else QColor(C["subtext"]))
                area = row.adjusted(24, 0, -26, 0)
                self.text(p, area, p.fontMetrics().elidedText(
                    sub["title"], Qt.ElideRight if is_rtl(sub["title"]) else Qt.ElideLeft,
                    area.width()))
                f.setStrikeOut(False); p.setFont(f); p.setPen(QColor(C["faint"]))
                p.drawText(self.delete_rect(row), Qt.AlignCenter, "×")
            elif kind == "note":
                p.setPen(Qt.NoPen); p.setBrush(QColor(C["note_bg"])); p.drawRoundedRect(row, 5, 5)
                p.setFont(f); p.setPen(QColor(C["note_text"]))
                side = Qt.AlignRight if is_rtl(t["notes"]) else Qt.AlignLeft
                p.drawText(row.adjusted(6, 5, -6, -5),
                           Qt.TextWordWrap | Qt.AlignAbsolute | side | Qt.AlignTop, t["notes"])
            else:
                p.setFont(f); p.setPen(ink)
                self.text(p, row.adjusted(4, 0, -4, 0),
                          "＋ مهمة فرعية" if kind == "add" else "✎ الموعد والملاحظات",
                          Qt.AlignRight if kind == "add" else Qt.AlignLeft)
        p.restore()

    def hit(self, t, r, pos):
        """يحدد العنصر المضغوط داخل الصف."""
        pos = QPoint(int((pos.x() - r.left()) / self.win.k), int((pos.y() - r.top()) / self.win.k))
        r = self.logical(r)
        if self.check_rect(r).adjusted(-6, -6, 6, 6).contains(pos):
            return "done", None
        if self.expand_rect(r).adjusted(-5, -5, 5, 4).contains(pos):
            return "expand", None
        s = self.stars_rect(r)
        if s.contains(pos):
            return "stars", min(5, (pos.x() - s.left()) // 15 + 1)
        for kind, row, sub in self.details(t, r)[0]:
            if kind == "sub":
                if self.delete_rect(row).contains(pos):
                    return "sub_delete", sub["id"]
                if QRect(row.right() - 25, row.top(), 28, SUB_H).contains(pos):
                    return "sub_done", sub["id"]
                if row.contains(pos):
                    return "sub_text", sub["id"]
            elif row.contains(pos):
                return kind, None
        return None, None

    def editorEvent(self, ev, model, opt, index):
        if ev.type() in (QEvent.MouseButtonPress, QEvent.MouseButtonRelease,
                         QEvent.MouseButtonDblClick) and ev.button() == Qt.LeftButton:
            tid = index.data(Qt.UserRole)
            t = self.win.task_by_id(tid)
            if not t:
                return False
            kind, value = self.hit(t, opt.rect, ev.position().toPoint())
            actions = {
                "done": lambda: self.win.toggle_done(tid),
                "expand": lambda: self.win.toggle_expand(tid),
                "stars": lambda: self.win.set_stars(tid, value),
                "sub_done": lambda: self.win.toggle_sub(tid, value),
                "sub_delete": lambda: self.win.delete_sub(tid, value),
                "add": lambda: self.win.add_sub(tid),
                "edit": lambda: self.win.edit_details(tid),
            }
            if kind in actions:
                if ev.type() == QEvent.MouseButtonRelease:
                    QTimer.singleShot(0, actions[kind])
                return True
        return False


def is_rtl(text):
    return any("֐" <= ch <= "ࣿ" for ch in text)


class TaskList(QListWidget):
    def __init__(self, win):
        super().__init__()
        self.win = win

    def mouseDoubleClickEvent(self, e):
        pos = e.position().toPoint()
        it = self.itemAt(pos)
        if not it or e.button() != Qt.LeftButton:
            return
        tid = it.data(Qt.UserRole)
        t, r = self.win.task_by_id(tid), self.visualItemRect(it)
        kind, value = self.itemDelegate().hit(t, r, pos)
        if kind == "sub_text":
            QTimer.singleShot(0, lambda: self.win.edit_sub(tid, value))
        elif kind == "note":
            QTimer.singleShot(0, lambda: self.win.edit_details(tid))
        elif kind is None and pos.y() < r.top() + ROW_H * self.win.k:
            QTimer.singleShot(0, lambda: self.win.start(tid))

    def dropEvent(self, e):
        super().dropEvent(e)
        QTimer.singleShot(0, self.win.apply_order)


class TitleBar(QFrame):
    """السحب من الشريط العلوي. عند الإفلات يلتصق البرنامج بأقرب حافة."""
    def __init__(self, win):
        super().__init__()
        self.win, self.offset = win, None
        self.setObjectName("title"); self.setCursor(Qt.SizeAllCursor)

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.offset = e.globalPosition().toPoint() - self.win.pos()

    def mouseMoveEvent(self, e):
        if self.offset is not None:
            self.win.move(e.globalPosition().toPoint() - self.offset)

    def mouseReleaseEvent(self, e):
        if self.offset is not None:
            self.offset = None
            self.win.snap()


class EdgeHandle(QWidget):
    """السهم الصغير الذي يظهر على حافة الشاشة."""
    W, H = 22, 66

    def __init__(self, win):
        super().__init__(None, Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint
                         | Qt.WindowDoesNotAcceptFocus)
        self.win = win
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setFixedSize(self.W, self.H)
        self.setCursor(Qt.PointingHandCursor)

    def paintEvent(self, _):
        p = QPainter(self); p.setRenderHint(QPainter.Antialiasing)
        right = self.win.store.data["side"] == "right"
        p.setPen(QPen(QColor(self.win.accent), 1)); p.setBrush(QColor(self.win.C["panel"]))
        # نصف دائري من جهة الشاشة ومستقيم من جهة الحافة
        r = QRectF(0.5, 0.5, self.W * 2, self.H - 1) if right else \
            QRectF(-self.W - 0.5, 0.5, self.W * 2, self.H - 1)
        p.drawRoundedRect(r, 12, 12)
        p.setPen(QPen(QColor(self.win.accent), 3, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        cx, cy, d = self.W / 2, self.H / 2, (-4 if right else 4)
        p.drawPolyline(QPolygonF([QPointF(cx - d, cy - 8), QPointF(cx + d, cy),
                                  QPointF(cx - d, cy + 8)]))

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.win.reveal()


class Prompt(panels.Overlay):
    """مربع إدخال أو تأكيد يظهر داخل البرنامج نفسه، فلا يمكن أن يختفي خلفه."""
    def __init__(self, win, title, value=None, ok_text="حفظ", cancel_text="إلغاء",
                 focus_cancel=False):
        super().__init__(win)
        self.setObjectName("overlay")
        self.accepted = False
        self.loop = QEventLoop(self)

        outer = QVBoxLayout(self); outer.setContentsMargins(18, 18, 18, 18)
        card = QFrame(); card.setObjectName("card")
        v = QVBoxLayout(card); v.setContentsMargins(14, 14, 14, 14); v.setSpacing(12)
        label = QLabel(title); label.setWordWrap(True); label.setTextFormat(Qt.PlainText)
        label.setAlignment(Qt.AlignCenter); v.addWidget(label)
        self.edit = None
        if value is not None:
            self.edit = QLineEdit(value); self.edit.returnPressed.connect(lambda: self.finish(True))
            v.addWidget(self.edit)
        row = QHBoxLayout()
        self.ok_btn = QPushButton(ok_text); self.ok_btn.setObjectName("ok")
        self.ok_btn.setAutoDefault(True)
        self.ok_btn.clicked.connect(lambda *_: self.finish(True)); row.addWidget(self.ok_btn)
        cancel = QPushButton(cancel_text); cancel.setAutoDefault(True)
        self.cancel_btn, self.focus_cancel = cancel, focus_cancel
        cancel.clicked.connect(lambda *_: self.finish(False)); row.addWidget(cancel)
        v.addLayout(row)
        outer.addStretch(); outer.addWidget(card); outer.addStretch()


class TaskEditor(Prompt):
    """تفاصيل المهمة: العنوان والموعد والتكرار والملاحظات، داخل البرنامج نفسه."""
    def __init__(self, win, task):
        QFrame.__init__(self, win)
        self.setObjectName("overlay")
        self.accepted, self.loop, self.focus_cancel = False, QEventLoop(self), False
        outer = QVBoxLayout(self); outer.setContentsMargins(10, 10, 10, 10)
        card = QFrame(); card.setObjectName("card"); outer.addWidget(card)
        layout = QVBoxLayout(card); layout.setContentsMargins(6, 8, 6, 8)
        area = QScrollArea(); area.setWidgetResizable(True); area.setFrameShape(QFrame.NoFrame)
        area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff); layout.addWidget(area, 1)
        body = QWidget(); body.setObjectName("body"); area.setWidget(body)
        v = QVBoxLayout(body); v.setContentsMargins(6, 0, 6, 0); v.setSpacing(7)

        v.addWidget(QLabel("المهمة"))
        self.edit = QLineEdit(task["title"]); v.addWidget(self.edit)
        self.edit.returnPressed.connect(lambda: self.finish(True))

        self.has_due = win.button("⏰ تحديد موعد وتنبيه", lambda: None, name="toggle")
        self.has_due.setCheckable(True); v.addWidget(self.has_due)
        self.due_box = QWidget(); d = QVBoxLayout(self.due_box); d.setContentsMargins(0, 0, 0, 0)
        quick = QHBoxLayout()
        for label, days in (("اليوم", 0), ("غداً", 1), ("بعد أسبوع", 7)):
            quick.addWidget(win.button(label, lambda n=days: self.calendar.setSelectedDate(
                QDate.currentDate().addDays(n))))
        d.addLayout(quick)
        self.calendar = QCalendarWidget()
        self.calendar.setLocale(QLocale(QLocale.Arabic, QLocale.Egypt))
        self.calendar.setVerticalHeaderFormat(QCalendarWidget.NoVerticalHeader)
        self.calendar.setHorizontalHeaderFormat(QCalendarWidget.SingleLetterDayNames)
        self.calendar.setFirstDayOfWeek(Qt.Saturday)
        self.calendar.setFixedHeight(round(190 * win.k)); d.addWidget(self.calendar)
        row = QHBoxLayout(); row.addWidget(QLabel("الساعة (24)"))
        # خانة نصية بقالب 00:00 (أبسط وأوضح من QTimeEdit داخل الواجهة العربية)
        self.time = QLineEdit(); self.time.setLayoutDirection(Qt.LeftToRight)
        self.time.setInputMask("99:99;_"); self.time.setAlignment(Qt.AlignCenter)
        self.time.returnPressed.connect(lambda: self.finish(True))
        row.addWidget(self.time, 1)
        for label, minutes in (("−15 د", -15), ("+15 د", 15)):
            row.addWidget(win.button(label, lambda n=minutes: self.set_time(
                self.get_time().addSecs(n * 60)), "", "chip"))
        d.addLayout(row); v.addWidget(self.due_box)

        due = schedule.parse(task["due"])
        if due:
            self.calendar.setSelectedDate(QDate(due.year, due.month, due.day))
            self.set_time(QTime(due.hour, due.minute))
        else:   # الاقتراح الافتراضي: بعد ساعة تقريباً
            soon = (datetime.now() + timedelta(hours=1)).replace(minute=0)
            self.calendar.setSelectedDate(QDate(soon.year, soon.month, soon.day))
            self.set_time(QTime(soon.hour, 0))
        self.has_due.toggled.connect(self.due_box.setVisible)
        self.has_due.setChecked(bool(due)); self.due_box.setVisible(bool(due))

        v.addWidget(QLabel("التكرار"))
        reps = QHBoxLayout(); self.repeat = QButtonGroup(self); self.keys = list(schedule.REPEATS)
        for i, key in enumerate(self.keys):
            b = win.button(schedule.REPEATS[key], lambda: None, name="toggle")
            b.setCheckable(True); b.setChecked(task["repeat"] == key)
            self.repeat.addButton(b, i); reps.addWidget(b)
        v.addLayout(reps)

        v.addWidget(QLabel("ملاحظات"))
        self.notes = QPlainTextEdit(task["notes"]); self.notes.setTabChangesFocus(True)
        self.notes.setMinimumHeight(90); v.addWidget(self.notes, 1)

        buttons = QHBoxLayout()
        self.ok_btn = win.button("حفظ", lambda: self.finish(True), "Ctrl+Enter", "ok")
        self.cancel_btn = win.button("إلغاء", lambda: self.finish(False), "Esc")
        buttons.addWidget(self.ok_btn); buttons.addWidget(self.cancel_btn)
        layout.addLayout(buttons)
        for key in ("Ctrl+Return", "Ctrl+Enter"):
            sc = QShortcut(QKeySequence(key), self, activated=lambda: self.finish(True))
            sc.setContext(Qt.WidgetWithChildrenShortcut)

    def set_time(self, value):
        self.time.setText(value.toString("HH:mm"))

    def get_time(self):
        """يقبل ما كتبه المستخدم ويصحح القيم خارج المدى."""
        hours, _, minutes = self.time.text().partition(":")
        hours, minutes = hours.replace("_", "").strip(), minutes.replace("_", "").strip()
        return QTime(min(int(hours or 0), 23), min(int(minutes or 0), 59))

    def values(self):
        due = None
        if self.has_due.isChecked():
            d, t = self.calendar.selectedDate(), self.get_time()
            due = schedule.stamp(datetime(d.year(), d.month(), d.day(), t.hour(), t.minute()))
        return {"title": self.edit.text().strip(), "due": due,
                "repeat": self.keys[self.repeat.checkedId()],
                "notes": self.notes.toPlainText().strip()}


class MainWindow(QWidget):
    def __init__(self):
        super().__init__(None, Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.store = Store()
        self.active_id, self.running, self.last_tick = None, False, 0.0
        self.unsaved_seconds, self.docked, self.prompt = 0, False, None
        self.anim = None
        self.edge_since = None
        self.undo_stack = []                     # (الرسالة، دالة التراجع)
        self.late_ids, self.reminder_ids, self.today = set(), [], date.today()
        self.away, self.run_started, self.locked_since = None, 0.0, None
        self.hotkey = winsys.HotKey(self.toggle_visibility)
        self.setObjectName("root")
        self.setAttribute(Qt.WA_StyledBackground)
        self.setLayoutDirection(Qt.RightToLeft)
        self.setWindowTitle("مهامي")
        self.setMinimumHeight(480)
        self.pomo = schedule.Pomodoro()
        self.look()
        self.handle = EdgeHandle(self)
        self.build_ui()
        self.mini = panels.MiniBar(self)
        self.build_tray()
        self.setFixedWidth(self.window_width())
        self.apply_theme()
        self.load_tabs()
        self.place_initial()

        self.tick_timer = QTimer(self, timeout=self.tick); self.tick_timer.start(250)
        self.edge_timer = QTimer(self, timeout=self.watch_edge); self.edge_timer.start(80)
        QApplication.instance().aboutToQuit.connect(self.store.save)
        QApplication.instance().installNativeEventFilter(self.hotkey)
        QApplication.instance().aboutToQuit.connect(self.hotkey.unregister)
        self.due_timer = QTimer(self, timeout=self.check_schedule); self.due_timer.start(5000)
        QTimer.singleShot(1200, self.check_schedule)
        self.tray.messageClicked.connect(self.show_reminded)
        if winsys.IS_WINDOWS and not self.hotkey.register():
            self.tray.showMessage("مهامي", "الاختصار Ctrl+Alt+T مستخدم في برنامج آخر")

    # ---------- الواجهة ----------
    def button(self, text, slot, tip="", name=None):
        b = QPushButton(text); b.clicked.connect(lambda *_: slot())
        b.setToolTip(tip); b.setCursor(Qt.PointingHandCursor); b.setFocusPolicy(Qt.NoFocus)
        if name:
            b.setObjectName(name)
        return b

    def build_ui(self):
        root = QVBoxLayout(self); root.setContentsMargins(8, 6, 8, 4); root.setSpacing(7)

        bar = TitleBar(self); h = QHBoxLayout(bar); h.setContentsMargins(6, 2, 2, 2)
        name = QLabel("مهامي"); name.setObjectName("brand"); h.addWidget(name); h.addStretch()
        self.pin_btn = self.button("📌", self.toggle_pin, "تثبيت: لا يختفي عند الضغط خارجه", "tool")
        self.pin_btn.setCheckable(True); self.pin_btn.setChecked(self.store.data["pinned"])
        h.addWidget(self.pin_btn)
        h.addWidget(self.button("▭", self.enter_mini, "الشريط المصغر (Ctrl+M)", "tool"))
        h.addWidget(self.button("☰", self.show_menu, "الإعدادات", "tool"))
        h.addWidget(self.button("—", self.dock, "إخفاء على الحافة (Esc)", "tool"))
        root.addWidget(bar)

        screen = QFrame(); screen.setObjectName("display")
        v = QVBoxLayout(screen); v.setContentsMargins(10, 8, 10, 8); v.setSpacing(4)
        self.now_label = QLabel(); self.now_label.setObjectName("now")
        self.now_label.setAlignment(Qt.AlignCenter); v.addWidget(self.now_label)
        self.time_label = QLabel("00:00"); self.time_label.setObjectName("lcd")
        self.time_label.setAlignment(Qt.AlignCenter)
        self.time_label.setLayoutDirection(Qt.LeftToRight); v.addWidget(self.time_label)
        self.pomo_label = QLabel(); self.pomo_label.setObjectName("small")
        self.pomo_label.setAlignment(Qt.AlignCenter); self.pomo_label.setWordWrap(True)
        self.pomo_label.hide(); v.addWidget(self.pomo_label)
        self.bars = Bars(); self.bars.setToolTip("المهام المنجزة في آخر 14 يوماً")
        v.addWidget(self.bars)
        self.today_label = QLabel(); self.today_label.setObjectName("small")
        self.today_label.setAlignment(Qt.AlignCenter); v.addWidget(self.today_label)
        root.addWidget(screen)

        ctr = QHBoxLayout(); ctr.setSpacing(12); ctr.addStretch()
        ctr.addWidget(self.button("↑", lambda: self.step(-1), "المهمة السابقة", "round"))
        self.play_btn = self.button("▶", self.play_pause, "تشغيل / إيقاف مؤقت", "play")
        ctr.addWidget(self.play_btn)
        ctr.addWidget(self.button("✔", self.finish_active, "تم! انتقل للتالية", "round"))
        ctr.addWidget(self.button("↓", lambda: self.step(1), "المهمة التالية", "round"))
        ctr.addStretch(); root.addLayout(ctr)

        self.progress = QProgressBar(); self.progress.setTextVisible(False)
        self.progress.setFixedHeight(8); root.addWidget(self.progress)

        tabs_row = QHBoxLayout()
        self.tabs = QTabBar(); self.tabs.setExpanding(False); self.tabs.setDrawBase(False)
        self.tabs.setUsesScrollButtons(True); self.tabs.setElideMode(Qt.ElideRight)
        self.tabs.currentChanged.connect(self.change_tab)
        self.tabs.tabBarDoubleClicked.connect(lambda i: self.rename_list() if i >= 0 else None)
        tabs_row.addWidget(self.tabs, 1)
        tabs_row.addWidget(self.button("+", self.add_list, "قائمة جديدة", "tool"))
        root.addLayout(tabs_row)

        self.count_label = QLabel(); self.count_label.setObjectName("small")
        root.addWidget(self.count_label)

        view_row = QHBoxLayout()
        self.sort_btn = self.button("", self.show_view_menu, "الترتيب والتصفية", "chip")
        view_row.addWidget(self.sort_btn, 1)
        self.hide_btn = self.button("إخفاء المنجز", self.toggle_hide_done, "", "chip")
        self.hide_btn.setCheckable(True); self.hide_btn.setChecked(self.store.data["hide_done"])
        view_row.addWidget(self.hide_btn)
        root.addLayout(view_row)

        self.reminder = QFrame(); self.reminder.setObjectName("reminder")
        rh = QHBoxLayout(self.reminder); rh.setContentsMargins(10, 5, 6, 5)
        self.reminder_label = QLabel(); self.reminder_label.setTextFormat(Qt.PlainText)
        self.reminder_label.setWordWrap(True); rh.addWidget(self.reminder_label, 1)
        rh.addWidget(self.button("عرض", self.show_reminded, "", "chip"))
        rh.addWidget(self.button("×", self.close_reminder, "إغلاق التنبيه", "tool"))
        self.reminder.hide(); root.addWidget(self.reminder)

        self.list = TaskList(self)
        self.list.setItemDelegate(TaskDelegate(self))
        self.list.setMouseTracking(True)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.list.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.list.setDefaultDropAction(Qt.MoveAction)
        self.list.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.list.setContextMenuPolicy(Qt.CustomContextMenu)
        self.list.customContextMenuRequested.connect(self.task_menu)
        root.addWidget(self.list, 1)

        self.toast = QFrame(); self.toast.setObjectName("toast")
        th = QHBoxLayout(self.toast); th.setContentsMargins(10, 5, 6, 5)
        self.toast_label = QLabel(); self.toast_label.setTextFormat(Qt.PlainText)
        th.addWidget(self.toast_label, 1)
        th.addWidget(self.button("تراجع", self.undo_delete, "Ctrl+Z", "undo"))
        self.toast.hide(); root.addWidget(self.toast)
        self.toast_timer = QTimer(self, timeout=self.expire_undo)
        self.toast_timer.setSingleShot(True)

        add = QHBoxLayout()
        self.entry = QLineEdit(); self.entry.setPlaceholderText("اكتب مهمة ثم اضغط Enter")
        self.entry.returnPressed.connect(self.add_task); add.addWidget(self.entry, 1)
        add.addWidget(self.button("+", self.add_task, "إضافة", "add"))
        root.addLayout(add)

        bottom = QHBoxLayout()
        self.search = QLineEdit(); self.search.setPlaceholderText("بحث سريع…")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(lambda *_: self.refresh()); bottom.addWidget(self.search, 1)
        bottom.addWidget(QSizeGrip(self), 0, Qt.AlignBottom)
        root.addLayout(bottom)

        QShortcut(QKeySequence.Undo, self, activated=self.undo_delete)
        QShortcut(QKeySequence(Qt.Key_F1), self, activated=self.show_help)
        QShortcut(QKeySequence("Ctrl+M"), self, activated=self.enter_mini)

        for key, widget, slot in ((QKeySequence.Delete, self.list, self.delete_selected),
                                  (QKeySequence(Qt.Key_F2), self.list, self.edit_selected),
                                  (QKeySequence(Qt.Key_Space), self.list, self.toggle_selected),
                                  (QKeySequence(Qt.Key_F4), self.list, self.edit_details),
                                  (QKeySequence(Qt.Key_Escape), self, self.escape)):
            sc = QShortcut(key, widget, activated=slot)
            sc.setContext(Qt.WidgetShortcut if widget is self.list else Qt.WindowShortcut)

    def look(self):
        """يقرأ إعدادات المظهر الحالية."""
        data = self.store.data
        self.accent = appearance.ACCENTS.get(data["theme"], "#ff9420")
        self.C = appearance.PALETTES.get(data["mode"], appearance.PALETTES["dark"])
        self.k = appearance.FONTS.get(data["font"], appearance.FONTS["normal"])[1]
        self.ink = QColor(self.accent).darker(165).name() if data["mode"] == "light" else self.accent

    def window_width(self):
        low, high = appearance.WIDTH_RANGE
        needed = round(low * getattr(self, "k", 1.0))     # الخط الكبير يحتاج نافذة أعرض
        return max(low, needed, min(high, self.store.data["width"]))

    def opacity(self):
        low, high = appearance.OPACITY_RANGE
        return max(low, min(high, self.store.data["opacity"])) / 100

    def apply_theme(self):
        self.look()
        a, ink, C, ON = self.accent, self.ink, self.C, appearance.ON_ACCENT
        fs = lambda n: round(n * self.k)
        style = f"""
        * {{ font-family: "Segoe UI", "Tahoma", sans-serif; font-size: {fs(13)}px; color: {C["text"]}; }}
        #root {{ background: {C["bg"]}; border: 1px solid {C["border2"]}; }}
        #title {{ background: {C["panel"]}; border-radius: 5px; }}
        #brand {{ font-size: {fs(15)}px; font-weight: bold; color: {ink}; }}
        #display {{ background: {C["inset"]}; border: 1px solid {C["border"]}; border-radius: 8px; }}
        #now {{ color: {C["text2"]}; }}
        #lcd {{ font-family: Consolas, "DejaVu Sans Mono", monospace; font-size: {fs(34)}px; color: {ink}; }}
        #small {{ font-size: {fs(11)}px; color: {C["muted"]}; }}
        QPushButton {{ background: {C["button"]}; border: 1px solid {C["border2"]}; border-radius: 5px; padding: 4px 12px; }}
        QPushButton:hover {{ border-color: {a}; }}
        QPushButton#tool {{ min-width: 26px; max-width: 26px; padding: 2px 0; }}
        QPushButton#tool:checked {{ background: {a}; }}
        QPushButton#round {{ min-width: {fs(36)}px; max-width: {fs(36)}px; min-height: {fs(36)}px; max-height: {fs(36)}px;
            padding: 0; border-radius: {fs(36) // 2}px; font-size: {fs(16)}px; }}
        QPushButton#play {{ min-width: {fs(48)}px; max-width: {fs(48)}px; min-height: {fs(48)}px; max-height: {fs(48)}px;
            padding: 0; border-radius: {fs(48) // 2}px; font-size: {fs(19)}px; background: {a}; color: {ON}; }}
        QPushButton#add {{ background: {a}; color: {ON}; font-size: {fs(18)}px; font-weight: bold; padding: 1px 12px; }}
        QLineEdit {{ background: {C["inset"]}; border: 1px solid {C["border"]}; border-radius: 5px; padding: 6px; }}
        QLineEdit:focus {{ border-color: {a}; }}
        QListWidget {{ background: {C["surface"]}; border: 1px solid {C["border"]}; border-radius: 5px; outline: 0; }}
        QProgressBar {{ background: {C["inset"]}; border: 0; border-radius: 4px; }}
        QProgressBar::chunk {{ background: {a}; border-radius: 4px; }}
        QTabBar::tab {{ background: {C["tab"]}; border-radius: 5px; padding: 5px 14px; margin-left: 4px; }}
        QTabBar::tab:selected {{ background: {a}; color: {ON}; font-weight: bold; }}
        QScrollBar:vertical {{ background: transparent; width: 7px; }}
        QScrollBar::handle:vertical {{ background: {C["dim"]}; border-radius: 3px; min-height: 30px; }}
        QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; }}
        QMenu {{ background: {C["panel"]}; }}
        #overlay {{ background: {C["overlay"]}; }}
        #card {{ background: {C["panel"]}; border: 1px solid {a}; border-radius: 8px; }}
        QPushButton#ok {{ background: {a}; color: {ON}; font-weight: bold; }}
        #toast {{ background: {C["panel"]}; border: 1px solid {a}; border-radius: 5px; }}
        QPushButton#undo {{ color: {ink}; font-weight: bold; padding: 2px 10px; }}
        QPushButton#chip {{ font-size: {fs(11)}px; padding: 3px 8px; }}
        QPushButton#chip:checked, QPushButton#toggle:checked {{ background: {a}; color: {ON}; font-weight: bold; }}
        QPushButton#toggle {{ padding: 4px 6px; }}
        #reminder {{ background: {C["late_bg"]}; border: 1px solid {C["late"]}; border-radius: 5px; }}
        QScrollArea, #body {{ background: transparent; }}
        QPlainTextEdit {{ background: {C["inset"]}; border: 1px solid {C["border"]}; border-radius: 5px; padding: 4px; }}
        QPlainTextEdit:focus {{ border-color: {a}; }}
        QCalendarWidget QWidget {{ background: {C["surface"]}; alternate-background-color: {C["panel"]}; font-size: {fs(12)}px; }}
        QCalendarWidget QAbstractItemView {{ selection-background-color: {a}; selection-color: {ON}; }}
        QCalendarWidget QToolButton {{ padding: 3px 6px; }}
        QPushButton:focus {{ border: 2px solid {C["focus"]}; }}
        QMenu {{ border: 1px solid {C["border2"]}; }}
        QMenu::item {{ padding: 6px 22px; }}
        QMenu::item:selected {{ background: {a}; color: {ON}; }}
        QToolTip {{ background: {C["panel"]}; border: 1px solid {a}; }}
            QCheckBox, QLabel {{ background: transparent; }}
        #section {{ color: {ink}; font-weight: bold; font-size: {fs(14)}px; padding-top: 6px; }}
        #helprow {{ background: {C["inset"]}; border: 1px solid {C["border"]}; border-radius: 5px; padding: 5px 7px; }}
        #author {{ font-weight: bold; padding-top: 8px; }}
        #mini {{ background: {C["bg"]}; border: 1px solid {a}; border-radius: 8px; }}
        #minitime {{ font-family: Consolas, "DejaVu Sans Mono", monospace; font-size: {fs(17)}px; color: {ink}; }}
        QSlider {{ min-height: 24px; background: transparent; }}
        QSlider::groove:horizontal {{ height: 6px; background: {C["seg_off"]}; border-radius: 3px; }}
        QSlider::handle:horizontal {{ width: 16px; margin: -6px 0; border-radius: 8px; background: {a}; }}
        """
        self.setStyleSheet(style)
        self.mini.setStyleSheet(style)
        self.mini.setFixedWidth(fs(340))
        self.mini.setWindowOpacity(self.opacity())
        self.bars.accent, self.bars.off_color = a, C["seg_off"]
        self.bars.update(); self.handle.update()
        self.tray.setIcon(app_icon(a))
        self.setWindowIcon(app_icon(a))

    def apply_appearance(self):
        self.apply_theme()
        self.setFixedWidth(self.window_width())
        if self.isVisible() and not self.docked:
            if self.anim:
                self.anim.stop()
            self.move(self.home_pos())
            self.setWindowOpacity(self.opacity())
        self.refresh()

    # ---------- البيانات ----------
    def current_list(self):
        return self.store.data["lists"][self.store.data["current"]]

    def tasks(self):
        return self.current_list()["tasks"]

    def task_by_id(self, tid):
        for lst in self.store.data["lists"]:
            for t in lst["tasks"]:
                if t["id"] == tid:
                    return t
        return None

    def load_tabs(self):
        cur = min(max(self.store.data["current"], 0), len(self.store.data["lists"]) - 1)
        self.tabs.blockSignals(True)
        while self.tabs.count():
            self.tabs.removeTab(0)
        for lst in self.store.data["lists"]:
            self.tabs.addTab(lst["name"])
        self.tabs.setCurrentIndex(cur)
        self.tabs.blockSignals(False)
        self.store.data["current"] = cur
        self.refresh()

    def change_tab(self, i):
        if i >= 0:
            self.store.data["current"] = i
            self.store.save(); self.refresh()

    def selected_id(self):
        items = self.list.selectedItems()
        return items[0].data(Qt.UserRole) if items else None

    def passes_filter(self, t):
        data = self.store.data
        return not (data["hide_done"] and t["done"]) and t["stars"] >= data["min_stars"]

    def ordered_tasks(self):
        """المهام بترتيب العرض بعد التصفية. الترتيب اليدوي المحفوظ لا يتغير."""
        tasks = [t for t in self.tasks() if self.passes_filter(t)]
        mode = self.store.data["sort"]
        if mode == "stars":
            tasks.sort(key=lambda t: (t["done"], -t["stars"]))
        elif mode == "due":
            tasks.sort(key=lambda t: (t["done"], t["due"] is None, t["due"] or ""))
        return tasks

    def set_view(self, key, value):
        self.store.data[key] = value; self.store.save()
        self.hide_btn.setChecked(self.store.data["hide_done"])
        self.refresh()

    def toggle_hide_done(self):
        self.set_view("hide_done", self.hide_btn.isChecked())

    def fill_view_menu(self, m):
        for key, label in SORTS.items():
            act = m.addAction(label)
            act.setCheckable(True); act.setChecked(self.store.data["sort"] == key)
            act.triggered.connect(lambda *_, k=key: self.set_view("sort", k))
        m.addSeparator()
        for n in range(6):
            label = "كل المهام" if n == 0 else "5 نجوم فقط" if n == 5 \
                else f"من {n} نجوم فأكثر"
            act = m.addAction(label)
            act.setCheckable(True); act.setChecked(self.store.data["min_stars"] == n)
            act.triggered.connect(lambda *_, n=n: self.set_view("min_stars", n))

    def show_view_menu(self):
        m = QMenu(self); self.fill_view_menu(m); m.exec(QCursor.pos())

    def refresh(self, select=None):
        select = select or self.selected_id()
        query = self.search.text().strip().casefold()
        scroll = self.list.verticalScrollBar().value()
        self.list.clear()
        for t in self.ordered_tasks():
            words = [t["title"], t["notes"]] + [x["title"] for x in t["subs"]]
            if query in "\n".join(words).casefold():
                it = QListWidgetItem(); it.setData(Qt.UserRole, t["id"])
                it.setToolTip(t["title"] + ("\n\n" + t["notes"] if t["notes"] else ""))
                self.list.addItem(it)
                if t["id"] == select:
                    self.list.setCurrentItem(it)
        # السحب متاح في الترتيب اليدوي فقط، ومتوقف أثناء البحث
        manual = self.store.data["sort"] == "manual" and not query
        self.list.setDragDropMode(QAbstractItemView.InternalMove if manual
                                  else QAbstractItemView.NoDragDrop)
        label = "⇅ " + SORTS[self.store.data["sort"]]
        if self.store.data["min_stars"]:
            label += f"  ★{self.store.data['min_stars']}+"
        self.sort_btn.setText(label)
        self.list.doItemsLayout()
        self.list.verticalScrollBar().setValue(scroll)
        self.late_ids = self.overdue_ids()
        self.update_status()

    def update_status(self):
        tasks = self.tasks()
        done = sum(t["done"] for t in tasks)
        self.progress.setRange(0, max(len(tasks), 1)); self.progress.setValue(done)
        total = sum(t["spent"] for t in tasks)
        self.count_label.setText(f"أنجزت {done} من {len(tasks)}  •  وقت العمل ‎{clock(total)}")
        days = [(date.today() - timedelta(days=i)).isoformat() for i in range(13, -1, -1)]
        stamps = [d for l in self.store.data["lists"] for t in l["tasks"]
                  for d in t["log"] + ([t["done_at"]] if t["done"] else [])]
        self.bars.values = [stamps.count(d) for d in days]; self.bars.update()
        self.today_label.setText(f"إنجاز اليوم: {self.bars.values[-1]}")
        self.update_display()

    def update_count(self):
        tasks = self.tasks()
        done = sum(t["done"] for t in tasks)
        total = sum(t["spent"] for t in tasks)
        self.count_label.setText(f"أنجزت {done} من {len(tasks)}  •  وقت العمل \u200e{clock(total)}")

    def update_display(self):
        t = self.task_by_id(self.active_id)
        title = t["title"] if t else "اضغط ▶ أو انقر مرتين على مهمة"
        self.now_label.setText(self.now_label.fontMetrics().elidedText(title, Qt.ElideRight, self.width() - 45))
        spent = clock(t["spent"]) if t else "00:00"
        main, mini_title = spent, t["title"] if t else "لا توجد مهمة قيد العمل"
        data = self.store.data
        resting = data["pomodoro"] and self.pomo.phase == "break"
        if data["pomodoro"]:
            left = self.pomo.left(time.monotonic(), data["pomo_work"])
            main = clock(int(left + 0.999))
            if resting:
                info = "☕ وقت الراحة — اضغط ▶ لتخطيها"
                mini_title = "☕ وقت الراحة"
            else:
                number = self.pomo.count % data["pomo_every"] + 1
                info = f"🍅 الجلسة \u2066{number}/{data['pomo_every']}\u2069  •  وقت المهمة \u2066{spent}\u2069"
            self.pomo_label.setText(info)
        self.pomo_label.setVisible(data["pomodoro"])
        self.time_label.setText(main)
        green = "#1b7f4d" if data["mode"] == "light" else "#3ecf8e"
        self.time_label.setStyleSheet(f"color: {green};" if resting else "")
        self.play_btn.setText("❚❚" if self.running else "▶")
        if self.reminder_ids:
            waiting = self.task_by_id(self.reminder_ids[0])
            if waiting:
                mini_title = "⏰ حان موعد: " + waiting["title"]
        self.mini.show_content(mini_title, main, self.running)

    def commit(self, select=None):
        self.store.save(); self.refresh(select)

    def add_task(self):
        title = self.entry.text().strip()
        if not title:
            return
        t = new_task(title)
        self.tasks().append(t)
        self.store.data["min_stars"] = 0       # حتى لا تختفي المهمة الجديدة خلف التصفية
        self.entry.clear(); self.search.clear()
        self.commit(t["id"])
        if self.list.currentItem():
            self.list.scrollToItem(self.list.currentItem())

    def toggle_done(self, tid):
        t = self.task_by_id(tid)
        if not t:
            return
        self.accumulate()
        keys = ("done", "done_at", "reopen_on", "next_due")
        before = {k: t[k] for k in keys}
        t["done"] = not t["done"]
        t["done_at"] = date.today().isoformat() if t["done"] else None
        schedule.plan_next(t)
        if t["done"] and tid == self.active_id:
            self.running, self.active_id = False, None
        if tid in self.reminder_ids and t["done"]:
            self.reminder_ids.remove(tid); self.update_reminder()
        self.commit(tid)
        if t["done"] and self.store.data["hide_done"]:
            def restore():
                t.update(before); self.commit(t["id"])
            self.push_undo("تم إنجاز", t["title"], restore)

    # ---------- المهام الفرعية والتفاصيل ----------
    def toggle_expand(self, tid):
        t = self.task_by_id(tid)
        if t:
            t["expanded"] = not t["expanded"]
            self.commit(tid)
            if self.list.currentItem():
                self.list.scrollToItem(self.list.currentItem())

    def find_sub(self, t, sid):
        return next((x for x in t["subs"] if x["id"] == sid), None) if t else None

    def add_sub(self, tid=None):
        tid = tid or self.selected_id()
        if not self.task_by_id(tid):
            return
        title = self.ask_text("مهمة فرعية جديدة")
        t = self.task_by_id(tid)
        if title and t:
            t["subs"].append({"id": uuid.uuid4().hex, "title": title, "done": False})
            t["expanded"] = True
            self.commit(tid)

    def toggle_sub(self, tid, sid):
        sub = self.find_sub(self.task_by_id(tid), sid)
        if sub:
            sub["done"] = not sub["done"]; self.commit(tid)

    def edit_sub(self, tid, sid):
        sub = self.find_sub(self.task_by_id(tid), sid)
        if sub:
            title = self.ask_text("تعديل المهمة الفرعية", sub["title"])
            if title:
                sub["title"] = title; self.commit(tid)

    def delete_sub(self, tid, sid):
        t = self.task_by_id(tid)
        sub = self.find_sub(t, sid)
        if not sub:
            return
        index = t["subs"].index(sub)
        t["subs"].remove(sub); self.commit(tid)

        def restore():
            t["subs"].insert(index, sub); self.commit(tid)
        self.push_undo("تم حذف", sub["title"], restore)

    def show_panel(self, factory):
        """يعرض شاشة داخلية وينتظر إغلاقها. يعيدها أو None إذا كان غيرها مفتوحاً."""
        if self.prompt:
            return None
        was_mini = self.store.data["mini"]
        self.reveal()
        box = self.prompt = factory()
        try:
            box.run()
        finally:
            self.prompt = None
            if was_mini:
                self.enter_mini()
        return box

    def edit_details(self, tid=None):
        tid = tid or self.selected_id()
        t = self.task_by_id(tid)
        if t:
            box = self.show_panel(lambda: TaskEditor(self, t))
            if box and box.accepted:
                self.apply_details(tid, box.values())

    def show_help(self):
        box = self.show_panel(lambda: panels.HelpPanel(self))
        if box and box.follow_link:
            self.dock()

    def show_appearance(self):
        box = self.show_panel(lambda: panels.AppearancePanel(self))
        if box:
            if not box.accepted:
                box.revert()
            self.store.save()

    def show_pomodoro(self):
        box = self.show_panel(lambda: panels.PomodoroPanel(self))
        if box and box.accepted:
            self.apply_pomodoro(box.values())

    # ---------- الشريط المصغر ----------
    def enter_mini(self):
        if self.prompt:
            return
        self.store.data["mini"] = True; self.store.save()
        if self.anim:
            self.anim.stop()
        self.docked = False
        self.handle.hide(); self.hide()
        self.update_display()
        self.place_mini(); self.mini.show(); self.mini.raise_()

    def place_mini(self):
        self.mini.adjustSize()
        saved = self.store.data["mini_pos"]
        screen = QGuiApplication.screenAt(QPoint(*saved) + QPoint(20, 10)) if saved else None
        a = screen.availableGeometry() if screen else self.area()
        x, y = saved if screen else (a.center().x() - self.mini.width() // 2, a.top() + 8)
        self.mini.move(max(a.left(), min(x, a.right() - self.mini.width() + 1)),
                       max(a.top(), min(y, a.bottom() - self.mini.height() + 1)))

    def leave_mini(self):
        self.mini.hide()
        if self.store.data["mini"]:
            self.store.data["mini"] = False; self.store.save()

    def apply_details(self, tid, values):
        t = self.task_by_id(tid)
        if not t:
            return
        values["title"] = values["title"] or t["title"]
        due_changed = values["due"] != t["due"]
        plan_changed = due_changed or values["repeat"] != t["repeat"]
        t.update(values)
        if due_changed:
            # موعد اختاره المستخدم في الماضي: يظهر متأخراً بدون إشعار فوري
            past = t["due"] and schedule.parse(t["due"]) <= datetime.now()
            t["notified"] = t["due"] if past else None
            if tid in self.reminder_ids:
                self.reminder_ids.remove(tid); self.update_reminder()
        if plan_changed:
            schedule.plan_next(t)
        self.commit(tid)

    # ---------- التنبيهات والتكرار ----------
    def all_tasks(self):
        return [t for lst in self.store.data["lists"] for t in lst["tasks"]]

    def overdue_ids(self):
        return {t["id"] for t in self.tasks() if schedule.is_overdue(t)}

    def check_schedule(self):
        reopened = [schedule.reopen_if_time(t) for t in self.all_tasks()]
        due = [t for t in self.all_tasks() if schedule.needs_reminder(t)]
        for t in due:
            t["notified"] = t["due"]
            if t["id"] not in self.reminder_ids:
                self.reminder_ids.append(t["id"])
        if due:
            title = due[0]["title"] if len(due) == 1 else f"لديك {len(due)} مهام حان موعدها"
            self.notify("⏰ حان الموعد", title)
            self.update_reminder()
        changed = any(reopened) or bool(due) or self.today != date.today() \
            or self.late_ids != self.overdue_ids()
        # لا نعيد بناء القائمة أثناء السحب
        if any(reopened) or due:
            self.store.save()
        if changed and QApplication.mouseButtons() == Qt.NoButton:
            self.today = date.today()
            self.refresh()

    def update_reminder(self):
        waiting = [self.task_by_id(i) for i in self.reminder_ids]
        waiting = [t for t in waiting if t and not t["done"]]
        self.reminder_ids = [t["id"] for t in waiting]
        if waiting:
            title = waiting[0]["title"]
            title = title if len(title) <= 40 else title[:39] + "…"
            more = f" (+{len(waiting) - 1})" if len(waiting) > 1 else ""
            self.reminder_label.setText(f"⏰ حان موعد: {title}{more}")
        self.reminder.setVisible(bool(waiting))
        self.update_display()

    def close_reminder(self):
        self.reminder_ids.clear(); self.update_reminder()

    def show_reminded(self):
        self.reveal()
        if self.prompt or not self.reminder_ids:
            return
        tid = self.reminder_ids.pop(0)
        self.show_task(tid)
        self.update_reminder()

    def show_task(self, tid):
        for i, lst in enumerate(self.store.data["lists"]):
            t = next((t for t in lst["tasks"] if t["id"] == tid), None)
            if t:
                self.store.data["current"] = i
                if not self.passes_filter(t):
                    self.store.data["min_stars"] = 0
                    if t["done"]:
                        self.store.data["hide_done"] = False
                        self.hide_btn.setChecked(False)
                self.search.clear(); self.load_tabs(); self.refresh(tid)
                if self.list.currentItem():
                    self.list.scrollToItem(self.list.currentItem())
                return

    def set_stars(self, tid, n):
        t = self.task_by_id(tid)
        if t:
            t["stars"] = 0 if t["stars"] == n else n
            self.commit(tid)

    def apply_order(self):
        ids = [self.list.item(i).data(Qt.UserRole) for i in range(self.list.count())]
        by_id = {t["id"]: t for t in self.tasks()}
        visible = [t["id"] for t in self.tasks() if self.passes_filter(t)]
        if self.store.data["sort"] == "manual" and sorted(ids) == sorted(visible):
            # المهام المخفية تبقى في أماكنها، والظاهرة تأخذ الترتيب الجديد
            new_order = iter(ids)
            self.current_list()["tasks"] = [by_id[next(new_order)] if t["id"] in visible else t
                                            for t in self.tasks()]
            self.store.save()
        self.refresh()

    # ---------- التشغيل والمؤقت ----------
    def accumulate(self):
        now = time.monotonic()
        t = self.task_by_id(self.active_id)
        if self.running and t:
            elapsed = now - self.last_tick
            # فجوة طويلة تعني أن الجهاز كان في وضع السكون فلا نحسبها
            if elapsed < 60:
                t["spent"] += elapsed
                self.unsaved_seconds += elapsed
                if self.store.data["pomodoro"]:
                    self.pomo.add_work(elapsed)
        self.last_tick = now

    def tick(self):
        self.pomo_tick()
        if self.away:
            self.check_return()
        if not self.running:
            self.locked_since = None
            return
        if self.check_away():
            return
        self.accumulate()
        if self.store.data["pomodoro"] and self.pomo.phase == "work" \
                and self.pomo.worked >= self.store.data["pomo_work"] * 60:
            self.finish_work_session()
            return
        self.update_display()
        self.update_count()
        self.list.viewport().update()
        if self.unsaved_seconds >= 10:
            self.unsaved_seconds = 0
            self.store.save()

    def notify(self, title, text):
        self.tray.showMessage(title, text, app_icon(self.accent), 10000)
        QApplication.beep()

    def finish_work_session(self):
        data = self.store.data
        self.running = False
        minutes = self.pomo.finish_work(time.monotonic(), data["pomo_break"],
                                        data["pomo_long"], data["pomo_every"])
        self.notify("🍅 انتهت جلسة العمل", f"خذ راحة. المدة بالدقائق: {minutes}")
        self.commit()

    def pomo_tick(self):
        if not self.store.data["pomodoro"] or self.pomo.phase != "break":
            return
        if time.monotonic() >= self.pomo.break_end:
            self.pomo.end_break()
            # لا نبدأ العد تلقائياً: قد لا تكون عدت إلى الجهاز بعد
            self.notify("☕ انتهت الراحة", "اضغط ▶ لبدء جلسة جديدة")
        self.update_display()

    def apply_pomodoro(self, values):
        was_on = self.store.data["pomodoro"]
        self.accumulate()
        self.store.data.update(values)
        if values.get("pomodoro", was_on) != was_on:
            self.pomo.reset()
        self.store.save(); self.update_display()

    def reset_pomodoro(self):
        self.pomo.reset(); self.update_display()

    def check_away(self):
        """يوقف المؤقت عند ترك الجهاز، ويخصم المدة التي لم تلمسه فيها."""
        limit = self.store.data["idle_minutes"] * 60
        if not limit:
            return False
        now = time.monotonic()
        if winsys.screen_locked():
            self.locked_since = self.locked_since or now
        else:
            self.locked_since = None
        idle = winsys.idle_seconds()
        locked = self.locked_since is not None and now - self.locked_since >= LOCK_GRACE
        if idle < limit and not locked:
            return False
        self.accumulate()
        t = self.task_by_id(self.active_id)
        counted = max(0.0, min(idle, now - self.run_started, t["spent"])) if t else 0.0
        if t:
            t["spent"] -= counted
            self.pomo.refund(counted)
        self.running, self.locked_since = False, None
        self.away = {"task": self.active_id, "since": now - counted}
        self.commit()
        return True

    def check_return(self):
        if self.prompt or winsys.screen_locked() or winsys.idle_seconds() > 2:
            return
        away, self.away = self.away, None
        duration = time.monotonic() - away["since"]
        # لا نفتح نافذة الحوار من داخل المؤقت حتى لا يتوقف أثناء انتظار الرد
        QTimer.singleShot(0, lambda: self.ask_about_away(away["task"], duration))

    def ask_about_away(self, tid, duration):
        t = self.task_by_id(tid)
        if not t or t["done"] or self.prompt or self.running or tid != self.active_id:
            return
        minutes = max(1, round(duration / 60))
        count_it, _ = self.ask(
            f"أوقفنا المؤقت لأنك ابتعدت عن الجهاز.\nمدة الغياب بالدقائق: {minutes}\n"
            f"هل تحسبها على «{t['title']}»؟",
            ok_text="احسبها", cancel_text="لا تحسبها", focus_cancel=True)
        t = self.task_by_id(tid)
        if t and not t["done"]:
            if count_it:
                t["spent"] += duration
            self.start(tid)

    def start(self, tid):
        t = self.task_by_id(tid)
        if not t or t["done"]:
            return
        self.accumulate()
        self.away = None
        if self.pomo.phase == "break":       # بدء العمل يتخطى الراحة
            self.pomo.end_break()
        self.active_id, self.running, self.last_tick = tid, True, time.monotonic()
        self.run_started = self.last_tick
        self.commit(tid)

    def play_pause(self):
        if self.running:
            self.accumulate(); self.running = False; self.commit()
            return
        sel = self.task_by_id(self.selected_id())
        if sel and not sel["done"]:
            self.start(sel["id"])
        elif self.task_by_id(self.active_id):
            self.start(self.active_id)
        else:
            first = next((t for t in self.ordered_tasks() if not t["done"]), None)
            if first:
                self.start(first["id"])

    def neighbour(self, tid, direction):
        tasks = self.ordered_tasks()
        ids = [t["id"] for t in tasks]
        i = ids.index(tid) if tid in ids else (-1 if direction > 0 else len(ids))
        for k in range(1, len(ids) + 1):
            t = tasks[(i + direction * k) % len(ids)]
            if not t["done"] and t["id"] != tid:
                return t["id"]
        return None

    def step(self, direction):
        nxt = self.neighbour(self.active_id or self.selected_id(), direction)
        if nxt:
            was_running = self.running
            self.accumulate()
            self.active_id, self.running = nxt, was_running
            self.away, self.run_started = None, time.monotonic()
            self.refresh(nxt)

    def finish_active(self):
        tid = self.active_id or self.selected_id()
        t = self.task_by_id(tid)
        if not t or t["done"]:
            return
        was_running = self.running and tid == self.active_id
        nxt = self.neighbour(tid, 1)
        self.toggle_done(tid)
        if was_running and nxt:
            self.start(nxt)

    # ---------- القوائم المنبثقة ----------
    def ask(self, title, value=None, ok_text="حفظ", **options):
        """يعيد (وافق المستخدم؟، النص). البرنامج لا يختفي ما دام المربع مفتوحاً."""
        if self.prompt:
            return False, ""
        was_mini = self.store.data["mini"]
        self.reveal()
        self.prompt = Prompt(self, title, value, ok_text, **options)
        box = self.prompt
        try:
            ok = box.run()
            return ok, box.edit.text().strip() if box.edit else ""
        finally:
            self.prompt = None
            if was_mini:
                self.enter_mini()

    def ask_text(self, title, value=""):
        ok, text = self.ask(title, value)
        return text if ok else ""

    def confirm(self, text):
        return self.ask(text, ok_text="نعم")[0]

    def escape(self):
        if self.prompt:
            self.prompt.finish(False)
        else:
            self.dock()

    def add_list(self):
        name = self.ask_text("اسم القائمة الجديدة")
        if name:
            self.store.data["lists"].append({"name": name, "tasks": []})
            self.store.data["current"] = len(self.store.data["lists"]) - 1
            self.store.save(); self.load_tabs()

    def rename_list(self):
        lst = self.current_list()
        name = self.ask_text("اسم القائمة", lst["name"])
        if name:
            lst["name"] = name
            self.store.save(); self.load_tabs()

    def delete_list(self):
        if len(self.store.data["lists"]) > 1 and self.confirm(
                f"حذف القائمة «{self.current_list()['name']}» بكل مهامها؟"):
            if any(t["id"] == self.active_id for t in self.tasks()):
                self.active_id, self.running = None, False
            del self.store.data["lists"][self.store.data["current"]]
            self.store.save(); self.load_tabs()

    def clear_done(self):
        removable = lambda t: t["done"] and not t["repeat"]     # المتكررة ستعود لاحقاً
        if any(map(removable, self.tasks())) and self.confirm(
                "حذف المهام المنجزة من هذه القائمة؟ (المتكررة لا تُحذف)"):
            lst = self.current_list()
            lst["tasks"] = [t for t in lst["tasks"] if not removable(t)]
            self.commit()

    def edit_selected(self):
        t = self.task_by_id(self.selected_id())
        if t:
            title = self.ask_text("تعديل المهمة", t["title"])
            if title:
                t["title"] = title; self.commit(t["id"])

    def toggle_selected(self):
        if self.selected_id():
            self.toggle_done(self.selected_id())

    def delete_selected(self):
        t = self.task_by_id(self.selected_id())
        if not t or self.prompt:
            return
        self.accumulate()
        was_active = t["id"] == self.active_id
        if was_active:
            self.active_id, self.running = None, False
        lst = self.current_list()
        index = lst["tasks"].index(t)
        row = self.list.currentRow()
        del lst["tasks"][index]
        self.commit()
        if self.list.count():      # تحديد المهمة المجاورة لمتابعة العمل بلوحة المفاتيح
            self.list.setCurrentRow(min(max(row, 0), self.list.count() - 1))
        self.push_undo("تم حذف", t["title"], lambda: self.restore_task(lst, index, t, was_active))

    def push_undo(self, verb, title, restore):
        self.undo_stack.append((verb, title, restore))
        self.show_toast()

    def show_toast(self):
        verb, title, _ = self.undo_stack[-1]
        short = title if len(title) <= 22 else title[:21] + "…"
        self.toast_label.setText(f"{verb} «{short}»")
        self.toast.show()
        self.toast_timer.start(UNDO_MS)

    def expire_undo(self):
        self.undo_stack.clear(); self.toast_timer.stop(); self.toast.hide()

    def undo_delete(self):
        if not self.undo_stack or self.prompt:
            return
        self.undo_stack.pop()[2]()
        if self.undo_stack:
            self.show_toast()
        else:
            self.expire_undo()

    def restore_task(self, lst, index, t, was_active):
        lists = self.store.data["lists"]
        pos = next((i for i, item in enumerate(lists) if item is lst), None)
        if pos is None:                  # حُذفت القائمة نفسها: نعيدها للقائمة الحالية
            pos = self.store.data["current"]
        lists[pos]["tasks"].insert(index, t)
        self.store.data["current"] = pos
        if was_active and self.active_id is None:
            self.active_id = t["id"]
        self.search.clear(); self.store.save(); self.load_tabs(); self.refresh(t["id"])

    def move_to(self, tid, index):
        t = self.task_by_id(tid)
        if t:
            self.tasks().remove(t)
            self.store.data["lists"][index]["tasks"].append(t)
            self.commit()

    def task_menu(self, pos):
        it = self.list.itemAt(pos)
        if not it:
            return
        self.list.setCurrentItem(it)
        tid = it.data(Qt.UserRole)
        m = QMenu(self)
        m.addAction("▶ ابدأ العمل عليها", lambda: self.start(tid))
        actions = {m.addAction("تعديل الاسم (F2)"): self.edit_selected,
                   m.addAction("الموعد والتكرار والملاحظات (F4)"): self.edit_details,
                   m.addAction("إضافة مهمة فرعية"): self.add_sub}
        others = [(i, l) for i, l in enumerate(self.store.data["lists"])
                  if i != self.store.data["current"]]
        if others:
            sub = m.addMenu("نقل إلى")
            for i, lst in others:
                sub.addAction(lst["name"], lambda i=i: self.move_to(tid, i))
        actions[m.addAction("حذف (Delete)")] = self.delete_selected
        chosen = m.exec(self.list.viewport().mapToGlobal(pos))
        if chosen in actions:
            actions[chosen]()

    def fill_settings(self, m):
        m.addAction("المظهر…", self.show_appearance)
        m.addAction("الشريط المصغر\tCtrl+M", self.enter_mini)
        pomo = m.addMenu("🍅 بومودورو")
        on = pomo.addAction("تفعيل")
        on.setCheckable(True); on.setChecked(self.store.data["pomodoro"])
        on.triggered.connect(lambda value: self.apply_pomodoro({"pomodoro": value}))
        pomo.addAction("المدد…", self.show_pomodoro)
        pomo.addAction("إعادة ضبط الجلسة", self.reset_pomodoro).setEnabled(
            self.store.data["pomodoro"])
        m.addSeparator()
        other = "left" if self.store.data["side"] == "right" else "right"
        m.addAction("انقله إلى اليسار" if other == "left" else "انقله إلى اليمين",
                    lambda: self.set_side(other))
        idle = m.addMenu("إيقاف المؤقت عند الابتعاد")
        for n in IDLE_CHOICES:
            act = idle.addAction(f"بعد {n} دقيقة" if n else "لا توقفه")
            act.setCheckable(True); act.setChecked(self.store.data["idle_minutes"] == n)
            act.triggered.connect(lambda *_, n=n: self.set_option("idle_minutes", n))
        quiet = m.addAction("إخفاء السهم والشريط المصغر في ملء الشاشة")
        quiet.setCheckable(True); quiet.setChecked(self.store.data["quiet_fullscreen"])
        quiet.triggered.connect(lambda on: self.set_option("quiet_fullscreen", on))
        if sys.platform == "win32":
            auto = m.addAction("التشغيل مع بدء ويندوز")
            auto.setCheckable(True); auto.setChecked(autostart_enabled())
            auto.triggered.connect(set_autostart)
        m.addSeparator()
        m.addAction("❓ مساعدة\tF1", self.show_help)
        m.addAction("خروج نهائي", QApplication.instance().quit)
        m.addSeparator()
        m.addAction(panels.AUTHOR, lambda: QDesktopServices.openUrl(QUrl(panels.GITHUB)))
        m.addAction("github.com/ahmedkhalaf0210",
                    lambda: QDesktopServices.openUrl(QUrl(panels.GITHUB)))

    def show_menu(self):
        m = QMenu(self)
        m.addAction("إعادة تسمية القائمة", self.rename_list)
        d = m.addAction("حذف القائمة", self.delete_list)
        d.setEnabled(len(self.store.data["lists"]) > 1)
        m.addAction("مسح المهام المنجزة", self.clear_done)
        m.addSeparator()
        self.fill_settings(m)
        m.exec(QCursor.pos())

    def set_option(self, key, value):
        self.store.data[key] = value; self.store.save()

    def toggle_pin(self):
        self.store.data["pinned"] = self.pin_btn.isChecked(); self.store.save()

    def build_tray(self):
        self.tray = QSystemTrayIcon(app_icon("#ff9420"), self)
        self.tray.setToolTip("مهامي")
        self.tray_menu = QMenu()
        self.tray_menu.aboutToShow.connect(self.rebuild_tray_menu)
        self.rebuild_tray_menu()
        self.tray.setContextMenu(self.tray_menu)
        self.tray.activated.connect(
            lambda reason: self.reveal() if reason == QSystemTrayIcon.Trigger else None)
        self.tray.show()

    def rebuild_tray_menu(self):
        self.tray_menu.clear()
        self.tray_menu.addAction("إظهار البرنامج\tCtrl+Alt+T", self.reveal)
        self.tray_menu.addSeparator()
        if hasattr(self, "accent"):
            self.fill_settings(self.tray_menu)

    # ---------- المكان والإخفاء والإظهار ----------
    def area(self):
        name = self.store.data.get("screen")
        screen = next((s for s in QGuiApplication.screens() if s.name() == name),
                      QGuiApplication.primaryScreen())
        return screen.availableGeometry()

    def home_pos(self):
        a = self.area()
        x = a.right() - self.width() + 1 if self.store.data["side"] == "right" else a.left()
        y = self.store.data["y"]
        if y is None:
            y = a.top() + (a.height() - self.height()) // 2
        return QPoint(x, max(a.top(), min(y, a.bottom() - self.height() + 1)))

    def place_initial(self):
        self.resize(self.window_width(), min(self.store.data["height"], self.area().height()))
        self.move(self.home_pos())

    def snap(self):
        center = self.frameGeometry().center()
        screen = QGuiApplication.screenAt(center) or QGuiApplication.screenAt(QCursor.pos()) \
            or QGuiApplication.primaryScreen()
        self.store.data["screen"] = screen.name()
        self.store.data["side"] = "right" if center.x() >= screen.availableGeometry().center().x() else "left"
        self.store.data["y"] = self.y()
        self.store.save()
        self.animate(self.home_pos(), self.opacity())

    def set_side(self, side):
        self.store.data["side"] = side; self.store.save()
        self.handle.hide(); self.reveal()
        self.animate(self.home_pos(), self.opacity())

    def off_pos(self):
        a, home = self.area(), self.home_pos()
        right = self.store.data["side"] == "right"
        target = QPoint(a.right() + 1 if right else a.left() - self.width(), home.y())
        # مع وجود شاشة ثانية بجانب الحافة نكتفي بانزلاق قصير حتى لا يظهر عليها
        probe = QRect(target, self.size())
        if any(s.geometry().intersects(probe) and not s.geometry().intersects(a)
               for s in QGuiApplication.screens()):
            target = QPoint(home.x() + (50 if right else -50), home.y())
        return target

    def animate(self, pos, opacity, done=None):
        if self.anim:
            self.anim.stop()
        self.anim = QParallelAnimationGroup(self)
        for prop, end in ((b"pos", pos), (b"windowOpacity", opacity)):
            a = QPropertyAnimation(self, prop)
            a.setDuration(220); a.setEndValue(end); a.setEasingCurve(QEasingCurve.OutCubic)
            self.anim.addAnimation(a)
        if done:
            self.anim.finished.connect(done)
        self.anim.start()

    def dock(self):
        if self.docked or not self.isVisible():
            return
        self.docked = True
        self.animate(self.off_pos(), 0.0, self.hide)

    def reveal(self):
        self.leave_mini()
        self.handle.hide()
        if self.docked or not self.isVisible():
            self.docked = False
            self.setWindowOpacity(0.0)
            self.move(self.off_pos())
            self.show()
            self.animate(self.home_pos(), self.opacity())
        self.raise_()
        self.activateWindow()

    def toggle_visibility(self):
        if not self.docked and self.isVisible() and self.isActiveWindow():
            if self.prompt:
                self.prompt.finish(False)
            self.dock()
            return
        self.reveal()
        winsys.force_foreground(int(self.winId()))
        if self.prompt:
            (self.prompt.edit or self.prompt.cancel_btn).setFocus()
        else:
            self.entry.setFocus()

    def quiet_now(self):
        return self.store.data["quiet_fullscreen"] and winsys.fullscreen_active()

    def watch_edge(self):
        if self.store.data["mini"]:
            self.handle.hide()
            self.mini.setVisible(not self.quiet_now())
            return
        if not self.docked:
            self.edge_since = None
            self.handle.hide()
            return
        a, pos = self.area(), QCursor.pos()
        right = self.store.data["side"] == "right"
        if self.handle.isVisible():
            keep = self.handle.geometry().adjusted(-25, -25, 25, 25)
            if not keep.contains(pos) or self.quiet_now():
                self.handle.hide()
            return
        distance = a.right() - pos.x() if right else pos.x() - a.left()
        at_edge = (a.top() <= pos.y() <= a.bottom() and 0 <= distance <= 3
                   # الضغط على الماوس يعني أنك تسحب شريط تمرير مثلاً
                   and QApplication.mouseButtons() == Qt.NoButton
                   and not winsys.mouse_down())
        if not at_edge:
            self.edge_since = None
            return
        now = time.monotonic()
        if self.edge_since is None:
            self.edge_since = now
        if now - self.edge_since >= HANDLE_DELAY and not self.quiet_now():
            x = a.right() - EdgeHandle.W + 1 if right else a.left()
            y = max(a.top(), min(pos.y() - EdgeHandle.H // 2, a.bottom() - EdgeHandle.H))
            self.handle.move(x, y)
            self.handle.show(); self.handle.raise_()

    def changeEvent(self, e):
        super().changeEvent(e)
        if e.type() == QEvent.ActivationChange and not self.isActiveWindow():
            QTimer.singleShot(150, self.hide_if_outside)

    def hide_if_outside(self):
        busy = (self.prompt is not None or QApplication.activePopupWidget() is not None
                or QApplication.activeModalWidget() is not None
                or QApplication.activeWindow() is not None
                or QApplication.mouseButtons() != Qt.NoButton)
        if not busy and not self.store.data["pinned"]:
            self.dock()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if getattr(self, "prompt", None):
            self.prompt.setGeometry(self.rect())
        if self.isVisible():
            self.store.data["height"] = self.height()

    def closeEvent(self, e):   # Alt+F4 يخفي البرنامج ولا يغلقه
        e.ignore(); self.dock()


# ---------- التشغيل مع ويندوز ----------
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"


def launch_command():
    if getattr(sys, "frozen", False):
        return f'"{sys.executable}"'
    exe = Path(sys.executable).with_name("pythonw.exe")
    return f'"{exe}" "{Path(__file__).resolve()}"'


def autostart_enabled():
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
            winreg.QueryValueEx(k, APP_NAME)
        return True
    except OSError:
        return False


def set_autostart(on):
    import winreg
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as k:
        if on:
            winreg.SetValueEx(k, APP_NAME, 0, winreg.REG_SZ, launch_command())
        else:
            try:
                winreg.DeleteValue(k, APP_NAME)
            except OSError:
                pass


def main():
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    app.setLayoutDirection(Qt.RightToLeft)
    # نسخة واحدة فقط: تشغيله مرة ثانية يُظهر النسخة المفتوحة
    key = f"{APP_NAME}-{os.environ.get('USERNAME', 'user')}"
    sock = QLocalSocket(); sock.connectToServer(key)
    if sock.waitForConnected(300):
        return 0
    QLocalServer.removeServer(key)
    server = QLocalServer(); server.listen(key)
    win = MainWindow()

    def wake():
        conn = server.nextPendingConnection()
        if conn:
            conn.disconnectFromServer()
        win.reveal()
    server.newConnection.connect(wake)
    if win.store.data["mini"]:
        win.enter_mini()
    else:
        win.show(); win.activateWindow()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
