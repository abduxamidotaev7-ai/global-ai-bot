import os
import json
import time
import threading
from datetime import date
from flask import Flask
import telebot
from telebot.types import LabeledPrice, InlineKeyboardMarkup, InlineKeyboardButton
from google import genai

app = Flask(__name__)

@app.route('/')
def home():
    return "Global Multi-Key Gemini AI Bot is running!"

def run_web():
    port = int(os.environ.get("PORT", 8080))
    app.run(host="0.0.0.0", port=port)

TELEGRAM_TOKEN = os.environ.get("TELEGRAM_TOKEN")

RAW_KEYS = os.environ.get("GEMINI_API_KEY", "")
API_KEYS = [k.strip() for k in RAW_KEYS.split(",") if k.strip()]

# ================= GLOBAL SETTINGS =================
FREE_DAILY_LIMIT = 5        # Кунлик бепул саволлар сони: 5 та
VIP_PRICE_STARS = 25        # 30 кунлик обуна нархи: 25 Stars (~$0.50)
VIP_DAYS = 30               # Обуна муддати: 30 кун
COOLDOWN_SECONDS = 10       # Саволлар орасидаги кутиш вақти (сония)
OWNER_ID = 939339248        # <--- ШУ ЕРГА ЎЗ TELEGRAM ID РАҚАМИНГИЗНИ ЁЗИНГ!
VIP_FILE = "vip_users.json"

MODELS_PRIORITY = [
    "gemini-flash-latest",
    "gemini-2.5-flash",
    "gemini-2.5-flash-lite"
]
# ===================================================

bot = telebot.TeleBot(TELEGRAM_TOKEN)

user_usage = {}
last_request = {}
last_questions = {}
current_key_index = 0

def load_vips():
    if os.path.exists(VIP_FILE):
        try:
            with open(VIP_FILE, "r") as f:
                return json.load(f)
        except Exception:
            return {}
    return {}

def save_vips(data):
    try:
        with open(VIP_FILE, "w") as f:
            json.dump(data, f)
    except Exception:
        pass

vip_expiry = load_vips()

def is_vip(user_id):
    if user_id == OWNER_ID:
        return True
    expiry = vip_expiry.get(str(user_id), 0)
    return time.time() < expiry

def generate_smart_response(prompt_text):
    global current_key_index
    if not API_KEYS:
        return None

    total_keys = len(API_KEYS)
    start_idx = current_key_index
    current_key_index = (current_key_index + 1) % total_keys

    for i in range(total_keys):
        key = API_KEYS[(start_idx + i) % total_keys]
        try:
            temp_client = genai.Client(api_key=key)
            for model_name in MODELS_PRIORITY:
                try:
                    response = temp_client.models.generate_content(
                        model=model_name,
                        contents=prompt_text
                    )
                    if response and response.text:
                        return response.text[:3800]
                except Exception:
                    continue
        except Exception:
            continue
    return None

def get_reply_keyboard(bot_username, show_fun_btn=True):
    markup = InlineKeyboardMarkup()
    if show_fun_btn:
        markup.add(InlineKeyboardButton(text="🎭 Explain in a Fun Way", callback_data="fun_explain"))
    markup.add(InlineKeyboardButton(text=f"💎 Unlimited VIP ({VIP_PRICE_STARS} Stars)", url=f"https://t.me/{bot_username}?start=vip"))
    return markup

@bot.message_handler(commands=['start', 'vip'])
def start_or_vip(message):
    if message.chat.type != "private":
        bot.reply_to(message, f"💎 Open private chat to get Unlimited VIP: @{bot.get_me().username}")
        return

    user_id = message.from_user.id
    if is_vip(user_id):
        if user_id == OWNER_ID:
            bot.send_message(
                message.chat.id,
                f"👑 You are the Bot Owner — Unlimited access active.\n🔑 Active API Keys: **{len(API_KEYS)}**",
                parse_mode="Markdown"
            )
        else:
            days = max(1, int((vip_expiry[str(user_id)] - time.time()) / 86400))
            bot.send_message(message.chat.id, f"💎 Your VIP subscription is active! Time left: **{days} days**.", parse_mode="Markdown")
        return

    markup = InlineKeyboardMarkup()
    markup.add(InlineKeyboardButton(text=f"💳 Upgrade to VIP — {VIP_PRICE_STARS} Stars (~$0.50)", callback_data="buy_vip"))
    bot.send_message(
        message.chat.id,
        "🌍 **Global Smart AI Assistant**\n\n"
        "Use `/ask your question` in the group to get smart answers in **any language**!\n\n"
        f"🎁 Free Plan: **{FREE_DAILY_LIMIT} questions** per day.\n"
        f"💎 **VIP Plan ({VIP_PRICE_STARS} Stars / 30 days):**\n"
        "• Unlimited AI questions\n"
        "• Zero cooldown (instant replies)",
        reply_markup=markup,
        parse_mode="Markdown"
    )

@bot.callback_query_handler(func=lambda call: call.data == "buy_vip")
def create_invoice(call):
    bot.send_invoice(
        chat_id=call.message.chat.id,
        title="💎 Unlimited AI VIP (30 Days)",
        description="Get 30 days of unlimited AI access and zero cooldowns in our global group.",
        invoice_payload="vip_30_days",
        provider_token="",
        currency="XTR",
        prices=[LabeledPrice(label="VIP Subscription (30 Days)", amount=VIP_PRICE_STARS)]
    )
    bot.answer_callback_query(call.id)

