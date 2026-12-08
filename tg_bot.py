import os
import re
import json
import uuid
import email
import email.utils
import imaplib
import random
import hashlib
import asyncio
import urllib.parse
from decimal import Decimal
from html import unescape
from html.parser import HTMLParser
from datetime import datetime, timedelta
import pytz

from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    ApplicationBuilder,
    CommandHandler,
    CallbackQueryHandler,
    MessageHandler,
    ConversationHandler,
    ContextTypes,
    filters,
)
import dashboard

BOT_TOKEN = ""
ADMIN_ID = 0

# ================= AUTO-PAYMENT (FAMPAY + GMAIL IMAP) CONFIG =================
FAMPAY_UPI_ID = ""
GMAIL_ADDRESS = ""
GMAIL_APP_PASSWORD = ""

TG_USERS_FILE = "tg_users.json"
PENDING_PAYMENTS_FILE = "tg_pending_payments.json"
USED_REFS_FILE = "tg_used_refs.json"
REDEEM_CODES_FILE = "tg_redeem_codes.json"
SETTINGS_FILE = "settings.json"

DIAMONDS_PER_CREDIT = 30  # 30 Diamonds = 1 Credit

IST = pytz.timezone("Asia/Kolkata")
PAYMENT_LOCK = asyncio.Lock()
INVOICE_LOCK = asyncio.Lock()
TURBO_UNTIL = 0.0

# Conversation States
(
    ASK_GUILD_UID,
    ASK_BOT_PREFIX,
    ASK_REDEEM_CODE,
    ADMIN_ADD_CREDIT_ID,
    ADMIN_ADD_CREDIT_AMT,
    ADMIN_SET_REF_DIAMOND,
    ADMIN_GEN_CODE_INPUT,
    ADMIN_BROADCAST_MSG,
) = range(8)

PACKAGES = {
    "1": {"credits": 1, "price": 30, "label": "1 Credit — ₹30 (4 Bots • 10k–20k Glory)"},
    "5": {"credits": 5, "price": 130, "label": "5 Credits — ₹130 (20 Bots • Save ₹20)"},
}


def load_json(path, default):
    if not os.path.exists(path):
        return default
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def save_json(path, data):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
    os.replace(tmp, path)


def get_bot_settings():
    st = load_json(SETTINGS_FILE, {})
    st.setdefault("title", "ANURAG SINGH GLORY BOT")
    st.setdefault("maintenance", False)
    st.setdefault("refer_diamonds", 2)  # Default 2 Diamonds per referral (Admin can change)
    return st


def is_maintenance_on() -> bool:
    return bool(get_bot_settings().get("maintenance", False))


def is_admin(user_id: int) -> bool:
    return int(user_id) == int(ADMIN_ID)


def _money(val) -> Decimal:
    try:
        return Decimal(str(val)).quantize(Decimal("0.01"))
    except Exception:
        return Decimal("0.00")


def _as_dt(val):
    try:
        dt = datetime.fromisoformat(str(val).replace("Z", "+00:00"))
        return dt.astimezone(IST) if dt.tzinfo else IST.localize(dt)
    except Exception:
        return None


def get_or_create_tg_user(user, referred_by=None):
    users = load_json(TG_USERS_FILE, {})
    uid = str(user.id)
    st = get_bot_settings()
    ref_reward = int(st.get("refer_diamonds", 2))

    if uid not in users:
        valid_ref = str(referred_by) if referred_by and str(referred_by) != uid and str(referred_by) in users else None
        users[uid] = {
            "id": user.id,
            "name": user.full_name or user.username or f"User_{uid}",
            "username": user.username or "",
            "credits": 0,
            "diamonds": 0,
            "total_purchased": 0,
            "referred_by": valid_ref,
            "referrals_count": 0,
            "joined_at": datetime.now(IST).strftime("%Y-%m-%d %H:%M"),
        }
        if valid_ref:
            users[valid_ref]["referrals_count"] = users[valid_ref].get("referrals_count", 0) + 1
            users[valid_ref]["diamonds"] = users[valid_ref].get("diamonds", 0) + ref_reward
        save_json(TG_USERS_FILE, users)
        return users[uid], valid_ref, ref_reward
    else:
        users[uid]["name"] = user.full_name or users[uid]["name"]
        users[uid].setdefault("diamonds", 0)
        users[uid].setdefault("credits", 0)
        save_json(TG_USERS_FILE, users)
        return users[uid], None, 0


def update_user_credits(user_id: int, delta: int, purchased_add: int = 0):
    users = load_json(TG_USERS_FILE, {})
    uid = str(user_id)
    if uid not in users:
        users[uid] = {
            "id": user_id,
            "name": f"User_{uid}",
            "username": "",
            "credits": 0,
            "diamonds": 0,
            "total_purchased": 0,
            "referrals_count": 0,
            "joined_at": datetime.now(IST).strftime("%Y-%m-%d %H:%M"),
        }
    users[uid]["credits"] = max(0, users[uid].get("credits", 0) + delta)
    if purchased_add > 0:
        users[uid]["total_purchased"] = users[uid].get("total_purchased", 0) + purchased_add
    save_json(TG_USERS_FILE, users)
    return users[uid]["credits"]


def update_user_diamonds(user_id: int, delta: int):
    users = load_json(TG_USERS_FILE, {})
    uid = str(user_id)
    if uid not in users:
        users[uid] = {
            "id": user_id,
            "name": f"User_{uid}",
            "username": "",
            "credits": 0,
            "diamonds": 0,
            "total_purchased": 0,
            "referrals_count": 0,
            "joined_at": datetime.now(IST).strftime("%Y-%m-%d %H:%M"),
        }
    users[uid]["diamonds"] = max(0, users[uid].get("diamonds", 0) + delta)
    save_json(TG_USERS_FILE, users)
    return users[uid]["diamonds"]


# ================= GMAIL IMAP AUTO-PAYMENT SCANNER =================
class _EmailHTMLParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []
        self._skip = 0

    def handle_starttag(self, tag, attrs):
        if tag.lower() in ("script", "style"):
            self._skip += 1

    def handle_endtag(self, tag):
        if tag.lower() in ("script", "style") and self._skip:
            self._skip -= 1

    def handle_data(self, data):
        if not self._skip:
            self.parts.append(data)


def _clean_email_body(raw_html: str) -> str:
    parser = _EmailHTMLParser()
    try:
        parser.feed(str(raw_html or ""))
        parser.close()
        text = " ".join(parser.parts)
    except Exception:
        text = re.sub(r"<[^>]*>", " ", str(raw_html or ""))
    text = unescape(text).replace("\xa0", " ").replace("\u200b", " ")
    return re.sub(r"\s+", " ", text).strip()


def _extract_amount(body_text: str):
    num = r"((?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d{1,2})?)"
    cur = r"(?:₹|INR\b|Rs\.?)"
    patterns = (
        rf"\b(?:received|credited|deposited)\b(?:\s+with)?(?:\s+(?:an?\s+)?amount\s+of)?[\s:,-]*(?:{cur}\s*)?{num}",
        rf"{cur}\s*{num}",
        r"(?<![\w.])((?:\d{1,3}(?:,\d{3})+|\d+)\.\d{1,2})(?!\d)",
    )
    for pat in patterns:
        m = re.search(pat, body_text, re.IGNORECASE)
        if m:
            try:
                return Decimal(m.group(1).replace(",", "")).quantize(Decimal("0.01"))
            except Exception:
                continue
    return None


def _extract_ref_id(text: str):
    if not text:
        return None
    m1 = re.search(r"\b(FMPIB[A-Za-z0-9]{5,})\b", text, re.IGNORECASE)
    if m1:
        return m1.group(1).upper()
    m2 = re.search(
        r"\b(?:UPI\s*(?:REF(?:ERENCE)?|TXN|TRANSACTION)?|UTR|REF(?:ERENCE)?\s*(?:ID|NO))\b\s*[:#=\-]?\s*([A-Za-z0-9-]{8,40})\b",
        text,
        re.IGNORECASE,
    )
    if m2 and not m2.group(1).isalpha():
        return m2.group(1).upper().strip("-")
    m3 = re.search(r"\b\d{12}\b", text)
    if m3:
        return m3.group(0)
    return None


