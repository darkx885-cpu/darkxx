import telebot
from telebot import types
import requests
import time
import threading
import os
import sys
import socketserver
from urllib.parse import urlparse
from datetime import datetime
from http.server import BaseHTTPRequestHandler

if sys.stdout and hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')

# =====================================================================
# 🤖 BOT CONFIGURATION (@lolfrance_bot)
# =====================================================================
BOT_TOKEN = os.environ.get("BOT_TOKEN", "8901542723:AAFd54ZpaMc9DyOdqEKp6KFsEXlFMzgygYU")
bot = telebot.TeleBot(BOT_TOKEN)

ADMIN_ID = int(os.environ.get("ADMIN_ID", 0))
ALLOWED_USERS = [8207879798]

# =====================================================================
# 🌐 DUAL-PANEL ALTERNATING CONFIG (YoYoMedia.in <-> YoYoMedia.com)
# =====================================================================
PANELS = [
    {
        "name": "YoYoMedia.in",
        "url": "https://yoyomedia.in/api/v2",
        "key": os.environ.get(
            "API_KEY_IN",
            "8a9984cd829fac81b8361d4588ad1ca9a4ef0ab9591e8be7ef63828d8a45d05a"
        ),
        "views_service": 14926,  # Instagram Video Views [INSTANT] [5M/DAY] (Min: 100)
        "likes_service": 7515,   # Instagram Likes NonDrop [Instant] [100K] (Min: 10)
    },
    {
        "name": "YoYoMedia.com",
        "url": "https://yoyomedia.com/api/v2",
        "key": os.environ.get(
            "API_KEY_COM",
            "a0ef2bdb3b93493344a39c0d9464ab1078c44f8d74c38e54600a6741e1571793"
        ),
        "views_service": 4322,   # Instagram Reel Views [Fastest Delivery] (Min: 100)
        "likes_service": 4731,   # Instagram Likes [WW] [100k/Day] (Min: 10)
    },
]

HEADERS = {
    'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36',
    'Content-Type': 'application/x-www-form-urlencoded',
}

# =====================================================================
# 🌊 10-RUN ORGANIC SCHEDULE (6,216 Views + 293 Likes | 6h 04m)
# =====================================================================
# Format: (TargetMinutesFromStart, ViewsQty, LikesQty, PhaseLabel)
SCHEDULE_10_RUNS = [
    (0,    192,  10, "Run #1 (+0m): Initial Hook (+192V, +10L -> 192 / 10)"),
    (15,   327,  14, "Run #2 (+15m): Early Surge (+327V, +14L -> 519 / 24)"),
    (31,   237,  12, "Run #3 (+31m): Steady Wave (+237V, +12L -> 756 / 36)"),
    (45,   252,  13, "Run #4 (+45m): 1K Milestone (+252V, +13L -> 1,008 / 49)"),
    (97,   667,  28, "Run #5 (+1h 37m): Mid Pickup (+667V, +28L -> 1,675 / 77)"),
    (149,  567,  29, "Run #6 (+2h 29m): Sustained Climb (+567V, +29L -> 2,242 / 106)"),
    (206,  706,  32, "Run #7 (+3h 26m): Acceleration (+706V, +32L -> 2,948 / 138)"),
    (256,  776,  40, "Run #8 (+4h 16m): Viral Push (+776V, +40L -> 3,724 / 178)"),
    (308,  998,  44, "Run #9 (+5h 08m): 🔥 Peak Surge (+998V, +44L -> 4,722 / 222)"),
    (364, 1494,  71, "Run #10 (+6h 04m): 🏁 Final Lock (+1,494V, +71L -> 6,216 / 293)"),
]

TARGET_VIEWS = sum(item[1] for item in SCHEDULE_10_RUNS)   # Exact 6,216 Views
TARGET_LIKES = sum(item[2] for item in SCHEDULE_10_RUNS)   # Exact 293 Likes

active_tasks = {}

