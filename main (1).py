import telebot
from telebot import types
import json
import os
import random
import string
import uuid
import requests
from datetime import datetime
import pytz
import urllib3
import time
import re
import traceback
import sys
import fcntl

# --- Single Instance Lock ---
def ensure_single_instance():
    lock_file = '/tmp/formula_x_bot.lock'
    fp = open(lock_file, 'w')
    try:
        fcntl.flock(fp, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return fp
    except IOError:
        print("❌ Bot is already running! Only one instance allowed.")
        sys.exit(1)

lock_fp = ensure_single_instance()

# --- OCR Imports ---
try:
    from PIL import Image
    import pytesseract
    import io
    OCR_AVAILABLE = True
except ImportError:
    OCR_AVAILABLE = False
    print("⚠️ pytesseract/Pillow မရှိပါ။ pip install pytesseract pillow လုပ်ပါ")

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

# --- Configuration ---
API_TOKEN = '8552674919:AAHUtaVGaqFeVU48mT1VBB5_6POniJcIjz4'
ADMIN_ID = 6931544887
bot = telebot.TeleBot(API_TOKEN, threaded=False)

# --- KBZPay QR Configuration ---
KBZPAY_QR_URL = "https://i.ibb.co/NdF94H4G/Screenshot-20260516-223651.jpg"
KBZPAY_ACCOUNT = "09682764695"
KBZPAY_NAME = "Ko Thant Zin Maung"

# --- Wave Pay QR Configuration ---
WAVEPAY_QR_URL = "https://i.ibb.co/5hftRrsW/Screenshot-20260517-001554.jpg"
WAVEPAY_ACCOUNT = "09682764695"
WAVEPAY_NAME = "Ko Thant Zin Maung"

# Data Files
PENDING_FILE = "formula_x_pending.json"
USAGE_FILE = "formula_x_usage.json"
STOCK_FILE = "formula_x_stock.json"
USERS_FILE = "formula_x_users.json"
HISTORY_FILE = "formula_x_history.json"
SETTINGS_FILE = "formula_x_settings.json"
KEYS_FILE = "formula_x_keys.json"
DEPOSIT_FILE = "formula_x_deposits.json"
MAX_LIMIT_GB = 3000

# --- VPN API Config ---
OUTLINE_APIS = {
    "sg": "",  # Singapore Outline API URL
    "us": "",  # USA Outline API URL
}
XUI_URL = ""
XUI_USERNAME = ""
XUI_PASSWORD = ""
INBOUND_ID = 1
SUB_URL_BASE = ""

# --- Database Management ---
def save_db(file, data):
    with open(file, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=4)

def load_db(file):
    if not os.path.exists(file): return {}
    with open(file, "r", encoding="utf-8") as f:
        try: return json.load(f)
        except: return {}

# --- Access Check Logic ---
def check_access(uid):
    """Banned ဖြစ်မဖြစ် စစ်ဆေးရန် (Access Key မလိုတော့ပါ)"""
    db = load_db(SETTINGS_FILE)
    banned = db.get("banned_users", [])
    if str(uid) in banned:
        return False
    return True

# --- Custom Settings & Stock Logic ---
def toggle_visibility(prod):
    db = load_db(SETTINGS_FILE)
    hidden = db.get("hidden_prods", [])
    if prod in hidden: hidden.remove(prod)
    else: hidden.append(prod)
    db["hidden_prods"] = hidden
    save_db(SETTINGS_FILE, db)

def is_hidden(prod):
    return prod in load_db(SETTINGS_FILE).get("hidden_prods", [])

def get_stock(prod):
    return load_db(STOCK_FILE).get(prod, [])

def pop_stock(prod):
    db = load_db(STOCK_FILE)
    if prod not in db or len(db[prod]) == 0: return None
    acc = db[prod].pop(0)
    save_db(STOCK_FILE, db)
    return acc

def add_user(uid, name):
    db = load_db(USERS_FILE)
    if str(uid) not in db:
        db[str(uid)] = {
            "name": name,
            "joined": datetime.now(pytz.timezone('Asia/Yangon')).strftime("%Y-%m-%d %H:%M"),
            "is_authorized": True,
            "balance": 0,
            "total_spent": 0
        }
        save_db(USERS_FILE, db)

def add_order_history(uid, oid, prod_desc, status, date_str):
    db = load_db(HISTORY_FILE)
    if str(uid) not in db: db[str(uid)] = []
    db[str(uid)].append({"oid": oid, "desc": prod_desc, "status": status, "date": date_str})
    save_db(HISTORY_FILE, db)

def get_wallet_balance(uid):
    db = load_db(USERS_FILE)
    return db.get(str(uid), {}).get("balance", 0)

def add_wallet_balance(uid, amount):
    db = load_db(USERS_FILE)
    if str(uid) not in db:
        db[str(uid)] = {"name": "", "joined": "", "is_authorized": True, "balance": 0, "total_spent": 0}
    db[str(uid)]["balance"] = db[str(uid)].get("balance", 0) + amount
    save_db(USERS_FILE, db)

def deduct_wallet_balance(uid, amount):
    db = load_db(USERS_FILE)
    if str(uid) not in db:
        return False
    current = db[str(uid)].get("balance", 0)
    if current < amount:
        return False
    db[str(uid)]["balance"] = current - amount
    db[str(uid)]["total_spent"] = db[str(uid)].get("total_spent", 0) + amount
    save_db(USERS_FILE, db)
    return True

def get_total_spent(uid):
    db = load_db(USERS_FILE)
    return db.get(str(uid), {}).get("total_spent", 0)

def update_order_history(uid, oid, new_status):
    db = load_db(HISTORY_FILE)
    if str(uid) in db:
        for item in db[str(uid)]:
            if isinstance(item, dict) and item.get("oid") == oid:
                item["status"] = new_status
        save_db(HISTORY_FILE, db)

def get_server_usage(server_id):
    data = load_db(USAGE_FILE)
    return data.get(server_id, 0)

def add_server_usage(server_id, gb):
    data = load_db(USAGE_FILE)
    data[server_id] = data.get(server_id, 0) + gb
    save_db(USAGE_FILE, data)

# --- Bot On/Off Status ---
def set_bot_status(status):
    db = load_db(SETTINGS_FILE)
    db["bot_status"] = status
    save_db(SETTINGS_FILE, db)

def get_bot_status():
    return load_db(SETTINGS_FILE).get("bot_status", "on")

# --- Price Management ---
DEFAULT_PRICES = {
    "capcut":           6000,
    "alight":           1000,
    "chatgpt_plus":    25000,
    "chatgpt_go":      16500,
    "chatgpt_renew":   35000,
    "chatgpt_biz":     25000,
    "spotify_2":        9000,
    "spotify_3":        9000,
    "gemini_pro":       8000,
    "gemini_veo":      16000,
    "zoom":             4000,
    "grok_7":           8000,
    "grok_30":         14500,
    "youtube":          8000,
    "expressvpn":       1500,
    "expressvpn_year": 10000,
    "canva":            4000,
    "picsart":          7000,
    "manus":           10000,
}

def get_price(prod):
    db = load_db(SETTINGS_FILE)
    prices = db.get("prices", {})
    return prices.get(prod, DEFAULT_PRICES.get(prod, 0))

def set_price(prod, amount):
    db = load_db(SETTINGS_FILE)
    if "prices" not in db:
        db["prices"] = {}
    db["prices"][prod] = amount
    save_db(SETTINGS_FILE, db)

# --- Emoji IDs ---
def tg_emoji(emoji_id, fallback):
    return f'<tg-emoji emoji-id="{emoji_id}">{fallback}</tg-emoji>'

# Premium Emojis
E_CHATGPT_ID = "6242255100924924923"
E_ALIGHT_ID = "6239810925231084514"
E_BACK_ID = "6084482488078437565"
E_GEMINI_ID = "5796314805564346672"
E_ZOOM_ID = "6239869452750428117"
E_KPAY_ID = "6201684659458280710"
E_WAVE_ID = "6143387285938245920"
E_SPOTIFY_ID = "5352614520332240585"
E_GROK_ID = "5454065032298009119"
E_YOUTUBE_ID = "5934029049260150525"
E_STOCK_ADD_ID = "5370604433233177619"
E_HIDE_ID = "5872988737826197458"
E_PLUS_ID = "5274008024585871702"
E_LINK_ID = "5271604874419647061"
E_BULB_ID = "5422439311196834318"
E_OUTLINE_ID = "5866384714507491897"
E_HIDDIFY_ID = "5940644462832127906"
E_MYINFO_ID = "5258011929993026890"
E_VERIFIED_ID = "5206607081334906820"
E_CONTACT_ID = "5458603043203327669"
E_CAPCUT_ID = "5364339557712020484"
E_DAYS_ID = "5382194935057372936"
E_SUMMARY_ID = "4960766907113276588"
E_QTY_ID = "5823347218056221496"
E_STORE_ID = "5229064374403998351"
E_ORDER_ID = "5841276284155467413"
E_HELP_ID = "5461117441612462242"
E_MENU_ID = "5427168083074628963"
E_QUESTION_ID = "5436113877181941026"
E_DOWN_ID = "5406745015365943482"
E_EMAIL_PREM_ID = "5253742260054409879"
E_PASS_PREM_ID = "5307843983102204243"
E_ACCESS_ID = "5296369303661067030"
E_WELCOME_ID = "5461151367559141950"
E_TOTAL_ID = "5409048419211682843"
E_EXPRESSVPN_ID = "5796153709931009517"
E_CANVA_ID = "6073593706600994956"
E_PICSART_ID = "5796409337794532823"
E_MANUS_ID = "6052855577271346213"
E_ALERT_ID = "5420323339723881652"
E_DEPOSIT_ID = "5409048419211682843"
E_KPAY_DEP_ID = "6201684659458280710"
E_WAVE_DEP_ID = "6201616575636704005"
E_BACK_DEP_ID = "5406745015365943482"
E_SUCCESS_DEP_ID = "5341498088408234504"
E_APPROVED_DEP_ID = "5206607081334906820"
E_REJECTED_DEP_ID = "5210952531676504517"
E_CHOOSE_PAY_ID = "5375338737028841420"

# Tags
E_TIP = tg_emoji("5841359499146825803", "⌨️")
E_STORE = tg_emoji(E_STORE_ID, "🛍️")
E_OUTLINE = tg_emoji(E_OUTLINE_ID, "📱")
E_HIDDIFY = tg_emoji(E_HIDDIFY_ID, "🔑")
E_CAPCUT = tg_emoji(E_CAPCUT_ID, "✂️")
E_ALIGHT = tg_emoji(E_ALIGHT_ID, "🌀")
E_CHATGPT = tg_emoji(E_CHATGPT_ID, "🤖")
E_SPOTIFY = tg_emoji(E_SPOTIFY_ID, "🎵")
E_GEMINI = tg_emoji(E_GEMINI_ID, "✨")
E_ZOOM = tg_emoji(E_ZOOM_ID, "📹")
E_GROK = tg_emoji(E_GROK_ID, "👁")
E_YOUTUBE = tg_emoji(E_YOUTUBE_ID, "▶️")
E_ORDER = tg_emoji(E_ORDER_ID, "🆔")
E_PRICE = tg_emoji("5197434882321567830", "💲")
E_LINK = tg_emoji(E_LINK_ID, "🔗")
E_BULB = tg_emoji(E_BULB_ID, "💡")
E_PLUS = tg_emoji(E_PLUS_ID, "➕")
E_WAVE = tg_emoji(E_WAVE_ID, "🌊")
E_KPAY = tg_emoji(E_KPAY_ID, "🔵")
E_MYINFO = tg_emoji(E_MYINFO_ID, "👤")
E_VERIFIED = tg_emoji(E_VERIFIED_ID, "✅")
E_DAYS = tg_emoji(E_DAYS_ID, "⏳")
E_SUMMARY = tg_emoji(E_SUMMARY_ID, "📦")
E_QTY = tg_emoji(E_QTY_ID, "📦")
E_QUESTION = tg_emoji(E_QUESTION_ID, "❓")
E_DOWN = tg_emoji(E_DOWN_ID, "⬇️")
E_EMAIL_PREM = tg_emoji(E_EMAIL_PREM_ID, "📧")
E_PASS_PREM = tg_emoji(E_PASS_PREM_ID, "🔑")
E_ACCESS = tg_emoji(E_ACCESS_ID, "🔒")
E_WELCOME = tg_emoji(E_WELCOME_ID, "🎉")
E_TOTAL = tg_emoji(E_TOTAL_ID, "💰")
E_EXPRESSVPN = tg_emoji(E_EXPRESSVPN_ID, "🛡️")
E_CANVA = tg_emoji(E_CANVA_ID, "🎨")
E_PICSART = tg_emoji(E_PICSART_ID, "🖼️")
E_MANUS = tg_emoji(E_MANUS_ID, "🤖")

PROD_INFO_DEFAULT = {
    "capcut": (E_CAPCUT, "CapCut", "Team 35 Days"),
    "alight": (E_ALIGHT, "Alight Motion", "Private - 1 Year"),
    "gemini_pro": (E_GEMINI, "Gemini Pro", "1 Year"),
    "gemini_veo": (E_GEMINI, "Veo3 Ultra", "25K Credit"),
    "zoom": (E_ZOOM, "Zoom Premium", "100p | 28 Days"),
    "grok_7": (E_GROK, "Grok", "Super 7 Days"),
    "grok_30": (E_GROK, "Grok", "Super 30 Days"),
    "youtube": (E_YOUTUBE, "YouTube Premium", "Individual 1 Month"),
    "chatgpt_plus": (E_CHATGPT, "ChatGPT Plus", "1 Month"),
    "chatgpt_go": (E_CHATGPT, "ChatGPT Go", "3 Month"),
    "chatgpt_renew": (E_CHATGPT, "ChatGPT Plus Renew", "1 Month"),
    "chatgpt_biz": (E_CHATGPT, "ChatGPT Business", "1 Month"),
    "spotify_2": (E_SPOTIFY, "Spotify", "2 Months Individual"),
    "spotify_3": (E_SPOTIFY, "Spotify", "3 Months Individual"),
    "expressvpn": (E_EXPRESSVPN, "Express VPN", "1 Month"),
    "expressvpn_year": (E_EXPRESSVPN, "Express VPN", "1 Year"),
    "canva": (E_CANVA, "Canva Edu", "Lifetime"),
    "picsart": (E_PICSART, "Picsart", "1 Month"),
    "manus": (E_MANUS, "Manus", "7 Days - 8000 Credit")
}

def get_prod_info():
    db = load_db(SETTINGS_FILE)
    info = db.get("prod_info", PROD_INFO_DEFAULT)
    return info

def save_prod_info(info):
    db = load_db(SETTINGS_FILE)
    db["prod_info"] = info
    save_db(SETTINGS_FILE, db)

# --- Beautiful Account Formatting ---
def format_acc_details(raw_data):
    raw = str(raw_data).strip()
    email = ""
    pwd = ""
    if ":" in raw:
        parts = raw.split(":", 1)
        email, pwd = parts[0].strip(), parts[1].strip()
    elif "\n" in raw:
        parts = raw.split("\n", 1)
        email, pwd = parts[0].strip(), parts[1].strip()
    else:
        return f"<code>{raw}</code>"
    formatted = f"{E_EMAIL_PREM} <b>Email:</b>\n<code>{email}</code>\n\n"
    formatted += f"{E_PASS_PREM} <b>Password:</b>\n<code>{pwd}</code>"
    return formatted

# --- Raw API Requests ---
def send_styled(chat_id, text, kb_json, mid=None):
    payload = {
        "chat_id": chat_id, "text": text, "parse_mode": "HTML",
        "reply_markup": kb_json, "link_preview_options": {"is_disabled": True}
    }
    if mid:
        payload["message_id"] = mid
        res = requests.post(f"https://api.telegram.org/bot{API_TOKEN}/editMessageText", json=payload)
        if not res.json().get('ok'):
            requests.post(f"https://api.telegram.org/bot{API_TOKEN}/deleteMessage", json={"chat_id": chat_id, "message_id": mid})
            del payload["message_id"]
            return requests.post(f"https://api.telegram.org/bot{API_TOKEN}/sendMessage", json=payload)
        return res
    else:
        return requests.post(f"https://api.telegram.org/bot{API_TOKEN}/sendMessage", json=payload)

def send_photo_with_raw_keyboard(chat_id, photo_url, caption, reply_markup=None):
    if not photo_url:
        payload_text = {"chat_id": chat_id, "text": caption, "parse_mode": "HTML"}
        if reply_markup:
            payload_text["reply_markup"] = json.dumps(reply_markup)
        requests.post(f"https://api.telegram.org/bot{API_TOKEN}/sendMessage", data=payload_text)
        return
    payload = {"chat_id": chat_id, "photo": photo_url, "caption": caption, "parse_mode": "HTML"}
    if reply_markup:
        payload["reply_markup"] = json.dumps(reply_markup)
    res = requests.post(f"https://api.telegram.org/bot{API_TOKEN}/sendPhoto", data=payload)
    if not res.json().get('ok'):
        payload_text = {"chat_id": chat_id, "text": caption, "parse_mode": "HTML"}
        if reply_markup:
            payload_text["reply_markup"] = json.dumps(reply_markup)
        requests.post(f"https://api.telegram.org/bot{API_TOKEN}/sendMessage", data=payload_text)

# --- Keyboards ---
def get_stock_count(prod_key):
    db = load_db(STOCK_FILE)
    group_map = {
        "chatgpt": ["chatgpt_plus", "chatgpt_renew", "chatgpt_biz", "chatgpt_go"],
        "spotify":  ["spotify_2", "spotify_3"],
        "grok":     ["grok_7", "grok_30"],
        "gemini":   ["gemini_pro", "gemini_veo"],
        "expressvpn": ["expressvpn", "expressvpn_year"],
    }
    if prod_key in group_map:
        return sum(len(db.get(k, [])) for k in group_map[prod_key])
    return len(db.get(prod_key, []))

def get_main_menu(uid):
    rows = []
    if not is_hidden("out"):
        rows.append([{"text": "Outline VPN", "callback_data": "prod_out", "icon_custom_emoji_id": E_OUTLINE_ID, "style": "success"}])
    if not is_hidden("hid"):
        rows.append([{"text": "Hiddify / V2Ray", "callback_data": "prod_hid", "icon_custom_emoji_id": E_HIDDIFY_ID, "style": "primary"}])
    
    all_prods = [
        ("CapCut", "capcut", "5364339557712020484"), ("Alight Motion", "alight", E_ALIGHT_ID),
        ("ChatGPT", "chatgpt", E_CHATGPT_ID), ("Spotify", "spotify", E_SPOTIFY_ID),
        ("Grok", "grok", E_GROK_ID), ("Gemini", "gemini", E_GEMINI_ID),
        ("YouTube", "youtube", E_YOUTUBE_ID), ("Zoom", "zoom", E_ZOOM_ID),
        ("Express VPN", "expressvpn", E_EXPRESSVPN_ID),
        ("Canva Edu", "canva", E_CANVA_ID),
        ("Picsart", "picsart", E_PICSART_ID),
        ("Manus 7D", "manus", E_MANUS_ID)
    ]
    
    # Dynamic products from DB
    db_info = get_prod_info()
    for k, v in db_info.items():
        # Check if already in all_prods
        if not any(p[1] == k for p in all_prods):
            all_prods.append((v[1], k, E_STORE_ID))

    visible_prods = [p for p in all_prods if not is_hidden(p[1])]
    for i in range(0, len(visible_prods), 2):
        row = []
        for p in visible_prods[i:i+2]:
            stock_count = get_stock_count(p[1])
            if stock_count > 0:
                btn_text = f"{p[0]} [{stock_count}]"
                btn_style = "success" # Gemini အပါအဝင် stock ရှိရင် အစိမ်းရောင်ပြရန်
            else:
                btn_text = f"{p[0]} [❌]"
                btn_style = "danger"
            btn = {"text": btn_text, "callback_data": f"prod_{p[1]}", "icon_custom_emoji_id": p[2]}
            if btn_style: btn["style"] = btn_style
            row.append(btn)
        rows.append(row)

    if uid == ADMIN_ID:
        rows.append([
            {"text": "Add Stock", "callback_data": "admin_stock_btn", "icon_custom_emoji_id": E_STOCK_ADD_ID, "style": "primary"},
            {"text": "Visibility", "callback_data": "admin_vis_btn", "icon_custom_emoji_id": E_HIDE_ID}
        ])
        rows.append([{"text": "Add Product", "callback_data": "admin_add_prod", "icon_custom_emoji_id": E_PLUS_ID}])
    rows.append([{"text": "Deposit", "callback_data": "deposit_start", "icon_custom_emoji_id": "5409048419211682843", "style": "success"}])
    rows.append([{"text": "Balance", "callback_data": "check_balance", "icon_custom_emoji_id": "5402186569006210455", "style": "danger"}])
    rows.append([{"text": "🔄 Refresh", "callback_data": "refresh_menu", "style": "success"}])
    return {"inline_keyboard": rows}

def contact_admin_kb(back_data="back_home"):
    return {"inline_keyboard": [
        [{"text": "Contact Admin", "url": "https://t.me/minkhant8792", "icon_custom_emoji_id": "5458603043203327669"}],
        [{"text": "Back", "callback_data": back_data, "icon_custom_emoji_id": E_BACK_ID, "style": "danger"}]
    ]}

# --- VPN API Logic ---
def generate_outline_keys(server, gb, qty):
    api_url = OUTLINE_APIS.get(server)
    if not api_url: return []
    links = []
    bytes_limit = int(gb) * 1024 * 1024 * 1024
    try:
        for _ in range(qty):
            res = requests.post(f"{api_url}/access-keys", verify=False, timeout=10)
            if res.status_code == 201:
                data = res.json()
                key_id = data.get("id")
                requests.put(f"{api_url}/access-keys/{key_id}/data-limit", json={"limit": {"bytes": bytes_limit}}, verify=False, timeout=10)
                requests.put(f"{api_url}/access-keys/{key_id}/name", json={"name": f"FX-{gb}GB-{uuid.uuid4().hex[:8]}"}, verify=False, timeout=10)
                links.append(data.get("accessUrl"))
            time.sleep(0.5)
        return links
    except: return []

def generate_3xui_keys(days, gb, user_id, qty):
    if not XUI_URL: return []
    session = requests.Session()
    try:
        login_res = session.post(f"{XUI_URL}/login", data={"username": XUI_USERNAME, "password": XUI_PASSWORD}, verify=False, timeout=10)
        if not login_res.json().get('success'): return []
        sub_links = []
        add_client_url = f"{XUI_URL}/panel/api/inbounds/addClient"
        total_bytes = int(gb) * 1024 * 1024 * 1024
        expiry_time = int((time.time() + (days * 86400)) * 1000)
        for _ in range(qty):
            client_uuid = str(uuid.uuid4())
            sub_id = ''.join(random.choices(string.ascii_lowercase + string.digits, k=16))
            payload = {"id": INBOUND_ID, "settings": json.dumps({"clients": [{"id": client_uuid, "flow": "xtls-rprx-vision", "email": f"FX-{user_id}-{uuid.uuid4().hex[:8]}", "totalGB": total_bytes, "expiryTime": expiry_time, "enable": True, "tgId": "", "subId": sub_id}]})}
            res = session.post(add_client_url, json=payload, headers={"Accept": "application/json", "Content-Type": "application/json"}, verify=False, timeout=15)
            if res.json().get('success'): sub_links.append(f"{SUB_URL_BASE}{sub_id}")
            time.sleep(0.5)
        return sub_links
    except: return []

# --- Handlers ---

@bot.message_handler(commands=['clearstock'])
def clear_stock_cmd(m):
    if m.from_user.id == ADMIN_ID:
        save_db(STOCK_FILE, {})
        bot.reply_to(m, "✅ <b>All stock has been successfully cleared.</b>", parse_mode="HTML")

# --- Bot On/Off Commands ---
@bot.message_handler(commands=['off'])
def bot_off_cmd(m):
    if m.from_user.id != ADMIN_ID: return
    set_bot_status("off")
    bot.reply_to(m, "✅ Bot OFF လုပ်ပြီးပါပြီ။", parse_mode="HTML")

@bot.message_handler(commands=['on'])
def bot_on_cmd(m):
    if m.from_user.id != ADMIN_ID: return
    set_bot_status("on")
    bot.reply_to(m, "✅ Bot ON လုပ်ပြီးပါပြီ။", parse_mode="HTML")

# --- Ban/Unban Commands ---
@bot.message_handler(commands=['ban'])
def ban_user_cmd(m):
    if m.from_user.id != ADMIN_ID: return
    try:
        uid = m.text.split()[1]
        db = load_db(SETTINGS_FILE)
        banned = db.get("banned_users", [])
        if uid not in banned:
            banned.append(uid)
            db["banned_users"] = banned
            save_db(SETTINGS_FILE, db)
            bot.reply_to(m, f"✅ User {uid} ကို Ban လိုက်ပါပြီ။")
        else:
            bot.reply_to(m, "⚠️ ဒီ User က Ban ပြီးသားပါ။")
    except:
        bot.reply_to(m, "⚠️ Format: /ban USER_ID")

@bot.message_handler(commands=['unban'])
def unban_user_cmd(m):
    if m.from_user.id != ADMIN_ID: return
    try:
        uid = m.text.split()[1]
        db = load_db(SETTINGS_FILE)
        banned = db.get("banned_users", [])
        if uid in banned:
            banned.remove(uid)
            db["banned_users"] = banned
            save_db(SETTINGS_FILE, db)
            bot.reply_to(m, f"✅ User {uid} ကို Unban လိုက်ပါပြီ။")
        else:
            bot.reply_to(m, "⚠️ ဒီ User က Ban ထားတာ မဟုတ်ပါ။")
    except:
        bot.reply_to(m, "⚠️ Format: /unban USER_ID")

@bot.message_handler(commands=['start'])
def start_cmd(m):
    uid = m.from_user.id
    username = m.from_user.username or "No Username"
    first_name = m.from_user.first_name
    
    if not check_access(uid):
        bot.send_message(m.chat.id, "❌ သင်သည် Bot အသုံးပြုခွင့် ပိတ်ပင်ခံထားရပါသည်။")
        return

    add_user(uid, first_name)
    
    # Admin notification on start
    admin_msg = f"🔔 <b>New User Started Bot!</b>\n👤 Name: {first_name}\n🆔 ID: <code>{uid}</code>\n🔗 Username: @{username}"
    bot.send_message(ADMIN_ID, admin_msg, parse_mode="HTML")

    tz = pytz.timezone('Asia/Yangon')
    now = datetime.now(tz).strftime("%A, %B %d")
    reply_markup = {
        "keyboard": [
            [{"text": "Discover Products", "icon_custom_emoji_id": "5229064374403998351"}],
            [{"text": "Contact Admin", "icon_custom_emoji_id": "5458603043203327669"}, {"text": "My Info", "icon_custom_emoji_id": "5258011929993026890"}],
            [{"text": "Order History", "icon_custom_emoji_id": "5841276284155467413"}],
            [{"text": "Help", "icon_custom_emoji_id": "5461117441612462242"}],
            [{"text": "Main Menu", "icon_custom_emoji_id": "5427168083074628963"}]
        ],
        "resize_keyboard": True
    }
    caption = f"{first_name} — Hope your day is going smoothly\nTime: <i>{now}</i>.\n\n{E_TIP} <b>Tip:</b> Use the menu below your message box."
    send_photo_with_raw_keyboard(m.chat.id, None, caption, reply_markup)
    send_styled(m.chat.id, f"{E_STORE} <b>Discover our products:</b>", get_main_menu(uid))

@bot.message_handler(func=lambda m: m.text and any(btn in m.text for btn in ["Discover", "Contact", "My Info", "History", "Help", "Main Menu"]))
def text_reply(m):
    uid = m.from_user.id
    if not check_access(uid): return
    if uid != ADMIN_ID and get_bot_status() == "off":
        bot.send_message(m.chat.id, "⚠️ Bot သည် ခေတ္တပိတ်ထားပါသည်။ Admin ကို ဆက်သွယ်ပါ။")
        return

    text = m.text
    if "Discover" in text or "Main Menu" in text:
        msg = f"{E_WELCOME} <b>Welcome to Niko Digital Store Bot!</b>\n\nChoose an option below {E_DOWN}"
        send_styled(m.chat.id, msg, get_main_menu(uid))
    elif "Contact" in text:
        send_styled(m.chat.id, "<b>Contact Admin</b>\nReach out anytime:\n@minkhant8792", contact_admin_kb())
    elif "My Info" in text:
        db = load_db(USERS_FILE)
        joined = db.get(str(uid), {}).get("joined", "Unknown")
        balance = get_wallet_balance(uid)
        msg = f"{E_MYINFO} <b>My Info</b>\n\n<b>Name:</b> {m.from_user.first_name}\n<b>ID:</b> <code>{uid}</code>\n<b>Joined:</b> {joined}\n💰 <b>Balance:</b> {balance:,} MMK"
        send_styled(m.chat.id, msg, contact_admin_kb())
    elif "History" in text:
        history = load_db(HISTORY_FILE).get(str(uid), [])
        history_text = "\n".join([f"• #{h.get('oid')} {h.get('desc')} – {h.get('status')}" for h in reversed(history[:15])]) or "No orders found."
        send_styled(m.chat.id, f"{E_ORDER} <b>Order History</b>\n\n{history_text}", contact_admin_kb())
    elif "Help" in text:
        msg = f"{E_QUESTION} <b>Help</b>\n\nChoose product → Pay → Send screenshot.\nSupport: @minkhant8792"
        send_styled(m.chat.id, msg, contact_admin_kb())

@bot.callback_query_handler(func=lambda call: True)
def query_handler(call):
    uid, cid, mid = call.from_user.id, call.message.chat.id, call.message.message_id
    data = call.data
    if not check_access(uid): return
    if uid != ADMIN_ID and get_bot_status() == "off": return

    if data == "back_home":
        send_styled(cid, f"{E_STORE} <b>Discover our products:</b>", get_main_menu(uid), mid)
    elif data == "refresh_menu":
        send_styled(cid, f"{E_STORE} <b>Discover our products:</b>", get_main_menu(uid), mid)
    elif data == "admin_vis_btn" and uid == ADMIN_ID:
        prods = [("Outline", "out"), ("Hiddify", "hid")]
        info = get_prod_info()
        for k, v in info.items(): prods.append((v[1], k))
        kb = {"inline_keyboard": []}
        for n, pr in prods:
            status = "🔴 Hidden" if is_hidden(pr) else "🟢 Visible"
            kb["inline_keyboard"].append([{"text": f"{n} [{status}]", "callback_data": f"tvis_{pr}"}])
        kb["inline_keyboard"].append([{"text": "Back", "callback_data": "back_home", "style": "danger"}])
        send_styled(cid, f"{tg_emoji(E_HIDE_ID, '👁‍🗨')} <b>Manage Visibility:</b>", kb, mid)
    elif data.startswith("tvis_") and uid == ADMIN_ID:
        toggle_visibility(data[5:])
        query_handler(types.CallbackQuery(id=call.id, from_user=call.from_user, message=call.message, data="admin_vis_btn", chat_instance=call.chat_instance))
    elif data == "admin_add_prod" and uid == ADMIN_ID:
        sent = bot.send_message(cid, "✍️ Product သစ်ထည့်ရန် အောက်ပါအတိုင်း ပို့ပေးပါ:\n<code>key | name | price | description</code>\nဥပမာ: <code>netflix | Netflix Premium | 5000 | 1 Month Plan</code>", parse_mode="HTML")
        bot.register_next_step_handler(sent, process_add_prod)
    elif data == "admin_stock_btn" and uid == ADMIN_ID:
        info = get_prod_info()
        kb = {"inline_keyboard": []}
        for k, v in info.items():
            kb["inline_keyboard"].append([{"text": f"Add {v[1]}", "callback_data": f"astk_{k}"}])
        kb["inline_keyboard"].append([{"text": "Back", "callback_data": "back_home", "style": "danger"}])
        send_styled(cid, "📦 <b>Select Product to Add Stock:</b>", kb, mid)
    elif data.startswith("astk_") and uid == ADMIN_ID:
        p = data[5:]
        sent = bot.send_message(cid, f"✍️ Send account details for <b>{p.upper()}</b>:", parse_mode="HTML")
        bot.register_next_step_handler(sent, process_stock, p)
    elif data.startswith("prod_"):
        prod = data[5:]
        price = get_price(prod)
        info = get_prod_info().get(prod, (E_STORE, prod.title(), ""))
        icon, name, desc = info[0], info[1], info[2]
        text = f"{icon} <b>{name}</b>\n{desc}\n\nPrice: <b>{price:,} MMK</b>"
        kb = {"inline_keyboard": [
            [{"text": f"Buy Now ({price:,} MMK)", "callback_data": f"buy_acc_{prod}_{price}"}],
            [{"text": "Back", "callback_data": "back_home", "style": "danger"}]
        ]}
        send_styled(cid, text, kb, mid)
    elif data.startswith("buy_acc_"):
        parts = data.split("_")
        prod = "_".join(parts[2:-1])
        price = int(parts[-1])
        if get_stock_count(prod) == 0:
            send_styled(cid, "⚠️ Stock ကုန်နေပါပြီ။", contact_admin_kb(), mid)
            return
        balance = get_wallet_balance(uid)
        if balance >= price:
            acc = pop_stock(prod)
            if not acc: return
            deduct_wallet_balance(uid, price)
            oid = ''.join(random.choices(string.digits, k=5))
            info = get_prod_info().get(prod, (E_STORE, prod.title(), ""))
            text = f"✅ <b>Order confirmed!</b>\n\n{info[0]} <b>{info[1]}</b>\nID: #{oid}\n\n<b>Account:</b>\n{format_acc_details(acc['data'])}"
            add_order_history(uid, oid, info[1], "confirmed", datetime.now().strftime('%Y-%m-%d'))
            send_styled(cid, text, {"inline_keyboard": [[{"text": "Contact Admin", "url": "https://t.me/minkhant8792"}]]}, mid)
        else:
            oid = ''.join(random.choices(string.digits, k=5))
            pending = load_db(PENDING_FILE)
            pending[oid] = {"uid": uid, "product": prod, "total": price, "qty": 1}
            save_db(PENDING_FILE, pending)
            kb = {"inline_keyboard": [
                [{"text": "KPay", "callback_data": f"pay_kpy_{oid}"}, {"text": "Wave", "callback_data": f"pay_wav_{oid}"}],
                [{"text": "Cancel", "callback_data": "back_home", "style": "danger"}]
            ]}
            send_styled(cid, f"💰 Balance မလောက်ပါ။ ကျေးဇူးပြု၍ ငွေပေးချေပါ သို့မဟုတ် Deposit လုပ်ပါ။\nTotal: {price:,} MMK", kb, mid)
    elif data.startswith("pay_"):
        parts = data.split("_")
        method, oid = parts[1], parts[2]
        pending = load_db(PENDING_FILE)
        if oid not in pending: return
        order = pending[oid]
        qr = KBZPAY_QR_URL if method == "kpy" else WAVEPAY_QR_URL
        acc = KBZPAY_ACCOUNT if method == "kpy" else WAVEPAY_ACCOUNT
        name = KBZPAY_NAME if method == "kpy" else WAVEPAY_NAME
        caption = f"💳 <b>{method.upper()} Payment</b>\n\nPhone: <code>{acc}</code>\nName: {name}\nAmount: <b>{order['total']:,} MMK</b>\n\nReceipt ပို့ပေးပါ။"
        bot.delete_message(cid, mid)
        bot.send_photo(cid, qr, caption=caption, parse_mode="HTML")
    elif data == "deposit_start":
        kb = {"inline_keyboard": [[{"text": "KPay", "callback_data": "dep_kpy", "icon_custom_emoji_id": "6201684659458280710"}, {"text": "Wave", "callback_data": "dep_wav", "icon_custom_emoji_id": "6201616575636704005"}], [{"text": "Back", "callback_data": "back_home"}]]}
        send_styled(cid, "💳 Deposit လုပ်မည့် နည်းလမ်း ရွေးပါ:", kb, mid)
    elif data.startswith("dep_"):
        method = data[4:]
        dep_db = load_db(DEPOSIT_FILE)
        dep_db[str(uid)] = {"method": method, "status": "waiting_receipt"}
        save_db(DEPOSIT_FILE, dep_db)
        bot.send_message(cid, f"💳 {method.upper()} ဖြင့် ငွေလွှဲပြီး Receipt ပို့ပေးပါ။\nPhone: 09682764695\nName: Thant Zin Maung")
    elif data == "check_balance":
        balance = get_wallet_balance(uid)
        send_styled(cid, f"💰 <b>Your Balance: {balance:,} MMK</b>", contact_admin_kb(), mid)
    elif data == "alert_confirm" and uid == ADMIN_ID:
        text = _pending_alert.pop(ADMIN_ID, None)
        if text: _do_broadcast(cid, text)
    elif data == "alert_cancel" and uid == ADMIN_ID:
        _pending_alert.pop(ADMIN_ID, None)
        bot.send_message(cid, "❌ Alert cancelled.")

def process_add_prod(m):
    if m.from_user.id != ADMIN_ID: return
    try:
        parts = m.text.split("|")
        key, name, price, desc = parts[0].strip(), parts[1].strip(), int(parts[2].strip()), parts[3].strip()
        info = get_prod_info()
        info[key] = (E_STORE, name, desc)
        save_prod_info(info)
        set_price(key, price)
        bot.reply_to(m, f"✅ Product <b>{name}</b> ကို ထည့်သွင်းပြီးပါပြီ။", parse_mode="HTML")
    except:
        bot.reply_to(m, "⚠️ Format မှားနေပါသည်။ ပြန်စမ်းကြည့်ပါ။")

def process_stock(m, p):
    if m.from_user.id != ADMIN_ID: return
    db = load_db(STOCK_FILE)
    if p not in db: db[p] = []
    db[p].append({"data": m.text.strip(), "added": datetime.now().strftime('%Y-%m-%d')})
    save_db(STOCK_FILE, db)
    bot.reply_to(m, f"✅ Stock added for {p.upper()}!")

# --- OCR & Receipt Logic ---
def ocr_extract_amount(file_id):
    if not OCR_AVAILABLE: return None
    try:
        file_info = bot.get_file(file_id)
        res = requests.get(f"https://api.telegram.org/file/bot{API_TOKEN}/{file_info.file_path}")
        img = Image.open(io.BytesIO(res.content))
        text = pytesseract.image_to_string(img, lang="mya+eng")
        # Convert Myanmar digits to Arabic
        my_digits = "၀၁၂၃၄၅၆၇၈၉"
        for i, d in enumerate(my_digits): text = text.replace(d, str(i))
        nums = re.findall(r'[\d,]+', text)
        candidates = []
        for n in nums:
            try:
                v = int(n.replace(",", ""))
                if v >= 100: candidates.append(v)
            except: pass
        return max(candidates) if candidates else None
    except: return None

@bot.message_handler(content_types=['photo'])
def handle_photo(message):
    uid = message.from_user.id
    username = message.from_user.username or message.from_user.first_name
    file_id = message.photo[-1].file_id
    
    # Send to admin anyway
    admin_cap = f"📸 <b>New Receipt Received!</b>\n👤 User: @{username} (<code>{uid}</code>)"
    bot.send_photo(ADMIN_ID, file_id, caption=admin_cap, parse_mode="HTML")

    # Deposit Check
    dep_db = load_db(DEPOSIT_FILE)
    if str(uid) in dep_db and dep_db[str(uid)].get("status") == "waiting_receipt":
        bot.reply_to(message, "⏳ Receipt စစ်နေပါတယ်...")
        amt = ocr_extract_amount(file_id)
        if amt:
            add_wallet_balance(uid, amt)
            dep_db[str(uid)]["status"] = "approved"
            save_db(DEPOSIT_FILE, dep_db)
            bot.reply_to(message, f"✅ Deposit Approved! <b>{amt:,} MMK</b> added.", parse_mode="HTML")
            bot.send_message(ADMIN_ID, f"✅ Auto Deposit: {amt:,} MMK for @{username}")
        else:
            bot.reply_to(message, "⚠️ OCR မဖတ်နိုင်ပါ။ Admin မှ စစ်ဆေးပေးပါမည်။")
        return

    # Order Check
    pending = load_db(PENDING_FILE)
    user_orders = [oid for oid, v in pending.items() if v.get('uid') == uid]
    if user_orders:
        oid = user_orders[-1]
        order = pending[oid]
        bot.reply_to(message, "⏳ Payment စစ်နေပါတယ်...")
        amt = ocr_extract_amount(file_id)
        if amt == order['total']:
            bot.reply_to(message, "✅ Payment Verified!")
            auto_deliver_order(oid, uid)
        else:
            bot.reply_to(message, f"⚠️ Amount မကိုက်ညီပါ။ (Expected: {order['total']:,}, Detected: {amt if amt else 'None'})")

def auto_deliver_order(oid, uid):
    pending = load_db(PENDING_FILE)
    if oid not in pending: return
    order = pending[oid]
    prod = order['product']
    acc = pop_stock(prod)
    if acc:
        info = get_prod_info().get(prod, (E_STORE, prod.title(), ""))
        text = f"✅ <b>Payment Verified! Order Confirmed!</b>\n\n{info[0]} <b>{info[1]}</b>\n\n<b>Account:</b>\n{format_acc_details(acc['data'])}"
        bot.send_message(uid, text, parse_mode="HTML")
        add_order_history(uid, oid, info[1], "confirmed", datetime.now().strftime('%Y-%m-%d'))
        del pending[oid]
        save_db(PENDING_FILE, pending)
    else:
        bot.send_message(uid, "⚠️ Stock ကုန်သွားပါပြီ။ Admin ကို ဆက်သွယ်ပါ။")

# --- Alert / Broadcast ---
_pending_alert = {}
@bot.message_handler(commands=['alert'])
def alert_cmd(m):
    if m.from_user.id != ADMIN_ID: return
    text = m.text.replace("/alert", "").strip()
    if not text:
        bot.reply_to(m, "✍️ Alert ပို့မည့်စာသား ရိုက်ပေးပါ။")
        bot.register_next_step_handler(m, lambda msg: alert_cmd(msg))
        return
    _pending_alert[ADMIN_ID] = text
    kb = {"inline_keyboard": [[{"text": "✅ Send All", "callback_data": "alert_confirm", "icon_custom_emoji_id": "5206607081334906820", "style": "success"}, {"text": "❌ Cancel", "callback_data": "alert_cancel", "icon_custom_emoji_id": "6084482488078437565", "style": "danger"}]]}
    bot.send_message(m.chat.id, f"🔔 <b>Alert Preview:</b>\n\n{text}", parse_mode="HTML", reply_markup=json.dumps(kb))

def _do_broadcast(admin_chat_id, text):
    users = load_db(USERS_FILE)
    bot.send_message(admin_chat_id, "🚀 Alert ပို့နေပါတယ်...")
    success = 0
    for uid in users:
        try:
            bot.send_message(int(uid), f"🔔 <b>အသိပေးချက် (Alert)</b>\n\n{text}", parse_mode="HTML")
            success += 1
            time.sleep(0.05)
        except: pass
    bot.send_message(admin_chat_id, f"✅ Users {success} ယောက်ထံ Alert ပို့ပြီးပါပြီ။")

# --- Set Price Command ---
@bot.message_handler(commands=['setprice'])
def setprice_cmd(m):
    if m.from_user.id != ADMIN_ID: return
    try:
        parts = m.text.split()
        prod, price = parts[1], int(parts[2])
        set_price(prod, price)
        bot.reply_to(m, f"✅ {prod} ဈေးနှုန်းကို {price:,} MMK သို့ ပြောင်းလဲပြီးပါပြီ။")
    except:
        bot.reply_to(m, "⚠️ Format: /setprice PRODUCT_KEY PRICE")

@bot.message_handler(commands=['prices'])
def prices_cmd(m):
    if m.from_user.id != ADMIN_ID: return
    info = get_prod_info()
    text = "💰 <b>Current Prices:</b>\n\n"
    for k, v in info.items():
        text += f"• {v[1]} ({k}): {get_price(k):,}\n"
    bot.send_message(m.chat.id, text, parse_mode="HTML")

# --- Error Handling & Polling ---
while True:
    try:
        bot.infinity_polling(timeout=60, long_polling_timeout=20)
    except Exception:
        print(traceback.format_exc())
        time.sleep(5)
