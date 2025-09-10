import logging
import random
import sqlite3
from typing import List, Dict
from telegram import Update, InlineKeyboardMarkup, InlineKeyboardButton
from telegram.ext import (
    Application, CommandHandler, MessageHandler, CallbackQueryHandler, ContextTypes, filters
)
from telegram.error import TelegramError, BadRequest

# ---------------- Database ----------------
conn = sqlite3.connect("bot.db", check_same_thread=False)
cursor = conn.cursor()
cursor.execute("CREATE TABLE IF NOT EXISTS users (id INTEGER PRIMARY KEY, username TEXT, balance INTEGER)")
cursor.execute("CREATE TABLE IF NOT EXISTS bets (id INTEGER PRIMARY KEY AUTOINCREMENT, amount INTEGER, creator_id INTEGER, joiner_id INTEGER, status TEXT)")
cursor.execute("CREATE TABLE IF NOT EXISTS referrals (id INTEGER PRIMARY KEY AUTOINCREMENT, inviter_id INTEGER, invitee_id INTEGER)")
conn.commit()

# ---------------- Constants ----------------
OWNER_ID = 6370820075
COIN_PRICE = 25
INITIAL_BALANCE = 8
BONUS_PERCENT = 100
FEE_PERCENT = 2
REFERRAL_BONUS = 10
SHOP_CHANNEL = "@Sefareshatsin"
FORCE_CHANNELS = [
    {"name": "@shartbandimahdi", "link": "https://t.me/shartbandimahdi"},
    {"name": "@Sefareshatsin", "link": "https://t.me/Sefareshatsin"},
    {"name": "-1002679576872", "link": "https://t.me/+qOcQU5v6lK41NTA0"},
]
PENDING_REFS = {}  # user_id -> inviter_id

# ---------------- Utils ----------------
def get_balance(user_id, username):
    cursor.execute("SELECT balance FROM users WHERE id=?", (user_id,))
    row = cursor.fetchone()
    if row:
        return row[0]
    else:
        cursor.execute("INSERT INTO users (id, username, balance) VALUES (?, ?, ?)", (user_id, username, INITIAL_BALANCE))
        conn.commit()
        return INITIAL_BALANCE

def update_balance(user_id, amount):
    bal = get_balance(user_id, "")
    cursor.execute("UPDATE users SET balance=? WHERE id=?", (bal + amount, user_id))
    conn.commit()

def get_username(user_id):
    cursor.execute("SELECT username FROM users WHERE id=?", (user_id,))
    row = cursor.fetchone()
    return f"@{row[0]}" if row and row[0] else str(user_id)

def coin_to_toman(coins: int) -> str:
    toman = coins * COIN_PRICE
    return f"{toman:,} تومان"

# ---------------- Force Subscribe ----------------
async def check_subscription(bot, user_id):
    not_joined = []
    for ch in FORCE_CHANNELS:
        try:
            member = await bot.get_chat_member(ch["name"], user_id)
            if member.status in ["left", "kicked"]:
                not_joined.append(ch)
        except BadRequest:
            not_joined.append(ch)
    return not_joined

async def force_sub_message(bot, chat_id: int, not_joined: List[Dict[str, str]]):
    keyboard = []
    for ch in not_joined:
        keyboard.append([InlineKeyboardButton(f"📢 عضویت در {ch['name']}", url=ch["link"])])
    keyboard.append([InlineKeyboardButton("✅ بررسی عضویت", callback_data="check_sub")])
    await bot.send_message(
        chat_id,
        "⚠️ برای استفاده از ربات باید ابتدا در کانال‌های زیر عضو شوید:",
        reply_markup=InlineKeyboardMarkup(keyboard)
    )

async def check_sub_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    user = query.from_user
    not_joined = await check_subscription(context.bot, user.id)
    if not_joined:
        await query.answer("❌ هنوز عضو نشدی!", show_alert=True)
    else:
        if user.id in PENDING_REFS:
            inviter_id = PENDING_REFS.pop(user.id)
            cursor.execute("SELECT * FROM referrals WHERE invitee_id=?", (user.id,))
            if not cursor.fetchone():
                cursor.execute("INSERT INTO referrals (inviter_id, invitee_id) VALUES (?, ?)", (inviter_id, user.id))
                conn.commit()
                update_balance(inviter_id, REFERRAL_BONUS)
        await query.message.edit_text("✅ عضویت شما تایید شد! دوباره /start بزنید.")