# =====================================================================
# HELPERS
# =====================================================================
def send_safe_msg(chat_id, text, disable_web_page_preview=True, reply_markup=None):
    try:
        return bot.send_message(chat_id, text, parse_mode="HTML",
                                disable_web_page_preview=disable_web_page_preview,
                                reply_markup=reply_markup)
    except Exception as e:
        print(f"Message send error: {e}")
        try:
            clean = text.replace("<b>", "").replace("</b>", "").replace("<code>", "").replace("</code>", "").replace("<i>", "").replace("</i>", "")
            return bot.send_message(chat_id, clean, disable_web_page_preview=disable_web_page_preview)
        except Exception:
            return None

def check_authorized(message):
    global ADMIN_ID, ALLOWED_USERS
    user_id = message.chat.id
    if ADMIN_ID == 0:
        ADMIN_ID = user_id
        if ADMIN_ID not in ALLOWED_USERS:
            ALLOWED_USERS.append(ADMIN_ID)
        return True
    return user_id == ADMIN_ID or user_id in ALLOWED_USERS

def clean_instagram_url(text):
    for word in text.split():
        if "instagram.com" in word:
            url = word.strip().strip('<>').strip('"').strip("'")
            if not url.startswith("http"):
                url = "https://" + url
            try:
                parsed = urlparse(url)
                clean_path = parsed.path.rstrip('/') + '/'
                return f"https://www.instagram.com{clean_path}"
            except Exception:
                return url
    return None

def fetch_balance(panel):
    try:
        resp = requests.post(panel["url"], data={"key": panel["key"], "action": "balance"},
                             headers=HEADERS, timeout=12)
        data = resp.json()
        if "error" in data:
            return f"Error ({data['error']})"
        return f"${data.get('balance', 'N/A')} {data.get('currency', 'USD')}"
    except Exception as e:
        return f"Error ({e})"

def place_order(panel, service_id, link, quantity):
    try:
        payload = {"key": panel["key"], "action": "add",
                   "service": service_id, "link": link, "quantity": quantity}
        resp = requests.post(panel["url"], data=payload, headers=HEADERS, timeout=15)
        data = resp.json()
        if "order" in data:
            return True, data["order"]
        elif "error" in data:
            return False, data["error"]
        return False, str(data)
    except Exception as e:
        return False, str(e)

def sleep_interruptible(chat_id, seconds):
    """Sleep in short slices so campaign cancel works immediately."""
    end = time.time() + seconds
    while time.time() < end:
        if active_tasks.get(chat_id, {}).get("cancel", False):
            return False
        time.sleep(min(2, max(0.1, end - time.time())))
    return True

def is_active_order_error(err) -> bool:
    err_str = str(err).lower()
    return any(tok in err_str for tok in ("active order", "wait", "already have"))

def is_funds_error(err) -> bool:
    err_str = str(err).lower()
    return any(tok in err_str for tok in ("not enough funds", "insufficient", "low balance", "balance"))

def place_order_alternating(kind, primary_idx, link, quantity,
                            chat_id=None, step_info="", max_retries=8, retry_delay=20):
    """
    Place order on primary panel; if active-order or low-funds happens,
    immediately failover to the other panel, and retry if both are busy.
    Returns (ok, order_id_or_error, used_panel_name).
    """
    service_key = "views_service" if kind == "views" else "likes_service"
    secondary_idx = 1 - primary_idx
    primary = PANELS[primary_idx]
    secondary = PANELS[secondary_idx]
    last_err = "Unknown error"

    for attempt in range(max_retries):
        if chat_id and active_tasks.get(chat_id, {}).get("cancel", False):
            return False, "Cancelled", primary["name"]

        ok1, res1 = place_order(primary, primary[service_key], link, quantity)
        if ok1:
            return True, res1, primary["name"]

        # Failover immediately to secondary panel if primary is busy or low on funds
        if is_active_order_error(res1) or is_funds_error(res1):
            ok2, res2 = place_order(secondary, secondary[service_key], link, quantity)
            if ok2:
                return True, res2, f"{secondary['name']} (failover)"

            if is_active_order_error(res1) or is_active_order_error(res2):
                last_err = f"{primary['name']}: {res1} | {secondary['name']}: {res2}"
                if chat_id and attempt == 0:
                    send_safe_msg(chat_id, f"⏳ <i>{step_info}: Both panels busy, retrying...</i>")
                if attempt < max_retries - 1:
                    if not sleep_interruptible(chat_id, retry_delay):
                        return False, "Cancelled", primary["name"]
                continue

            return False, f"{primary['name']}: {res1} | {secondary['name']}: {res2}", primary["name"]

        return False, f"{primary['name']}: {res1}", primary["name"]

    return False, last_err, primary["name"]