def _parse_email_batch(mail, msg_ids):
    if not msg_ids:
        return []
    status, data = mail.fetch(b",".join(msg_ids[-35:]), "(BODY.PEEK[] INTERNALDATE)")
    if status != "OK":
        return []
    txs = []
    for part_item in data:
        if not isinstance(part_item, tuple) or len(part_item) < 2:
            continue
        try:
            msg = email.message_from_bytes(part_item[1])
        except Exception:
            continue
        body_parts = []
        for part in (msg.walk() if msg.is_multipart() else [msg]):
            if part.get_content_disposition() == "attachment":
                continue
            if part.get_content_type() not in ("text/plain", "text/html"):
                continue
            try:
                payload = part.get_payload(decode=True)
                if payload:
                    body_parts.append(payload.decode(part.get_content_charset() or "utf-8", errors="replace"))
            except Exception:
                continue
        clean_body = _clean_email_body(" ".join(body_parts))
        amount = _extract_amount(clean_body)
        if amount is None:
            continue
        try:
            meta = part_item[0].decode(errors="ignore") if isinstance(part_item[0], bytes) else str(part_item[0])
            idate = re.search(r'INTERNALDATE\s+"([^"]+)"', meta, re.IGNORECASE)
            received = email.utils.parsedate_to_datetime(idate.group(1)) if idate else None
        except Exception:
            received = None
        if received is None:
            try:
                received = email.utils.parsedate_to_datetime(msg.get("Date", ""))
            except Exception:
                received = None
        if received is None:
            continue
        received = IST.localize(received) if received.tzinfo is None else received.astimezone(IST)
        msg_id = str(msg.get("Message-ID", "")).strip(" <>")
        ref_id = _extract_ref_id(clean_body)
        if not ref_id:
            digest = hashlib.sha256(f"{msg_id}|{received.isoformat()}|{clean_body[:2000]}".encode()).hexdigest()[:24].upper()
            ref_id = f"EMAIL-{digest}"
        txs.append({
            "amount": f"{amount:.2f}",
            "reference_id": ref_id,
            "timestamp": received.isoformat(),
        })
    return txs


def fetch_gmail_transactions():
    if not GMAIL_ADDRESS or not GMAIL_APP_PASSWORD:
        return []
    mail = None
    try:
        mail = imaplib.IMAP4_SSL("imap.gmail.com", timeout=15.0)
        mail.login(GMAIL_ADDRESS, GMAIL_APP_PASSWORD)
        collected = []
        for box in ("INBOX", '"[Gmail]/All Mail"'):
            try:
                st, _ = mail.select(box)
                if st != "OK":
                    continue
                _, unseen = mail.search(None, "UNSEEN")
                if unseen and unseen[0]:
                    collected.extend(_parse_email_batch(mail, unseen[0].split()[-35:]))
                _, all_ids = mail.search(None, "ALL")
                if all_ids and all_ids[0]:
                    collected.extend(_parse_email_batch(mail, all_ids[0].split()[-35:]))
                if collected:
                    break
            except Exception:
                continue
        return collected
    except Exception:
        return []
    finally:
        if mail is not None:
            try:
                mail.logout()
            except Exception:
                pass


def generate_unique_amount(base_price: int) -> Decimal:
    base = _money(base_price)
    payments = load_json(PENDING_PAYMENTS_FILE, {})
    now = datetime.now(IST)
    occupied = set()
    for p in payments.values():
        if isinstance(p, dict) and p.get("status") in ("pending", "approved"):
            exp = _as_dt(p.get("expires_at"))
            if p.get("status") == "approved" or (exp and exp > now):
                occupied.add(_money(p.get("amount_due", 0)))
    offsets = list(range(1, 100))
    random.shuffle(offsets)
    for c in offsets:
        cand = (base + Decimal(c) / Decimal(100)).quantize(Decimal("0.01"))
        if cand not in occupied:
            return cand
    return (base + Decimal("0.01")).quantize(Decimal("0.01"))


async def auto_payment_poller_loop(bot):
    global TURBO_UNTIL
    while True:
        try:
            payments = load_json(PENDING_PAYMENTS_FILE, {})
            pending = [(k, v) for k, v in payments.items() if isinstance(v, dict) and v.get("status") == "pending"]
            if pending:
                txs = await asyncio.to_thread(fetch_gmail_transactions)
                used_refs = set(load_json(USED_REFS_FILE, []))
                now = datetime.now(IST)
                changed = False

                for pay_id, pay in pending:
                    created_at = _as_dt(pay.get("created_at"))
                    expires_at = _as_dt(pay.get("expires_at"))
                    expected_amt = _money(pay.get("amount_due"))

                    if expires_at and now > expires_at + timedelta(minutes=2):
                        payments[pay_id]["status"] = "expired"
                        changed = True
                        continue

                    matched_tx = None
                    for tx in txs:
                        ref = str(tx.get("reference_id", "")).upper()
                        if not ref or ref in used_refs:
                            continue
                        rx_time = _as_dt(tx.get("timestamp"))
                        if not rx_time or not created_at:
                            continue
                        if rx_time < created_at - timedelta(minutes=5):
                            continue
                        if expires_at and rx_time > expires_at + timedelta(minutes=5):
                            continue
                        if _money(tx.get("amount")) == expected_amt:
                            matched_tx = tx
                            break

                    if matched_tx:
                        async with PAYMENT_LOCK:
                            latest = load_json(PENDING_PAYMENTS_FILE, {})
                            if latest.get(pay_id, {}).get("status") != "pending":
                                continue
                            ref = str(matched_tx["reference_id"]).upper()
                            used_refs.add(ref)
                            save_json(USED_REFS_FILE, list(used_refs)[-5000:])

                            latest[pay_id]["status"] = "approved"
                            latest[pay_id]["approved_at"] = now.isoformat()
                            latest[pay_id]["ref_id"] = ref
                            save_json(PENDING_PAYMENTS_FILE, latest)

                            target_uid = int(pay["user_id"])
                            credits_qty = int(pay["credits"])
                            new_bal = update_user_credits(target_uid, credits_qty, purchased_add=credits_qty)

                            try:
                                await bot.send_message(
                                    chat_id=target_uid,
                                    text=(
                                        "⚡ *PAYMENT INSTANT AUTO-VERIFIED!* ⚡\n"
                                        "━━━━━━━━━━━━━━━━━━━━━━\n"
                                        f"✅ *+{credits_qty} Credit(s)* aapke wallet mein add ho gaye hain!\n"
                                        f"💰 *Paid Amount:* `₹{expected_amt:.2f}`\n"
                                        f"🧾 *Ref ID:* `{ref}`\n"
                                        f"💳 *New Balance:* `{new_bal} Credit(s)`\n\n"
                                        "Ab niche *'⚔️ Add Bot in Guild'* par click karke bots lagayein!"
                                    ),
                                    reply_markup=main_menu_keyboard(target_uid),
                                    parse_mode="Markdown",
                                )
                            except Exception:
                                pass

                            try:
                                await bot.send_message(
                                    chat_id=int(ADMIN_ID),
                                    text=(
                                        "🤖 *AUTO-PAYMENT VERIFIED (ANURAG GLORY)*\n"
                                        "━━━━━━━━━━━━━━━━━━━━━━\n"
                                        f"👤 User: *{pay.get('user_name')}* (`{target_uid}`)\n"
                                        f"💎 Credits Added: `+{credits_qty}`\n"
                                        f"💵 Exact Paid: `₹{expected_amt:.2f}`\n"
                                        f"🧾 Matched Ref: `{ref}`"
                                    ),
                                    parse_mode="Markdown",
                                )
                            except Exception:
                                pass

                if changed:
                    save_json(PENDING_PAYMENTS_FILE, payments)
        except Exception:
            pass

        await asyncio.sleep(3 if asyncio.get_event_loop().time() < TURBO_UNTIL else 6)


# ================= MAINTENANCE GUARD =================
async def check_maintenance_block(update: Update) -> bool:
    user = update.effective_user
    if not user or is_admin(user.id):
        return False
    if not is_maintenance_on():
        return False

    msg_text = (
        "🛠️ *BOT UNDER MAINTENANCE*\n"
        "━━━━━━━━━━━━━━━━━━━━━━\n"
        "Bot par abhi maintenance / server update chal raha hai.\n"
        "Kripya kuch der baad dobara try karein! 🙏"
    )
    if update.callback_query:
        await update.callback_query.answer("🛠️ Bot Maintenance ON hai! Baad mein try karein.", show_alert=True)
    elif update.message:
        await update.message.reply_text(msg_text, parse_mode="Markdown")
    return True


# ================= UI MENUS & KEYBOARDS =================
def admin_contact_url(prefill_text="Hello Admin, mujhe Gaurav Glory Bot mein help chahiye."):
    encoded = urllib.parse.quote(prefill_text)
    return f"tg://user?id={ADMIN_ID}&text={encoded}"


