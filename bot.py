import os
import re
import time
import logging
import threading
import html
import sqlite3
from datetime import datetime, timedelta

import requests
import phonenumbers
from flask import Flask, request, jsonify
import telebot
from telebot.types import InlineKeyboardMarkup, InlineKeyboardButton, CopyTextButton

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s"
)
logger = logging.getLogger(__name__)

# ─── Credentials ────────────────────────────────────────────────────────────

def _resolve_telegram_creds():
    val_a = os.environ.get("8039092949:AAELNeTiQNmwVb7bUvbZ0vfkpVMPH4z9uqk", "")
    val_b = os.environ.get("-1003786953166", "")

    def is_token(v):
        return bool(re.match(r"^\d+:[A-Za-z0-9_\-]{30,}$", v))

    def is_group_id(v):
        return v.lstrip("-").isdigit()

    if is_token(val_a) and is_group_id(val_b):
        return val_a, int(val_b)
    elif is_token(val_b) and is_group_id(val_a):
        logger.warning("TELEGRAM_BOT_TOKEN and OTP_GROUP_ID appear swapped — auto-correcting.")
        return val_b, int(val_a)
    raise ValueError(
        "Cannot resolve Telegram credentials. "
        "Ensure TELEGRAM_BOT_TOKEN is a bot token and OTP_GROUP_ID is a numeric group ID."
    )

BOT_TOKEN = "8039092949:AAELNeTiQNmWb7bUvbZOvfkpVMPH4z9udA..." 
OTP_GROUP_ID = -1003786953166


POLL_INTERVAL  = 5    # seconds between polls

# ─── Multi-panel config ───────────────────────────────────────────────────────
# Add or remove panels here. Each dict needs url / username / password.
# Uncomment a second entry to pull from a second panel simultaneously.
PANELS = [
    {
        "url":      "http://135.125.222.224/ints",
        "username": "mubeenawan6688",
        "password": "muneer123",
    },
    # {
    #     "url":      "https://panel2.example.com/api",
    #     "username": "user2",
    #     "password": "pass2",
    # },
]

# ─── Number-bot DB (read-only) ────────────────────────────────────────────────
# Set NUMBER_BOT_DB to the full path of the number-renting bot's SQLite file.
# Leave empty to skip private-inbox DMs entirely.
NUMBER_BOT_DB = os.environ.get("NUMBER_BOT_DB", "database.db")

# ─── Telegram bot ────────────────────────────────────────────────────────────

bot = telebot.TeleBot(BOT_TOKEN)
app = Flask(__name__)

# ─── Country data ────────────────────────────────────────────────────────────