# =====================================================================
# 🌊 ORGANIC WORKER
# =====================================================================
def insta_organic_worker(chat_id, link):
    active_tasks[chat_id] = {
        "cancel": False, "skip": False, "link": link,
        "views_placed": 0, "likes_placed": 0, "step": 1,
        "start_time": datetime.now().strftime("%I:%M %p")
    }
    start_time = time.time()
    total_views = 0
    total_likes = 0
    pending_views = 0
    pending_likes = 0
    total_steps = len(SCHEDULE_10_RUNS)

    markup = types.InlineKeyboardMarkup(row_width=2)
    markup.add(
        types.InlineKeyboardButton("⚡ Skip Wait", callback_data="cmd_skip"),
        types.InlineKeyboardButton("❌ Cancel", callback_data="cmd_cancel")
    )

    send_safe_msg(
        chat_id,
        f"🚀 <b>10-RUN DUAL-PANEL CAMPAIGN STARTED!</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━━━\n"
        f"🔗 <b>Reel:</b> <code>{link}</code>\n"
        f"🎯 <b>Views:</b> {TARGET_VIEWS:,} (`.in #{PANELS[0]['views_service']}` ⇄ `.com #{PANELS[1]['views_service']}`)\n"
        f"❤️ <b>Likes:</b> {TARGET_LIKES} (`.in #{PANELS[0]['likes_service']}` ⇄ `.com #{PANELS[1]['likes_service']}`)\n"
        f"⏱️ <b>Duration:</b> 6 Hr 04 Min (10 Alternating Runs)\n"
        f"━━━━━━━━━━━━━━━━━━━━━━\n"
        f"<i>Run #1 (.in) abhi turant place ho raha hai...</i>",
        reply_markup=markup
    )

    for idx, (target_min, v_qty, l_qty, phase_name) in enumerate(SCHEDULE_10_RUNS):
        step_num = idx + 1
        primary_idx = idx % len(PANELS)   # Even idx (.in), Odd idx (.com)
        is_last_step = (step_num == total_steps)
        target_sec = target_min * 60
        if chat_id in active_tasks:
            active_tasks[chat_id]["step"] = step_num

        while True:
            if active_tasks.get(chat_id, {}).get("cancel", False):
                send_safe_msg(chat_id, "🛑 <b>Campaign cancelled.</b>")
                active_tasks.pop(chat_id, None)
                return
            elapsed = time.time() - start_time
            if elapsed >= target_sec or active_tasks.get(chat_id, {}).get("skip", False):
                if active_tasks.get(chat_id, {}).get("skip", False):
                    active_tasks[chat_id]["skip"] = False
                break
            time.sleep(3)

        v_target = v_qty + pending_views
        l_target = l_qty + pending_likes
        pending_views = 0
        pending_likes = 0
        max_try = 60 if is_last_step else 8
        delay_sec = 30 if is_last_step else 20

        results = {}

        def _dispatch(key, kind, qty, label):
            if qty <= 0:
                results[key] = (True, None, "")
                return
            results[key] = place_order_alternating(
                kind, primary_idx, link, qty, chat_id=chat_id, step_info=label,
                max_retries=max_try, retry_delay=delay_sec
            )

        t_v = threading.Thread(target=_dispatch, args=("v", "views", v_target, f"Views #{step_num}"))
        t_l = threading.Thread(target=_dispatch, args=("l", "likes", l_target, f"Likes #{step_num}"))
        t_v.start()
        t_l.start()
        t_v.join()
        t_l.join()

        if active_tasks.get(chat_id, {}).get("cancel", False):
            send_safe_msg(chat_id, "🛑 <b>Campaign cancelled.</b>")
            active_tasks.pop(chat_id, None)
            return

        views_str = ""
        if v_target > 0:
            ok_v, res_v, panel_v = results["v"]
            if ok_v:
                total_views += v_target
                if chat_id in active_tasks:
                    active_tasks[chat_id]["views_placed"] = total_views
                views_str = f"👁️ <b>+{v_target:,} Views</b> [<code>{panel_v}</code>] (Order: <code>#{res_v}</code>)"
            elif not is_last_step and is_active_order_error(res_v):
                pending_views = v_target
                views_str = f"⏳ <b>Views Queued:</b> <code>+{v_target:,}</code> <i>(dono panels active — next run mein add hoga)</i>"
            else:
                views_str = f"⚠️ <b>Views Failed:</b> <code>{res_v}</code>"

        likes_str = ""
        if l_target > 0:
            ok_l, res_l, panel_l = results["l"]
            if ok_l:
                total_likes += l_target
                if chat_id in active_tasks:
                    active_tasks[chat_id]["likes_placed"] = total_likes
                likes_str = f"❤️ <b>+{l_target} Likes</b> [<code>{panel_l}</code>] (Order: <code>#{res_l}</code>)"
            elif not is_last_step and is_active_order_error(res_l):
                pending_likes = l_target
                likes_str = f"⏳ <b>Likes Queued:</b> <code>+{l_target}</code> <i>(dono panels active — next run mein add hoga)</i>"
            else:
                likes_str = f"⚠️ <b>Likes Failed:</b> <code>{res_l}</code>"

        details = "\n".join([x for x in [views_str, likes_str] if x])
        send_safe_msg(
            chat_id,
            f"✅ <b>Run #{step_num}/{total_steps} Done!</b>\n"
            f"━━━━━━━━━━━━━━━━━━━━━━\n"
            f"📊 {phase_name}\n"
            f"{details}\n"
            f"📈 <code>{total_views:,}/{TARGET_VIEWS:,} Views</code> | <code>{total_likes}/{TARGET_LIKES} Likes</code>\n"
            f"━━━━━━━━━━━━━━━━━━━━━━",
            reply_markup=markup
        )

    send_safe_msg(
        chat_id,
        f"🎉 <b>CAMPAIGN COMPLETE!</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━━━\n"
        f"🔗 <code>{link}</code>\n"
        f"👁️ <b>Views:</b> {total_views:,}/{TARGET_VIEWS:,}\n"
        f"❤️ <b>Likes:</b> {total_likes}/{TARGET_LIKES}\n"
        f"🏁 <b>Status:</b> All 10 Runs Complete! 🚀"
    )
    active_tasks.pop(chat_id, None)

