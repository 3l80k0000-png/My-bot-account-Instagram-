import os, time, asyncio, logging
from sqlalchemy import select
from telegram import Update, InlineKeyboardButton as B, InlineKeyboardMarkup as M
from telegram.ext import Application, CommandHandler, CallbackQueryHandler, MessageHandler, filters
from db import *
import engine as E, service

logging.basicConfig(level=logging.INFO); logging.getLogger("httpx").setLevel(logging.WARNING)
hits = {}
def limited(uid):
    t = time.time(); hits[uid] = [x for x in hits.get(uid, []) if t - x < 60] + [t]
    return len(hits[uid]) > 15

async def start(u: Update, ctx):
    with Session.begin() as s: service.get_user(s, u.effective_user.id)
    ctx.user_data.clear()
    kb = M([[B(v[0], callback_data=k)] for k, v in E.C.items()])
    await u.message.reply_text("اختر المشكلة | Choose the issue\n⚠️ لا ترسل كلمة المرور أو أي رمز | Never send passwords or codes\n/status حالاتي | my cases", reply_markup=kb)

async def pick(u: Update, ctx):
    q = u.callback_query; await q.answer()
    if q.data in E.C:
        ctx.user_data["cat"] = q.data
        await q.message.reply_text("اكتب اسم المستخدم | Send the Instagram username")

async def message(u: Update, ctx):
    uid, d, m = u.effective_user.id, ctx.user_data, u.message
    if limited(uid): return
    text = m.text or m.caption or ""
    if "cat" not in d:
        if not text: return await m.reply_text("ابدأ بـ /start")
        d["cat"] = E.classify(text); d["desc"] = text
        return await m.reply_text(E.diagnose(d["cat"]) + "\n\nلإنشاء ملف أرسل اسم المستخدم | Send username to open a case")
    if "user" not in d:
        d["user"] = text
        if "desc" not in d: return await m.reply_text("صف المشكلة، ويمكنك إرفاق لقطة | Describe it, screenshot optional")
    else: d["desc"] = text
    image = bytes(await (await m.photo[-1].get_file()).download_as_bytearray()) if m.photo else None
    try: cid, new = service.create_case(uid, d["user"], d["cat"], d["desc"])
    except ValueError:
        d.pop("user"); return await m.reply_text("اسم مستخدم غير صالح، أعد إرساله | Invalid username")
    with Session() as s: a = s.scalar(select(Appeal).where(Appeal.case_id == cid))
    head = f"تم إنشاء الحالة #{cid}" if new else f"لديك حالة مفتوحة #{cid}، لا تكرر الطلب | Already open"
    await m.reply_text(f"{head}\n\n{E.diagnose(d['cat'])}")
    await m.reply_text(f"{a.text_en}\n\n{a.text_ar}"[:4000])
    extra = await asyncio.to_thread(E.ai_analyze, d["desc"], image)
    if extra: await m.reply_text(extra[:4000])
    d.clear()

async def status(u: Update, ctx):
    rows = service.my_cases(u.effective_user.id)
    await u.message.reply_text("\n".join(f"#{c.id} @{c.username}: {c.status}" for c in rows[-20:]) or "لا توجد حالات | No cases. /start")

async def notify(ctx):
    with Session() as s:
        rows = s.execute(select(Notification.id, Notification.message, User.telegram_id).join(User, User.id == Notification.user_id).where(Notification.sent == False)).all()
    for nid, msg, tid in rows:
        try: await ctx.bot.send_message(tid, msg)
        except Exception: logging.exception("notify failed"); continue
        with Session.begin() as s: s.get(Notification, nid).sent = True

def main():
    init()
    app = Application.builder().token(os.environ["BOT_TOKEN"]).build()
    app.add_handler(CommandHandler("start", start)); app.add_handler(CommandHandler("status", status))
    app.add_handler(CallbackQueryHandler(pick))
    app.add_handler(MessageHandler(filters.ChatType.PRIVATE & (filters.TEXT | filters.PHOTO) & ~filters.COMMAND, message))
    app.job_queue.run_repeating(notify, 30)
    app.run_polling()

if __name__ == "__main__": main()