# ---------------- Commands ----------------
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.message.from_user
    args = context.args
    get_balance(user.id, user.username)
    
    # Referral arg
    if args:
        try:
            inviter_id = int(args[0])
            if inviter_id != user.id:
                PENDING_REFS[user.id] = inviter_id
        except:
            pass

    # Force sub
    not_joined = await check_subscription(context.bot, user.id)
    if not_joined:
        await force_sub_message(context.bot, update.effective_chat.id, not_joined)
        return

    # Save referral after join
    if user.id in PENDING_REFS:
        inviter_id = PENDING_REFS.pop(user.id)
        cursor.execute("SELECT * FROM referrals WHERE invitee_id=?", (user.id,))
        if not cursor.fetchone():
            cursor.execute("INSERT INTO referrals (inviter_id, invitee_id) VALUES (?, ?)", (inviter_id, user.id))
            conn.commit()
            update_balance(inviter_id, REFERRAL_BONUS)

    keyboard = [
        [InlineKeyboardButton("👤 پروفایل", callback_data="profile"),
         InlineKeyboardButton("👥 سکه رایگان", callback_data="referral")],
        [InlineKeyboardButton("💰 خرید سین", callback_data="shop_sin"),
         InlineKeyboardButton("💎 خرید گلد هایرایز", callback_data="shop_gold")]
    ]
    await update.message.reply_text(
        "🤖 سلام!\nمن ربات شرط‌بندی سکه هستم. 🎲\n\nاز دکمه‌ها برای ادامه استفاده کنید:",
        reply_markup=InlineKeyboardMarkup(keyboard)
    )

# ---------------- Menu Callbacks ----------------
async def menu_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    user = query.from_user

    # Force sub check
    not_joined = await check_subscription(context.bot, user.id)
    if not_joined:
        try: await query.message.delete()
        except: pass
        await force_sub_message(context.bot, query.message.chat_id, not_joined)
        return

    if query.data == "profile":
        bal = get_balance(user.id, user.username)
        cursor.execute("SELECT COUNT(*) FROM referrals WHERE inviter_id=?", (user.id,))
        referrals_count = cursor.fetchone()[0]
        total_referral_bonus = referrals_count * REFERRAL_BONUS
        await query.edit_message_text(
            f"📄 پروفایل شما:\n\n"
            f"🆔 آیدی: {user.id}\n"
            f"💰 موجودی: {bal} سکه\n"
            f"💵 معادل: {coin_to_toman(bal)}\n"
            f"👥 تعداد دعوت‌ها: {referrals_count}\n"
            f"🎁 مجموع جایزه رفرال: {total_referral_bonus} سکه"
        )
    elif query.data == "referral":
        await query.edit_message_text(
            f"🌟 لینک دعوت شما:\n\n"
            f"https://t.me/Testsekebot?start={user.id}\n\n"
            f"هر کاربری که با این لینک وارد شود، {REFERRAL_BONUS} سکه به شما اضافه می‌شود!"
        )

# ---------------- Shop ----------------
SIN_PACKS = {
    "buy_100": (100, 500),
    "buy_200": (200, 1000),
    "buy_500": (500, 2500),
    "buy_1000": (1000, 5000),
    "buy_2000": (2000, 10000),
    "buy_3000": (3000, 15000)
}
GOLD_PACKS = {
    "buy_gold_20": (20, 200),
    "buy_gold_40": (40, 400),
    "buy_gold_60": (60, 600),
    "buy_gold_80": (80, 800),
    "buy_gold_100": (100, 1000)
}