def start_pipeline(chat_id, clean_url):
    if chat_id in active_tasks:
        active_tasks[chat_id]["cancel"] = True
        time.sleep(1)
    threading.Thread(target=insta_organic_worker, args=(chat_id, clean_url), daemon=True).start()

# =====================================================================
# COMMANDS
# =====================================================================
@bot.message_handler(commands=['start', 'help'])
def cmd_start(message):
    if not check_authorized(message):
        send_safe_msg(message.chat.id, "⛔ Access Denied.")
        return
    send_safe_msg(message.chat.id,
        f"🤖 <b>Darkzzzo Dual-Panel Bot (.in ⇄ .com)</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━━━\n"
        f"🎯 {TARGET_VIEWS:,} Views + {TARGET_LIKES} Likes\n"
        f"🔄 <b>Alternating Panels:</b>\n"
        f"• Odd Runs (1,3,5,7,9): <b>YoYoMedia.in</b> (#14926V / #7515L)\n"
        f"• Even Runs (2,4,6,8,10): <b>YoYoMedia.com</b> (#4322V / #4731L)\n"
        f"⏳ 10 Runs | 6 Hr 04 Min\n\n"
        f"<code>/status</code> — Live progress\n"
        f"<code>/balance</code> — Dono panels ka balance\n"
        f"<code>/stop</code> — Cancel campaign\n"
        f"━━━━━━━━━━━━━━━━━━━━━━\n"
        f"💡 Instagram Reel link paste karo — campaign turant start ho jayega!")

