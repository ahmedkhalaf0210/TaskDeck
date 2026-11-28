# -*- coding: utf-8 -*-
"""الشاشات الداخلية (المساعدة، المظهر، بومودورو) والشريط المصغر."""
from html import escape

from PySide6.QtCore import Qt, QEventLoop, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (QWidget, QFrame, QLabel, QVBoxLayout, QHBoxLayout, QScrollArea,
                               QSlider, QButtonGroup, QGridLayout, QMenu)

import appearance

AUTHOR = "تم التطوير بواسطة/ احمد خلف"
GITHUB = "https://github.com/ahmedkhalaf0210"

HELP = [
    ("اختصارات عامة", [
        ("Ctrl + Alt + T", "من أي برنامج (على ويندوز): إظهار البرنامج أو إخفاؤه، ويضع المؤشر في خانة الإضافة. ومن الشريط المصغر يفتح البرنامج الكامل."),
        ("F1", "فتح شاشة المساعدة."),
        ("Ctrl + M", "التحويل إلى الشريط المصغر."),
        ("Esc", "إخفاء البرنامج على حافة الشاشة. وإذا كان هناك مربع مفتوح فإنه يغلقه دون حفظ."),
        ("Alt + F4", "إخفاء البرنامج دون إغلاقه."),
    ]),
    ("اختصارات المهام (حدد المهمة أولاً)", [
        ("F2", "تعديل اسم المهمة."),
        ("F4", "الموعد والتنبيه والتكرار والملاحظات."),
        ("Space (المسافة)", "تعليم المهمة منجزة أو إلغاء ذلك."),
        ("Delete", "حذف المهمة."),
        ("Ctrl + Z", "التراجع عن الحذف ما دام زر «تراجع» ظاهراً، والمؤشر خارج خانات الكتابة."),
    ]),
    ("داخل خانات الكتابة والمربعات", [
        ("Enter", "إضافة المهمة المكتوبة، أو الحفظ في مربع من سطر واحد."),
        ("Ctrl + Enter", "حفظ تفاصيل المهمة أثناء الكتابة في الملاحظات."),
        ("Esc", "إلغاء وإغلاق المربع."),
    ]),
    ("بالماوس", [
        ("نقرتان على مهمة", "بدء حساب وقت العمل عليها."),
        ("الدائرة", "إنجاز المهمة."),
        ("النجوم", "تحديد الأولوية. الضغط على نفس النجمة مرة أخرى يمسحها."),
        ("علامة +", "فتح المهام الفرعية والملاحظات وإغلاقها."),
        ("نقرتان على مهمة فرعية", "تعديلها، وعلامة × تحذفها."),
        ("الزر الأيمن على مهمة", "قائمة خيارات المهمة ونقلها إلى قائمة أخرى."),
        ("سحب مهمة", "تغيير ترتيبها (في الترتيب اليدوي ودون بحث)."),
        ("نقرتان على اسم القائمة", "إعادة تسميتها."),
        ("سحب الشريط العلوي", "تحريك البرنامج، ويلتصق بأقرب حافة."),
        ("حافة الشاشة", "أبقِ الماوس عليها لحظة ليظهر السهم، ثم اضغطه."),
        ("الشريط المصغر", "اسحبه لتغيير مكانه، وانقر عليه مرتين لفتح البرنامج الكامل."),
    ]),
]


class Overlay(QFrame):
    """طبقة تظهر داخل البرنامج وتنتظر رد المستخدم."""
    def finish(self, ok):
        self.accepted = ok
        self.loop.quit()

    def run(self):
        """يعرض المربع وينتظر رد المستخدم."""
        others = [w for w in self.parent().findChildren(QWidget, options=Qt.FindDirectChildrenOnly)
                  if not isinstance(w, Overlay) and not w.isWindow() and w.isEnabled()]
        for w in others:
            w.setEnabled(False)
        self.setGeometry(self.parent().rect()); self.show(); self.raise_()
        target = self.edit or (self.cancel_btn if self.focus_cancel else self.ok_btn)
        target.setFocus()
        if self.edit:
            self.edit.selectAll()
        self.loop.exec()
        for w in others:
            w.setEnabled(True)
        self.hide(); self.deleteLater()
        return self.accepted


