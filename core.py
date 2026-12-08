# ═══════════════════════════════════════════════════════════════════════════
#  core.py — FULL WORKING (Server Nickname + Rate Limit Fix)
#  Owner: Anurag Singh | Telegram: @Developer_NovaG
# ═══════════════════════════════════════════════════════════════════════════
import MajorloginReqBuild_pb2
from MajorloginResp_pb2 import MajorLoginRes as MajorLoginResponse
import os
import sys
import re
import ssl
import json
import time
import uuid
import hmac
import string
import base64
import random
import hashlib
import asyncio
import socket
import struct
import threading
import traceback
import math
import warnings
import gzip
from datetime import datetime

import aiohttp
import requests
import urllib3
from Crypto.Cipher import AES
from Crypto.Util.Padding import pad, unpad

os.environ.setdefault("PROTOCOL_BUFFERS_PYTHON_IMPLEMENTATION", "python")

try:
    from protobuf_decoder.protobuf_decoder import Parser
    HAS_PARSER = True
except ImportError:
    HAS_PARSER = False
    Parser = None

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
warnings.filterwarnings("ignore")

# ═══════════════════════════════════════════════════════════════════════════
#  REGION CONFIG
# ═══════════════════════════════════════════════════════════════════════════
REGION_LIST = ["IND", "ID", "TH", "ME", "EUROPE", "VN", "BD", "PK",
               "TW", "RU", "NA", "SAC", "BR", "SG", "US"]

REGION_LANG = {
    "ME": "ar", "IND": "hi", "ID": "id", "VN": "vi", "TH": "th",
    "BD": "bn", "PK": "ur", "TW": "zh", "EUROPE": "fr", "RU": "ru",
    "NA": "na", "SAC": "es", "BR": "pt", "SG": "ms", "US": "us",
}

REGION_GROUP = {
    "IND": "IND",
    "BR": "AMERICA", "US": "AMERICA", "NA": "AMERICA", "SAC": "AMERICA",
    "ID": "OTHERS", "TH": "OTHERS", "ME": "OTHERS", "EUROPE": "OTHERS",
    "VN": "OTHERS", "BD": "OTHERS", "PK": "OTHERS", "TW": "OTHERS",
    "RU": "OTHERS", "SG": "OTHERS",
}

REGION_URLS = {
    "IND": {"server": "https://loginbp.ppmainecoonghj.com/",
            "client": "https://client.ind.freefiremobile.com/"},
    "AMERICA": {"server": "https://loginbp.ppmainecoonghj.com/",
                "client": "https://client.us.freefiremobile.com/"},
    "OTHERS": {"server": "https://loginbp.ppmainecoonghj.com/",
               "client": "https://clientbp.ppmainecoonghj.com/"},
}

def region_byte(region):
    reg = str(region or "IND").upper()
    return 0x14 if reg == "IND" else (0x19 if reg == "BD" else 0x15)

def region_prefix(region, kind="online"):
    reg = str(region or "IND").upper()
    if reg == "BD": return "7119" if kind == "online" else "9219"
    if reg == "IND": return "7114" if kind == "online" else "9214"
    return "7115" if kind == "online" else "9215"

# ═══════════════════════════════════════════════════════════════════════════
#  CONSTANTS
# ═══════════════════════════════════════════════════════════════════════════
APP_ID = 100067
CLIENT_TYPE = 2
SOURCE = 2
SECRET = "2ee44819e9b4598845141067b281621874d0d5d7af9d8f7e00c1e54715b7d1e3"

USER_AGENT_UNITY = "UnityPlayer/2018.4.12f1 (UnityWebRequest/1.0, libcurl/8.5.0-DEV)"
USER_AGENT_WEB = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"

KEY = bytes([89, 103, 38, 116, 99, 37, 68, 69, 117, 104, 54, 37, 90, 99, 94, 56])
IV = bytes([54, 111, 121, 90, 68, 114, 50, 50, 69, 51, 121, 99, 104, 106, 77, 37])
XOR_KEY_REG = [0x30,0x30,0x30,0x32,0x30,0x31,0x37,0x30,0x30,0x30,0x30,0x30,0x32,0x30,0x31,0x37,0x30,0x30,0x30,0x30,0x30,0x32,0x30,0x31,0x37,0x30,0x30,0x30,0x30,0x30,0x32,0x30]

ACCOUNTS_FILE = "accs.txt"
CLAN_TRACKER_FILE = "clan_tracker.json"
UDP_LOG_FILE = "udp_logs.txt"
SQUAD_ACCOUNTS_FILE = "squad_accounts.json"
DEVICE_DETAILS_FILE = "device_details.json"
_PLAY_VERSION = "1.132.13"   
_OB_VERSION = "OB55"

SUPERSCRIPT_MAP = str.maketrans({'0': '⁰', '1': '¹', '2': '²', '3': '³', '4': '⁴', '5': '⁵', '6': '⁶', '7': '⁷', '8': '⁸', '9': '⁹'})