async def shop_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    user = query.from_user
    data = query.data

    if data == "back":
        keyboard = [
            [InlineKeyboardButton("👤 پروفایل", callback_data="profile"),
             InlineKeyboardButton("👥 سکه رایگان", callback_data="referral")],
            [InlineKeyboardButton("💰 خرید سین", callback_data="shop_sin"),
             InlineKeyboardButton("💎 خرید گلد هایرایز", callback_data="shop_gold")]
        ]
        await query.edit_message_text("🤖 منوی اصلی:", reply_markup=InlineKeyboardMarkup(keyboard))
        return

    if data == "shop_sin":
        keyboard = [[InlineKeyboardButton(f"{s} سین - {p} سکه", callback_data=key)] for key, (s, p) in SIN_PACKS.items()]
        keyboard.append([InlineKeyboardButton("🔙 بازگشت", callback_data="back")])
        await query.edit_message_text("💎 فروشگاه سین:\n\nبسته مورد نظر خود را انتخاب کنید:", reply_markup=InlineKeyboardMarkup(keyboard))
        return

    if data == "shop_gold":
        keyboard = [[InlineKeyboardButton(f"{g} گلد - {p} سکه", callback_data=f"buy_gold_{g}")] for g, p in [(20, 200), (40, 400), (60, 600), (80, 800), (100, 1000)]]
        keyboard.append([InlineKeyboardButton("🔙 بازگشت", callback_data="back")])
        await query.edit_message_text("💎 فروشگاه گلد:\n\nبسته مورد نظر خود را انتخاب کنید:", reply_markup=InlineKeyboardMarkup(keyboard))
        return

    if data in SIN_PACKS:
        sin_count, price = SIN_PACKS[data]
        balance = get_balance(user.id, user.username)
        if balance < price:
            await query.answer(f"⚠️ موجودی شما برای خرید {sin_count} سین کافی نیست!", show_alert=True)
            return
        context.user_data["pending_purchase"] = (sin_count, price)
        await query.edit_message_text(
            f"💰 شما قصد خرید {sin_count} سین به قیمت {price} سکه دارید.\n\n"
            f"لطفا لینک پست مورد نظر خود را ارسال کنید."
        )
        return

    if data.startswith("buy_gold_"):
        gold_count, price = GOLD_PACKS.get(data, (0, 0))
        balance = get_balance(user.id, user.username)
        if balance < price:
            await query.answer(f"⚠️ موجودی شما برای خرید {gold_count} گلد کافی نیست!", show_alert=True)
            return
        context.user_data["pending_gold"] = (gold_count, price)
        await query.edit_message_text(
            f"💰 شما قصد خرید {gold_count} گلد به قیمت {price} سکه دارید.\n\n"
            f"لطفا آیدی بازی خود را ارسال کنید."
        )
        return