class Panel(Overlay):
    """شاشة داخل البرنامج: محتوى قابل للتمرير وأزرار ثابتة بالأسفل."""
    focus_cancel = False

    def __init__(self, win, title):
        super().__init__(win)
        self.win, self.edit, self.accepted = win, None, False
        self.loop = QEventLoop(self)
        self.setObjectName("overlay")
        outer = QVBoxLayout(self); outer.setContentsMargins(10, 10, 10, 10)
        card = QFrame(); card.setObjectName("card"); outer.addWidget(card)
        layout = QVBoxLayout(card); layout.setContentsMargins(6, 8, 6, 8)
        head = QLabel(title); head.setObjectName("brand"); head.setAlignment(Qt.AlignCenter)
        layout.addWidget(head)
        area = QScrollArea(); area.setWidgetResizable(True); area.setFrameShape(QFrame.NoFrame)
        area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff); layout.addWidget(area, 1)
        body = QWidget(); body.setObjectName("body"); area.setWidget(body)
        self.body = QVBoxLayout(body); self.body.setContentsMargins(6, 0, 6, 0)
        self.body.setSpacing(8)
        self.footer = QVBoxLayout(); layout.addLayout(self.footer)

    def save_cancel(self):
        row = QHBoxLayout()
        self.ok_btn = self.win.button("حفظ", lambda: self.finish(True), "", "ok")
        self.cancel_btn = self.win.button("إلغاء", lambda: self.finish(False), "Esc")
        row.addWidget(self.ok_btn); row.addWidget(self.cancel_btn)
        self.footer.addLayout(row)

    def choices(self, title, options, current, on_pick, columns=4):
        self.body.addWidget(QLabel(title))
        grid = QGridLayout(); group = QButtonGroup(self); buttons = {}
        for i, (key, label) in enumerate(options):
            b = self.win.button(label, lambda k=key: on_pick(k), "", "toggle")
            b.setCheckable(True); b.setChecked(key == current)
            group.addButton(b); grid.addWidget(b, i // columns, i % columns); buttons[key] = b
        self.body.addLayout(grid)
        return buttons


class HelpPanel(Panel):
    def __init__(self, win):
        super().__init__(win, "المساعدة")
        for section, rows in HELP:
            head = QLabel(section); head.setObjectName("section"); head.setWordWrap(True)
            self.body.addWidget(head)
            for key, text in rows:
                row = QLabel(f"<b>\u2067{escape(key)}\u2069</b><br>{escape(text)}")
                if key.isascii():   # اختصارات لوحة المفاتيح تقرأ من اليسار
                    row.setText(f"<b>\u2066{escape(key)}\u2069</b><br>{escape(text)}")
                row.setTextFormat(Qt.RichText); row.setWordWrap(True)
                row.setObjectName("helprow"); self.body.addWidget(row)
        self.body.addSpacing(6)
        author = QLabel(AUTHOR); author.setObjectName("author")
        author.setAlignment(Qt.AlignCenter); author.setWordWrap(True)
        self.body.addWidget(author)
        self.link = QLabel(f'<a style="color:{win.ink}" href="{GITHUB}">'
                           f'{GITHUB.replace("https://", "")}</a>')
        self.link.setAlignment(Qt.AlignCenter); self.link.setLayoutDirection(Qt.LeftToRight)
        self.link.linkActivated.connect(self.open_link)
        self.body.addWidget(self.link)
        self.body.addStretch()
        self.ok_btn = self.cancel_btn = win.button("إغلاق", lambda: self.finish(False), "Esc", "ok")
        self.footer.addWidget(self.ok_btn)
        self.follow_link = False

    def open_link(self, url):
        QDesktopServices.openUrl(QUrl(url))
        self.follow_link = True      # نخفي البرنامج حتى لا يغطي المتصفح
        self.finish(False)


class AppearancePanel(Panel):
    """التغييرات تظهر فوراً، وزر الإلغاء يعيد المظهر السابق."""
    KEYS = ("mode", "font", "theme", "width", "opacity")

    def __init__(self, win):
        super().__init__(win, "المظهر")
        data = win.store.data
        self.before = {k: data[k] for k in self.KEYS}
        self.modes = self.choices("الوضع", appearance.MODES.items(), data["mode"],
                                  lambda k: self.change("mode", k), 2)
        self.fonts = self.choices("حجم الخط", [(k, v[0]) for k, v in appearance.FONTS.items()],
                                  data["font"], lambda k: self.change("font", k), 2)
        self.colors = self.choices("اللون", [(k, k) for k in appearance.ACCENTS], data["theme"],
                                   lambda k: self.change("theme", k), 2)
        self.width_slider = self.slider("عرض النافذة", "width", appearance.WIDTH_RANGE, "")
        self.opacity_slider = self.slider("وضوح النافذة (قلله لزيادة الشفافية)", "opacity",
                                          appearance.OPACITY_RANGE, "%")
        self.body.addStretch()
        self.save_cancel()

    def slider(self, title, key, limits, unit):
        label = QLabel(); label.setWordWrap(True); self.body.addWidget(label)
        bar = QSlider(Qt.Horizontal); bar.setRange(*limits)
        bar.setValue(self.win.store.data[key])

        def moved(value):
            label.setText(f"{title}: \u2066{value}{unit}\u2069")
            self.change(key, value)
        label.setText(f"{title}: \u2066{bar.value()}{unit}\u2069")
        bar.valueChanged.connect(moved); self.body.addWidget(bar)
        return bar

    def change(self, key, value):
        self.win.store.data[key] = value
        self.win.apply_appearance()

    def revert(self):
        self.win.store.data.update(self.before)
        self.win.apply_appearance()


class Stepper(QWidget):
    """رقم مع زرّي زيادة ونقصان."""
    def __init__(self, win, value, low, high):
        super().__init__()
        self.low, self.high = low, high
        row = QHBoxLayout(self); row.setContentsMargins(0, 0, 0, 0)
        self.label = QLabel(); self.label.setAlignment(Qt.AlignCenter)
        self.label.setMinimumWidth(36)
        minus = win.button("−", lambda: self.set(self.value - 1), "", "tool")
        plus = win.button("+", lambda: self.set(self.value + 1), "", "tool")
        for b in (minus, plus):
            b.setAutoRepeat(True)
        row.addWidget(minus); row.addWidget(self.label); row.addWidget(plus)
        self.set(value)

    def set(self, value):
        self.value = max(self.low, min(self.high, value))
        self.label.setText(str(self.value))


class PomodoroPanel(Panel):
    FIELDS = (("pomo_work", "مدة العمل (دقيقة)", 1, 180),
              ("pomo_break", "الراحة القصيرة (دقيقة)", 1, 60),
              ("pomo_long", "الراحة الطويلة (دقيقة)", 1, 90),
              ("pomo_every", "راحة طويلة بعد كم جلسة", 2, 10))

    def __init__(self, win):
        super().__init__(win, "بومودورو")
        data = win.store.data
        self.enabled = win.button("🍅 تفعيل وضع بومودورو", lambda: None, "", "toggle")
        self.enabled.setCheckable(True); self.enabled.setChecked(data["pomodoro"])
        self.body.addWidget(self.enabled)
        row = QHBoxLayout()
        for work, rest in ((25, 5), (50, 10)):
            row.addWidget(win.button(f"{work} عمل / {rest} راحة",
                                     lambda w=work, r=rest: self.preset(w, r), "", "chip"))
        self.body.addLayout(row)
        self.steps = {}
        for key, label, low, high in self.FIELDS:
            line = QHBoxLayout(); text = QLabel(label); text.setWordWrap(True)
            line.addWidget(text, 1)
            self.steps[key] = Stepper(win, data[key], low, high); line.addWidget(self.steps[key])
            self.body.addLayout(line)
        self.body.addStretch()
        self.save_cancel()

    def preset(self, work, rest):
        self.steps["pomo_work"].set(work); self.steps["pomo_break"].set(rest)

    def values(self):
        result = {key: step.value for key, step in self.steps.items()}
        result["pomodoro"] = self.enabled.isChecked()
        return result


class MiniBar(QWidget):
    """شريط صغير يعرض المهمة الحالية ومؤقتها، ولا يسحب التركيز من برنامجك."""
    def __init__(self, win):
        super().__init__(None, Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint
                         | Qt.WindowDoesNotAcceptFocus)
        self.win, self.offset = win, None
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setLayoutDirection(Qt.RightToLeft)
        self.setCursor(Qt.SizeAllCursor)
        outer = QVBoxLayout(self); outer.setContentsMargins(0, 0, 0, 0)
        self.frame = QFrame(); self.frame.setObjectName("mini"); outer.addWidget(self.frame)
        row = QHBoxLayout(self.frame); row.setContentsMargins(6, 4, 6, 4); row.setSpacing(6)
        self.play = win.button("▶", win.play_pause, "تشغيل / إيقاف مؤقت", "tool")
        row.addWidget(self.play)
        self.title = QLabel(); row.addWidget(self.title, 1)
        self.time = QLabel(); self.time.setObjectName("minitime")
        self.time.setLayoutDirection(Qt.LeftToRight); row.addWidget(self.time)
        row.addWidget(win.button("✔", win.finish_active, "تم! انتقل للتالية", "tool"))
        row.addWidget(win.button("⤢", win.reveal, "فتح البرنامج الكامل", "tool"))

    def show_content(self, title, time_text, playing):
        self.full_title = title
        self.time.setText(time_text)
        self.play.setText("❚❚" if playing else "▶")
        self.elide()
        self.setToolTip(title)

    def elide(self):
        width = max(60, self.title.width())
        self.title.setText(self.title.fontMetrics().elidedText(
            getattr(self, "full_title", ""), Qt.ElideRight, width))

    def resizeEvent(self, e):
        super().resizeEvent(e); self.elide()

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.offset = e.globalPosition().toPoint() - self.pos()

    def mouseMoveEvent(self, e):
        if self.offset is not None:
            self.move(e.globalPosition().toPoint() - self.offset)

    def mouseReleaseEvent(self, e):
        if self.offset is not None:
            self.offset = None
            self.win.store.data["mini_pos"] = [self.x(), self.y()]
            self.win.store.save()

    def mouseDoubleClickEvent(self, e):
        self.offset = None
        self.win.reveal()

    def contextMenuEvent(self, e):
        m = QMenu(self)
        m.addAction("فتح البرنامج الكامل", self.win.reveal)
        m.addAction("المساعدة", self.win.show_help)
        m.exec(e.globalPos())
