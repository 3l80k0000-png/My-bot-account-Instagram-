import os, hmac, csv, io, html, hashlib
from fastapi import FastAPI, Depends, HTTPException, Form
from fastapi.responses import HTMLResponse, RedirectResponse, PlainTextResponse
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from sqlalchemy import select, func
from db import *
from service import set_status

app, basic = FastAPI(docs_url=None, openapi_url=None), HTTPBasic()
init()

def admin(c: HTTPBasicCredentials = Depends(basic)):
    pw = os.getenv("ADMIN_PASSWORD", "")
    if len(pw) < 12 or not hmac.compare_digest(c.password.encode(), pw.encode()) or c.username != "admin":
        raise HTTPException(401, headers={"WWW-Authenticate": "Basic"})
    return c.username

def csrf(): return hmac.new(os.getenv("ADMIN_PASSWORD", "").encode(), b"csrf", hashlib.sha256).hexdigest()

@app.get("/health")
def health(): return {"ok": True}

@app.get("/", response_class=HTMLResponse)
def home(_=Depends(admin)):
    with Session() as s:
        n = lambda m, *w: s.scalar(select(func.count()).select_from(m).where(*w))
        C = InstagramCase
        stats = [("المستخدمون", n(User)), ("الطلبات", n(C))] + [(t, n(C, C.status == k)) for k, t in (("new","جديدة"),("tracking","قيد المتابعة"),("done","مكتملة"))]
        rows = "".join(f"<tr><td>{c.id}</td><td dir=ltr>@{html.escape(c.username)}</td><td>{c.category}</td><td><form method=post action=/case/{c.id}><input type=hidden name=token value={csrf()}><select name=status>"
            + "".join(f"<option {'selected' if c.status==k else ''}>{k}</option>" for k in ("new","tracking","done"))
            + "</select> <button>حفظ</button></form></td></tr>" for c in s.scalars(select(C).order_by(C.id.desc()).limit(100)))
    cards = "".join(f"<div><b>{v}</b><br>{k}</div>" for k, v in stats)
    return f"""<!doctype html><html lang=ar dir=rtl><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1"><title>META RECOVERY AI</title>
<style>:root{{color-scheme:light dark}}body{{font-family:'IBM Plex Sans Arabic',Tahoma,sans-serif;max-width:60rem;margin:auto;padding:1rem}}.s{{display:flex;flex-wrap:wrap;gap:2rem;border-block:2px solid #1f6f78;padding:1rem 0}}b{{font-size:2rem}}table{{width:100%;border-collapse:collapse}}td{{padding:.5rem;border-bottom:1px solid #8886}}div.t{{overflow-x:auto}}</style>
<h1>META RECOVERY AI</h1><div class=s>{cards}</div><p><a href=/export.csv>تصدير CSV</a><div class=t><table>{rows or '<tr><td>لا توجد طلبات بعد'}</table></div>"""

@app.post("/case/{cid}")
def update(cid: int, status: str = Form(), token: str = Form(), who=Depends(admin)):
    if not hmac.compare_digest(token.encode(), csrf().encode()): raise HTTPException(403)
    try: set_status(cid, status, who)
    except ValueError: raise HTTPException(400)
    return RedirectResponse("/", 303)

@app.get("/export.csv", response_class=PlainTextResponse)
def export(who=Depends(admin)):
    o = io.StringIO(); w = csv.writer(o); w.writerow(["id", "username", "category", "status"])
    with Session.begin() as s:
        for c in s.scalars(select(InstagramCase)): w.writerow([c.id, c.username, c.category, c.status])
        s.add(AuditLog(actor=who, action="export"))
    return o.getvalue()