COUNTRY_DATA = {
    "AF":("🇦🇫","AF"), "AL":("🇦🇱","AL"), "DZ":("🇩🇿","DZ"), "AD":("🇦🇩","AD"),
    "AO":("🇦🇴","AO"), "AG":("🇦🇬","AG"), "AR":("🇦🇷","AR"), "AM":("🇦🇲","AM"),
    "AU":("🇦🇺","AU"), "AT":("🇦🇹","AT"), "AZ":("🇦🇿","AZ"), "BS":("🇧🇸","BS"),
    "BH":("🇧🇭","BH"), "BD":("🇧🇩","BD"), "BB":("🇧🇧","BB"), "BY":("🇧🇾","BY"),
    "BE":("🇧🇪","BE"), "BZ":("🇧🇿","BZ"), "BJ":("🇧🇯","BJ"), "BT":("🇧🇹","BT"),
    "BO":("🇧🇴","BO"), "BA":("🇧🇦","BA"), "BW":("🇧🇼","BW"), "BR":("🇧🇷","BR"),
    "BN":("🇧🇳","BN"), "BG":("🇧🇬","BG"), "BF":("🇧🇫","BF"), "BI":("🇧🇮","BI"),
    "CV":("🇨🇻","CV"), "KH":("🇰🇭","KH"), "CM":("🇨🇲","CM"), "CA":("🇨🇦","CA"),
    "CF":("🇨🇫","CF"), "TD":("🇹🇩","TD"), "CL":("🇨🇱","CL"), "CN":("🇨🇳","CN"),
    "CO":("🇨🇴","CO"), "KM":("🇰🇲","KM"), "CG":("🇨🇬","CG"), "CD":("🇨🇩","CD"),
    "CR":("🇨🇷","CR"), "HR":("🇭🇷","HR"), "CU":("🇨🇺","CU"), "CY":("🇨🇾","CY"),
    "CZ":("🇨🇿","CZ"), "DK":("🇩🇰","DK"), "DJ":("🇩🇯","DJ"), "DM":("🇩🇲","DM"),
    "DO":("🇩🇴","DO"), "EC":("🇪🇨","EC"), "EG":("🇪🇬","EG"), "SV":("🇸🇻","SV"),
    "GQ":("🇬🇶","GQ"), "ER":("🇪🇷","ER"), "EE":("🇪🇪","EE"), "SZ":("🇸🇿","SZ"),
    "ET":("🇪🇹","ET"), "FJ":("🇫🇯","FJ"), "FI":("🇫🇮","FI"), "FR":("🇫🇷","FR"),
    "GA":("🇬🇦","GA"), "GM":("🇬🇲","GM"), "GE":("🇬🇪","GE"), "DE":("🇩🇪","DE"),
    "GH":("🇬🇭","GH"), "GR":("🇬🇷","GR"), "GD":("🇬🇩","GD"), "GT":("🇬🇹","GT"),
    "GN":("🇬🇳","GN"), "GW":("🇬🇼","GW"), "GY":("🇬🇾","GY"), "HT":("🇭🇹","HT"),
    "HN":("🇭🇳","HN"), "HU":("🇭🇺","HU"), "IS":("🇮🇸","IS"), "IN":("🇮🇳","IN"),
    "ID":("🇮🇩","ID"), "IR":("🇮🇷","IR"), "IQ":("🇮🇶","IQ"), "IE":("🇮🇪","IE"),
    "IL":("🇮🇱","IL"), "IT":("🇮🇹","IT"), "JM":("🇯🇲","JM"), "JP":("🇯🇵","JP"),
    "JO":("🇯🇴","JO"), "KZ":("🇰🇿","KZ"), "KE":("🇰🇪","KE"), "KI":("🇰🇮","KI"),
    "KP":("🇰🇵","KP"), "KR":("🇰🇷","KR"), "KW":("🇰🇼","KW"), "KG":("🇰🇬","KG"),
    "LA":("🇱🇦","LA"), "LV":("🇱🇻","LV"), "LB":("🇱🇧","LB"), "LS":("🇱🇸","LS"),
    "LR":("🇱🇷","LR"), "LY":("🇱🇾","LY"), "LI":("🇱🇮","LI"), "LT":("🇱🇹","LT"),
    "LU":("🇱🇺","LU"), "MG":("🇲🇬","MG"), "MW":("🇲🇼","MW"), "MY":("🇲🇾","MY"),
    "MV":("🇲🇻","MV"), "ML":("🇲🇱","ML"), "MT":("🇲🇹","MT"), "MH":("🇲🇭","MH"),
    "MR":("🇲🇷","MR"), "MU":("🇲🇺","MU"), "MX":("🇲🇽","MX"), "FM":("🇫🇲","FM"),
    "MD":("🇲🇩","MD"), "MC":("🇲🇨","MC"), "MN":("🇲🇳","MN"), "ME":("🇲🇪","ME"),
    "MA":("🇲🇦","MA"), "MZ":("🇲🇿","MZ"), "MM":("🇲🇲","MM"), "NA":("🇳🇦","NA"),
    "NR":("🇳🇷","NR"), "NP":("🇳🇵","NP"), "NL":("🇳🇱","NL"), "NZ":("🇳🇿","NZ"),
    "NI":("🇳🇮","NI"), "NE":("🇳🇪","NE"), "NG":("🇳🇬","NG"), "NO":("🇳🇴","NO"),
    "OM":("🇴🇲","OM"), "PK":("🇵🇰","PK"), "PW":("🇵🇼","PW"), "PA":("🇵🇦","PA"),
    "PG":("🇵🇬","PG"), "PY":("🇵🇾","PY"), "PE":("🇵🇪","PE"), "PH":("🇵🇭","PH"),
    "PL":("🇵🇱","PL"), "PT":("🇵🇹","PT"), "QA":("🇶🇦","QA"), "RO":("🇷🇴","RO"),
    "RU":("🇷🇺","RU"), "RW":("🇷🇼","RW"), "KN":("🇰🇳","KN"), "LC":("🇱🇨","LC"),
    "VC":("🇻🇨","VC"), "WS":("🇼🇸","WS"), "SM":("🇸🇲","SM"), "ST":("🇸🇹","ST"),
    "SA":("🇸🇦","SA"), "SN":("🇸🇳","SN"), "RS":("🇷🇸","RS"), "SC":("🇸🇨","SC"),
    "SL":("🇸🇱","SL"), "SG":("🇸🇬","SG"), "SK":("🇸🇰","SK"), "SI":("🇸🇮","SI"),
    "SB":("🇸🇧","SB"), "SO":("🇸🇴","SO"), "ZA":("🇿🇦","ZA"), "SS":("🇸🇸","SS"),
    "ES":("🇪🇸","ES"), "LK":("🇱🇰","LK"), "SD":("🇸🇩","SD"), "SR":("🇸🇷","SR"),
    "SE":("🇸🇪","SE"), "CH":("🇨🇭","CH"), "SY":("🇸🇾","SY"), "TW":("🇹🇼","TW"),
    "TJ":("🇹🇯","TJ"), "TZ":("🇹🇿","TZ"), "TH":("🇹🇭","TH"), "TL":("🇹🇱","TL"),
    "TG":("🇹🇬","TG"), "TO":("🇹🇴","TO"), "TT":("🇹🇹","TT"), "TN":("🇹🇳","TN"),
    "TR":("🇹🇷","TR"), "TM":("🇹🇲","TM"), "TV":("🇹🇻","TV"), "UG":("🇺🇬","UG"),
    "UA":("🇺🇦","UA"), "AE":("🇦🇪","AE"), "GB":("🇬🇧","GB"), "US":("🇺🇸","US"),
    "UY":("🇺🇾","UY"), "UZ":("🇺🇿","UZ"), "VU":("🇻🇺","VU"), "VE":("🇻🇪","VE"),
    "VN":("🇻🇳","VN"), "YE":("🇾🇪","YE"), "ZM":("🇿🇲","ZM"), "ZW":("🇿🇼","ZW"),
    "PS":("🇵🇸","PS"), "GW":("🇬🇼","GW"),
}