# ---------------- Receive Links & IDs ----------------
async def private_text_router(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.message.from_user
    if "pending_gold" in context.user_data:
        game_id = update.message.text.strip()
        gold_count, price = context.user_data["pending_gold"]
        balance = get_balance(user.id, user.username)
        if balance < price:
            await update.message.reply_text(f"⚠️ موجودی شما برای خرید {gold_count} گلد کافی نیست!")
            context.user_data.pop("pending_gold")
            return
        update_balance(user.id, -price)
        await context.bot.send_message(
            SHOP_CHANNEL,
            f"📌 سفارش جدید گلد:\n\n"
            f"👤 کاربر: {get_username(user.id)}\n"
            f"💎 تعداد گلد: {gold_count}\n"
            f"🎮 آیدی بازی: {game_id}\n"
            f"⏳ وضعیت: درحال انجام"
        )
        await update.message.reply_text(f"✅ برداشت {price} سکه موفقیت‌آمیز بود و {gold_count} گلد شما در حال انجام است. @sefareshatsin")
        context.user_data.pop("pending_gold")
        return
    if "pending_purchase" in context.user_data:
        sin_count, price = context.user_data["pending_purchase"]
        link = update.message.text.strip()
        balance = get_balance(user.id, user.username)
        if balance < price:
            await update.message.reply_text(f"⚠️ موجودی شما برای خرید {sin_count} سین کافی نیست!")
            context.user_data.pop("pending_purchase")
            return
        update_balance(user.id, -price)
        await update.message.reply_text(f"✅ سفارش شما ثبت شد! {price} سکه کسر شد و {sin_count} سین در حال انجام است. @sefaresharsin")
        await context.bot.send_message(
            SHOP_CHANNEL,
            f"📌 سفارش جدید سین:\n\n"
            f"👤 کاربر: {get_username(user.id)}\n"
            f"💎 تعداد سین: {sin_count}\n"
            f"🔗 لینک پست: {link}\n"
            f"⏳ وضعیت: درحال انجام"
        )
        context.user_data.pop("pending_purchase")
        return

# ---------------- Group Text Commands ----------------
async def group_text_router(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg = update.message.text.strip()
    user = update.message.from_user

    # موجودی
    if msg == "موجودی":
        bal = get_balance(user.id, user.username)
        await update.message.reply_text(
            f"🚀 موجودی شما:\n\n🆔 آیدی : {user.id}\n💰 سکه : {bal}\n💵 معادل : {coin_to_toman(bal)}"
        )
        return

    # شرط‌بندی
    if msg.startswith("شرطبندی "):
        try:
            amount = int(msg.split()[1])
        except:
            await update.message.reply_text("⚠️ لطفا مقدار درست وارد کنید. مثال: شرطبندی 20")
            return
        if amount < 10:
            await update.message.reply_text("⚠️ حداقل مقدار شرطبندی *۱۰ سکه* است!", parse_mode="Markdown")
            return
        balance = get_balance(user.id, user.username)
        if balance < amount:
            await update.message.reply_text("❌ موجودی شما کافی نیست!")
            return
        cursor.execute("INSERT INTO bets (amount, creator_id, joiner_id, status) VALUES (?, ?, ?, ?)", (amount, user.id, None, "open"))
        conn.commit()
        bet_id = cursor.lastrowid
        keyboard = [[
            InlineKeyboardButton("✅ پیوستن", callback_data=f"join_{bet_id}"),
            InlineKeyboardButton("❌ لغو شرط", callback_data=f"cancel_{bet_id}")
        ]]
        await update.message.reply_text(
            f"🎲 شرط‌بندی جدید ایجاد شد!\n\n👤 سازنده: {get_username(user.id)}\n💰 مبلغ: {amount} سکه ({coin_to_toman(amount)})\n\n👇 برای ادامه انتخاب کنید:",
            reply_markup=InlineKeyboardMarkup(keyboard)
        )
        return

    # ارسال (فقط مالک)
    if msg.startswith("ارسال "):
        if user.id != OWNER_ID:
            return
        if update.message.reply_to_message is None:
            await update.message.reply_text("⚠️ باید روی پیام کاربر ریپلای کنید.")
            return
        try:
            amount = int(msg.split()[1])
        except:
            await update.message.reply_text("⚠️ مقدار درست وارد کنید. مثال: ارسال 50")
            return
        target = update.message.reply_to_message.from_user
        update_balance(target.id, amount)
        await update.message.reply_text(f"✅ {amount} سکه ({coin_to_toman(amount)}) به {get_username(target.id)} اضافه شد.")
        return

    # کسر (فقط مالک)
    if msg.startswith("کسر "):
        if user.id != OWNER_ID:
            return
        if update.message.reply_to_message is None:
            await update.message.reply_text("⚠️ باید روی پیام کاربر ریپلای کنید.")
            return
        try:
            amount = int(msg.split()[1])
        except:
            await update.message.reply_text("⚠️ مقدار درست وارد کنید. مثال: کسر 50")
            return
        target = update.message.reply_to_message.from_user
        update_balance(target.id, -amount)
        await update.message.reply_text(f"❌ {amount} سکه ({coin_to_toman(amount)}) از {get_username(target.id)} کسر شد.")
        return

    # انتقال (برای همه)
    if msg.startswith("انتقال "):
        if update.message.reply_to_message is None:
            await update.message.reply_text("⚠️ باید روی پیام کاربر ریپلای کنید.")
            return
        try:
            amount = int(msg.split()[1])
            if amount <= 0:
                raise ValueError
        except:
            await update.message.reply_text("⚠️ مقدار درست وارد کنید. مثال: انتقال 50")
            return
        sender = update.message.from_user
        receiver = update.message.reply_to_message.from_user
        sender_balance = get_balance(sender.id, sender.username)
        if sender_balance < amount:
            await update.message.reply_text(f"❌ موجودی شما کافی نیست! شما {sender_balance} سکه دارید.")
            return
        fee = amount * FEE_PERCENT // 100
        received_amount = amount - fee
        update_balance(sender.id, -amount)
        update_balance(receiver.id, received_amount)
        await update.message.reply_text(
            f"\b✨ انتقال سکه انجام شد! ✨\b\n\n"
            f"🔹 انتقال‌دهنده: {get_username(sender.id)}\n"
            f"🔹 دریافت‌کننده: {get_username(receiver.id)}\n"
            f"💰 مبلغ انتقال: {amount} سکه\n"
            f"💵 دریافتی بعد از کارمزد: {received_amount} سکه"
        )
        return

    # کاربران (فقط مالک)
    if msg == "کاربران":
        if user.id != OWNER_ID:
            await update.message.reply_text("❌ شما اجازه دسترسی به این دستور را ندارید!")
            return
        cursor.execute("SELECT id, username, balance FROM users ORDER BY balance DESC")
        users = cursor.fetchall()
        if not users:
            await update.message.reply_text("⚠️ هنوز کاربری ثبت نشده است.")
            return
        text = "📋 لیست کاربران و موجودی‌ها:\n\n"
        for user_id, username, balance in users:
            user_display = f"@{username}" if username else str(user_id)
            text += f"🆔 {user_display}\n💰 موجودی: {balance} سکه ({coin_to_toman(balance)})\n\n"
        await update.message.reply_text(text)
        return

# ---------------- Callbacks شرط‌بندی ----------------
async def button_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    data = query.data.split("_")
    if len(data) == 1:
        await menu_handler(update, context)
        return
    action, bet_id = data[0], int(data[1])
    cursor.execute("SELECT amount, creator_id, joiner_id, status FROM bets WHERE id=?", (bet_id,))
    bet = cursor.fetchone()
    if not bet:
        await query.edit_message_text("❌ شرط یافت نشد.")
        return
    amount, creator_id, joiner_id, status = bet
    user = query.from_user
    if action == "cancel":
        if user.id == creator_id and status == "open":
            cursor.execute("UPDATE bets SET status='canceled' WHERE id=?", (bet_id,))
            conn.commit()
            await query.edit_message_text("🚫 شرط لغو شد.")
        else:
            await query.answer("⚠️ نمی‌توانید این شرط را لغو کنید!", show_alert=True)
        return
    if action == "join":
        if user.id == creator_id:
            await query.answer("⚠️ نمی‌توانید روی شرط خودتان بزنید!", show_alert=True)
            return
        if status != "open":
            await query.answer("❌ این شرط دیگر باز نیست!", show_alert=True)
            return
        balance = get_balance(user.id, user.username)
        if balance < amount:
            await query.answer(f"⚠️ موجودی شما ({balance} سکه) برای این شرط ({amount} سکه) کافی نیست!", show_alert=True)
            return
        cursor.execute("UPDATE bets SET joiner_id=?, status='closed' WHERE id=?", (user.id, bet_id))
        conn.commit()
        winner = random.choice([creator_id, user.id])
        loser = creator_id if winner == user.id else user.id
        bonus = amount * BONUS_PERCENT // 100
        fee = bonus * FEE_PERCENT // 100
        total_win = amount + (bonus - fee)
        update_balance(winner, total_win)
        update_balance(loser, -amount)
        await query.edit_message_text(
            f"🏆 نتیجه شرط‌بندی {amount} سکه‌ای ({coin_to_toman(amount)}):\n\n"
            f"🎉 برنده: {get_username(winner)}\n"
            f"😞 بازنده: {get_username(loser)}\n"
            f"💰 برد شامل جایزه: {total_win} سکه\n"
            f"💸 کارمزد ۲٪ اعمال شد: {fee} سکه\n"
        )

# ---------------- Error Handler ----------------
async def error_handler(update: object, context: ContextTypes.DEFAULT_TYPE) -> None:
    logging.error("خطا در ربات:", exc_info=context.error)
    try:
        if update and hasattr(update, "message") and update.message:
            await update.message.reply_text("⚠️ نت مهدی کیریه پیامتو دوباه ارسال کن.")
    except TelegramError:
        pass

# ---------------- Main ----------------
def main():
    logging.basicConfig(format="%(asctime)s - %(name)s - %(levelname)s - %(message)s", level=logging.INFO)
    app = Application.builder().token("7960923639:AAHNxA26rLkj1XAyEigLfY71LzGO4vzP0mc").build()

    # Command handlers
    app.add_handler(CommandHandler("start", start))

    # Menu & force-sub handlers
    app.add_handler(CallbackQueryHandler(menu_handler, pattern="^(profile|referral)$"))
    app.add_handler(CallbackQueryHandler(check_sub_handler, pattern="^check_sub$"))
    app.add_handler(CallbackQueryHandler(shop_handler, pattern="^(shop_|buy_|back)"))

    # PRIVATE text router
    app.add_handler(MessageHandler(filters.ChatType.PRIVATE & filters.TEXT & ~filters.COMMAND, private_text_router))

    # GROUP text router
    app.add_handler(MessageHandler(filters.ChatType.GROUPS & filters.TEXT & ~filters.COMMAND, group_text_router))

    # Bet buttons
    app.add_handler(CallbackQueryHandler(button_handler))

    # Errors
    app.add_error_handler(error_handler)

    app.run_polling(allowed_updates=Update.ALL_TYPES, close_loop=False)

if __name__ == "__main__":
    main()