FIELD_22_HEX_MG = (
    "474752450101010062020000a78910bd098e3ff2e4345d59a31db114ea088f37e32e65"
    "212ff96621793d9eb78720d0bf2ac95176569765247ada5eb01376b3b9931794a4946"
    "d76ef8890779f3f2129317e6e1cb2fdcf7b06247cea343b8d4f167eff85a2e1dfe99"
    "b4583a7e1a155dbe7f7f85cff3b223eb77222ec1228f3ee1ef6ce7f8ca24b00a554"
    "e497328812f8df74c82d519ae3e3ceab436eb145e8a517089a7cef6a4efb22214b2"
    "a4b19989b74807584afe5e52825e7ac60e19a596a9bf02d961de6a0ed2515ec6023"
    "fdb7684d9464b97b21c527ce61b6bee4ef30d20a1fa33a996952d44d44e44f2f86c"
    "768aaf2a7808ad60f91048dca0207961ba7c2555c48341b30190debc775edb2cee24"
    "4cf51fca3760ce4388be2db45e80b813b5beb9c784007b7762d7a1e428affc8a3a4"
    "cd76cbaef648a274297fde33233dccd3f272cb77f39a1affe0365a24954111f768f72"
    "0e77535af024bea2b2726c3bac992374755c3deacf09235e6865d456e651680d115a"
    "751a797225eaacdf9a513cf104526e1a32e5296e111a33ae581a63850837921df848"
    "9adfd41ea895b7cf3f5b2e45d538a6e4f032f590ccbb7daf5fa9c50adadee0799661"
    "4c3f957bda349e6c484fdf55970d1943ad7955a76671298b6d98b636b69ebde6bc94"
    "dbd93ac3393a6ae230130445b2d744189167854a5617be2393e7d8fbb5719a1b4754"
    "1ba466167e3e05a6c244f1301ee2035acf94dffc8adbde747d5cd85e35ead3acc372"
    "a59c4220e54bf63f9d80485f3de2518495c1d0f78c911d2da595911fd2a1989cf17"
    "cf3ded5f6c92dea64d675c555c11df92d6c517ca5d0d61a8962f43f76ec7e87596c"
    "8325ebf9ab0f8e6d2eca33c511ceac6980906ebd68c478665591dcecf788ec6ef34c"
    "fbe3fcc279c6147c5bf91cd43cdc9704236"
)

_print_lock = threading.Lock()
_file_lock = threading.Lock()
_log_lock = threading.Lock()
_JWT_CACHE = {}

# ── match.py compatibility aliases ──
HARDCODED_CONFIG = {
    "latest_release_version": _OB_VERSION,
    "remote_version": _PLAY_VERSION,
}
POSE_STANDING = 0
POSE_DASHING = 2
CHAT_FOLLOW_TRIGGERS = (1, 2)
MOVE_HZ = 15.0
MOVE_INTERVAL = 1.0 / MOVE_HZ
DASH_VEL = 501
STEP_PER_TICK = DASH_VEL / (MOVE_HZ * 0.1)
SEND_HZ = 10.0
WALK_SPEED = 5150.0
ZONE_RADIUS_SCALE = 1000.0
CMD_PLAYER_STATE_UPLOAD = 2001

class RateLimitError(Exception): pass

# ═══════════════════════════════════════════════════════════════════════════
#  BASIC HELPERS
# ═══════════════════════════════════════════════════════════════════════════
def _log(line):
    ts = datetime.now().strftime("%H:%M:%S.%f")[:-3]
    with _log_lock:
        print(f"[{ts}] {line}", flush=True)
        try:
            with open(UDP_LOG_FILE, "a", encoding="utf-8") as f: f.write(f"[{ts}] {line}\n")
        except Exception: pass

def _tag(i, n): return f"{i:>2}/{n}"

def enc_aes(data):
    return AES.new(KEY, AES.MODE_CBC, IV).encrypt(pad(data, 16))

def dec_aes(data):
    if len(data) % 16 != 0: return data
    try: return unpad(AES.new(KEY, AES.MODE_CBC, IV).decrypt(data), 16)
    except ValueError: return AES.new(KEY, AES.MODE_CBC, IV).decrypt(data)

def sign_body(body): return hmac.new(SECRET.encode(), body.encode(), hashlib.sha256).hexdigest()
def _ga_sv(): return str(int(time.time()))

def _to_bytes(v):
    if isinstance(v, bytes): return v
    if isinstance(v, str): return bytes.fromhex(v) if v else b""
    return bytes(v) if v else b""

def encode_open_id(open_id):
    return bytes(ord(open_id[i]) ^ XOR_KEY_REG[i % len(XOR_KEY_REG)] for i in range(len(open_id)))

def decode_jwt_payload(token):
    try:
        parts = token.split(".")
        if len(parts) != 3: return {}
        p2 = parts[1] + "=" * (-len(parts[1]) % 4)
        return json.loads(base64.urlsafe_b64decode(p2))
    except Exception: return {}

# ═══════════════════════════════════════════════════════════════════════════
#  PROTOBUF HELPERS
# ═══════════════════════════════════════════════════════════════════════════
def enc_varint(v):
    out = bytearray()
    while True:
        b = v & 0x7F; v >>= 7
        out.append(b | (0x80 if v else 0))
        if not v: return bytes(out)

def read_varint(data, off):
    v, s = 0, 0
    while True:
        b = data[off]; off += 1
        v |= (b & 0x7F) << s
        if not (b & 0x80): return v, off
        s += 7

def build_proto(fields):
    parts = []
    for k, v in fields.items():
        if isinstance(v, dict):
            nested = build_proto(v)
            parts.append(enc_varint((k << 3) | 2) + enc_varint(len(nested)) + nested)
        elif isinstance(v, int):
            parts.append(enc_varint((k << 3) | 0) + enc_varint(v))
        elif isinstance(v, (str, bytes)):
            e = v.encode() if isinstance(v, str) else v
            parts.append(enc_varint((k << 3) | 2) + enc_varint(len(e)) + e)
    return b"".join(parts)

def parse_proto(buf):
    fields = {}
    pos = 0
    while pos < len(buf):
        try:
            key, pos = read_varint(buf, pos)
            fnum, wt = key >> 3, key & 7
            if wt == 0:
                v, pos = read_varint(buf, pos); fields.setdefault(fnum, []).append(("varint", v))
            elif wt == 2:
                ln, pos = read_varint(buf, pos); fields.setdefault(fnum, []).append(("bytes", buf[pos:pos+ln])); pos += ln
            elif wt == 5: pos += 4
            elif wt == 1: pos += 8
            else: break
        except Exception: break
    return fields

first_value = lambda f, k, w=None: next((v for kind, v in f.get(k, []) if w is None or kind == w), None)

def ptag(f, wt): return enc_varint((f << 3) | wt)
def f_vint(f, n): return ptag(f, 0) + enc_varint(int(n))
def f_bytes(f, b):
    b = _to_bytes(b)
    return ptag(f, 2) + enc_varint(len(b)) + b