# ─── Panel session ────────────────────────────────────────────────────────────

class PanelSession:
    """Manages a persistent authenticated session with one Sniper SMS panel."""

    def __init__(self, url: str, username: str, password: str):
        self.base_url = url.rstrip("/")
        self.username = username
        self.password = password
        self.session  = requests.Session()
        self.session.headers.update({
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
            "Accept": "application/json, text/javascript, */*; q=0.01",
        })
        self._logged_in = False
        self._sesskey: str = ""
        self._lock = threading.Lock()
        self._consecutive_errors = 0

    def _solve_captcha(self) -> int:
        resp = self.session.get(f"{self.base_url}/login", timeout=15)
        m = re.search(r"What is (\d+) \+ (\d+)", resp.text)
        if not m:
            raise RuntimeError("Could not find captcha in login page")
        return int(m.group(1)) + int(m.group(2))

    def login(self) -> bool:
        try:
            answer = self._solve_captcha()
            resp = self.session.post(
                f"{self.base_url}/signin",
                data={"username": self.username, "password": self.password, "capt": answer},
                allow_redirects=False,
                timeout=15,
            )
            location = resp.headers.get("location", "")
            if "login" in location.lower():
                logger.error(f"Panel login failed for {self.base_url} — wrong credentials or captcha")
                return False
            landing = self.session.get(
                f"{self.base_url}/{location.lstrip('./')}", timeout=15
            )
            m = re.search(r"sesskey=([A-Za-z0-9+/=]+)", landing.text)
            self._sesskey = m.group(1) if m else ""
            self._logged_in = True
            self._consecutive_errors = 0
            logger.info(f"Panel login successful: {self.base_url}")
            return True
        except Exception as e:
            logger.error(f"Panel login error ({self.base_url}): {e}")
            return False

    def _refresh_sesskey(self) -> bool:
        try:
            resp = self.session.get(f"{self.base_url}/agent/SMSCDRReports", timeout=15)
            if "login" in resp.url or "account login" in resp.text[:300].lower():
                return False
            m = re.search(r"sesskey=([A-Za-z0-9+/=]+)", resp.text)
            if m:
                self._sesskey = m.group(1)
                return True
        except Exception as e:
            logger.warning(f"Sesskey refresh failed ({self.base_url}): {e}")
        return False

    def fetch_sms(self, date_from: str, date_to: str) -> list[list]:
        with self._lock:
            if not self._logged_in:
                if not self.login():
                    return []
            if not self._sesskey:
                if not self._refresh_sesskey():
                    logger.warning(f"Sesskey unavailable ({self.base_url}), re-logging...")
                    self._logged_in = False
                    if not self.login():
                        return []

            url = (
                f"{self.base_url}/agent/res/data_smscdr.php"
                f"?fdate1={date_from}&fdate2={date_to}"
                f"&frange=&fclient=&fnum=&fcli=&fgdate=&fgmonth="
                f"&fgrange=&fgclient=&fgnumber=&fgcli=&fg=0"
                f"&sesskey={self._sesskey}"
            )
            hdrs = {
                "Referer": f"{self.base_url}/agent/SMSCDRReports",
                "X-Requested-With": "XMLHttpRequest",
            }
            try:
                resp = self.session.get(url, headers=hdrs, timeout=20)
                if resp.status_code in (302, 403) or "login" in resp.url:
                    logger.warning(f"Session expired ({self.base_url}), re-logging...")
                    self._logged_in = False
                    self._sesskey = ""
                    if not self.login():
                        return []
                    resp = self.session.get(url, headers=hdrs, timeout=20)

                data = resp.json()
                rows = data.get("aaData", [])
                self._consecutive_errors = 0
                return [
                    r for r in rows
                    if isinstance(r, list) and len(r) >= 6
                    and isinstance(r[0], str) and r[0][:4].isdigit()
                ]
            except Exception as e:
                self._consecutive_errors += 1
                if self._consecutive_errors >= 3:
                    logger.warning(f"Panel fetch failed {self._consecutive_errors}x ({self.base_url}), will re-login: {e}")
                    self._logged_in = False
                    self._sesskey = ""
                    self._consecutive_errors = 0
                else:
                    logger.debug(f"Panel fetch error #{self._consecutive_errors} ({self.base_url}): {e}")
                return []


