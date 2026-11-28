# -*- coding: utf-8 -*-
"""منطق المواعيد والتكرار (بدون واجهة)."""
from datetime import datetime, date, timedelta

REPEATS = {None: "بدون تكرار", "daily": "يومياً", "weekly": "أسبوعياً"}
STEPS = {"daily": timedelta(days=1), "weekly": timedelta(days=7)}
DAY_NAMES = ["الاثنين", "الثلاثاء", "الأربعاء", "الخميس", "الجمعة", "السبت", "الأحد"]


def defaults():
    return {"due": None, "notified": None, "repeat": None, "reopen_on": None,
            "next_due": None, "log": [], "subs": [], "notes": "", "expanded": False}


def parse(value):
    return datetime.fromisoformat(value) if value else None


def stamp(moment):
    return moment.strftime("%Y-%m-%dT%H:%M")


def is_overdue(task, now=None):
    return bool(task["due"]) and not task["done"] and parse(task["due"]) <= (now or datetime.now())


def needs_reminder(task, now=None):
    return is_overdue(task, now) and task["notified"] != task["due"]


def friendly(value, today=None):
    moment, today = parse(value), today or date.today()
    days = (moment.date() - today).days
    if days in (-1, 0, 1):
        day = {-1: "أمس", 0: "اليوم", 1: "غداً"}[days]
    elif 1 < days < 7:
        day = DAY_NAMES[moment.weekday()]
    else:
        day = f"{moment.day}/{moment.month}"
        if moment.year != today.year:
            day += f"/{moment.year}"
        day = f"\u2066{day}\u2069"
    return f"{day} \u2066{moment:%H:%M}\u2069"


def plan_next(task, today=None):
    """يحدد متى تعود المهمة المتكررة بعد إنجازها."""
    task["reopen_on"] = task["next_due"] = None
    step = STEPS.get(task["repeat"])
    if not step or not task["done"]:
        return
    today = today or date.today()
    if task["due"]:
        moment = parse(task["due"]) + step
        while moment.date() <= today:
            moment += step
        task["next_due"] = stamp(moment)
        task["reopen_on"] = moment.date().isoformat()
    else:
        task["reopen_on"] = (today + step).isoformat()


def reopen_if_time(task, today=None):
    """يعيد المهمة المتكررة إلى قيد التنفيذ عندما يحين يومها."""
    today = today or date.today()
    if not (task["done"] and task["repeat"] and task["reopen_on"]):
        return False
    if date.fromisoformat(task["reopen_on"]) > today:
        return False
    if task["done_at"]:                      # نحتفظ بالإنجاز في الإحصائيات
        task["log"] = (task["log"] + [task["done_at"]])[-60:]
    if task["next_due"]:
        moment = parse(task["next_due"])
        if task["repeat"] == "daily":        # الأيام الفائتة لا تتراكم
            while moment.date() < today:
                moment += STEPS["daily"]
        task["due"], task["notified"] = stamp(moment), None
    task.update(done=False, done_at=None, reopen_on=None, next_due=None)
    for sub in task["subs"]:
        sub["done"] = False
    return True


class Pomodoro:
    """جلسات عمل تتبعها راحة. وقت العمل يُحسب فقط والمؤقت يعمل."""
    def __init__(self):
        self.reset()

    def reset(self):
        self.phase, self.worked, self.break_end, self.count = "work", 0.0, 0.0, 0

    def add_work(self, seconds):
        if self.phase == "work":
            self.worked += seconds

    def refund(self, seconds):
        self.worked = max(0.0, self.worked - seconds)

    def finish_work(self, now, short, long, every):
        """ينهي جلسة العمل ويبدأ الراحة، ويعيد مدتها بالدقائق."""
        self.count += 1
        minutes = long if self.count % every == 0 else short
        self.phase, self.worked, self.break_end = "break", 0.0, now + minutes * 60
        return minutes

    def end_break(self):
        self.phase, self.worked = "work", 0.0

    def left(self, now, work_minutes):
        if self.phase == "break":
            return max(0.0, self.break_end - now)
        return max(0.0, work_minutes * 60 - self.worked)
