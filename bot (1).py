import os, re, time, logging
from sqlalchemy import select
from telegram import Update, InlineKeyboardButton as B, InlineKeyboardMarkup as M, ReplyKeyboardMarkup
from telegram.ext import Application, CommandHandler, CallbackQueryHandler, MessageHandler, filters
from db import *
import engine as E, service
from service import STATUSES, CLOSED

logging.basicConfig(level=logging.INFO); logging.getLogger("httpx").setLevel(logging.WARNING)
ADMIN = int(os.getenv("ADMIN_CHAT_ID") or 0)
NEW, MINE, HELP = "📝 طلب جديد", "📂 طلباتي", "ℹ️ التعليمات"
MENU = ReplyKeyboardMarkup([[NEW], [MINE, HELP]], resize_keyboard=True)
hits = {}

def limited(uid):
    t = time.time(); hits[uid] = [x for x in hits.get(uid, []) if t - x < 60] + [t]
    return len(hits[uid]) > 20

def categories():
    b = [B(v[0].split(" | ")[0], callback_data="cat:" + k) for k, v in E.C.items()]
    return M([b[i:i + 2] for i in range(0, len(b), 2)])

def admin_buttons(cid):
    b = [B(v, callback_data=f"st:{cid}:{k}") for k, v in STATUSES.items() if k != "new"]
    return M([b[:2], b[2:]])

async def start(u: Update, ctx):
    ctx.user_data.clear()
    with Session.begin() as s: service.get_user(s, u.effective_user.id)
    await u.message.reply_text("أهلاً بك 👋\nنستقبل طلبك ونراجعه يدوياً. لا نضمن استرجاع الحساب.\n⚠️ لا ترسل كلمة المرور أو رموز التحقق أبداً.", reply_markup=MENU)

async def my_id(u: Update, ctx):
    await u.message.reply_text(f"ID: {u.effective_chat.id}")

async def mine(u: Update, ctx):
    rows = service.my_cases(u.effective_user.id)[-10:]
    if not rows: return await u.message.reply_text("لا توجد طلبات بعد.", reply_markup=MENU)
    for c in rows:
        kb = None if c.status in CLOSED else M([[B("➕ إضافة معلومات", callback_data=f"add:{c.id}")]])
        await u.message.reply_text(f"#{c.id}  @{c.username}\n{E.C[c.category][0]}\n{STATUSES[c.status]}", reply_markup=kb)

async def confirm(m, d):
    d["step"] = "confirm"
    await m.reply_text(f"راجع طلبك:\nالمشكلة: {E.C[d['cat']][0]}\nالحساب: @{d['user']}\nالوصف: {E.redact(d['desc'])[:1000]}\nلقطة: {'نعم' if d.get('photo') else 'لا'}",
        reply_markup=M([[B("✅ أنا صاحب الحساب أو مفوض، أرسل", callback_data="send")], [B("✖️ إلغاء", callback_data="cancel")]]))

async def submit(q, ctx):
    d, uid = ctx.user_data, q.from_user.id
    if d.get("step") != "confirm": return await q.message.reply_text("انتهت الجلسة، ابدأ من جديد.", reply_markup=MENU)
    cid, new = service.create_case(uid, d["user"], d["cat"], d["desc"])
    photo = d.get("photo"); d.clear()
    if not new:
        return await q.message.reply_text(f"لديك طلب مفتوح #{cid} لهذه المشكلة. أضف معلوماتك من «{MINE}».", reply_markup=MENU)
    await q.message.reply_text(f"✅ استلمنا طلبك رقم #{cid}. سنرسل لك التحديثات هنا.", reply_markup=MENU)
    if not ADMIN: return
    with Session() as s:
        c = s.get(InstagramCase, cid); a = s.scalar(select(Appeal).where(Appeal.case_id == cid))
    try:
        if photo: await ctx.bot.send_photo(ADMIN, photo, caption=f"لقطة الطلب #{cid}")
        await ctx.bot.send_message(ADMIN, f"🔔 طلب جديد #{cid}\n{E.C[c.category][0]}\n@{c.username}\nالعميل: {uid}\n\n{c.description}\n\nللرد: /reply {cid} رسالتك", reply_markup=admin_buttons(cid))
        await ctx.bot.send_message(ADMIN, a.text_en[:4000])
    except Exception:
        logging.exception("admin notify failed")