# One PanelSession per entry in PANELS — supports any number of panels
panels: list[PanelSession] = [
    PanelSession(url=p["url"], username=p["username"], password=p["password"])
    for p in PANELS
]

# ─── Deduplication ───────────────────────────────────────────────────────────

# Key = (datetime_str, phone, message_snippet)
_seen: set[tuple] = set()
_seen_lock = threading.Lock()

def _make_key(row: list) -> tuple:
    dt   = row[0]
    phone = str(row[2])
    msg  = str(row[5])[:40]
    return (dt, phone, msg)

def _is_new(row: list) -> bool:
    key = _make_key(row)
    with _seen_lock:
        if key in _seen:
            return False
        _seen.add(key)
        return True


def lookup_renter(phone: str) -> int | None:
    """
    Read-only SQLite lookup: return the Telegram user_id currently renting
    `phone` from the number bot's database, or None if not found / DB not set.
    Tries several common schema shapes so it works with different number bots.
    """
    if not NUMBER_BOT_DB or not os.path.exists(NUMBER_BOT_DB):
        return None
    # Normalise: strip leading + so both formats match
    digits = phone.lstrip("+")
    candidates = [phone, digits, "+" + digits]
    queries = [
        "SELECT user_id FROM rentals   WHERE phone_number=? AND status='active' LIMIT 1",
        "SELECT user_id FROM rentals   WHERE phone_number=?                     LIMIT 1",
        "SELECT user_id FROM orders    WHERE number=?       AND active=1        LIMIT 1",
        "SELECT user_id FROM orders    WHERE number=?                           LIMIT 1",
        "SELECT user_id FROM numbers   WHERE phone=?                            LIMIT 1",
        "SELECT user_id FROM users     WHERE phone=?                            LIMIT 1",
        "SELECT telegram_id FROM rentals WHERE phone=?                          LIMIT 1",
    ]
    try:
        conn = sqlite3.connect(f"file:{NUMBER_BOT_DB}?mode=ro", uri=True, timeout=3)
        cur  = conn.cursor()
        for sql in queries:
            for val in candidates:
                try:
                    cur.execute(sql, (val,))
                    row = cur.fetchone()
                    if row and row[0]:
                        conn.close()
                        return int(row[0])
                except sqlite3.OperationalError:
                    break   # table/column doesn't exist — try next query
        conn.close()
    except Exception as e:
        logger.debug(f"DB lookup error: {e}")
    return None

# ─── Formatting helpers ───────────────────────────────────────────────────────