def f_str(f, s):
    b = s.encode("utf-8") if isinstance(s, str) else _to_bytes(s)
    return ptag(f, 2) + enc_varint(len(b)) + b

# ═══════════════════════════════════════════════════════════════════════════
#  ACCOUNT STORAGE
# ═══════════════════════════════════════════════════════════════════════════
def load_accounts():
    if not os.path.exists(ACCOUNTS_FILE): return []
    out = []
    with open(ACCOUNTS_FILE, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line: continue
            p = line.split("|")
            if len(p) < 9: continue
            out.append({
                "uid": p[0], "pass": p[1], "name": p[2], "region": p[3],
                "open_id": p[4], "access_token": p[5], "jwt": p[6],
                "ingame_id": int(p[7]) if p[7].isdigit() else 0,
                "game_url": p[8],
                "platform": int(p[9]) if len(p) > 9 and p[9].isdigit() else 4,
                "aes_key": p[10] if len(p) > 10 else "",
                "aes_iv": p[11] if len(p) > 11 else "",
            })
    return out

def append_account(acc):
    line = "|".join([
        acc["uid"], acc["pass"], acc["name"], acc["region"],
        acc["open_id"], acc["access_token"], acc["jwt"],
        str(acc["ingame_id"]), acc["game_url"],
        str(acc.get("platform", 4)),
        acc.get("aes_key", ""), acc.get("aes_iv", ""),
    ])
    with _file_lock:
        with open(ACCOUNTS_FILE, "a", encoding="utf-8") as f:
            f.write(line + "\n")

def _update_account_jwt(uid, jwt, game_url, aes_key="", aes_iv=""):
    if not os.path.exists(ACCOUNTS_FILE): return
    uid = str(uid); lines = []; updated = False
    with open(ACCOUNTS_FILE, "r", encoding="utf-8") as f:
        for line in f:
            stripped = line.rstrip("\n")
            if not stripped.strip():
                lines.append(stripped); continue
            p = stripped.split("|")
            if len(p) >= 9 and p[0] == uid:
                p[6] = jwt; p[8] = game_url
                if len(p) > 10: p[10] = aes_key
                else: p.append(aes_key)
                if len(p) > 11: p[11] = aes_iv
                else: p.append(aes_iv)
                lines.append("|".join(p)); updated = True
            else:
                lines.append(stripped)
    if updated:
        with _file_lock:
            with open(ACCOUNTS_FILE, "w", encoding="utf-8") as f:
                f.write("\n".join(lines) + "\n")

def load_squad_accounts(path=SQUAD_ACCOUNTS_FILE):
    if not os.path.exists(path): return []
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, list): return []
        out = []
        for rec in data:
            if not isinstance(rec, dict): continue
            uid = rec.get("uid")
            pw = rec.get("pass") or rec.get("password")
            if not uid or not pw: continue
            out.append(rec)
        return out
    except Exception:
        return []

def _load_json_dict(path):
    if not os.path.exists(path): return {}
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}

def load_clan_tracker():
    return _load_json_dict(CLAN_TRACKER_FILE)

def save_clan_tracker(tracker):
    with _file_lock:
        with open(CLAN_TRACKER_FILE, "w", encoding="utf-8") as f:
            json.dump(tracker, f, indent=2, ensure_ascii=False)

