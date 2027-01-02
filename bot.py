import telebot
from telebot import types
import requests
import time
import threading
import os
import sys
import socketserver
from urllib.parse import urlparse
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler

IST = timezone(timedelta(hours=5, minutes=30))

def now_ist():
    return datetime.now(IST)

def fmt_ist(dt):
    return dt.astimezone(IST).strftime("%I:%M %p IST")

def fmt_duration(seconds):
    total_mins = max(0, int(seconds // 60))
    hrs, mins = divmod(total_mins, 60)
    secs = max(0, int(seconds % 60))
    if hrs > 0:
        return f"{hrs}h {mins}m"
    if mins > 0:
        return f"{mins}m"
    return f"{secs}s"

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
# 🌐 3-PANEL CONFIG:
#    • Views : AirGrowSMM (#1288) ⇄ YoYoMedia.com (#4322)  [.in Views OFF]
#    • Likes : YoYoMedia.in (#7515)  [Backup: YoYoMedia.com (#4731)]
# =====================================================================
PANEL_AIRGROW = {
    "name": "AirGrowSMM",
    "url": "https://airgrowsmm.com/api/v2",
    "key": os.environ.get(
        "API_KEY_AIRGROW",
        "981d0be34a0b2e35af0409dd62adc92aaa86e2be"
    ),
    "views_service": 1288,   # Instagram Video Views [Instant] [500k/day] (Min: 100)
}

PANEL_YOYO_COM = {
    "name": "YoYoMedia.com",
    "url": "https://yoyomedia.com/api/v2",
    "key": os.environ.get(
        "API_KEY_COM",
        "a0ef2bdb3b93493344a39c0d9464ab1078c44f8d74c38e54600a6741e1571793"
    ),
    "views_service": 4322,   # Instagram Reel Views [Fastest Delivery] (Min: 100)
    "likes_service": 4731,   # Instagram Likes [WW] [100k/Day] (Min: 10)
}

PANEL_YOYO_IN = {
    "name": "YoYoMedia.in",
    "url": "https://yoyomedia.in/api/v2",
    "key": os.environ.get(
        "API_KEY_IN",
        "8a9984cd829fac81b8361d4588ad1ca9a4ef0ab9591e8be7ef63828d8a45d05a"
    ),
    "likes_service": 7515,   # Instagram Likes NonDrop [Instant] [100K] (Min: 10)
}

# Views alternate between AirGrowSMM & YoYoMedia.com (NO Views on .in)
VIEWS_PANELS = [PANEL_AIRGROW, PANEL_YOYO_COM]

# Likes go from YoYoMedia.in (with YoYoMedia.com as failover if busy/low)
LIKES_PANELS = [PANEL_YOYO_IN, PANEL_YOYO_COM]

HEADERS = {
    'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36',
    'Content-Type': 'application/x-www-form-urlencoded',
}

# =====================================================================
# 🌊 8-RUN 4-HOUR 2K CURVE (1h=257 | 2h=1,055 | 3h=1,778 | 4h=2,079)
# =====================================================================
# Format: (TargetMinutesFromStart, ViewsQty, LikesQty, PhaseLabel)
SCHEDULE_8_2K = [
    (18,   257, 10, "Run #1 (+18m): 1h Hook (+257V, +10L -> 257 / 10)"),
    (68,   256, 10, "Run #2 (+1h 08m): Hour 2 Climb (+256V, +10L -> 513 / 20)"),
    (92,   264,  0, "Run #3 (+1h 32m): Hour 2 Surge (+264V -> 777 / 20)"),
    (114,  278, 11, "Run #4 (+1h 54m): 🔥 2h Target = 1.05K (+278V, +11L -> 1,055 / 31)"),
    (142,  344,  0, "Run #5 (+2h 22m): Hour 3 Push (+344V -> 1,399 / 31)"),
    (172,  379, 11, "Run #6 (+2h 52m): 🚀 3h Target = 1.78K (+379V, +11L -> 1,778 / 42)"),
    (200,  168,  0, "Run #7 (+3h 20m): Hour 4 Taper (+168V -> 1,946 / 42)"),
    (228,  133, 10, "Run #8 (+3h 48m): 🏁 4h Target = 2.08K (+133V, +10L -> 2,079 / 52)"),
]

TARGET_VIEWS = sum(item[1] for item in SCHEDULE_8_2K)   # Exact 2,079 Views
TARGET_LIKES = sum(item[2] for item in SCHEDULE_8_2K)   # Exact 52 Likes (~2.50%)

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
        bal = data.get("balance", "N/A")
        cur = str(data.get("currency", "USD")).upper()
        prefix = "₹" if cur == "INR" else "$"
        return f"{prefix}{bal} {cur}"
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

def place_order_with_failover(panel_list, primary_idx, service_key, link, quantity,
                              chat_id=None, step_info="", max_retries=8, retry_delay=20):
    """
    Place order on primary panel; if active-order or low-funds happens,
    immediately failover to secondary panel, and retry if both are busy.
    Returns (ok, order_id_or_error, used_panel_name).
    """
    primary = panel_list[primary_idx]
    secondary = panel_list[1 - primary_idx] if len(panel_list) > 1 else None
    last_err = "Unknown error"

    for attempt in range(max_retries):
        if chat_id and active_tasks.get(chat_id, {}).get("cancel", False):
            return False, "Cancelled", primary["name"]

        ok1, res1 = place_order(primary, primary[service_key], link, quantity)
        if ok1:
            return True, res1, primary["name"]

        if secondary and (is_active_order_error(res1) or is_funds_error(res1)):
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

        if is_active_order_error(res1):
            last_err = f"{primary['name']}: {res1}"
            if chat_id and attempt == 0:
                send_safe_msg(chat_id, f"⏳ <i>{step_info}: Previous order active, retrying...</i>")
            if attempt < max_retries - 1:
                if not sleep_interruptible(chat_id, retry_delay):
                    return False, "Cancelled", primary["name"]
            continue

        return False, f"{primary['name']}: {res1}", primary["name"]

    return False, last_err, primary["name"]

# =====================================================================
# 🌊 ORGANIC WORKER
# =====================================================================
def insta_organic_worker(chat_id, link):
    start_time = time.time()
    start_dt = now_ist()
    last_run_dt = start_dt + timedelta(minutes=SCHEDULE_8_2K[-1][0])
    first_run_dt = start_dt + timedelta(minutes=SCHEDULE_8_2K[0][0])

    active_tasks[chat_id] = {
        "cancel": False, "skip": False, "link": link,
        "views_placed": 0, "likes_placed": 0, "step": 1,
        "start_ts": start_time,
        "start_time": fmt_ist(start_dt),
        "end_time": fmt_ist(last_run_dt),
        "next_target_ts": start_time + SCHEDULE_8_2K[0][0] * 60,
    }
    total_views = 0
    total_likes = 0
    pending_views = 0
    pending_likes = 0
    total_steps = len(SCHEDULE_8_2K)

    markup = types.InlineKeyboardMarkup(row_width=2)
    markup.add(
        types.InlineKeyboardButton("⚡ Skip Wait", callback_data="cmd_skip"),
        types.InlineKeyboardButton("❌ Cancel", callback_data="cmd_cancel")
    )

    send_safe_msg(
        chat_id,
        f"🚀 <b>4-HOUR 2K INSIGHTS CAMPAIGN STARTED!</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━━━\n"
        f"🔗 <b>Reel:</b> <code>{link}</code>\n"
        f"👁️ <b>Views ({TARGET_VIEWS:,}):</b> <code>AirGrow #1288</code> ⇄ <code>YoYo.com #4322</code>\n"
        f"❤️ <b>Likes ({TARGET_LIKES}):</b> <code>YoYo.in #7515</code> <i>(2.50% Engagement)</i>\n"
        f"📈 <b>Milestones:</b> 1h=257 | 2h=1.05K | 3h=1.78K | 4h=2.08K\n"
        f"🕒 <b>Started:</b> {fmt_ist(start_dt)} | <b>Last Run:</b> {fmt_ist(last_run_dt)}\n"
        f"━━━━━━━━━━━━━━━━━━━━━━\n"
        f"<i>Run #1 (+257V, +10L) {fmt_ist(first_run_dt)} (+18m) par place hoga...</i>",
        reply_markup=markup
    )

    for idx, (target_min, v_qty, l_qty, phase_name) in enumerate(SCHEDULE_8_2K):
        step_num = idx + 1
        views_primary_idx = idx % len(VIEWS_PANELS)  # Even idx: AirGrowSMM, Odd idx: YoYoMedia.com
        is_last_step = (step_num == total_steps)
        target_sec = target_min * 60
        if chat_id in active_tasks:
            active_tasks[chat_id]["step"] = step_num
            active_tasks[chat_id]["next_target_ts"] = start_time + target_sec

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

        if chat_id in active_tasks:
            active_tasks[chat_id]["next_target_ts"] = None

        v_target = v_qty + pending_views
        l_target = l_qty + pending_likes
        pending_views = 0
        pending_likes = 0
        max_try = 60 if is_last_step else 8
        delay_sec = 30 if is_last_step else 20

        results = {}

        def _dispatch_views():
            if v_target <= 0:
                results["v"] = (True, None, "")
                return
            results["v"] = place_order_with_failover(
                VIEWS_PANELS, views_primary_idx, "views_service",
                link, v_target, chat_id=chat_id, step_info=f"Views #{step_num}",
                max_retries=max_try, retry_delay=delay_sec
            )

        def _dispatch_likes():
            if l_target <= 0:
                results["l"] = (True, None, "")
                return
            results["l"] = place_order_with_failover(
                LIKES_PANELS, 0, "likes_service",
                link, l_target, chat_id=chat_id, step_info=f"Likes #{step_num}",
                max_retries=max_try, retry_delay=delay_sec
            )

        t_v = threading.Thread(target=_dispatch_views)
        t_l = threading.Thread(target=_dispatch_likes)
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
                views_str = f"⏳ <b>Views Queued:</b> <code>+{v_target:,}</code> <i>(dono views panels active — next run mein add hoga)</i>"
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
                likes_str = f"⏳ <b>Likes Queued:</b> <code>+{l_target}</code> <i>(likes panel active — next run mein add hoga)</i>"
            else:
                likes_str = f"⚠️ <b>Likes Failed:</b> <code>{res_l}</code>"

        next_info = ""
        if not is_last_step:
            next_dt = start_dt + timedelta(minutes=SCHEDULE_8_2K[idx + 1][0])
            next_info = f"\n⏭️ <b>Next Run #{step_num + 1}:</b> {fmt_ist(next_dt)}"

        details = "\n".join([x for x in [views_str, likes_str] if x])
        send_safe_msg(
            chat_id,
            f"✅ <b>Run #{step_num}/{total_steps} Done!</b>\n"
            f"━━━━━━━━━━━━━━━━━━━━━━\n"
            f"📊 {phase_name}\n"
            f"{details}\n"
            f"📈 <code>{total_views:,}/{TARGET_VIEWS:,} Views</code> | <code>{total_likes}/{TARGET_LIKES} Likes</code>{next_info}\n"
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
        f"🏁 <b>Status:</b> All {total_steps} Runs Complete! 🚀"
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
        f"🤖 <b>Darkzzzo 4-Hour 2K Curve Bot</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━━━\n"
        f"🎯 {TARGET_VIEWS:,} Views + {TARGET_LIKES} Likes (2.50% Engagement)\n"
        f"📈 <b>Hourly Graph:</b> 1h=257 → 2h=1.05K → 3h=1.78K → 4h=2.08K\n"
        f"👁️ <b>Views Alternating:</b> <code>AirGrow #1288</code> ⇄ <code>YoYo.com #4322</code>\n"
        f"❤️ <b>Likes:</b> <code>YoYo.in #7515</code> (Failover: <code>YoYo.com #4731</code>)\n"
        f"⏳ 8 Runs | Starts +18m | Completes in 4 Hours\n\n"
        f"<code>/status</code> — Live progress\n"
        f"<code>/balance</code> — Teeno panels ka balance\n"
        f"<code>/stop</code> — Cancel campaign\n"
        f"━━━━━━━━━━━━━━━━━━━━━━\n"
        f"💡 Instagram Reel link paste karo — 4-hour 2K S-curve start ho jayega!")

@bot.message_handler(commands=['status'])
def cmd_status(message):
    if not check_authorized(message):
        return
    info = active_tasks.get(message.chat.id)
    if info:
        now_ts = time.time()
        elapsed_str = fmt_duration(now_ts - info["start_ts"])
        next_ts = info.get("next_target_ts")
        if next_ts is None:
            next_str = "⚡ Dispatching current run..."
        else:
            next_dt = datetime.fromtimestamp(next_ts, IST)
            rem = max(0, next_ts - now_ts)
            next_str = f"{fmt_ist(next_dt)} (in {fmt_duration(rem)})"
        ratio = (info["likes_placed"] / info["views_placed"] * 100) if info["views_placed"] > 0 else 0.0
        send_safe_msg(message.chat.id,
            f"📊 <b>LIVE STATUS</b>\n"
            f"━━━━━━━━━━━━━━━━━━━━━━\n"
            f"🔗 <code>{info['link']}</code>\n"
            f"📍 Run: #{info['step']}/{len(SCHEDULE_8_2K)}\n"
            f"👁️ Views: {info['views_placed']:,}/{TARGET_VIEWS:,}\n"
            f"❤️ Likes: {info['likes_placed']}/{TARGET_LIKES} ({ratio:.2f}%)\n"
            f"🕒 Current Time: {fmt_ist(now_ist())}\n"
            f"⏰ Started: {info['start_time']} ({elapsed_str} elapsed)\n"
            f"⏭️ Next Run: {next_str}\n"
            f"🏁 Last Run: {info['end_time']}\n"
            f"━━━━━━━━━━━━━━━━━━━━━━")
    else:
        send_safe_msg(message.chat.id, f"ℹ️ Koi campaign nahi chal rahi.\n🕒 Time: {fmt_ist(now_ist())}")

@bot.message_handler(commands=['balance'])
def cmd_balance(message):
    if not check_authorized(message):
        return
    bal_air = fetch_balance(PANEL_AIRGROW)
    bal_com = fetch_balance(PANEL_YOYO_COM)
    bal_in = fetch_balance(PANEL_YOYO_IN)
    send_safe_msg(message.chat.id,
        f"💰 <b>LIVE BALANCES</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━━━\n"
        f"🟣 <b>AirGrowSMM (Views):</b> <code>{bal_air}</code>\n"
        f"🔵 <b>YoYoMedia.com (Views):</b> <code>{bal_com}</code>\n"
        f"🟢 <b>YoYoMedia.in (Likes Only):</b> <code>{bal_in}</code>")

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
# KEEP-ALIVE SERVER + SELF-PING
# =====================================================================
class ReusableThreadingServer(socketserver.ThreadingMixIn, socketserver.TCPServer):
    allow_reuse_address = True
    daemon_threads = True

class DummyServer(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-type", "text/html")
        self.end_headers()
        self.wfile.write(b"Darkzzzo 3-Panel Bot is Online!")
    def log_message(self, format, *args):
        pass

def run_server():
    port = int(os.environ.get("PORT", 8080))
    try:
        with ReusableThreadingServer(("", port), DummyServer) as httpd:
            httpd.serve_forever()
    except Exception as e:
        print(f"Server error: {e}")

def run_self_ping():
    external_url = os.environ.get("RENDER_EXTERNAL_URL", "").strip()
    if not external_url:
        return
    while True:
        time.sleep(300)  # Every 5 minutes
        try:
            requests.get(external_url, timeout=10)
        except Exception as e:
            print(f"Self-ping error: {e}")

# =====================================================================
# MAIN
# =====================================================================
if __name__ == "__main__":
    threading.Thread(target=run_server, daemon=True).start()
    threading.Thread(target=run_self_ping, daemon=True).start()
    print(f"🤖 Darkzzzo 3-Panel Bot Started | Views: {TARGET_VIEWS:,} | Likes: {TARGET_LIKES}")
    while True:
        try:
            bot.infinity_polling(timeout=25, long_polling_timeout=25)
        except Exception as e:
            print(f"Polling error: {e}")
            time.sleep(3)