def get_custom_service_icon(service_name: str) -> str:
    """
    Returns a <tg-emoji> tag for the service so the real branded icon renders
    in Telegram (HTML parse mode required).  Falls back to a premium key icon.
    Matching is case-insensitive substring so 'FB_OTP', 'facebook login', etc. all work.
    """
    name = str(service_name).lower()
    if "facebook" in name or "fb" in name:
        return '<tg-emoji emoji-id="5312322304899587420">🔵</tg-emoji>'
    elif "instagram" in name or "ig" in name or "insta" in name:
        return '<tg-emoji emoji-id="5282710183308212173">📸</tg-emoji>'
    elif "tiktok" in name or "tik" in name:
        return '<tg-emoji emoji-id="5429324024354251745">🎵</tg-emoji>'
    elif "whatsapp" in name or " wa " in name or name.startswith("wa_") or name.endswith("_wa"):
        return '<tg-emoji emoji-id="5431343753239525341">🟢</tg-emoji>'
    elif "telegram" in name or name == "tg":
        return '<tg-emoji emoji-id="5461142277434947112">✈️</tg-emoji>'
    elif "google" in name or "gmail" in name:
        return '<tg-emoji emoji-id="5463004071535359737">🔴</tg-emoji>'
    elif "imo" in name:
        return '<tg-emoji emoji-id="5465225134709193132">📱</tg-emoji>'
    elif "snapchat" in name or "snap" in name:
        return '<tg-emoji emoji-id="5431528657688523321">🟡</tg-emoji>'
    elif "twitter" in name or "x.com" in name:
        return '<tg-emoji emoji-id="5458316239403277051">✖️</tg-emoji>'
    elif "netflix" in name:
        return '<tg-emoji emoji-id="5456209594439228142">🎬</tg-emoji>'
    elif "apple" in name or "icloud" in name:
        return '<tg-emoji emoji-id="5454199859586333333">🍏</tg-emoji>'
    elif "amazon" in name:
        return "🛒"
    elif "paypal" in name:
        return "💵"
    elif "uber" in name:
        return "🚖"
    elif "microsoft" in name or "msverify" in name or "outlook" in name:
        return "🪟"
    elif "linkedin" in name:
        return "💼"
    elif "discord" in name:
        return "🎮"
    elif "spotify" in name:
        return "🎧"
    elif "viber" in name:
        return "🔔"
    elif "signal" in name:
        return "🔐"
    elif "dhl" in name:
        return "🚚"
    elif "yahoo" in name:
        return "💜"
    # Default — premium key icon
    return '<tg-emoji emoji-id="5431626291992393356">🔑</tg-emoji>'

def get_service_shortname(service_name: str) -> str:
    """Return a bracketed short label for the service, e.g. [FB], [IG]."""
    name = str(service_name).lower()
    if "facebook" in name or "fb" in name:
        return "[FACEBOOK]"
    elif "instagram" in name or "ig" in name or "insta" in name:
        return "[INSTAGRAM]"
    elif "tiktok" in name or "tik" in name:
        return "[TIKTOK]"
    elif "whatsapp" in name or " wa " in name or name.startswith("wa_") or name.endswith("_wa"):
        return "[WHATSAPP]"
    elif "telegram" in name or name == "tg":
        return "[TELEGRAM]"
    elif "gmail" in name:
        return "[GMAIL]"
    elif "google" in name:
        return "[GOOGLE]"
    elif "imo" in name:
        return "[IMO]"
    elif "snapchat" in name or "snap" in name:
        return "[SNAPCHAT]"
    elif "twitter" in name or "x.com" in name:
        return "[TWITTER]"
    elif "netflix" in name:
        return "[NETFLIX]"
    elif "apple" in name or "icloud" in name:
        return "[APPLE]"
    elif "amazon" in name:
        return "[AMAZON]"
    elif "paypal" in name:
        return "[PAYPAL]"
    elif "microsoft" in name or "msverify" in name or "outlook" in name:
        return "[MICROSOFT]"
    elif "linkedin" in name:
        return "[LINKEDIN]"
    elif "discord" in name:
        return "[DISCORD]"
    elif "spotify" in name:
        return "[SPOTIFY]"
    elif "viber" in name:
        return "[VIBER]"
    elif "signal" in name:
        return "[SIGNAL]"
    elif "yahoo" in name:
        return "[YAHOO]"
    elif "uber" in name:
        return "[UBER]"
    elif "samsung" in name:
        return "[SAMSUNG]"
    elif "dhl" in name:
        return "[DHL]"
    else:
        return "[SERVICE]"

def mask_number(phone: str) -> str:
    """Show first 4 and last 4 digits with XXXX in between."""
    digits = phone.lstrip("+")
    if len(digits) >= 9:
        return digits[:4] + "XXXX" + digits[-4:]
    return digits

def flag_for(code: str) -> str:
    return COUNTRY_DATA.get(code, ("🌐",))[0]

def get_country_info(phone: str):
    raw = str(phone).strip()
    if not raw.startswith("+"):
        raw = "+" + raw
    try:
        parsed = phonenumbers.parse(raw, None)
        region = phonenumbers.region_code_for_number(parsed)
        if region and region in COUNTRY_DATA:
            flag, code = COUNTRY_DATA[region]
            return flag, code, region
        if region:
            return "🌐", region, region
    except Exception:
        pass
    return "🌐", "XX", "XX"