def track_account_clan(uid, clan_id, account_name="", ingame_id=""):
    tracker = load_clan_tracker()
    tracker.setdefault("clans", {})
    tracker.setdefault("accounts", {})
    ck = str(clan_id)
    tracker["clans"].setdefault(ck, {
        "accounts": [],
        "created_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    })
    if uid not in tracker["clans"][ck]["accounts"]:
        tracker["clans"][ck]["accounts"].append(uid)
    tracker["accounts"][uid] = {
        "clan_id": ck, "name": account_name, "ingame_id": ingame_id,
        "joined_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    }
    save_clan_tracker(tracker)
    return True

# ═══════════════════════════════════════════════════════════════════════════
#  DEVICE DETAILS LOAD (List Format)
# ═══════════════════════════════════════════════════════════════════════════
def load_device_details():
    if not os.path.exists(DEVICE_DETAILS_FILE):
        return []
    try:
        with open(DEVICE_DETAILS_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
            if isinstance(data, list):
                return data
            elif isinstance(data, dict):
                return [data]
            return []
    except Exception:
        return []

def save_device_details(details):
    with _file_lock:
        with open(DEVICE_DETAILS_FILE, "w", encoding="utf-8") as f:
            json.dump(details, f, indent=4)

# ═══════════════════════════════════════════════════════════════════════════
#  REGION CFG BUILDER
# ═══════════════════════════════════════════════════════════════════════════
def build_region_cfg(region):
    region = region.upper()
    grp = REGION_GROUP.get(region, "OTHERS")
    return {
        "latest_release_version": _OB_VERSION,
        "remote_version": _PLAY_VERSION,
        "region": region,
        "lang": REGION_LANG.get(region, "en"),
        "country_code": region,
        "server_url": REGION_URLS[grp]["server"],
        "client_url": REGION_URLS[grp]["client"],
    }

def get_cfg_for_region(region):
    return build_region_cfg(region)

# ═══════════════════════════════════════════════════════════════════════════
#  GUEST REGISTER / TOKEN
# ═══════════════════════════════════════════════════════════════════════════
def _guest_gen_password():
    return hashlib.sha256(os.urandom(32)).hexdigest().upper()

# ═══════════════════════════════════════════════════════════════════════════
#  NICKNAME GENERATOR (SERVER SE WAPAS)
# ═══════════════════════════════════════════════════════════════════════════
def _generate_nickname_mg(open_id):
    """Server se random nickname generate karwata hai (jo Free Fire accept karta hai)"""
    plain = build_proto({1: "en", 2: open_id})
    headers = {"User-Agent": USER_AGENT_UNITY, "Authorization": "Bearer",
               "ReleaseVersion": _OB_VERSION, "X-GA": "v1 1"}
    try:
        r = requests.post(
            "https://loginbp.ppmainecoonghj.com/GenerateNickname",
            data=enc_aes(plain), headers=headers, timeout=20, verify=False,
        )
        return r.text.strip() if r.status_code == 200 and r.text.strip() else None
    except Exception:
        return None

def _guest_rand_name(prefix="Anurag"):
    """Fallback: Agar server se naam na mile toh apna banao (safe normal digits)"""
    try:
        digits = ''.join(random.choices(string.digits, k=5))
        clean_prefix = re.sub(r"[^A-Za-z0-9]", "", str(prefix or "Anurag"))[:7]
        if not clean_prefix:
            clean_prefix = "Anurag"
        return f"{clean_prefix}{digits}"
    except Exception:
        return f"Player{random.randint(10000, 99999)}"

def _random_user_agent_msdk():
    device = random.choice(["ASUS_AI2401_A", "SM-G998B", "CPH2095", "Pixel 6",
                            "OnePlus 9 Pro", "Samsung Galaxy S23 Ultra",
                            "iPhone 14 Pro Max", "Xiaomi 13 Pro",
                            "Redmi Note 10 Pro", "Moto G100"])
    version = random.choice(["9", "10", "11", "12", "13"])
    lang = random.choice(["en", "hi", "id", "th"])
    return f"GarenaMSDK/4.0.42({device} ;Android {version};{lang};SAC;app 2.133.8 2019118047;)"

def _post_json_register(password, max_retries=3):
    body = json.dumps({"app_id": APP_ID, "client_type": CLIENT_TYPE,
                       "password": password, "source": SOURCE},
                      separators=(",", ":"))
    headers = {
        "User-Agent": _random_user_agent_msdk(),
        "Authorization": "Signature " + sign_body(body),
        "Accept": "application/json",
        "Content-Type": "application/json; charset=utf-8",
    }
    last_err = None
    for attempt in range(1, max_retries + 1):
        try:
            r = requests.post(
                "https://100067.connect.garena.com/api/v2/oauth/guest:register",
                data=body, headers=headers, timeout=25, verify=False,
            )
            if r.status_code == 200:
                uid = r.json().get("data", {}).get("uid")
                if uid:
                    time.sleep(2.0)
                    return str(uid)
            last_err = f"HTTP {r.status_code}: {r.text[:160]}"
        except Exception as e:
            last_err = str(e)
        if attempt < max_retries:
            time.sleep(2)
    raise RuntimeError(f"register failed: {last_err}")

def _get_token_mg(uid, password, max_retries=3):
    payload = {
        "uid": str(uid), "password": password, "response_type": "token",
        "client_type": "2", "client_secret": SECRET, "client_id": str(APP_ID),
    }
    headers = {"User-Agent": _random_user_agent_msdk(), "Accept": "application/json"}
    last_err = None
    for attempt in range(1, max_retries + 1):
        try:
            r = requests.post(
                "https://100067.connect.garena.com/oauth/guest/token/grant",
                data=payload, headers=headers, timeout=25, verify=False,
            )
            if r.status_code == 200:
                d = r.json()
                at = d.get("access_token") or d.get("data", {}).get("access_token")
                oi = d.get("open_id") or d.get("data", {}).get("open_id")
                plat = d.get("platform") or d.get("data", {}).get("platform") or 4
                if at and oi:
                    return str(oi), str(at), int(plat)
            last_err = f"HTTP {r.status_code}: {r.text[:160]}"
        except Exception as e:
            last_err = str(e)
        if attempt < max_retries:
            time.sleep(2)
    raise RuntimeError(f"token failed: {last_err}")

async def get_guest_token(uid, password, max_retries=5):
    return await asyncio.to_thread(_get_token_mg, uid, password, max_retries)

# ═══════════════════════════════════════════════════════════════════════════
#  MAJOR REGISTER
# ═══════════════════════════════════════════════════════════════════════════
def _major_register_mg(name, access_token, open_id, cfg):
    fields = {
        1: name, 2: access_token, 3: open_id,
        5: 102000007, 6: 4, 7: 1, 13: 1,
        14: encode_open_id(open_id),
        15: cfg.get("lang", "en"), 16: 2,
        20: "2.133.8", 21: 1,
        22: bytes.fromhex(FIELD_22_HEX_MG),
    }
    headers = {
        "User-Agent": USER_AGENT_UNITY, "Authorization": "Bearer",
        "X-GA-SV": _ga_sv(), "X-GA": "v1 1", "ReleaseVersion": _OB_VERSION,
    }
    try:
        r = requests.post(
            cfg["server_url"].rstrip("/") + "/MajorRegister",
            data=enc_aes(build_proto(fields)), headers=headers,
            timeout=25, verify=False,
        )
        if r.status_code == 200:
            pos = 0; buf = r.content
            while pos < len(buf):
                tag, pos = read_varint(buf, pos)
                fn, wt = tag >> 3, tag & 7
                if wt == 0:
                    val, pos = read_varint(buf, pos)
                    if fn == 3: return str(val)
                elif wt == 2:
                    ln, pos = read_varint(buf, pos); pos += ln
                else: break
    except Exception:
        pass
    raise RuntimeError("MajorRegister failed")

# ═══════════════════════════════════════════════════════════════════════════
#  UPDATED: _build_major_login_mg
# ═══════════════════════════════════════════════════════════════════════════
def _build_major_login_mg(open_id, access_token, cfg, device):
    if not device or not device.get("model"):
        raise ValueError("Device details are missing or incomplete.")

    fields = {
        3: time.strftime("%Y-%m-%d %H:%M:%S"), 4: "free fire", 5: 1,
        7: "2.133.9",
        8: f"Android OS {device['android']} / API-{device['api']} (RP1A.200720.011/1662464455)",
        9: "Handheld", 10: "Jio 4G", 11: "WIFI",
        12: 1600, 13: 720, 14: "320",
        15: device['cpu'], 16: 2799,
        17: device['gpu'],
        18: "OpenGL ES 3.2 build 1.11@5425693",
        19: f"Google|{uuid.uuid4()}", 20: "127.0.0.1",
        21: cfg.get("lang", "en"), 22: open_id, 23: "4",
        24: "Handheld", 
        25: device['model'],
        26: cfg.get("region", "IND"), 29: access_token, 30: 1,
        41: "Jio 4G", 42: "WIFI",
        57: "1ac4b80ecf0478a44203bf8fac6120f5",
        60: 19799, 61: 2536, 62: 5056, 64: 2768,
        65: 19999, 66: 2536, 67: 19799, 73: 1,
        74: "/data/app/com.dts.freefiremax-ShI7E0dK8p1IiZ785pvuVQ==/lib/arm64",
        76: 2,
        77: "38f4751a330688ab124c2c804cec90a5|/data/app/com.dts.freefiremax-ShI7E0dK8p1IiZ785pvuVQ==/base.apk",
        78: 2, 79: 2, 81: "64", 83: "2019118527",
        86: "OpenGLES3", 87: 3071, 88: 4, 92: 67920,
        93: "android_max",
        94: "KqsHT+UrR1HKqb6+1db+Ofei+NtZr2+hbiBo3yKDL8w+8E3S5qF2IgEEe1fFQFyHRzl4iyHjHp+QsfeLbjJ6+DidTiKxm0ak2uYYa6QR4nAUdlZR",
        95: 111107, 96: '{"cur_rate":null,"support_etc2":true}',
        97: 1, 98: 1, 99: "4", 100: "4", 102: "",
        104: 83812, 105: 1,
        106: "https://dl-bs.ggpolarbear.com/live/ABHotUpdates/|https://core-bs.ggpolarbear.com/live/ABHotUpdates/|a4332cb1c1a84e51dd77441e4856ed5a",
        107: "1.9393e7b8e53e8aeb",
    }
    return enc_aes(build_proto(fields))

# ═══════════════════════════════════════════════════════════════════════════
#  UPDATED: activate_account_mg
# ═══════════════════════════════════════════════════════════════════════════
def activate_account_mg(tag, open_id, access_token, cfg, platform, jwt, device):
    if not device or not device.get("model"):
        raise ValueError("Device details are missing or incomplete.")

    region = cfg.get("region", "IND").upper()
    host = cfg["client_url"].split("//")[-1].split("/")[0]
    url = f"https://{host}/GetLoginData"
    fields = {
        3: time.strftime("%Y-%m-%d %H:%M:%S"), 4: "free fire", 5: 1,
        7: "2.133.9",
        8: f"Android OS {device['android']} / API-{device['api']} (RP1A.200720.011/1662464455)",
        9: "Handheld", 10: "Jio", 11: "CarrierDataNetwork",
        12: 1600, 13: 720, 14: "320",
        15: device['cpu'], 16: 2799,
        17: device['gpu'],
        18: "OpenGL ES 3.2 V@0615.98 (GIT@0c393b63cf, I94e2bd5684, 1746191168) (Date:05/02/25)",
        19: f"Google|{uuid.uuid4()}",
        20: f"{random.randint(1,223)}.{random.randint(1,255)}.{random.randint(1,255)}.{random.randint(1,255)}",
        21: REGION_LANG.get(region, "en"), 22: open_id, 23: str(platform),
        24: "Handheld", 
        25: device['model'],
        26: region,
        29: jwt, 30: 1, 41: "Jio", 42: "4G",
        57: "1ac4b80ecf0478a44203bf8fac6120f5",
        60: 111316, 61: 73226, 62: 690, 64: 73354,
        65: 111316, 66: 73354, 67: 111316, 73: 3,
        74: "/data/app/~~xI7rymUmXZFbQjaBVyScAw==/com.dts.freefiremax-lX62T7VsUJ9zo5dV1_axug==/lib/arm64",
        76: 2,
        77: "38f4751a330688ab124c2c804cec90a5|/data/app/~~xI7rymUmXZFbQjaBVyScAw==/com.dts.freefiremax-lX62T7VsUJ9zo5dV1_axug==/base.apk",
        78: 2, 79: 2, 81: "64", 83: "2019118527", 85: 3,
        86: "OpenGLES3", 87: 4095, 88: 4,
        90: "New Delhi", 91: "DL", 92: 12573, 93: "android_max",
        94: "KqsHT0wswggWbev04P17TGvl/w+c875HviaAj4qL+YhymI7Psonj/aQgNTNLf+4nm1LzYE6DxxzpZH9FX0Kt119zYuGdivC/V7aWpj4/HNhVAwJy",
        95: 111107, 96: '{"cur_rate":[60,90,120,144],"support_etc2":true}',
        97: 1, 99: "0", 100: "4", 102: "", 104: 95926, 105: 1,
        106: "https://dl.cdn.freefiremobile.com/live/ABHotUpdates/|https://dl-core.cdn.freefiremobile.com/live/ABHotUpdates/|a4332cb1c1a84e51dd77441e4856ed5a",
        107: "1.7a99d677ab872769",
    }
    headers = {
        "Host": host, "User-Agent": USER_AGENT_UNITY, "Accept": "*/*",
        "Accept-Encoding": "deflate, gzip", "X-GA-SV": _ga_sv(),
        "Authorization": f"Bearer {jwt}", "X-GA": "v1 1",
        "ReleaseVersion": _OB_VERSION,
        "Content-Type": "application/x-www-form-urlencoded",
        "X-Unity-Version": "2018.4.12f1",
    }
    try:
        r = requests.post(url, headers=headers, data=enc_aes(build_proto(fields)),
                          timeout=25, verify=False)
        if r.status_code == 200:
            raw = r.content
            for buf in (dec_aes(raw), raw[64:] if len(raw) > 64 else b"", raw):
                if not buf: continue
                pos = 0
                while pos < len(buf):
                    tag2, pos = read_varint(buf, pos)
                    fn, wt = tag2 >> 3, tag2 & 7
                    if wt == 2:
                        ln, pos = read_varint(buf, pos)
                        val = buf[pos:pos+ln]; pos += ln
                        if fn == 14:
                            try: return val.decode("utf-8")
                            except Exception: pass
                    elif wt == 0:
                        _, pos = read_varint(buf, pos)
                    elif wt == 5: pos += 4
                    elif wt == 1: pos += 8
                    else: break
    except Exception:
        pass
    return ""

def get_login_data(tag, open_id, access_token, cfg, platform, jwt, device):
    game_server = activate_account_mg(tag, open_id, access_token, cfg, platform, jwt, device)
    return {"game_server": game_server, "chat_server": ""}

def extract_region_from_jwt(jwt):
    if not jwt or not isinstance(jwt, str): return None
    payload = decode_jwt_payload(jwt)
    if payload and isinstance(payload, dict):
        valid = ["SAC", "IND", "ME", "ID", "VN", "TH", "BD", "PK",
                 "TW", "CIS", "US", "BR", "RU", "SG"]
        for key in ["region", "reg", "country", "locale", "noti_region", "lock_region"]:
            val = payload.get(key)
            if isinstance(val, str):
                v = val.upper().strip()
                if v in valid: return v
                if "-" in v and v.split("-")[-1] in valid: return v.split("-")[-1]
    try:
        parts = jwt.split(".")
        raw = base64.urlsafe_b64decode(parts[1] + "=" * (-len(parts[1]) % 4))
        txt = raw.decode("utf-8", "ignore").upper()
        for code in ["SAC", "IND", "ME", "ID", "VN", "TH", "BD",
                     "PK", "TW", "CIS", "US", "BR", "RU", "SG"]:
            if re.search(r'(?<![A-Z])' + re.escape(code) + r'(?![A-Z])', txt):
                return code
    except Exception:
        pass
    return None

def major_login(tag, open_id, access_token, cfg, platform, region, device):
    if not device or not device.get("model"):
        raise ValueError(f"{tag} MajorLogin: Device details are missing.")
        
    body = _build_major_login_mg(open_id, access_token, cfg, device)
    url = cfg["server_url"].rstrip("/") + "/MajorLogin"
    host = url.split("//")[1].split("/")[0]
    headers = {
        "Host": host, "User-Agent": USER_AGENT_UNITY, "Accept": "*/*",
        "Accept-Encoding": "deflate, gzip", "X-GA-SV": _ga_sv(),
        "Authorization": "Bearer", "X-GA": "v1 1",
        "ReleaseVersion": _OB_VERSION,
        "Content-Type": "application/x-www-form-urlencoded",
        "X-Unity-Version": "2018.4.12f1",
    }
    r = requests.post(url, headers=headers, data=body, timeout=25, verify=False)
    if r.status_code != 200:
        raise RuntimeError(f"{tag} MajorLogin HTTP {r.status_code}: {r.text[:200]}")

    raw = r.content
    cands = [dec_aes(raw), raw[64:] if len(raw) > 64 else b"", raw]

    jwt = None
    account_id = 0
    server_time = 0
    game_url = ""
    aes_key = b""
    aes_iv = b""
    lock_region = ""

    for buf in cands:
        if not buf:
            continue
        f = parse_proto(buf)
        if not jwt:
            v = first_value(f, 8, "bytes")
            if v:
                try: jwt = v.decode("utf-8")
                except Exception: pass
        if not account_id:
            account_id = first_value(f, 1, "varint") or 0
        if not server_time:
            server_time = first_value(f, 21, "varint") or 0
        if not lock_region:
            v = first_value(f, 2, "bytes")
            if v:
                try: lock_region = v.decode("utf-8")
                except Exception: pass
        if not game_url:
            v = first_value(f, 10, "bytes")
            if v:
                try: game_url = v.decode("utf-8")
                except Exception: pass
        if not aes_key:
            v = first_value(f, 22, "bytes")
            if v: aes_key = _to_bytes(v)
        if not aes_iv:
            v = first_value(f, 23, "bytes")
            if v: aes_iv = _to_bytes(v)
        if jwt and account_id:
            break

    if not jwt:
        raise RuntimeError(f"{tag} MajorLogin: no token in response (fields parsed: {list(parse_proto(cands[0] or raw).keys())})")

    return {
        "jwt": jwt,
        "account_id": str(account_id),
        "server_time": server_time,
        "game_url": game_url or cfg["server_url"],
        "aes_key": aes_key,
        "aes_iv": aes_iv,
        "lock_region": lock_region,
        "region": lock_region or region,
    }

# ═══════════════════════════════════════════════════════════════════════════
#  CREATE ONE ACCOUNT (Generate Flow)
# ═══════════════════════════════════════════════════════════════════════════
def create_one_account(index, total, cfg, custom_name=None, device=None):
    tag = _tag(index, total)
    try:
        print(f"  [{tag}] guest register...", end="", flush=True)
        password = _guest_gen_password()
        uid = _post_json_register(password)
        print(f" uid={uid}", flush=True)

        print(f"  [{tag}] token...", end="", flush=True)
        open_id, access_token, platform = _get_token_mg(uid, password)
        print(" ok", flush=True)

        # ═══════════════════════════════════════════════════════════════
        # YAHAN SERVER SE NAAM MANGEIN GE (JO PEHLE KAAM KAR RAHA THA)
        # ═══════════════════════════════════════════════════════════════
        server_name = _generate_nickname_mg(open_id)
        if server_name:
            nickname = server_name
        else:
            # Agar server se na mile toh fallback
            nickname = _guest_rand_name(custom_name)
        
        print(f"  [{tag}] MajorRegister ({nickname})...", end="", flush=True)
        registered_account_id = _major_register_mg(nickname, access_token, open_id, cfg)
        print(f" ok (account={registered_account_id})", flush=True)

        print(f"  [{tag}] MajorLogin...", end="", flush=True)
        login = major_login(tag, open_id, access_token, cfg, platform, cfg.get("region"), device)
        print(" ok", flush=True)

        jwt_region = extract_region_from_jwt(login["jwt"])
        if jwt_region and jwt_region != cfg.get("region", "IND"):
            print(f"\n  [GATE] X [{tag}] Skipped: JWT region={jwt_region} != target={cfg.get('region')}", flush=True)
            return None

        print(f"  [{tag}] Activating...", end="", flush=True)
        game_server = ""
        try:
            ld = get_login_data(tag, open_id, access_token, cfg, platform, login["jwt"], device)
            game_server = ld.get("game_server", "")
            print(f" ok ({game_server})", flush=True)
        except Exception as e:
            print(f" (skip: {e})", flush=True)

        account = {
            "uid": str(uid), "pass": password, "name": nickname,
            "region": str(login.get("region") or cfg.get("region", "IND")),
            "open_id": open_id, "access_token": access_token,
            "jwt": login["jwt"],
            "ingame_id": int(login.get("account_id") or registered_account_id),
            "game_url": login.get("game_url") or cfg["server_url"],
            "game_server": game_server,
            "platform": platform,
            "aes_key": login["aes_key"].hex() if isinstance(login["aes_key"], (bytes, bytearray)) else str(login["aes_key"]),
            "aes_iv": login["aes_iv"].hex() if isinstance(login["aes_iv"], (bytes, bytearray)) else str(login["aes_iv"]),
        }
        append_account(account)
        print(f"  [{tag}] saved: {account['name']} | ID {account['ingame_id']}", flush=True)
        return account
    except Exception as exc:
        print(f"\n  X [{tag}] flow failed: {exc}", flush=True)
        return None

# ═══════════════════════════════════════════════════════════════════════════
#  INTERACTIVE — GEN ACCOUNTS
# ═══════════════════════════════════════════════════════════════════════════
def ask_region_menu(default="IND"):
    print(f"\n  Choose Region:")
    row = []
    for i, r in enumerate(REGION_LIST, 1):
        row.append(f"{i:>2}. {r}")
        if i % 3 == 0:
            print(f"      " + "      ".join(row)); row = []
    if row:
        print(f"      " + "      ".join(row))
    while True:
        try:
            raw = input("  > ").strip().upper()
        except (EOFError, KeyboardInterrupt):
            sys.exit(0)
        if not raw: return default
        if raw in REGION_LIST: return raw
        if raw.isdigit() and 1 <= int(raw) <= len(REGION_LIST):
            return REGION_LIST[int(raw) - 1]
        print(f"  ! invalid, try again")

def generate_accounts_interactive():
    print(f"\n  Gen Count => ", end="")
    try: count = int(input().strip())
    except (ValueError, EOFError, KeyboardInterrupt): return []
    if count <= 0: return []

    # Prefix (Ab iska use sirf fallback me hoga, server se naam milega toh wo use hoga)
    print(f"  Name Prefix (Fallback only) => ", end="")
    try: name_prefix = input().strip()
    except (EOFError, KeyboardInterrupt): return []
    if not name_prefix: name_prefix = "Anurag"

    global REGION
    REGION = ask_region_menu(default="IND")
    print(f"\n  Region => {REGION}\n")

    cfg = build_region_cfg(REGION)
    
    # Load devices list
    devices_list = load_device_details()
    if not devices_list:
        print(f"  X No devices found in '{DEVICE_DETAILS_FILE}'.")
        return []
    
    accounts = []
    for i in range(1, count + 1):
        # Har account ke liye random device uthao
        device = random.choice(devices_list)
        try:
            acc = create_one_account(i, count, cfg, name_prefix, device)
            if acc: 
                accounts.append(acc)
                # ═══════════════════════════════════════════════════════════
                # RATE LIMIT FIX: Har account ke baad 12 second wait
                # ═══════════════════════════════════════════════════════════
                if i < count:  # Aakhri account ke baad wait mat karo
                    print(f"  ⏳ Waiting 12s to avoid rate limit...")
                    time.sleep(12.0)
            else:
                # Agar fail ho gaya (naam duplicate ya rate limit)
                print(f"  ⏳ Waiting 30s (Rate Limit)...")
                time.sleep(30.0)
        except Exception as e:
            print(f"  X [{i}/{count}] failed: {e}")
            time.sleep(10.0)
    return accounts

def apply_ip_headers(headers, ip):
    return headers

# ═══════════════════════════════════════════════════════════════════════════
#  GUILD JOIN
# ═══════════════════════════════════════════════════════════════════════════
async def join_clan_for_account(account, clan_id, device=None):
    uid = str(account.get("uid") or "").strip()
    password = account.get("pass") or account.get("password")
    if not uid or not password:
        return False, "Missing uid or password"

    if not device:
        d_list = load_device_details()
        if d_list: device = random.choice(d_list)

    if not device:
        return False, "Device details required."

    account_region = (account.get("region") or "IND").upper()

    try:
        open_id, access_token, platform = await get_guest_token(uid, password)
    except Exception as e:
        return False, f"Token grant failed: {e}"
    if not open_id or not access_token:
        return False, "Failed to get token"

    platform = int(platform or 4)
    cfg_local = build_region_cfg(account_region)

    try:
        login = await asyncio.to_thread(
            major_login, "[clan]", open_id, access_token,
            cfg_local, platform, account_region, device,
        )
    except Exception as e:
        return False, f"MajorLogin failed: {e}"

    jwt = login.get("jwt")
    if not jwt:
        return False, "No JWT from MajorLogin"

    base_url = cfg_local["client_url"]
    url = f"{base_url.rstrip('/')}/RequestJoinClan"

    body = bytearray()
    body.extend(enc_varint((1 << 3) | 0))
    body.extend(enc_varint(int(clan_id)))
    payload_bytes = AES.new(KEY, AES.MODE_CBC, IV).encrypt(pad(bytes(body), 16))

    headers = {
        "Host": url.split("//")[1].split("/")[0],
        "User-Agent": USER_AGENT_UNITY,
        "Accept": "*/*",
        "Accept-Encoding": "deflate, gzip",
        "X-Ga-Sv": str(int(time.time())),
        "Authorization": f"Bearer {jwt}",
        "X-Ga": "v1 1",
        "ReleaseVersion": _OB_VERSION,
        "Content-Type": "application/x-www-form-urlencoded",
        "X-Unity-Version": "2018.4.12f1",
        "Connection": "Keep-Alive",
    }

    ssl_ctx = ssl.create_default_context()
    ssl_ctx.check_hostname = False
    ssl_ctx.verify_mode = ssl.CERT_NONE

    try:
        async with aiohttp.ClientSession() as session:
            async with session.post(
                url, data=payload_bytes, headers=headers,
                ssl=ssl_ctx, timeout=aiohttp.ClientTimeout(total=25),
            ) as r:
                status = r.status
                resp_body = await r.text()
    except Exception as e:
        return False, f"JoinClan network error: {e}"

    if status == 200:
        track_account_clan(uid, clan_id, account.get("name", ""),
                           account.get("ingame_id", ""))
        return True, "Join request sent"

    return False, f"HTTP {status} - {resp_body[:200]}"

async def join_clan_interactive():
    print(f"\n  Enter Guild Uid => ", end="")
    try:
        clan_id = input().strip()
    except (EOFError, KeyboardInterrupt):
        return
    if not clan_id or not clan_id.isdigit():
        print("  X Guild Uid must be numeric")
        return

    accounts = load_accounts()
    if not accounts:
        accounts = load_squad_accounts()
    if not accounts:
        print("  X No accounts found.")
        return

    tracker = load_clan_tracker()
    accounts_in_clans = tracker.get("accounts", {})
    available = [a for a in accounts if a.get("uid") not in accounts_in_clans]

    if not available:
        print("  ! All accounts already in clans.")
        return

    devices_list = load_device_details()
    if not devices_list:
        print(f"  X No devices found in '{DEVICE_DETAILS_FILE}'.")
        return

    print(f"\n  Joining {len(available)} account(s) to clan {clan_id}...\n")
    ok_count = 0
    for acc in available:
        device = random.choice(devices_list)
        ok_flag, msg = await join_clan_for_account(acc, clan_id, device)
        if ok_flag:
            print(f"  ✓ Joined => {acc.get('name', '?')}")
            ok_count += 1
        else:
            print(f"  X {acc.get('name', '?')} => {msg}")
        await asyncio.sleep(1.5)

    print(f"\n  [+] done: {ok_count}/{len(available)} joined")

# ═══════════════════════════════════════════════════════════════════════════
#  CLAN GLORY FETCH
# ═══════════════════════════════════════════════════════════════════════════
def get_clan_members_glory(token, clan_id, region="IND"):
    clan_id = int(clan_id)
    reg = str(region or "IND").upper()
    grp = REGION_GROUP.get(reg, "IND")
    base_url = REGION_URLS.get(grp, {}).get("client", "https://client.ind.freefiremobile.com/")
    body = build_proto({1: clan_id})
    url = base_url.rstrip("/") + "/GetClanMembers"
    headers = {
        "Authorization": f"Bearer {token}",
        "X-Unity-Version": "2022.3.47f1",
        "ReleaseVersion": _OB_VERSION,
        "Content-Type": "application/x-www-form-urlencoded",
        "User-Agent": USER_AGENT_UNITY,
        "Host": url.split("//")[1].split("/")[0],
        "Accept-Encoding": "gzip, deflate",
        "X-GA": "v1 1",
    }
    try:
        resp = requests.post(url, headers=headers, data=enc_aes(body), timeout=15, verify=False)
        if resp.status_code != 200:
            _log(f"Glory HTTP {resp.status_code} for clan {clan_id}: {resp.text[:150]}")
            return None
        content = resp.content
        if len(content) >= 2 and content[0] == 0x1f and content[1] == 0x8b:
            content = gzip.decompress(content)

        candidates = [content]
        if len(content) % 16 == 0:
            try:
                candidates.append(dec_aes(content))
            except Exception:
                pass

        try:
            import clan_pb2
            for buf in candidates:
                if not buf:
                    continue
                try:
                    proto = clan_pb2.GetClanMembersResponse()
                    proto.ParseFromString(buf)
                    if proto.entries:
                        glory_map = {}
                        for entry in proto.entries:
                            uid_val = getattr(entry.info, "uid", 0)
                            if uid_val:
                                glory_map[str(uid_val)] = {
                                    "name": getattr(entry.info, "name", "Unknown"),
                                    "total_glory": getattr(entry, "total_glory", 0),
                                    "weekly_glory": getattr(entry, "weekly_glory", 0),
                                }
                        if glory_map:
                            return glory_map
                except Exception:
                    continue
        except Exception:
            pass

        _log(f"Glory empty/unparsed for clan {clan_id} (len={len(content)})")
        return {}
    except Exception as e:
        _log(f"Glory fetch error: {e}")
        return None
# ═══════════════════════════════════════════════════════════════════════════
#  PTAG — UDP player tag helper (match.py ke liye)
# ═══════════════════════════════════════════════════════════════════════════
def _xor_bytes(data: bytes, key: bytes) -> bytes:
    return bytes(b ^ key[i % len(key)] for i, b in enumerate(data))

async def ptag(host: str, port: int, token: str, uid: str = "", region: str = "IND"):
    if not host or not port:
        return b""
    rb = region_byte(region)
    inner = build_proto({1: token, 2: str(uid), 3: region})
    pkt = bytes([rb]) + struct.pack(">H", len(inner)) + inner
    pkt = _xor_bytes(pkt, bytes(XOR_KEY_REG[:16]))

    def _send():
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.settimeout(5.0)
        try:
            s.sendto(pkt, (host, int(port)))
            data, _ = s.recvfrom(4096)
            return data
        except socket.timeout:
            return b""
        finally:
            s.close()

    try:
        return await asyncio.to_thread(_send)
    except Exception as e:
        _log(f"ptag error: {e}")
        return b""