def main_menu_keyboard(user_id: int):
    kb = [
        [InlineKeyboardButton("💳 Buy Credit (₹30 / ₹130)", callback_data="menu_buy_credit")],
        [InlineKeyboardButton("⚔️ Add Bot in Guild", callback_data="menu_add_bot")],
        [
            InlineKeyboardButton("🤖 My Bots & Glory", callback_data="menu_my_bots"),
            InlineKeyboardButton("👤 My Profile", callback_data="menu_profile"),
        ],
        [
            InlineKeyboardButton("🎁 Refer & Earn 💎", callback_data="menu_refer"),
            InlineKeyboardButton("🔄 Exchange 💎 ➔ Credit", callback_data="menu_exchange"),
        ],
        [
            InlineKeyboardButton("🎟️ Redeem Code", callback_data="menu_redeem"),
            InlineKeyboardButton("📖 Guide / Help", callback_data="menu_help"),
        ],
        [InlineKeyboardButton("💬 Contact Admin Support", url=admin_contact_url())],
    ]
    if is_admin(user_id):
        kb.append([InlineKeyboardButton("👑 ADMIN MASTER CONTROL PANEL", callback_data="admin_panel")])
    return InlineKeyboardMarkup(kb)


def welcome_text(user_data: dict):
    return (
        f"⚡ *WELCOME TO ANURAG SINGH GLORY BOT* ⚡\n"
        f"━━━━━━━━━━━━━━━━━━━━━━\n"
        f"👋 Hello, *{user_data['name']}*!\n"
        f"💳 *Available Credits:* `{user_data.get('credits', 0)}`\n"
        f"💎 *Available Diamonds:* `{user_data.get('diamonds', 0)}` _(30 💎 = 1 Credit)_\n"
        f"🌏 *Default Server:* `INDIA (IND)`\n"
        f"━━━━━━━━━━━━━━━━━━━━━━\n"
        f"🔥 *1 Credit = 4 Guild Bots (10k–20k Live Glory)*\n\n"
        f"Niche diye gaye buttons se apna action chunein:"
    )


# ═══════════════ START WITH ANIMATION ═══════════════
async def start_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if await check_maintenance_block(update):
        return ConversationHandler.END

    user = update.effective_user
    ref_code = None
    if context.args and context.args[0].startswith("ref_"):
        ref_code = context.args[0].replace("ref_", "").strip()
    u_data, credited_ref, ref_amt = get_or_create_tg_user(user, referred_by=ref_code)

    if credited_ref and ref_amt > 0:
        try:
            await context.bot.send_message(
                chat_id=int(credited_ref),
                text=(
                    f"🎉 *NEW REFERRAL BONUS!*\n"
                    f"👤 Dost *{user.full_name}* ne aapke link se bot join kiya!\n"
                    f"💎 Reward: *+{ref_amt} Diamond(s)* aapke wallet mein add ho gaye hain!"
                ),
                parse_mode="Markdown",
            )
        except Exception:
            pass

    frames = [
        "⚡ *ANURAG SINGH GLORY BOT*\n`[■□□□□□□□□□] 10% Initializing Engine...`",
        "⚡ *ANURAG SINGH GLORY BOT*\n`[■■■■□□□□□□] 45% Connecting Garena IND Nodes...`",
        "⚡ *ANURAG SINGH GLORY BOT*\n`[■■■■■■■■□□] 80% Syncing Auto-Payment & Glory...`",
        "⚡ *ANURAG SINGH GLORY BOT*\n`[■■■■■■■■■■] 100% System Online! 🚀`",
    ]
    msg = await update.message.reply_text(frames[0], parse_mode="Markdown")
    for frame in frames[1:]:
        await asyncio.sleep(0.32)
        try:
            await msg.edit_text(frame, parse_mode="Markdown")
        except Exception:
            pass

    await asyncio.sleep(0.2)
    await msg.edit_text(
        welcome_text(u_data),
        reply_markup=main_menu_keyboard(user.id),
        parse_mode="Markdown",
    )
    return ConversationHandler.END