def extract_otp(text: str) -> str | None:
    clean = html.unescape(text)
    patterns = [
        r"(?:code|otp|verification|verify|token|password)[^\d]{0,10}(\d{4,8})",
        r"(\d{4,8})\s+(?:is your|ist Ihr|est votre)",
        r"(?:^|\s)(\d{4,8})(?:\s|$)",
        r"\b(\d{4,8})\b",
    ]
    for pattern in patterns:
        m = re.search(pattern, clean, re.IGNORECASE)
        if m:
            candidate = m.group(1)
            if candidate and 4 <= len(candidate) <= 8:
                return candidate
    return None


def clean_message(text: str) -> str:
    return html.unescape(text).strip()


def _he(text: str) -> str:
    """Escape a string for safe use inside HTML Telegram messages."""
    return (text
            .replace("&", "&amp;")
            .replace("<", "&lt;")
            .replace(">", "&gt;"))


def build_message(row: list, flag: str, country_code: str) -> str:
    """
    Cascading stepped 3-line layout (parse_mode='HTML'):

    Line 1:  🇲🇳 #MN [FACEBOOK]
    Line 2:              9769XXXX3456
    Line 3:                    I Love You 💞

    Each line steps further right. All lines end with &#8205;×4 (ZWJ) + \u00a0×N
    to force the bubble to full button width.
    """
    phone   = str(row[2])
    service = str(row[3]).strip() if row[3] else "Unknown"

    if not phone.startswith("+"):
        phone = "+" + phone

    svc_label = get_service_shortname(service)
    masked    = mask_number(phone)
    pad       = "&#8205;" * 4      # invisible zero-width joiners (appended to every line)
    nbsp      = "\u00a0"           # non-breaking space — has real width, stretches bubble

    # Line 1: flag  #CC  [FULL_SERVICE]  — flush left, long trailing stretch
    line1 = f"{flag} <b>#{country_code}</b> <b>{svc_label}</b>" + nbsp * 26 + pad

    # Line 2: masked number — stepped right by 5 non-breaking spaces
    line2 = nbsp * 5 + f"{masked}" + nbsp * 18 + pad

    # Line 3: I Love You 💞 — stepped further right by 10 non-breaking spaces
    line3 = nbsp * 10 + "I Love You 💞" + nbsp * 10 + pad

    return f"{line1}\n{line2}\n{line3}"


def build_keyboard(phone: str, service: str, otp: str | None) -> InlineKeyboardMarkup:
    """
    Row 1 (full width): 🔑 <OTP code>  — CopyTextButton → native Telegram "Copied" toast
    Row 2 (split):      📞 NUMBER  |  📺 CHANNEL
    No arrows anywhere so vertical edges are perfectly straight.
    """
    if not phone.startswith("+"):
        phone = "+" + phone

    code = otp or "—"

    markup = InlineKeyboardMarkup(row_width=2)
    # Row 1 — native copy button: one tap → "Copied" system toast, no navigation
    markup.add(
        InlineKeyboardButton(
            text=f"🔑   {code}",
            copy_text=CopyTextButton(text=code),
        )
    )
    # Row 2 — NUMBER (popup) and CHANNEL side by side
    markup.row(
        InlineKeyboardButton("📞 NUMBER", url="https://t.me/workzonenumber_bot"),
        InlineKeyboardButton("✈️ CHANNEL", callback_data="channel"),
    )
    return markup

# ─── Live stats ──────────────────────────────────────────────────────────────

