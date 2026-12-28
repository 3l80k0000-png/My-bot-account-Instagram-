import re
from sqlalchemy import select
from db import *
from engine import redact, appeal, C

STATUSES = {"new": "🆕 جديد", "tracking": "🔎 قيد المراجعة", "waiting": "✋ بانتظار معلوماتك", "done": "✅ مكتمل", "rejected": "❌ مغلق"}
CLOSED = ("done", "rejected")

def get_user(s, tid):
    u = s.scalar(select(User).where(User.telegram_id == tid))
    if not u:
        u = User(telegram_id=tid); s.add(u); s.flush(); s.add(Subscription(user_id=u.id))
    return u

def create_case(tid, username, cat, desc):
    username = username.strip().lstrip("@").lower()
    if not re.fullmatch(r"[a-z0-9._]{1,30}", username) or cat not in C:
        raise ValueError("invalid")
    desc = redact(desc.strip())[:2000]
    with Session.begin() as s:
        u = get_user(s, tid)
        old = s.scalar(select(InstagramCase).where(InstagramCase.user_id == u.id, InstagramCase.username == username,
                        InstagramCase.category == cat, InstagramCase.status.not_in(CLOSED)))
        if old: return old.id, False
        c = InstagramCase(user_id=u.id, username=username, category=cat, description=desc); s.add(c); s.flush()
        en, ar = appeal(username, cat, desc)
        s.add_all([Appeal(case_id=c.id, text_en=en, text_ar=ar), CaseHistory(case_id=c.id, event="created")])
        return c.id, True

def my_cases(tid):
    with Session() as s:
        return s.scalars(select(InstagramCase).join(User, User.id == InstagramCase.user_id).where(User.telegram_id == tid)).all()

def set_status(cid, status, actor):
    if status not in STATUSES: raise ValueError("invalid")
    with Session.begin() as s:
        c = s.get(InstagramCase, cid)
        if not c: raise ValueError("missing")
        c.status = status
        s.add_all([CaseHistory(case_id=cid, event=status), AuditLog(actor=actor, action=f"case {cid} -> {status}"),
                   Notification(user_id=c.user_id, message=f"طلبك #{cid}: {STATUSES[status]}")])

def admin_message(cid, text, actor):
    with Session.begin() as s:
        c = s.get(InstagramCase, cid)
        if not c: raise ValueError("missing")
        s.add_all([Notification(user_id=c.user_id, message=f"رسالة بخصوص طلبك #{cid}:\n{text[:3500]}"),
                   AuditLog(actor=actor, action=f"message case {cid}")])

def add_info(tid, cid, text):
    with Session.begin() as s:
        c = s.get(InstagramCase, cid)
        if not c or c.user_id != get_user(s, tid).id or c.status in CLOSED: raise ValueError("denied")
        c.status = "tracking"
        s.add(CaseHistory(case_id=cid, event="info: " + redact(text)[:2000]))