async def button(u: Update, ctx):
    q = u.callback_query; await q.answer()
    kind, _, arg = q.data.partition(":"); d = ctx.user_data
    if kind == "cat" and arg in E.C:
        d.clear(); d.update(cat=arg, step="user")
        await q.message.reply_text(E.diagnose(arg).split("\n")[0] + "\n\n1️⃣ أرسل اسم المستخدم للحساب")
    elif kind == "skip" and d.get("step") == "photo": await confirm(q.message, d)
    elif kind == "send": await submit(q, ctx)
    elif kind == "cancel":
        d.clear(); await q.message.reply_text("أُلغي الطلب.", reply_markup=MENU)
    elif kind == "add":
        d.clear(); d.update(step="extra", cid=int(arg))
        await q.message.reply_text("أرسل المعلومات أو لقطة (دون رموز أو كلمات مرور)")
    elif kind == "st" and u.effective_chat.id == ADMIN:
        cid, status = arg.split(":")
        service.set_status(int(cid), status, "telegram-admin")
        await q.message.reply_text(f"#{cid} ← {STATUSES[status]}")

async def reply(u: Update, ctx):
    if u.effective_chat.id != ADMIN: return
    parts = u.message.text.split(maxsplit=2)
    try: service.admin_message(int(parts[1]), parts[2], "telegram-admin")
    except (ValueError, IndexError): return await u.message.reply_text("الصيغة: /reply رقم_الطلب رسالتك")
    await u.message.reply_text("ستصل رسالتك للعميل خلال نصف دقيقة.")

async def message(u: Update, ctx):
    m, d, uid = u.message, ctx.user_data, u.effective_user.id
    if limited(uid): return
    text = (m.text or m.caption or "").strip(); photo = m.photo[-1].file_id if m.photo else None
    if text == NEW:
        d.clear(); return await m.reply_text("اختر نوع المشكلة:", reply_markup=categories())
    if text == MINE: return await mine(u, ctx)
    if text == HELP:
        return await m.reply_text("١. اضغط «طلب جديد» واختر المشكلة\n٢. أرسل اسم الحساب والوصف واللقطة\n٣. أكد الإرسال وانتظر الرد هنا", reply_markup=MENU)
    step = d.get("step")
    if step == "user":
        name = text.lstrip("@").lower()
        if not re.fullmatch(r"[a-z0-9._]{1,30}", name): return await m.reply_text("اسم غير صالح، أرسل الاسم فقط بالإنجليزية.")
        d.update(user=name, step="desc"); await m.reply_text("2️⃣ صف المشكلة: ماذا ظهر لك ومتى؟")
    elif step == "desc":
        if not text: return await m.reply_text("اكتب الوصف نصاً.")
        d.update(desc=text, step="photo")
        await m.reply_text("3️⃣ أرسل لقطة للرسالة الظاهرة (دون رموز)", reply_markup=M([[B("تخطي", callback_data="skip:")]]))
    elif step == "photo":
        if not photo: return await m.reply_text("أرسل صورة أو اضغط «تخطي».")
        d["photo"] = photo; await confirm(m, d)
    elif step == "extra":
        cid = d["cid"]
        try: service.add_info(uid, cid, text)
        except ValueError:
            d.clear(); return await m.reply_text("تعذرت الإضافة لهذا الطلب.", reply_markup=MENU)
        d.clear(); await m.reply_text("وصلت معلوماتك ✅", reply_markup=MENU)
        if ADMIN:
            if photo: await ctx.bot.send_photo(ADMIN, photo, caption=f"لقطة إضافية #{cid}")
            await ctx.bot.send_message(ADMIN, f"➕ معلومات للطلب #{cid}:\n{E.redact(text)[:3500]}", reply_markup=admin_buttons(cid))
    else:
        await m.reply_text("استخدم الأزرار 👇", reply_markup=MENU)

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
    private = filters.ChatType.PRIVATE
    for name, fn in (("start", start), ("id", my_id), ("reply", reply)):
        app.add_handler(CommandHandler(name, fn, filters=private))
    app.add_handler(CallbackQueryHandler(button))
    app.add_handler(MessageHandler(private & (filters.TEXT | filters.PHOTO) & ~filters.COMMAND, message))
    app.job_queue.run_repeating(notify, 30)
    app.run_polling()

if __name__ == "__main__": main()