def build_stats_text() -> str:
    """Fetch today's SMS data from ALL panels and return a formatted stats string."""
    date_from, date_to = _today_window()
    rows: list = []
    for p in panels:
        rows.extend(p.fetch_sms(date_from, date_to))

    if not rows:
        return "📊 *Stats for Today*\n\n_No data available yet._"

    total = len(rows)

    # Count by service
    services: dict[str, int] = {}
    for row in rows:
        svc = str(row[3]).strip() if row[3] else "Unknown"
        services[svc] = services.get(svc, 0) + 1

    # Count by country
    countries: dict[str, int] = {}
    for row in rows:
        phone = str(row[2])
        if not phone.startswith("+"):
            phone = "+" + phone
        _, code, _ = get_country_info(phone)
        countries[code] = countries.get(code, 0) + 1

    # Last received time
    last_dt = rows[-1][0] if rows else "—"

    # Forwarded in this session
    forwarded = len(_seen)

    now_str = datetime.utcnow().strftime("%Y-%m-%d %H:%M UTC")

    lines = [
        "📊 *Live SMS Stats — Today*",
        "━━━━━━━━━━━━━━━━━━━━━━",
        f"📨 *Total Received:*  `{total}`",
        f"📤 *Forwarded (session):*  `{forwarded}`",
        f"🕐 *Last SMS:*  `{last_dt}`",
        f"🔄 *Updated:*  `{now_str}`",
        "",
        "📱 *By Service:*",
    ]

    for svc, count in sorted(services.items(), key=lambda x: -x[1])[:10]:
        bar = "█" * min(count, 20)
        lines.append(f"  `{svc:<18}` {count:>4}  {bar}")

    lines += ["", "🌍 *By Country:*"]

    for code, count in sorted(countries.items(), key=lambda x: -x[1])[:10]:
        flag = flag_for(code)
        lines.append(f"  {flag} `#{code:<4}` {count:>4}")

    lines += ["", "━━━━━━━━━━━━━━━━━━━━━━",
              f"_Polling every {POLL_INTERVAL}s · /stats to refresh_"]

    return "\n".join(lines)


# ─── Bot commands ─────────────────────────────────────────────────────────────

@bot.message_handler(commands=["start", "help"])
def cmd_start(message):
    text = (
        "👋 *OTP Forwarder Bot*\n"
        "━━━━━━━━━━━━━━━━━━━━━━\n"
        "Automatically polls the SMS panel every "
        f"`{POLL_INTERVAL}s` and forwards new OTP messages here\\.\n\n"
        "*Commands:*\n"
        "  /stats — live summary for today\n"
        "  /help  — show this message"
    )
    bot.reply_to(message, text, parse_mode="MarkdownV2")


@bot.message_handler(commands=["stats"])
def cmd_stats(message):
    # Send a "loading" reply first, then edit it with live data
    sent = bot.reply_to(message, "⏳ _Fetching live stats…_")
    try:
        stats_text = build_stats_text()
        markup = InlineKeyboardMarkup()
        markup.add(InlineKeyboardButton("🔄 Refresh", callback_data="refresh_stats"))
        bot.edit_message_text(
            stats_text,
            chat_id=sent.chat.id,
            message_id=sent.message_id,
            reply_markup=markup,
        )
    except Exception as e:
        bot.edit_message_text(
            f"❌ Error fetching stats: {e}",
            chat_id=sent.chat.id,
            message_id=sent.message_id,
        )


# ─── Panel poller ─────────────────────────────────────────────────────────────

def poll_loop():
    logger.info("Panel poller starting — polling every %ds", POLL_INTERVAL)
    # Seed existing records so we don't re-forward old messages on startup
    _seed_existing()
    # Immediately fire the first poll after seeding
    try:
        _poll_once()
    except Exception as e:
        logger.error(f"Initial poll error: {e}")

    while True:
        time.sleep(POLL_INTERVAL)
        try:
            _poll_once()
        except Exception as e:
            logger.error(f"Poller error: {e}")


def _today_window() -> tuple[str, str]:
    now = datetime.utcnow()
    date_from = now.strftime("%Y-%m-%d 00:00:00")
    date_to   = now.strftime("%Y-%m-%d 23:59:59")
    return date_from, date_to


def _seed_existing():
    """Load today's records from ALL panels into _seen so we don't re-forward on startup."""
    date_from, date_to = _today_window()
    total = 0
    for p in panels:
        rows = p.fetch_sms(date_from, date_to)
        with _seen_lock:
            for row in rows:
                _seen.add(_make_key(row))
        total += len(rows)
    logger.info(f"Seeded {total} existing records across {len(panels)} panel(s) — forwarding NEW only")


def _poll_once():
    date_from, date_to = _today_window()
    for p in panels:
        rows = p.fetch_sms(date_from, date_to)
        new_rows = [r for r in rows if _is_new(r)]
        if new_rows:
            logger.info(f"Found {len(new_rows)} new SMS from {p.base_url}")
        for row in new_rows:
            _forward_row(row)


def _send_user_dm(user_id: int, flag: str, service: str, phone: str, otp: str | None):
    """
    Send a private inbox alert to the user currently renting this number.

    Format (exactly as spec):
        {flag} {service_name} : {phone_number}
        Code : {otp_code}
    Followed by a single flat CopyTextButton showing the OTP.
    """
    code     = otp or "—"
    svc_name = get_service_shortname(service)
    # Show full unmasked phone in private DM — the renter already knows their number
    text = (
        f"{flag} {svc_name} : <code>{_he(phone)}</code>\n"
        f"Code : <code>{code}</code>"
    )
    markup = InlineKeyboardMarkup()
    markup.add(
        InlineKeyboardButton(
            text=f"📋  {code}",
            copy_text=CopyTextButton(text=code),
        )
    )
    try:
        bot.send_message(user_id, text, parse_mode="HTML", reply_markup=markup)
        logger.info(f"Private DM sent to user {user_id} ({phone})")
    except Exception as e:
        logger.warning(f"Could not DM user {user_id}: {e}")