@bot.pre_checkout_query_handler(func=lambda query: True)
def checkout_handler(query):
    bot.answer_pre_checkout_query(query.id, ok=True)

@bot.message_handler(content_types=['successful_payment'])
def payment_success(message):
    uid = str(message.from_user.id)
    current_expiry = max(time.time(), vip_expiry.get(uid, 0))
    vip_expiry[uid] = current_expiry + (VIP_DAYS * 86400)
    save_vips(vip_expiry)
    bot.send_message(
        message.chat.id,
        f"🎉 **Payment Successful!** You now have **{VIP_DAYS} days** of Unlimited VIP access!",
        parse_mode="Markdown"
    )

@bot.message_handler(commands=['ask'])
def ask_ai(message):
    user_id = message.from_user.id
    today = date.today()
    now = time.time()
    vip_status = is_vip(user_id)
    bot_username = bot.get_me().username

    if not vip_status:
        if user_id in last_request and (now - last_request[user_id]) < COOLDOWN_SECONDS:
            left = int(COOLDOWN_SECONDS - (now - last_request[user_id]))
            bot.reply_to(message, f"⏳ Please wait {left}s before asking again.")
            return

        if user_id not in user_usage or user_usage[user_id]["date"] != today:
            user_usage[user_id] = {"date": today, "count": 0}

        if user_usage[user_id]["count"] >= FREE_DAILY_LIMIT:
            markup = InlineKeyboardMarkup()
            markup.add(InlineKeyboardButton(text=f"💎 Get Unlimited VIP ({VIP_PRICE_STARS} Stars)", url=f"https://t.me/{bot_username}?start=vip"))
            bot.reply_to(
                message,
                f"🚫 Daily free limit reached ({FREE_DAILY_LIMIT}/{FREE_DAILY_LIMIT}).\n"
                "Tap below to unlock unlimited questions 👇",
                reply_markup=markup
            )
            return

    question = message.text.replace('/ask', '', 1).strip()
    if not question:
        bot.reply_to(message, "💡 Type your question after `/ask`.\nExample: `/ask Why is the sky blue?`", parse_mode="Markdown")
        return

    wait_msg = bot.reply_to(message, "🧠 Thinking...")

    prompt = (
        "You are a charismatic, witty, and super engaging AI assistant in a global Telegram group. "
        "CRITICAL RULE: Always reply in the exact same language that the user asked the question in. "
        "Structure your answer clearly:\n"
        "1. Give a direct, smart, and easy-to-read answer.\n"
        "2. End with a short, mind-blowing '💡 Bonus Fact:' translated into the user's language.\n"
        "Keep the whole response under 150 words so it is fun to read in a group chat.\n\n"
        f"User question: {question}"
    )

    answer = generate_smart_response(prompt)

    if answer:
        if not vip_status:
            user_usage[user_id]["count"] += 1
            last_request[user_id] = now
            left_q = FREE_DAILY_LIMIT - user_usage[user_id]["count"]
            footer = f"\n\n📊 Free left today: {left_q}/{FREE_DAILY_LIMIT}"
        else:
            footer = "\n\n💎 VIP"

        bot.edit_message_text(
            chat_id=message.chat.id,
            message_id=wait_msg.message_id,
            text=answer + footer,
            reply_markup=get_reply_keyboard(bot_username, show_fun_btn=True)
        )
        last_questions[wait_msg.message_id] = {"user_id": user_id, "question": question}
        if len(last_questions) > 500:
            last_questions.pop(next(iter(last_questions)))
    else:
        bot.edit_message_text(
            chat_id=message.chat.id,
            message_id=wait_msg.message_id,
            text="⚠️ High traffic right now. Please try again in 10 seconds."
        )

@bot.callback_query_handler(func=lambda call: call.data == "fun_explain")
def fun_explain_callback(call):
    msg_id = call.message.message_id
    data = last_questions.get(msg_id)
    if not data:
        bot.answer_callback_query(call.id, "⚠️ This question expired. Send a new /ask!", show_alert=True)
        return

    bot.answer_callback_query(call.id, "🎭 Generating fun explanation...")
    prompt = (
        "Explain the answer to this question as if you are telling a fun, vivid story with metaphors and light humor "
        "(like explaining to a curious friend). Reply in the exact same language as the question. Keep it short (under 130 words).\n\n"
        f"Question: {data['question']}"
    )
    answer = generate_smart_response(prompt)
    if answer:
        bot_username = bot.get_me().username
        bot.edit_message_text(
            chat_id=call.message.chat.id,
            message_id=msg_id,
            text=f"🎭 **Fun Explanation:**\n\n{answer}",
            reply_markup=get_reply_keyboard(bot_username, show_fun_btn=False),
            parse_mode="Markdown"
        )
    else:
        bot.answer_callback_query(call.id, "⚠️ Temporary error.")

if __name__ == "__main__":
    threading.Thread(target=run_web).start()
    while True:
        try:
            bot.infinity_polling(timeout=60, long_polling_timeout=60)
        except Exception:
            time.sleep(5)