@bot.message_handler(commands=['status'])
def cmd_status(message):
    if not check_authorized(message):
        return
    info = active_tasks.get(message.chat.id)
    if info:
        send_safe_msg(message.chat.id,
            f"📊 <b>LIVE STATUS</b>\n"
            f"━━━━━━━━━━━━━━━━━━━━━━\n"
            f"🔗 <code>{info['link']}</code>\n"
            f"📍 Run: #{info['step']}/{len(SCHEDULE_10_RUNS)}\n"
            f"👁️ Views: {info['views_placed']:,}/{TARGET_VIEWS:,}\n"
            f"❤️ Likes: {info['likes_placed']}/{TARGET_LIKES}\n"
            f"⏰ Started: {info['start_time']}\n"
            f"━━━━━━━━━━━━━━━━━━━━━━")
    else:
        send_safe_msg(message.chat.id, "ℹ️ Koi campaign nahi chal rahi.")

@bot.message_handler(commands=['balance'])
def cmd_balance(message):
    if not check_authorized(message):
        return
    bal_in = fetch_balance(PANELS[0])
    bal_com = fetch_balance(PANELS[1])
    send_safe_msg(message.chat.id,
        f"💰 <b>LIVE BALANCES</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━━━\n"
        f"🟢 <b>YoYoMedia.in:</b> <code>{bal_in}</code>\n"
        f"🔵 <b>YoYoMedia.com:</b> <code>{bal_com}</code>")

@bot.message_handler(commands=['stop', 'cancel'])
def cmd_stop(message):
    if not check_authorized(message):
        return
    if message.chat.id in active_tasks:
        active_tasks[message.chat.id]["cancel"] = True
        send_safe_msg(message.chat.id, "🛑 Campaign cancel kar diya gaya.")
    else:
        send_safe_msg(message.chat.id, "ℹ️ Koi campaign nahi chal rahi.")

@bot.message_handler(func=lambda msg: True)
def handle_all(message):
    if not check_authorized(message):
        return
    url = clean_instagram_url(message.text)
    if url:
        start_pipeline(message.chat.id, url)
    else:
        send_safe_msg(message.chat.id, "❓ Valid Instagram Reel link paste karo.")

@bot.callback_query_handler(func=lambda call: True)
def handle_callbacks(call):
    chat_id = call.message.chat.id
    bot.answer_callback_query(call.id)
    if call.data == "cmd_skip" and chat_id in active_tasks:
        active_tasks[chat_id]["skip"] = True
        send_safe_msg(chat_id, "⚡ Skip! Agla batch aa raha hai...")
    elif call.data == "cmd_cancel" and chat_id in active_tasks:
        active_tasks[chat_id]["cancel"] = True
        send_safe_msg(chat_id, "🛑 Campaign cancelled.")

# =====================================================================
# KEEP-ALIVE SERVER
# =====================================================================
class DummyServer(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-type", "text/html")
        self.end_headers()
        self.wfile.write(b"Darkzzzo Dual-Panel Bot is Online!")
    def log_message(self, format, *args):
        pass

def run_server():
    port = int(os.environ.get("PORT", 8080))
    try:
        with socketserver.TCPServer(("", port), DummyServer) as httpd:
            httpd.serve_forever()
    except Exception as e:
        print(f"Server error: {e}")

# =====================================================================
# MAIN
# =====================================================================
if __name__ == "__main__":
    threading.Thread(target=run_server, daemon=True).start()
    print(f"🤖 Darkzzzo Dual-Panel Bot Started | Views: {TARGET_VIEWS:,} | Likes: {TARGET_LIKES}")
    while True:
        try:
            bot.infinity_polling(timeout=25, long_polling_timeout=25)
        except Exception as e:
            print(f"Polling error: {e}")
            time.sleep(3)