async def back_to_home(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if await check_maintenance_block(update):
        return ConversationHandler.END
    query = update.callback_query
    await query.answer()
    u_data, _, _ = get_or_create_tg_user(query.from_user)
    try:
        await query.edit_message_text(
            welcome_text(u_data),
            reply_markup=main_menu_keyboard(query.from_user.id),
            parse_mode="Markdown",
        )
    except Exception:
        await query.message.reply_text(
            welcome_text(u_data),
            reply_markup=main_menu_keyboard(query.from_user.id),
            parse_mode="Markdown",
        )
    return ConversationHandler.END


# ═══════════════ BUY CREDIT (AUTO QR INVOICE + 1-2 MIN WAIT + ADMIN SUPPORT) ═══════════════
async def menu_buy_credit(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if await check_maintenance_block(update):
        return
    query = update.callback_query
    await query.answer()
    u_data, _, _ = get_or_create_tg_user(query.from_user)

    text = (
        "💳 *BUY GUILD GLORY CREDITS (AUTO-VERIFY)*\n"
        "━━━━━━━━━━━━━━━━━━━━━━\n"
        f"💰 Your Current Balance: `{u_data.get('credits', 0)} Credits`\n\n"
        "📦 *Select a Package:*\n"
        "1️⃣ *1 Credit — ₹30*\n"
        "   └ 4 Bots • Auto Match Play • 10k–20k Glory\n\n"
        "2️⃣ *5 Credits — ₹130* 🔥 *(Best Value)*\n"
        "   └ 5 Squads (20 Bots) • Save ₹20\n"
        "━━━━━━━━━━━━━━━━━━━━━━\n"
        "⚡ *100% Automatic Payment Verification (No UTR / No Screenshot Needed)*"
    )
    kb = InlineKeyboardMarkup([
        [InlineKeyboardButton("💎 Buy 1 Credit — ₹30", callback_data="buy_pkg_1")],
        [InlineKeyboardButton("🔥 Buy 5 Credits — ₹130", callback_data="buy_pkg_5")],
        [InlineKeyboardButton("🔙 Back to Main Menu", callback_data="back_home")],
    ])
    await query.edit_message_text(text, reply_markup=kb, parse_mode="Markdown")


async def handle_buy_package(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if await check_maintenance_block(update):
        return
    global TURBO_UNTIL
    query = update.callback_query
    await query.answer("Generating Auto-Pay QR...")
    user = query.from_user
    pkg_key = query.data.split("_")[2]
    pkg = PACKAGES.get(pkg_key)
    if not pkg:
        return

    async with INVOICE_LOCK:
        payments = load_json(PENDING_PAYMENTS_FILE, {})
        now = datetime.now(IST)
        for old in payments.values():
            if isinstance(old, dict) and old.get("status") == "pending":
                exp = _as_dt(old.get("expires_at"))
                if exp and exp <= now:
                    old["status"] = "expired"

        amount_due = generate_unique_amount(pkg["price"])
        pay_id = f"glory_{uuid.uuid4().hex[:14]}"
        payments[pay_id] = {
            "user_id": user.id,
            "user_name": user.full_name,
            "credits": pkg["credits"],
            "base_price": pkg["price"],
            "amount_due": f"{amount_due:.2f}",
            "created_at": now.isoformat(),
            "expires_at": (now + timedelta(minutes=10)).isoformat(),
            "status": "pending",
        }
        save_json(PENDING_PAYMENTS_FILE, payments)

    TURBO_UNTIL = asyncio.get_event_loop().time() + 300
    upi_url = f"upi://pay?pa={FAMPAY_UPI_ID}&pn=Gaurav&am={amount_due:.2f}&cu=INR&tn=Glory_{pkg['credits']}Cr"
    qr_url = f"https://api.qrserver.com/v1/create-qr-code/?size=320x320&data={urllib.parse.quote(upi_url)}"

    support_msg = f"Hello Admin, maine ₹{amount_due:.2f} ({pkg['credits']} Credit) pay kar diya hai lekin abhi tak verify nahi hua. Mera TG ID: {user.id}"
    caption = (
        f"💳 *FAMPAY AUTO-PAYMENT INVOICE*\n"
        f"━━━━━━━━━━━━━━━━━━━━━━\n"
        f"📦 *Package:* `{pkg['credits']} Credit(s)`\n"
        f"💰 *Exact Payable:* `₹{amount_due:.2f}`\n"
        f"🆔 *UPI ID:* `{FAMPAY_UPI_ID}`\n\n"
        f"⏳ *Payment Karne ke Baad 1–2 Minute Wait Karein:*\n"
        f"• Upar likha **EXACT AMOUNT (`₹{amount_due:.2f}`)** hi pay karein.\n"
        f"• Payment karne ke baad **1–2 minute wait karein**, credit automatically add ho jayega (No UTR / No Screenshot Needed).\n"
        f"• Agar 2 minute baad bhi verify na ho toh niche *'Payment Not Verified? Contact Admin'* button dabayein!\n"
        f"⏰ Invoice 10 minute mein expire ho jayega."
    )
    kb = InlineKeyboardMarkup([
        [InlineKeyboardButton("🖼️ Open Payment QR", url=qr_url)],
        [InlineKeyboardButton("💬 Payment Not Verified? Contact Admin", url=admin_contact_url(support_msg))],
        [InlineKeyboardButton("🔙 Cancel & Back to Menu", callback_data="back_home")],
    ])
    try:
        await query.message.delete()
    except Exception:
        pass
    try:
        await query.message.reply_photo(photo=qr_url, caption=caption, reply_markup=kb, parse_mode="Markdown")
    except Exception:
        await query.message.reply_text(caption, reply_markup=kb, parse_mode="Markdown")


# ═══════════════ EXCHANGE DIAMOND TO CREDIT (30 DIAMONDS = 1 CREDIT) ═══════════════
async def menu_exchange(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if await check_maintenance_block(update):
        return
    query = update.callback_query
    await query.answer()
    u_data, _, _ = get_or_create_tg_user(query.from_user)
    diamonds = u_data.get("diamonds", 0)
    credits = u_data.get("credits", 0)
    can_convert = diamonds // DIAMONDS_PER_CREDIT

    text = (
        "🔄 *EXCHANGE DIAMONDS TO CREDITS*\n"
        "━━━━━━━━━━━━━━━━━━━━━━\n"
        f"💎 *Your Diamonds:* `{diamonds} 💎`\n"
        f"💳 *Your Credits:* `{credits} Credit(s)`\n\n"
        f"📌 *Exchange Rate:* `{DIAMONDS_PER_CREDIT} Diamonds = 1 Credit`\n"
        f"✨ *Available to Exchange:* `{can_convert} Credit(s)`\n"
        "━━━━━━━━━━━━━━━━━━━━━━\n"
        "💡 *Diamonds Kaise Kamayein?*\n"
        "• *Refer & Earn* se doston ko invite karke\n"
        "• *Redeem Code* claim karke"
    )
    kb_rows = []
    if diamonds >= DIAMONDS_PER_CREDIT:
        kb_rows.append([InlineKeyboardButton("✅ Convert 30 💎 ➔ 1 Credit Now", callback_data="do_exchange_1")])
    kb_rows.append([InlineKeyboardButton("🎁 Earn More Diamonds (Refer)", callback_data="menu_refer")])
    kb_rows.append([InlineKeyboardButton("🔙 Back to Main Menu", callback_data="back_home")])

    await query.edit_message_text(text, reply_markup=InlineKeyboardMarkup(kb_rows), parse_mode="Markdown")


async def do_exchange_credit(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if await check_maintenance_block(update):
        return
    query = update.callback_query
    user = query.from_user
    u_data, _, _ = get_or_create_tg_user(user)

    if u_data.get("diamonds", 0) < DIAMONDS_PER_CREDIT:
        return await query.answer(f"❌ Kam se kam {DIAMONDS_PER_CREDIT} Diamonds chahiye!", show_alert=True)

    new_d = update_user_diamonds(user.id, -DIAMONDS_PER_CREDIT)
    new_c = update_user_credits(user.id, 1)
    await query.answer("🎉 Converted 30 💎 to 1 Credit!", show_alert=True)

    await query.edit_message_text(
        f"🎉 *EXCHANGE SUCCESSFUL!*\n"
        f"━━━━━━━━━━━━━━━━━━━━━━\n"
        f"✅ `30 Diamonds` convert hokar *+1 Credit* ban gaye hain!\n\n"
        f"💎 *Remaining Diamonds:* `{new_d} 💎`\n"
        f"💳 *Updated Credits:* `{new_c} Credit(s)`",
        reply_markup=InlineKeyboardMarkup([
            [InlineKeyboardButton("⚔️ Add Bot in Guild Now", callback_data="menu_add_bot")],
            [InlineKeyboardButton("🔙 Main Menu", callback_data="back_home")],
        ]),
        parse_mode="Markdown",
    )


# ═══════════════ REDEEM CODE (USER FLOW) ═══════════════
async def menu_redeem(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if await check_maintenance_block(update):
        return ConversationHandler.END
    query = update.callback_query
    await query.answer()
    await query.edit_message_text(
        "🎟️ *REDEEM DIAMOND CODE*\n"
        "━━━━━━━━━━━━━━━━━━━━━━\n"
        "Apna *Redeem Code* yahan type karke bhejein:\n"
        "*(Cancel karne ke liye /cancel likhein)*",
        parse_mode="Markdown",
    )
    return ASK_REDEEM_CODE


async def receive_redeem_code(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if await check_maintenance_block(update):
        return ConversationHandler.END
    user = update.effective_user
    code_input = update.message.text.strip().upper()
    codes = load_json(REDEEM_CODES_FILE, {})

    if code_input not in codes:
        await update.message.reply_text(
            "❌ Invalid Redeem Code! Sahi code dalein ya /cancel likhein:",
            parse_mode="Markdown",
        )
        return ASK_REDEEM_CODE

    c_obj = codes[code_input]
    uid_str = str(user.id)
    claimed_list = c_obj.get("claimed_by", [])

    if uid_str in claimed_list:
        await update.message.reply_text(
            "⚠️ Aap yeh Redeem Code pehle hi claim kar chuke hain!",
            reply_markup=main_menu_keyboard(user.id),
        )
        return ConversationHandler.END

    if c_obj.get("uses_left", 0) <= 0:
        await update.message.reply_text(
            "❌ Is Redeem Code ki limit khatam ho chuki hai!",
            reply_markup=main_menu_keyboard(user.id),
        )
        return ConversationHandler.END

    reward_diamonds = int(c_obj.get("diamonds", 0))
    c_obj["uses_left"] -= 1
    claimed_list.append(uid_str)
    c_obj["claimed_by"] = claimed_list
    save_json(REDEEM_CODES_FILE, codes)

    new_d = update_user_diamonds(user.id, reward_diamonds)
    await update.message.reply_text(
        f"🎉 *REDEEM CODE CLAIMED!*\n"
        f"━━━━━━━━━━━━━━━━━━━━━━\n"
        f"🎟️ *Code:* `{code_input}`\n"
        f"💎 *Reward:* `+{reward_diamonds} Diamond(s)`\n"
        f"💰 *Total Diamonds:* `{new_d} 💎` _(30 💎 = 1 Credit)_",
        reply_markup=main_menu_keyboard(user.id),
        parse_mode="Markdown",
    )
    return ConversationHandler.END


# ═══════════════ ADD BOT IN GUILD FLOW (WITH LIVE ANIMATION) ═══════════════
async def menu_add_bot(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if await check_maintenance_block(update):
        return
    query = update.callback_query
    await query.answer()
    u_data, _, _ = get_or_create_tg_user(query.from_user)
    credits = u_data.get("credits", 0)

    text = (
        "⚔️ *ADD BOTS IN GUILD (AUTO GLORY)*\n"
        "━━━━━━━━━━━━━━━━━━━━━━\n"
        "📌 *Package Details:*\n"
        "• *Cost:* `1 Credit` per Squad\n"
        "• *Bots:* `4 Fresh Accounts` (Strict 4/4 Guarantee)\n"
        "• *Expected Glory:* `10,000 – 20,000 Glory` 🔥\n"
        "• *Region:* `INDIA (IND)` (Default)\n\n"
        "⚠️ *IMPORTANT — GUILD SETTINGS DEFAULT KAREIN:*\n"
        "Bot launch karne se pehle apne Free Fire Guild ki settings ye kar dein taaki 4 bots automatic guild mein add ho jayein:\n"
        "1️⃣ *Approval Method:* `Auto` par set karein (*Approve ON*)\n"
        "2️⃣ *Level / BR Rank / CS Rank / War:* Sab `Default` (No Restriction) par rakhein\n\n"
        f"💰 *Your Balance:* `{credits} Credit(s)`\n"
        "━━━━━━━━━━━━━━━━━━━━━━"
    )
    kb = InlineKeyboardMarkup([
        [InlineKeyboardButton("🚀 Buy With 1 Credit (Launch Squad)", callback_data="confirm_use_1_credit")],
        [InlineKeyboardButton("💳 Buy More Credits", callback_data="menu_buy_credit")],
        [InlineKeyboardButton("🔙 Back to Main Menu", callback_data="back_home")],
    ])
    await query.edit_message_text(text, reply_markup=kb, parse_mode="Markdown")


async def confirm_use_1_credit(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if await check_maintenance_block(update):
        return ConversationHandler.END
    query = update.callback_query
    user = query.from_user
    u_data, _, _ = get_or_create_tg_user(user)

    if u_data.get("credits", 0) < 1:
        await query.answer("❌ Insufficient Credits!", show_alert=True)
        await query.edit_message_text(
            "❌ *Insufficient Balance!*\n\n"
            "Squad launch karne ke liye kam se kam *1 Credit (₹30)* chahiye.\n"
            "Pehle credit buy karein ya 30 Diamonds exchange karein:",
            reply_markup=InlineKeyboardMarkup([
                [InlineKeyboardButton("💳 Buy Credit Now", callback_data="menu_buy_credit")],
                [InlineKeyboardButton("🔄 Exchange 30 💎 ➔ 1 Credit", callback_data="menu_exchange")],
                [InlineKeyboardButton("🔙 Main Menu", callback_data="back_home")],
            ]),
            parse_mode="Markdown",
        )
        return ConversationHandler.END

    new_bal = update_user_credits(user.id, -1)
    context.user_data["credit_deducted"] = True
    await query.answer("✅ 1 Credit Deducted!")

    await query.edit_message_text(
        f"✅ *1 Credit Deducted!* (Remaining: `{new_bal}`)\n"
        f"🌏 *Region:* `INDIA (IND)`\n\n"
        "⚠️ *Reminder:* Apne Guild ki settings mein **Approval Method: Auto (Approve ON)** aur **War / Level / BR / CS Rank sab Default** rakhna zaroori hai taaki bots direct join ho sakein!\n\n"
        "🔢 Ab apna *Target Guild UID* bhejein (sirf numbers):\n"
        "*(Cancel karne ke liye /cancel likhein — 1 credit refund ho jayega)*",
        parse_mode="Markdown",
    )
    return ASK_GUILD_UID


async def receive_guild_uid(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if await check_maintenance_block(update):
        return ConversationHandler.END
    guild_uid = update.message.text.strip()
    if not guild_uid.isdigit() or len(guild_uid) < 5:
        await update.message.reply_text(
            "❌ Invalid Guild UID! Kripya sahi numeric Guild UID bhejein (e.g. `3053836425`):",
            parse_mode="Markdown",
        )
        return ASK_GUILD_UID

    context.user_data["guild_uid"] = guild_uid
    await update.message.reply_text(
        f"🎯 *Guild UID Saved:* `{guild_uid}`\n"
        f"🌏 *Region:* `INDIA (IND)`\n\n"
        "👾 Ab *Bot ka Name (Prefix)* kya rakhna hai? Likhein (e.g. `ANURAG`, `PRO`, `VIP`):\n"
        "*(Max 7 letters, sirf English letters/numbers)*",
        parse_mode="Markdown",
    )
    return ASK_BOT_PREFIX


async def receive_bot_prefix(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if await check_maintenance_block(update):
        return ConversationHandler.END
    user = update.effective_user
    raw_prefix = update.message.text.strip()
    clean_prefix = "".join(c for c in raw_prefix if c.isalnum() or c == "_")[:7].upper() or "ANURAG"
    guild_uid = context.user_data.get("guild_uid")
    context.user_data["credit_deducted"] = False

    # Send initial live progress card
    progress_msg = await update.message.reply_text(
        "⚙️ *LIVE BOT DEPLOYMENT STARTING...*\n"
        "━━━━━━━━━━━━━━━━━━━━━━\n"
        f"🏰 *Guild UID:* `{guild_uid}` | *Prefix:* `{clean_prefix}`\n"
        "📊 *Progress:* `[■□□□□□□□□□] 10%`\n\n"
        "⏳ Bot 1/4: _Generating account..._\n"
        "⬜ Bot 2/4: _Waiting in queue..._\n"
        "⬜ Bot 3/4: _Waiting in queue..._\n"
        "⬜ Bot 4/4: _Waiting in queue..._\n"
        "━━━━━━━━━━━━━━━━━━━━━━\n"
        "📡 *Status:* 1–2 min wait karein, 4 bots create hote hi notification aa jayega!",
        parse_mode="Markdown",
    )

    squad_id = dashboard.launch_squad_task(
        clan_id=guild_uid,
        region="IND",
        matches=0,
        prefix=clean_prefix,
        operator=f"TG:{user.id}",
        tg_user_id=user.id,
        tg_user_name=user.full_name,
        progress_msg_id=progress_msg.message_id,
    )

    try:
        await context.bot.send_message(
            chat_id=int(ADMIN_ID),
            text=(
                f"⚔️ *NEW SQUAD LAUNCHED*\n"
                f"• Squad: `{squad_id}`\n"
                f"• User: *{user.full_name}* (`{user.id}`)\n"
                f"• Guild: `{guild_uid}` | Prefix: `{clean_prefix}`"
            ),
            parse_mode="Markdown",
        )
    except Exception:
        pass

    return ConversationHandler.END


async def cancel_conversation(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if context.user_data.get("credit_deducted"):
        update_user_credits(user.id, 1)
        context.user_data["credit_deducted"] = False
        note = "✅ Process cancelled & *1 Credit* wapas aapke account mein refund kar diya gaya hai."
    else:
        note = "❌ Process cancelled."

    await update.message.reply_text(
        note,
        reply_markup=main_menu_keyboard(user.id),
        parse_mode="Markdown",
    )
    return ConversationHandler.END


# ═══════════════ MY BOTS & GLORY (USER ISOLATED + STOP & RESUME) ═══════════════
async def menu_my_bots(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if await check_maintenance_block(update):
        return
    query = update.callback_query
    user_id = query.from_user.id

    if query.data == "refresh_my_bots":
        await query.answer("Refreshing live glory...")
        for sid, sq in list(dashboard.active_squads.items()):
            if str(sq.get("tg_user_id")) == str(user_id):
                await dashboard.refresh_glory_for_squads(sid)
    else:
        await query.answer()

    my_squads = [
        sq for sq in dashboard.active_squads.values()
        if str(sq.get("tg_user_id")) == str(user_id)
    ]

    if not my_squads:
        await query.edit_message_text(
            "🤖 *MY BOTS & LIVE GLORY*\n"
            "━━━━━━━━━━━━━━━━━━━━━━\n"
            "Aapka abhi koi active bot squad nahi hai.\n\n"
            "Naya squad lagane ke liye *'⚔️ Add Bot in Guild'* par click karein!",
            reply_markup=InlineKeyboardMarkup([
                [InlineKeyboardButton("⚔️ Add Bot in Guild", callback_data="menu_add_bot")],
                [InlineKeyboardButton("🔙 Main Menu", callback_data="back_home")],
            ]),
            parse_mode="Markdown",
        )
        return

    lines = ["🤖 *MY BOTS & LIVE GLORY*\n━━━━━━━━━━━━━━━━━━━━━━"]
    kb_rows = []
    for sq in my_squads:
        sid = sq.get("squad_id")
        gid = sq.get("guild_id")
        status = sq.get("status", "UNKNOWN")
        tot_glory = sq.get("total_glory", 0)
        last_sync = sq.get("last_glory_sync", "Auto-syncing...")
        players = sq.get("players", [])

        lines.append(
            f"\n⚔️ *Squad:* `{sid}` | *Guild:* `{gid}`\n"
            f"📡 *Status:* `{status}`\n"
            f"🏆 *Total Glory:* `+{tot_glory}` *(Sync: {last_sync})*"
        )
        if players:
            for idx, p in enumerate(players, 1):
                lines.append(f"   {idx}. `{p.get('name')}` — Glory: `{p.get('glory', 0)}` [{p.get('status')}]")
        else:
            lines.append("   ⏳ _1–2 min wait karein, bots create ho rahe hain..._")

        if status == "STOPPED" and len(sq.get("accounts", [])) >= 4:
            kb_rows.append([InlineKeyboardButton(f"▶️ Resume {sid}", callback_data=f"usr_resume_{sid}")])
        elif status in ("IN MATCH", "CREATING BOTS", "JOINING GUILD"):
            kb_rows.append([InlineKeyboardButton(f"⏹ Stop {sid}", callback_data=f"usr_stop_{sid}")])

    lines.append("\n🔄 _Glory har 6 minute mein auto-refresh hoti hai._")
    kb_rows.append([InlineKeyboardButton("🔄 Refresh Glory Now", callback_data="refresh_my_bots")])
    kb_rows.append([InlineKeyboardButton("⚔️ Add Another Squad", callback_data="menu_add_bot")])
    kb_rows.append([InlineKeyboardButton("🔙 Main Menu", callback_data="back_home")])

    await query.edit_message_text("\n".join(lines), reply_markup=InlineKeyboardMarkup(kb_rows), parse_mode="Markdown")


async def user_squad_toggle(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if await check_maintenance_block(update):
        return
    query = update.callback_query
    user_id = query.from_user.id
    parts = query.data.split("_")
    act = parts[1]
    sid = parts[2]

    sq = dashboard.active_squads.get(sid)
    if not sq or str(sq.get("tg_user_id")) != str(user_id):
        return await query.answer("❌ Squad not found!", show_alert=True)

    if act == "stop":
        dashboard.stop_squad_by_id(sid)
        await query.answer(f"⏹ {sid} Stopped!", show_alert=True)
    elif act == "resume":
        ok, msg = await dashboard.resume_squad_by_id(sid)
        await query.answer(f"▶️ {msg}" if ok else f"❌ {msg}", show_alert=True)

    await menu_my_bots(update, context)


async def menu_profile(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if await check_maintenance_block(update):
        return
    query = update.callback_query
    await query.answer()
    u_data, _, _ = get_or_create_tg_user(query.from_user)
    my_count = sum(1 for sq in dashboard.active_squads.values() if str(sq.get("tg_user_id")) == str(query.from_user.id))

    text = (
        "👤 *YOUR ACCOUNT PROFILE*\n"
        "━━━━━━━━━━━━━━━━━━━━━━\n"
        f"• *Name:* {u_data['name']}\n"
        f"• *Telegram ID:* `{u_data['id']}`\n"
        f"• *Available Credits:* `{u_data.get('credits', 0)}`\n"
        f"• *Available Diamonds:* `{u_data.get('diamonds', 0)} 💎`\n"
        f"• *Total Credits Bought:* `{u_data.get('total_purchased', 0)}`\n"
        f"• *Friends Invited:* `{u_data.get('referrals_count', 0)}`\n"
        f"• *Your Active Squads:* `{my_count}`\n"
        f"• *Joined:* `{u_data.get('joined_at', 'N/A')}`"
    )
    await query.edit_message_text(
        text,
        reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Main Menu", callback_data="back_home")]]),
        parse_mode="Markdown",
    )


async def menu_refer(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if await check_maintenance_block(update):
        return
    query = update.callback_query
    await query.answer()
    u_data, _, _ = get_or_create_tg_user(query.from_user)
    st = get_bot_settings()
    ref_reward = int(st.get("refer_diamonds", 2))
    bot_me = await context.bot.get_me()
    ref_link = f"https://t.me/{bot_me.username}?start=ref_{query.from_user.id}"

    text = (
        "🎁 *REFER & EARN DIAMONDS (💎)*\n"
        "━━━━━━━━━━━━━━━━━━━━━━\n"
        f"• *Per Refer Reward:* `+{ref_reward} Diamond(s)`\n"
        f"• *Exchange Rate:* `{DIAMONDS_PER_CREDIT} Diamonds = 1 Credit`\n"
        f"• *Your Diamonds:* `{u_data.get('diamonds', 0)} 💎`\n"
        f"• *Total Friends Invited:* `{u_data.get('referrals_count', 0)}`\n\n"
        f"🔗 *Your Referral Link:*\n`{ref_link}`"
    )
    share_url = f"https://t.me/share/url?url={urllib.parse.quote(ref_link)}&text={urllib.parse.quote('Apne Free Fire Guild mein 10k-20k Glory badhane ke liye Gaurav Glory Bot join karo!')}"
    await query.edit_message_text(
        text,
        reply_markup=InlineKeyboardMarkup([
            [InlineKeyboardButton("🚀 Share Link with Friends", url=share_url)],
            [InlineKeyboardButton("🔄 Exchange 💎 to Credit", callback_data="menu_exchange")],
            [InlineKeyboardButton("🔙 Main Menu", callback_data="back_home")],
        ]),
        parse_mode="Markdown",
    )


async def menu_help(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if await check_maintenance_block(update):
        return
    query = update.callback_query
    await query.answer()
    text = (
        "📖 *ANURAG SINGH GLORY BOT — GUIDE*\n"
        "━━━━━━━━━━━━━━━━━━━━━━\n"
        "1️⃣ *Auto-Payment Credit:* ₹30 (1 Credit) ya ₹130 (5 Credits) QR par exact amount pay karein aur **1–2 min wait karein** — credit auto-add ho jayega.\n"
        "2️⃣ *Guild Settings Default Karein:* Guild UID dene se pehle **Approval Method: Auto (Approve ON)** aur **War / Level / BR / CS Rank sab Default** kar dein.\n"
        "3️⃣ *1–2 Min Bot Creation:* Squad launch karte hi live progress bar dikhega aur 4 bots bante hi notification aayega.\n"
        "4️⃣ *Diamonds & Redeem:* Refer ya Redeem Code se Diamonds kamayein aur **30 💎 = 1 Credit** mein exchange karein!"
    )
    await query.edit_message_text(
        text,
        reply_markup=InlineKeyboardMarkup([
            [InlineKeyboardButton("💬 Contact Admin Support", url=admin_contact_url())],
            [InlineKeyboardButton("🔙 Main Menu", callback_data="back_home")],
        ]),
        parse_mode="Markdown",
    )


# ═══════════════ ADMIN MASTER CONTROL PANEL ═══════════════
async def admin_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id):
        return await update.message.reply_text("❌ Unauthorized access.")
    await send_admin_panel(update.message, edit=False)


async def admin_panel_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if not is_admin(query.from_user.id):
        return await query.answer("❌ Unauthorized", show_alert=True)
    await query.answer()
    await send_admin_panel(query.message, edit=True)


async def send_admin_panel(message, edit=False):
    tg_users = load_json(TG_USERS_FILE, {})
    st = get_bot_settings()
    maint_status = "🔴 ON (Locked)" if st.get("maintenance") else "🟢 OFF (Active)"
    ref_diamonds = int(st.get("refer_diamonds", 2))
    total_squads = len(dashboard.active_squads)
    running_squads = sum(1 for s in dashboard.active_squads.values() if s.get("status") == "IN MATCH")

    text = (
        "👑 *ADMIN MASTER CONTROL PANEL*\n"
        "━━━━━━━━━━━━━━━━━━━━━━\n"
        f"👥 *Total Bot Users:* `{len(tg_users)}`\n"
        f"⚔️ *Total Squads:* `{total_squads}` (`{running_squads}` In Match)\n"
        f"🎁 *Refer Reward:* `{ref_diamonds} Diamond(s) / invite`\n"
        f"🛠️ *Maintenance Mode:* `{maint_status}`\n"
        f"🌐 *Web Panel:* User `ANURAG` | Pass `ANURAG`\n"
        "━━━━━━━━━━━━━━━━━━━━━━\n"
        "Quick Commands:\n"
        "• `/addcredit <tg_id> <amount>`\n"
        "• `/gencode <CODE> <DIAMONDS> <USES>`\n"
        "• `/setrefdiamond <amount>`\n"
        "• `/broadcast <message>`\n"
        "• `/maint on` or `/maint off`"
    )
    maint_btn = (
        InlineKeyboardButton("🟢 Turn Maintenance OFF", callback_data="adm_maint_off")
        if st.get("maintenance")
        else InlineKeyboardButton("🔴 Turn Maintenance ON", callback_data="adm_maint_on")
    )
    kb = InlineKeyboardMarkup([
        [InlineKeyboardButton("👥 All Users (Credits & 💎)", callback_data="adm_list_users")],
        [InlineKeyboardButton("🤖 All Squads (Stop / Resume / Delete)", callback_data="adm_list_squads")],
        [
            InlineKeyboardButton("➕ Add Credit", callback_data="adm_add_credit_flow"),
            InlineKeyboardButton("🎁 Set Refer 💎", callback_data="adm_set_ref_flow"),
        ],
        [
            InlineKeyboardButton("🎟️ Generate Redeem Code", callback_data="adm_gen_code_flow"),
            InlineKeyboardButton("📢 Broadcast", callback_data="adm_broadcast_flow"),
        ],
        [maint_btn],
        [InlineKeyboardButton("🔄 Refresh All Glory Now", callback_data="adm_refresh_all")],
        [InlineKeyboardButton("🔙 Main Menu", callback_data="back_home")],
    ])
    if edit:
        await message.edit_text(text, reply_markup=kb, parse_mode="Markdown")
    else:
        await message.reply_text(text, reply_markup=kb, parse_mode="Markdown")


async def adm_toggle_maintenance(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if not is_admin(query.from_user.id):
        return await query.answer("❌ Unauthorized", show_alert=True)
    mode = query.data.split("_")[2]  # on / off
    st = get_bot_settings()
    st["maintenance"] = (mode == "on")
    save_json(SETTINGS_FILE, st)
    await query.answer(f"🛠️ Maintenance Mode {'ON' if mode == 'on' else 'OFF'}!", show_alert=True)
    await send_admin_panel(query.message, edit=True)


async def maint_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id):
        return
    if not context.args or context.args[0].lower() not in ("on", "off"):
        return await update.message.reply_text("Usage: `/maint on` or `/maint off`", parse_mode="Markdown")
    mode = context.args[0].lower() == "on"
    st = get_bot_settings()
    st["maintenance"] = mode
    save_json(SETTINGS_FILE, st)
    await update.message.reply_text(f"🛠️ Maintenance Mode is now *{'ON 🔴' if mode else 'OFF 🟢'}*.", parse_mode="Markdown")


# Admin Set Refer Diamond Flow
async def adm_set_ref_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if not is_admin(query.from_user.id):
        return await query.answer("❌ Unauthorized", show_alert=True)
    await query.answer()
    st = get_bot_settings()
    await query.edit_message_text(
        f"🎁 *SET REFERRAL DIAMOND REWARD*\n\n"
        f"Current Reward: `{st.get('refer_diamonds', 2)} Diamond(s)` per invite.\n"
        f"Har ek refer par kitne Diamonds dene hain likhein (e.g. `1`, `2`, `5`):",
        parse_mode="Markdown",
    )
    return ADMIN_SET_REF_DIAMOND


async def adm_set_ref_save(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id):
        return ConversationHandler.END
    try:
        val = int(update.message.text.strip())
        if val < 0:
            raise ValueError
    except ValueError:
        await update.message.reply_text("❌ Valid positive number likhein:")
        return ADMIN_SET_REF_DIAMOND

    st = get_bot_settings()
    st["refer_diamonds"] = val
    save_json(SETTINGS_FILE, st)
    await update.message.reply_text(f"✅ Referral reward updated to *{val} Diamond(s)* per invite!", parse_mode="Markdown")
    return ConversationHandler.END


async def set_ref_diamond_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id):
        return
    if not context.args or not context.args[0].isdigit():
        return await update.message.reply_text("Usage: `/setrefdiamond <amount>`", parse_mode="Markdown")
    val = int(context.args[0])
    st = get_bot_settings()
    st["refer_diamonds"] = val
    save_json(SETTINGS_FILE, st)
    await update.message.reply_text(f"✅ Referral reward updated to *{val} Diamond(s)*!", parse_mode="Markdown")


# Admin Generate Redeem Code Flow
async def adm_gen_code_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if not is_admin(query.from_user.id):
        return await query.answer("❌ Unauthorized", show_alert=True)
    await query.answer()
    await query.edit_message_text(
        "🎟️ *GENERATE DIAMOND REDEEM CODE*\n\n"
        "Format likhein: `CODE DIAMONDS MAX_USERS`\n"
        "Example: `GAURAV15 15 20`\n"
        "*(Iska matlab: GAURAV15 code se 20 users ko 15-15 Diamonds milenge)*",
        parse_mode="Markdown",
    )
    return ADMIN_GEN_CODE_INPUT


async def adm_gen_code_save(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id):
        return ConversationHandler.END
    parts = update.message.text.strip().split()
    if len(parts) < 3 or not parts[1].isdigit() or not parts[2].isdigit():
        await update.message.reply_text("❌ Format galat hai! Example: `GAURAV15 15 20`", parse_mode="Markdown")
        return ADMIN_GEN_CODE_INPUT

    code = parts[0].upper()
    diamonds = int(parts[1])
    uses = int(parts[2])

    codes = load_json(REDEEM_CODES_FILE, {})
    codes[code] = {"diamonds": diamonds, "uses_left": uses, "claimed_by": []}
    save_json(REDEEM_CODES_FILE, codes)

    await update.message.reply_text(
        f"✅ *REDEEM CODE GENERATED!*\n"
        f"━━━━━━━━━━━━━━━━━━━━━━\n"
        f"🎟️ *Code:* `{code}`\n"
        f"💎 *Reward:* `{diamonds} Diamond(s)`\n"
        f"👥 *Max Users:* `{uses}`",
        parse_mode="Markdown",
    )
    return ConversationHandler.END


async def gencode_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id):
        return
    if len(context.args) < 3 or not context.args[1].isdigit() or not context.args[2].isdigit():
        return await update.message.reply_text("Usage: `/gencode <CODE> <DIAMONDS> <USES>`", parse_mode="Markdown")
    code = context.args[0].upper()
    diamonds = int(context.args[1])
    uses = int(context.args[2])
    codes = load_json(REDEEM_CODES_FILE, {})
    codes[code] = {"diamonds": diamonds, "uses_left": uses, "claimed_by": []}
    save_json(REDEEM_CODES_FILE, codes)
    await update.message.reply_text(f"✅ Code `{code}` created (`{diamonds} 💎` | `{uses}` uses)!", parse_mode="Markdown")


# Admin Broadcast Flow
async def adm_broadcast_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if not is_admin(query.from_user.id):
        return await query.answer("❌ Unauthorized", show_alert=True)
    await query.answer()
    await query.edit_message_text(
        "📢 *BROADCAST MESSAGE TO ALL USERS*\n\n"
        "Jo message sabhi users ko bhejna hai wo likh kar send karein (ya /cancel likhein):",
        parse_mode="Markdown",
    )
    return ADMIN_BROADCAST_MSG


async def adm_broadcast_send(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id):
        return ConversationHandler.END
    msg_text = update.message.text.strip()
    tg_users = load_json(TG_USERS_FILE, {})
    sent = 0
    for uid in tg_users.keys():
        try:
            await context.bot.send_message(
                chat_id=int(uid),
                text=f"📢 *ANNOUNCEMENT — ANURAG SINGH GLORY BOT*\n━━━━━━━━━━━━━━━━━━━━━━\n{msg_text}",
                parse_mode="Markdown",
            )
            sent += 1
            await asyncio.sleep(0.05)
        except Exception:
            pass
    await update.message.reply_text(f"✅ Broadcast delivered to `{sent}` users!", parse_mode="Markdown")
    return ConversationHandler.END


async def broadcast_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id):
        return
    if not context.args:
        return await update.message.reply_text("Usage: `/broadcast <message>`", parse_mode="Markdown")
    msg_text = " ".join(context.args).strip()
    tg_users = load_json(TG_USERS_FILE, {})
    sent = 0
    for uid in tg_users.keys():
        try:
            await context.bot.send_message(
                chat_id=int(uid),
                text=f"📢 *ANNOUNCEMENT — ANURAG SINGH GLORY BOT*\n━━━━━━━━━━━━━━━━━━━━━━\n{msg_text}",
                parse_mode="Markdown",
            )
            sent += 1
            await asyncio.sleep(0.05)
        except Exception:
            pass
    await update.message.reply_text(f"✅ Broadcast sent to `{sent}` users!", parse_mode="Markdown")


async def adm_list_users(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if not is_admin(query.from_user.id):
        return await query.answer("❌ Unauthorized", show_alert=True)
    await query.answer()

    tg_users = load_json(TG_USERS_FILE, {})
    if not tg_users:
        return await query.edit_message_text(
            "Abhi koi user registered nahi hai.",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Admin Panel", callback_data="admin_panel")]]),
        )

    lines = ["👥 *ALL REGISTERED BOT USERS*\n━━━━━━━━━━━━━━━━━━━━━━"]
    for uid, u in list(tg_users.items())[:35]:
        user_squads = [s["squad_id"] for s in dashboard.active_squads.values() if str(s.get("tg_user_id")) == str(uid)]
        sq_str = ", ".join(user_squads) if user_squads else "None"
        lines.append(
            f"• *{u.get('name')}* (`{uid}`)\n"
            f"  💳 Credits: `{u.get('credits', 0)}` | 💎 Diamonds: `{u.get('diamonds', 0)}` | ⚔️ Squads: `{sq_str}`"
        )

    await query.edit_message_text(
        "\n".join(lines),
        reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Admin Panel", callback_data="admin_panel")]]),
        parse_mode="Markdown",
    )


async def adm_list_squads(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if not is_admin(query.from_user.id):
        return await query.answer("❌ Unauthorized", show_alert=True)
    await query.answer()

    squads = list(dashboard.active_squads.values())
    if not squads:
        return await query.edit_message_text(
            "Abhi koi squad active ya saved nahi hai.",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Admin Panel", callback_data="admin_panel")]]),
        )

    lines = ["🤖 *ALL USERS SQUADS & BOT DETAILS*\n━━━━━━━━━━━━━━━━━━━━━━"]
    kb_rows = []
    for sq in squads[:12]:
        sid = sq.get("squad_id")
        owner_name = sq.get("tg_user_name") or sq.get("operator", "Web")
        owner_id = sq.get("tg_user_id") or "Web"
        gid = sq.get("guild_id")
        status = sq.get("status")
        glory = sq.get("total_glory", 0)
        bot_names = ", ".join(p.get("name", "?") for p in sq.get("players", [])) or "Creating..."

        lines.append(
            f"\n🆔 *{sid}* | Guild: `{gid}` | Status: `{status}`\n"
            f"👤 Owner: *{owner_name}* (`{owner_id}`)\n"
            f"🏆 Glory: `+{glory}`\n"
            f"👾 Bots: `{bot_names}`"
        )
        toggle_btn = (
            InlineKeyboardButton(f"▶️ Resume {sid}", callback_data=f"adm_resume_{sid}")
            if status == "STOPPED"
            else InlineKeyboardButton(f"⏹ Stop {sid}", callback_data=f"adm_stop_{sid}")
        )
        kb_rows.append([
            toggle_btn,
            InlineKeyboardButton(f"🗑 Delete {sid}", callback_data=f"adm_del_{sid}"),
        ])

    kb_rows.append([InlineKeyboardButton("🔙 Admin Panel", callback_data="admin_panel")])
    await query.edit_message_text("\n".join(lines), reply_markup=InlineKeyboardMarkup(kb_rows), parse_mode="Markdown")


async def adm_squad_action(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if not is_admin(query.from_user.id):
        return await query.answer("❌ Unauthorized", show_alert=True)

    parts = query.data.split("_")
    act = parts[1]
    sid = parts[2]

    if act == "stop":
        ok = dashboard.stop_squad_by_id(sid)
        await query.answer(f"⏹ {sid} Stopped!" if ok else "Not found", show_alert=True)
    elif act == "resume":
        ok, msg = await dashboard.resume_squad_by_id(sid)
        await query.answer(f"▶️ {msg}" if ok else f"❌ {msg}", show_alert=True)
    elif act == "del":
        ok = dashboard.delete_squad_by_id(sid)
        await query.answer(f"🗑 {sid} Permanently Deleted!" if ok else "Not found", show_alert=True)

    await adm_list_squads(update, context)


async def adm_refresh_all(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if not is_admin(query.from_user.id):
        return await query.answer("❌ Unauthorized", show_alert=True)
    await query.answer("Refreshing glory for all squads...")
    cnt = await dashboard.refresh_glory_for_squads()
    await query.answer(f"✅ Updated {cnt} squad(s)!", show_alert=True)


async def adm_add_credit_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if not is_admin(query.from_user.id):
        return await query.answer("❌ Unauthorized", show_alert=True)
    await query.answer()
    await query.edit_message_text(
        "➕ *ADD CREDIT TO USER*\n\nUser ki *Telegram ID* bhejein (ya /cancel likhein):",
        parse_mode="Markdown",
    )
    return ADMIN_ADD_CREDIT_ID


async def adm_add_credit_uid(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id):
        return ConversationHandler.END
    txt = update.message.text.strip()
    if not txt.isdigit():
        await update.message.reply_text("❌ Numeric Telegram ID bhejein:")
        return ADMIN_ADD_CREDIT_ID
    context.user_data["adm_target_uid"] = int(txt)
    await update.message.reply_text(
        f"🆔 Target User: `{txt}`\nAb kitne credits add karne hain likhein (e.g. `1` ya `5`):",
        parse_mode="Markdown",
    )
    return ADMIN_ADD_CREDIT_AMT


async def adm_add_credit_amt(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id):
        return ConversationHandler.END
    try:
        amt = int(update.message.text.strip())
    except ValueError:
        await update.message.reply_text("❌ Valid number likhein:")
        return ADMIN_ADD_CREDIT_AMT

    target_uid = context.user_data.get("adm_target_uid")
    new_bal = update_user_credits(target_uid, amt, purchased_add=max(0, amt))
    await update.message.reply_text(
        f"✅ User `{target_uid}` ko `{amt:+d}` credit update kar diya gaya.\n💰 New Balance: `{new_bal}`",
        parse_mode="Markdown",
    )
    try:
        await context.bot.send_message(
            chat_id=target_uid,
            text=f"🎁 Admin ne aapke account mein *+{amt} Credit(s)* add kiye hain!\n💰 New Balance: `{new_bal}`",
            parse_mode="Markdown",
        )
    except Exception:
        pass
    return ConversationHandler.END


async def add_credit_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id):
        return await update.message.reply_text("❌ Unauthorized.")
    if len(context.args) < 2:
        return await update.message.reply_text("Usage: `/addcredit <telegram_id> <amount>`", parse_mode="Markdown")
    try:
        target_uid = int(context.args[0].strip())
        amount = int(context.args[1].strip())
    except ValueError:
        return await update.message.reply_text("❌ ID aur Amount numeric honi chahiye.")

    new_bal = update_user_credits(target_uid, amount, purchased_add=max(0, amount))
    await update.message.reply_text(f"✅ User `{target_uid}` updated! New Balance: `{new_bal}`", parse_mode="Markdown")


def build_application(token: str, admin_id: int):
    global BOT_TOKEN, ADMIN_ID
    BOT_TOKEN = token
    ADMIN_ID = int(admin_id)
    application = ApplicationBuilder().token(BOT_TOKEN).build()

    dashboard.set_tg_bot(application.bot)

    conv_handler = ConversationHandler(
        entry_points=[
            CallbackQueryHandler(confirm_use_1_credit, pattern="^confirm_use_1_credit$"),
            CallbackQueryHandler(menu_redeem, pattern="^menu_redeem$"),
            CallbackQueryHandler(adm_add_credit_start, pattern="^adm_add_credit_flow$"),
            CallbackQueryHandler(adm_set_ref_start, pattern="^adm_set_ref_flow$"),
            CallbackQueryHandler(adm_gen_code_start, pattern="^adm_gen_code_flow$"),
            CallbackQueryHandler(adm_broadcast_start, pattern="^adm_broadcast_flow$"),
        ],
        states={
            ASK_GUILD_UID: [MessageHandler(filters.TEXT & ~filters.COMMAND, receive_guild_uid)],
            ASK_BOT_PREFIX: [MessageHandler(filters.TEXT & ~filters.COMMAND, receive_bot_prefix)],
            ASK_REDEEM_CODE: [MessageHandler(filters.TEXT & ~filters.COMMAND, receive_redeem_code)],
            ADMIN_ADD_CREDIT_ID: [MessageHandler(filters.TEXT & ~filters.COMMAND, adm_add_credit_uid)],
            ADMIN_ADD_CREDIT_AMT: [MessageHandler(filters.TEXT & ~filters.COMMAND, adm_add_credit_amt)],
            ADMIN_SET_REF_DIAMOND: [MessageHandler(filters.TEXT & ~filters.COMMAND, adm_set_ref_save)],
            ADMIN_GEN_CODE_INPUT: [MessageHandler(filters.TEXT & ~filters.COMMAND, adm_gen_code_save)],
            ADMIN_BROADCAST_MSG: [MessageHandler(filters.TEXT & ~filters.COMMAND, adm_broadcast_send)],
        },
        fallbacks=[
            CommandHandler("cancel", cancel_conversation),
            CommandHandler("start", start_cmd),
        ],
        per_message=False,
    )

    application.add_handler(CommandHandler("start", start_cmd))
    application.add_handler(CommandHandler("admin", admin_cmd))
    application.add_handler(CommandHandler("addcredit", add_credit_cmd))
    application.add_handler(CommandHandler("gencode", gencode_cmd))
    application.add_handler(CommandHandler("setrefdiamond", set_ref_diamond_cmd))
    application.add_handler(CommandHandler("broadcast", broadcast_cmd))
    application.add_handler(CommandHandler("maint", maint_cmd))

    application.add_handler(conv_handler)

    application.add_handler(CallbackQueryHandler(back_to_home, pattern="^back_home$"))
    application.add_handler(CallbackQueryHandler(menu_buy_credit, pattern="^menu_buy_credit$"))
    application.add_handler(CallbackQueryHandler(handle_buy_package, pattern="^buy_pkg_"))
    application.add_handler(CallbackQueryHandler(menu_exchange, pattern="^menu_exchange$"))
    application.add_handler(CallbackQueryHandler(do_exchange_credit, pattern="^do_exchange_1$"))
    application.add_handler(CallbackQueryHandler(menu_add_bot, pattern="^menu_add_bot$"))
    application.add_handler(CallbackQueryHandler(menu_my_bots, pattern="^(menu_my_bots|refresh_my_bots)$"))
    application.add_handler(CallbackQueryHandler(user_squad_toggle, pattern="^usr_(stop|resume)_"))
    application.add_handler(CallbackQueryHandler(menu_profile, pattern="^menu_profile$"))
    application.add_handler(CallbackQueryHandler(menu_refer, pattern="^menu_refer$"))
    application.add_handler(CallbackQueryHandler(menu_help, pattern="^menu_help$"))

    application.add_handler(CallbackQueryHandler(admin_panel_cb, pattern="^admin_panel$"))
    application.add_handler(CallbackQueryHandler(adm_toggle_maintenance, pattern="^adm_maint_(on|off)$"))
    application.add_handler(CallbackQueryHandler(adm_list_users, pattern="^adm_list_users$"))
    application.add_handler(CallbackQueryHandler(adm_list_squads, pattern="^adm_list_squads$"))
    application.add_handler(CallbackQueryHandler(adm_squad_action, pattern="^adm_(stop|resume|del)_"))
    application.add_handler(CallbackQueryHandler(adm_refresh_all, pattern="^adm_refresh_all$"))

    async def error_handler(update, context):
        print(f"[TG-NET] Temporary connection retry: {context.error}")

    application.add_error_handler(error_handler)
    return application


if __name__ == "__main__":
    print("Please run python start.py; it starts dashboard and Telegram bot together.")