def _forward_row(row: list):
    phone   = str(row[2])
    service = str(row[3]) if row[3] else "Unknown"
    msg_raw = str(row[5])

    if not phone.startswith("+"):
        phone_e164 = "+" + phone
    else:
        phone_e164 = phone

    flag, country_code, region = get_country_info(phone_e164)
    otp      = extract_otp(clean_message(msg_raw))
    text     = build_message(row, flag, country_code)
    keyboard = build_keyboard(phone_e164, service, otp)

    # 1 — Send to group
    try:
        bot.send_message(OTP_GROUP_ID, text, parse_mode="HTML", reply_markup=keyboard)
        logger.info(f"Forwarded SMS: phone={phone_e164} country={region} service={service} otp={otp}")
    except Exception as e:
        logger.error(f"Telegram group send failed: {e}")

    # 2 — Private DM to the user renting this number (if DB is configured)
    user_id = lookup_renter(phone_e164)
    if user_id:
        _send_user_dm(user_id, flag, service, phone_e164, otp)

# ─── Callback handler ─────────────────────────────────────────────────────────

@bot.callback_query_handler(func=lambda call: True)
def handle_callback(call):
    d = call.data

    if d.startswith("otp_"):
        # 🔒 OTP button — show the code in a popup so the user can copy it
        code = d[4:]
        if code and code != "—":
            bot.answer_callback_query(call.id, f"🔑  {code}", show_alert=True)
        else:
            bot.answer_callback_query(call.id, "No OTP found in this message", show_alert=True)

    elif d.startswith("copy_"):
        # 📞 NUMBER ↗️ — show the full number in a popup
        phone = d[5:]
        bot.answer_callback_query(call.id, f"📞  {phone}", show_alert=True)

    elif d == "channel":
        bot.answer_callback_query(call.id, "📺 Channel", show_alert=False)

    elif d == "refresh_stats":
        bot.answer_callback_query(call.id, "⏳ Refreshing…")
        try:
            stats_text = build_stats_text()
            markup = InlineKeyboardMarkup()
            markup.add(InlineKeyboardButton("🔄 Refresh", callback_data="refresh_stats"))
            bot.edit_message_text(
                stats_text,
                chat_id=call.message.chat.id,
                message_id=call.message.message_id,
                parse_mode="Markdown",
                reply_markup=markup,
            )
        except Exception as e:
            bot.answer_callback_query(call.id, f"Error: {str(e)[:60]}", show_alert=True)

# ─── Flask webhook endpoint (manual push from panel) ─────────────────────────

@app.route("/send_otp", methods=["POST"])
def send_otp():
    data = request.get_json(silent=True) or {}
    phone   = data.get("phone") or data.get("phone_number") or data.get("number", "")
    msg_txt = data.get("message") or data.get("text") or data.get("msg", "")
    service = data.get("service", "Panel")

    if not msg_txt:
        return jsonify({"ok": False, "error": "Missing message"}), 400
    if not phone:
        m = re.search(r"\+?\d{7,15}", msg_txt)
        phone = m.group(0) if m else "Unknown"

    flag, country_code, _ = get_country_info(phone)
    row      = [datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S"), "Webhook", phone, service, "—", msg_txt]
    otp      = extract_otp(clean_message(msg_txt))
    text     = build_message(row, flag, country_code)
    keyboard = build_keyboard(phone, service, otp)

    try:
        bot.send_message(OTP_GROUP_ID, text, parse_mode="HTML", reply_markup=keyboard)
        return jsonify({"ok": True}), 200
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)}), 500


@app.route("/health", methods=["GET"])
def health():
    return jsonify({"ok": True, "status": "running", "seen": len(_seen)}), 200


# ─── Entry point ──────────────────────────────────────────────────────────────

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))

    # Telegram bot polling
    threading.Thread(
        target=lambda: bot.infinity_polling(skip_pending=True, logger_level=logging.WARNING),
        daemon=True,
    ).start()

    # Panel poller
    threading.Thread(target=poll_loop, daemon=True).start()

    logger.info(f"Flask server starting on port {port}")
    app.run(host="0.0.0.0", port=port, debug=False)
