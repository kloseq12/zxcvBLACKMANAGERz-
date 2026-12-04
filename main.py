import os, re
import io
import math
import json
import time
import urllib
import urllib.request
from typing import Optional
from datetime import datetime, timedelta
from obnova.mutelog import mutelogs_command

import random
import asyncio
import aiohttp
import yaml
import pymysql.cursors

from vkbottle.bot import Bot, Message, rules
from vkbottle import Keyboard, Callback, KeyboardButtonColor, Text, GroupEventType, GroupTypes, User
import sqlite3
import sys
import inspect
from collections import deque

import pytz
import tempfile
try:
    from PIL import Image, ImageDraw, ImageFont, ImageFilter, ImageChops
except ImportError:
    Image = ImageDraw = ImageFont = ImageFilter = ImageChops = None
from vkbottle.tools import PhotoMessageUploader


ENV_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env")


def load_env_config(path=ENV_FILE):
    values = {}
    if os.path.exists(path):
        with open(path, "r", encoding="utf-8") as env_file:
            for raw_line in env_file:
                line = raw_line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                key, value = line.split("=", 1)
                values[key.strip()] = value.strip().strip('"').strip("'")

    keys = (
        "APPLICATION_ID", "VK_APPLICATION_ID", "BOT_NAME", "BANSCHATS",
        "BOT_TOKEN", "VK_BOT_TOKEN", "NICKS_MAX", "NONICK_MAX",
        "GROUP_ID", "VK_GROUP_ID", "OWNER_IDS",
    )
    for key in keys:
        if key in os.environ:
            values[key] = os.environ[key]

    # Поддерживаем обе схемы .env: эту версию бота и прежний VK_-формат.
    bot_token = values.get("BOT_TOKEN") or values.get("VK_BOT_TOKEN")
    group_id = values.get("GROUP_ID") or values.get("VK_GROUP_ID")
    if not bot_token:
        raise RuntimeError("Не задан BOT_TOKEN: добавьте его в .env или переменные окружения хостинга")
    if not group_id:
        raise RuntimeError("Не задан GROUP_ID: добавьте его в .env или переменные окружения хостинга")

    owner_ids = [
        int(value.strip())
        for value in values.get("OWNER_IDS", "488828183,704582542").split(",")
        if value.strip()
    ]
    return {
        "application_id": values.get("APPLICATION_ID") or values.get("VK_APPLICATION_ID", ""),
        "bot_name": values.get("BOT_NAME", ""),
        "banschats": json.loads(values.get("BANSCHATS", "[]")),
        "bot-token": bot_token,
        "nicks_max": int(values.get("NICKS_MAX", 30)),
        "nonick_max": int(values.get("NONICK_MAX", 70)),
        "group_id": int(group_id),
        "owner_ids": owner_ids,
    }

# Сколько на страницу
MAX_LOGS=20
MAX_LOGS=20

# настройка отсылки сообщений в ЛС
p_message = 'Бот не принимает личные сообщения.'

config = load_env_config()
open_file = config

bot = Bot(token=open_file['bot-token'])
groupid = config['group_id']
OWNER_IDS = frozenset(config.get('owner_ids', [488828183, 704582542]))
PRIMARY_OWNER_ID = next(iter(config.get('owner_ids', [488828183])))
# Команды выдачи владельца бота доступны всем ID из OWNER_IDS в .env.
CHAT_BOT_OWNER_IDS = OWNER_IDS

# Защита от повторной обработки одного события VK.
_PROCESSED_MESSAGE_KEYS = set()
_PROCESSED_MESSAGE_ORDER = deque()
_PROCESSED_MESSAGE_LIMIT = 5000

class Console:
    @staticmethod
    def log(*args):
        print(*args)

console = Console()
    
# ====== CONFIG / FILES ======
CONFIG_FILE = ENV_FILE
ROLES_FILE = "roles.json"
BANS_COMMANDS_FILE = "banscommands.json"

# ---------------- Работа с файлом ----------------
def load_banscommands():
    try:
        with open(BANS_COMMANDS_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except:
        return {}

def save_banscommands(bans):
    with open(BANS_COMMANDS_FILE, "w", encoding="utf-8") as f:
        json.dump(bans, f, ensure_ascii=False, indent=4)

# ---------------- Проверка бана ----------------
def check_ban(user_id: int):
    bans = load_banscommands()
    return str(user_id) in bans

# универсальная функция синхронизации
        
# ---------------- COMMANDS LIST ----------------
cmds_users = [
    "Команда1\n",
    "Команда2\n"
]

cmds_moders = [
    "Команда 1\n",
    "Команда 2\n"
]

cmds_srmoders = [
    "SRMOD1\n",
    "SRMOD2\n"
]

cmds_admins = [
    "ADMIN1\n",
    "ADMIN2\n"
]

cmds_sradmins = [
    "SRADMIN1\n",
    "SRADMIN2\n"
]

cmds_owner = [
    "OWNER1\n"
]

cmds_sa = [
    "SA1\n",
    "SA2\n"
]

cmds_zsa = [
    "ZSA1\n",
    "ZSA2\n"
]

# ================== CONFIG ==================
CONFIG_FILE = ENV_FILE
    
MUTELIST_PER_PAGE = 20

def has_mute_access_sync(user_id: int, chat_id: int) -> bool:
    """Синхронная проверка прав: staff(userId,chatId) in (admin,owner,sr.administrator)
       или managers(userId).rang in (sa,zsa)"""
    global connection
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT rang FROM staff WHERE userId=%s AND chatId=%s", (user_id, chat_id))
            r = cursor.fetchone()
            if r and r.get("rang") in ("admin", "owner", "sr.administrator"):
                return True

            cursor.execute("SELECT rang FROM managers WHERE userId=%s", (user_id,))
            r2 = cursor.fetchone()
            if r2 and str(r2.get("rang")).lower() in ("sa", "zsa"):
                return True

        return False
    except Exception as e:
        print("MySQL error in has_mute_access_sync:", e)
        return False

# --- Вспомогательная функция: формат страниц ---
def make_page(chats: list, page: int, per_page: int = 40) -> str:
    start = (page - 1) * per_page
    end = start + per_page
    sliced = chats[start:end]
    if not sliced:
        return "Нет чатов на этой странице."
    return "\n".join(
        [f"{i+1}. {c['chatId']} | {c['title']}" for i, c in enumerate(sliced, start=start)]
    )   
    
def get_owner_chats(user_id: int):
    try:
        with get_connection() as connection:
            with connection.cursor() as cursor:
                cursor.execute("SELECT chatId, title FROM chats WHERE owner=%s ORDER BY id", (user_id,))
                return cursor.fetchall()
    except Exception as e:
        print("MySQL error in get_owner_chats:", e)
        return []

def get_mutes_sync(chat_id: int, per_page: int, offset: int):
    try:
        with get_connection() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    "SELECT userId, moder, term, reason FROM mutes WHERE chatId=%s ORDER BY id LIMIT %s OFFSET %s",
                    (chat_id, per_page, offset)
                )
                return cursor.fetchall()
    except Exception as e:
        print("MySQL error in get_mutes:", e)
        return []      
    
def load_data(file):
    if os.path.exists(file):
        try:
            with open(file, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return {}
    return {}

def save_data(file, data):
    with open(file, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

# ================== UTILS ==================
def format_number(n: int) -> str:
    return f"{n:,}".replace(",", ".")


def extract_user_id(message: Message):
    # Если ответом на сообщение
    if message.reply_message:
        return message.reply_message.from_id
    elif message.fwd_messages:
        return message.fwd_messages[0].from_id

    text = message.text or ""
    m = re.search(r"\[id(\d+)\|", text)
    if m:
        return int(m.group(1))
    m = re.search(r"(?:@id|id)(\d+)", text)
    if m:
        return int(m.group(1))
    m = re.search(r"vk\.com/id(\d+)", text)
    if m:
        return int(m.group(1))
    return None

# ================== LOCALIZATION ==================
class Localization:
    def __init__(self, path: str):
        self.data = {}
        try:
            with open(path, encoding="utf-8") as f:
                self.data = yaml.safe_load(f)
        except FileNotFoundError:
            print(f"Localization file {path} not found!")

    def get(self, key: str, **kwargs) -> str:
        parts = key.split(".")
        value = self.data
        try:
            for part in parts:
                value = value[part]
        except (KeyError, TypeError):
            return f"No translation ({key})"  # <-- оставляем
        # Подставляем переменные $(var)
        def repl(match):
            var_name = match.group(1)
            return str(kwargs.get(var_name, f"$({var_name})"))
        return re.sub(r"\$\((\w+)\)", repl, value)     

# Создаём объект локализации
loc = Localization("localization.yml")

# Monkey patch метода replyLocalizedMessage для Message
async def replyLocalizedMessage(self, key: str, variables: dict = None, keyboard=None):
    text = loc.get(key, **(variables or {}))
    # Если текст вернул fallback "No translation", тоже отвечаем сообщением
    if text.startswith("No translation"):
        await self.reply(text, keyboard=keyboard)
        return
    await self.reply(text, keyboard=keyboard)

Message.replyLocalizedMessage = replyLocalizedMessage

# ====== UTILITIES ======
def extract_user_id_from_text(text: str) -> Optional[int]:
    if not text:
        return None
    m = re.search(r"\[id(\d+)\|", text)
    if m:
        return int(m.group(1))
    m = re.search(r"(?:@id|id)(\d+)", text)
    if m:
        return int(m.group(1))
    m = re.search(r"vk(?:\.com|\.ru)/id(\d+)", text)
    if m:
        return int(m.group(1))
    m = re.search(r"\b(\d{4,})\b", text)
    if m:
        return int(m.group(1))
    return None
    
async def extract_user_id(message: Message) -> Optional[int]:
    # reply
    if getattr(message, "reply_message", None):
        return message.reply_message.from_id
    # forwarded
    if getattr(message, "fwd_messages", None):
        if len(message.fwd_messages) > 0:
            return message.fwd_messages[0].from_id
    # parse text
    text = message.text or ""
    uid = extract_user_id_from_text(text)
    if uid:
        return uid
    return None

# Проверка логики
async def get_logic(number):
    # Если number None или меньше 1 — возвращаем False
    if not number or number < 1:
        return False
    return True

# Проверка выхода/отключения чата
async def check_quit(chat_id=int):
    sql.execute(f"SELECT silence FROM chats WHERE chat_id = {chat_id}")
    fetch = sql.fetchone()
    if not fetch:
        return False
    # Передаём безопасно в get_logic
    return await get_logic(fetch[0])

async def getID(arg: str):
    arg_split = arg.split("|")

    if arg_split[0] == arg:
        try:
            # --- Проверка на vk.com, vk.me, vk.ru ---
            if any(domain in arg for domain in ["vk.com/", "vk.me/", "vk.ru/"]):
                clean_arg = (
                    arg.replace("https://", "")
                    .replace("http://", "")
                    .replace("www.", "")
                )

                for domain in ["vk.com/", "vk.me/", "vk.ru/"]:
                    if domain in clean_arg:
                        clean_arg = clean_arg.split(domain)[1]
                        break

                scr_split = await bot.api.utils.resolve_screen_name(clean_arg)
                x = json.loads(scr_split.json())
                return int(x["object_id"])
        except:
            pass

        # --- Если передан vk.com/idXXX ---
        com_split = arg.split("vk.com/id")
        try:
            if com_split[1].isnumeric():
                return com_split[1]
            else:
                return False
        except:
            # --- Если просто vk.com/username ---
            for domain in ["vk.com/", "vk.me/", "vk.ru/"]:
                if domain in arg:
                    try:
                        screen_split = arg.split(domain)
                        scr_split = await bot.api.utils.resolve_screen_name(screen_split[1])
                        ut_split = str(scr_split).split(" ")
                        obj_split = ut_split[1].split("_id=")
                        if not obj_split[1].isnumeric():
                            return False
                        return obj_split[1]
                    except:
                        return False

    try:
        id_split = arg_split[0].split("id")
        return int(id_split[1])
    except:
        return False        

async def get_owner_target_id(arg: str):
    """Возвращает ID пользователя или отрицательный ID сообщества."""
    value = str(arg or "").strip()

    numeric_value = value.strip("[]")
    if re.fullmatch(r"-?\d+", numeric_value):
        return int(numeric_value)

    club_match = re.search(r"(?:club|public)(\d+)", value, flags=re.IGNORECASE)
    if club_match:
        return -int(club_match.group(1))

    try:
        clean_value = (
            value.replace("https://", "")
            .replace("http://", "")
            .replace("www.", "")
        )
        for domain in ("vk.com/", "vk.me/", "vk.ru/"):
            if domain in clean_value:
                screen_name = clean_value.split(domain, 1)[1].split("?", 1)[0].strip("/")
                resolved = await bot.api.utils.resolve_screen_name(screen_name)
                data = json.loads(resolved.json())
                object_id = int(data["object_id"])
                object_type = str(data.get("type", "")).lower()
                if object_type in {"group", "page", "event"}:
                    return -abs(object_id)
                return object_id
    except Exception:
        pass

    resolved_id = await getID(value)
    return int(resolved_id) if resolved_id is not False else False

async def get_registration_date(user_id=int):
    vk_link = f"http://vk.com/foaf.php?id={user_id}"
    with urllib.request.urlopen(vk_link) as response:
        vk_xml = response.read().decode("windows-1251")

    parsed_xml = re.findall(r'created dc:date="(.*)"', vk_xml)
    for item in parsed_xml:
        sp_i = item.split('+')
        str = sp_i[0]  # строка с вашей датой

        PATTERN_IN1 = "%Y-%m-%dT%H:%M:%S"  # формат вашей даты
        PATTERN_OUT1 = "%B"  # формат даты, который вам нужен на выходе

        date1 = datetime.strptime(str, PATTERN_IN1)
        cp_date1 = datetime.strftime(date1, PATTERN_OUT1)

        locales = {"November": "ноября", "October": "октября", "September": "сентября", "August": "августа",
                   "July": "июля", "June": "июня", "May": "мая", "April": "апреля", "March": "марта",
                   "February": "февраля", "January": "января", "December": "декабря"}
        m = locales.get(cp_date1)

        PATTERN_IN = "%Y-%m-%dT%H:%M:%S"  # формат вашей даты
        PATTERN_OUT = f"%d-ого {m} 20%yг"  # формат даты, который вам нужен на выходе

        date = datetime.strptime(str, PATTERN_IN)
        cp_date = datetime.strftime(date, PATTERN_OUT)

    return cp_date

async def get_string(text=[], arg=int):
    data_string = []
    for i in range(len(text)):
        if i < arg: pass
        else: data_string.append(text[i])
    return_string = " ".join(data_string)
    if return_string == "": return False
    else: return return_string


def get_command_text(message: Message, skipped_arguments: int = 0) -> str:
    """Возвращает текст после команды и служебных аргументов, сохраняя Enter."""
    source = (message.text or "").replace("\r\n", "\n").replace("\r", "\n")
    parts = source.split(maxsplit=skipped_arguments + 1)
    if len(parts) <= skipped_arguments + 1:
        return ""
    return parts[skipped_arguments + 1]

database = sqlite3.connect('database.db')
sql = database.cursor()
async def check_chat(chat_id=int):
    sql.execute(f"SELECT * FROM chats WHERE chat_id = {chat_id}")
    if sql.fetchone() == None: return False
    else: return True
    
sql.execute("""
CREATE TABLE IF NOT EXISTS gbanlist (
    user_id BIGINT NOT NULL,
    moderator_id BIGINT NOT NULL,
    reason_gban TEXT NOT NULL,
    datetime_globalban TEXT NOT NULL
)
""")
database.commit()

# Таблица для списка глобальных связок
sql.execute("""
CREATE TABLE IF NOT EXISTS gsync_list (
    owner_id INTEGER,
    table_name TEXT
)
""")
database.commit()

sql.execute("""
CREATE TABLE IF NOT EXISTS globalban (
    user_id BIGINT NOT NULL,
    moderator_id BIGINT NOT NULL,
    reason_gban TEXT NOT NULL,
    datetime_globalban TEXT NOT NULL
)
""")
database.commit()

sql.execute("""CREATE TABLE IF NOT EXISTS rules (
    chat_id INTEGER PRIMARY KEY,
    description TEXT
)""")
database.commit()

sql.execute("""CREATE TABLE IF NOT EXISTS info (
    chat_id INTEGER PRIMARY KEY,
    description TEXT
)""")
database.commit()

sql.execute("""CREATE TABLE IF NOT EXISTS bot_settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
)""")
sql.execute(
    "INSERT OR IGNORE INTO bot_settings (key, value) VALUES (?, ?)",
    ("activation_whitelist_mode", "1"),
)
database.commit()

sql.execute("""CREATE TABLE IF NOT EXISTS antisliv (
    chat_id INTEGER PRIMARY KEY,
    mode INTEGER DEFAULT 0
)""")
database.commit()

sql.execute("""
CREATE TABLE IF NOT EXISTS blacklist (
    user_id BIGINT NOT NULL,
    moderator_id BIGINT NOT NULL,
    reason_gban TEXT NOT NULL,
    datetime_globalban TEXT NOT NULL
)
""")
database.commit()

sql.execute("""
CREATE TABLE IF NOT EXISTS bot_whitelist (
    user_id INTEGER PRIMARY KEY,
    added_by INTEGER NOT NULL,
    added_at INTEGER NOT NULL
)
""")
owner_added_at = int(datetime.now().timestamp())
sql.executemany(
    "INSERT OR IGNORE INTO bot_whitelist (user_id, added_by, added_at) VALUES (?, ?, ?)",
    [(owner_id, owner_id, owner_added_at) for owner_id in OWNER_IDS]
)
database.commit()

sql.execute("""
CREATE TABLE IF NOT EXISTS zov_image_sessions (
    session_id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    peer_id INTEGER NOT NULL,
    chat_id INTEGER NOT NULL,
    mode TEXT NOT NULL,
    target_type TEXT,
    reason TEXT NOT NULL,
    command_cmid INTEGER NOT NULL,
    prompt_cmid INTEGER,
    status TEXT NOT NULL,
    created_at INTEGER NOT NULL
)
""")
database.commit()

sql.execute("""
CREATE TABLE IF NOT EXISTS protection (
    chat_id BIGINT NOT NULL PRIMARY KEY,
    mode INT NOT NULL
);
""")

database.commit()

sql.execute("""
CREATE TABLE IF NOT EXISTS mutesettings (
    chat_id BIGINT NOT NULL PRIMARY KEY,
    mode INT NOT NULL
);
""")

database.commit()

# Создание таблицы logchats, если не существует
sql.execute("""
CREATE TABLE IF NOT EXISTS logchats (
    user_id INTEGER,
    target_id INTEGER,
    role INTEGER,
    log TEXT
)
""")
database.commit()

# ======= сообщения за седня ==================
sql.execute("""
CREATE TABLE IF NOT EXISTS messages_today (
    user_id INTEGER,
    chat_id INTEGER
)
""")
database.commit()

sql.execute("""
CREATE TABLE IF NOT EXISTS banschats (
    chat_id INTEGER PRIMARY KEY
)
""")
database.commit()

sql.execute("""
CREATE TABLE IF NOT EXISTS bugsusers (
    user_id INTEGER,
    bug TEXT,
    datetime TEXT,
    bug_counts_user INTEGER
)
""")
database.commit()

# Таблица с регистрацией серверов
sql.execute("""
CREATE TABLE IF NOT EXISTS servers_list (
    owner_id INTEGER,
    server_number TEXT,
    table_name TEXT
)
""")
database.commit()

sql.execute("""
CREATE TABLE IF NOT EXISTS server_links(
    server_id INTEGER,
    chat_id INTEGER,
    chat_title TEXT
)
""")
database.commit()

sql.execute("""
CREATE TABLE IF NOT EXISTS photosettings (
    chat_id BIGINT NOT NULL PRIMARY KEY,
    mode INT NOT NULL
);
""")

database.commit()

try:
    # Проверяем, есть ли старая таблица с неправильными колонками
    sql.execute("PRAGMA table_info(ban_words)")
    columns = [col[1] for col in sql.fetchall()]

    # Если нужных колонок нет — пересоздаём таблицу
    if "word" not in columns or "creator_id" not in columns or "time" not in columns:
        print("[INIT] Пересоздание таблицы ban_words...")
        sql.execute("DROP TABLE IF EXISTS ban_words")
        sql.execute("""
        CREATE TABLE IF NOT EXISTS ban_words (
            word TEXT NOT NULL,
            creator_id INTEGER NOT NULL,
            time TEXT NOT NULL
        )
        """)
        database.commit()
        print("[INIT] Таблица ban_words успешно пересоздана.")
except Exception as e:
    print(f"[INIT] Ошибка при проверке таблицы ban_words: {e}")    

async def new_chat(chat_id: int, peer_id: int, owner_id: int, chat_type: str = "def"):
    # Проверяем, какие колонки реально есть
    sql.execute("PRAGMA table_info(chats)")
    columns = [col[1] for col in sql.fetchall()]

    # Формируем список колонок и значений для INSERT
    insert_columns = ["chat_id", "peer_id", "owner_id"]
    insert_values = [chat_id, peer_id, owner_id]

    if "welcome_msg" in columns:
        insert_columns.append("welcome_msg")
        insert_values.append("Добро пожаловать, уважаемый %i пользователь!")

    if "type" in columns:
        insert_columns.append("type")
        insert_values.append(chat_type)

    sql.execute(f"INSERT INTO chats ({', '.join(insert_columns)}) VALUES ({', '.join(['?']*len(insert_values))})", insert_values)

    # Создаём остальные таблицы для чата
    sql.execute(f"CREATE TABLE IF NOT EXISTS permissions_{chat_id} (user_id BIGINT, level BIGINT);")
    sql.execute(f"CREATE TABLE IF NOT EXISTS nicks_{chat_id} (user_id BIGINT, nick TEXT);")
    sql.execute(f"CREATE TABLE IF NOT EXISTS banwords_{chat_id} (banword TEXT);")
    sql.execute(f"CREATE TABLE IF NOT EXISTS warns_{chat_id} (user_id BIGINT, count BIGINT, moder BIGINT, reason TEXT, date BIGINT, date_string TEXT);")
    sql.execute(f"CREATE TABLE IF NOT EXISTS mutes_{chat_id} (user_id BIGINT, moder TEXT, reason TEXT, date BIGINT, date_string TEXT, time BIGINT);")
    sql.execute(f"CREATE TABLE IF NOT EXISTS mutelogs_{chat_id} (user_id BIGINT, moder_id BIGINT, reason TEXT, date BIGINT, date_string TEXT, mute_time BIGINT, status TEXT);")
    sql.execute(f"CREATE TABLE IF NOT EXISTS bans_{chat_id} (user_id BIGINT, moder BIGINT, reason TEXT, date BIGINT, date_string TEXT);")
    sql.execute(f"CREATE TABLE IF NOT EXISTS messages_{chat_id} (user_id BIGINT, date BIGINT, date_string TEXT, message_id BIGINT, cmid BIGINT);")
    sql.execute(f"CREATE TABLE IF NOT EXISTS warnhistory_{chat_id} (user_id BIGINT, count BIGINT, moder BIGINT, reason TEXT, date BIGINT, date_string TEXT);")
    sql.execute(f"CREATE TABLE IF NOT EXISTS punishments_{chat_id} (user_id BIGINT, date TEXT);")

    database.commit()
      
async def get_role(user_id = int, chat_id = int):
    sql.execute(f"SELECT level FROM global_managers WHERE user_id = {user_id}")
    fetch = sql.fetchone()
    try:
        if fetch[0] == 2: return 9 # ЗР
        if fetch[0] == 4: return 11 # ОЗР
        if fetch[0] == 6: return 13 # СР
        if fetch[0] == 8: return 14 # Владелец бота
        if fetch[0] == 7: return 15 # РБ
    except:
        sql.execute(f"SELECT owner_id FROM chats WHERE chat_id = {chat_id}")
        if sql.fetchall()[0][0] == user_id: return 7
        sql.execute(f"SELECT level FROM permissions_{chat_id} WHERE user_id = {user_id}")
        fetch = sql.fetchone()
        if fetch == None: return 0
        else: return fetch[0]

async def get_warns(user_id=int, chat_id=int):
    sql.execute(f"SELECT count FROM warns_{chat_id} WHERE user_id = {user_id}")
    fetch = sql.fetchone()
    if fetch == None: return 0
    else: return fetch[0]

def paginate_list(items, page, per_page=20):
    page = max(1, int(page or 1))
    start = (page - 1) * per_page
    end = start + per_page
    return items[start:end], (len(items) + per_page - 1) // per_page

def make_nav_keyboard(base_cmd, page, chat_context_id):
    kb = Keyboard(inline=True)
    prev_payload = {"command": f"{base_cmd}minus", "page": page, "chatId": chat_context_id}
    next_payload = {"command": f"{base_cmd}plus", "page": page, "chatId": chat_context_id}
    kb.add(Callback("⏪", prev_payload), color=KeyboardButtonColor.NEGATIVE)
    kb.add(Callback("⏩", next_payload), color=KeyboardButtonColor.POSITIVE)
    return kb


async def build_global_ban_list_page(base_cmd, page, chat_id):
    list_settings = {
        "blacklist": (
            "blacklist",
            "Список пользователей в чёрном списке бота",
        ),
        "gbanlist": (
            "globalban",
            "Список пользователей в глобальной блокировке",
        ),
        "gbanpllist": (
            "gbanlist",
            "Список пользователей в блокировке /gbanpl",
        ),
    }
    table_name, title = list_settings[base_cmd]
    sql.execute(
        f"SELECT user_id, moderator_id, reason_gban, datetime_globalban "
        f"FROM {table_name} ORDER BY rowid DESC"
    )
    rows = sql.fetchall()
    page_items, total_pages = paginate_list(rows, page, 20)
    total_pages = max(1, total_pages)
    if not page_items:
        return None, total_pages

    lines = []
    start_number = (page - 1) * 20 + 1
    for number, (uid, moderator, reason, date) in enumerate(
        page_items,
        start=start_number,
    ):
        try:
            name = await get_user_name(uid, chat_id)
        except Exception:
            name = str(uid)
        lines.append(
            f"{number}. [https://vk.com/id{uid}|{name}] | "
            f"[https://vk.com/id{moderator}|Модератор] | Причина: {reason} | {date}"
        )

    return (
        f"{title} (страница {page}/{total_pages}):\n\n" + "\n".join(lines),
        total_pages,
    )

# === Проверка, к какой связке принадлежит чат ===
async def get_gsync_chats(chat_id):
    sql.execute("SELECT owner_id, table_name FROM gsync_list")
    gsyncs = sql.fetchall()

    for owner_id, table_name in gsyncs:
        try:
            sql.execute(f"SELECT chat_id FROM {table_name} WHERE chat_id = ?", (chat_id,))
            if sql.fetchone():
                sql.execute(f"SELECT chat_id FROM {table_name}")
                chats = sql.fetchall()
                return [c[0] for c in chats]
        except:
            continue
    return None

# === Получение связки по чату (для info) ===
async def get_gsync_table(chat_id):
    sql.execute("SELECT owner_id, table_name FROM gsync_list")
    gsyncs = sql.fetchall()

    for owner_id, table_name in gsyncs:
        try:
            sql.execute(f"SELECT chat_id FROM {table_name} WHERE chat_id = ?", (chat_id,))
            if sql.fetchone():
                return {"owner": owner_id, "table": table_name}
        except:
            continue
    return None    

async def get_user_name(user_id: int, chat_id: int | None = None) -> str:
    user_id = int(user_id)
    if user_id < 0:
        try:
            groups = await bot.api.groups.get_by_id(group_ids=[abs(user_id)])
            if groups and len(groups) > 0:
                return groups[0].name
        except Exception:
            pass
        return str(user_id)

    # Сначала проверяем ник в базе, только если chat_id задан
    if chat_id is not None:
        try:
            sql.execute(f"SELECT nick FROM nicks_{chat_id} WHERE user_id = ?", (user_id,))
            fetch = sql.fetchone()
            if fetch and fetch[0]:
                return fetch[0]
        except:
            pass  # На случай, если таблицы нет

    # Если ника нет или chat_id не задан, пытаемся получить имя и фамилию через API
    try:
        info = await bot.api.users.get(user_ids=user_id)
        if info and len(info) > 0:
            return f"{info[0].first_name} {info[0].last_name}"
    except:
        pass

    # Если ничего не получилось, возвращаем ID
    return str(user_id)

async def format_vk_mention(entity_id: int, chat_id: int | None = None) -> str:
    entity_id = int(entity_id)
    name = await get_user_name(entity_id, chat_id)
    if entity_id < 0:
        return f"[club{abs(entity_id)}|{name}]"
    return f"[https://vk.com/id{entity_id}|{name}]"
    
# Функция очистки варнов
async def clear_all_warns(chat_id: int) -> int:
    # Проверяем, есть ли записи
    sql.execute(f"SELECT DISTINCT user_id FROM warns_{chat_id}")
    users = sql.fetchall()

    if not users:
        return 0  # ничего нет

    count = len(users)

    # Удаляем все варны
    sql.execute(f"DELETE FROM warns_{chat_id}")
    database.commit()

    return count
    
async def is_nick(user_id=int, chat_id=int):
    sql.execute(f"SELECT nick FROM nicks_{chat_id} WHERE user_id = {user_id}")
    if sql.fetchone() == None: return False
    else: return True

async def setnick(user_id=int, chat_id=int, nick=str):
    sql.execute(f"SELECT nick FROM nicks_{chat_id} WHERE user_id = {user_id}")
    if sql.fetchone() == None:
        sql.execute(f"INSERT INTO nicks_{chat_id} VALUES (?, ?)", (user_id, nick))
        database.commit()
    else:
        sql.execute(f"UPDATE nicks_{chat_id} SET nick = ? WHERE user_id = ?", (nick, user_id))
        database.commit()

async def rnick(user_id=int, chat_id=int):
    sql.execute(f"DELETE FROM nicks_{chat_id} WHERE user_id = {user_id}")
    database.commit()

async def get_acc(chat_id=int, nick=str):
    sql.execute(f"SELECT user_id FROM nicks_{chat_id} WHERE nick = '{nick}'")
    fetch = sql.fetchone()
    if fetch == None: return False
    else: return fetch[0]

async def get_nick(user_id=int, chat_id=int):
    sql.execute(f"SELECT nick FROM nicks_{chat_id} WHERE user_id = {user_id}")
    fetch = sql.fetchone()
    if fetch == None: return False
    else: return fetch[0]

async def log_economy(user_id=None, target_id=None, amount=None, log=None):
    try:
        sql.execute(
            "INSERT INTO economy (user_id, target_id, amount, log) VALUES (?, ?, ?, ?)",
            (user_id, target_id, amount, log)
        )
        database.commit()
        print(f"[ECONOMY LOG] {user_id} -> {target_id} | {amount} | {log}")
    except Exception as e:
        print(f"[ECONOMY LOG ERROR] {e}")       
        
async def chats_log(user_id=None, target_id=None, role=None, log=None):
    try:
        sql.execute(
            "INSERT INTO logchats (user_id, target_id, role, log) VALUES (?, ?, ?, ?)",
            (user_id, target_id, role, log)
        )
        database.commit()
        print(f"[CHATS LOG] {user_id} -> {target_id} | {role} | {log}")
    except Exception as e:
        print(f"[CHATS LOG ERROR] {e}")       
        
async def add_message_today(user_id=None, chat_id=None):
    try:
        sql.execute(
            "INSERT INTO messages_today (user_id, chat_id) VALUES (?, ?)",
            (user_id, chat_id)
        )
        database.commit()
        return
    except Exception as e:
        print(f"[Ошибка при обработке сообщения] {e}")               

async def nlist(chat_id: int, page: int):
    sql.execute(f"SELECT * FROM nicks_{chat_id}")
    fetch = sql.fetchall()
    if not fetch:
        return []

    nicks = []
    gi = 0
    max_nicks = config.get('nicks_max', 20)

    start = (page - 1) * max_nicks
    end = page * max_nicks

    for i in fetch:
        if gi < start:
            gi += 1
            continue
        if gi >= end:
            break

        info = await bot.api.users.get(user_ids=i[0])
        if info and len(info) > 0:
            name = f"{info[0].first_name} {info[0].last_name}"
        else:
            name = "Ошибка"

        nicks.append(f"{gi+1}. [https://vk.com/id{i[0]}|{name}] -- {i[1]}")
        gi += 1

    return nicks 

async def nonick(chat_id=int, page=int):
    sql.execute(f"SELECT * FROM nicks_{chat_id}")
    fetch = sql.fetchall()
    nicks = []
    for i in fetch:
        nicks.append(i[0])

    gi = 0
    nonick = []
    max_nonick = config['nonick_max']
    users = await bot.api.messages.get_conversation_members(peer_id=2000000000+chat_id)
    users = json.loads(users.json())
    for i in users["profiles"]:
        if not i['id'] in nicks:
            gi = gi + 1
            if page*max_nonick >= gi and page*max_nonick-max_nonick < gi:
                nonick.append(f"{gi}) [https://vk.com/id{i['id']}|{i['first_name']} {i['last_name']}]")

    return nonick

async def warn(chat_id=int, user_id=int, moder=int, reason=str):
    actualy_warns = await get_warns(user_id, chat_id)
    date = time.time()
    cd = str(datetime.now()).split('.')
    date_string = cd[0]
    sql.execute(f"INSERT INTO warnhistory_{chat_id} VALUES (?, {actualy_warns+1}, ?, ?, {date}, '{date_string}')",(user_id, moder, reason))
    database.commit()
    if actualy_warns < 1:
        sql.execute(f"INSERT INTO warns_{chat_id} VALUES (?, 1, ?, ?, {date}, '{date_string}')", (user_id, moder, reason))
        database.commit()
        return 1
    else:
        sql.execute(f"UPDATE warns_{chat_id} SET user_id = ?, count = ?, moder = ?, reason = ?, date = {date}, date_string = '{date_string}' WHERE user_id = {user_id}", (user_id, actualy_warns+1, moder, reason))
        database.commit()
        return actualy_warns+1

async def clear_warns(chat_id=int, user_id=int):
    sql.execute(f"DELETE FROM warns_{chat_id} WHERE user_id = {user_id}")
    database.commit()

async def unwarn(chat_id=int, user_id=int):
    warns = await get_warns(user_id, chat_id)
    if warns < 2: await clear_warns(chat_id, user_id)
    else:
        sql.execute(f"UPDATE warns_{chat_id} SET count = {warns-1} WHERE user_id = {user_id}")
        database.commit()

    return warns-1

async def gwarn(user_id=int, chat_id=int):
    sql.execute(f"SELECT * FROM warns_{chat_id} WHERE user_id = {user_id}")
    fetch = sql.fetchone()
    if fetch == None: return False
    else:
        return {
            'count': fetch[1],
            'moder': fetch[2],
            'reason': fetch[3],
            'time': fetch[5]
        }

async def warnhistory(user_id=int, chat_id=int):
    sql.execute(f"SELECT * FROM warnhistory_{chat_id} WHERE user_id = {user_id}")
    fetch = sql.fetchall()
    warnhistory_mass = []
    gi = 0
    if fetch == None: return False
    else:
        for i in fetch:
            gi = gi + 1
            warnhistory_mass.append(f"{gi}) [https://vk.com/id{i[2]}|Модератор] | {i[3]} | {i[5]}")

    return warnhistory_mass

async def warnlist(chat_id=int):
    sql.execute(f"SELECT * FROM warns_{chat_id}")
    fetch = sql.fetchall()
    warns = []
    gi = 0
    for i in fetch:
        gi = gi + 1
        warns.append(f"{gi}) [https://vk.com/id{i[0]}|Пользователь] | {i[3]} | [https://vk.com/id{i[2]}|Модератор] | {i[1]}/3 | {i[5]}")

    if fetch == None: return False
    return warns

async def staff(chat_id: int):
    # ==== Локальные права из чата ====
    sql.execute(f"SELECT * FROM permissions_{chat_id}")
    fetch = sql.fetchall()
    moders = []
    stmoders = []
    admins = []
    stadmins = []
    zamspecadm = []
    specadm = []

    if fetch:
        for i in fetch:
            level = i[1]
            user_id = i[0]
            if level == 1: moders.append(f'[https://vk.com/id{user_id}|{await get_user_name(user_id, chat_id)}]')
            elif level == 2: stmoders.append(f'[https://vk.com/id{user_id}|{await get_user_name(user_id, chat_id)}]')
            elif level == 3: admins.append(f'[https://vk.com/id{user_id}|{await get_user_name(user_id, chat_id)}]')
            elif level == 4: stadmins.append(f'[https://vk.com/id{user_id}|{await get_user_name(user_id, chat_id)}]')
            elif level == 5: zamspecadm.append(f'[https://vk.com/id{user_id}|{await get_user_name(user_id, chat_id)}]')
            elif level == 6: specadm.append(f'[https://vk.com/id{user_id}|{await get_user_name(user_id, chat_id)}]')

    # ==== Глобальные права ====
    sql.execute("SELECT user_id, level FROM global_managers WHERE level IN (2,3,4,5,6,7,8)")
    global_fetch = sql.fetchall()
    zamruk = []
    oszamruk = []
    ruk = []
    botowners = []
    dev = []
    zamglt = []
    glt = []

    for user_id, level in global_fetch:
        if level == 2: zamruk.append(f'[https://vk.com/id{user_id}|{await get_user_name(user_id, None)}]')
        elif level == 4: oszamruk.append(f'[https://vk.com/id{user_id}|{await get_user_name(user_id, None)}]')
        elif level == 6: ruk.append(f'[https://vk.com/id{user_id}|{await get_user_name(user_id, None)}]')
        elif level == 8: botowners.append(f'[https://vk.com/id{user_id}|{await get_user_name(user_id, None)}]')
        elif level == 7: dev.append(f'[https://vk.com/id{user_id}|{await get_user_name(user_id, None)}]')

    return {
        'moders': moders,
        'stmoders': stmoders,
        'admins': admins,
        'stadmins': stadmins,
        'zamspecadm': zamspecadm,
        'specadm': specadm,
        'zamruk': zamruk,
        'oszamruk': oszamruk,
        'ruk': ruk,
        'botowners': botowners,
        'dev': dev,
        'zamglt': zamglt,
        'glt': glt
    }    

async def add_mute(user_id=int, chat_id=int, moder=int, reason=str, mute_time=int):
    cd = str(datetime.now()).split('.')
    date_string = cd[0]
    sql.execute(f"INSERT INTO mutes_{chat_id} VALUES (?, ?, ?, ?, ?, ?)", (user_id, moder, reason, time.time(), date_string, mute_time))
    database.commit()

async def add_mutelog(chat_id=int, user_id=int, moder_id=int, reason=str, mute_time=int, status=str):
    sql.execute(f"CREATE TABLE IF NOT EXISTS mutelogs_{chat_id} (user_id BIGINT, moder_id BIGINT, reason TEXT, date BIGINT, date_string TEXT, mute_time BIGINT, status TEXT);")
    cd = str(datetime.now()).split('.')
    date_string = cd[0]
    sql.execute(f"INSERT INTO mutelogs_{chat_id} VALUES (?, ?, ?, ?, ?, ?, ?)", (user_id, moder_id, reason, time.time(), date_string, mute_time, status))
    database.commit()

async def get_mute(user_id=int, chat_id=int):
    await checkMute(chat_id, user_id)

    sql.execute(f"SELECT * FROM mutes_{chat_id} WHERE user_id = {user_id}")
    fetch = sql.fetchone()

    if fetch == None: return False
    else:
        return {
            'moder': fetch[1],
            'reason': fetch[2],
            'date': fetch[4],
            'time': fetch[5]
        }

async def unmute(user_id=int, chat_id=int):
    sql.execute(f"DELETE FROM mutes_{chat_id} WHERE user_id = {user_id}")
    database.commit()

async def mutelist(chat_id=int):
    sql.execute(f"SELECT * FROM mutes_{chat_id}")
    fetch = sql.fetchall()
    mutes = []
    if fetch==None: return False
    else:
        for i in fetch:
            if not await checkMute(chat_id, i[0]):
                do_time = datetime.fromisoformat(i[4]) + timedelta(minutes=i[5])
                mute_time = str(do_time).split('.')[0]
                try:
                    int(i[1])
                    mutes.append(f"[https://vk.com/id{i[0]}|Пользователь] | {i[2]} | [https://vk.com/id{i[1]}|модератор] | До: {mute_time}")
                except: mutes.append(f"[https://vk.com/id{i[0]}|Пользователь] | {i[2]} | Бот | До: {mute_time}")

    return mutes

async def checkMute(chat_id=int, user_id=int):
    sql.execute(f"SELECT * FROM mutes_{chat_id} WHERE user_id = {user_id}")
    fetch = sql.fetchone()
    if not fetch == None:
        do_time = datetime.fromisoformat(fetch[4]) + timedelta(minutes=fetch[5])
        if datetime.now() > do_time:
            sql.execute(f"DELETE FROM mutes_{chat_id} WHERE user_id = {user_id}")
            database.commit()
            return True
        else: return False
    return False

async def get_banwords(chat_id=int):
    sql.execute(f"SELECT * FROM banwords_{chat_id}")
    banwords = []
    fetch = sql.fetchall()
    for i in fetch:
        banwords.append(i[0])

    return banwords

async def clear(user_id=int, chat_id=int, group_id=int, peer_id=int):
    sql.execute(f"SELECT cmid FROM messages_{chat_id} WHERE user_id = {user_id}")
    fetch = sql.fetchall()
    cmids = []
    gi = 0
    for i in fetch:
        gi = gi + 1
        if gi <= 199:
            cmids.append(i[0])
    try: await bot.api.messages.delete(group_id=group_id, peer_id=peer_id, delete_for_all=True, cmids=cmids)
    except: pass

    sql.execute(f"DELETE FROM messages_{chat_id} WHERE user_id = {user_id}")
    database.commit()

async def new_message(user_id=int, message_id=int, cmid=int, chat_id=int):
    cd = str(datetime.now()).split('.')
    date_string = cd[0]
    sql.execute(f"INSERT INTO messages_{chat_id} VALUES (?, ?, ?, ?, ?)", (user_id, time.time(), date_string, message_id, cmid))
    database.commit()



# --- Функция проверки бана только в одном чате ---
async def checkban(user_id: int, chat_id: int):
    try:
        sql.execute(f"SELECT * FROM bans_{chat_id} WHERE user_id = ?", (user_id,))
        fetch = sql.fetchone()
        if not fetch:
            return False
        return {
            'moder': fetch[1],
            'reason': fetch[2],
            'date': fetch[4]
        }
    except:
        return False  # если таблицы нет   
        
async def checkban_all(user_id: int):
    sql.execute("SELECT chat_id, title FROM chats")
    chats_list = sql.fetchall()

    all_bans = []
    count_bans = 0

    i = 1
    for c in chats_list:
        chat_id_check, chat_title = c
        table_name = f"bans_{chat_id_check}"
        try:
            sql.execute(f"SELECT moderator_id, reason, date FROM {table_name} WHERE user_id = ?", (user_id,))
            user_bans = sql.fetchall()
            for ub in user_bans:
                mod_id, reason, date = ub
                all_bans.append(f"{i}) {chat_title} | [https://vk.com/id{mod_id}|Модератор] | {reason} | {date} МСК (UTC+3)")
                i += 1
                count_bans += 1
        except:
            continue  # если таблицы нет, пропускаем

    return count_bans, all_bans        

# --- Функция добавления/обновления бана ---
async def ban(user_id: int, moder: int, chat_id: int, reason: str):
    # Проверяем, есть ли уже бан
    sql.execute(f"SELECT user_id FROM bans_{chat_id} WHERE user_id = ?", (user_id,))
    fetch = sql.fetchone()

    # Текущее время в формате YYYY-MM-DD HH:MM:SS
    date_string = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    if fetch is None:
        # Добавляем нового забаненного пользователя
        sql.execute(
            f"INSERT INTO bans_{chat_id} (user_id, moder, reason, date) VALUES (?, ?, ?, ?)",
            (user_id, moder, reason, date_string)
        )
        database.commit()
    else:
        # Обновляем данные, если пользователь уже в бане
        sql.execute(
            f"UPDATE bans_{chat_id} SET moder = ?, reason = ?, date = ? WHERE user_id = ?",
            (moder, reason, date_string, user_id)
        )
        database.commit()
        
async def unban(user_id=int, chat_id=int):
    sql.execute(f"DELETE FROM bans_{chat_id} WHERE user_id = {user_id}")
    database.commit()

async def globalrole(user_id: int, level: int):
    """
    Выдаёт или обновляет глобальную роль пользователя в таблице global_managers.

    level:
        0 - удаление роли
        2 - заместитель руководителя
        4 - основной заместитель руководителя
        6 - специальный руководитель
        8 - владелец бота
        7 - разработчик бота
    """
    # Проверяем есть ли запись
    sql.execute("SELECT user_id FROM global_managers WHERE user_id = ?", (user_id,))
    fetch = sql.fetchone()

    if fetch is None:
        if level != 0:
            sql.execute("INSERT INTO global_managers (user_id, level) VALUES (?, ?)", (user_id, level))
    else:
        if level == 0:
            sql.execute("DELETE FROM global_managers WHERE user_id = ?", (user_id,))
        else:
            sql.execute("UPDATE global_managers SET level = ? WHERE user_id = ?", (level, user_id))

    database.commit()    

async def roleG(user_id=int, chat_id=int, role=int):
    sql.execute(f"SElECT user_id FROM permissions_{chat_id} WHERE user_id = {user_id}")
    fetch = sql.fetchone()
    if fetch == None:
        if role == 0: sql.execute(f"DELETE FROM permissions_{chat_id} WHERE user_id = {user_id}")
        else: sql.execute(f"INSERT INTO permissions_{chat_id} VALUES (?, ?)", (user_id, role))
    else:
        if role == 0: sql.execute(f"DELETE FROM permissions_{chat_id} WHERE user_id = {user_id}")
        else: sql.execute(f"UPDATE permissions_{chat_id} SET level = ? WHERE user_id = ?", (role, user_id))

    database.commit()

async def banlist(chat_id=int):
    sql.execute(f"SELECT * FROM bans_{chat_id}")
    fetch = sql.fetchall()
    banlist = []
    for i in fetch:
        banlist.append(f"[https://vk.com/id{i[0]}|Пользователь] | {i[2]} | [https://vk.com/id{i[1]}|Модератор] | {i[4]}")

    return banlist
    
async def messageslist(user_id=None, chat_id=None):
    if user_id is not None and chat_id is not None:
        sql.execute("SELECT * FROM messages_today WHERE user_id = ? AND chat_id = ?", (user_id, chat_id))
    elif user_id is not None:
        sql.execute("SELECT * FROM messages_today WHERE user_id = ?", (user_id,))
    elif chat_id is not None:
        sql.execute("SELECT * FROM messages_today WHERE chat_id = ?", (chat_id,))
    else:
        sql.execute("SELECT * FROM messages_today")
    
    fetch = sql.fetchall()
    messages = []
    for row in fetch:
        messages.append(f"None")

    return messages    

async def quiet(chat_id=int):
    sql.execute(f"SELECT silence FROM chats WHERE chat_id = {chat_id}")
    result = sql.fetchone()[0]
    if not await get_logic(result):
        sql.execute(f"UPDATE chats SET silence = 1 WHERE chat_id = {chat_id}")
        database.commit()
        return True
    else:
        sql.execute(f"UPDATE chats SET silence = 0 WHERE chat_id = {chat_id}")
        database.commit()
        return False

async def get_pull_chats(chat_id=int):
    sql.execute(f"SELECT owner_id, in_pull FROM chats WHERE chat_id = {chat_id}")
    fetch = sql.fetchone()
    if fetch == None: return False
    if not await get_logic(fetch[1]): return False
    sql.execute(f"SELECT chat_id FROM chats WHERE owner_id = ? AND in_pull = ?", (fetch[0], fetch[1]))
    result = []
    fetch2 = sql.fetchall()
    for i in fetch2:
        result.append(i[0])

    return result

async def get_pull_id(chat_id=int):
    sql.execute(f"SELECT in_pull FROM chats WHERE chat_id = {chat_id}")
    fetch = sql.fetchone()
    return fetch[0]

async def rnickall(chat_id=int):
    sql.execute(f"DELETE FROM nicks_{chat_id}")
    database.commit()    

async def banwords(slovo=str, delete=bool, chat_id=int):
    if delete:
        sql.execute(f"DELETE FROM banwords_{chat_id} WHERE banword = ?", (slovo, ))
        database.commit()
    else:
        sql.execute(f"SELECT * FROM banwords_{chat_id} WHERE banword = ?", (slovo, ))
        fetch = sql.fetchone()
        if fetch == None:
            sql.execute(f"INSERT INTO banwords_{chat_id} VALUES (?)", (slovo,))
            database.commit()

async def get_filter(chat_id=int):
    sql.execute(f"SELECT filter FROM chats WHERE chat_id = {chat_id}")
    fetch = sql.fetchone()
    return await get_logic(fetch[0])

async def set_filter(chat_id=int, value=int):
    sql.execute("UPDATE chats SET filter = ? WHERE chat_id = ?", (value, chat_id))
    database.commit()

async def get_antiflood(chat_id=int):
    sql.execute(f"SELECT antiflood FROM chats WHERE chat_id = {chat_id}")
    fetch = sql.fetchone()
    return await get_logic(fetch[0])

async def set_antiflood(chat_id=int, value=int):
    sql.execute("UPDATE chats SET antiflood = ? WHERE chat_id = ?", (value, chat_id))
    database.commit()

async def get_spam(user_id=int, chat_id=int):
    sql.execute(f"SELECT date_string FROM messages_{chat_id}  WHERE user_id = {user_id} ORDER BY date_string DESC LIMIT 3")
    fetch = sql.fetchall()
    list_messages = []
    for i in fetch:
        list_messages.append(datetime.fromisoformat(i[0]))
    try: list_messages = list_messages[:3]
    except: return False

    if list_messages[0] - list_messages[2] < timedelta(seconds=2): return True
    else: return False

async def set_welcome(chat_id=int, text=int):
    sql.execute(f"UPDATE chats SET welcome_text = ? WHERE chat_id = ?", (text, chat_id))
    database.commit()

DEFAULT_WELCOME_TEXT = (
    "%n, добро пожаловать в беседу!\n"
    "Не забудь прочитать закреплённое сообщение!"
)

async def get_welcome(chat_id=int):
    sql.execute("SELECT welcome_text FROM chats WHERE chat_id = ?", (chat_id, ))
    fetch = sql.fetchone()
    if fetch is None:
        return DEFAULT_WELCOME_TEXT

    welcome_text = fetch[0]
    if welcome_text is None:
        return DEFAULT_WELCOME_TEXT

    welcome_text = str(welcome_text).strip()
    if welcome_text.lower() == "off":
        return False
    if not welcome_text or welcome_text.lower() == "none":
        return DEFAULT_WELCOME_TEXT
    return welcome_text

async def invite_kick(chat_id=int, change=None):
    sql.execute("SELECT invite_kick FROM chats WHERE chat_id = ?", (chat_id, ))
    fetch = sql.fetchone()
    if not change == None:
        if await get_logic(fetch[0]):
            sql.execute("UPDATE chats SET invite_kick = 0 WHERE chat_id = ?", (chat_id, ))
            database.commit()
            return False
        else:
            sql.execute("UPDATE chats SET invite_kick = 1 WHERE chat_id = ?", (chat_id,))
            database.commit()
            return True
    else:
        return await get_logic(fetch[0])

async def leave_kick(chat_id=int, change=None):
    sql.execute("SELECT leave_kick FROM chats WHERE chat_id = ?", (chat_id,))
    fetch = sql.fetchone()
    if fetch == None: return False
    if change == None: return await get_logic(fetch[0])
    if await get_logic(fetch[0]):
        sql.execute("UPDATE chats SET leave_kick = 0 WHERE chat_id = ?", (chat_id,))
        database.commit()
        return False
    else:
        sql.execute("UPDATE chats SET leave_kick = 1 WHERE chat_id = ?", (chat_id,))
        database.commit()
        return True

async def get_server_chats(chat_id):
    """
    Определяет, к какому серверу принадлежит чат, и возвращает список всех chat_id из этого сервера.
    """
    sql.execute("SELECT owner_id, server_number, table_name FROM servers_list")
    servers = sql.fetchall()

    for owner_id, server_number, table_name in servers:
        try:
            sql.execute(f"SELECT chat_id FROM {table_name} WHERE chat_id = ?", (chat_id,))
            if sql.fetchone():
                sql.execute(f"SELECT chat_id FROM {table_name}")
                chats = sql.fetchall()
                return [c[0] for c in chats]
        except:
            continue
    return None    

async def get_current_server(chat_id):
    """
    Возвращает номер сервера, к которому привязан данный chat_id, или None, если не привязан.
    """
    sql.execute("SELECT owner_id, server_number, table_name FROM servers_list")
    servers = sql.fetchall()

    for owner_id, server_number, table_name in servers:
        try:
            sql.execute(f"SELECT chat_id FROM {table_name} WHERE chat_id = ?", (chat_id,))
            if sql.fetchone():
                return server_number  # возвращаем только номер сервера
        except Exception as e:
            print(f"[get_current_server] Ошибка при проверке таблицы {table_name}: {e}")
            continue
    return None    

async def message_stats(user_id=int, chat_id=int):
    try:
        sql.execute(f"SELECT date_string FROM messages_{chat_id} WHERE user_id = ?", (user_id, ))
        fetch_all = sql.fetchall()
        sql.execute(f"SELECT date_string FROM messages_{chat_id} WHERE user_id = ? ORDER BY date_string DESC LIMIT 1", (user_id,))
        fetch_last = sql.fetchone()
        last = fetch_last[0]
        return {
            'count': len(fetch_all),
            'last': last
        }
    except: return {
        'count': 0,
        'last': 0
    }


STATS_IMAGE_ROLES = {
    0: "Пользователь", 1: "Модератор", 2: "Старший модератор",
    3: "Администратор", 4: "Старший администратор",
    5: "Зам. спец администратора", 6: "Спец администратор",
    7: "Владелец беседы", 9: "Заместитель руководителя",
    11: "Основной зам. руководителя", 13: "Специальный руководитель",
    14: "Владелец бота", 15: "Разработчик бота",
}
STATS_IMAGE_ROLE_COLORS = {
    0: "#A0A7B0",                 # Пользователь — серый
    1: "#45D483", 2: "#45D483",  # Модерация — зелёный
    3: "#55C9F2", 4: "#55C9F2",  # Администрация — голубой
    5: "#F39A38", 6: "#F39A38",  # ЗСА / СА — оранжевый
    7: "#F5D547",                 # Владелец беседы — жёлтый
    9: "#F178B8", 11: "#F178B8", # ЗР / ОЗР — розовый
    13: "#AE7BFF",                # Специальный руководитель — фиолетовый
    14: "rgb",                    # Владелец бота — RGB-подсветка
    15: "rgb",                    # Разработчик — RGB-подсветка
}
STATS_FONT_DIRECTORY = os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets", "fonts")
STATS_FONT_PATH = os.path.join(STATS_FONT_DIRECTORY, "NotoSans.ttf")
STATS_FONT_URL = "https://raw.githubusercontent.com/google/fonts/main/ofl/notosans/NotoSans%5Bwdth%2Cwght%5D.ttf"
STATS_FONT_LICENSE_URL = "https://raw.githubusercontent.com/google/fonts/main/ofl/notosans/OFL.txt"
_STATS_FONT_DOWNLOAD_ATTEMPTED = False


def _ensure_stats_font_file():
    global _STATS_FONT_DOWNLOAD_ATTEMPTED
    if os.path.isfile(STATS_FONT_PATH) or _STATS_FONT_DOWNLOAD_ATTEMPTED:
        return
    _STATS_FONT_DOWNLOAD_ATTEMPTED = True
    try:
        os.makedirs(STATS_FONT_DIRECTORY, exist_ok=True)
        with urllib.request.urlopen(STATS_FONT_URL, timeout=20) as response:
            font_data = response.read()
        if len(font_data) < 100_000:
            raise ValueError("Скачанный файл шрифта слишком маленький")
        with open(STATS_FONT_PATH, "wb") as font_file:
            font_file.write(font_data)
        try:
            with urllib.request.urlopen(STATS_FONT_LICENSE_URL, timeout=10) as response:
                license_data = response.read()
            with open(os.path.join(STATS_FONT_DIRECTORY, "OFL.txt"), "wb") as license_file:
                license_file.write(license_data)
        except Exception as license_error:
            print(f"[statsimsg] Не удалось скачать лицензию шрифта: {license_error}")
        print(f"[statsimsg] Шрифт Noto Sans загружен: {STATS_FONT_PATH}")
    except Exception as error:
        print(f"[statsimsg] Не удалось загрузить Noto Sans: {error}")


def _stats_image_font(size, bold=False):
    bundled_font = STATS_FONT_PATH
    candidates = [bundled_font] + (
        ["C:/Windows/Fonts/arialbd.ttf", "C:/Windows/Fonts/Arial.ttf"] if bold
        else ["C:/Windows/Fonts/Arial.ttf", "C:/Windows/Fonts/arial.ttf"]
    ) + [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold
        else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf",
    ]
    for candidate in candidates:
        try:
            font = ImageFont.truetype(candidate, size)
            if bold and candidate == bundled_font and hasattr(font, "set_variation_by_name"):
                try:
                    font.set_variation_by_name("Bold")
                except OSError:
                    pass
            return font
        except OSError:
            continue
    raise RuntimeError(
        "Не найден шрифт с кириллицей. Проверьте, что assets/fonts/NotoSans.ttf доступен хосту."
    )


def _draw_rgb_rounded_border(draw, bounds, radius, colors, width):
    left, top, right, bottom = bounds
    points = [(left + radius, top), (right - radius, top)]
    arcs = (
        (right - radius, top + radius, -90, 0),
        (right - radius, bottom - radius, 0, 90),
        (left + radius, bottom - radius, 90, 180),
        (left + radius, top + radius, 180, 270),
    )
    for index, (cx, cy, start, end) in enumerate(arcs):
        points.extend(
            (cx + radius * math.cos(math.radians(angle)),
             cy + radius * math.sin(math.radians(angle)))
            for angle in range(start + 10, end + 1, 10)
        )
        if index == 0:
            points.append((right, bottom - radius))
        elif index == 1:
            points.append((left + radius, bottom))
        elif index == 2:
            points.append((left, top + radius))
        else:
            points.append((left + radius, top))
    segment_count = len(points) - 1
    for index, (start, end) in enumerate(zip(points, points[1:])):
        draw.line((start, end), fill=colors[int(index * len(colors) / segment_count)], width=width)


def _draw_glass_panel(image, bounds, radius, accent, rgb_colors=(), outline_width=2):
    """Draw a dark glass panel with a soft role-colored corner glow."""
    x0, y0, x1, y1 = bounds
    width, height = x1 - x0, y1 - y0
    mask = Image.new("L", (width, height), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, width - 1, height - 1), radius=radius, fill=255)

    overlay = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    overlay_draw = ImageDraw.Draw(overlay)
    overlay_draw.rounded_rectangle((0, 0, width - 1, height - 1), radius=radius, fill=(20, 21, 30, 210))
    glow = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    glow_draw = ImageDraw.Draw(glow)
    if rgb_colors:
        corner_colors = (rgb_colors[0], rgb_colors[2], rgb_colors[4], rgb_colors[6])
    else:
        corner_colors = (accent,) * 4
    corner_radius = max(25, min(width, height) // 2)
    corners = (
        (0, 0, corner_radius * 2, corner_radius * 2),
        (width - corner_radius * 2, 0, width, corner_radius * 2),
        (width - corner_radius * 2, height - corner_radius * 2, width, height),
        (0, height - corner_radius * 2, corner_radius * 2, height),
    )
    for color, corner in zip(corner_colors, corners):
        rgb = tuple(int(color[index:index + 2], 16) for index in (1, 3, 5))
        glow_draw.ellipse(corner, fill=(*rgb, 105))
    glow = glow.filter(ImageFilter.GaussianBlur(max(14, corner_radius // 2)))
    overlay = Image.alpha_composite(overlay, glow)
    overlay.putalpha(ImageChops.multiply(overlay.getchannel("A"), mask))
    image.alpha_composite(overlay, (x0, y0))

    draw = ImageDraw.Draw(image)
    if rgb_colors:
        _draw_rgb_rounded_border(draw, bounds, radius, rgb_colors, outline_width)
    else:
        draw.rounded_rectangle(bounds, radius=radius, outline=accent, width=outline_width)


def _make_stats_image(name, role, stats, avatar_bytes, accent, is_bot_team_member=False):
    if Image is None:
        raise RuntimeError("Для карточек статистики установите Pillow из requirements.txt")
    width, height = 1000, 1120
    image = Image.new("RGBA", (width, height), "#09090d")
    draw = ImageDraw.Draw(image)
    rgb_mode = accent == "rgb"
    if rgb_mode:
        rgb_colors = ("#ff3158", "#ff9d32", "#f6e94b", "#40e878", "#35c9ff", "#7855ff", "#ed45dd")
        glow = Image.new("RGBA", image.size, (0, 0, 0, 0))
        glow_draw = ImageDraw.Draw(glow)
        _draw_rgb_rounded_border(glow_draw, (18, 18, 982, 1102), 42, rgb_colors, 14)
        glow = glow.filter(ImageFilter.GaussianBlur(12))
        image = Image.alpha_composite(image, glow)
        draw = ImageDraw.Draw(image)
        _draw_rgb_rounded_border(draw, (18, 18, 982, 1102), 42, rgb_colors, 4)
        accent = "#ed45dd"
    else:
        rgb_colors = ()
    if not rgb_mode:
        image = image.convert("RGBA")
        draw = ImageDraw.Draw(image)
    accent_rgb = tuple(int(accent[index:index + 2], 16) for index in (1, 3, 5))
    dark_rgb = tuple(int(channel * 0.38) for channel in accent_rgb)
    accent_dark = "#%02x%02x%02x" % dark_rgb
    if not rgb_mode:
        draw.rounded_rectangle((18, 18, 982, 1102), radius=42, outline=accent, width=4)
    _draw_glass_panel(image, (36, 36, 964, 1084), 34, accent, rgb_colors, 2)
    draw = ImageDraw.Draw(image)
    title_font = _stats_image_font(31, True)
    name_font = _stats_image_font(47, True)
    label_font = _stats_image_font(21)
    value_font = _stats_image_font(34, True)
    small_font = _stats_image_font(18)

    # Фото владельца карточки в левом верхнем углу.
    try:
        avatar = Image.open(io.BytesIO(avatar_bytes)).convert("RGB")
        side = min(avatar.size)
        left, top = (avatar.width - side) // 2, (avatar.height - side) // 2
        avatar = avatar.crop((left, top, left + side, top + side)).resize((138, 138))
        mask = Image.new("L", (138, 138), 0)
        ImageDraw.Draw(mask).rounded_rectangle((0, 0, 137, 137), radius=28, fill=255)
        image.paste(avatar, (58, 56), mask)
    except Exception:
        draw.rounded_rectangle((58, 56, 196, 194), radius=28, fill="#251018", outline=accent, width=3)
        draw.text((91, 87), "VK", font=value_font, fill="#ffffff")
    draw.rounded_rectangle((58, 56, 196, 194), radius=28, outline=accent, width=3)

    role_font = _stats_image_font(32, True)
    role_box = draw.textbbox((0, 0), role, font=role_font)
    while role_box[2] - role_box[0] > 400 and role_font.size > 22:
        role_font = _stats_image_font(role_font.size - 1, True)
        role_box = draw.textbbox((0, 0), role, font=role_font)
    role_padding_x, role_padding_y = 25, 10
    role_box_width = (role_box[2] - role_box[0]) + role_padding_x * 2
    role_box_height = (role_box[3] - role_box[1]) + role_padding_y * 2
    role_box_left, role_box_top = 220, 137
    draw.rounded_rectangle(
        (role_box_left, role_box_top, role_box_left + role_box_width, role_box_top + role_box_height),
        radius=role_box_height // 2,
        outline=accent,
        width=3,
    )
    draw.text(
        (role_box_left + role_padding_x, role_box_top + role_padding_y - role_box[1]),
        role,
        font=role_font,
        fill=accent,
    )
    if is_bot_team_member:
        team_label = "Команда Бота"
        team_font = _stats_image_font(24, True)
        team_bbox = draw.textbbox((0, 0), team_label, font=team_font)
        team_padding_x, team_padding_y = 24, 16
        team_width = team_bbox[2] - team_bbox[0] + team_padding_x * 2
        team_height = team_bbox[3] - team_bbox[1] + team_padding_y * 2
        team_left, team_top = 944 - team_width, 68
        draw.rounded_rectangle(
            (team_left, team_top, 944, team_top + team_height),
            radius=team_height // 2,
            outline=accent,
            width=3,
        )
        draw.text(
            (team_left + team_padding_x, team_top + team_padding_y - team_bbox[1]),
            team_label,
            font=team_font,
            fill=accent,
        )
    nick_font = _stats_image_font(46, True)
    display_name = name
    nick_max_width = team_left - 245 if is_bot_team_member else 690
    while display_name and draw.textbbox((0, 0), display_name, font=nick_font)[2] > nick_max_width:
        if nick_font.size > 34:
            nick_font = _stats_image_font(nick_font.size - 1, True)
        else:
            display_name = display_name[:-2] + "…" if len(display_name) > 2 else display_name[:-1]
    draw.text((220, 88), display_name, font=nick_font, fill="#ffffff", anchor="lm")
    draw.line((58, 220, 942, 220), fill=accent_dark, width=3)
    if rgb_mode:
        for index, color in enumerate(rgb_colors):
            x0 = 58 + index * (884 // len(rgb_colors))
            x1 = 58 + (index + 1) * (884 // len(rgb_colors))
            draw.line((x0, 220, x1, 220), fill=color, width=3)
    heading = "СТАТИСТИКА ПОЛЬЗОВАТЕЛЯ"
    heading_width = draw.textbbox((0, 0), heading, font=title_font)[2]
    draw.text(((width - heading_width) // 2, 252), heading, font=title_font, fill="#ffffff")

    cards = [
        ("Всего сообщений", str(stats["messages"])),
        ("Блокировок", str(stats["bans"])),
        ("Общая блокировка в чатах", stats["gban"]),
        ("Общая блокировка бесед", stats["gban_players"]),
        ("Активные предупреждения", str(stats["warns"])),
        ("Блокировка чата", stats["mute"]),
    ]
    margin, gap, card_w, card_h = 60, 22, 429, 153
    for index, (label, value) in enumerate(cards):
        col, row = index % 2, index // 2
        x, y = margin + col * (card_w + gap), 330 + row * (card_h + 20)
        _draw_glass_panel(image, (x, y, x + card_w, y + card_h), 28, accent, rgb_colors, 2)
        draw = ImageDraw.Draw(image)
        draw.ellipse((x + 24, y + 31, x + 62, y + 69), outline=accent, width=4)
        draw.text((x + 80, y + 27), label, font=label_font, fill="#a6a2a8")
        draw.text((x + 80, y + 72), value[:24], font=value_font, fill="#ffffff")

    y = 868
    _draw_glass_panel(image, (60, y, 940, y + 152), 28, accent, rgb_colors, 2)
    draw = ImageDraw.Draw(image)
    draw.ellipse((88, y + 45, 128, y + 85), outline=accent, width=4)
    draw.text((151, y + 29), "Последнее сообщение", font=label_font, fill="#a6a2a8")
    draw.text((151, y + 75), str(stats["last"]), font=value_font, fill="#ffffff")
    draw.line((60, 1040, 940, 1040), fill=accent_dark, width=3)
    if rgb_mode:
        for index, color in enumerate(rgb_colors):
            x0 = 60 + index * (880 // len(rgb_colors))
            x1 = 60 + (index + 1) * (880 // len(rgb_colors))
            draw.line((x0, 1040, x1, 1040), fill=color, width=3)
    draw.text((60, 1057), "Создано ботом", font=small_font, fill="#817980")
    output = io.BytesIO()
    image.convert("RGB").save(output, format="PNG")
    return output.getvalue()


async def make_user_stats_image(user_id, chat_id):
    """Собирает данные статистики беседы и возвращает PNG карточки."""
    message_data = await message_stats(user_id, chat_id)
    role_id = await get_role(user_id, chat_id)
    warns = await get_warns(user_id, chat_id)
    sql.execute("SELECT 1 FROM gbanlist WHERE user_id = ?", (user_id,))
    gban = "Да" if sql.fetchone() else "Нет"
    sql.execute("SELECT 1 FROM globalban WHERE user_id = ?", (user_id,))
    gban_players = "Да" if sql.fetchone() else "Нет"
    sql.execute(f"SELECT 1 FROM mutes_{chat_id} WHERE user_id = ?", (user_id,))
    mute = "Да" if sql.fetchone() else "Нет"
    sql.execute("SELECT chat_id FROM chats")
    total_bans = 0
    for (other_chat_id,) in sql.fetchall():
        try:
            sql.execute(f"SELECT COUNT(*) FROM bans_{int(other_chat_id)} WHERE user_id = ?", (user_id,))
            total_bans += int(sql.fetchone()[0] or 0)
        except Exception:
            continue
    try:
        user_info = (await bot.api.users.get(
            user_ids=user_id,
            fields="photo_200_orig,photo_200,photo_100,photo_max_orig",
        ))[0]
        name = f"{user_info.first_name} {user_info.last_name}"
    except Exception as error:
        print(f"[statsimsg] Не удалось получить профиль VK для {user_id}: {error}")
        name, user_info = f"ID {user_id}", None
    avatar = b""
    avatar_url = None
    if user_info:
        for photo_field in ("photo_200_orig", "photo_max_orig", "photo_200", "photo_100"):
            avatar_url = getattr(user_info, photo_field, None)
            if avatar_url:
                break
    if avatar_url:
        try:
            avatar = await asyncio.to_thread(lambda: urllib.request.urlopen(avatar_url, timeout=10).read())
        except Exception as error:
            print(f"[statsimsg] Не удалось загрузить аватар VK для {user_id}: {error}")
    else:
        print(f"[statsimsg] VK не вернул ссылку на аватар для {user_id}")
    stats = {
        "messages": message_data["count"], "last": message_data["last"] or "Нет данных",
        "bans": total_bans, "gban": gban, "gban_players": gban_players,
        "warns": warns, "mute": mute,
    }
    await asyncio.to_thread(_ensure_stats_font_file)
    return _make_stats_image(
        name,
        STATS_IMAGE_ROLES.get(role_id, "Пользователь"),
        stats,
        avatar,
        STATS_IMAGE_ROLE_COLORS.get(role_id, STATS_IMAGE_ROLE_COLORS[0]),
        role_id in {9, 11, 13, 14, 15},
    )


async def upload_stats_image(image_path, peer_id):
    """Загружает PNG карточку в VK и возвращает строку attachment."""
    uploader = PhotoMessageUploader(bot.api, attachment_name="stats.png")
    return await uploader.upload(image_path, peer_id=peer_id)

async def set_pull(chat_id=int, value=int):
    sql.execute(f"UPDATE chats SET in_pull = ? WHERE chat_id = ?", (value, chat_id))
    database.commit()

async def get_all_peerids():
    sql.execute("SELECT peer_id FROM chats")
    fetch = sql.fetchall()
    peer_ids = []
    for i in fetch:
        peer_ids.append(i[0])

    return peer_ids

async def add_punishment(chat_id=int, user_id=int):
    cd = str(datetime.now()).split('.')
    date_string = cd[0]
    sql.execute(f"INSERT INTO punishments_{chat_id} VALUES (?, ?)", (user_id, date_string))
    database.commit()

async def get_sliv(user_id=int, chat_id=int):
    sql.execute(f"SELECT date FROM punishments_{chat_id}  WHERE user_id = {user_id} ORDER BY date DESC LIMIT 3")
    fetch = sql.fetchall()
    list_messages = []
    for i in fetch:
        list_messages.append(datetime.fromisoformat(i[0]))
    try: list_messages = list_messages[:3]
    except: return False

    if list_messages[0] - list_messages[2] < timedelta(seconds=6): return True
    else: return False

async def get_ServerChat(chat_id: int):
    try:
        # Получаем id сервера, к которому привязан chat_id
        sql.execute("SELECT server FROM server_links WHERE chat_id = ?", (chat_id,))
        result = sql.fetchone()
        if not result:
            return None

        server_id = result[0]

        # Получаем все chat_id, привязанные к этому серверу
        sql.execute("SELECT chat_id FROM server_links WHERE server = ?", (server_id,))
        chats = [row[0] for row in sql.fetchall()]

        return {
            "server": server_id,
            "chats": chats
        }
    except Exception as e:
        print(f"[SERVER] Ошибка при получении сервера: {e}")
        return None     

def load_json_file(path):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except:
        return {}   

async def staff_zov(chat_id=int):
    sql.execute(f"SElECT user_id FROM permissions_{chat_id}")
    fetch = sql.fetchall()
    staff_zov_str = []
    for i in fetch:
        staff_zov_str.append(f"@id{i[0]} (⚜️)")

    return ' '.join(staff_zov_str)

async def delete_message(group_id=int, peer_id=int, cmid=int):
    try: await bot.api.messages.delete(group_id=group_id, peer_id=peer_id, delete_for_all=True, cmids=cmid)
    except: pass


async def ask_zov_image_choice(message, mode: str, reason: str, target_type: str = ""):
    sql.execute(
        "SELECT command_cmid, prompt_cmid FROM zov_image_sessions WHERE user_id = ? AND peer_id = ?",
        (message.from_id, message.peer_id),
    )
    for previous_command_cmid, previous_prompt_cmid in sql.fetchall():
        await delete_message(message.group_id, message.peer_id, previous_command_cmid)
        if previous_prompt_cmid:
            await delete_message(message.group_id, message.peer_id, previous_prompt_cmid)
    sql.execute(
        "DELETE FROM zov_image_sessions WHERE user_id = ? AND peer_id = ?",
        (message.from_id, message.peer_id),
    )
    sql.execute(
        "INSERT INTO zov_image_sessions "
        "(user_id, peer_id, chat_id, mode, target_type, reason, command_cmid, status, created_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, 'choose', ?)",
        (
            message.from_id, message.peer_id, message.chat_id, mode, target_type,
            reason, message.conversation_message_id, int(time.time()),
        ),
    )
    session_id = sql.lastrowid
    database.commit()
    keyboard = (
        Keyboard(inline=True)
        .add(
            Callback("Да", {"command": "zov_image_yes", "session": session_id, "chatId": message.chat_id}),
            color=KeyboardButtonColor.POSITIVE,
        )
        .add(
            Callback("Нет", {"command": "zov_image_no", "session": session_id, "chatId": message.chat_id}),
            color=KeyboardButtonColor.NEGATIVE,
        )
    )
    await message.reply("Желаете добавить картинку к сообщению?", keyboard=keyboard)


async def deliver_zov_announcement(
    mode: str,
    origin_peer_id: int,
    chat_id: int,
    caller_id: int,
    reason: str,
    target_type: str = "",
    photo_attachment: str = "",
):
    if mode in {"zov", "ozov"}:
        peer_ids = [origin_peer_id]
    elif mode == "say":
        peer_ids = [int(target_type)]
    elif mode == "news":
        peer_ids = await get_all_peerids()
    elif mode == "gzov":
        if target_type == "all":
            sql.execute("SELECT peer_id FROM chats")
        elif target_type == "def":
            sql.execute(
                "SELECT peer_id FROM chats WHERE COALESCE(NULLIF(type, ''), 'def') = ?",
                (target_type,),
            )
        else:
            sql.execute("SELECT peer_id FROM chats WHERE type = ?", (target_type,))
        peer_ids = [int(row[0]) for row in sql.fetchall()]
    elif mode == "szov":
        server_chats = await get_server_chats(chat_id)
        peer_ids = [2000000000 + int(chat_id_item) for chat_id_item in (server_chats or [])]
    else:
        raise ValueError(f"Неизвестный тип вызова: {mode}")

    sent_count = 0
    failed_count = 0
    for target_peer_id in peer_ids:
        try:
            if mode in {"say", "news"}:
                send_params = {
                    "peer_id": target_peer_id,
                    "message": reason,
                    "disable_mentions": 1,
                    "random_id": 0,
                }
                if photo_attachment:
                    send_params["attachment"] = photo_attachment
                await bot.api.messages.send(**send_params)
                sent_count += 1
                continue

            members = await bot.api.messages.get_conversation_members(
                peer_id=target_peer_id,
                fields=["online_info", "online"],
            )
            members_data = json.loads(members.json())
            recipients = []
            for profile in members_data.get("profiles", []):
                profile_id = int(profile["id"])
                if profile_id == caller_id:
                    continue
                if mode == "ozov" and int(profile.get("online", 0)) != 1:
                    continue
                icon = "♦️" if mode == "ozov" else "🖤"
                recipients.append(f"@id{profile_id} ({icon})")

            if mode == "gzov":
                prefix = f"Вы были вызваны [https://vk.ru/id{caller_id}|администратором бота]\n\n"
            elif mode == "szov":
                prefix = f"🔔 Вы были вызваны @id{caller_id} (администратором) беседы\n\n"
            else:
                prefix = f"Вы были вызваны @id{caller_id} (администратором беседы)\n\n"
            suffix = f"\n\n❗ Причина вызова: {reason}"
            max_mentions_length = max(500, 3900 - len(prefix) - len(suffix))
            mention_chunks = []
            current_chunk = ""
            for mention in recipients:
                if current_chunk and len(current_chunk) + len(mention) + 1 > max_mentions_length:
                    mention_chunks.append(current_chunk)
                    current_chunk = ""
                current_chunk = f"{current_chunk} {mention}".strip()
            if current_chunk or not mention_chunks:
                mention_chunks.append(current_chunk)

            for chunk_index, mention_chunk in enumerate(mention_chunks):
                send_params = {
                    "peer_id": target_peer_id,
                    "message": f"{prefix}{mention_chunk}{suffix}",
                    "disable_mentions": 0,
                    "random_id": 0,
                }
                if photo_attachment and chunk_index == 0:
                    send_params["attachment"] = photo_attachment
                await bot.api.messages.send(**send_params)
            sent_count += 1
        except Exception as error:
            failed_count += 1
            print(f"[zov] Не удалось отправить вызов в беседу {target_peer_id}: {error}")

    log_modes = {
        "zov": "вызвал(-а) всех пользователей в беседе",
        "ozov": "вызвал(-а) пользователей онлайн в беседе",
        "gzov": f"вызвал(-а) пользователей в беседах типа {target_type}",
        "szov": "вызвал(-а) пользователей во всех беседах сервера",
        "say": f"отправил(-а) сообщение в чат {target_type}",
        "news": "отправил(-а) новость во все зарегистрированные беседы",
    }
    await chats_log(
        user_id=caller_id,
        target_id=None,
        role=None,
        log=f"{log_modes[mode]}. Причина: {reason}",
    )
    return sent_count, failed_count


def get_photo_attachment_string(message: Message) -> str:
    for attachment in message.attachments or []:
        if getattr(attachment.type, "value", attachment.type) != "photo":
            continue
        photo = getattr(attachment, "photo", None)
        if not photo:
            continue
        owner_id = getattr(photo, "owner_id", None)
        photo_id = getattr(photo, "id", None)
        if owner_id is None or photo_id is None:
            continue
        access_key = getattr(photo, "access_key", None)
        return f"photo{owner_id}_{photo_id}{'_' + access_key if access_key else ''}"
    return ""


async def consume_zov_photo(message: Message) -> bool:
    sql.execute(
        "SELECT session_id, chat_id, mode, target_type, reason, command_cmid, prompt_cmid, created_at "
        "FROM zov_image_sessions WHERE user_id = ? AND peer_id = ? AND status = 'photo' "
        "ORDER BY session_id DESC LIMIT 1",
        (message.from_id, message.peer_id),
    )
    session = sql.fetchone()
    if not session:
        return False
    session_id, chat_id, mode, target_type, reason, command_cmid, prompt_cmid, created_at = session
    if int(time.time()) - int(created_at) > 900:
        sql.execute("DELETE FROM zov_image_sessions WHERE session_id = ?", (session_id,))
        database.commit()
        return False
    photo_attachment = get_photo_attachment_string(message)
    if not photo_attachment:
        return False

    try:
        await deliver_zov_announcement(
            mode, message.peer_id, int(chat_id), message.from_id,
            reason, target_type or "", photo_attachment,
        )
    finally:
        await delete_message(message.group_id, message.peer_id, command_cmid)
        if prompt_cmid:
            await delete_message(message.group_id, message.peer_id, prompt_cmid)
        await delete_message(message.group_id, message.peer_id, message.conversation_message_id)
        sql.execute("DELETE FROM zov_image_sessions WHERE session_id = ?", (session_id,))
        database.commit()
    return True

def clear_table_daily():
    try:
        sql.execute("DELETE FROM messages_today")
        database.commit()
        print(f"Таблица messages_today очищена в {datetime.now()}")
    except Exception as e:
        print(f"Ошибка при очистке таблицы: {e}")

async def check_and_clear_midnight():
    msk_tz = pytz.timezone('Europe/Moscow')
    last_cleared = None
    
    while True:
        now = datetime.now(msk_tz)
        
        if now.hour == 0 and now.minute == 0 and last_cleared != now.date():
            clear_table_daily()
            last_cleared = now.date()
        
        await asyncio.sleep(1)

# Получить текущее состояние антислива (0 — выкл, 1 — вкл)
async def get_antisliv(chat_id):
    sql.execute("SELECT mode FROM antisliv WHERE chat_id = ?", (chat_id,))
    data = sql.fetchone()
    return data[0] if data else 0

# Установить новое состояние антислива
async def antisliv_mode(chat_id, mode):
    sql.execute("INSERT OR REPLACE INTO antisliv (chat_id, mode) VALUES (?, ?)", (chat_id, mode))
    database.commit()

async def set_onwer(user=int, chat=int):
    sql.execute("UPDATE chats SET owner_id = ? WHERE chat_id = ?", (user, chat))
    database.commit()

async def equals_roles(user_id_sender: int, user_id_two: int, chat_id: int, message):
    # Владельцы бота имеют высший приоритет и могут взаимодействовать
    # с пользователями любого уровня, включая равный своему.
    if user_id_sender in OWNER_IDS:
        return 2

    sender_role = await get_role(user_id_sender, chat_id)
    target_role = await get_role(user_id_two, chat_id)

    # Проверка: если пользователь пытается применить команду на участника с более высоким рангом
    if sender_role < 7 and sender_role < target_role:
        await roleG(user_id_sender, chat_id, 0)
        await message.reply(
            f"❗️ Уровень прав [https://vk.com/id{user_id_sender}|пользователя] был снят "
            f"из-за попытки использования команды на участника с более высоким рангом!"
        )
        return 0

    # Если всё нормально — возвращаем стандартные значения
    if sender_role > target_role:
        return 2
    elif sender_role == target_role:
        return 1
    else:
        return 0       
  
chat_types = {
    "def": "общие беседы",
    "ext": "расширенная беседа",
    "pl": "беседа игроков",
    "hel": "беседа хелперов",
    "ld": "беседа лидеров",
    "adm": "беседа администраторов",
    "mod": "беседа модераторов",
    "tex": "беседа техов",
    "med": "беседа медиа-партнёров",
    "ruk": "беседа руководства",
    "users": "беседа пользователей"
}

GBAN_CHAT_TYPES = frozenset({"hel", "ld", "adm", "mod", "tex", "med", "ruk"})


def is_gban_chat_type(chat_id: int) -> bool:
    sql.execute("SELECT type FROM chats WHERE chat_id = ?", (chat_id,))
    row = sql.fetchone()
    return bool(row and row[0] in GBAN_CHAT_TYPES)


@bot.on.private_message()
async def on_private_message(message: Message):
    await message.reply(p_message)
    return True

@bot.on.chat_message(rules.ChatActionRule("chat_kick_user"))
async def user_leave(message: Message) -> None:
    actor_id = message.from_id
    user_id = message.action.member_id
    chat_id = message.chat_id
    if not await check_chat(chat_id): return True

    # VK sends chat_kick_user when a member is removed. If this removal is
    # connected to a registered ban, show the ban author and its reason.
    ban_info = await checkban(user_id, chat_id)
    if ban_info:
        moderator_id = int(ban_info.get("moder") or actor_id)
        try:
            moderator_name = await get_user_name(moderator_id, chat_id)
        except Exception:
            moderator_name = "Модератор"
        reason = ban_info.get("reason") or "Причина не указана"
        await message.answer(
            f"[https://vk.com/id{user_id}|{await get_user_name(user_id, chat_id)}] исключён(-а) из беседы после блокировки.\n"
            f"Заблокировал(-а): [https://vk.com/id{moderator_id}|{moderator_name}]\n"
            f"Причина: {reason}",
            disable_mentions=1,
        )
        return True

    if actor_id != user_id:
        try:
            actor_label = (
                f"[https://vk.com/id{actor_id}|{await get_user_name(actor_id, chat_id)}]"
                if actor_id > 0 else "администратор беседы"
            )
        except Exception:
            actor_label = "администратор беседы"
        await message.answer(
            f"[https://vk.com/id{user_id}|{await get_user_name(user_id, chat_id)}] исключён(-а) из беседы.\n"
            f"Исключил(-а): {actor_label}",
            disable_mentions=1,
        )
        return True

    if await leave_kick(chat_id):
        try: await bot.api.messages.remove_chat_user(chat_id, user_id)
        except: pass
        await message.answer(f"[https://vk.com/id{user_id}|{await get_user_name(user_id, chat_id)}], вышел(-ла) из беседы", disable_mentions=1)
    else:
        keyboard = (
            Keyboard(inline=True)
            .add(Callback("Исключить", {"command": "kick", "user": user_id, "chatId": chat_id}), color=KeyboardButtonColor.NEGATIVE)
        )
        await message.answer(f"[https://vk.com/id{user_id}|{await get_user_name(user_id, chat_id)}], вышел(-ла) из беседы", disable_mentions=1, keyboard=keyboard)

@bot.on.chat_message(rules.ChatActionRule("chat_invite_user"))
async def user_joined(message: Message) -> None:
    invited_user = message.action.member_id
    user_id = message.from_id
    chat_id = message.chat_id    
        
    async def _safe_first_name(uid: int) -> str:
        try:
            resp = await bot.api.users.get(uid)
            if resp and len(resp) > 0:
                return resp[0].first_name
        except Exception:
            pass
        return str(uid)

    try:
        # Бот добавлен
        if invited_user == -groupid:
            await message.answer(
                "Бот добавлен в беседу, выдайте мне администратора, а затем введите /start для активации беседы!\n\n"
                "Также с помощью /type Вы можете выбрать тип беседы!"
            )
            return True
        
        # ==== 🔹 Проверка защиты от сторонних сообществ ====
        sql.execute("SELECT * FROM protection WHERE chat_id = ? AND mode = 1", (chat_id,))
        prot = sql.fetchone()
        if prot:
            if invited_user < 0:  # сообщество
                try:
                    await bot.api.messages.remove_chat_user(chat_id, invited_user)
                except:
                    pass
                await message.answer(
                    f"[https://vk.com/id{user_id}|{await get_user_name(user_id, chat_id)}] добавил сообщество, это запрещено в настройках данного чата!\n\n"
                    f"Выключить можно: «/защита»",
                    disable_mentions=1
                )
                return True

        # ==== 🔹 Проверка глобального бана ====
        sql.execute("SELECT * FROM gbanlist WHERE user_id = ?", (invited_user,))
        globalban = sql.fetchone()
        if globalban:
            try:
                await bot.api.messages.remove_chat_user(chat_id, invited_user)
            except:
                pass

            first = await _safe_first_name(invited_user)
            await message.answer(
                f"[https://vk.com/id{invited_user}|{await get_user_name(invited_user, chat_id)}] имеет глобальную блокировку!\n\n"
                f"[https://vk.com/id{globalban[1]}|Модератор] | {globalban[2]} | {globalban[3]}",
                disable_mentions=1
            )
            return True
            
        # ==== 🔹 Проверка глобального бана ====
        globalban = None
        if is_gban_chat_type(chat_id):
            sql.execute("SELECT * FROM globalban WHERE user_id = ?", (invited_user,))
            globalban = sql.fetchone()
        if globalban:
            try:
                await bot.api.messages.remove_chat_user(chat_id, invited_user)
            except:
                pass

            first = await _safe_first_name(invited_user)
            await message.answer(
                f"[https://vk.com/id{invited_user}|{await get_user_name(invited_user, chat_id)}], имеет общую блокировку во всех беседах!\n\n"
                f"[https://vk.com/id{globalban[1]}|Модератор] | {globalban[2]} | {globalban[3]}",
                disable_mentions=1
            )
            return True            

        # ==== Пользователь вошёл сам ====
        if user_id == invited_user:
            checkban_str = await checkban(invited_user, chat_id)
            if checkban_str:
                try:
                    await bot.api.messages.remove_chat_user(chat_id, invited_user)
                except:
                    pass

                first = await _safe_first_name(invited_user)
                keyboard = (
                    Keyboard(inline=True)
                    .add(
                        Callback(
                            "Снять бан",
                            {"command": "unban", "user": invited_user, "chatId": chat_id}
                        ),
                        color=KeyboardButtonColor.POSITIVE
                    )
                )
                await message.answer(
                    f"[https://vk.com/id{invited_user}|{await get_user_name(invited_user, chat_id)}] заблокирован(-а) в этой беседе!\n\n"
                    f"Информация о блокировке:\n[https://vk.com/id{checkban_str['moder']}|Модератор] | {checkban_str['reason']} | {checkban_str['date']}",
                    disable_mentions=1,
                    keyboard=keyboard
                )
                return True

            welcome = await get_welcome(chat_id)
            if welcome:
                first = await _safe_first_name(invited_user)
                inviter_first = await _safe_first_name(user_id)
                welcome = welcome.replace('%u', f'[https://vk.com/id{invited_user}|{await get_user_name(invited_user, chat_id)}]')
                welcome = welcome.replace('%n', f'[https://vk.com/id{invited_user}|{await get_user_name(invited_user, chat_id)}]')
                welcome = welcome.replace('%i', f'[https://vk.com/id{user_id}|{await get_user_name(user_id, chat_id)}]')
                welcome = welcome.replace('%p', f'[https://vk.com/id{user_id}|{await get_user_name(user_id, chat_id)}]')
                await message.answer(welcome)
                return True

        # ==== Кто-то пригласил другого пользователя ====
        if await get_role(user_id, chat_id) < 1 and await invite_kick(chat_id):
            try:
                await bot.api.messages.remove_chat_user(chat_id, invited_user)
            except:
                pass
            return True

        checkban_str = await checkban(invited_user, chat_id)
        if checkban_str:
            try:
                await bot.api.messages.remove_chat_user(chat_id, invited_user)
            except:
                pass

            first = await _safe_first_name(invited_user)
            keyboard = (
                Keyboard(inline=True)
                .add(
                    Callback(
                        "Снять бан",
                        {"command": "unban", "user": invited_user, "chatId": chat_id}
                    ),
                    color=KeyboardButtonColor.POSITIVE
                )
            )
            await message.answer(
                f"[https://vk.com/id{invited_user}|{await get_user_name(invited_user, chat_id)}] заблокирован(-а) в этой беседе!\n\n"
                f"Информация о блокировке:\n[https://vk.com/id{checkban_str['moder']}|Модератор] | {checkban_str['reason']} | {checkban_str['date']}",
                disable_mentions=1,
                keyboard=keyboard
            )
            return True

        welcome = await get_welcome(chat_id)
        if welcome:
            first = await _safe_first_name(invited_user)
            inviter_first = await _safe_first_name(user_id)
            welcome = welcome.replace('%u', f'[https://vk.com/id{invited_user}|{await get_user_name(invited_user, chat_id)}]')
            welcome = welcome.replace('%n', f'[https://vk.com/id{invited_user}|{await get_user_name(invited_user, chat_id)}]')
            welcome = welcome.replace('%i', f'[https://vk.com/id{user_id}|{await get_user_name(user_id, chat_id)}]')
            welcome = welcome.replace('%p', f'[https://vk.com/id{user_id}|{await get_user_name(user_id, chat_id)}]')
            await message.answer(welcome)
            return True

    except Exception as e:
        print(f"[user_joined] Ошибка: {e}")
        return True        

async def build_stats_callback_view(target_user: int, viewer_id: int, chat_id: int):
    target_user = int(target_user)
    role = await get_role(target_user, chat_id)
    warns = await get_warns(target_user, chat_id)

    if await is_nick(target_user, chat_id):
        nick = await get_user_name(target_user, chat_id)
    else:
        nick = "Нет"

    messages = await message_stats(target_user, chat_id)

    sql.execute("SELECT 1 FROM gbanlist WHERE user_id = ?", (target_user,))
    gbanpl_status = "Да" if sql.fetchone() else "Нет"
    sql.execute("SELECT 1 FROM globalban WHERE user_id = ?", (target_user,))
    gban_status = "Да" if sql.fetchone() else "Нет"

    sql.execute(f"SELECT 1 FROM mutes_{chat_id} WHERE user_id = ?", (target_user,))
    mute_status = "Да" if sql.fetchone() else "Нет"

    bans_count = 0
    sql.execute("SELECT chat_id FROM chats")
    for (checked_chat_id,) in sql.fetchall():
        try:
            sql.execute(
                f"SELECT COUNT(*) FROM bans_{checked_chat_id} WHERE user_id = ?",
                (target_user,)
            )
            bans_count += sql.fetchone()[0]
        except sqlite3.OperationalError:
            continue

    roles = {
        0: "Пользователь",
        1: "Модератор",
        2: "Старший модератор",
        3: "Администратор",
        4: "Старший администратор",
        5: "Зам. спец администратора",
        6: "Спец администратор",
        7: "Владелец беседы",
        9: "Заместитель руководителя",
        11: "Основной зам. руководителя",
        13: "Специальный руководитель",
        14: "Владелец бота",
        15: "Разработчик бота",
    }

    text = (
        f"Информация о [https://vk.com/id{target_user}|{await get_user_name(target_user, chat_id)}]:\n"
        f"Роль: {roles.get(role, 'Пользователь')}\n"
        f"Блокировок: {bans_count}\n"
        f"Общая блокировка в чатах: {gban_status}\n"
        f"Общая блокировка в беседах игроков: {gbanpl_status}\n"
        f"Активные предупреждения: {warns}\n"
        f"Блокировка чата: {mute_status}\n"
        f"Ник: {nick}\n"
        f"Всего сообщений: {messages['count']}\n"
        f"Последнее сообщение: {messages['last']}"
    )

    return text, await stats_view_keyboard(target_user, viewer_id, chat_id, image_mode=False)


async def stats_view_keyboard(target_user: int, viewer_id: int, chat_id: int, image_mode: bool):
    keyboard = Keyboard(inline=True)
    if await get_role(viewer_id, chat_id) >= 1:
        keyboard.add(
            Callback("Все предупреждения", {
                "command": "activeWarns", "user": target_user,
                "viewer": viewer_id, "chatId": chat_id,
            }),
            color=KeyboardButtonColor.PRIMARY,
        ).add(
            Callback("Информация о блокировках", {
                "command": "getban", "user": target_user,
                "viewer": viewer_id, "chatId": chat_id,
            }),
            color=KeyboardButtonColor.PRIMARY,
        )
        keyboard.row()
    keyboard.add(
        Callback(
            "Поменять статистику на текст" if image_mode else "Поменять статистику на картинку",
            {
                "command": "stats_text" if image_mode else "stats_image",
                "user": target_user,
                "viewer": viewer_id,
                "chatId": chat_id,
            },
        ),
        color=KeyboardButtonColor.PRIMARY,
    )
    return keyboard


def stats_back_keyboard(target_user: int, viewer_id: int, chat_id: int):
    return (
        Keyboard(inline=True)
        .add(
            Callback(
                "Назад",
                {
                    "command": "stats",
                    "user": int(target_user),
                    "viewer": viewer_id,
                    "chatId": chat_id
                }
            ),
            color=KeyboardButtonColor.NEGATIVE
        )
    )


HELP_USER_TEXT = """Список команд Пользователя:
/info -- офицальные ресурсы проекта
/правила — правила чата установленные владельцем беседы
/правилабота — правила использования бота
/infobot — официальные ресурсы бота
/stats -- информация о пользователе
/statsimsg -- статистика пользователя картинкой
/getid -- узнать оригинальный ID пользователя в ВК
/q -- выход из текущей беседы"""

HELP_ROLE_TEXTS = {
    "moder": """Список команд Модератора:
/setnick — сменить ник у пользователя
/removenick — очистить ник у пользователя
/getnick — проверить ник пользователя
/getacc — узнать пользователя по нику
/nlist — просмотреть ники пользователей
/nonick — пользователи без ников
/kick — исключить пользователя из беседы
/warn — выдать предупреждение пользователю
/unwarn — снять предупреждение пользователю
/getwarn — информация о активных предупреждениях пользователя
/warnhistory — информация о всех предупреждениях пользователя
/warnlist — список пользователей с варном
/staff — пользователи с ролями
/mute — замьютить пользователя
/unmute — размьютить пользователя
/alt — узнать альтернативные команды
/getmute -- информация о мьюте пользователя
/mutelist -- список пользователей с мьютом
/clear -- очистить сообщения
/getban -- информация о банах пользователя
/delete -- удалить сообщение пользователя
/chatid -- узнать оригинальный айди чата в боте""",
    "senmoder": """Список команд Старшего модератора:
/ban — заблокировать пользователя в беседе
/unban -- разблокировать пользователя в беседе
/addmoder -- выдать пользователю модератора
/removerole -- забрать роль у пользователя
/zov -- упомянуть всех пользователей
/online -- упомянуть пользователей онлайн
/onlinelist — посмотреть пользователей в онлайн
/banlist -- посмотреть заблокированных
/inactivelist -- список неактивных пользователей""",
    "admin": """Список команд Администратора:
/quiet -- Включить выключить режим тишины
/skick -- исключить пользователя с бесед сетки
/sban -- заблокировать пользователя в сетке бесед
/sunban — разбанить пользователя в сетке бесед
/addsenmoder — выдать права старшего модератора
/rnickall -- очистить все ники в беседе
/sremovenick -- очистить ник у пользователя в сетке бесед
/szov -- вызов участников бесед сетки
/srole -- выдать права в сетке бесед""",
    "senadmin": """Список команд Старшего администратора:
/addadmin -- выдать права администратора
/serverinfo -- информация о сервере
/filter -- фильтр запрещенных слов
/sremoverole -- забрать роль у пользователя в сетке бесед
/ssetnick -- установить ник в сетке бесед
/bug -- отправить баг-трекер разработчику бота""",
    "zsa": """Список команд Зам. спец. администратора:
/addsenadmin -- выдать права старшего администратора
/sync -- синхронизация с базой данных
/pin -- закрепить сообщение
/unpin -- открепить сообщение
/deleteall -- удалить последние 200 сообщений пользователя
/gsinfo -- информация о глобальной привязке
/gsrnick -- очистить ник у пользователя в беседах привязки
/gssnick -- поставить ник пользователю в беседах привязки
/gskick -- исключить пользователя с бесед привязки
/gsban -- заблокировать пользователя в беседах привязки
/gsunban -- разбанить пользователя в беседах привязки""",
    "sa": """Список команд Спец. администратора:
/addzsa -- выдать права зам. спец. администратора
/server -- привязать беседу к серверу
/settings -- показать настройки беседы
/clearwarn -- снять варны всем пользователям
/title -- изменить название беседы
/antisliv -- включить систему антислива в беседе""",
    "owner": """Список команд Владельца беседы:
/addsa -- выдать права спец. администратора
/antiflood -- режим защиты от спама
/welcometext -- текст приветствия
/invite -- система добавления пользователей только модераторами
/leave -- система исключения пользователей при выходе
/editowner -- передать права владельца беседы
/masskick -- исключить участников без ролей
/защита -- защита от сторонних сообществ
/settingsmute -- включить выдачу варнов за написание сообщений в мьюте
/setinfo -- установить информацию о официальных ресурсах проекта в «/info»
/setrules -- установить правила беседы в «/rules»
/type – изменить тип беседы
/gsync -- поставить глобальную синхронизацию бесед
/gunsync – отключить глобальную синхронизацию бесед
/amnesty -- амнистия наказаний в чате
/settingsphoto -- запретить отправку фото в беседу""",
}

ALT_USER_TEXT = """Альтернативные команды пользователей:
/start — старт, активировать
/help — помощь, хелп, команды, commands
/stats — стата, статистика, stata, statistic
/statsimsg — статаимсг, statsimage, статакартинка
/getid — id, ид, гетид, получитьид, giveid
/rules — правила, правилачата
/rulesbot — правилабота
/info — инфо, информация
/infobot — инфобот, информациябота
/q — выйти"""

ALT_ROLE_TEXTS = {
    "moder": """Альтернативные команды модератора:
/setnick — snick, nick, addnick, ник, сетник, аддник
/removenick — removenick, clearnick, cnick, рник, удалитьник, снятьник
/getnick — gnick, гник, гетник
/getacc — acc, гетакк, аккаунт, account
/nlist — ники, всеники, nlist, nickslist, nicklist, nicks
/nonick — nonicks, nonicklist, nolist, nnlist, безников, ноникс
/kick — кик, исключить
/warn — пред, варн, pred, предупреждение
/unwarn — унварн, анварн, снятьпред, минуспред
/getwarn — gwarn, getwarns, гетварн, гварн
/warnhistory — historywarns, whistory, историяварнов, историяпредов
/warnlist — warns, wlist, варны, варнлист
/staff — стафф
/statsimsg — статаимсг, statsimage, статакартинка
/mute — мьют, мьюте, addmute
/unmute — снятьмьют, анмьют, унмьют
/getmute — gmute, гмьют, гетмьют, чекмьют
/mutelist — mutes, мьюты, мьютлист
/clear — чистка, очистить, очистка
/getban — чекбан, гетбан, checkban
/delete — удалить
/chatid — чатайди, айдичата""",
    "senmoder": """Альтернативные команды старшего модератора:
/ban — бан, блокировка
/unban — унбан, снятьбан
/addmoder — moder
/removerole — rrole, снятьроль
/zov — зов, вызов
/online — ozov, озов
/onlinelist — olist, олист
/banlist — bans, банлист, баны
/inactive — ilist, inactive""",
    "admin": """Альтернативные команды администратора:
/quiet — silence, тишина
/skick — скик, снят
/sban — сбан
/sunban — сунбан, санбан
/addsenmoder — senmoder
/rnickall — allrnick, arnick, mrnick
/sremovenick — srnick
/szov — serverzov, сзов
/srole — prole, pullrole""",
    "senadmin": """Альтернативные команды старшего администратора:
/addadmin — admin
/serverinfo — серверинфо
/filter — none
/sremoverole — srrole
/ssetnick — ssnick, сник
/bug — баг""",
    "zsa": """Альтернативные команды заместителя специального администратора:
/addsenadmin — senadm, addsenadm, senadmin
/sync — синхронизация, сунс, синхронка
/pin — закрепить, пин
/unpin — унпин
/deleteall — удалитьвсе
/gsinfo — none
/gsrnick — none
/gssnick — none
/gskick — none
/gsban — none
/gsunban — none""",
    "sa": """Альтернативные команды специального администратора:
/addzsa — zsa, зса
/server — сервер
/settings — настройки
/clearwarn — очиститьварны
/title — none
/antisliv — антислив""",
    "owner": """Альтернативные команды владельца беседы:
/addsa — sa, са, spec, specadm
/antiflood — af
/welcometext — welcome, wtext
/invite — none
/leave — none
/server — сервер
/editowner — owner
/защита — protection
/settingsmute — настройкимьюта
/setinfo — установитьинфо
/setrules — установитьправила
/type — тип
/gsync — привязка
/gunsync — удалитьпривязку
/masskick — mkick
/amnesty — амнистия
/settingsphoto — настройкифото""",
}


HELP_SECTION_LEVELS = {
    "moder": 1,
    "senmoder": 2,
    "admin": 3,
    "senadmin": 4,
    "zsa": 5,
    "sa": 6,
    "owner": 7,
}


def help_menu_keyboard(
    viewer_id: int,
    chat_id: int,
    role_level: int,
    visited_sections=None
):
    visited_sections = list(visited_sections or [])
    visited_set = set(visited_sections)
    keyboard = Keyboard(inline=True)
    # Любая глобальная роль получает доступ ко всем разделам локальных ролей.
    maximum_section_level = 7 if role_level >= 9 else role_level
    buttons = [
        ("Модер", "moder"),
        ("Смодер", "senmoder"),
        ("Админ", "admin"),
        ("Садмин", "senadmin"),
        ("ЗСА", "zsa"),
        ("СА", "sa"),
        ("Владелец", "owner"),
    ]
    visible_buttons = [
        (label, section)
        for label, section in buttons
        if HELP_SECTION_LEVELS[section] <= maximum_section_level
    ]
    if not visible_buttons:
        return None
    for index, (label, section) in enumerate(visible_buttons):
        if index and index % 2 == 0:
            keyboard.row()
        keyboard.add(
            Callback(
                label,
                {
                    "command": "help_role",
                    "section": section,
                    "visited": visited_sections,
                    "viewer": viewer_id,
                    "chatId": chat_id
                }
            ),
            color=(
                KeyboardButtonColor.POSITIVE
                if section in visited_set
                else KeyboardButtonColor.SECONDARY
            )
        )
    return keyboard


def help_back_keyboard(viewer_id: int, chat_id: int, visited_sections):
    return (
        Keyboard(inline=True)
        .add(
            Callback(
                "Назад",
                {
                    "command": "help_home",
                    "visited": list(visited_sections),
                    "viewer": viewer_id,
                    "chatId": chat_id
                }
            ),
            color=KeyboardButtonColor.NEGATIVE
        )
    )


def alt_menu_keyboard(viewer_id: int, chat_id: int, role_level: int, visited_sections=None):
    visited_sections = list(visited_sections or [])
    visited_set = set(visited_sections)
    maximum_section_level = 7 if role_level >= 9 else role_level
    buttons = [
        ("Модер", "moder"), ("Смодер", "senmoder"),
        ("Админ", "admin"), ("Садмин", "senadmin"),
        ("ЗСА", "zsa"), ("СА", "sa"), ("Владелец", "owner"),
    ]
    visible_buttons = [
        (label, section) for label, section in buttons
        if HELP_SECTION_LEVELS[section] <= maximum_section_level
    ]
    if not visible_buttons:
        return None
    keyboard = Keyboard(inline=True)
    for index, (label, section) in enumerate(visible_buttons):
        if index and index % 2 == 0:
            keyboard.row()
        keyboard.add(
            Callback(label, {
                "command": "alt_role", "section": section,
                "visited": visited_sections, "viewer": viewer_id, "chatId": chat_id,
            }),
            color=KeyboardButtonColor.POSITIVE if section in visited_set else KeyboardButtonColor.SECONDARY,
        )
    return keyboard


def alt_back_keyboard(viewer_id: int, chat_id: int, visited_sections):
    return (
        Keyboard(inline=True)
        .add(
            Callback("Назад", {
                "command": "alt_home", "visited": list(visited_sections),
                "viewer": viewer_id, "chatId": chat_id,
            }),
            color=KeyboardButtonColor.NEGATIVE,
        )
    )


GHELP_HOME_TEXT = """Выберете роль, для которой хотите посмотреть команды"""

GHELP_SECTION_LEVELS = {
    "deputy": 9,
    "main_deputy": 11,
    "special": 13,
    "top": 14,
    "developer": 15,
}

GHELP_SECTION_TEXTS = {
    "deputy": """Список команд Заместителя руководителя:
/gbanpl -- заблокировать пользователя во всех зарегистрированных беседах
/gunbanpl -- снять глобальную блокировку во всех беседах
/gbanpllist -- список пользователей с глобальной блокировкой во всех беседах
/gban -- заблокировать пользователя во всех беседах
/gunban -- снять глобальную блокировку во всех беседах
/логи -- логи модераторских действий
/gbanlist -- список пользователей в глобальной блокировке
/blacklist -- список пользователей в черном списке бота""",
    "main_deputy": """Список команд Основного заместителя руководителя:
/addzamdirector – выдать права заместителя руководителя
/setowner – установить владельца беседы
/gstaff – пользователи с глобальными ролями
/grrole -- забрать роль (глобальную)""",
    "special": """Список команд Специального руководителя:
/infoid -- группы по айди владельца
/banid -- забанить группу в боте по чат айди
/unbanid -- разбанить группу в боте по чат айди
/say -- сообщение от имени бота
/addoszamdirector – выдать права основного заместителя руководителя
/clearchat -- очистить все данные из определенного чата
/listchats -- список чатов
/gzov [тип] [текст] -- отправить зов в беседы выбранного типа
/banwords -- просмотр списка запрещённых слов
/addbanwords -- добавить запрещённое слово
/removebanwords -- удалить запрещённое слово
/addblack -- добавить пользователя в черный список бота
/unblack -- вынести пользователя из черного списка бота
/infochat -- информация о беседе по айди
/zunban -- снять все баны пользователю
/clearbans -- удалить все блокировки в определенном чате
/setinfobot -- установить информацию о боте
/setrulesbot -- установить правила бота
/news -- отправить новость во все зарегистрированные беседы""",
    "top": """Список команд Владельца бота:
/arrole -- снять все роли в боте
/админчат -- установить/удалить админ чат
/adddirector -- выдать права специального руководителя
/addwhitelist -- выдать вайт-лист
/delwhitelist -- удалить из вайт-листа
/whitelist -- посмотреть вайт-лист""",
    "developer": """Список команд Разработчика бота:
/addownerbot -- выдать роль владельца бота
/adddev -- выдать права разработчика бота
/onwhitelist -- включить активацию бота по вайт-листу
/offwhitelist -- разрешить активацию бота всем""",
}


def ghelp_menu_keyboard(viewer_id: int, chat_id: int, role_level: int, visited_sections=None):
    visited_sections = list(visited_sections or [])
    visited_set = set(visited_sections)
    buttons = [
        ("Зам. рук.", "deputy"),
        ("Осн. зам.", "main_deputy"),
        ("Спец. рук.", "special"),
        ("Владелец бота", "top"),
        ("Разработчик", "developer"),
    ]
    visible_buttons = [
        (label, section)
        for label, section in buttons
        if GHELP_SECTION_LEVELS[section] <= role_level
    ]
    keyboard = Keyboard(inline=True)
    for index, (label, section) in enumerate(visible_buttons):
        if index and index % 2 == 0:
            keyboard.row()
        keyboard.add(
            Callback(
                label,
                {
                    "command": "ghelp_role",
                    "section": section,
                    "visited": visited_sections,
                    "viewer": viewer_id,
                    "chatId": chat_id,
                }
            ),
            color=(
                KeyboardButtonColor.POSITIVE
                if section in visited_set
                else KeyboardButtonColor.SECONDARY
            )
        )
    return keyboard


def ghelp_back_keyboard(viewer_id: int, chat_id: int, visited_sections):
    return (
        Keyboard(inline=True)
        .add(
            Callback(
                "Назад",
                {
                    "command": "ghelp_home",
                    "visited": list(visited_sections),
                    "viewer": viewer_id,
                    "chatId": chat_id,
                }
            ),
            color=KeyboardButtonColor.NEGATIVE
        )
    )


@bot.on.raw_event(GroupEventType.MESSAGE_EVENT, dataclass=GroupTypes.MessageEvent)
async def handlers(message: GroupTypes.MessageEvent):
    payload = message.object.payload or {}
    command = str(payload.get("command", "")).lower()
    user_id = message.object.user_id
    chat_id = payload.get("chatId")

    sql.execute("SELECT 1 FROM blacklist WHERE user_id = ?", (user_id,))
    if sql.fetchone():
        await bot.api.messages.send(
            peer_id=message.object.peer_id,
            random_id=0,
            message="Вы находитесь в черном списке бота! Я не буду с вами работать!",
            disable_mentions=1,
        )
        return True

    if command in {"zov_image_yes", "zov_image_no"}:
        session_id = payload.get("session")
        sql.execute(
            "SELECT user_id, peer_id, chat_id, mode, target_type, reason, command_cmid, status "
            "FROM zov_image_sessions WHERE session_id = ?",
            (session_id,),
        )
        session = sql.fetchone()
        if not session:
            await bot.api.messages.send_message_event_answer(
                event_id=message.object.event_id,
                peer_id=message.object.peer_id,
                user_id=user_id,
                event_data=json.dumps({"type": "show_snackbar", "text": "Этот выбор уже устарел."}),
            )
            return True
        owner_id, peer_id, zov_chat_id, mode, target_type, reason, command_cmid, status = session
        if int(owner_id) != user_id or int(peer_id) != message.object.peer_id or status != "choose":
            await bot.api.messages.send_message_event_answer(
                event_id=message.object.event_id,
                peer_id=message.object.peer_id,
                user_id=user_id,
                event_data=json.dumps({"type": "show_snackbar", "text": "Это действие доступно только автору вызова."}),
            )
            return True

        prompt_cmid = message.object.conversation_message_id
        if command == "zov_image_yes":
            sql.execute(
                "UPDATE zov_image_sessions SET status = 'photo', prompt_cmid = ?, created_at = ? "
                "WHERE session_id = ?",
                (prompt_cmid, int(time.time()), session_id),
            )
            database.commit()
            await bot.api.messages.edit(
                peer_id=message.object.peer_id,
                conversation_message_id=prompt_cmid,
                message="Отправьте фото одним сообщением — добавлю его к сообщению.",
                keyboard=None,
            )
            await delete_message(groupid, peer_id, command_cmid)
            snackbar_text = "Жду фотографию для сообщения."
        else:
            await deliver_zov_announcement(
                mode, int(peer_id), int(zov_chat_id), user_id,
                reason, target_type or "",
            )
            await delete_message(groupid, peer_id, command_cmid)
            await delete_message(groupid, peer_id, prompt_cmid)
            sql.execute("DELETE FROM zov_image_sessions WHERE session_id = ?", (session_id,))
            database.commit()
            snackbar_text = "Вызов отправлен." if mode in {"zov", "ozov", "gzov", "szov"} else "Сообщение отправлено."

        await bot.api.messages.send_message_event_answer(
            event_id=message.object.event_id,
            peer_id=message.object.peer_id,
            user_id=user_id,
            event_data=json.dumps({"type": "show_snackbar", "text": snackbar_text}),
        )
        return True

    # Защита кнопок: управлять экраном статистики может только открывший его пользователь.
    if command in {"stats", "stats_image", "stats_text", "activewarns", "warnhistory", "getban"}:
        stats_viewer = payload.get("viewer")
        if stats_viewer is not None and int(stats_viewer) != user_id:
            await bot.api.messages.send_message_event_answer(
                event_id=message.object.event_id,
                peer_id=message.object.peer_id,
                user_id=message.object.user_id,
                event_data=json.dumps({
                    "type": "show_snackbar",
                    "text": "Команда доступна её владельцу"
                })
            )
            return True

    if command in {"help_role", "help_home"}:
        help_owner = int(payload.get("viewer", 0))
        if user_id != help_owner:
            await bot.api.messages.send_message_event_answer(
                event_id=message.object.event_id,
                peer_id=message.object.peer_id,
                user_id=message.object.user_id,
                event_data=json.dumps({
                    "type": "show_snackbar",
                    "text": "Команда доступна её владельцу"
                })
            )
            return True

        if command == "help_home":
            help_text = HELP_USER_TEXT
            help_role = await get_role(help_owner, chat_id)
            keyboard = help_menu_keyboard(
                help_owner,
                chat_id,
                help_role,
                visited_sections=payload.get("visited", [])
            )
        else:
            selected_section = payload.get("section")
            help_role = await get_role(help_owner, chat_id)
            maximum_section_level = 7 if help_role >= 9 else help_role
            if (
                selected_section not in HELP_SECTION_LEVELS
                or HELP_SECTION_LEVELS[selected_section] > maximum_section_level
            ):
                await bot.api.messages.send_message_event_answer(
                    event_id=message.object.event_id,
                    peer_id=message.object.peer_id,
                    user_id=message.object.user_id,
                    event_data=json.dumps({
                        "type": "show_snackbar",
                        "text": "Недостаточно прав!"
                    })
                )
                return True
            help_text = HELP_ROLE_TEXTS.get(selected_section)
            if not help_text:
                return True
            visited_sections = list(payload.get("visited", []))
            if selected_section not in visited_sections:
                visited_sections.append(selected_section)
            keyboard = help_back_keyboard(help_owner, chat_id, visited_sections)

        await bot.api.messages.edit(
            peer_id=message.object.peer_id,
            conversation_message_id=message.object.conversation_message_id,
            message=help_text,
            keyboard=keyboard
        )
        return True

    if command in {"alt_role", "alt_home"}:
        alt_owner = int(payload.get("viewer", 0))
        if user_id != alt_owner:
            await bot.api.messages.send_message_event_answer(
                event_id=message.object.event_id,
                peer_id=message.object.peer_id,
                user_id=user_id,
                event_data=json.dumps({"type": "show_snackbar", "text": "Команда доступна её владельцу"}),
            )
            return True
        alt_role = await get_role(alt_owner, chat_id)
        if command == "alt_home":
            alt_text = ALT_USER_TEXT
            keyboard = alt_menu_keyboard(
                alt_owner, chat_id, alt_role, visited_sections=payload.get("visited", [])
            )
        else:
            section = payload.get("section")
            maximum_section_level = 7 if alt_role >= 9 else alt_role
            if section not in HELP_SECTION_LEVELS or HELP_SECTION_LEVELS[section] > maximum_section_level:
                await bot.api.messages.send_message_event_answer(
                    event_id=message.object.event_id,
                    peer_id=message.object.peer_id,
                    user_id=user_id,
                    event_data=json.dumps({"type": "show_snackbar", "text": "Недостаточно прав!"}),
                )
                return True
            alt_text = ALT_ROLE_TEXTS.get(section)
            if not alt_text:
                return True
            visited = list(payload.get("visited", []))
            if section not in visited:
                visited.append(section)
            keyboard = alt_back_keyboard(alt_owner, chat_id, visited)
        await bot.api.messages.edit(
            peer_id=message.object.peer_id,
            conversation_message_id=message.object.conversation_message_id,
            message=alt_text,
            keyboard=keyboard,
        )
        return True

    if command in {"ghelp_role", "ghelp_home"}:
        help_owner = int(payload.get("viewer", 0))
        if user_id != help_owner:
            await bot.api.messages.send_message_event_answer(
                event_id=message.object.event_id,
                peer_id=message.object.peer_id,
                user_id=message.object.user_id,
                event_data=json.dumps({
                    "type": "show_snackbar",
                    "text": "Команда доступна её владельцу"
                })
            )
            return True

        sql.execute("SELECT value FROM bot_settings WHERE key = ?", ("admin_chat_id",))
        admin_chat_row = sql.fetchone()
        if not admin_chat_row or int(admin_chat_row[0]) != int(chat_id):
            await bot.api.messages.send_message_event_answer(
                event_id=message.object.event_id,
                peer_id=message.object.peer_id,
                user_id=message.object.user_id,
                event_data=json.dumps({
                    "type": "show_snackbar",
                    "text": "Кнопки доступны только в админ-чате"
                })
            )
            return True

        help_role = await get_role(help_owner, chat_id)
        if help_role < 9:
            await bot.api.messages.send_message_event_answer(
                event_id=message.object.event_id,
                peer_id=message.object.peer_id,
                user_id=message.object.user_id,
                event_data=json.dumps({
                    "type": "show_snackbar",
                    "text": "Недостаточно прав!"
                })
            )
            return True

        visited_sections = list(payload.get("visited", []))
        if command == "ghelp_home":
            help_text = GHELP_HOME_TEXT
            keyboard = ghelp_menu_keyboard(
                help_owner, chat_id, help_role, visited_sections
            )
        else:
            selected_section = payload.get("section")
            if (
                selected_section not in GHELP_SECTION_LEVELS
                or GHELP_SECTION_LEVELS[selected_section] > help_role
            ):
                await bot.api.messages.send_message_event_answer(
                    event_id=message.object.event_id,
                    peer_id=message.object.peer_id,
                    user_id=message.object.user_id,
                    event_data=json.dumps({
                        "type": "show_snackbar",
                        "text": "Недостаточно прав!"
                    })
                )
                return True
            if selected_section not in visited_sections:
                visited_sections.append(selected_section)
            help_text = GHELP_SECTION_TEXTS[selected_section]
            keyboard = ghelp_back_keyboard(help_owner, chat_id, visited_sections)

        await bot.api.messages.edit(
            peer_id=message.object.peer_id,
            conversation_message_id=message.object.conversation_message_id,
            message=help_text,
            keyboard=keyboard
        )
        return True

    # Лог для каждой кнопки
    log_cmd = payload.get("log") or "нет лога"
    print(f"{user_id} использовал кнопку {command}. ВК выдало: {log_cmd}")
    if command == "nicksminus":
        if await get_role(user_id, chat_id) < 1:
            await bot.api.messages.send_message_event_answer(
                event_id=message.object.event_id,
                peer_id=message.object.peer_id,
                user_id=message.object.user_id,
                event_data=json.dumps({"type": "show_snackbar", "text": "Недостаточно прав!"})
            )
            return True
        page = payload.get("page")
        if page < 2:
            await bot.api.messages.send_message_event_answer(
                event_id=message.object.event_id,
                peer_id=message.object.peer_id,
                user_id=message.object.user_id,
                event_data=json.dumps({"type": "show_snackbar", "text": "Это первая страница!"})
            )
            return True

        keyboard = (
            Keyboard(inline=True)
            .add(Callback("⏪", {"command": "nicksMinus", "page": page - 1, "chatId": chat_id}),
                 color=KeyboardButtonColor.NEGATIVE)
            .add(Callback("Без ников", {"command": "nonicks", "chatId": chat_id}), color=KeyboardButtonColor.PRIMARY)
            .add(Callback("⏩", {"command": "nicksPlus", "page": page - 1, "chatId": chat_id}),
                 color=KeyboardButtonColor.POSITIVE)
        )
        await delete_message(message.group_id, message.object.peer_id, message.object.conversation_message_id)
        nicks_str = '\n'.join(await nlist(chat_id, page-1))
        await bot.api.messages.send(peer_id=2000000000 + chat_id, message=f"Пользователи с ником [{page-1} страница]:\n{nicks_str}\n\nПользователи без ников: «/nonick»", disable_mentions=1, random_id=0, keyboard=keyboard)

    if command == "nicksplus":
        if await get_role(user_id, chat_id) < 1:
            await bot.api.messages.send_message_event_answer(
                event_id=message.object.event_id,
                peer_id=message.object.peer_id,
                user_id=message.object.user_id,
                event_data=json.dumps({"type": "show_snackbar", "text": "Недостаточно прав!"})
            )
            return True

        page = payload.get("page")

        nicks = await nlist(chat_id, page + 1)
        if len(nicks) < 1:
            await bot.api.messages.send_message_event_answer(
                event_id=message.object.event_id,
                peer_id=message.object.peer_id,
                user_id=message.object.user_id,
                event_data=json.dumps({"type": "show_snackbar", "text": "Это последняя страница!"})
            )
            return True

        keyboard = (
            Keyboard(inline=True)
            .add(Callback("⏪", {"command": "nicksMinus", "page": page+1, "chatId": chat_id}),
                 color=KeyboardButtonColor.NEGATIVE)
            .add(Callback("Без ников", {"command": "nonicks", "chatId": chat_id}), color=KeyboardButtonColor.PRIMARY)
            .add(Callback("⏩", {"command": "nicksPlus", "page": page+1, "chatId": chat_id}),
                 color=KeyboardButtonColor.POSITIVE)
        )
        await delete_message(message.group_id, message.object.peer_id, message.object.conversation_message_id)
        nicks_str = '\n'.join(nicks)
        await bot.api.messages.send(peer_id=2000000000 + chat_id,message=f"Пользователи с ником [{page + 1} страница]:\n{nicks_str}\n\nПользователи без ников: «/nonick»",disable_mentions=1, random_id=0, keyboard=keyboard)

    if command == "chatsminus":
        if await get_role(user_id, chat_id) < 13:
            await bot.api.messages.send_message_event_answer(
                event_id=message.object.event_id,
                peer_id=message.object.peer_id,
                user_id=message.object.user_id,
                event_data=json.dumps({"type": "show_snackbar", "text": "Недостаточно прав!"})
            )
            return True

        page = payload.get("page")
        if page < 2:
            await bot.api.messages.send_message_event_answer(
                event_id=message.object.event_id,
                peer_id=message.object.peer_id,
                user_id=message.object.user_id,
                event_data=json.dumps({"type": "show_snackbar", "text": "Это первая страница!"})
            )
            return True

        sql.execute("SELECT chat_id, owner_id FROM chats ORDER BY chat_id ASC")
        all_rows = sql.fetchall()
        total = len(all_rows)
        per_page = 5
        max_page = (total + per_page - 1) // per_page

        async def get_chats_page(page: int):
            start = (page - 1) * per_page
            end = start + per_page
            selected = all_rows[start:end]
            formatted = []
            for idx, (chat_id_row, owner_id) in enumerate(selected, start=start + 1):
                rel_id = 2000000000 + chat_id_row
                try:
                    resp = await bot.api.messages.get_conversations_by_id(peer_ids=rel_id)
                    if resp.items:
                        chat_title = resp.items[0].chat_settings.title or "Без названия"
                    else:
                        chat_title = "Без названия"
                except:
                    chat_title = "Ошибка получения названия"

                try:
                    link_resp = await bot.api.messages.get_invite_link(peer_id=rel_id, reset=0)
                    chat_link = link_resp.link
                except:
                    chat_link = "Ошибка"

                try:
                    owner_info = await bot.api.users.get(user_ids=owner_id)
                    owner_name = f"{owner_info[0].first_name} {owner_info[0].last_name}"
                except:
                    owner_name = "Не удалось получить имя"

                formatted.append(
                    f"{idx}) {chat_id_row} | {chat_title} | [https://vk.com/id{owner_id}|{owner_name}] | [{chat_link}|Ссылка на чат]"
                )
            return formatted

        new_page = page - 1
        chats = await get_chats_page(new_page)
        chats_text = "\n".join(chats)
        if not chats_text:
            chats_text = "Беседы отсутствуют!"

        keyboard = (
            Keyboard(inline=True)
            .add(Callback("⏪", {"command": "chatsMinus", "page": new_page}), color=KeyboardButtonColor.NEGATIVE)
            .add(Callback("⏩", {"command": "chatsPlus", "page": new_page}), color=KeyboardButtonColor.POSITIVE)
        )

        await delete_message(message.group_id, message.object.peer_id, message.object.conversation_message_id)
        await bot.api.messages.send(
            peer_id=message.object.peer_id,
            message=f"Список зарегистрированных чатов [{new_page} страница]:\n\n{chats_text}",
            disable_mentions=1, random_id=0, keyboard=keyboard
        )
        return True


    if command == "chatsplus":
        if await get_role(user_id, chat_id) < 13:
            await bot.api.messages.send_message_event_answer(
                event_id=message.object.event_id,
                peer_id=message.object.peer_id,
                user_id=message.object.user_id,
                event_data=json.dumps({"type": "show_snackbar", "text": "Недостаточно прав!"})
            )
            return True

        page = payload.get("page")

        sql.execute("SELECT chat_id, owner_id FROM chats ORDER BY chat_id ASC")
        all_rows = sql.fetchall()
        total = len(all_rows)
        per_page = 5
        max_page = (total + per_page - 1) // per_page

        async def get_chats_page(page: int):
            start = (page - 1) * per_page
            end = start + per_page
            selected = all_rows[start:end]
            formatted = []
            for idx, (chat_id_row, owner_id) in enumerate(selected, start=start + 1):
                rel_id = 2000000000 + chat_id_row
                try:
                    resp = await bot.api.messages.get_conversations_by_id(peer_ids=rel_id)
                    if resp.items:
                        chat_title = resp.items[0].chat_settings.title or "Без названия"
                    else:
                        chat_title = "Без названия"
                except:
                    chat_title = "Ошибка получения названия"

                try:
                    link_resp = await bot.api.messages.get_invite_link(peer_id=rel_id, reset=0)
                    chat_link = link_resp.link
                except:
                    chat_link = "Ошибка"

                try:
                    owner_info = await bot.api.users.get(user_ids=owner_id)
                    owner_name = f"{owner_info[0].first_name} {owner_info[0].last_name}"
                except:
                    owner_name = "Не удалось получить имя"

                formatted.append(
                    f"{idx}) {chat_id_row} | {chat_title} | [https://vk.com/id{owner_id}|{owner_name}] | [{chat_link}|Ссылка на чат]"
                )
            return formatted

        new_page = page + 1
        chats = await get_chats_page(new_page)
        if len(chats) < 1:
            await bot.api.messages.send_message_event_answer(
                event_id=message.object.event_id,
                peer_id=message.object.peer_id,
                user_id=message.object.user_id,
                event_data=json.dumps({"type": "show_snackbar", "text": "Это последняя страница!"})
            )
            return True

        chats_text = "\n".join(chats)
        keyboard = (
            Keyboard(inline=True)
            .add(Callback("⏪", {"command": "chatsMinus", "page": new_page}), color=KeyboardButtonColor.NEGATIVE)
            .add(Callback("⏩", {"command": "chatsPlus", "page": new_page}), color=KeyboardButtonColor.POSITIVE)
        )

        await delete_message(message.group_id, message.object.peer_id, message.object.conversation_message_id)
        await bot.api.messages.send(
            peer_id=message.object.peer_id,
            message=f"Список зарегистрированных чатов [{new_page} страница]:\n\n{chats_text}",
            disable_mentions=1, random_id=0, keyboard=keyboard
        )
        return True
        
    if command == "nonicks":
        if await get_role(user_id, chat_id) < 1:
            await bot.api.messages.send_message_event_answer(
                event_id=message.object.event_id,
                peer_id=message.object.peer_id,
                user_id=message.object.user_id,
                event_data=json.dumps({"type": "show_snackbar", "text": "Недостаточно прав!"})
            )
            return True

        nonicks = await nonick(chat_id, 1)
        nonick_list = '\n'.join(nonicks)
        if nonick_list == "": nonick_list = "Пользователи без ников отсутствуют!"

        keyboard = (
            Keyboard(inline=True)
            .add(Callback("⏪", {"command": "nonickMinus", "page": 1, "chatId": chat_id}),
                 color=KeyboardButtonColor.NEGATIVE)
            .add(Callback("С никами", {"command": "nicks", "chatId": chat_id}), color=KeyboardButtonColor.PRIMARY)
            .add(Callback("⏩", {"command": "nonickPlus", "page": 1, "chatId": chat_id}),
                 color=KeyboardButtonColor.POSITIVE)
        )

        await delete_message(message.group_id, message.object.peer_id, message.object.conversation_message_id)
        await bot.api.messages.send(peer_id=2000000000+chat_id, message=f"Пользователи без ников [1]:\n{nonick_list}\n\nПользователи с никами: «/nlist»", disable_mentions=1, random_id=0 ,keyboard=keyboard)

    if command == "nicks":
        if await get_role(user_id, chat_id) < 1:
            await bot.api.messages.send_message_event_answer(
                event_id=message.object.event_id,
                peer_id=message.object.peer_id,
                user_id=message.object.user_id,
                event_data=json.dumps({"type": "show_snackbar", "text": "Недостаточно прав!"})
            )
            return True

        nicks = await nlist(chat_id, 1)
        nick_list = '\n'.join(nicks)
        if nick_list == "": nick_list = "Ники отсутствуют!"

        keyboard = (
            Keyboard(inline=True)
            .add(Callback("⏪", {"command": "nicksMinus", "page": 1, "chatId": chat_id}),
                 color=KeyboardButtonColor.NEGATIVE)
            .add(Callback("Без ников", {"command": "nonicks", "chatId": chat_id}), color=KeyboardButtonColor.PRIMARY)
            .add(Callback("⏩", {"command": "nicksPlus", "page": 1, "chatId": chat_id}),
                 color=KeyboardButtonColor.POSITIVE)
        )

        await delete_message(message.group_id, message.object.peer_id, message.object.conversation_message_id)
        await bot.api.messages.send(peer_id=2000000000+chat_id, message=f"Пользователи с ником [1 страница]:\n{nick_list}\n\nПользователи без ников: «/nonick»",
                            disable_mentions=1, keyboard=keyboard, random_id=0)

    if command == "nonickminus":
        if await get_role(user_id, chat_id) < 1:
            await bot.api.messages.send_message_event_answer(
                event_id=message.object.event_id,
                peer_id=message.object.peer_id,
                user_id=message.object.user_id,
                event_data=json.dumps({"type": "show_snackbar", "text": "Недостаточно прав!"})
            )
            return True

        page = payload.get("page")
        if page < 2:
            await bot.api.messages.send_message_event_answer(
                event_id=message.object.event_id,
                peer_id=message.object.peer_id,
                user_id=message.object.user_id,
                event_data=json.dumps({"type": "show_snackbar", "text": "Это первая страница!"})
            )
            return True

        nonicks = await nonick(chat_id, 1)
        nonick_list = '\n'.join(nonicks)
        if nonick_list == "": nonick_list = "Пользователи без ников отсутствуют!"

        keyboard = (
            Keyboard(inline=True)
            .add(Callback("⏪", {"command": "nonickMinus", "page": page+1, "chatId": chat_id}),
                 color=KeyboardButtonColor.NEGATIVE)
            .add(Callback("С никами", {"command": "nicks", "chatId": chat_id}), color=KeyboardButtonColor.PRIMARY)
            .add(Callback("⏩", {"command": "nonickPlus", "page": page+1, "chatId": chat_id}),
                 color=KeyboardButtonColor.POSITIVE)
        )

        await delete_message(message.group_id, message.object.peer_id, message.object.conversation_message_id)
        await bot.api.messages.send(peer_id=2000000000 + chat_id, message=f"Пользователи без ников [{page-1}]:\n{nonick_list}\n\nПользователи с никами: «/nlist»", disable_mentions=1, random_id=0, keyboard=keyboard)

    if command == "nonickplus":
        if await get_role(user_id, chat_id) < 1:
            await bot.api.messages.send_message_event_answer(
                event_id=message.object.event_id,
                peer_id=message.object.peer_id,
                user_id=message.object.user_id,
                event_data=json.dumps({"type": "show_snackbar", "text": "Недостаточно прав!"})
            )
            return True
        page = payload.get("page")
        nonicks = await nonick(chat_id, page+1)
        if len(nonicks) < 1:
            await bot.api.messages.send_message_event_answer(
                event_id=message.object.event_id,
                peer_id=message.object.peer_id,
                user_id=message.object.user_id,
                event_data=json.dumps({"type": "show_snackbar", "text": "Это последняя страница!"})
            )
            return True

        nonicks_str = '\n'.join(nonicks)
        await delete_message(message.group_id, message.object.peer_id, message.object.conversation_message_id)
        await bot.api.messages.send(peer_id=2000000000 + chat_id,
                                    message=f"Пользователи без ников [{page + 1}]:\n{nonicks_str}\n\nПользователи с никами: «/nlist»",
                                    disable_mentions=1, random_id=0, keyboard=keyboard)

    if command == "clear":
        if await get_role(user_id, chat_id) < 1:
            await bot.api.messages.send_message_event_answer(
                event_id=message.object.event_id,
                peer_id=message.object.peer_id,
                user_id=message.object.user_id,
                event_data=json.dumps({"type": "show_snackbar", "text": "Недостаточно прав!"})
            )
            return True

        user = payload.get("user")
        await clear(user, chat_id, message.group_id, 2000000000+chat_id)
        x = await bot.api.messages.get_by_conversation_message_id(peer_id=2000000000+chat_id, conversation_message_ids=message.object.conversation_message_id, group_id=message.group_id)
        x = json.loads(x.json())['items'][0]['text']
        await bot.api.messages.edit(peer_id=2000000000 + chat_id, message=x, conversation_message_id=message.object.conversation_message_id, keyboard=None)
        await bot.api.messages.send(peer_id=2000000000 + chat_id, message=f"[https://vk.com/id{user_id}|{await get_user_name(user_id, chat_id)}] очистил(-а) сообщения", disable_mentions=1, random_id=0)

    if command == "unwarn":
        if await get_role(user_id, chat_id) < 1:
            await bot.api.messages.send_message_event_answer(
                event_id=message.object.event_id,
                peer_id=message.object.peer_id,
                user_id=message.object.user_id,
                event_data=json.dumps({"type": "show_snackbar", "text": "Недостаточно прав!"})
            )
            return True

        user = payload.get("user")
        if await equals_roles(user_id, user, chat_id, message) < 2:
            await bot.api.messages.send_message_event_answer(
                event_id=message.object.event_id,
                peer_id=message.object.peer_id,
                user_id=message.object.user_id,
                event_data=json.dumps({"type": "show_snackbar", "text": "Вы не можете снять пред данному пользователю!"})
            )
            return True

        await unwarn(chat_id, user)
        x = await bot.api.messages.get_by_conversation_message_id(peer_id=2000000000 + chat_id,conversation_message_ids=message.object.conversation_message_id,group_id=message.group_id)
        x = json.loads(x.json())['items'][0]['text']
        await bot.api.messages.edit(peer_id=2000000000 + chat_id, message=x, conversation_message_id=message.object.conversation_message_id, keyboard=None)
        await bot.api.messages.send(peer_id=2000000000 + chat_id, message=f"[https://vk.com/id{user_id}|{await get_user_name(user_id, chat_id)}] снял(-а) предупреждение [https://vk.com/id{user}|{await get_user_name(user, chat_id)}]", disable_mentions=1, random_id=0)

    if command in {"stats_image", "stats_text"}:
        target_user = int(payload.get("user", user_id))
        viewer_id = int(payload.get("viewer", user_id))
        if command == "stats_image":
            try:
                image_data = await make_user_stats_image(target_user, chat_id)
                with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as image_file:
                    image_file.write(image_data)
                    image_path = image_file.name
                try:
                    attachment = await upload_stats_image(image_path, message.object.peer_id)
                    keyboard = await stats_view_keyboard(target_user, viewer_id, chat_id, image_mode=True)
                    await bot.api.messages.edit(
                        peer_id=message.object.peer_id,
                        conversation_message_id=message.object.conversation_message_id,
                        message="",
                        attachment=attachment,
                        keyboard=keyboard,
                    )
                finally:
                    os.unlink(image_path)
            except Exception as error:
                print(f"[stats_image] Не удалось переключить карточку статистики: {error}")
                await bot.api.messages.send_message_event_answer(
                    event_id=message.object.event_id,
                    peer_id=message.object.peer_id,
                    user_id=user_id,
                    event_data=json.dumps({"type": "show_snackbar", "text": "Не удалось показать карточку статистики."}),
                )
            return True

        stats_text, _ = await build_stats_callback_view(target_user, viewer_id, chat_id)
        keyboard = await stats_view_keyboard(target_user, viewer_id, chat_id, image_mode=False)
        await bot.api.messages.edit(
            peer_id=message.object.peer_id,
            conversation_message_id=message.object.conversation_message_id,
            message=stats_text,
            keyboard=keyboard,
            attachment="",
        )
        return True

    if command == 'stats':
        if await get_role(user_id, chat_id) < 1:
            await bot.api.messages.send_message_event_answer(
                event_id=message.object.event_id,
                peer_id=message.object.peer_id,
                user_id=message.object.user_id,
                event_data=json.dumps({"type": "show_snackbar", "text": "Недостаточно прав!"})
            )
            return True

        user = payload.get("user")
        viewer_id = int(payload.get("viewer", user_id))
        stats_text, stats_keyboard = await build_stats_callback_view(user, viewer_id, chat_id)
        await bot.api.messages.edit(
            peer_id=message.object.peer_id,
            conversation_message_id=message.object.conversation_message_id,
            message=stats_text,
            keyboard=stats_keyboard
        )
        return True

    if command == "activewarns":
        if await get_role(user_id, chat_id) < 1:
            await bot.api.messages.send_message_event_answer(
                event_id=message.object.event_id,
                peer_id=message.object.peer_id,
                user_id=message.object.user_id,
                event_data=json.dumps({"type": "show_snackbar", "text": "Недостаточно прав!"})
            )
            return True

        user = payload.get("user")
        viewer_id = int(payload.get("viewer", user_id))
        warns = await gwarn(user, chat_id)
        string_info = str
        if not warns: string_info = "Активных предупреждений нет!"
        else: string_info = f"[https://vk.com/id{warns['moder']}|Модератор] | {warns['reason']} | {warns['count']}/3 | {warns['time']}"

        keyboard = (
            Keyboard(inline=True)
            .add(
                Callback(
                    "История всех предупреждений",
                    {
                        "command": "warnhistory",
                        "user": user,
                        "viewer": viewer_id,
                        "chatId": chat_id
                    }
                ),
                color=KeyboardButtonColor.PRIMARY
            )
            .add(
                Callback(
                    "Назад",
                    {
                        "command": "stats",
                        "user": user,
                        "viewer": viewer_id,
                        "chatId": chat_id
                    }
                ),
                color=KeyboardButtonColor.NEGATIVE
            )
        )

        await bot.api.messages.edit(
            peer_id=message.object.peer_id,
            conversation_message_id=message.object.conversation_message_id,
            message=(
                f"Информация об активных предупреждениях "
                f"[https://vk.com/id{user}|пользователя]:\n{string_info}"
            ),
            keyboard=keyboard
        )
        return True

    if command == "warnhistory":
        if await get_role(user_id, chat_id) < 1:
            await bot.api.messages.send_message_event_answer(
                event_id=message.object.event_id,
                peer_id=message.object.peer_id,
                user_id=message.object.user_id,
                event_data=json.dumps({"type": "show_snackbar", "text": "Недостаточно прав!"})
            )
            return True

        user = int(payload.get("user"))
        viewer_id = int(payload.get("viewer", user_id))

        warnhistory_mass = await warnhistory(user, chat_id)
        if not warnhistory_mass:wh_string = "Предупреждений не было!"
        else:wh_string = '\n'.join(warnhistory_mass)

        await bot.api.messages.edit(
            peer_id=message.object.peer_id,
            conversation_message_id=message.object.conversation_message_id,
            message=(
                f"Информация о всех предупреждениях "
                f"[https://vk.com/id{user}|{await get_user_name(user, chat_id)}]\n"
                f"Количество предупреждений пользователя: {await get_warns(user, chat_id)}\n\n"
                f"Информация о последних 10 предупреждениях пользователя:\n{wh_string}"
            ),
            keyboard=stats_back_keyboard(user, viewer_id, chat_id)
        )
        return True

    if command == "unmute":
        if await get_role(user_id, chat_id) < 1:
            await bot.api.messages.send_message_event_answer(
                event_id=message.object.event_id,
                peer_id=message.object.peer_id,
                user_id=message.object.user_id,
                event_data=json.dumps({"type": "show_snackbar", "text": "Недостаточно прав!"})
            )
            return True

        user = payload.get("user")

        if await get_role(user_id, chat_id) <= await get_role(user, chat_id):
            await bot.api.messages.send_message_event_answer(
                event_id=message.object.event_id,
                peer_id=message.object.peer_id,
                user_id=message.object.user_id,
                event_data=json.dumps({"type": "show_snackbar", "text": "Недостаточно прав!"})
            )
            return True

        # Получаем информацию о мьюте ДО снятия
        mute_info = await get_mute(user, chat_id)
        await unmute(user, chat_id)
        # Добавляем лог для кнопки "Снять мьют"
        if mute_info:
            await add_mutelog(chat_id, user, user_id, mute_info['reason'], mute_info['time'], "снят")
        x = await bot.api.messages.get_by_conversation_message_id(peer_id=2000000000 + chat_id,
                                                                  conversation_message_ids=message.object.conversation_message_id,
                                                                  group_id=message.group_id)
        x = json.loads(x.json())['items'][0]['text']
        await bot.api.messages.edit(peer_id=2000000000 + chat_id, message=x,
                                    conversation_message_id=message.object.conversation_message_id, keyboard=None)
        await bot.api.messages.send(peer_id=2000000000 + chat_id,
                                    message=f"[https://vk.com/id{user_id}|{await get_user_name(user_id, chat_id)}] размьютил(-а) [https://vk.com/id{user}|{await get_user_name(user, chat_id)}]",
                                    disable_mentions=1, random_id=0)

    if command == "unban":
        if await get_role(user_id, chat_id) < 2:
            await bot.api.messages.send_message_event_answer(
                event_id=message.object.event_id,
                peer_id=message.object.peer_id,
                user_id=message.object.user_id,
                event_data=json.dumps({"type": "show_snackbar", "text": "Недостаточно прав!"})
            )
            return True

        user = payload.get("user")
        viewer_id = int(payload.get("viewer", user_id))
        ban_info = await checkban(user, chat_id)
        if not ban_info:
            await bot.api.messages.send_message_event_answer(
                event_id=message.object.event_id,
                peer_id=message.object.peer_id,
                user_id=message.object.user_id,
                event_data=json.dumps({"type": "show_snackbar", "text": "Пользователь уже разблокирован!"})
            )
            return True

        if await equals_roles(user_id, ban_info["moder"], chat_id, message) < 1:
            await bot.api.messages.send_message_event_answer(
                event_id=message.object.event_id,
                peer_id=message.object.peer_id,
                user_id=message.object.user_id,
                event_data=json.dumps(
                    {"type": "show_snackbar", "text": "Вы не можете снять бан данному пользователю!"})
            )
            return True

        await unban(user, chat_id)
        x = await bot.api.messages.get_by_conversation_message_id(peer_id=2000000000 + chat_id,
                                                                  conversation_message_ids=message.object.conversation_message_id,
                                                                  group_id=message.group_id)
        x = json.loads(x.json())['items'][0]['text']
        await bot.api.messages.edit(peer_id=2000000000 + chat_id, message=x,
                                    conversation_message_id=message.object.conversation_message_id, keyboard=None)
        await bot.api.messages.send(peer_id=2000000000 + chat_id,
                                    message=f"[https://vk.com/id{user_id}|{await get_user_name(user_id, chat_id)}] разблокировал(-а) [https://vk.com/id{user}|{await get_user_name(user, chat_id)}]",
                                    disable_mentions=1, random_id=0)
        await chats_log(
            user_id=user_id,
            target_id=user,
            role=None,
            log=f"разблокировал(-а) [https://vk.com/id{user}|пользователя] кнопкой"
        )
        return True

    if command in {"gunbanpl", "gunban"}:
        required_role = 9 if command == "gunbanpl" else 8
        if await get_role(user_id, chat_id) < required_role:
            await bot.api.messages.send_message_event_answer(
                event_id=message.object.event_id,
                peer_id=message.object.peer_id,
                user_id=message.object.user_id,
                event_data=json.dumps({"type": "show_snackbar", "text": "Недостаточно прав!"})
            )
            return True

        user = payload.get("user")
        table_name = "gbanlist" if command == "gunbanpl" else "globalban"
        sql.execute(f"SELECT moderator_id FROM {table_name} WHERE user_id = ?", (user,))
        ban_info = sql.fetchone()
        if not ban_info:
            await bot.api.messages.send_message_event_answer(
                event_id=message.object.event_id,
                peer_id=message.object.peer_id,
                user_id=message.object.user_id,
                event_data=json.dumps({"type": "show_snackbar", "text": "Пользователь уже разблокирован!"})
            )
            return True

        if await equals_roles(user_id, ban_info[0], chat_id, message) < 1:
            await bot.api.messages.send_message_event_answer(
                event_id=message.object.event_id,
                peer_id=message.object.peer_id,
                user_id=message.object.user_id,
                event_data=json.dumps({"type": "show_snackbar", "text": "Вы не можете снять этот бан!"})
            )
            return True

        if command == "gunbanpl":
            sql.execute("DELETE FROM gbanlist WHERE user_id = ?", (user,))
            sql.execute("DELETE FROM globalban WHERE user_id = ?", (user,))
        else:
            sql.execute("DELETE FROM globalban WHERE user_id = ?", (user,))
        database.commit()

        x = await bot.api.messages.get_by_conversation_message_id(
            peer_id=2000000000 + chat_id,
            conversation_message_ids=message.object.conversation_message_id,
            group_id=message.group_id
        )
        x = json.loads(x.json())["items"][0]["text"]
        await bot.api.messages.edit(
            peer_id=2000000000 + chat_id,
            message=x,
            conversation_message_id=message.object.conversation_message_id,
            keyboard=None
        )
        await bot.api.messages.send(
            peer_id=2000000000 + chat_id,
            message=f"[https://vk.com/id{user_id}|{await get_user_name(user_id, chat_id)}] снял(-а) глобальную блокировку "
                    f"с [https://vk.com/id{user}|{await get_user_name(user, chat_id)}]",
            disable_mentions=1,
            random_id=0
        )
        await chats_log(
            user_id=user_id,
            target_id=user,
            role=None,
            log=f"снял(-а) глобальную блокировку с [https://vk.com/id{user}|пользователя] кнопкой"
        )
        return True

    if command == "kick":
        if await get_role(user_id, chat_id) < 1:
            await bot.api.messages.send_message_event_answer(
                event_id=message.object.event_id,
                peer_id=message.object.peer_id,
                user_id=message.object.user_id,
                event_data=json.dumps({"type": "show_snackbar", "text": "Недостаточно прав!"})
            )
            return True

        user = payload.get("user")
        if await equals_roles(user_id, user, chat_id, message) < 2:
            await bot.api.messages.send_message_event_answer(
                event_id=message.object.event_id,
                peer_id=message.object.peer_id,
                user_id=message.object.user_id,
                event_data=json.dumps(
                    {"type": "show_snackbar", "text": "Вы не можете кикнуть данного пользователя!"})
            )
            return True

        try: await bot.api.messages.remove_chat_user(chat_id, user)
        except: pass

        x = await bot.api.messages.get_by_conversation_message_id(peer_id=2000000000 + chat_id,
                                                                  conversation_message_ids=message.object.conversation_message_id,
                                                                  group_id=message.group_id)
        x = json.loads(x.json())['items'][0]['text']
        await bot.api.messages.edit(peer_id=2000000000 + chat_id, message=x,
                                    conversation_message_id=message.object.conversation_message_id, keyboard=None)
        await bot.api.messages.send(peer_id=2000000000 + chat_id,
                                    message=f"[https://vk.com/id{user_id}|{await get_user_name(user_id, chat_id)}] кикнул(-а) [https://vk.com/id{user}|{await get_user_name(user, chat_id)}]",
                                    disable_mentions=1, random_id=0)


    if command == "banwordsminus":
        if await get_role(user_id, chat_id) < 13:
            await bot.api.messages.send_message_event_answer(
                event_id=message.object.event_id, peer_id=message.object.peer_id,
                user_id=message.object.user_id,
                event_data=json.dumps({"type": "show_snackbar", "text": "Недостаточно прав!"})
            )
            return True

        page = payload.get("page")
        if page < 2:
            await bot.api.messages.send_message_event_answer(
                event_id=message.object.event_id, peer_id=message.object.peer_id,
                user_id=message.object.user_id,
                event_data=json.dumps({"type": "show_snackbar", "text": "Это первая страница!"})
            )
            return True

        sql.execute("SELECT word, creator_id, time FROM ban_words ORDER BY time DESC")
        rows = sql.fetchall()
        total = len(rows)
        per_page = 5
        max_page = (total + per_page - 1) // per_page

        async def get_words_page(page: int):
            start = (page - 1) * per_page
            end = start + per_page
            formatted = []
            for i, (word, creator, tm) in enumerate(rows[start:end], start=start + 1):
                try:
                    info = await bot.api.users.get(user_ids=creator)
                    creator_name = f"{info[0].first_name} {info[0].last_name}"
                except:
                    creator_name = "Не удалось получить имя"
                formatted.append(f"{i}. {word} | [https://vk.com/id{creator}|{creator_name}] | Время: {tm}")
            return formatted

        new_page = page - 1
        words = await get_words_page(new_page)
        words_text = "\n\n".join(words)

        keyboard = (
            Keyboard(inline=True)
            .add(Callback("⏪", {"command": "banwordsMinus", "page": new_page}), color=KeyboardButtonColor.NEGATIVE)
            .add(Callback("⏩", {"command": "banwordsPlus", "page": new_page}), color=KeyboardButtonColor.POSITIVE)
        )

        await delete_message(message.group_id, message.object.peer_id, message.object.conversation_message_id)
        await bot.api.messages.send(
            peer_id=message.object.peer_id,
            message=f"Запрещённые слова (Страница: {new_page}):\n\n{words_text}\n\nВсего запрещенных слов: {total}",
            disable_mentions=1, random_id=0, keyboard=keyboard
        )
        return True


    if command == "banwordsplus":
        if await get_role(user_id, chat_id) < 13:
            await bot.api.messages.send_message_event_answer(
                event_id=message.object.event_id, peer_id=message.object.peer_id,
                user_id=message.object.user_id,
                event_data=json.dumps({"type": "show_snackbar", "text": "Недостаточно прав!"})
            )
            return True

        page = payload.get("page")

        sql.execute("SELECT word, creator_id, time FROM ban_words ORDER BY time DESC")
        rows = sql.fetchall()
        total = len(rows)
        per_page = 5
        max_page = (total + per_page - 1) // per_page

        async def get_words_page(page: int):
            start = (page - 1) * per_page
            end = start + per_page
            formatted = []
            for i, (word, creator, tm) in enumerate(rows[start:end], start=start + 1):
                try:
                    info = await bot.api.users.get(user_ids=creator)
                    creator_name = f"{info[0].first_name} {info[0].last_name}"
                except:
                    creator_name = "Не удалось получить имя"
                formatted.append(f"{i}. {word} | [https://vk.com/id{creator}|{creator_name}] | Время: {tm}")
            return formatted

        new_page = page + 1
        words = await get_words_page(new_page)
        if len(words) < 1:
            await bot.api.messages.send_message_event_answer(
                event_id=message.object.event_id, peer_id=message.object.peer_id,
                user_id=message.object.user_id,
                event_data=json.dumps({"type": "show_snackbar", "text": "Это последняя страница!"})
            )
            return True

        words_text = "\n\n".join(words)
        keyboard = (
            Keyboard(inline=True)
            .add(Callback("⏪", {"command": "banwordsMinus", "page": new_page}), color=KeyboardButtonColor.NEGATIVE)
            .add(Callback("⏩", {"command": "banwordsPlus", "page": new_page}), color=KeyboardButtonColor.POSITIVE)
        )

        await delete_message(message.group_id, message.object.peer_id, message.object.conversation_message_id)
        await bot.api.messages.send(
            peer_id=message.object.peer_id,
            message=f"Запрещённые слова (Страница {new_page}):\n\n{words_text}\n\nВсего запрещенных слов: {total}",
            disable_mentions=1, random_id=0, keyboard=keyboard
        )
        return True        
        
                           
    if command == "getban":
        target_user = payload.get("user") or payload.get("getban")
        if not target_user:
            return True

        # Проверяем роль того, кто нажал кнопку
        role = await get_role(user_id, chat_id)
        if role < 1:
            await bot.api.messages.send_message_event_answer(
                event_id=message.object.event_id,
                peer_id=message.object.peer_id,
                user_id=message.object.user_id,
                event_data=json.dumps({
                    "type": "show_snackbar",
                    "text": "Недостаточно прав для просмотра информации о блокировках!"
                })
            )
            return True

        target_user = int(target_user)
        viewer_id = int(payload.get("viewer", user_id))

        sql.execute("SELECT * FROM gbanlist WHERE user_id = ?", (target_user,))
        gbanlist = sql.fetchone()
        sql.execute("SELECT * FROM globalban WHERE user_id = ?", (target_user,))
        globalban = sql.fetchone()

        if globalban:
            general_ban_info = (
                f"[id{globalban[1]}|Модератор] | "
                f"{globalban[2]} | {globalban[3]} МСК (UTC+3)"
            )
        else:
            general_ban_info = "отсутствует"

        if gbanlist:
            player_ban_info = (
                f"[id{gbanlist[1]}|Модератор] | "
                f"{gbanlist[2]} | {gbanlist[3]} МСК (UTC+3)"
            )
        else:
            player_ban_info = "отсутствует"

        global_bans_text = (
            f"Блокировка во всех беседах — {general_ban_info}\n"
            f"Блокировка в беседах игроков — {player_ban_info}"
        )

        chat_bans = []
        sql.execute("SELECT chat_id FROM chats")
        for (checked_chat_id,) in sql.fetchall():
            try:
                sql.execute(
                    f"SELECT moder, reason, date FROM bans_{checked_chat_id} "
                    "WHERE user_id = ?",
                    (target_user,),
                )
                rows = sql.fetchall()
            except sqlite3.OperationalError:
                continue

            if not rows:
                continue

            try:
                response = await bot.api.messages.get_conversations_by_id(
                    peer_ids=2000000000 + checked_chat_id
                )
                title = (
                    response.items[0].chat_settings.title
                    if response.items
                    else f"Беседа {checked_chat_id}"
                )
            except Exception:
                title = f"Беседа {checked_chat_id}"

            for moderator, reason, date in rows:
                chat_bans.append(
                    f"{len(chat_bans) + 1}) {title} | "
                    f"[https://vk.com/id{moderator}|Модератор] | {reason} | {date} МСК (UTC+3)"
                )

        if not chat_bans:
            chat_bans.append("Блокировки в беседах отсутствуют.")

        ban_info_text = (
            f"Информация о блокировках [https://vk.com/id{target_user}|Пользователь]:\n\n"
            + global_bans_text
            + "\n\n"
            + "\n".join(chat_bans)
        )
        await bot.api.messages.edit(
            peer_id=message.object.peer_id,
            conversation_message_id=message.object.conversation_message_id,
            message=ban_info_text,
            keyboard=stats_back_keyboard(target_user, viewer_id, chat_id),
        )
        return True        

        if command == "kick_blacklisted":
            # Проверка прав — если меньше 7, показываем snackbar
            if await get_role(user_id, chat_id) < 7:
                try:
                    await bot.api.messages.send_message_event_answer(
                        event_id=message.object.event_id,
                        peer_id=message.object.peer_id,
                        user_id=message.object.user_id,
                        event_data=json.dumps({
                            "type": "show_snackbar",
                            "text": "Недостаточно прав!"
                        })
                    )
                except:
                    pass
                return True

            # Получаем пользователей из blacklist
            sql.execute("SELECT user_id FROM blacklist")
            blacklisted = sql.fetchall()
            if not blacklisted:
                try:
                    await bot.api.messages.edit(
                        peer_id=message.peer_id,
                        conversation_message_id=message.conversation_message_id,
                        message="Не удалось исключить ни одного пользователя из ЧСБ.",
                        keyboard=None
                    )
                except:
                    pass
                return True

            kicked_users = ""
            i = 1
            for user_ban in blacklisted:
                user_ban_id = user_ban[0]
                try:
                    await bot.api.messages.remove_chat_user(chat_id=chat_id, member_id=user_ban_id)
                    kicked_users += f"{i}. [https://vk.com/id{user_ban_id}|{await get_user_name(user_ban_id, chat_id)}]\n"
                    i += 1
                except:
                    pass  # если не удалось кикнуть — пропускаем

            # Убираем кнопку из исходного сообщения
            try:
                await bot.api.messages.edit(
                    peer_id=message.peer_id,
                    conversation_message_id=message.conversation_message_id,
                    message="Удаление пользователей в ЧСБ, завершено...",
                    keyboard=None
                )
            except:
                pass

            # Отправляем отчёт, если кого-то реально исключили
            if kicked_users:
                await bot.api.messages.send(
                    peer_id=message.peer_id,
                    random_id=0,
                    message=(
                        f"[https://vk.com/id{user_id}|{await get_user_name(user_id, chat_id)}], "
                        f"исключил(-а) пользователей в ЧСБ:\n\n{kicked_users}"
                    ),
                    disable_mentions=1
                )
            else:
                await bot.api.messages.send(
                    peer_id=message.peer_id,
                    random_id=0,
                    message="Не удалось исключить ни одного пользователя из ЧСБ.",
                    disable_mentions=1
                )

            return True            

    paged_list_callbacks = {
        "blacklistminus": ("blacklist", -1),
        "blacklistplus": ("blacklist", 1),
        "gbanlistminus": ("gbanlist", -1),
        "gbanlistplus": ("gbanlist", 1),
        "gbanpllistminus": ("gbanpllist", -1),
        "gbanpllistplus": ("gbanpllist", 1),
    }
    if command in paged_list_callbacks:
        if await get_role(user_id, chat_id) < 9:
            await bot.api.messages.send_message_event_answer(
                event_id=message.object.event_id,
                peer_id=message.object.peer_id,
                user_id=message.object.user_id,
                event_data=json.dumps({
                    "type": "show_snackbar",
                    "text": "Недостаточно прав!",
                }),
            )
            return True

        base_cmd, direction = paged_list_callbacks[command]
        current_page = max(1, int(payload.get("page", 1)))
        requested_page = current_page + direction
        _, total_pages = await build_global_ban_list_page(
            base_cmd,
            current_page,
            chat_id,
        )
        if requested_page < 1:
            await bot.api.messages.send_message_event_answer(
                event_id=message.object.event_id,
                peer_id=message.object.peer_id,
                user_id=message.object.user_id,
                event_data=json.dumps({
                    "type": "show_snackbar",
                    "text": "Это первая страница!",
                }),
            )
            return True
        if requested_page > total_pages:
            await bot.api.messages.send_message_event_answer(
                event_id=message.object.event_id,
                peer_id=message.object.peer_id,
                user_id=message.object.user_id,
                event_data=json.dumps({
                    "type": "show_snackbar",
                    "text": "Это последняя страница!",
                }),
            )
            return True

        text, _ = await build_global_ban_list_page(
            base_cmd,
            requested_page,
            chat_id,
        )
        await bot.api.messages.edit(
            peer_id=message.object.peer_id,
            conversation_message_id=message.object.conversation_message_id,
            message=text,
            keyboard=make_nav_keyboard(base_cmd, requested_page, chat_id),
        )
        return True

    if command == "blacklistminus":
        if await get_role(user_id, chat_id) < 9:
            await bot.api.messages.send_message_event_answer(
                event_id=message.object.event_id,
                peer_id=message.object.peer_id,
                user_id=message.object.user_id,
                event_data=json.dumps({"type": "show_snackbar", "text": "Недостаточно прав!"})
            )
            return True

        page = payload.get("page")
        if page < 2:
            await bot.api.messages.send_message_event_answer(
                event_id=message.object.event_id,
                peer_id=message.object.peer_id,
                user_id=message.object.user_id,
                event_data=json.dumps({"type": "show_snackbar", "text": "Это первая страница!"})
            )
            return True

        sql.execute("SELECT user_id, moderator_id, reason_gban, datetime_globalban FROM blacklist ORDER BY datetime_globalban DESC")
        all_rows = sql.fetchall()
        total = len(all_rows)
        per_page = 20
        max_page = (total + per_page - 1) // per_page       

        async def get_page(page):
            start = (page - 1) * per_page
            end = start + per_page
            data = all_rows[start:end]
            formatted = []
            for i, (uid, mid, reason, date) in enumerate(data, start=start + 1):
                formatted.append(f"{i}. [https://vk.com/id{uid}|{await get_user_name(uid, chat_id)}] | Модератор: [https://vk.com/id{mid}|{await get_user_name(mid, chat_id)}] | Причина: {reason} | Дата: {date}")
            return formatted

        new_page = page - 1
        users = await get_page(new_page)
        text = "\n".join(users) if users else "Нет данных."

        keyboard = (
            Keyboard(inline=True)
            .add(Callback("⏪", {"command": "blacklistminus", "page": new_page}), color=KeyboardButtonColor.NEGATIVE)
            .add(Callback("⏩", {"command": "blacklistplus", "page": new_page}), color=KeyboardButtonColor.POSITIVE)
        )

        await delete_message(message.group_id, message.object.peer_id, message.object.conversation_message_id)
        await bot.api.messages.send(
            peer_id=message.object.peer_id,
            message=f"Список пользователей в черном списке бота (страница {new_page}/{max_page}):\n\n{text}",
            disable_mentions=1, random_id=0, keyboard=keyboard
        )
        return True


    if command == "blacklistplus":
        if await get_role(user_id, chat_id) < 9:
            await bot.api.messages.send_message_event_answer(
                event_id=message.object.event_id,
                peer_id=message.object.peer_id,
                user_id=message.object.user_id,
                event_data=json.dumps({"type": "show_snackbar", "text": "Недостаточно прав!"})
            )
            return True

        page = payload.get("page")

        sql.execute("SELECT user_id, moderator_id, reason_gban, datetime_globalban FROM blacklist ORDER BY datetime_globalban DESC")
        all_rows = sql.fetchall()
        total = len(all_rows)
        per_page = 20
        max_page = (total + per_page - 1) // per_page

        async def get_page(page):
            start = (page - 1) * per_page
            end = start + per_page
            data = all_rows[start:end]
            formatted = []
            for i, (uid, mid, reason, date) in enumerate(data, start=start + 1):
                formatted.append(f"{i}. [https://vk.com/id{uid}|{await get_user_name(uid, chat_id)}] | Модератор: [https://vk.com/id{mid}|{await get_user_name(mid, chat_id)}] | Причина: {reason} | Дата: {date}")
            return formatted

        new_page = page + 1
        users = await get_page(new_page)
        if page >= total:
            await bot.api.messages.send_message_event_answer(
                event_id=message.object.event_id,
                peer_id=message.object.peer_id,
                user_id=message.object.user_id,
                event_data=json.dumps({"type": "show_snackbar", "text": "Это последняя страница!"})
            )
            return True

        text = "\n".join(users)
        keyboard = (
            Keyboard(inline=True)
            .add(Callback("⏪", {"command": "blacklistminus", "page": new_page}), color=KeyboardButtonColor.NEGATIVE)
            .add(Callback("⏩", {"command": "blacklistplus", "page": new_page}), color=KeyboardButtonColor.POSITIVE)
        )

        await delete_message(message.group_id, message.object.peer_id, message.object.conversation_message_id)
        await bot.api.messages.send(
            peer_id=message.object.peer_id,
            message=f"Список пользователей в черном списке бота (страница {new_page}/{max_page}):\n\n{text}",
            disable_mentions=1, random_id=0, keyboard=keyboard
        )
        return True


    if command == "gbanlistminus":
        if await get_role(user_id, chat_id) < 9:
            await bot.api.messages.send_message_event_answer(
                event_id=message.object.event_id,
                peer_id=message.object.peer_id,
                user_id=message.object.user_id,
                event_data=json.dumps({"type": "show_snackbar", "text": "Недостаточно прав!"})
            )
            return True

        page = payload.get("page")
        if page < 2:
            await bot.api.messages.send_message_event_answer(
                event_id=message.object.event_id,
                peer_id=message.object.peer_id,
                user_id=message.object.user_id,
                event_data=json.dumps({"type": "show_snackbar", "text": "Это первая страница!"})
            )
            return True

        sql.execute("SELECT user_id, moderator_id, reason_gban, datetime_globalban FROM globalban ORDER BY datetime_globalban DESC")
        all_rows = sql.fetchall()
        total = len(all_rows)
        per_page = 20
        max_page = (total + per_page - 1) // per_page

        async def get_page(page):
            start = (page - 1) * per_page
            end = start + per_page
            data = all_rows[start:end]
            formatted = []
            for i, (uid, mid, reason, date) in enumerate(data, start=start + 1):
                formatted.append(f"{i}. [https://vk.com/id{uid}|{await get_user_name(uid, chat_id)}] | Модератор: [https://vk.com/id{mid}|{await get_user_name(mid, chat_id)}] | Причина: {reason} | Дата: {date}")
            return formatted

        new_page = page - 1
        users = await get_page(new_page)
        text = "\n".join(users) if users else "Нет данных."

        keyboard = (
            Keyboard(inline=True)
            .add(Callback("⏪", {"command": "gbanlistminus", "page": new_page}), color=KeyboardButtonColor.NEGATIVE)
            .add(Callback("⏩", {"command": "gbanlistplus", "page": new_page}), color=KeyboardButtonColor.POSITIVE)
        )

        await delete_message(message.group_id, message.object.peer_id, message.object.conversation_message_id)
        await bot.api.messages.send(
            peer_id=message.object.peer_id,
            message=f"Список пользователей в глобальной блокировке (страница {new_page}/{max_page}):\n\n{text}",
            disable_mentions=1, random_id=0, keyboard=keyboard
        )
        return True


    if command == "gbanlistplus":
        if await get_role(user_id, chat_id) < 9:
            await bot.api.messages.send_message_event_answer(
                event_id=message.object.event_id,
                peer_id=message.object.peer_id,
                user_id=message.object.user_id,
                event_data=json.dumps({"type": "show_snackbar", "text": "Недостаточно прав!"})
            )
            return True

        page = payload.get("page")

        sql.execute("SELECT user_id, moderator_id, reason_gban, datetime_globalban FROM globalban ORDER BY datetime_globalban DESC")
        all_rows = sql.fetchall()
        total = len(all_rows)
        per_page = 20
        max_page = (total + per_page - 1) // per_page

        async def get_page(page):
            start = (page - 1) * per_page
            end = start + per_page
            data = all_rows[start:end]
            formatted = []
            for i, (uid, mid, reason, date) in enumerate(data, start=start + 1):
                formatted.append(f"{i}. [https://vk.com/id{uid}|{await get_user_name(uid, chat_id)}] | Модератор: [https://vk.com/id{mid}|{await get_user_name(mid, chat_id)}] | Причина: {reason} | Дата: {date}")
            return formatted

        new_page = page + 1
        users = await get_page(new_page)
        if page >= total:
            await bot.api.messages.send_message_event_answer(
                event_id=message.object.event_id,
                peer_id=message.object.peer_id,
                user_id=message.object.user_id,
                event_data=json.dumps({"type": "show_snackbar", "text": "Это последняя страница!"})
            )
            return True

        text = "\n".join(users)
        keyboard = (
            Keyboard(inline=True)
            .add(Callback("⏪", {"command": "gbanlistminus", "page": new_page}), color=KeyboardButtonColor.NEGATIVE)
            .add(Callback("⏩", {"command": "gbanlistplus", "page": new_page}), color=KeyboardButtonColor.POSITIVE)
        )

        await delete_message(message.group_id, message.object.peer_id, message.object.conversation_message_id)
        await bot.api.messages.send(
            peer_id=message.object.peer_id,
            message=f"Список пользователей в глобальной блокировке (страница {new_page}/{max_page}):\n\n{text}",
            disable_mentions=1, random_id=0, keyboard=keyboard
        )
        return True

    if command == "infoidminus":
        page = payload.get("page")
        target = payload.get("user")

        if await get_role(user_id, chat_id) < 13:
            await bot.api.messages.send_message_event_answer(
                event_id=message.object.event_id,
                peer_id=message.object.peer_id,
                user_id=message.object.user_id,
                event_data=json.dumps({"type": "show_snackbar", "text": "Недостаточно прав!"})
            )
            return True

        if page < 2:
            await bot.api.messages.send_message_event_answer(
                event_id=message.object.event_id,
                peer_id=message.object.peer_id,
                user_id=message.object.user_id,
                event_data=json.dumps({"type": "show_snackbar", "text": "Это первая страница!"})
            )
            return True

        sql.execute("SELECT chat_id FROM chats WHERE owner_id = ?", (target,))
        user_chats = sql.fetchall()
        per_page = 5
        start = (page - 2) * per_page
        end = start + per_page
        page_chats = user_chats[start:end]

        all_chats = []
        for idx, (chat_id_val,) in enumerate(page_chats, start=1):
            try:
                peer_id = 2000000000 + chat_id_val
                info = await bot.api.messages.get_conversations_by_id(peer_ids=peer_id)
                if info.items:
                    chat_title = info.items[0].chat_settings.title
                else:
                    chat_title = "Без названия"
                link = (await bot.api.messages.get_invite_link(peer_id=peer_id, reset=0)).link
            except:
                chat_title = "Не удалось получить"
                link = "Не удалось получить"

            all_chats.append(f"{idx}. {chat_title} | 🆔: {chat_id_val} | 🔗 Ссылка: {link}")

        keyboard = (
            Keyboard(inline=True)
            .add(Callback("Назад", {"command": "infoidMinus", "page": page - 1, "user": target}), color=KeyboardButtonColor.NEGATIVE)
            .add(Callback("Вперёд", {"command": "infoidPlus", "page": page - 1, "user": target}), color=KeyboardButtonColor.POSITIVE)
        )

        await delete_message(message.group_id, message.object.peer_id, message.object.conversation_message_id)
        all_chats_text = "\n".join(all_chats)
        await bot.api.messages.send(
            peer_id=message.object.peer_id,
            message=f"❗ Список бесед [https://vk.com/id{target}|пользователя]:\n(Страница: {page - 1})\n\n{all_chats_text}\n\n🗨️ Всего бесед у пользователя: {idx}",
            random_id=0,
            disable_mentions=1,
            keyboard=keyboard
        )

    if command == "modersallminus":
        if await get_role(user_id, chat_id) < 9:
            await bot.api.messages.send_message_event_answer(
                event_id=message.object.event_id,
                peer_id=message.object.peer_id,
                user_id=message.object.user_id,
                event_data=json.dumps({"type": "show_snackbar", "text": "Недостаточно прав!"})
            )
            return True

        page = payload.get("page")

        if page < 2:
            await bot.api.messages.send_message_event_answer(
                event_id=message.object.event_id,
                peer_id=message.object.peer_id,
                user_id=message.object.user_id,
                event_data=json.dumps({"type": "show_snackbar", "text": "Это первая страница!"})
            )
            return True

        sql.execute("SELECT * FROM logchats ORDER BY rowid DESC LIMIT 9999999999999")
        logs = sql.fetchall()

        total = len(logs)
        per_page = MAX_LOGS
        max_page = (total + per_page - 1) // per_page

        async def get_moders_page(page: int):
            start = (page - 1) * per_page
            end = start + per_page
            selected = logs[start:end]
            formatted = []
            for idx, entry in enumerate(selected, start=start + 1):
                u_id, t_id, amount, log_text = entry

                try:
                    u_info = await bot.api.users.get(user_ids=u_id)
                    u_name = f"{u_info[0].first_name} {u_info[0].last_name}"
                except:
                    u_name = str(u_id)

                if t_id:
                    try:
                        t_info = await bot.api.users.get(user_ids=t_id)
                        t_name = f"{t_info[0].first_name} {t_info[0].last_name}"
                        t_display = f"[https://vk.com/id{t_id}|{t_name}]"
                    except:
                        t_display = f"[https://vk.com/id{t_id}|{t_id}]"
                else:
                    t_display = "None"

                a_display = f"{format_number(amount)}$" if amount else "None"
                l_display = log_text if log_text else "—"

                formatted.append(f"{idx}. [https://vk.com/id{u_id}|{u_name}] | Кому: {t_display} | Роль: {a_display} | Лог: {l_display}")
            return formatted

        new_page = page - 1
        moders_page = await get_moders_page(new_page)
        moders_text = "\n\n".join(moders_page)

        keyboard = (
            Keyboard(inline=True)
            .add(Callback("⏪", {"command": "modersAllMinus", "page": new_page}), color=KeyboardButtonColor.NEGATIVE)
            .add(Callback("⏩", {"command": "modersAllPlus", "page": new_page}), color=KeyboardButtonColor.POSITIVE)
        )

        await delete_message(message.group_id, message.object.peer_id, message.object.conversation_message_id)
        await bot.api.messages.send(
            peer_id=message.object.peer_id,
            message=f"Общие логи модерации [{new_page}/{max_page}]:\n\n{moders_text}",
            disable_mentions=1, random_id=0, keyboard=keyboard
        )
        return True

    if command == "modersallplus":
        if await get_role(user_id, chat_id) < 9:
            await bot.api.messages.send_message_event_answer(
                event_id=message.object.event_id,
                peer_id=message.object.peer_id,
                user_id=message.object.user_id,
                event_data=json.dumps({"type": "show_snackbar", "text": "Недостаточно прав!"})
            )
            return True

        page = payload.get("page")

        sql.execute("SELECT * FROM logchats ORDER BY rowid DESC LIMIT 9999999999999")
        logs = sql.fetchall()

        total = len(logs)
        per_page = MAX_LOGS
        max_page = (total + per_page - 1) // per_page

        async def get_moders_page(page: int):
            start = (page - 1) * per_page
            end = start + per_page
            selected = logs[start:end]
            formatted = []
            for idx, entry in enumerate(selected, start=start + 1):
                u_id, t_id, amount, log_text = entry

                try:
                    u_info = await bot.api.users.get(user_ids=u_id)
                    u_name = f"{u_info[0].first_name} {u_info[0].last_name}"
                except:
                    u_name = str(u_id)

                if t_id:
                    try:
                        t_info = await bot.api.users.get(user_ids=t_id)
                        t_name = f"{t_info[0].first_name} {t_info[0].last_name}"
                        t_display = f"[https://vk.com/id{t_id}|{t_name}]"
                    except:
                        t_display = f"[https://vk.com/id{t_id}|{t_id}]"
                else:
                    t_display = "None"

                a_display = f"{format_number(amount)}$" if amount else "None"
                l_display = log_text if log_text else "—"

                formatted.append(f"{idx}. [https://vk.com/id{u_id}|{u_name}] | Кому: {t_display} | Роль: {a_display} | Лог: {l_display}")
            return formatted

        new_page = page + 1
        moders_page = await get_moders_page(new_page)
        if len(moders_page) < 1:
            await bot.api.messages.send_message_event_answer(
                event_id=message.object.event_id,
                peer_id=message.object.peer_id,
                user_id=message.object.user_id,
                event_data=json.dumps({"type": "show_snackbar", "text": "Это последняя страница!"})
            )
            return True

        moders_text = "\n\n".join(moders_page)

        keyboard = (
            Keyboard(inline=True)
            .add(Callback("⏪", {"command": "modersAllMinus", "page": new_page}), color=KeyboardButtonColor.NEGATIVE)
            .add(Callback("⏩", {"command": "modersAllPlus", "page": new_page}), color=KeyboardButtonColor.POSITIVE)
        )

        await delete_message(message.group_id, message.object.peer_id, message.object.conversation_message_id)
        await bot.api.messages.send(
            peer_id=message.object.peer_id,
            message=f"Общие логи модерации [{new_page}/{max_page}]:\n\n{moders_text}",
            disable_mentions=1, random_id=0, keyboard=keyboard
        )
        return True
        
    if command == "modersminus":
        if await get_role(user_id, chat_id) < 9:
            await bot.api.messages.send_message_event_answer(
                event_id=message.object.event_id,
                peer_id=message.object.peer_id,
                user_id=message.object.user_id,
                event_data=json.dumps({"type": "show_snackbar", "text": "Недостаточно прав!"})
            )
            return True

        page = payload.get("page")
        target = payload.get("target")

        if page < 2:
            await bot.api.messages.send_message_event_answer(
                event_id=message.object.event_id,
                peer_id=message.object.peer_id,
                user_id=message.object.user_id,
                event_data=json.dumps({"type": "show_snackbar", "text": "Это первая страница!"})
            )
            return True

        if target:
            sql.execute("SELECT * FROM logchats WHERE user_id = ? ORDER BY rowid DESC LIMIT 9999999999999", (target,))
            logs = sql.fetchall()
        else:
            sql.execute("SELECT * FROM logchats ORDER BY rowid DESC LIMIT 9999999999999")
            logs = sql.fetchall()

        total = len(logs)
        per_page = MAX_LOGS
        max_page = (total + per_page - 1) // per_page

        async def get_moders_page(page: int):
            start = (page - 1) * per_page
            end = start + per_page
            selected = logs[start:end]
            formatted = []
            for idx, entry in enumerate(selected, start=start + 1):
                u_id, t_id, amount, log_text = entry

                try:
                    u_info = await bot.api.users.get(user_ids=u_id)
                    u_name = f"{u_info[0].first_name} {u_info[0].last_name}"
                except:
                    u_name = str(u_id)

                if t_id:
                    try:
                        t_info = await bot.api.users.get(user_ids=t_id)
                        t_name = f"{t_info[0].first_name} {t_info[0].last_name}"
                        t_display = f"[https://vk.com/id{t_id}|{t_name}]"
                    except:
                        t_display = f"[https://vk.com/id{t_id}|{t_id}]"
                else:
                    t_display = "None"

                a_display = f"{format_number(amount)}$" if amount else "None"
                l_display = log_text if log_text else "—"

                formatted.append(f"{idx}. [https://vk.com/id{u_id}|{u_name}] | Кому: {t_display} | Роль: {a_display} | Лог: {l_display}")
            return formatted

        new_page = page - 1
        moders_page = await get_moders_page(new_page)
        moders_text = "\n\n".join(moders_page)

        if target:
            keyboard = (
                Keyboard(inline=True)
                .add(Callback("⏪", {"command": "modersMinus", "target": target, "page": new_page}), color=KeyboardButtonColor.NEGATIVE)
                .add(Callback("⏩", {"command": "modersPlus", "target": target, "page": new_page}), color=KeyboardButtonColor.POSITIVE)
            )
            message_text = f"Логи модерации [https://vk.com/id{target}|{await get_user_name(target, chat_id)}] [{new_page}/{max_page}]:\n\n{moders_text}"
        else:
            keyboard = (
                Keyboard(inline=True)
                .add(Callback("⏪", {"command": "modersAllMinus", "page": new_page}), color=KeyboardButtonColor.NEGATIVE)
                .add(Callback("⏩", {"command": "modersAllPlus", "page": new_page}), color=KeyboardButtonColor.POSITIVE)
            )
            message_text = f"Общие логи модерации [{new_page}/{max_page}]:\n\n{moders_text}"

        await delete_message(message.group_id, message.object.peer_id, message.object.conversation_message_id)
        await bot.api.messages.send(
            peer_id=message.object.peer_id,
            message=message_text,
            disable_mentions=1, random_id=0, keyboard=keyboard
        )
        return True

    if command == "modersplus":
        if await get_role(user_id, chat_id) < 9:
            await bot.api.messages.send_message_event_answer(
                event_id=message.object.event_id,
                peer_id=message.object.peer_id,
                user_id=message.object.user_id,
                event_data=json.dumps({"type": "show_snackbar", "text": "Недостаточно прав!"})
            )
            return True

        page = payload.get("page")
        target = payload.get("target")

        if target:
            sql.execute("SELECT * FROM logchats WHERE user_id = ? ORDER BY rowid DESC LIMIT 9999999999999", (target,))
            logs = sql.fetchall()
        else:
            sql.execute("SELECT * FROM logchats ORDER BY rowid DESC LIMIT 9999999999999")
            logs = sql.fetchall()

        total = len(logs)
        per_page = MAX_LOGS
        max_page = (total + per_page - 1) // per_page

        async def get_moders_page(page: int):
            start = (page - 1) * per_page
            end = start + per_page
            selected = logs[start:end]
            formatted = []
            for idx, entry in enumerate(selected, start=start + 1):
                u_id, t_id, amount, log_text = entry

                try:
                    u_info = await bot.api.users.get(user_ids=u_id)
                    u_name = f"{u_info[0].first_name} {u_info[0].last_name}"
                except:
                    u_name = str(u_id)

                if t_id:
                    try:
                        t_info = await bot.api.users.get(user_ids=t_id)
                        t_name = f"{t_info[0].first_name} {t_info[0].last_name}"
                        t_display = f"[https://vk.com/id{t_id}|{t_name}]"
                    except:
                        t_display = f"[https://vk.com/id{t_id}|{t_id}]"
                else:
                    t_display = "None"

                a_display = f"{format_number(amount)}$" if amount else "None"
                l_display = log_text if log_text else "—"

                formatted.append(f"{idx}. [https://vk.com/id{u_id}|{u_name}] | Кому: {t_display} | Роль: {a_display} | Лог: {l_display}")
            return formatted

        new_page = page + 1
        moders_page = await get_moders_page(new_page)
        if len(moders_page) < 1:
            await bot.api.messages.send_message_event_answer(
                event_id=message.object.event_id,
                peer_id=message.object.peer_id,
                user_id=message.object.user_id,
                event_data=json.dumps({"type": "show_snackbar", "text": "Это последняя страница!"})
            )
            return True

        moders_text = "\n\n".join(moders_page)

        if target:
            keyboard = (
                Keyboard(inline=True)
                .add(Callback("⏪", {"command": "modersMinus", "target": target, "page": new_page}), color=KeyboardButtonColor.NEGATIVE)
                .add(Callback("⏩", {"command": "modersPlus", "target": target, "page": new_page}), color=KeyboardButtonColor.POSITIVE)
            )
            message_text = f"Логи модерации [https://vk.com/id{target}|{await get_user_name(target, chat_id)}] [{new_page}/{max_page}]:\n\n{moders_text}"
        else:
            keyboard = (
                Keyboard(inline=True)
                .add(Callback("⏪", {"command": "modersAllMinus", "page": new_page}), color=KeyboardButtonColor.NEGATIVE)
                .add(Callback("⏩", {"command": "modersAllPlus", "page": new_page}), color=KeyboardButtonColor.POSITIVE)
            )
            message_text = f"Общие логи модерации [{new_page}/{max_page}]:\n\n{moders_text}"

        await delete_message(message.group_id, message.object.peer_id, message.object.conversation_message_id)
        await bot.api.messages.send(
            peer_id=message.object.peer_id,
            message=message_text,
            disable_mentions=1, random_id=0, keyboard=keyboard
        )
        return True        

    if command == "economyminus":
        if await get_role(user_id, chat_id) < 9:
            await bot.api.messages.send_message_event_answer(
                event_id=message.object.event_id,
                peer_id=message.object.peer_id,
                user_id=message.object.user_id,
                event_data=json.dumps({"type": "show_snackbar", "text": "Недостаточно прав!"})
            )
            return True

        page = payload.get("page")
        target = payload.get("target")

        if page < 2:
            await bot.api.messages.send_message_event_answer(
                event_id=message.object.event_id,
                peer_id=message.object.peer_id,
                user_id=message.object.user_id,
                event_data=json.dumps({"type": "show_snackbar", "text": "Это первая страница!"})
            )
            return True

        if target:
            sql.execute("SELECT * FROM economy WHERE user_id = ? ORDER BY rowid DESC LIMIT 9999999999999", (target,))
            logs = sql.fetchall()
        else:
            sql.execute("SELECT * FROM economy ORDER BY rowid DESC LIMIT 9999999999999")
            logs = sql.fetchall()

        total = len(logs)
        per_page = MAX_LOGS
        max_page = (total + per_page - 1) // per_page

        async def get_economy_page(page: int):
            start = (page - 1) * per_page
            end = start + per_page
            selected = logs[start:end]
            formatted = []
            for idx, entry in enumerate(selected, start=start + 1):
                u_id, t_id, amount, log_text = entry

                try:
                    u_info = await bot.api.users.get(user_ids=u_id)
                    u_name = f"{u_info[0].first_name} {u_info[0].last_name}"
                except:
                    u_name = str(u_id)

                if t_id:
                    try:
                        t_info = await bot.api.users.get(user_ids=t_id)
                        t_name = f"{t_info[0].first_name} {t_info[0].last_name}"
                        t_display = f"[https://vk.com/id{t_id}|{t_name}]"
                    except:
                        t_display = f"[https://vk.com/id{t_id}|{t_id}]"
                else:
                    t_display = "None"

                a_display = f"{format_number(amount)}$" if amount else "None"
                l_display = log_text if log_text else "—"

                formatted.append(f"{idx}. [https://vk.com/id{u_id}|{u_name}] | Кому: {t_display} | Сколько: {a_display} | Лог: {l_display}")
            return formatted

        new_page = page - 1
        economy_page = await get_economy_page(new_page)
        economy_text = "\n\n".join(economy_page)

        if target:
            keyboard = (
                Keyboard(inline=True)
                .add(Callback("⏪", {"command": "economyMinus", "target": target, "page": new_page}), color=KeyboardButtonColor.NEGATIVE)
                .add(Callback("⏩", {"command": "economyPlus", "target": target, "page": new_page}), color=KeyboardButtonColor.POSITIVE)
            )
            message_text = f"Логи экономики [https://vk.com/id{target}|{await get_user_name(target, chat_id)}] [{new_page}/{max_page}]:\n\n{economy_text}"
        else:
            keyboard = (
                Keyboard(inline=True)
                .add(Callback("⏪", {"command": "economyAllMinus", "page": new_page}), color=KeyboardButtonColor.NEGATIVE)
                .add(Callback("⏩", {"command": "economyAllPlus", "page": new_page}), color=KeyboardButtonColor.POSITIVE)
            )
            message_text = f"Общие логи экономики [{new_page}/{max_page}]:\n\n{economy_text}"

        await delete_message(message.group_id, message.object.peer_id, message.object.conversation_message_id)
        await bot.api.messages.send(
            peer_id=message.object.peer_id,
            message=message_text,
            disable_mentions=1, random_id=0, keyboard=keyboard
        )
        return True

    if command == "economyplus":
        if await get_role(user_id, chat_id) < 9:
            await bot.api.messages.send_message_event_answer(
                event_id=message.object.event_id,
                peer_id=message.object.peer_id,
                user_id=message.object.user_id,
                event_data=json.dumps({"type": "show_snackbar", "text": "Недостаточно прав!"})
            )
            return True

        page = payload.get("page")
        target = payload.get("target")

        if target:
            sql.execute("SELECT * FROM economy WHERE user_id = ? ORDER BY rowid DESC LIMIT 9999999999999", (target,))
            logs = sql.fetchall()
        else:
            sql.execute("SELECT * FROM economy ORDER BY rowid DESC LIMIT 9999999999999")
            logs = sql.fetchall()

        total = len(logs)
        per_page = MAX_LOGS
        max_page = (total + per_page - 1) // per_page

        async def get_economy_page(page: int):
            start = (page - 1) * per_page
            end = start + per_page
            selected = logs[start:end]
            formatted = []
            for idx, entry in enumerate(selected, start=start + 1):
                u_id, t_id, amount, log_text = entry

                try:
                    u_info = await bot.api.users.get(user_ids=u_id)
                    u_name = f"{u_info[0].first_name} {u_info[0].last_name}"
                except:
                    u_name = str(u_id)

                if t_id:
                    try:
                        t_info = await bot.api.users.get(user_ids=t_id)
                        t_name = f"{t_info[0].first_name} {t_info[0].last_name}"
                        t_display = f"[https://vk.com/id{t_id}|{t_name}]"
                    except:
                        t_display = f"[https://vk.com/id{t_id}|{t_id}]"
                else:
                    t_display = "None"

                a_display = f"{format_number(amount)}$" if amount else "None"
                l_display = log_text if log_text else "—"

                formatted.append(f"{idx}. [https://vk.com/id{u_id}|{u_name}] | Кому: {t_display} | Сколько: {a_display} | Лог: {l_display}")
            return formatted

        new_page = page + 1
        economy_page = await get_economy_page(new_page)
        if len(economy_page) < 1:
            await bot.api.messages.send_message_event_answer(
                event_id=message.object.event_id,
                peer_id=message.object.peer_id,
                user_id=message.object.user_id,
                event_data=json.dumps({"type": "show_snackbar", "text": "Это последняя страница!"})
            )
            return True

        economy_text = "\n\n".join(economy_page)

        if target:
            keyboard = (
                Keyboard(inline=True)
                .add(Callback("⏪", {"command": "economyMinus", "target": target, "page": new_page}), color=KeyboardButtonColor.NEGATIVE)
                .add(Callback("⏩", {"command": "economyPlus", "target": target, "page": new_page}), color=KeyboardButtonColor.POSITIVE)
            )
            message_text = f"Логи экономики [https://vk.com/id{target}|{await get_user_name(target, chat_id)}] [{new_page}/{max_page}]:\n\n{economy_text}"
        else:
            keyboard = (
                Keyboard(inline=True)
                .add(Callback("⏪", {"command": "economyAllMinus", "page": new_page}), color=KeyboardButtonColor.NEGATIVE)
                .add(Callback("⏩", {"command": "economyAllPlus", "page": new_page}), color=KeyboardButtonColor.POSITIVE)
            )
            message_text = f"Общие логи экономики [{new_page}/{max_page}]:\n\n{economy_text}"

        await delete_message(message.group_id, message.object.peer_id, message.object.conversation_message_id)
        await bot.api.messages.send(
            peer_id=message.object.peer_id,
            message=message_text,
            disable_mentions=1, random_id=0, keyboard=keyboard
        )
        return True
        
    if command == "economyallminus":
        if await get_role(user_id, chat_id) < 9:
            await bot.api.messages.send_message_event_answer(
                event_id=message.object.event_id,
                peer_id=message.object.peer_id,
                user_id=message.object.user_id,
                event_data=json.dumps({"type": "show_snackbar", "text": "Недостаточно прав!"})
            )
            return True

        page = payload.get("page")

        if page < 2:
            await bot.api.messages.send_message_event_answer(
                event_id=message.object.event_id,
                peer_id=message.object.peer_id,
                user_id=message.object.user_id,
                event_data=json.dumps({"type": "show_snackbar", "text": "Это первая страница!"})
            )
            return True

        sql.execute("SELECT * FROM economy ORDER BY rowid DESC LIMIT 9999999999999")
        logs = sql.fetchall()

        total = len(logs)
        per_page = MAX_LOGS
        max_page = (total + per_page - 1) // per_page

        async def get_economy_page(page: int):
            start = (page - 1) * per_page
            end = start + per_page
            selected = logs[start:end]
            formatted = []
            for idx, entry in enumerate(selected, start=start + 1):
                u_id, t_id, amount, log_text = entry

                try:
                    u_info = await bot.api.users.get(user_ids=u_id)
                    u_name = f"{u_info[0].first_name} {u_info[0].last_name}"
                except:
                    u_name = str(u_id)

                if t_id:
                    try:
                        t_info = await bot.api.users.get(user_ids=t_id)
                        t_name = f"{t_info[0].first_name} {t_info[0].last_name}"
                        t_display = f"[https://vk.com/id{t_id}|{t_name}]"
                    except:
                        t_display = f"[https://vk.com/id{t_id}|{t_id}]"
                else:
                    t_display = "None"

                a_display = f"{format_number(amount)}$" if amount else "None"
                l_display = log_text if log_text else "—"

                formatted.append(f"{idx}. [https://vk.com/id{u_id}|{u_name}] | Кому: {t_display} | Сколько: {a_display} | Лог: {l_display}")
            return formatted

        new_page = page - 1
        economy_page = await get_economy_page(new_page)
        economy_text = "\n\n".join(economy_page)

        keyboard = (
            Keyboard(inline=True)
            .add(Callback("⏪", {"command": "economyAllMinus", "page": new_page}), color=KeyboardButtonColor.NEGATIVE)
            .add(Callback("⏩", {"command": "economyAllPlus", "page": new_page}), color=KeyboardButtonColor.POSITIVE)
        )

        await delete_message(message.group_id, message.object.peer_id, message.object.conversation_message_id)
        await bot.api.messages.send(
            peer_id=message.object.peer_id,
            message=f"Общие логи экономики [{new_page}/{max_page}]:\n\n{economy_text}",
            disable_mentions=1, random_id=0, keyboard=keyboard
        )
        return True

    if command == "economyallplus":
        if await get_role(user_id, chat_id) < 9:
            await bot.api.messages.send_message_event_answer(
                event_id=message.object.event_id,
                peer_id=message.object.peer_id,
                user_id=message.object.user_id,
                event_data=json.dumps({"type": "show_snackbar", "text": "Недостаточно прав!"})
            )
            return True

        page = payload.get("page")

        sql.execute("SELECT * FROM economy ORDER BY rowid DESC LIMIT 9999999999999")
        logs = sql.fetchall()

        total = len(logs)
        per_page = MAX_LOGS
        max_page = (total + per_page - 1) // per_page

        async def get_economy_page(page: int):
            start = (page - 1) * per_page
            end = start + per_page
            selected = logs[start:end]
            formatted = []
            for idx, entry in enumerate(selected, start=start + 1):
                u_id, t_id, amount, log_text = entry

                try:
                    u_info = await bot.api.users.get(user_ids=u_id)
                    u_name = f"{u_info[0].first_name} {u_info[0].last_name}"
                except:
                    u_name = str(u_id)

                if t_id:
                    try:
                        t_info = await bot.api.users.get(user_ids=t_id)
                        t_name = f"{t_info[0].first_name} {t_info[0].last_name}"
                        t_display = f"[https://vk.com/id{t_id}|{t_name}]"
                    except:
                        t_display = f"[https://vk.com/id{t_id}|{t_id}]"
                else:
                    t_display = "None"

                a_display = f"{format_number(amount)}$" if amount else "None"
                l_display = log_text if log_text else "—"

                formatted.append(f"{idx}. [https://vk.com/id{u_id}|{u_name}] | Кому: {t_display} | Сколько: {a_display} | Лог: {l_display}")
            return formatted

        new_page = page + 1
        economy_page = await get_economy_page(new_page)
        if len(economy_page) < 1:
            await bot.api.messages.send_message_event_answer(
                event_id=message.object.event_id,
                peer_id=message.object.peer_id,
                user_id=message.object.user_id,
                event_data=json.dumps({"type": "show_snackbar", "text": "Это последняя страница!"})
            )
            return True

        economy_text = "\n\n".join(economy_page)

        keyboard = (
            Keyboard(inline=True)
            .add(Callback("⏪", {"command": "economyAllMinus", "page": new_page}), color=KeyboardButtonColor.NEGATIVE)
            .add(Callback("⏩", {"command": "economyAllPlus", "page": new_page}), color=KeyboardButtonColor.POSITIVE)
        )

        await delete_message(message.group_id, message.object.peer_id, message.object.conversation_message_id)
        await bot.api.messages.send(
            peer_id=message.object.peer_id,
            message=f"Общие логи экономики [{new_page}/{max_page}]:\n\n{economy_text}",
            disable_mentions=1, random_id=0, keyboard=keyboard
        )
        return True        
        
    if command == "infoidplus":
        page = payload.get("page")
        target = payload.get("user")

        if await get_role(user_id, chat_id) < 13:
            await bot.api.messages.send_message_event_answer(
                event_id=message.object.event_id,
                peer_id=message.object.peer_id,
                user_id=message.object.user_id,
                event_data=json.dumps({"type": "show_snackbar", "text": "Недостаточно прав!"})
            )
            return True

        sql.execute("SELECT chat_id FROM chats WHERE owner_id = ?", (target,))
        user_chats = sql.fetchall()
        per_page = 5
        total_pages = (len(user_chats) + per_page - 1) // per_page

        if page >= total_pages:
            await bot.api.messages.send_message_event_answer(
                event_id=message.object.event_id,
                peer_id=message.object.peer_id,
                user_id=message.object.user_id,
                event_data=json.dumps({"type": "show_snackbar", "text": "Это последняя страница!"})
            )
            return True

        start = page * per_page
        end = start + per_page
        page_chats = user_chats[start:end]

        all_chats = []
        for idx, (chat_id_val,) in enumerate(page_chats, start=1):
            try:
                peer_id = 2000000000 + chat_id_val
                info = await bot.api.messages.get_conversations_by_id(peer_ids=peer_id)
                if info.items:
                    chat_title = info.items[0].chat_settings.title
                else:
                    chat_title = "Без названия"
                link = (await bot.api.messages.get_invite_link(peer_id=peer_id, reset=0)).link
            except:
                chat_title = "Не удалось получить"
                link = "Не удалось получить"

            all_chats.append(f"{idx}. {chat_title} | 🆔: {chat_id_val} | 🔗 Ссылка: {link}")

        keyboard = (
            Keyboard(inline=True)
            .add(Callback("Назад", {"command": "infoidMinus", "page": page + 1, "user": target}), color=KeyboardButtonColor.NEGATIVE)
            .add(Callback("Вперёд", {"command": "infoidPlus", "page": page + 1, "user": target}), color=KeyboardButtonColor.POSITIVE)
        )

        await delete_message(message.group_id, message.object.peer_id, message.object.conversation_message_id)
        all_chats_text = "\n".join(all_chats)
        await bot.api.messages.send(
            peer_id=message.object.peer_id,
            message=f"❗ Список бесед [https://vk.com/id{target}|пользователя]:\n(Страница: {page + 1})\n\n{all_chats_text}\n\nВсего бесед: {idx}",
            random_id=0,
            disable_mentions=1,
            keyboard=keyboard
        )        
              
    if command == "alt":
        if await get_role(user_id, chat_id) < 1:
            await bot.api.messages.send_message_event_answer(
                event_id=message.object.event_id,
                peer_id=message.object.peer_id,
                user_id=message.object.user_id,
                event_data=json.dumps({"type": "show_snackbar", "text": "Недостаточно прав!"})
            )
            return True

        commands_levels = {
            1: [
                '\nКоманды модераторов:',
                '/setnick — snick, nick, addnick, ник, сетник, аддник',
                '/removenick —  removenick, clearnick, cnick, рник, удалитьник, снятьник',
                '/getnick — gnick, гник, гетник',
                '/getacc — acc, гетакк, аккаунт, account',
                '/nlist — ники, всеники, nlist, nickslist, nicklist, nicks',
                '/nonick — nonicks, nonicklist, nolist, nnlist, безников, ноникс',
                '/kick — кик, исключить',
                '/warn — пред, варн, pred, предупреждение',
                '/unwarn — унварн, анварн, снятьпред, минуспред',
                '/getwarn — gwarn, getwarns, гетварн, гварн',
                '/warnhistory — historywarns, whistory, историяварнов, историяпредов',
                '/warnlist — warns, wlist, варны, варнлист',
                '/staff — стафф',
                '/statsimsg — статаимсг, statsimage, статакартинка',
                '/reg — registration, regdate, рег, регистрация, датарегистрации',
                '/mute — мьют, мьюте, addmute',
                '/unmute — снятьмьют, анмьют, унмьют',
                '/alt — альт, альтернативные',
                '/getmute -- gmute, гмьют, гетмьют, чекмьют',
                '/mutelist -- mutes, мьюты, мьютлист',
                '/clear -- чистка, очистить, очистка',
                '/getban -- чекбан, гетбан, checkban',
                '/delete -- удалить',
                '/chatid -- чатайди, айдичата'
            ],
            2: [
                '\nКоманды старших модераторов:',
                '/ban — бан, блокировка',
                '/unban -- унбан, снятьбан',
                '/addmoder -- moder',
                '/removerole -- rrole, снятьроль',
                '/zov - зов, вызов',
                '/online - ozov, озов',
                '/onlinelist - olist, олист',
                '/banlist - bans, банлист, баны',
                '/inactive - ilist, inactive'
            ],
            3: [
                '\nКоманды администраторов:',
                '/quiet -- silence, тишина',
                '/skick -- скик, снят',
                '/sban -- сбан',
                '/sunban — сунбан, санбан',
                '/addsenmoder — senmoder',
                '/rnickall -- allrnick, arnick, mrnick',
                '/sremovenick -- srnick',
                '/szov -- serverzov, сзов',
                '/srole -- none',
                '/ssetnick -- ssnick, ссник'
            ],
            4: [
                '\nКоманды старших администраторов:',
                '/addadmin -- admin',
                '/serverinfo -- серверинфо',
                '/filter -- none',
                '/sremoverole -- srrole',
                '/bug -- баг'
            ],
            5: [
                '\nКоманды зам. спец. администраторов:',
                '/addsenadmin -- senadm, addsenadm, senadmin',
                '/sync -- синхронизация, сунс, синхронка',
                '/pin -- закрепить, пин',
                '/unpin -- открепить, унпин',
                '/deleteall -- удалитьвсе',
                '/gsinfo -- none',
                '/gsrnick -- none',
                '/gssnick -- none',
                '/gskick -- none',
                '/gsban -- none',
                '/gsunban -- none'
            ],
            6: [
                '\nКоманды спец. администраторов:',
                '/addzsa -- zsa, зса',
                '/server -- сервер',
                '/settings -- настройки',
                '/clearwarn -- очиститьварны',
                '/title -- none',
                '/antisliv -- антислив'
            ],
            7: [
                '\nСписок команд владельца беседы',
                '/addsa -- sa, са, spec, specadm',
                '/antiflood -- af',
                '/welcometext -- welcome, wtext',
                '/invite -- none',
                '/leave -- none',
                '/editowner -- owner',
                '/защита -- protection',
                '/settingsmute -- настройкимьюта',
                '/setinfo -- установитьинфо',
                '/setrules -- установитьправила',
                '/type -- тип',
                '/gsync -- привязка',
                '/gunsync -- удалитьпривязку',
                '/masskick - mkick',
                '/amnesty -- амнистия',
                '/settingsphoto -- настройкифото'
            ]
        }

        user_role = await get_role(user_id, chat_id)

        commands = []
        for i in commands_levels.keys():
            if i <= user_role:
                for b in commands_levels[i]:
                    commands.append(b)

        level_commands = '\n'.join(commands)

        await bot.api.messages.edit(peer_id=2000000000 + chat_id, message=f"Альтернативные команды\n\n{level_commands}",
                                    conversation_message_id=message.object.conversation_message_id, keyboard=None)
                                                                       
@bot.on.chat_message()
async def on_chat_message(message: Message):
    message_key = (message.peer_id, message.conversation_message_id)
    if message_key in _PROCESSED_MESSAGE_KEYS:
        return True

    _PROCESSED_MESSAGE_KEYS.add(message_key)
    _PROCESSED_MESSAGE_ORDER.append(message_key)
    if len(_PROCESSED_MESSAGE_ORDER) > _PROCESSED_MESSAGE_LIMIT:
        expired_key = _PROCESSED_MESSAGE_ORDER.popleft()
        _PROCESSED_MESSAGE_KEYS.discard(expired_key)

    # Не обрабатываем сообщения от сообществ и других ботов.
    if message.from_id < 0:
        return True

    bot_identifiers = ['!', '+', '/']

    user_id = message.from_id
    chat_id = message.chat_id
    peer_id = message.peer_id
    if await consume_zov_photo(message):
        return True
    # split() без явного разделителя схлопывает несколько пробелов,
    # табы и переносы строк. Иначе в команде вроде "/снять  все"
    # arguments[1] был пустой строкой.
    message_text = message.text or ""
    arguments = message_text.split()
    args = message_text.split()
    arguments_lower = message_text.lower().split()
    args_lower = message_text.lower().split()
    userf = f'[https://vk.com/id{user_id}|{await get_user_name(user_id, chat_id)}]'

    # --- Проверка на бан чата до всего остального ---
    sql.execute("SELECT chat_id FROM banschats WHERE chat_id = ?", (chat_id,))
    if sql.fetchone():
        await message.reply("Эта беседа больше не обслуживается ботом.")
        return True

    # --- Проверка, зарегистрирован ли чат ---
    is_registered = await check_chat(chat_id)
    await add_message_today(user_id=user_id, chat_id=chat_id)

    if is_registered and await check_quit(chat_id):
        if user_id not in OWNER_IDS and await get_role(user_id, chat_id) == 0:
            try:
                await bot.api.messages.delete(
                    group_id=message.group_id, 
                    peer_id=message.peer_id, 
                    delete_for_all=True, 
                    cmids=message.conversation_message_id
                )    
                return True
            except Exception as error:
                print(f"[QUIET (/ТИШИНА)]:", error)
        else:
            pass       

    if is_registered and message.attachments and any(attach.type.value == 'photo' for attach in message.attachments):
        sql.execute("SELECT mode FROM photosettings WHERE chat_id = ?", (chat_id,))
        mode_data = sql.fetchone()
        mode = mode_data[0] if mode_data else 0

        if mode == 1:
            await message.reply(f"В данной беседе «№{chat_id}» запрещено отправлять фотографии!\n\nДанную настройку можно выключить в: «/settingsphoto»")
            await bot.api.messages.delete(
                group_id=message.group_id,
                peer_id=message.peer_id,
                delete_for_all=True,
                cmids=message.conversation_message_id
            )
            return True

    # --- Проверка на запрещённые слова ---
    if is_registered and await get_role(user_id, chat_id) <= 0:
        try:
            sql.execute("SELECT word FROM ban_words")
            banned_words = [row[0].lower() for row in sql.fetchall()]
            text_lower = message.text.lower()
            for word in banned_words:
                if word in text_lower:
                    admin = "bot"
                    reason = "Написание запрещенных слов"
                    mute_time = 30

                    await add_mute(user_id, chat_id, admin, reason, mute_time)

                    keyboard = (
                        Keyboard(inline=True)
                        .add(Callback("Снять мьют", {"command": "unmute", "user": user_id, "chatId": chat_id}), color=KeyboardButtonColor.POSITIVE)
                    )

                    await message.replyLocalizedMessage('mute_is_banwords', {
                        'user': userf
                    })

                    await bot.api.messages.delete(
                        group_id=message.group_id,
                        peer_id=message.peer_id,
                        delete_for_all=True,
                        cmids=message.conversation_message_id
                    )
                    return True
        except Exception as e:
            print(f"[BANWORDS] Ошибка проверки слов: {e}")            

    # --- Проверка мьюта и реакции в зависимости от настроек (только если чат активирован) ---
    if is_registered and await get_mute(user_id, chat_id) and not await checkMute(chat_id, user_id):
        sql.execute("SELECT mode FROM mutesettings WHERE chat_id = ?", (chat_id,))
        mode_data = sql.fetchone()
        mode = mode_data[0] if mode_data else 0

        warns = await get_warns(user_id, chat_id)

        if mode == 1:
            if warns < 3:
                bot_name = "bot"
                reason = "Написание слов в мьюте"
                await warn(chat_id, user_id, bot_name, reason)
                await message.replyLocalizedMessage('mute_is_warn', {
                    'user': userf,
                    'warns': warns                    
                })
                await bot.api.messages.delete(
                    group_id=message.group_id,
                    peer_id=message.peer_id,
                    delete_for_all=True,
                    cmids=message.conversation_message_id
                )
            else:
                try:
                    await bot.api.messages.remove_chat_user(chat_id, user_id)
                    await message.replyLocalizedMessage('limit_warns_kick', {
                        'user': userf
                    })
                    await clear_warns(chat_id, user_id)
                except:
                    await message.replyLocalizedMessage('not_this_kick', {
                        'user': f'[https://vk.com/id{user_id}|пользователя]'
                    })
                    await clear_warns(chat_id, user_id)
        else:
            await bot.api.messages.delete(
                group_id=message.group_id,
                peer_id=message.peer_id,
                delete_for_all=True,
                cmids=message.conversation_message_id
            )

    # Пользователь из чёрного списка не может взаимодействовать с ботом.
    if is_registered:
        sql.execute(
            "SELECT 1 FROM blacklist WHERE user_id = ?",
            (user_id,),
        )
        if sql.fetchone():
            message_text = (message.text or "").lstrip()
            if message_text and message_text[0] in bot_identifiers:
                await message.reply(
                    "Вы находитесь в черном списке бота! Я не буду с вами работать!",
                    disable_mentions=1,
                )
            return True

    # --- Теперь обрабатываем команды (команды доступны всегда) ---
    try:
        command_identifier = arguments[0].strip()[0]
        command = arguments_lower[0][1:]
    except:
        command_identifier = " "
        command = " "

    if command_identifier in bot_identifiers:

        try:
            test_admin = await bot.api.messages.get_conversation_members(peer_id=message.peer_id)
        except:
            await message.replyLocalizedMessage('not_this_admin')            
            return True

        # --- Если чат не активирован, разрешаем только /start ---
        if not is_registered and command not in ['start', 'старт', 'активировать']:
            await message.replyLocalizedMessage('not_this_started')            
            return True

        # ==== Проверка глобального бана ====
        if is_registered:
            sql.execute("SELECT * FROM gbanlist WHERE user_id = ?", (user_id,))
            check_global = sql.fetchone()
            if check_global:
                moderator_id = check_global[1]
                reason_gban = check_global[2]
                datetime_globalban = check_global[3]

                try:
                    resp = await bot.api.users.get(user_ids=user_id)
                    full_name = f"{resp[0].first_name} {resp[0].last_name}"
                except:
                    full_name = str(user_id)

                keyboard = (
                    Keyboard(inline=True)
                    .add(
                        Callback(
                            "Снять бан",
                            {"command": "gunbanpl", "user": user_id, "chatId": chat_id}
                        ),
                        color=KeyboardButtonColor.POSITIVE
                    )
                )

                await message.reply(
                    f"[https://vk.com/id{user_id}|{full_name}] заблокирован(-а) в беседах игроков!\n\n"
                    f"Информация о блокировке:\n[https://vk.com/id{moderator_id}|Модератор] | {reason_gban} | {datetime_globalban}",
                    disable_mentions=1,
                    keyboard=keyboard
                )
                await bot.api.messages.remove_chat_user(chat_id, user_id)
                return True
                
        # ==== Проверка глобального бана ====
        if is_registered and is_gban_chat_type(chat_id):
            sql.execute("SELECT * FROM globalban WHERE user_id = ?", (user_id,))
            check_global = sql.fetchone()
            if check_global:
                moderator_id = check_global[1]
                reason_gban = check_global[2]
                datetime_globalban = check_global[3]

                try:
                    resp = await bot.api.users.get(user_ids=user_id)
                    full_name = f"{resp[0].first_name} {resp[0].last_name}"
                except:
                    full_name = str(user_id)

                keyboard = (
                    Keyboard(inline=True)
                    .add(
                        Callback(
                            "Снять бан",
                            {"command": "gunban", "user": user_id, "chatId": chat_id}
                        ),
                        color=KeyboardButtonColor.POSITIVE
                    )
                )

                await message.reply(
                    f"[https://vk.com/id{user_id}|{full_name}] заблокирован(-а) во всех беседах!\n\n"
                    f"Информация о блокировке:\n[https://vk.com/id{moderator_id}|Модератор] | {reason_gban} | {datetime_globalban}",
                    disable_mentions=1,
                    keyboard=keyboard
                )
                await bot.api.messages.remove_chat_user(chat_id, user_id)
                return True                

        if command in ['start', 'старт', 'активировать']:
            sql.execute(
                "SELECT value FROM bot_settings WHERE key = ?",
                ("activation_whitelist_mode",)
            )
            whitelist_mode_row = sql.fetchone()
            whitelist_mode = bool(int(whitelist_mode_row[0])) if whitelist_mode_row else True
            if whitelist_mode:
                sql.execute(
                    "SELECT 1 FROM bot_whitelist WHERE user_id = ?",
                    (user_id,)
                )
                if sql.fetchone() is None:
                    await message.reply(
                        "Активация бота сейчас доступна только пользователям из вайт-листа.",
                        disable_mentions=1
                    )
                    return True
            if await check_chat(chat_id):
                await message.reply("Бот был ранее активирован в данной беседе!", disable_mentions=1)
                return True
            await new_chat(chat_id, peer_id, user_id)
            await message.reply("Беседа успешно занесена в базу данных!\n\nИспользуйте «/help» для ознакомления списка команд!", disable_mentions=1)
            return True  

        # ---------------- FORM ----------------

        if command in ['id', 'ид', 'getid', 'гетид', 'получитьид', 'giveid']:
            user = int
            if message.reply_message:
                user = message.reply_message.from_id
            elif len(arguments) >= 2 and await getID(arguments[1]):
                user = await getID(arguments[1])
            else:
                user = user_id
            if user < 0:
                await message.replyLocalizedMessage('command_getid_group', {
                        'target': f'[club{abs(user)}|сообщество]',
                        'link': f'https://vk.ru/club{abs(user)}'
                    })
                return True
            await message.replyLocalizedMessage('command_getid_user', {
                        'target': f'[https://vk.com/id{user}|пользователя]',
                        'link': f'https://vk.ru/id{user}'
                    })

        if message.reply_message and message.reply_message.from_id < 0:
            return True
            
      

        # ---------------- OFFER ----------------


        # === Добавление в Чёрный список ===
        if command in ['addblack', 'блеклист', 'чс', 'blackadd', 'addch']:
            if await get_role(user_id, chat_id) < 13:
                await message.replyLocalizedMessage('not_preminisionss')
                return True

            if chat_id == 89:
                await message.replyLocalizedMessage('not_preminisionss') #\n\nВ рамках данного обсуждения не допускается использование команд, не относящихся к работе по тестированию или функционированию системы в целом.", disable_mentions=1)
                return True

            # Определяем пользователя
            target = int
            arg = 0
            if message.reply_message:
                target = message.reply_message.from_id
                arg = 1
            elif message.fwd_messages and message.fwd_messages[0].from_id > 0:
                target = message.fwd_messages[0].from_id
                arg = 1
            elif len(arguments) >= 2 and await getID(arguments[1]):
                target = await getID(arguments[1])
                arg = 2
            else:
                await message.replyLocalizedMessage('select_user')
                return True

            # Проверка — не в ЧС ли уже
            sql.execute("SELECT * FROM blacklist WHERE user_id = ?", (target,))
            if sql.fetchone():
                await message.reply("Данный пользователь уже находится в черном списке бота!", disable_mentions=1)
                return True

            if await equals_roles(user_id, target, chat_id, message) < 2:
                await message.reply("Вы не можете добавить данного пользователя в ЧС!", disable_mentions=1)
                return True

            reason = await get_string(arguments, arg)
            if not reason:
                await message.reply("Укажите причину блокировки!", disable_mentions=1)
                return True

            date_now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

            sql.execute("INSERT INTO blacklist (user_id, moderator_id, reason_gban, datetime_globalban) VALUES (?, ?, ?, ?)",
                        (target, user_id, reason, date_now))
            database.commit()

            await message.reply(f"[https://vk.com/id{user_id}|{await get_user_name(user_id, chat_id)}] добавил [https://vk.com/id{target}|{await get_user_name(target, chat_id)}] в черный список бота", disable_mentions=1)
            await chats_log(user_id=user_id, target_id=target, role=None, log=f"добавил [https://vk.com/id{target}|пользователя] в Чёрный список. Причина: {reason}")            
            return True


        # === Удаление из Чёрного списка ===
        if command in ['unblack', 'убратьчс', 'blackdel', 'unch']:
            if await get_role(user_id, chat_id) < 13:
                await message.replyLocalizedMessage('not_preminisionss')
                return True

            if chat_id == 89:
                await message.replyLocalizedMessage('not_preminisionss') #\n\nВ рамках данного обсуждения не допускается использование команд, не относящихся к работе по тестированию или функционированию системы в целом.", disable_mentions=1)
                return True

            target = int
            if message.reply_message:
                target = message.reply_message.from_id
            elif message.fwd_messages and message.fwd_messages[0].from_id > 0:
                target = message.fwd_messages[0].from_id
            elif len(arguments) >= 2 and await getID(arguments[1]):
                target = await getID(arguments[1])
            else:
                await message.replyLocalizedMessage('select_user')
                return True

            sql.execute("SELECT * FROM blacklist WHERE user_id = ?", (target,))
            if not sql.fetchone():
                await message.reply("Данный пользователь не находится в черном списке бота!", disable_mentions=1)
                return True

            sql.execute("DELETE FROM blacklist WHERE user_id = ?", (target,))
            database.commit()

            await message.reply(f"[https://vk.com/id{user_id}|{await get_user_name(user_id, chat_id)}] удалил [https://vk.com/id{target}|{await get_user_name(target, chat_id)}] из черного списка бота!", disable_mentions=1)
            await chats_log(user_id=user_id, target_id=target, role=None, log=f"удалил [https://vk.com/id{target}|пользователя] из Чёрного списка")            
            return True           
                
        if command in ['логиобщие', 'logs', 'logsmoders', 'логи']:
            if await get_role(user_id, chat_id) < 9:
                await message.replyLocalizedMessage('not_preminisionss')
                return True

            target = None
            if message.reply_message:
                target = message.reply_message.from_id
            elif len(arguments) >= 2 and await getID(arguments[1]):
                target = await getID(arguments[1])

            if target:
                sql.execute("SELECT * FROM logchats WHERE user_id = ? ORDER BY rowid DESC LIMIT 9999999999999", (target,))
                logs = sql.fetchall()

                if not logs:
                    await message.reply(f"У [https://vk.com/id{target}|{await get_user_name(target, chat_id)}] отсутствуют записи в логах модерации.", disable_mentions=1)
                    return True

                total = len(logs)
                per_page = MAX_LOGS
                max_page = (total + per_page - 1) // per_page

                async def get_moders_page(page: int):
                    start = (page - 1) * per_page
                    end = start + per_page
                    selected = logs[start:end]
                    formatted = []
                    for idx, entry in enumerate(selected, start=start + 1):
                        u_id, t_id, amount, log_text = entry

                        try:
                            u_info = await bot.api.users.get(user_ids=u_id)
                            u_name = f"{u_info[0].first_name} {u_info[0].last_name}"
                        except:
                            u_name = str(u_id)

                        if t_id:
                            try:
                                t_info = await bot.api.users.get(user_ids=t_id)
                                t_name = f"{t_info[0].first_name} {t_info[0].last_name}"
                                t_display = f"[https://vk.com/id{t_id}|{t_name}]"
                            except:
                                t_display = f"[https://vk.com/id{t_id}|{t_id}]"
                        else:
                            t_display = "None"

                        a_display = f"{format_number(amount)}$" if amount else "None"
                        l_display = log_text if log_text else "—"

                        formatted.append(f"{idx}. [https://vk.com/id{u_id}|{u_name}] | Кому: {t_display} | Роль: {a_display} | Лог: {l_display}")
                    return formatted

                page = 1
                moders_page = await get_moders_page(page)
                moders_text = "\n\n".join(moders_page)

                keyboard = (
                    Keyboard(inline=True)
                    .add(Callback("⏪", {"command": "modersMinus", "target": target, "page": 1}), color=KeyboardButtonColor.NEGATIVE)
                    .add(Callback("⏩", {"command": "modersPlus", "target": target, "page": 1}), color=KeyboardButtonColor.POSITIVE)
                )

                await message.reply(
                    f"Логи модерации [https://vk.com/id{target}|{await get_user_name(target, chat_id)}] [1/{max_page}]:\n\n{moders_text}",
                    disable_mentions=1, keyboard=keyboard
                )
                return True

            else:
                sql.execute("SELECT * FROM logchats ORDER BY rowid DESC LIMIT 9999999999999")
                logs = sql.fetchall()

                if not logs:
                    await message.reply(f"Логи с действиями модераторов отсутствуют!", disable_mentions=1)
                    return True

                total = len(logs)
                per_page = MAX_LOGS
                max_page = (total + per_page - 1) // per_page

                async def get_moders_page(page: int):
                    start = (page - 1) * per_page
                    end = start + per_page
                    selected = logs[start:end]
                    formatted = []
                    for idx, entry in enumerate(selected, start=start + 1):
                        u_id, t_id, amount, log_text = entry

                        try:
                            u_info = await bot.api.users.get(user_ids=u_id)
                            u_name = f"{u_info[0].first_name} {u_info[0].last_name}"
                        except:
                            u_name = str(u_id)

                        if t_id:
                            try:
                                t_info = await bot.api.users.get(user_ids=t_id)
                                t_name = f"{t_info[0].first_name} {t_info[0].last_name}"
                                t_display = f"[https://vk.com/id{t_id}|{t_name}]"
                            except:
                                t_display = f"[https://vk.com/id{t_id}|{t_id}]"
                        else:
                            t_display = "None"

                        a_display = f"{format_number(amount)}$" if amount else "None"
                        l_display = log_text if log_text else "—"

                        formatted.append(f"{idx}. [https://vk.com/id{u_id}|{u_name}] | Кому: {t_display} | Роль: {a_display} | Лог: {l_display}")
                    return formatted

                page = 1
                moders_page = await get_moders_page(page)
                moders_text = "\n\n".join(moders_page)

                keyboard = (
                    Keyboard(inline=True)
                    .add(Callback("⏪", {"command": "modersAllMinus", "page": 1}), color=KeyboardButtonColor.NEGATIVE)
                    .add(Callback("⏩", {"command": "modersAllPlus", "page": 1}), color=KeyboardButtonColor.POSITIVE)
                )

                await message.reply(
                    f"Общие логи модерации [1/{max_page}]:\n\n{moders_text}",
                    disable_mentions=1, keyboard=keyboard
                )
                return True
                            
            
        # ---------------- BUG ----------------
        if command in ["bug", "баг"]:
            if await get_role(user_id, chat_id) < 4:
                await message.replyLocalizedMessage('not_preminisionss')
                return True
        	
            try:
                user_info = await bot.api.users.get(user_ids=user_id)
                full_name = f"{user_info[0].first_name} {user_info[0].last_name}"
            except:
                full_name = f"id{user_id} (Ошибка)"

            args = message.text.split(maxsplit=1)
            if len(arguments) < 2 or len(args[1]) < 5:
                await message.replyLocalizedMessage('command_bug_min_params')
                return

            offer = args[1]

            ADMIN_ID = PRIMARY_OWNER_ID

            await bot.api.messages.send(
                peer_id=ADMIN_ID,
                random_id=0,
                message=(
                    f"👾 | Баг-трекер:\n"
                    f"1. Пользователь: [https://vk.com/id{user_id}|{full_name}]\n"
                    f"2. Содержимое бага: {offer}"
                )
            )
            
            await chats_log(user_id=user_id, target_id=None, role=None, log=f"подал(-а) баг-репорт с содержанием: «{offer}»")            
            await message.replyLocalizedMessage('command_bug')
            return            

        if command in ['statsimsg', 'статаимсг', 'statsimage', 'статакартинка']:
                user = message.reply_message.from_id if message.reply_message else user_id
                if not message.reply_message and len(arguments) >= 2:
                    target = await getID(arguments[1])
                    if target:
                        user = target
                if user < 0:
                    await message.reply("Нельзя взаимодействовать с сообществом!")
                    return True
                try:
                    image_data = await make_user_stats_image(user, chat_id)
                    with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as image_file:
                        image_file.write(image_data)
                        image_path = image_file.name
                    try:
                        attachment = await upload_stats_image(image_path, peer_id=2000000000 + chat_id)
                        await bot.api.messages.send(
                            peer_id=2000000000 + chat_id,
                            random_id=0,
                            attachment=attachment,
                            keyboard=await stats_view_keyboard(user, user_id, chat_id, image_mode=True),
                        )
                    finally:
                        os.unlink(image_path)
                except Exception as error:
                    import traceback
                    print(f"[statsimsg] Не удалось создать или отправить карточку ({type(error).__name__}): {error}")
                    traceback.print_exc()
                    error_text = (
                        "На хосте не установлен Pillow. Установите зависимости из requirements.txt и пересоберите приложение."
                        if Image is None else "Не удалось создать карточку статистики. Попробуйте позже."
                    )
                    await message.reply(error_text)
                return True

        if command in ['stats', 'стата', 'статистика', 'stata', 'statistic']:
                # Определяем пользователя для показа статистики
                user = int
                if message.reply_message:
                    user = message.reply_message.from_id
                elif len(arguments) >= 2 and await getID(arguments[1]):
                    user = await getID(arguments[1])
                else:
                    user = user_id

                if user < 0:
                    await message.reply("Нельзя взаимодействовать с сообществом!")
                    return True

                reg_data = "-"  # вместо даты регистрации
                role = await get_role(user, chat_id)
                warns = await get_warns(user, chat_id)

                # Получаем ник
                if await is_nick(user, chat_id):
                    nick = await get_user_name(user, chat_id)
                else:
                    nick = "Нет"

                # Получаем имя и фамилию через VK
                try:
                    info = await bot.api.users.get(user_ids=user)
                    name = f"{info[0].first_name} {info[0].last_name}"
                except:
                    name = f"[https://vk.com/id{user}|Не удалось получить имя]"

                messages = await message_stats(user, chat_id)
                msg = await messageslist(user, chat_id)
                msg_do = []
                ms = 0
                for i in msg:
                   ms = ms + 1
                   if ms <= 10: 
                   	msg_do.append(i)
                msg_str = "\n".join(msg_do)
                                                                                 
                # Проверка глобального бана
                sql.execute("SELECT * FROM gbanlist WHERE user_id = ?", (user,))
                gban = sql.fetchone()
                gban_status = "Да" if gban else "Нет"

                # Проверка глобального бана 2
                sql.execute("SELECT * FROM globalban WHERE user_id = ?", (user,))
                gban2 = sql.fetchone()
                globalban = "Да" if gban2 else "Нет"

                # Проверяем, есть ли мьют
                sql.execute(f"SELECT * FROM mutes_{chat_id} WHERE user_id = ?", (user,))
                mute = sql.fetchone()
                mute_status = "Да" if mute else "Нет"

                # --- Проверка банов во всех чатах ---
                sql.execute("SELECT chat_id FROM chats")
                chats_list = sql.fetchall()
                bans = ""
                bans_count = 0
                i = 1
                for c in chats_list:
                    chat_id_check = c[0]
                    try:
                        sql.execute(f"SELECT moder, reason, date FROM bans_{chat_id_check} WHERE user_id = ?", (user,))
                        user_bans = sql.fetchall()
                        if user_bans:
                            bans_count += len(user_bans)
                            for ub in user_bans:
                                mod, reason, date = ub
                                bans += f"{i}) [https://vk.com/id{mod}|Модератор] | {reason} | {date} МСК (UTC+3)\n"
                                i += 1
                    except:
                        continue  # если таблицы нет, пропускаем

                roles = {
                    0: "Пользователь",
                    1: "Модератор",
                    2: "Старший модератор",
                    3: "Администратор",
                    4: "Старший администратор",
                    5: "Зам. спец администратора",
                    6: "Спец администратор",
                    7: "Владелец беседы",
                    9: "Заместитель руководителя",
                    11: "Основной зам. руководителя",
                    13: "Специальный руководитель",
                    14: "Владелец бота",
                    15: "Разработчик бота",
                }

                keyboard = await stats_view_keyboard(user, user_id, chat_id, image_mode=False)

                await message.replyLocalizedMessage('command_stats', {
                        'user': f'[https://vk.com/id{user}|пользователе]',
                        'role': roles.get(role),
                        'bans': bans_count,
                        'gban': globalban,
                        'gbanpl': gban_status,
                        'warns': warns,
                        'mute': mute_status,
                        'nickname': nick,
                        'messages': messages['count'],
                        'last_message': messages['last'],
                        'messages_today': ms,                        
                    }, keyboard=keyboard)
                return True

        if command in ['подписка']:
            if await get_role(user_id, chat_id) < 0:
                await message.reply("Недостаточно прав!", disable_mentions=1)
                return True

            PUB_ID = str(groupid)
            subs = load_json_file(SUBS_FILE)
            user_key = str(user_id)
            if subs.get(user_key):
                await message.reply("Вы уже активировали подписку и получили награду.", disable_mentions=1)
                return True

            try:
                resp = await bot.api.groups.is_member(group_id=PUB_ID, user_id=user_id)
                member = getattr(resp, "member", None)
                if member is None:
                    member = bool(resp)
            except Exception as e:
                print(f"[подписка] is_member error: {e}")
                member = False

            if not member:
                await message.reply("❗ Подпишитесь на сообщество бота.", disable_mentions=1)
                return True

            try:
                await give_money_and_vip_fallback(user_id, 70000, 7)
            except Exception as e:
                print(f"[подписка] reward error: {e}")

            subs[user_key] = {
                "time": datetime.now().isoformat(),
                "reward": {"money": 70000, "vip_days": 7}
            }
            save_json_file(SUBS_FILE, subs)
            await message.reply(f"✅ [https://vk.com/id{user_id}|{await get_user_name(user_id, chat_id)}] вы подписались на сообщество и получили бонус: 70.000$ и VIP на 7 дней.", disable_mentions=1)
            await chats_log(user_id=user_id, target_id=None, role=None, log="получил награду за подписку")
            return True
            
        if command in ['blacklist']:
            if await get_role(user_id, chat_id) < 9:
                await message.reply("Недостаточно прав!", disable_mentions=1)
                return True

            page = 1
            if len(arguments) >= 2 and arguments[-1].isdigit():
                page = int(arguments[-1])

            try:
                sql.execute("SELECT user_id, moderator_id, reason_gban, datetime_globalban FROM blacklist ORDER BY rowid DESC")
                rows = sql.fetchall()
            except Exception as e:
                print(f"[blacklist] DB error: {e}")
                rows = []

            total_items = len(rows)
            page_items, total_pages = paginate_list(rows, page, 20)

            if not page_items:
                await message.reply("Чёрный список пуст.", disable_mentions=1)
                return True

            text = ""
            i = (page-1)*20 + 1
            for r in page_items:
                uid, mod, reason, dt = r
                try:
                    name = await get_user_name(uid, chat_id)
                except:
                    name = str(uid)
                text += f"{i}. [https://vk.com/id{uid}|{name}] | [https://vk.com/id{mod}|Модератор] | Причина: {reason} | {dt}\n"
                i += 1

            kb = make_nav_keyboard("blacklist", page, chat_id)
            await message.reply(f"Список пользователей в черном списке бота (страница {page}/{total_pages}):\n\n{text}", disable_mentions=1, keyboard=kb)
            return True

        if command in ['gbanlist']:
            if await get_role(user_id, chat_id) < 9:
                await message.reply("Недостаточно прав!", disable_mentions=1)
                return True

            page = 1
            if len(arguments) >= 2 and arguments[-1].isdigit():
                page = int(arguments[-1])

            rows = []
            try:
                sql.execute("SELECT user_id, moderator_id, reason_gban, datetime_globalban FROM globalban ORDER BY rowid DESC")
                rows += sql.fetchall()
            except Exception as e:
                print(f"[gbanlist] globalban read error: {e}")

            total_items = len(rows)
            page_items, total_pages = paginate_list(rows, page, 20)

            if not page_items:
                await message.reply("Список пользователей в глобальной блокировке отсутствует!", disable_mentions=1)
                return True

            text = ""
            i = (page-1)*20 + 1
            for r in page_items:
                uid, mod, reason, dt = r
                try:
                    name = await get_user_name(uid, chat_id)
                except:
                    name = str(uid)
                text += f"{i}. [https://vk.com/id{uid}|{name}] | [https://vk.com/id{mod}|Модератор] | Причина: {reason} | {dt}\n"
                i += 1

            kb = make_nav_keyboard("gbanlist", page, chat_id)
            await message.reply(f"Список пользователей в глобальной блокировке (страница {page}/{total_pages}):\n\n{text}", disable_mentions=1, keyboard=kb)
            return True

        if command in ['gbanpllist', 'гбанпллист']:
            if await get_role(user_id, chat_id) < 9:
                await message.replyLocalizedMessage('not_preminisionss')
                return True

            page = 1
            if len(arguments) >= 2 and arguments[-1].isdigit():
                page = max(1, int(arguments[-1]))

            sql.execute(
                "SELECT user_id, moderator_id, reason_gban, datetime_globalban "
                "FROM gbanlist ORDER BY rowid DESC"
            )
            rows = sql.fetchall()
            page_items, total_pages = paginate_list(rows, page, 20)

            if not page_items:
                await message.reply(
                    "Список пользователей в блокировке /gbanpl пуст.",
                    disable_mentions=1,
                )
                return True

            text = []
            start_number = (page - 1) * 20 + 1
            for number, (uid, moderator, reason, date) in enumerate(
                page_items, start=start_number
            ):
                text.append(
                    f"{number}. [https://vk.com/id{uid}|{await get_user_name(uid, chat_id)}] | "
                    f"[https://vk.com/id{moderator}|Модератор] | Причина: {reason} | {date}"
                )

            await message.reply(
                f"Список /gbanpl (страница {page}/{total_pages}):\n\n"
                + "\n".join(text),
                disable_mentions=1,
                keyboard=make_nav_keyboard("gbanpllist", page, chat_id),
            )
            return True
                         
        if command in ["banid", "банчата"]:
            if await get_role(user_id, chat_id) < 13:
                await message.replyLocalizedMessage('not_preminisionss')
                return True

            if chat_id == 89:
                await message.replyLocalizedMessage('not_preminisionss') #\n\nВ рамках данного обсуждения не допускается использование команд, не относящихся к работе по тестированию или функционированию системы в целом.", disable_mentions=1)
                return True

            if len(arguments) < 2:
                await message.reply("Укажите чат!")
                return True

            try:
                target_chat = int(arguments[1])
            except:
                await message.reply("Укажите чат!")
                return True

            sql.execute("SELECT chat_id FROM banschats WHERE chat_id = ?", (target_chat,))
            if sql.fetchone():
                await message.reply("Беседа уже находится в блокировке!")
                return True

            sql.execute("INSERT INTO banschats (chat_id) VALUES (?)", (target_chat,))
            database.commit()
            
            target_peer = 2000000000 + target_chat
            await bot.api.messages.send(
                peer_id=target_peer,
                random_id=0,
                message=(
                    "Эта беседа больше не обслуживается ботом."
                )
            )

            await message.reply(f"[https://vk.com/id{user_id}|{await get_user_name(user_id, chat_id)}] заблокировал(-а) беседу №«{target_chat}»")
            return True

        if command in ["unbanid", "разбанчата"]:
            if await get_role(user_id, chat_id) < 13:
                await message.replyLocalizedMessage('not_preminisionss')
                return True

            if chat_id == 89:
                await message.replyLocalizedMessage('not_preminisionss') #\n\nВ рамках данного обсуждения не допускается использование команд, не относящихся к работе по тестированию или функционированию системы в целом.", disable_mentions=1)
                return True

            if len(arguments) < 2:
                await message.reply("Укажите чат!")
                return True

            try:
                target_chat = int(arguments[-1])
            except:
                await message.reply("Укажите чат!")
                return True

            sql.execute("SELECT chat_id FROM banschats WHERE chat_id = ?", (target_chat,))
            if not sql.fetchone():
                await message.reply("Беседа и так находится в блокировке!")
                return True

            sql.execute("DELETE FROM banschats WHERE chat_id = ?", (target_chat,))
            database.commit()
            
            target_peer = 2000000000 + target_chat
            await bot.api.messages.send(
                peer_id=target_peer,
                random_id=0,
                message=(
                    f"Чат разблокирован в боте!"
                )
            )

            await message.reply(f"[https://vk.com/id{user_id}|{await get_user_name(user_id, chat_id)}] разблокировал(-а) беседу №«{target_chat}»")
            return True


        # === /bugcommand — отправка бага ===
        if command in ['bugcommand', 'багкоманда', 'багкмд', 'bugcmd', 'bagcmd']:
            # Проверка, что команда только в чате ID 23

            # Проверка роли
            if await get_role(user_id, chat_id) < 8:
                await message.reply("Вы не являетесь тестировщиком бота!", disable_mentions=1)
                return True

            # Проверяем наличие текста бага
            bug_text = await get_string(arguments, 1)
            if not bug_text or len(bug_text) < 5:
                await message.reply("⚠️ Укажите описание бага (минимум 5 символов).", disable_mentions=1)
                return True

            # Получаем текущее количество багов пользователя
            sql.execute("SELECT COUNT(*) FROM bugsusers WHERE user_id = ?", (user_id,))
            bug_count = sql.fetchone()[0]

            # Формируем дату/время
            vremya = datetime.now().strftime("%d/%m/%Y %I:%M:%S %p")

            # Добавляем запись
            sql.execute("INSERT INTO bugsusers (user_id, bug, datetime, bug_counts_user) VALUES (?, ?, ?, ?)",
                        (user_id, bug_text, vremya, bug_count + 1))
            database.commit()

            # Отправляем уведомление основному владельцу.
            dev_id = PRIMARY_OWNER_ID
            await bot.api.messages.send(
                peer_id=dev_id,
                random_id=0,
                message=f"👾 | Новый баг-репорт команды от [https://vk.com/id{user_id}|{await get_user_name(user_id, chat_id)}]:\n\n{bug_text}\n\n🕒 {vremya}"
            )

            await message.reply(
                f"[https://vk.com/id{user_id}|{await get_user_name(user_id, chat_id)}], Ваш баг принят!\n\n"
                f"Время подачи бага: {vremya}\n"
                f"Содержание бага — {bug_text}\n"
                f"Вы отправили уже — {bug_count + 1} баг(ов).",
                disable_mentions=1
            )
            return True


        # === /buglist — список всех багов ===
        if command in ['buglist', 'баглист', 'баги']:

            if await get_role(user_id, chat_id) < 8:
                await message.reply("У вас недостаточно прав для просмотра списка багов!", disable_mentions=1)
                return True

            # Получаем все баги пользователя
            sql.execute("SELECT datetime, bug, bug_counts_user FROM bugsusers WHERE user_id = ?", (user_id,))
            user_bugs = sql.fetchall()

            if not user_bugs:
                await message.reply("У вас пока нет подданых багов!", disable_mentions=1)
                return True

            # Формируем список
            bugs_text = ""
            for i, (vremya, bug, count) in enumerate(user_bugs, start=1):
                bugs_text += f"{i}) Время: {vremya} || Баг: {bug}\n"

            total_bugs = user_bugs[-1][2]  # берём последнее значение счётчика

            await message.reply(
                f"❗ | Список ваших поданных багов:\n\n{bugs_text}\n\nВсего багов подано: {total_bugs}",
                disable_mentions=1
            )
            return True            
            
        if command in ["clearchat", "удалитьчат"]:
            if await get_role(user_id, chat_id) < 13:
                await message.replyLocalizedMessage('not_preminisionss')
                return True

            if chat_id == 89:
                await message.replyLocalizedMessage('not_preminisionss') #\n\nВ рамках данного обсуждения не допускается использование команд, не относящихся к работе по тестированию или функционированию системы в целом.", disable_mentions=1)
                return True

            if len(arguments) < 2:
                await message.reply("Укажите чат!")
                return True

            try:
                target_chat = int(arguments[-1])
            except:
                await message.reply("Укажите чат!")
                return True
                
            target_peer = 2000000000 + target_chat
            await bot.api.messages.send(
                peer_id=target_peer,
                random_id=0,
                message=(
                    f"Чат удален из базы данных бота! Работа бота в чате прекращена."
                )
            )

            sql.execute("DELETE FROM chats WHERE chat_id = ?", (target_chat,))
            database.commit()

            await message.reply(f"[https://vk.com/id{user_id}|{await get_user_name(user_id, chat_id)}] удалил(-а) беседу №«{target_chat}»")
            return True
                        
        if command in ['help', 'помощь', 'хелп', 'команды', 'commands']:
            help_role = await get_role(user_id, chat_id)
            await message.reply(
                HELP_USER_TEXT,
                disable_mentions=1,
                keyboard=help_menu_keyboard(user_id, chat_id, help_role)
            )
            await chats_log(
                user_id=user_id,
                target_id=None,
                role=None,
                log="посмотрел(-а) интерактивный список команд"
            )
            return True

            commands_levels = {
                0: [
                    'Команды пользователей:',
                    '/info -- офицальные ресурсы проекта',
                    '/правила — правила чата установленные владельцем беседы',
                    '/правилабота — правила использования бота',
                    '/infobot — официальные ресурсы бота',                    
                    '/stats -- информация о пользователе',
                    '/statsimsg -- статистика пользователя картинкой',
                    '/getid -- узнать оригинальный ID пользователя в ВК',
                    '/q -- выход из текущей беседы',
                ],
                1: [
                    '\nКоманды модераторов:',
                    '/setnick — сменить ник у пользователя',
                    '/removenick — очистить ник у пользователя',
                    '/getnick — проверить ник пользователя',
                    '/getacc — узнать пользователя по нику',
                    '/nlist — просмотреть ники пользователей',
                    '/nonick — пользователи без ников',
                    '/kick — исключить пользователя из беседы',
                    '/warn — выдать предупреждение пользователю',
                    '/unwarn — снять предупреждение пользователю',
                    '/getwarn — информация о активных предупреждениях пользователя',
                    '/warnhistory — информация о всех предупреждениях пользователя',
                    '/warnlist — список пользователей с варном',
                    '/staff — пользователи с ролями',
                    '/mute — замьютить пользователя',
                    '/unmute — размьютить пользователя',
                    '/alt — узнать альтернативные команды',
                    '/getmute -- информация о мьюте пользователя',
                    '/mutelist -- список пользователей с мьютом',
                    '/clear -- очистить сообщения',
                    '/getban -- информация о банах пользователя',
                    '/delete -- удалить сообщение пользователя',
                    '/chatid -- узнать оригинальный айди чата в боте'                    
                ],
                2: [
                    '\nКоманды старших модераторов:',
                    '/ban — заблокировать пользователя в беседе',
                    '/unban -- разблокировать пользователя в беседе',
                    '/addmoder -- выдать пользователю модератора',
                    '/removerole -- забрать роль у пользователя',
                    '/zov -- упомянуть всех пользователей',
                    '/online -- упомянуть пользователей онлайн',
                    '/onlinelist — посмотреть пользователей в онлайн',
                    '/banlist -- посмотреть заблокированных',
                    '/inactivelist -- список неактивных пользователей'
                ],
                3: [
                    '\nСписок команд администраторов:',
                    '/quiet -- Включить выключить режим тишины',
                    '/skick -- исключить пользователя с бесед сетки',
                    '/sban -- заблокировать пользователя в сетке бесед',
                    '/sunban — разбанить пользователя в сетке бесед',
                    '/addsenmoder — выдать права старшего модератора',
                    '/rnickall -- очистить все ники в беседе',
                    '/sremovenick -- очистить ник у пользователя в сетке бесед',
                    '/szov -- вызов участников бесед сетки',
                    '/srole -- выдать права в сетке бесед'
                ],
                4: [
                    '\nСписок команд старших администраторов:',
                    '/addadmin -- выдать права администратора',
                    '/serverinfo -- информация о сервере',
                    '/filter -- фильтр запрещенных слов',
                    '/sremoverole -- забрать роль у пользователя в сетке бесед',
                    '/ssetnick -- установить ник в сетке бесед',
                    '/bug -- отправить баг-трекер разработчику бота'
                ],
                5: [
                    '\nСписок команд зам. спец администратора:',
                    '/addsenadmin -- выдать права старшего администратора',
                    '/sync -- синхронизация с базой данных',
                    '/pin -- закрепить сообщение',
                    '/unpin -- открепить сообщение',
                    '/deleteall -- удалить последние 200 сообщений пользователя',
                    '/gsinfo -- информация о глобальной привязке',
                    '/gsrnick -- очистить ник у пользователя в беседах привязки',
                    '/gssnick -- поставить ник пользователю в беседах привязки',
                    '/gskick -- исключить пользователя с бесед привязки',
                    '/gsban -- заблокировать пользователя в беседах привязки',
                    '/gsunban -- разбанить пользователя в беседах привязки'                    
                ],                
                6: [
                    '\nСписок команд спец. администратора:',
                    '/addzsa -- выдать права зам. спец. администратора',
                    '/server -- привязать беседу к серверу',
                    '/settings -- показать настройки беседы',
                    '/clearwarn -- снять варны всем пользователям',
                    '/title -- изменить название беседы',
                    '/antisliv -- включить систему антислива в беседе'
                ],                
                7: [
                    '\nСписок команд владельца беседы:',
                    '/addsa -- выдать права спец. администратора',
                    '/antiflood -- режим защиты от спама',
                    '/welcometext -- текст приветствия',
                    '/invite -- система добавления пользователей только модераторами',
                    '/leave -- система исключения пользователей при выходе',
                    '/editowner -- передать права владельца беседы',
                    '/masskick -- исключить участников без ролей',
                    '/защита -- защита от сторонних сообществ',
                    '/settingsmute -- включить выдачу варнов за написание сообщений в мьюте',
                    '/setinfo -- установить информацию о официальных ресурсах проекта в «/info»',
                    '/setrules -- установить правила беседы в «/rules»',
                    '/type – изменить тип беседы',
                    '/gsync -- поставить глобальную синхронизацию бесед',
                    '/gunsync – отключить глобальную синхронизацию бесед',
                    '/masskick -- исключить нескольких пользователей',
                    '/amnesty -- амнистия наказаний в чате',
                    '/settingsphoto -- запретить отправку фото в беседу'
                ]
            }

            user_role = await get_role(user_id, chat_id)

            keyboard = None

            commands = []
            for i in commands_levels.keys():
                if i <= user_role:
                    for b in commands_levels[i]:
                        commands.append(b)

            level_commands = '\n'.join(commands)

            await message.reply(f"{level_commands}", disable_mentions=1, keyboard=keyboard)
            await chats_log(user_id=user_id, target_id=None, role=None, log=f"посмотрел(-а) список доступных команд")            

        if command in ['ghelp', 'гхелп', 'глобальныекоманды']:
            user_role = await get_role(user_id, chat_id)
            if user_role < 9:
                await message.replyLocalizedMessage('not_preminisionss')
                return True

            sql.execute("SELECT value FROM bot_settings WHERE key = ?", ("admin_chat_id",))
            admin_chat_row = sql.fetchone()
            if not admin_chat_row or int(admin_chat_row[0]) != chat_id:
                await message.reply(
                    "Команда /ghelp доступна только в установленном админ-чате.",
                    disable_mentions=1
                )
                return True

            global_commands_levels = {
                9: [
                    'Список команд заместителя руководителя:',
                    '/gbanpl -- заблокировать пользователя во всех зарегистрированных беседах',
                    '/gunbanpl -- снять глобальную блокировку во всех беседах',
                    '/gbanpllist -- список пользователей с глобальной блокировкой во всех беседах',
                    '/gban -- заблокировать пользователя во всех беседах',
                    '/gunban -- снять глобальную блокировку во всех беседах',
                    '/логи -- логи модераторских действий',
                    '/gbanlist -- список пользователей в глобальной блокировке',
                    '/blacklist -- список пользователей в черном списке бота'
                ],
                11: [
                    '\nСписок команд основного заместителя руководителя:',
                    '/addzamdirector – выдать права заместителя руководителя',
                    '/setowner – установить владельца беседы',
                    '/gstaff – пользователи с глобальными ролями',
                    '/grrole -- забрать роль (глобальную)'
                ],
                13: [
                    '\nСписок команд специального руководителя:',
                    '/infoid -- группы по айди владельца',
                    '/banid -- забанить группу в боте по чат айди',
                    '/unbanid -- разбанить группу в боте по чат айди',
                    '/say -- сообщение от имени бота',
                    '/addoszamdirector – выдать права основного заместителя руководителя',
                    '/clearchat -- очистить все данные из определенного чата',
                    '/listchats -- список чатов',
                    '/gzov [тип] [текст] -- отправить зов в беседы выбранного типа',
                    '/banwords -- просмотр списка запрещённых слов',
                    '/addbanwords -- добавить запрещённое слово',
                    '/removebanwords -- удалить запрещённое слово',
                    '/addblack -- добавить пользователя в черный список бота',
                    '/unblack -- вынести пользователя из черного списка бота',
                    '/infochat -- информация о беседе по айди',
                    '/zunban -- снять все баны пользователю',
                    '/clearbans -- удалить все блокировки в определенном чате',
                    '/setinfobot -- установить информацию о боте',
                    '/setrulesbot -- установить правила бота',
                    '/news -- отправить новость во все зарегистрированные беседы'
                ],
                14: [
                    '\nСписок команд владельца бота:',
                    '/arrole -- снять все роли в боте',
                    '/админчат -- установить/удалить админ чат',
                    '/adddirector -- выдать права специального руководителя',
                    '/addwhitelist -- выдать вайт-лист',
                    '/delwhitelist -- удалить из вайт-листа',
                    '/whitelist -- посмотреть вайт-лист'
                ],
                15: [
                    '\nСписок команд разработчиков бота:',
                    '/addownerbot -- выдать роль владельца бота',
                    '/adddev -- выдать права разработчика бота'
                ]
            }

            await message.reply(
                GHELP_HOME_TEXT,
                disable_mentions=1,
                keyboard=ghelp_menu_keyboard(user_id, chat_id, user_role)
            )
            await chats_log(
                user_id=user_id,
                target_id=None,
                role=None,
                log="посмотрел(-а) список глобальных команд"
            )
            return True

        if command in ['addwhitelist', 'добавитьвайтлист']:
            if await get_role(user_id, chat_id) < 14:
                await message.replyLocalizedMessage('not_preminisionss')
                return True

            target_user = None
            if message.reply_message:
                target_user = message.reply_message.from_id
            elif message.fwd_messages and message.fwd_messages[0].from_id > 0:
                target_user = message.fwd_messages[0].from_id
            elif len(arguments) >= 2:
                target_user = await getID(arguments[1])

            if not target_user or target_user < 1:
                await message.replyLocalizedMessage('select_user')
                return True

            sql.execute(
                "INSERT OR IGNORE INTO bot_whitelist (user_id, added_by, added_at) "
                "VALUES (?, ?, ?)",
                (target_user, user_id, int(datetime.now().timestamp()))
            )
            was_added = sql.rowcount > 0
            database.commit()

            if not was_added:
                await message.reply(
                    f"[https://vk.com/id{target_user}|{await get_user_name(target_user, chat_id)}] "
                    "уже находится в вайт-листе.",
                    disable_mentions=1
                )
                return True

            await message.reply(
                f"[https://vk.com/id{target_user}|{await get_user_name(target_user, chat_id)}] "
                "добавлен(-а) в вайт-лист и теперь может активировать бота через /start.",
                disable_mentions=1
            )
            await chats_log(
                user_id=user_id,
                target_id=target_user,
                role=None,
                log="добавил(-а) пользователя в вайт-лист бота"
            )
            return True

        if command in ['delwhitelist', 'удалитьвайтлист']:
            if await get_role(user_id, chat_id) < 14:
                await message.replyLocalizedMessage('not_preminisionss')
                return True

            target_user = None
            if message.reply_message:
                target_user = message.reply_message.from_id
            elif message.fwd_messages and message.fwd_messages[0].from_id > 0:
                target_user = message.fwd_messages[0].from_id
            elif len(arguments) >= 2:
                target_user = await getID(arguments[1])

            if not target_user or target_user < 1:
                await message.replyLocalizedMessage('select_user')
                return True

            sql.execute(
                "DELETE FROM bot_whitelist WHERE user_id = ?",
                (target_user,)
            )
            was_deleted = sql.rowcount > 0
            database.commit()

            if not was_deleted:
                await message.reply(
                    f"[https://vk.com/id{target_user}|{await get_user_name(target_user, chat_id)}] "
                    "не находится в вайт-листе.",
                    disable_mentions=1
                )
                return True

            await message.reply(
                f"[https://vk.com/id{target_user}|{await get_user_name(target_user, chat_id)}] "
                "удалён(-а) из вайт-листа.",
                disable_mentions=1
            )
            await chats_log(
                user_id=user_id,
                target_id=target_user,
                role=None,
                log="удалил(-а) пользователя из вайт-листа бота"
            )
            return True

        if command in ['shitelist', 'whitelist', 'вайтлист']:
            if await get_role(user_id, chat_id) < 14:
                await message.replyLocalizedMessage('not_preminisionss')
                return True

            sql.execute(
                "SELECT user_id FROM bot_whitelist ORDER BY added_at, user_id"
            )
            whitelist_users = [int(row[0]) for row in sql.fetchall()]
            if not whitelist_users:
                await message.reply(
                    "Вайт-лист пуст.",
                    disable_mentions=1
                )
                return True

            whitelist_lines = []
            for index, whitelisted_id in enumerate(whitelist_users, start=1):
                whitelist_lines.append(
                    f"{index}. [https://vk.com/id{whitelisted_id}|"
                    f"{await get_user_name(whitelisted_id, chat_id)}]"
                )
            await message.reply(
                "Пользователи в вайт-листе:\n\n" + "\n".join(whitelist_lines),
                disable_mentions=1
            )
            return True

        if command in ['админчат', 'adminchat']:
            if await get_role(user_id, chat_id) < 14:
                await message.replyLocalizedMessage('not_preminisionss')
                return True

            sql.execute("SELECT value FROM bot_settings WHERE key = ?", ("admin_chat_id",))
            admin_chat_row = sql.fetchone()

            if admin_chat_row and int(admin_chat_row[0]) == chat_id:
                sql.execute("DELETE FROM bot_settings WHERE key = ?", ("admin_chat_id",))
                database.commit()
                await message.reply(
                    f"[https://vk.com/id{user_id}|{await get_user_name(user_id, chat_id)}], админ-чат удалён.",
                    disable_mentions=1
                )
                await chats_log(
                    user_id=user_id,
                    target_id=None,
                    role=None,
                    log=f"удалил(-а) админ-чат №{chat_id}"
                )
                return True

            sql.execute(
                "INSERT OR REPLACE INTO bot_settings (key, value) VALUES (?, ?)",
                ("admin_chat_id", str(chat_id))
            )
            database.commit()
            await message.reply(
                f"[https://vk.com/id{user_id}|{await get_user_name(user_id, chat_id)}], беседа №{chat_id} установлена как админ-чат.",
                disable_mentions=1
            )
            await chats_log(
                user_id=user_id,
                target_id=None,
                role=None,
                log=f"установил(-а) админ-чат №{chat_id}"
            )
            return True

        if command in ['snick', 'setnick', 'nick', 'addnick', 'ник', 'сетник', 'аддник']:
            if await get_role(user_id, chat_id) < 1:
                await message.replyLocalizedMessage('not_preminisionss')
                return True

            user = int
            arg = 0
            if message.reply_message:
                user = message.reply_message.from_id
                arg = 1
            elif message.fwd_messages and message.fwd_messages[0].from_id > 0:
                user = message.fwd_messages[0].from_id
                arg = 1
            elif len(arguments) >= 2 and await getID(arguments[1]):
                user = await getID(arguments[1])
                arg = 2
            else:
                await message.replyLocalizedMessage('select_user')
                return True

            if await equals_roles(user_id, user, chat_id, message) == 0:
                await message.replyLocalizedMessage('command_setnick_preminissions')
                return True

            new_nick = await get_string(arguments, arg)
            if not new_nick:
                await message.replyLocalizedMessage('command_setnick_nick')
                return True
            else: await setnick(user, chat_id, new_nick)

            await message.replyLocalizedMessage('command_setnick', {
                        'user': userf,
                        'target': f'[https://vk.com/id{user}|пользователю]',
                        'nick': new_nick
                    })
            await chats_log(user_id=user_id, target_id=user, role=None, log=f"установил(-а) новый ник [https://vk.com/id{user}|пользователю]. Новый ник: {new_nick}")                       

        if command in ['rnick', 'removenick', 'clearnick', 'cnick', 'рник', 'удалитьник', 'снятьник']:
            if await get_role(user_id, chat_id) < 1:
                await message.replyLocalizedMessage('not_preminisionss')
                return True

            user = int
            if message.reply_message: user = message.reply_message.from_id
            elif message.fwd_messages and message.fwd_messages[0].from_id > 0:
                user = message.fwd_messages[0].from_id
            elif len(arguments) >= 2 and await getID(arguments[1]): user = await getID(arguments[1])
            else:
                await message.replyLocalizedMessage('select_user')
                return True

            if await equals_roles(user_id, user, chat_id, message) == 0:
                await message.replyLocalizedMessage('command_removenick_premminisions')
                return True

            await rnick(user, chat_id)
            await message.replyLocalizedMessage('command_removenick', {
                        'user': userf,
                        'target': f'[https://vk.com/id{user}|пользователю]'
                    })
            await chats_log(user_id=user_id, target_id=user, role=None, log=f"удалил(-а) старый ник [https://vk.com/id{user}|пользователю]")            

        if command in ['type', 'тип']:
            if await get_role(user_id, chat_id) < 7:
                await message.replyLocalizedMessage('not_preminisionss')
                return True

            # получаем аргумент (новый тип)
            if len(arguments) < 2:
                # тип не указан, показываем текущий тип
                sql.execute(f"SELECT type FROM chats WHERE chat_id = {chat_id}")
                current_type = sql.fetchone()
                if current_type:
                    type_value = current_type[0]
                    await message.reply(
                        f"Беседа имеет тип: {chat_types.get(type_value, type_value)}\n\n"
                        "Все типы бесед:\n" +
                        "\n".join([f"{k} -- {v}" for k, v in chat_types.items()]),
                        disable_mentions=1
                    )
                return True

            new_type = arguments[1].lower()

            # проверка на валидность
            if new_type not in chat_types:
                await message.reply(
                    "Неверный тип беседы, типы:\n" +
                    "\n".join([f"{k} -- {v}" for k, v in chat_types.items()]),
                    disable_mentions=1
                )
                return True

            # устанавливаем новый тип
            sql.execute(f"UPDATE chats SET type = ? WHERE chat_id = ?", (new_type, chat_id))
            database.commit()

            await message.replyLocalizedMessage('command_settype', {
                        'type': chat_types[new_type]
                    })            
            await chats_log(user_id=user_id, target_id=None, role=None, log=f"установил(-а) новый тип беседы. Новый тип: {chat_types[new_type]}")            
            
        if command in ["settings", "настройки"]:
            if await get_role(user_id, chat_id) < 6:
                await message.replyLocalizedMessage('not_preminisionss')
                return

            # Получаем владельца чата через VK API
            x = await bot.api.messages.get_conversations_by_id(
                peer_ids=peer_id,
                extended=1,
                fields='chat_settings',
                group_id=message.group_id
            )
            x = json.loads(x.json())
            chat_owner = None
            chat_title = None
            for i in x['items']:
                chat_owner = int(i["chat_settings"]["owner_id"])
                chat_title = i["chat_settings"]["title"]

            # Получаем данные из базы по chat_id
            sql.execute(f"SELECT type, in_pull, filter, leave_kick, invite_kick, antiflood FROM chats WHERE chat_id = {chat_id}")
            row = sql.fetchone()
            if row:
                type_value = chat_types.get(row[0], row[0])
                server = await get_current_server(chat_id)
                filter_text = "Включено" if row[2] == 1 else "Выключено"
                leave_text = "Включено" if row[3] == 1 else "Выключено"
                invite_text = "Включено" if row[4] == 1 else "Выключено"
                antiflood_text = "Включено" if row[5] == 1 else "Выключено"
            else:
                type_value = "Общие беседы"
                server = "0"
                filter_text = "Выключено"
                leave_text = "Выключено"
                invite_text = "Выключено"
                antiflood_text = "Выключено"

            await chats_log(user_id=user_id, target_id=None, role=None, log=f"посмотрел(-а) текущие настройки беседы")            
            await message.replyLocalizedMessage('command_settings', {
                        'chat_title': chat_title,
                        'owner': f'[https://vk.com/id{chat_owner}|{await get_user_name(chat_owner, chat_id)}]',
                        'type': type_value,
                        'chat_id': chat_id,
                        'filter': filter_text,
                        'leave': leave_text,
                        'antiflood': antiflood_text,
                        'invite': invite_text,
                        'server': server                                                                                               
                    })            
            return            

        if command in ['gsrnick', 'грник']:
            if await get_role(user_id, chat_id) < 5:
                await message.replyLocalizedMessage('not_preminisionss')
                return True

            gsync_chats = await get_gsync_chats(chat_id)
            if not gsync_chats:
                await message.reply("Беседа не привязана к глобальной связке!", disable_mentions=1)
                return True

            user = int
            if message.reply_message:
                user = message.reply_message.from_id
            elif message.fwd_messages and message.fwd_messages[0].from_id > 0:
                user = message.fwd_messages[0].from_id
            elif len(arguments) >= 2 and await getID(arguments[1]):
                user = await getID(arguments[1])
            else:
                await message.replyLocalizedMessage('select_user')
                return True

            if await equals_roles(user_id, user, chat_id, message) == 0:
                await message.reply("Вы не можете снять ник у данного пользователя!", disable_mentions=1)
                return True

            for i in gsync_chats:
                try:
                    await rnick(user, i)
                except:
                    continue

            await message.reply(f"[https://vk.com/id{user_id}|{await get_user_name(user_id, chat_id)}] убрал ник у [https://vk.com/id{user}|пользователя] во всех беседах глобальной связки.", disable_mentions=1)
            await chats_log(user_id=user_id, target_id=user, role=None, log=f"снял ник [https://vk.com/id{user}|пользователю] во всех беседах глобальной связки")
            return True
            
        if command in ['gssnick', 'гссник']:
            if await get_role(user_id, chat_id) < 5:
                await message.replyLocalizedMessage('not_preminisionss')
                return True

            gsync_chats = await get_gsync_chats(chat_id)
            if not gsync_chats:
                await message.reply("Беседа не привязана к глобальной связке!", disable_mentions=1)
                return True

            user = int
            arg = 0
            if message.reply_message:
                user = message.reply_message.from_id
                arg = 1
            elif message.fwd_messages and message.fwd_messages[0].from_id > 0:
                user = message.fwd_messages[0].from_id
                arg = 1
            elif len(arguments) >= 2 and await getID(arguments[1]):
                user = await getID(arguments[1])
                arg = 2
            else:
                await message.replyLocalizedMessage('select_user')
                return True

            if await equals_roles(user_id, user, chat_id, message) == 0:
                await message.reply("Вы не можете установить ник данному пользователю!", disable_mentions=1)
                return True

            new_nick = await get_string(arguments, arg)
            if not new_nick:
                await message.reply("Укажите ник!", disable_mentions=1)
                return True

            for i in gsync_chats:
                try:
                    await setnick(user, i, new_nick)
                except:
                    continue

            await message.reply(f"[https://vk.com/id{user_id}|{await get_user_name(user_id, chat_id)}] установил ник [https://vk.com/id{user}|пользователю] во всех беседах глобальной связки.\nНовый ник: {new_nick}", disable_mentions=1)
            await chats_log(user_id=user_id, target_id=user, role=None, log=f"установил ник {new_nick} [https://vk.com/id{user}|пользователю] во всех беседах глобальной связки")
            return True

        if command in ['settingsphoto', 'настройкифото']:
            if await get_role(user_id, chat_id) < 7:
                await message.reply("Недостаточно прав!", disable_mentions=1)
                return True

            sql.execute("SELECT * FROM photosettings WHERE chat_id = ?", (chat_id,))
            row = sql.fetchone()
            if row is None:
                sql.execute("INSERT INTO photosettings (chat_id, mode) VALUES (?, ?)", (chat_id, 1))
                database.commit()
                await message.reply(f"[https://vk.com/id{user_id}|{await get_user_name(user_id, chat_id)}], включил(-а) систему удаления фотографий!", disable_mentions=1)
            else:
                new_mode = 0 if row[1] == 1 else 1
                sql.execute("UPDATE photosettings SET mode = ? WHERE chat_id = ?", (new_mode, chat_id))
                database.commit()
                if new_mode == 0:
                    await message.reply(f"[https://vk.com/id{user_id}|{await get_user_name(user_id, chat_id)}], выключил(-а) систему удаления фотографий!", disable_mentions=1)
                else:
                    await message.reply(f"[https://vk.com/id{user_id}|{await get_user_name(user_id, chat_id)}], включил(-а) систему удаления фотографий!", disable_mentions=1)

            return True            


        if command in ['gskick', 'гскик']:
            if await get_role(user_id, chat_id) < 5:
                await message.replyLocalizedMessage('not_preminisionss')
                return True

            gsync_chats = await get_gsync_chats(chat_id)
            if not gsync_chats:
                await message.reply("Беседа не привязана к глобальной связке!", disable_mentions=1)
                return True

            user = int
            reason = None
            if message.reply_message:
                user = message.reply_message.from_id
            elif message.fwd_messages and message.fwd_messages[0].from_id > 0:
                user = message.fwd_messages[0].from_id
            elif len(arguments) >= 2 and await getID(arguments[1]):
                user = await getID(arguments[1])
            else:
                await message.replyLocalizedMessage('select_user')
                return True

            if await equals_roles(user_id, user, chat_id, message) < 2:
                await message.reply("Вы не можете исключить данного пользователя!", disable_mentions=1)
                return True

            for i in gsync_chats:
                try:
                    await bot.api.messages.remove_chat_user(i, user)
                    msg = f"[https://vk.com/id{user_id}|{await get_user_name(user_id, chat_id)}] исключил [https://vk.com/id{user}|{await get_user_name(user, chat_id)}] в беседах глобальной связки!"
                    if reason:
                        msg += f"\nПричина: {reason}"
                    await bot.api.messages.send(peer_id=2000000000 + i, message=msg, disable_mentions=1, random_id=0)
                except:
                    continue

            await message.reply(f"[https://vk.com/id{user_id}|{await get_user_name(user_id, chat_id)}] исключил [https://vk.com/id{user}|пользователя] из всех бесед глобальной связки.", disable_mentions=1)
            await chats_log(user_id=user_id, target_id=user, role=None, log=f"исключил [https://vk.com/id{user}|{await get_user_name(user, chat_id)}] из всех бесед глобальной связки")
            return True

        if command in ['gsban', 'гсбан']:
            if await get_role(user_id, chat_id) < 5:
                await message.replyLocalizedMessage('not_preminisionss')
                return True

            gsync_chats = await get_gsync_chats(chat_id)
            if not gsync_chats:
                await message.reply("Беседа не привязана к глобальной связке!", disable_mentions=1)
                return True

            user = int
            arg = 0
            if message.reply_message:
                user = message.reply_message.from_id
                arg = 1
            elif message.fwd_messages and message.fwd_messages[0].from_id > 0:
                user = message.fwd_messages[0].from_id
                arg = 1
            elif len(arguments) >= 2 and await getID(arguments[1]):
                user = await getID(arguments[1])
                arg = 2
            else:
                await message.replyLocalizedMessage('select_user')
                return True

            if await equals_roles(user_id, user, chat_id, message) < 2:
                await message.reply("Вы не можете заблокировать данного пользователя!", disable_mentions=1)
                return True

            reason = await get_string(arguments, arg)
            if not reason:
                await message.reply("Укажите причину блокировки!", disable_mentions=1)
                return True

            for i in gsync_chats:
                try:
                    await ban(user, user_id, i, reason)
                    await bot.api.messages.remove_chat_user(i, user)
                    msg = f"[https://vk.com/id{user_id}|{await get_user_name(user_id, chat_id)}] исключил [https://vk.com/id{user}|{await get_user_name(user, chat_id)}] в беседах глобальной связки!"
                    if reason:
                        msg += f"\nПричина: {reason}"
                    await bot.api.messages.send(peer_id=2000000000 + i, message=msg, disable_mentions=1, random_id=0)
                except:
                    continue

            await message.reply(f"[https://vk.com/id{user_id}|{await get_user_name(user_id, chat_id)}] заблокировал [https://vk.com/id{user}|пользователя] во всех беседах глобальной связки.\nПричина: {reason}", disable_mentions=1)
            await chats_log(user_id=user_id, target_id=user, role=None, log=f"заблокировал [https://vk.com/id{user}|пользователя] во всех беседах глобальной связки. Причина: {reason}")
            return True            
            
        if command in ['gsunban', 'гсунбан']:
            if await get_role(user_id, chat_id) < 5:
                await message.replyLocalizedMessage('not_preminisionss')
                return True

            gsync_chats = await get_gsync_chats(chat_id)
            if not gsync_chats:
                await message.reply("Беседа не привязана к глобальной связке!", disable_mentions=1)
                return True

            user = int
            if message.reply_message:
                user = message.reply_message.from_id
            elif message.fwd_messages and message.fwd_messages[0].from_id > 0:
                user = message.fwd_messages[0].from_id
            elif len(arguments) >= 2 and await getID(arguments[1]):
                user = await getID(arguments[1])
            else:
                await message.replyLocalizedMessage('select_user')
                return True

            if await equals_roles(user_id, user, chat_id, message) == 0:
                await message.reply("Вы не можете разбанить данного пользователя!", disable_mentions=1)
                return True

            for i in gsync_chats:
                try:
                    await unban(user, i)
                except:
                    continue

            await message.reply(f"[https://vk.com/id{user_id}|{await get_user_name(user_id, chat_id)}] снял блокировку с [https://vk.com/id{user}|пользователя] во всех беседах глобальной связки.", disable_mentions=1)
            await chats_log(user_id=user_id, target_id=user, role=None, log=f"разблокировал [https://vk.com/id{user}|{await get_user_name(user, chat_id)}] во всех беседах глобальной связки")
            return True
            
        if command in ['getacc', 'acc', 'гетакк', 'аккаунт', 'account']:
            if await get_role(user_id, chat_id) < 1:
                await message.replyLocalizedMessage('not_preminisionss')
                return True

            nick = await get_string(arguments, 1)
            if not nick:
                await message.replyLocalizedMessage('commabd_getacc_params')
                return True

            nick_result = await get_acc(chat_id, nick)

            if not nick_result: await message.replyLocalizedMessage('command_getacc_not')
            else:
                info = await bot.api.users.get(nick_result)
                await message.reply(f"Ник {nick} принадлежит [https://vk.com/id{nick_result}|{info[0].first_name} {info[0].last_name}]", disable_mentions=1)
                await chats_log(user_id=user_id, target_id=None, role=None, log=f"посмотрел(-a) кому принадлежит НикНейм «{nick}»")            

        if command in ['getnick', 'gnick', 'гник', 'гетник']:
            if await get_role(user_id, chat_id) < 1:
                await message.replyLocalizedMessage('not_preminisionss')
                return True

            user = 0
            if message.reply_message: user = message.reply_message.from_id
            elif message.fwd_messages and message.fwd_messages[0].from_id > 0:
                user = message.fwd_messages[0].from_id
            elif len(arguments) >= 2 and await getID(arguments[1]): user = await getID(arguments[1])
            else:
                await message.replyLocalizedMessage('select_user')
                return True

            nick = await get_nick(user, chat_id)
            if not nick: await message.replyLocalizedMessage('command_getnick_not')
            else: await message.reply(f"Ник данного [https://vk.com/id{user}|пользователя]: {nick}", disable_mentions=1)
            await chats_log(user_id=user_id, target_id=user, role=None, log=f"посмотрел(-а) текущее имя [https://vk.com/id{user}|пользователя]. Текущий ник: «{nick}»")            

        if command in ['никлист', 'ники', 'всеники', 'nlist', 'nickslist', 'nicklist', 'nicks']:
            if await get_role(user_id, chat_id) < 1:
                await message.replyLocalizedMessage('not_preminisionss')
                return True

            nicks = await nlist(chat_id, 1)
            nick_list = '\n'.join(nicks)
            if nick_list == "": nick_list = "Ники отсутствуют!"

            keyboard = (
                Keyboard(inline=True)
                .add(Callback("⏪", {"command": "nicksMinus", "page": 1, "chatId": chat_id}), color=KeyboardButtonColor.NEGATIVE)
                .add(Callback("Без ников", {"command": "nonicks", "chatId": chat_id}), color=KeyboardButtonColor.PRIMARY)
                .add(Callback("⏩", {"command": "nicksPlus", "page": 1, "chatId": chat_id}), color=KeyboardButtonColor.POSITIVE)
            )

            await message.reply(f"Пользователи с ником [1 страница]:\n{nick_list}\n\nПользователи без ников: «/nonick»", disable_mentions=1, keyboard=keyboard)
            await chats_log(user_id=user_id, target_id=None, role=None, log=f"посмотрел(-а) пользователей с ником")            

        if command in ['nonick', 'nonicks', 'nonicklist', 'nolist', 'nnlist', 'безников', 'ноникс']:
            if await get_role(user_id, chat_id) < 1:
                await message.replyLocalizedMessage('not_preminisionss')
                return True

            nonicks = await nonick(chat_id, 1)
            nonick_list = '\n'.join(nonicks)
            if nonick_list == "": nonick_list = "Пользователи без ников отсутствуют!"

            keyboard = (
                Keyboard(inline=True)
                .add(Callback("⏪", {"command": "nonickMinus", "page": 1, "chatId": chat_id}), color=KeyboardButtonColor.NEGATIVE)
                .add(Callback("С никами", {"command": "nicks", "chatId": chat_id}), color=KeyboardButtonColor.PRIMARY)
                .add(Callback("⏩", {"command": "nonickPlus", "page": 1, "chatId": chat_id}),
                     color=KeyboardButtonColor.POSITIVE)
            )

            await message.reply(f"Пользователи без ников [1]:\n{nonick_list}\n\nПользователи с никами: «/nlist»", disable_mentions=1, keyboard=keyboard)
            await chats_log(user_id=user_id, target_id=None, role=None, log=f"посмотрел(-а) пользователей без ников")            

        if command in ['kick', 'кик', 'исключить']:
            if await get_role(user_id, chat_id) < 1:
                await message.replyLocalizedMessage('not_preminisionss')
                return True

            user = int
            arg = 0
            if message.reply_message:
                user = message.reply_message.from_id
                arg = 1
            elif message.fwd_messages and message.fwd_messages[0].from_id > 0:
                user = message.fwd_messages[0].from_id
                arg = 1
            elif len(arguments) >= 2 and await getID(arguments[1]):
                user = await getID(arguments[1])
                arg = 2
            else:
                await message.replyLocalizedMessage('select_user')
                return True


            if await equals_roles(user_id, user, chat_id, message) < 2:
                await message.replyLocalizedMessage('command_kick_preminisionss')
                return True

            reason = await get_string(arguments, arg)

            try: await bot.api.messages.remove_chat_user(chat_id, user)
            except:
                await message.replyLocalizedMessage('command_kick_not', {
                        'target': f'[https://vk.com/id{user}|пользователя]'
                    })
                return True

            keyboard = (
                Keyboard(inline=True)
                .add(Callback("Очистить", {"command": "clear", "chatId": chat_id, "user": user}), color=KeyboardButtonColor.NEGATIVE)
            )

            if not reason:
                await message.replyLocalizedMessage('command_kick', {
                        'user': f'[https://vk.com/id{user_id}|{await get_user_name(user_id, chat_id)}]',
                        'target': f'[https://vk.com/id{user}|{await get_user_name(user, chat_id)}]'
                    }, keyboard=keyboard)
            else:
                await message.replyLocalizedMessage('command_kick_reason', {
                        'user': f'[https://vk.com/id{user_id}|{await get_user_name(user_id, chat_id)}]',
                        'target': f'[https://vk.com/id{user}|{await get_user_name(user, chat_id)}]',
                        'reason': reason
                    }, keyboard=keyboard)           	
            await chats_log(user_id=user_id, target_id=user, role=None, log=f"исключил(-а) [https://vk.com/id{user}|пользователя] из беседы")            

            await add_punishment(chat_id, user_id)
            if await get_sliv(user_id, chat_id) and await get_role(user_id, chat_id) < 5:
                await roleG(user_id, chat_id, 0)
                await message.reply(
                    f"❗️ Уровень прав [https://vk.com/id{user_id}|пользователя] был снят из-за подозрений в сливе беседы\n\n{await staff_zov(chat_id)}")

        if command in ['warn', 'пред', 'варн', 'pred', 'предупреждение']:
            if await get_role(user_id, chat_id) < 1:
                await message.replyLocalizedMessage('not_preminisionss')
                return True

            user = int
            arg = 0
            if message.reply_message:
                user = message.reply_message.from_id
                arg = 1
            elif message.fwd_messages and message.fwd_messages[0].from_id > 0:
                user = message.fwd_messages[0].from_id
                arg = 1
            elif len(arguments) >= 2 and await getID(arguments[1]):
                user = await getID(arguments[1])
                arg = 2
            else:
                await message.replyLocalizedMessage('select_user')
                return True

            if await equals_roles(user_id, user, chat_id, message) < 2:
                await message.replyLocalizedMessage('command_warn_preminisionss')
                return True

            reason = await get_string(arguments, arg)
            if not reason:
                await message.replyLocalizedMessage('command_warn_select_reason')
                return True

            warns = await warn(chat_id, user, user_id, reason)
            if warns < 3:
                keyboard = (
                    Keyboard(inline=True)
                    .add(Callback("Снять варн", {"command": "unwarn", "user": user, "chatId": chat_id}), color=KeyboardButtonColor.POSITIVE)
                    .add(Callback("Очистить", {"command": "clear", "chatId": chat_id, "user": user}), color=KeyboardButtonColor.NEGATIVE)
                )
                await message.replyLocalizedMessage('command_warn', {
                        'user': f'[https://vk.com/id{user_id}|{await get_user_name(user_id, chat_id)}]',
                        'target': f'[https://vk.com/id{user}|{await get_user_name(user, chat_id)}]',
                        'warns': warns,
                        'reason': reason
                    })                
            else:
                keyboard = (
                    Keyboard(inline=True)
                    .add(Callback("Очистить", {"command": "clear", "chatId": chat_id, "user": user}),color=KeyboardButtonColor.NEGATIVE)
                )
                await message.replyLocalizedMessage('command_warn_end', {
                        'user': f'[https://vk.com/id{user}|Пользователь]',
                        'reason': reason
                    })
                try: await bot.api.messages.remove_chat_user(user, chat_id)
                except Exception as e: print(f'ПРОИЗОШЛА ОШИБКА ПРИ КИКЕ ЮЗЕРА: {user}', e)
                await clear_warns(chat_id, user)

            await add_punishment(chat_id, user_id)
            await chats_log(user_id=user_id, target_id=user, role=None, log=f"выдал(-а) предупреждение [https://vk.com/id{user}|пользователю]. Причина: {reason}, Итого у пользователя: {warns}/3")            
            if await get_sliv(user_id, chat_id) and await get_role(user_id, chat_id) < 5:
                await roleG(user_id, chat_id, 0)
                await message.reply(
                    f"❗️ Уровень прав [https://vk.com/id{user_id}|пользователя] был снят из-за подозрений в сливе беседы\n\n{await staff_zov(chat_id)}")

        if command in ['unwarn', 'унварн', 'анварн', 'снятьпред', 'минуспред']:
            if await get_role(user_id, chat_id) < 1:
                await message.replyLocalizedMessage('not_preminisionss')
                return True

            user = int
            if message.reply_message: user = message.reply_message.from_id
            elif len(arguments) >= 2 and await getID(arguments[1]): user = await getID(arguments[1])
            else:
                await message.replyLocalizedMessage('select_user')
                return True

            if await equals_roles(user_id, user, chat_id, message) < 2:
                await message.replyLocalizedMessage('command_unwarn_preminisionss')
                return True

            if await get_warns(user, chat_id) < 1:
                await message.replyLocalizedMessage('command_warn_null', {
                        'user': f'[https://vk.com/id{user}|пользователя]'
                    })
                return True

            warns = await unwarn(chat_id, user)
            await chats_log(user_id=user_id, target_id=user, role=None, log=f"снял(-а) предупреждение [https://vk.com/id{user}|пользователю]")            
            await message.replyLocalizedMessage('command_unwarn', {            
                        'user': f'[https://vk.com/id{user_id}|{await get_user_name(user_id, chat_id)}]',
                        'target': f'[https://vk.com/id{user}|{await get_user_name(user, chat_id)}]',
                        'warns': warns
                    })
            
        # --- /rules ---
        if command in ['rules', 'правила', 'правилачата']:
            sql.execute("SELECT description FROM rules WHERE chat_id = ?", (chat_id,))
            rules_text = sql.fetchone()

            if not rules_text:
                await message.replyLocalizedMessage('command_rules_not')
                return True

            await message.replyLocalizedMessage('command_rules', {
                        'rules': rules_text[0]
                    })
            return True

        # --- /setrules ---
        if command in ['setrules', 'установитьправила']:
            if await get_role(user_id, chat_id) < 7:
                await message.replyLocalizedMessage('not_preminisionss')
                return True

            text = get_command_text(message)
            if not text:
                await message.replyLocalizedMessage('command_setrules_params')
                return True

            sql.execute("INSERT OR REPLACE INTO rules (chat_id, description) VALUES (?, ?)", (chat_id, text))
            database.commit()

            await message.replyLocalizedMessage('command_setrules', {
                        'user': f'[https://vk.com/id{user_id}|{await get_user_name(user_id, chat_id)}]',
                        'text': text
                    })            
            return True

        if command in ['infoid', 'инфоайди', 'чатыпользователя', 'инфоид']:
                if await get_role(user_id, chat_id) < 13:
                        await message.replyLocalizedMessage('not_preminisionss')
                        return True

                if len(arguments) < 2:
                        await message.replyLocalizedMessage('select_user')
                        return True

                target = await getID(arguments[1])
                if not target:
                        await message.reply("Не удалось определить пользователя.", disable_mentions=1)
                        return True

                sql.execute("SELECT chat_id FROM chats WHERE owner_id = ?", (target,))
                user_chats = sql.fetchall()
                if not user_chats:
                        await message.reply("У пользователя нет зарегистрированных бесед.", disable_mentions=1)
                        return True

                # Берем первую страницу
                page = 1
                per_page = 5
                total_pages = (len(user_chats) + per_page - 1) // per_page
                start = (page - 1) * per_page
                end = start + per_page
                page_chats = user_chats[start:end]

                all_chats = []
                for idx, (chat_id_val,) in enumerate(page_chats, start=1):
                        try:
                                peer_id = 2000000000 + chat_id_val
                                info = await bot.api.messages.get_conversations_by_id(peer_ids=peer_id)
                                if info.items:
                                        chat_title = info.items[0].chat_settings.title
                                else:
                                        chat_title = "Без названия"
                                link = (await bot.api.messages.get_invite_link(peer_id=peer_id, reset=0)).link
                        except:
                                chat_title = "Не удалось получить"
                                link = "Не удалось получить"

                        all_chats.append(f"{idx}. {chat_title} | 🆔: {chat_id_val} | 🔗 Ссылка: {link}")

                all_chats_text = "\n".join(all_chats)
                keyboard = (
                    Keyboard(inline=True)
                    .add(Callback("Назад", {"command": "infoidMinus", "page": 1, "user": target}), color=KeyboardButtonColor.NEGATIVE)
                    .add(Callback("Вперёд", {"command": "infoidPlus", "page": 1, "user": target}), color=KeyboardButtonColor.POSITIVE)
                )

                await message.reply(
                        f"❗ Список бесед [https://vk.com/id{target}|пользователя]:\n(Страница: 1)\n\n{all_chats_text}\n\n🗨️ Всего бесед у пользователя: {idx}",
                        disable_mentions=1,
                        keyboard=keyboard
                )
                return True                

        if command in ['banwords', 'запрещенныеслова', 'banwordlist']:
                if await get_role(user_id, chat_id) < 13:
                        await message.replyLocalizedMessage('not_preminisionss')
                        return True

                sql.execute("SELECT word, creator_id, time FROM ban_words ORDER BY time DESC")
                rows = sql.fetchall()
                if not rows:
                        await message.reply("Запрещённые слова отсутствуют!", disable_mentions=1)
                        return True

                total = len(rows)
                per_page = 5
                max_page = (total + per_page - 1) // per_page

                async def get_words_page(page: int):
                        start = (page - 1) * per_page
                        end = start + per_page
                        formatted = []
                        for i, (word, creator, tm) in enumerate(rows[start:end], start=start + 1):
                                try:
                                        info = await bot.api.users.get(user_ids=creator)
                                        creator_name = f"{info[0].first_name} {info[0].last_name}"
                                except:
                                        creator_name = "Не удалось получить имя"
                                formatted.append(f"{i}. {word} | [https://vk.com/id{creator}|{creator_name}] | Время: {tm}")
                        return formatted

                page = 1 
                page_data = await get_words_page(page)
                page_text = "\n\n".join(page_data)

                keyboard = (
                        Keyboard(inline=True)
                        .add(Callback("⏪", {"command": "banwordsMinus", "page": 1}), color=KeyboardButtonColor.NEGATIVE)
                        .add(Callback("⏩", {"command": "banwordsPlus", "page": 1}), color=KeyboardButtonColor.POSITIVE)
                )

                await message.reply(
                        f"Запрещённые слова (Страница 1):\n\n{page_text}\n\nВсего запрещенных слов: {total}",
                        disable_mentions=1, keyboard=keyboard
                )
                return True
                
        if command in ['addbanwords', 'addword', 'banword']:
                if await get_role(user_id, chat_id) < 13:
                        await message.replyLocalizedMessage('not_preminisionss')
                        return True
                if len(arguments) < 2:
                        await message.reply("Пример: /addbanwords текст")
                        return True

                word = arguments[1].lower()
                time_now = datetime.now().strftime("%I:%M %p")

                sql.execute("SELECT word FROM ban_words WHERE word = ?", (word,))
                if sql.fetchone():
                        await message.reply("Слово уже находиться в списке запрещенных слов!")
                        return True

                sql.execute("INSERT INTO ban_words (word, creator_id, time) VALUES (?, ?, ?)", (word, user_id, time_now))
                database.commit()

                await message.reply(f"[https://vk.com/id{user_id}|{await get_user_name(user_id, chat_id)}] добавил(-а) слово «{word}» в список запрещенных слов!")
                return True

        if command in ['removebanwords', 'unword', 'unbanword']:
                if await get_role(user_id, chat_id) < 13:
                        await message.replyLocalizedMessage('not_preminisionss')
                        return True
                if len(arguments) < 2:
                        await message.reply("Пример: /removebanwords текст")
                        return True

                word = arguments[1].lower()
                sql.execute("SELECT word FROM ban_words WHERE word = ?", (word,))
                if not sql.fetchone():
                        await message.reply("Слово отсутствует в списке запрещенных слов!")
                        return True

                sql.execute("DELETE FROM ban_words WHERE word = ?", (word,))
                database.commit()

                await message.reply(f"[https://vk.com/id{user_id}|{await get_user_name(user_id, chat_id)}] удалил(-а) слово «{word}» из списка запрещенных слов!")
                return True
                
        # --- /info ---
        if command in ['info', 'инфо', 'информация']:
            sql.execute("SELECT description FROM info WHERE chat_id = ?", (chat_id,))
            info_text = sql.fetchone()

            if not info_text:
                await message.replyLocalizedMessage('command_info_not')
                return True

            await message.replyLocalizedMessage('command_info', {
                        'info': info_text[0]
                    })
            return True

            
        # --- /setinfo ---
        if command in ['setinfo', 'установитьинфо']:
            if await get_role(user_id, chat_id) < 7:
                await message.replyLocalizedMessage('not_preminisionss')
                return True

            text = get_command_text(message)
            if not text:
                await message.replyLocalizedMessage('command_setinfo_params')
                return True

            sql.execute("INSERT OR REPLACE INTO info (chat_id, description) VALUES (?, ?)", (chat_id, text))
            database.commit()

            await message.replyLocalizedMessage('command_setinfo', {
                        'user': f'[https://vk.com/id{user_id}|{await get_user_name(user_id, chat_id)}]',
                        'text': text
                    })            
            return True

        if command in ['antisliv', 'антислив']:
            if await get_role(user_id, chat_id) < 6:
                await message.replyLocalizedMessage('not_preminisionss')
                return True

            # Получаем текущее состояние антислива
            current_mode = await get_antisliv(chat_id)
            new_mode = 0 if current_mode == 1 else 1

            # Обновляем состояние
            await antisliv_mode(chat_id, new_mode)

            # Получаем имя пользователя, кто изменил режим
            user_name = await get_user_name(user_id, chat_id)

            # Формируем текст статуса
            if new_mode == 1:
                text = f"[https://vk.com/id{user_id}|{user_name}] включил(-а) систему антислива!"
            else:
                text = f"[https://vk.com/id{user_id}|{user_name}] выключил(-а) систему антислива!"

            await message.replyLocalizedMessage('command_antisliv', {
                        'info': text
                    })            
            return True            
            
        if command in ['clearwarn', 'очиститьварны']:
            if await get_role(user_id, chat_id) < 6:  # доступ с 6 ранга
                await message.replyLocalizedMessage('not_preminisionss')
                return True

            count = await clear_all_warns(chat_id)

            if count == 0:
                await message.replyLocalizedMessage('command_clearwarns_no_users')
            else:
                await message.replyLocalizedMessage('command_clearwarns', {
                        'user': f'[https://vk.com/id{user_id}|{await get_user_name(user_id, chat_id)}]',
                        'count_clear': count
                    })            
                await chats_log(user_id=user_id, target_id=None, role=None, log=f"очистил(-а) варны у {count} пользователей")            

            return True
            
        if command in ['getwarn', 'gwarn', 'getwarns', 'гетварн', 'гварн']:
            if await get_role(user_id, chat_id) < 1:
                await message.replyLocalizedMessage('not_preminisionss')
                return True

            user = int
            if message.reply_message: user = message.reply_message.from_id
            elif message.fwd_messages and message.fwd_messages[0].from_id > 0:
                user = message.fwd_messages[0].from_id
            elif len(arguments) >= 2 and await getID(arguments[1]): user = await getID(arguments[1])
            else:
                await message.replyLocalizedMessage('select_user')
                return True

            warns = await gwarn(user, chat_id)
            string_info = str
            if not warns: string_info = "Активных предупреждений нет!"
            else: string_info = f"[https://vk.com/id{warns['moder']}|Модератор] | {warns['reason']} | {warns['count']}/3 | {warns['time']}"

            keyboard = (
                Keyboard(inline=True)
                .add(Callback("История предупреждений", {"command": "warnhistory", "user": user, "chatId": chat_id}), color=KeyboardButtonColor.PRIMARY)
            )

            await message.replyLocalizedMessage('command_getwarn', {
                        'user': f'[https://vk.com/id{user_id}|{await get_user_name(user_id, chat_id)}]',
                        'target': f'[https://vk.com/id{user}|{await get_user_name(user, chat_id)}]',
                        'warns': warns,
                        'info': string_info
                    }, keyboard=keyboard)
            await chats_log(user_id=user_id, target_id=user, role=None, log=f"посмотрел(-а) активные предупреждения [https://vk.com/id{user}|пользователя]")            

        if command in ['zunban', 'удалитьбаны', 'снятьвсебаны']:
                if await get_role(user_id, chat_id) < 13:
                    await message.replyLocalizedMessage('not_preminisionss')
                    return True

                target = int
                if message.reply_message:
                    target = message.reply_message.from_id
                elif len(arguments) >= 2 and await getID(arguments[1]):
                    target = await getID(arguments[1])
                else:
                    await message.reply("Укажите пользователя!")
                    return True

                sql.execute("SELECT chat_id FROM chats")
                chats_list = sql.fetchall()
                total_removed = 0

                for c in chats_list:
                    chat_id_check = c[0]
                    try:
                        sql.execute(f"DELETE FROM bans_{chat_id_check} WHERE user_id = ?", (target,))
                        removed = sql.rowcount
                        if removed > 0:
                            total_removed += removed
                    except:
                        continue

                database.commit()

                if total_removed > 0:
                    await message.reply(f"[https://vk.com/id{user_id}|{await get_user_name(user_id, chat_id)}] удалил(-а) «{total_removed}» блокировку(-и) у [https://vk.com/id{target}|{await get_user_name(target, chat_id)}]", disable_mentions=1)
                    await chats_log(user_id=user_id, target_id=target, role=None, log=f"снял(-а) все баны [https://vk.com/id{target}|{await get_user_name(target, chat_id)}]")
                else:
                    await message.reply(f"У [https://vk.com/id{target}|пользователя] нет блокировок в чатах!", disable_mentions=1)
                return True                
                
        if command in ['clearbans', 'очиститьбаны']:
            if await get_role(user_id, chat_id) < 13:
                await message.replyLocalizedMessage('not_preminisionss')
                return True

            if len(arguments) < 2 or not arguments[1].isdigit():
                await message.reply("Укажите чат!", disable_mentions=1)
                return True

            target_chat = int(arguments[1])
            table_name = f"bans_{target_chat}"

            sql.execute(f"SELECT user_id FROM {table_name}")
            users = sql.fetchall()

            if not users:
                await message.reply(f"В беседе ID {target_chat} нет активных блокировок!", disable_mentions=1)
                return True

            sql.execute(f"DELETE FROM {table_name}")
            database.commit()

            text_users = ""
            for i, (uid,) in enumerate(users, 1):
                username = await get_user_name(uid, chat_id)
                text_users += f"{i}) [https://vk.com/id{uid}|{await get_user_name(uid, target_chat)}]\n"

            await message.reply(
                f"[https://vk.com/id{user_id}|{await get_user_name(user_id, chat_id)}], снял(-а) блокировки в беседе «{target_chat}»\n\n"
                f"Пользователи у которых были сняты блокировки:\n{text_users}\nВсего блокировок снято: {len(users)}",
                disable_mentions=1
            )
            await chats_log(user_id=user_id, target_id=None, role=None, log=f"очистил(-а) блокировки в {target_chat} ({len(users)})")
            return True

        if command in ['amnesty', 'амнистия']:
            if await get_role(user_id, chat_id) < 7:
                await message.replyLocalizedMessage('not_preminisionss')
                return True

            tables = {
                "mutes": f"mutes_{chat_id}",
                "bans": f"bans_{chat_id}",
                "warns": f"warns_{chat_id}"
            }

            result_text = ""
            total_cleared = {}

            for key, table in tables.items():
                sql.execute(f"SELECT user_id FROM {table}")
                users = sql.fetchall()
                count = len(users)
                total_cleared[key] = count

                sql.execute(f"DELETE FROM {table}")
                database.commit()

                if count > 0:
                    lines = "".join([f"{i+1}. [https://vk.com/id{uid[0]}|{await get_user_name(user_id, chat_id)}]\n" for i, uid in enumerate(users)])
                    result_text += f"Снято {key}: {count}\n| Из них:\n{lines}\n"
                else:
                    result_text += f"Снято {key}: 0\n| Из них: —\n\n"

            await message.replyLocalizedMessage('command_amnesty', {
                        'user': f'[https://vk.com/id{user_id}|{await get_user_name(user_id, chat_id)}]',
                        'result': result_text
                    })            
            await chats_log(user_id=user_id, target_id=None, role=None, log=f"провёл(-а) амнистию в беседе {chat_id}")
            return True                            

        if command in ['warnhistory', 'historywarns', 'whistory', 'историяварнов', 'историяпредов']:
            if await get_role(user_id, chat_id) < 1:
                await message.replyLocalizedMessage('not_preminisionss')
                return True

            user = int
            if message.reply_message: user = message.reply_message.from_id
            elif message.fwd_messages and message.fwd_messages[0].from_id > 0:
                user = message.fwd_messages[0].from_id
            elif len(arguments) >= 2 and await getID(arguments[1]): user = await getID(arguments[1])
            else:
                await message.replyLocalizedMessage('select_user')
                return True

            warnhistory_mass = await warnhistory(user, chat_id)
            if not warnhistory_mass: wh_string = "Предупреждений не было!"
            else: wh_string = '\n'.join(warnhistory_mass)

            keyboard = (
                Keyboard(inline=True)
                .add(Callback("Активные предупреждения", {"command": "activeWarns", "user": user, "chatId": chat_id}), color=KeyboardButtonColor.PRIMARY)
                .add(Callback("Вся информация", {"command": "stats", "user": user, "chatId": chat_id}),color=KeyboardButtonColor.PRIMARY)
            )

            await message.reply(f"Информация о всех предупреждениях [https://vk.com/id{user}|{await get_user_name(user, chat_id)}]\nКоличество предупреждений пользователя: {await get_warns(user, chat_id)}\n\nИнформация о последних 10 предупреждений пользователя:\n{wh_string}", disable_mentions=1, keyboard=keyboard)
            await chats_log(user_id=user_id, target_id=user, role=None, log=f"посмотрел(-а) все предупреждения [https://vk.com/id{user}|пользователя]")            

          
        # ---------------- GIVEALL / РАЗДАЧА ----------------

        if command in ['say', 'сообщение']:
            if await get_role(user_id, chat_id) < 13:
                await message.replyLocalizedMessage('not_preminisionss')
                return True

            if len(arguments) < 2:
                await message.reply("Укажите айди беседы!")
                return True

            # Парсим target_chat из первого аргумента
            try:
                target_chat = int(arguments[1])
            except ValueError:
                await message.reply("Укажите конкретный айди беседы!")
                return True

            # Проверка: если это беседа, прибавляем 2000000000
            if target_chat > 0:
                target_peer = 2000000000 + target_chat
            else:
                target_peer = target_chat

            # Текст сообщения — всё после ID беседы, с сохранением Enter.
            text = get_command_text(message, skipped_arguments=1)
            if not text:
                await message.reply("Укажите текст сообщения!")
                return True

            await ask_zov_image_choice(message, "say", text, str(target_peer))
            return True
            
        # ---------------- GIVE ----------------

        if command in ['getban', 'чекбан', 'гетбан', 'checkban']:
            if await get_role(user_id, chat_id) < 1:
                await message.replyLocalizedMessage('not_preminisionss')
                return True

            # Получаем цель
            target = None
            if message.reply_message:
                target = message.reply_message.from_id
            elif message.fwd_messages and message.fwd_messages[0].from_id > 0:
                target = message.fwd_messages[0].from_id
            elif len(arguments) >= 2 and await getID(arguments[1]):
                target = await getID(arguments[1])
            else:
                await message.replyLocalizedMessage('select_user')
                return True

            # --- Проверка глобальных банов ---
            sql.execute("SELECT * FROM gbanlist WHERE user_id = ?", (target,))
            gbanlist = sql.fetchone()

            sql.execute("SELECT * FROM globalban WHERE user_id = ?", (target,))
            globalban = sql.fetchone()

            if globalban:
                gban_info = (
                    f"[id{globalban[1]}|Модератор] | "
                    f"{globalban[2]} | {globalban[3]} МСК (UTC+3)"
                )
            else:
                gban_info = "отсутствует"

            if gbanlist:
                gbanpl_info = (
                    f"[id{gbanlist[1]}|Модератор] | "
                    f"{gbanlist[2]} | {gbanlist[3]} МСК (UTC+3)"
                )
            else:
                gbanpl_info = "отсутствует"

            globalbans_chats = (
                f"Блокировка во всех беседах — {gban_info}\n"
                f"Блокировка в беседах игроков — {gbanpl_info}"
            )

            # --- Проверка банов во всех чатах ---
            sql.execute("SELECT chat_id FROM chats")
            chats_list = sql.fetchall()
            bans = ""
            count_bans = 0
            i = 1
            for c in chats_list:
                chat_id_check = c[0]
                try:
                    sql.execute(f"SELECT moder, reason, date FROM bans_{chat_id_check} WHERE user_id = ?", (target,))
                    user_bans = sql.fetchall()
                    if user_bans:
                        # Получаем название беседы
                        rel_id = 2000000000 + chat_id_check
                        try:
                            resp = await bot.api.messages.get_conversations_by_id(peer_ids=rel_id)
                            if resp.items:
                                chat_title = resp.items[0].chat_settings.title or "Без названия"
                            else:
                                chat_title = "Без названия"
                        except:
                            chat_title = "Ошибка получения названия"

                        count_bans += 1
                        for ub in user_bans:
                            mod, reason, date = ub
                            bans += f"{i}) {chat_title} | [https://vk.com/id{mod}|Модератор] | {reason} | {date} МСК (UTC+3)\n"
                            i += 1
                except:
                    continue  # если таблицы нет, пропускаем
                                       
            if count_bans == 0:
                bans_chats = "Блокировки в беседах отсутствуют"
            else:
                bans_chats = f"Количество бесед, в которых заблокирован пользователь: {count_bans}\nИнформация о банах пользователя:\n{bans}"

            # --- Итоговое сообщение ---
            await message.replyLocalizedMessage('command_getban', {
                        'target': f'[https://vk.com/id{target}|Пользователь]',
                        'gbans': globalbans_chats,
                        'banschats': bans_chats
                    })

            await chats_log(
                user_id=user_id,
                target_id=target,
                role=None,
                log=f"посмотрел(-а) список блокировок [https://vk.com/id{target}|пользователя]"
            )
            return True
                        






        if command in ['защита', 'protection']:
            if await get_role(user_id, chat_id) < 7:
                await message.reply("Недостаточно прав для использования команды!", disable_mentions=1)
                return True

            sql.execute("SELECT * FROM protection WHERE chat_id = ?", (chat_id,))
            row = sql.fetchone()
            if row is None:
                sql.execute("INSERT INTO protection (chat_id, mode) VALUES (?, ?)", (chat_id, 1))
                database.commit()
                await message.reply(f"[https://vk.com/id{user_id}|{await get_user_name(user_id, chat_id)}], включил(-а) систему защиты от сторонних сообществ!", disable_mentions=1)
            else:
                new_mode = 0 if row[1] == 1 else 1
                sql.execute("UPDATE protection SET mode = ? WHERE chat_id = ?", (new_mode, chat_id))
                database.commit()
                if new_mode == 0:
                    await message.replyLocalizedMessage('command_protection_off')
                else:
                    await message.replyLocalizedMessage('commabd_protection_on')

            return True            
            
        if command in ['settingsmute', 'настройкимьюта']:
            if await get_role(user_id, chat_id) < 7:
                await message.replyLocalizedMessage('not_preminisionss')
                return True

            sql.execute("SELECT * FROM mutesettings WHERE chat_id = ?", (chat_id,))
            row = sql.fetchone()
            if row is None:
                sql.execute("INSERT INTO mutesettings (chat_id, mode) VALUES (?, ?)", (chat_id, 1))
                database.commit()
                await message.reply(f"[https://vk.com/id{user_id}|{await get_user_name(user_id, chat_id)}], включил(-а) систему выдачи варнов в мьюте!", disable_mentions=1)
            else:
                new_mode = 0 if row[1] == 1 else 1
                sql.execute("UPDATE mutesettings SET mode = ? WHERE chat_id = ?", (new_mode, chat_id))
                database.commit()
                if new_mode == 0:
                    await message.replyLocalizedMessage('command_settingsmute_off')
                else:
                    await message.replyLocalizedMessage('command_settingsmute_on')

            return True            







        if command in ['warnlist', 'warns', 'wlist', 'варны', 'варнлист']:
            if await get_role(user_id, chat_id) < 1:
                await message.replyLocalizedMessage('not_preminisionss')
                return True

            warns = await warnlist(chat_id)
            if warns == False: warns_string = "Пользователей с предупреждениями нет!"
            else: warns_string = '\n'.join(warns)

            await message.replyLocalizedMessage('command_warnlist', {
                        'user': f'[https://vk.com/id{user_id}|{await get_user_name(user_id, chat_id)}]',
                        'warns': warns,
                        'info': warns_string
                    })

        if command in ['staff', 'стафф']:
            if await get_role(user_id, chat_id) < 1:
                await message.replyLocalizedMessage('not_preminisionss')
                return True

            staff_mass = await staff(chat_id)

            if staff_mass is None:
                staff_str = "В данной беседе нет пользователей с ролями!"
                await message.reply(staff_str, disable_mentions=1)
                return True
            else:
                moders = '\n'.join(staff_mass['moders']) if staff_mass['moders'] else "Отсутствуют"
                stmoders = '\n'.join(staff_mass['stmoders']) if staff_mass['stmoders'] else "Отсутствуют"
                admins = '\n'.join(staff_mass['admins']) if staff_mass['admins'] else "Отсутствуют"
                stadmins = '\n'.join(staff_mass['stadmins']) if staff_mass['stadmins'] else "Отсутствуют"
                zsa = '\n'.join(staff_mass['zamspecadm']) if staff_mass['zamspecadm'] else "Отсутствуют"
                sa = '\n'.join(staff_mass['specadm']) if staff_mass['specadm'] else "Отсутствуют"

                x = await bot.api.messages.get_conversations_by_id(
                    peer_ids=peer_id,
                    extended=1,
                    fields='chat_settings',
                    group_id=message.group_id
                )
                x = json.loads(x.json())
                for i in x['items']:
                    owner = int(i["chat_settings"]["owner_id"])

                if owner < 1:
                    owner = f"[club{abs(owner)}|Сообщество]"
                else:
                    owner = f"[https://vk.com/id{owner}|Владелец]"

                await message.replyLocalizedMessage('command_staff', {
                        'owner': owner,
                        'sa': sa,
                        'zsa': zsa,
                        'sadm': stadmins,
                        'adm': admins,
                        'smod': stmoders,
                        'moders': moders
                    })
                await chats_log(user_id=user_id, target_id=None, role=None, log=f"посмотрел(-а) список администрации в чате")            
                return True              
                
        if command in ['gstaff', 'гстафф']:
            if await get_role(user_id, chat_id) < 11:
                await message.replyLocalizedMessage('not_preminisionss')
                return True

            sql.execute("SELECT value FROM bot_settings WHERE key = ?", ("admin_chat_id",))
            admin_chat_row = sql.fetchone()
            if not admin_chat_row or int(admin_chat_row[0]) != chat_id:
                await message.reply(
                    "Команда /gstaff доступна только в установленном админ-чате.",
                    disable_mentions=1
                )
                return True

            staff_mass = await staff(chat_id)

            if staff_mass is None:
                staff_str = "В данной беседе нет пользователей с глобальными ролями!"
                await message.reply(staff_str, disable_mentions=1)
                return True
            else:
                moders = '\n'.join(staff_mass['moders']) if staff_mass['moders'] else "Отсутствуют"
                stmoders = '\n'.join(staff_mass['stmoders']) if staff_mass['stmoders'] else "Отсутствуют"
                admins = '\n'.join(staff_mass['admins']) if staff_mass['admins'] else "Отсутствуют"
                stadmins = '\n'.join(staff_mass['stadmins']) if staff_mass['stadmins'] else "Отсутствуют"
                zsa = '\n'.join(staff_mass['zamspecadm']) if staff_mass['zamspecadm'] else "Отсутствуют"
                sa = '\n'.join(staff_mass['specadm']) if staff_mass['specadm'] else "Отсутствуют"
                zamruk = '\n'.join(staff_mass['zamruk']) if staff_mass['zamruk'] else "Отсутствуют"
                oszamruk = '\n'.join(staff_mass['oszamruk']) if staff_mass['oszamruk'] else "Отсутствуют"
                ruk = '\n'.join(staff_mass['ruk']) if staff_mass['ruk'] else "Отсутствуют"
                botowners = '\n'.join(staff_mass['botowners']) if staff_mass['botowners'] else "Отсутствуют"
                dev = '\n'.join(staff_mass['dev']) if staff_mass['dev'] else "Отсутствуют"

                await message.reply(
                    f"🖥️ | Разработчик бота:\n{dev}\n\n"
                    f"👾 | Владелец бота:\n{botowners}\n\n"
                    f"🌟 | Специальные руководители:\n{ruk}\n\n"
                    f"⭐️ | Основные зам. руководителя:\n{oszamruk}\n\n"
                    f"✨ | Заместители руководителя:\n{zamruk}",
                    disable_mentions=1
                )
                await chats_log(user_id=user_id, target_id=None, role=None, log=f"посмотрел(-а) глобальный список администрации в чате")            
                return True                
                

        if command in ['mute', 'мьют', 'мут', 'мьюте', 'addmute']:
            if await get_role(user_id, chat_id) < 1:
                await message.replyLocalizedMessage('not_preminisionss')
                return True

            user = int
            arg = 0
            if message.reply_message:
                user = message.reply_message.from_id
                arg = 2
            elif message.fwd_messages and message.fwd_messages[0].from_id > 0:
                user = message.fwd_messages[0].from_id
                arg = 2
            elif len(arguments) >= 2 and await getID(arguments[1]):
                user = await getID(arguments[1])
                arg = 3
            else:
                await message.replyLocalizedMessage('select_user')
                return True

            if len(arguments) < 4 and arg == 3:
                await message.replyLocalizedMessage('command_mute_params')
                return True

            if len(arguments) < 3 and arg == 2:
                await message.replyLocalizedMessage('command_mute_params')
                return True

            await checkMute(chat_id, user)

            if await equals_roles(user_id, user, chat_id, message) < 2:
                await message.replyLocalizedMessage('command_mute_preminisionss')
                return True

            if await get_mute(user, chat_id):
                await message.replyLocalizedMessage('command_mute_alyready')
                return True

            reason = await get_string(arguments, arg)
            if not reason:
                await message.replyLocalizedMessage('command_mute_not_reason')
                return True

            if arg == 3: mute_time = arguments[2]
            else: mute_time = arguments[1]
            try: mute_time = int(mute_time)
            except:
                await message.replyLocalizedMessage('command_mute_params')
                return True

            if mute_time < 1 or mute_time > 1000:
                await message.replyLocalizedMessage('command_mute_time')
                return True

            await add_mute(user, chat_id, user_id, reason, mute_time)
            await add_mutelog(chat_id, user, user_id, reason, mute_time, "выдан")

            do_time = datetime.now() + timedelta(minutes=mute_time)
            mute_time = str(do_time).split('.')[0]

            keyboard = (
                Keyboard(inline=True)
                .add(Callback("Снять мьют", {"command": "unmute", "user": user, "chatId": chat_id}), color=KeyboardButtonColor.POSITIVE)
                .add(Callback("Очистить", {"command": "clear", "chatId": chat_id, "user": user}), color=KeyboardButtonColor.NEGATIVE)
            )

            await message.replyLocalizedMessage('command_mute', {
                        'user': f'[https://vk.com/id{user_id}|{await get_user_name(user_id, chat_id)}]',
                        'target': f'[https://vk.com/id{user}|{await get_user_name(user, chat_id)}]',
                        'reason': reason,
                        'time_mute': mute_time
                    }, keyboard=keyboard)
            await chats_log(user_id=user_id, target_id=user, role=None, log=f"замьютил(-а) [https://vk.com/id{user}|пользователю]. Мьют выдан до: {mute_time}")            
            await add_punishment(chat_id, user_id)
            if await get_sliv(user_id, chat_id) and await get_role(user_id, chat_id) < 5:
                await roleG(user_id, chat_id, 0)
                await message.reply(
                    f"❗️ Уровень прав [https://vk.com/id{user_id}|пользователя] был снят из-за подозрений в сливе беседы\n\n{await staff_zov(chat_id)}")

        if command in ['unmute', 'снятьмьют', 'анмьют', 'унмьют', 'унмут']:
            if await get_role(user_id, chat_id) < 1:
                await message.replyLocalizedMessage('not_preminisionss')
                return True

            user = int
            if message.reply_message:user = message.reply_message.from_id
            elif len(arguments) >= 2 and await getID(arguments[1]):user = await getID(arguments[1])
            else:
                await message.replyLocalizedMessage('select_user')
                return True

            await checkMute(chat_id, user)

            if await equals_roles(user_id, user, chat_id, message) < 2:
                await message.replyLocalizedMessage('command_unmute_preminisionss')
                return True

            if not await get_mute(user, chat_id):
                await message.replyLocalizedMessage('command_unmute_no')
                return True

            mute_info = await get_mute(user, chat_id)
            await unmute(user, chat_id)
            if mute_info:
                await add_mutelog(chat_id, user, user_id, mute_info['reason'], mute_info['time'], "снят")

            await message.replyLocalizedMessage('command_unmute', {
                        'user': f'[https://vk.com/id{user_id}|{await get_user_name(user_id, chat_id)}]',
                        'target': f'[https://vk.com/id{user}|{await get_user_name(user, chat_id)}]'                       
                    })
            await chats_log(user_id=user_id, target_id=user, role=None, log=f"снял(-а) мьют [https://vk.com/id{user}|пользователю]")           

        if command in ['getmute', 'gmute', 'гмьют', 'гетмьют', 'чекмьют']:
            if await get_role(user_id, chat_id) < 1:
                await message.replyLocalizedMessage('not_preminisionss')
                return True

            user = int
            if message.reply_message:user = message.reply_message.from_id
            elif message.fwd_messages and message.fwd_messages[0].from_id > 0:
                user = message.fwd_messages[0].from_id
            elif len(arguments) >= 2 and await getID(arguments[1]):user = await getID(arguments[1])
            else:
                await message.replyLocalizedMessage('select_user')
                return True

            await checkMute(chat_id, user)

            mute_string = str
            gmute = await get_mute(user, chat_id)
            if not gmute: mute_string = "У пользователя нет мьюта!"
            else:
                do_time = datetime.fromisoformat(gmute['date']) + timedelta(minutes=gmute['time'])
                mute_time = str(do_time).split('.')[0]

                try:
                    int(gmute['moder'])
                    mute_string = f"[https://vk.com/id{gmute['moder']}|Модератор] | {gmute['reason']} | {gmute['date']} | До: {mute_time}"
                except: mute_string = f"Бот | {gmute['reason']} | {gmute['date']} | До: {mute_time}"

            await message.replyLocalizedMessage('command_getmute', {
                        'target': f'[https://vk.com/id{user}|{await get_user_name(user, chat_id)}]',
                        'info': mute_string
                    })
            await chats_log(user_id=user_id, target_id=user, role=None, log=f"посмотрел(-а) историю мьютов [https://vk.com/id{user}|пользователя]")            

        if command in ['mutelist', 'mutes', 'мьюты', 'мьютлист']:
            if await get_role(user_id, chat_id) < 1:
                await message.replyLocalizedMessage('not_preminisionss')
                return True

            mutes = await mutelist(chat_id)
            if not mutes: mutes_str = ""
            else:
                mutes_str = '\n'.join(mutes)

            await message.replyLocalizedMessage('command_mutelist', {
                        'user': f'[https://vk.com/id{user_id}|{await get_user_name(user_id, chat_id)}]',
                        'info': mutes_str
                    })            
            await chats_log(user_id=user_id, target_id=None, role=None, log=f"посмотрел(-а) список замученных в чате")

        if command in ['mutelogs', 'логимьютов']:
            await mutelogs_command(message, arguments, user_id, chat_id, get_role, message.replyLocalizedMessage, getID, sql, datetime, timedelta, chats_log, get_user_name)

        if command in ['clear', 'чистка', 'очистить', 'очистка']:
            if await get_role(user_id, chat_id) < 1:
                await message.replyLocalizedMessage('not_preminisionss')
                return True

            user = int            
            cmid = message.reply_message.conversation_message_id if message.reply_message else None
            user = message.reply_message.from_id if message.reply_message else None
            if message.reply_message: user = message.reply_message.from_id
            elif message.fwd_messages and message.fwd_messages[0].from_id > 0:
                user = message.fwd_messages[0].from_id
            elif len(arguments) >= 2 and await getID(arguments[1]): user = await getID(arguments[1])
            else:
                await message.replyLocalizedMessage('select_user')
                return True

            if await equals_roles(user_id, user, chat_id, message) < 2:
                await message.replyLocalizedMessage('command_clear_preminisionss')
                return True

            await message.replyLocalizedMessage('command_clear', {
                        'user': f'[https://vk.com/id{user_id}|{await get_user_name(user_id, chat_id)}]',
                        'target': f'[https://vk.com/id{user}|{await get_user_name(user, chat_id)}]'
                    })
            
            try: await bot.api.messages.delete(group_id=message.group_id, peer_id=peer_id, delete_for_all=True, cmids=cmid)
            except: pass

            try: await bot.api.messages.delete(group_id=message.group_id, peer_id=peer_id, delete_for_all=True, cmids=message.conversation_message_id)
            except: pass            
            
        if command in ['deleteall', 'удалитьвсе']:
            if await get_role(user_id, chat_id) < 5:
                await message.replyLocalizedMessage('not_preminisionss')
                return True

            # Определяем пользователя (аналогично clear)
            user = int
            if message.reply_message:
                user = message.reply_message.from_id
            elif message.fwd_messages and message.fwd_messages[0].from_id > 0:
                user = message.fwd_messages[0].from_id
            elif len(arguments) >= 2 and await getID(arguments[1]):
                user = await getID(arguments[1])
            else:
                await message.replyLocalizedMessage('select_user')
                return True

            # Проверка ролей (чтоб низший не мог трогать высшего)
            if await equals_roles(user_id, user, chat_id, message) < 2:
                await message.replyLocalizedMessage('command_deleteall_preminisionss')
                return True

            # Получаем последние 200 сообщений из чата
            history = await bot.api.messages.get_history(
                peer_id=2000000000 + chat_id,
                count=200
            )

            # Фильтруем по автору
            cmids = [msg.conversation_message_id for msg in history.items if msg.from_id == user]

            if not cmids:
                await message.replyLocalizedMessage('command_deleteall_no_messages')
                return True

            # Удаляем все найденные
            await bot.api.messages.delete(
                peer_id=2000000000 + chat_id,
                cmids=cmids,
                delete_for_all=True
            )

            await message.replyLocalizedMessage('command_deleteall', {
                        'user': f'[https://vk.com/id{user_id}|{await get_user_name(user_id, chat_id)}]',
                        'target': f'[https://vk.com/id{user}|{await get_user_name(user, chat_id)}]'
                    })            
            await chats_log(user_id=user_id, target_id=user, role=None, log=f"удалил(-а) последнее 200 сообщений [https://vk.com/id{user}|пользователя]")            
            return True

        if command in ['mclear', 'мклиар']:
            if await get_role(user_id, chat_id) < 4:
                await message.replyLocalizedMessage('not_preminisionss')
                return True

            # Определяем пользователя (аналогично clear)
            user = int
            if message.reply_message:
                user = message.reply_message.from_id
            elif message.fwd_messages and message.fwd_messages[0].from_id > 0:
                user = message.fwd_messages[0].from_id
            elif len(arguments) >= 2 and await getID(arguments[1]):
                user = await getID(arguments[1])
            else:
                await message.replyLocalizedMessage('select_user')
                return True

            # Проверка ролей (чтоб низший не мог трогать высшего)
            if await equals_roles(user_id, user, chat_id, message) < 2:
                await message.reply("Вы не можете удалять сообщения этого пользователя!", disable_mentions=1)
                return True

            # Получаем последние 500 сообщений из чата
            history = await bot.api.messages.get_history(
                peer_id=2000000000 + chat_id,
                count=500
            )

            # Фильтруем по автору
            cmids = [msg.conversation_message_id for msg in history.items if msg.from_id == user]

            if not cmids:
                await message.reply("У пользователя нет сообщений в последних 500.", disable_mentions=1)
                return True

            # Удаляем все найденные
            await bot.api.messages.delete(
                peer_id=2000000000 + chat_id,
                cmids=cmids,
                delete_for_all=True
            )

            await message.reply(f"Удалено {len(cmids)} сообщений [https://vk.com/id{user}|пользователя]", disable_mentions=1)
            await chats_log(user_id=user_id, target_id=user, role=None, log=f"удалил(-а) последнее 500 сообщений [https://vk.com/id{user}|пользователя]")            
            return True            

        if command in ['alt', 'альт', 'альтернативные']:
            alt_role = await get_role(user_id, chat_id)
            await message.reply(
                ALT_USER_TEXT,
                disable_mentions=1,
                keyboard=alt_menu_keyboard(user_id, chat_id, alt_role),
            )
            await chats_log(
                user_id=user_id,
                target_id=None,
                role=None,
                log="посмотрел(-а) интерактивный список альтернативных команд",
            )
            return True
        if command in ['pin', 'закрепить', 'пин']:
            if await get_role(user_id, chat_id) < 5:
                await message.replyLocalizedMessage('not_preminisionss')
                return True

            peer_id = chat_id + 2000000000

            if not message.reply_message:
                await message.replyLocalizedMessage('command_pin_replay')
                return True

            try:
                await bot.api.messages.pin(
                    peer_id=peer_id,
                    cmid=message.reply_message.conversation_message_id
                )
                await message.replyLocalizedMessage('command_pin')
                await chats_log(user_id=user_id, target_id=None, role=None, log=f"закрепил(-а) сообщение в чате")            
            except Exception as e:
                await message.replyLocalizedMessage('command_pin_error', {
                        'error': e
                    })            
            return True
            
        if command in ['rulesbot', 'правилабота']:
            sql.execute("SELECT value FROM bot_settings WHERE key = 'rulesbot'")
            rulesbot_row = sql.fetchone()
            if rulesbot_row:
                await message.reply(rulesbot_row[0], disable_mentions=1)
            else:
                await message.replyLocalizedMessage('command_rulesbot')
            await chats_log(user_id=user_id, target_id=None, role=None, log=f"посмотрел(-а) список правил бота")            
            return True

        if command in ['setrulesbot', 'установитьправилабота']:
            if await get_role(user_id, chat_id) < 13:
                await message.replyLocalizedMessage('not_preminisionss')
                return True

            rulesbot_text = get_command_text(message)
            if not rulesbot_text:
                await message.reply("Использование: /setrulesbot <текст>", disable_mentions=1)
                return True

            sql.execute(
                "INSERT OR REPLACE INTO bot_settings (key, value) VALUES ('rulesbot', ?)",
                (rulesbot_text,),
            )
            database.commit()
            await message.reply(
                f"[https://vk.com/id{user_id}|{await get_user_name(user_id, chat_id)}], "
                "правила бота обновлены.",
                disable_mentions=1,
            )
            await chats_log(
                user_id=user_id,
                target_id=None,
                role=None,
                log="обновил(-а) правила бота",
            )
            return True

        if command in ['infobot', 'инфобот', 'информациябота']:
            sql.execute("SELECT value FROM bot_settings WHERE key = 'infobot'")
            infobot_row = sql.fetchone()
            if infobot_row:
                await message.reply(infobot_row[0], disable_mentions=1)
            else:
                await message.replyLocalizedMessage('command_infobot')
            await chats_log(user_id=user_id, target_id=None, role=None, log=f"посмотрел(-а) список информации")            
            return True

        if command in ['setinfobot', 'установитьинфобота']:
            if await get_role(user_id, chat_id) < 13:
                await message.replyLocalizedMessage('not_preminisionss')
                return True

            infobot_text = get_command_text(message)
            if not infobot_text:
                await message.reply("Использование: /setinfobot <текст>", disable_mentions=1)
                return True

            sql.execute(
                "INSERT OR REPLACE INTO bot_settings (key, value) VALUES ('infobot', ?)",
                (infobot_text,),
            )
            database.commit()
            await message.reply(
                f"[https://vk.com/id{user_id}|{await get_user_name(user_id, chat_id)}], "
                "информация о боте обновлена.",
                disable_mentions=1,
            )
            await chats_log(
                user_id=user_id,
                target_id=None,
                role=None,
                log="обновил(-а) информацию о боте",
            )
            return True

        if command in ['q', 'выйти']:
            kick_user = user_id  # кикаем автора команды
            try:
                peer_id_real = 2000000000 + chat_id  # если у тебя chat_id формируется так
                await bot.api.messages.remove_chat_user(chat_id, user_id)
                await message.replyLocalizedMessage('command_q', {
                        'user': userf
                    })
                await chats_log(user_id=user_id, target_id=None, role=None, log=f"вышел(-а) из беседы")            
            except:
                await message.replyLocalizedMessage('command_q', {
                        'user': userf
                    })
                                
        if command in ['unpin', 'открепить', 'унпин']:
            if await get_role(user_id, chat_id) < 5:
                await message.replyLocalizedMessage('not_preminisionss')
                return True

            try:
                peer_id = chat_id + 2000000000
                await bot.api.messages.unpin(peer_id=peer_id)
                await message.replyLocalizedMessage('command_unpin')
                await chats_log(user_id=user_id, target_id=None, role=None, log=f"открепил(-а) сообщение в чате")            
            except Exception as e:
                await message.replyLocalizedMessage('command_unpin_error', {
                        'error': e
                    })            
            return True
            
        if command in ['sync', 'синхронка', 'сунс']:
            if await get_role(user_id, chat_id) < 5:
                await message.replyLocalizedMessage('not_preminisionss')
                return True

            # Простейший отклик
            await message.replyLocalizedMessage('command_sync')
            await chats_log(user_id=user_id, target_id=None, role=None, log=f"синхронизировал(-а) бота с базой данных")            
            return True
            
        if command in ['chatid', 'чатайди', 'айдичата']:
            if await get_role(user_id, chat_id) < 1:
                await message.replyLocalizedMessage('not_preminisionss')
                return True

            # Простейший отклик
            await message.replyLocalizedMessage('command_chatid', {
                        'id': chat_id
                    })
            await chats_log(user_id=user_id, target_id=None, role=None, log=f"посмотрел(-а) оригинальный айди беседы")            
            return True            

        if command in ['gbanpl', 'гбанпл', 'глобалбан']:
            if await get_role(user_id, chat_id) < 9:
                await message.replyLocalizedMessage('not_preminisionss')
                return True

            if chat_id == 89:
                await message.replyLocalizedMessage('not_preminisionss') #\n\nВ рамках данного обсуждения не допускается использование команд, не относящихся к работе по тестированию или функционированию системы в целом.", disable_mentions=1)
                return True

            target = int
            arg = 0
            if message.reply_message:
                target = message.reply_message.from_id
                arg = 1
            elif message.fwd_messages and message.fwd_messages[0].from_id > 0:
                target = message.fwd_messages[0].from_id
                arg = 1
            elif len(arguments) >= 2 and await getID(arguments[1]):
                target = await getID(arguments[1])
                arg = 2
            else:
                await message.replyLocalizedMessage('select_user')
                return True

            # Проверка на существующий глобальный бан
            sql.execute("SELECT * FROM gbanlist WHERE user_id = ?", (target,))
            check = sql.fetchone()
            if check:
                await message.reply("Данный пользователь уже имеет глобальную блокировку!", disable_mentions=1)
                return True
                
            if await equals_roles(user_id, target, chat_id, message) < 2:
                await message.reply("Вы не можете выдать глобальную блокировку данному пользователю!", disable_mentions=1)
                return True

            reason = await get_string(arguments, arg)
            if not reason:
                await message.reply("Укажите причину блокировки!", disable_mentions=1)
                return True

            date_now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

            sql.execute("INSERT INTO gbanlist (user_id, moderator_id, reason_gban, datetime_globalban) VALUES (?, ?, ?, ?)",
                        (target, user_id, reason, date_now))
            # /gbanpl одновременно выдаёт обычный /gban.
            sql.execute("DELETE FROM globalban WHERE user_id = ?", (target,))
            sql.execute(
                "INSERT INTO globalban "
                "(user_id, moderator_id, reason_gban, datetime_globalban) "
                "VALUES (?, ?, ?, ?)",
                (target, user_id, reason, date_now),
            )
            database.commit()

            # /gbanpl действует во всех зарегистрированных беседах.
            sql.execute("SELECT chat_id FROM chats")
            chats = sql.fetchall()
            for c in chats:
                try:
                    await bot.api.messages.remove_chat_user(c[0], target)
                except:
                    pass

            await message.reply(
                f"[https://vk.com/id{user_id}|{await get_user_name(user_id, chat_id)}], "
                f"заблокировал(-а) во всех игровых беседах "
                f"[https://vk.com/id{target}|{await get_user_name(target, chat_id)}]!\n"
                f"Причина: {reason}",
                disable_mentions=1,
            )
            await chats_log(user_id=user_id, target_id=target, role=None, log=f"заблокировал(-а) во всех зарегистрированных беседах [https://vk.com/id{target}|пользователя]. Причина: {reason}")            
            return True

        if command in ['gsync', 'привязка']:
            if await get_role(user_id, chat_id) < 7:
                await message.replyLocalizedMessage('not_preminisionss')
                return True

            # Проверяем, не привязан ли уже чат
            linked = await get_gsync_chats(chat_id)
            if linked:
                await message.replyLocalizedMessage('command_gsync_alyready')
                return True

            # Проверяем, есть ли уже связка у владельца
            sql.execute("SELECT table_name FROM gsync_list WHERE owner_id = ?", (user_id,))
            data = sql.fetchone()

            if not data:
                # создаем новую таблицу
                table_name = f"chats_gsync_{user_id}"
                sql.execute(f"CREATE TABLE IF NOT EXISTS {table_name} (chat_id INTEGER, chat_title TEXT)")
                sql.execute("INSERT INTO gsync_list VALUES (?, ?)", (user_id, table_name))
                database.commit()
            else:
                table_name = data[0]

            # Добавляем текущий чат в связку
            try:
                resp = await bot.api.messages.get_conversations_by_id(peer_ids=2000000000 + chat_id)
                chat_title = resp.items[0].chat_settings.title if resp.items else "Без названия"
            except:
                chat_title = "Без названия"

            sql.execute(f"INSERT INTO {table_name} VALUES (?, ?)", (chat_id, chat_title))
            database.commit()

            await message.replyLocalizedMessage('command_gsync')
            return True
            
        if command in ['gunsync', 'удалитьпривязку']:
            if await get_role(user_id, chat_id) < 7:
                await message.replyLocalizedMessage('not_preminisionss')
                return True

            linked = await get_gsync_table(chat_id)
            if not linked:
                await message.replyLocalizedMessage('command_gunsync_none_privazka')
                return True

            table_name = linked["table"]

            sql.execute(f"DELETE FROM {table_name} WHERE chat_id = ?", (chat_id,))
            database.commit()

            await message.replyLocalizedMessage('command_gunsync')
            return True

        if command in ['gsinfo', 'гсинфо']:
            if await get_role(user_id, chat_id) < 5:
                await message.replyLocalizedMessage('not_preminisionss')
                return True

            gsync_data = await get_gsync_table(chat_id)
            if not gsync_data:
                await message.replyLocalizedMessage('command_gsinfo_none')
                return True

            table_name = gsync_data["table"]
            sql.execute(f"SELECT chat_title FROM {table_name}")
            chats = sql.fetchall()

            chats_text = ""
            i = 1
            for c in chats:
                chats_text += f"{i}. {c[0]}\n"
                i += 1

            await message.reply(
                f"📌 Информация о глобальной привязки беседы:\n"
                f"1️⃣ Количество бесед в глобальной связке: {len(chats)}\n"
                f"2️⃣ Список бесед в привязке:\n{chats_text}",
                disable_mentions=1
            )
            return True            

        if command in ['gunbanpl', 'гунбанпл', 'ungbanpl']:
            if await get_role(user_id, chat_id) < 9:
                await message.replyLocalizedMessage('not_preminisionss')
                return True

            if chat_id == 89:
                await message.replyLocalizedMessage('not_preminisionss') #\n\nВ рамках данного обсуждения не допускается использование команд, не относящихся к работе по тестированию или функционированию системы в целом.", disable_mentions=1)
                return True

            target = int
            if message.reply_message:
                target = message.reply_message.from_id
            elif message.fwd_messages and message.fwd_messages[0].from_id > 0:
                target = message.fwd_messages[0].from_id
            elif len(arguments) >= 2 and await getID(arguments[1]):
                target = await getID(arguments[1])
            else:
                await message.replyLocalizedMessage('select_user')
                return True
               
            if await equals_roles(user_id, target, chat_id, message) < 2:
                await message.reply("Вы не можете разблокировать данного пользователя!", disable_mentions=1)
                return True

            sql.execute("SELECT * FROM gbanlist WHERE user_id = ?", (target,))
            check = sql.fetchone()
            if not check:
                await message.reply("Данный пользователь не имеет глобальной блокировки!", disable_mentions=1)
                return True

            sql.execute("DELETE FROM gbanlist WHERE user_id = ?", (target,))
            sql.execute("DELETE FROM globalban WHERE user_id = ?", (target,))
            database.commit()

            await message.reply(f"[https://vk.com/id{user_id}|{await get_user_name(user_id, chat_id)}], разблокировал(-а) в беседах игроков [https://vk.com/id{target}|{await get_user_name(target, chat_id)}]!", disable_mentions=1)
            await chats_log(user_id=user_id, target_id=target, role=None, log=f"разблокировал(-а) [https://vk.com/id{user}|пользователя] в беседах игроков")                
            return True

#========================             GBAN ================================================            ========================            
        if command in ['gban', 'гбан']:
            if await get_role(user_id, chat_id) < 9:
                await message.replyLocalizedMessage('not_preminisionss')
                return True


            target = int
            arg = 0
            if message.reply_message:
                target = message.reply_message.from_id
                arg = 1
            elif message.fwd_messages and message.fwd_messages[0].from_id > 0:
                target = message.fwd_messages[0].from_id
                arg = 1
            elif len(arguments) >= 2 and await getID(arguments[1]):
                target = await getID(arguments[1])
                arg = 2
            else:
                await message.replyLocalizedMessage('select_user')
                return True

            # Проверка на существующий глобальный бан
            sql.execute("SELECT * FROM globalban WHERE user_id = ?", (target,))
            check = sql.fetchone()
            if check:
                await message.reply("Данный пользователь уже имеет блокировку во всех беседах!", disable_mentions=1)
                return True
                
            if await equals_roles(user_id, target, chat_id, message) < 2:
                await message.reply("Вы не можете выдать блокировку во всех беседах данному пользователю!", disable_mentions=1)
                return True

            reason = await get_string(arguments, arg)
            if not reason:
                await message.reply("Укажите причину блокировки!", disable_mentions=1)
                return True

            date_now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

            sql.execute("INSERT INTO globalban (user_id, moderator_id, reason_gban, datetime_globalban) VALUES (?, ?, ?, ?)",
                        (target, user_id, reason, date_now))
            database.commit()

            # /gban действует только в беседах указанных типов.
            placeholders = ", ".join("?" for _ in GBAN_CHAT_TYPES)
            sql.execute(
                f"SELECT chat_id FROM chats WHERE type IN ({placeholders})",
                tuple(GBAN_CHAT_TYPES),
            )
            chats = sql.fetchall()
            for c in chats:
                try:
                    await bot.api.messages.remove_chat_user(c[0], target)
                except:
                    pass

            await message.reply(
                f"[https://vk.com/id{user_id}|{await get_user_name(user_id, chat_id)}], "
                f"заблокировал(-а) во всех беседах "
                f"[https://vk.com/id{target}|{await get_user_name(target, chat_id)}]!\n"
                f"Причина: {reason}",
                disable_mentions=1,
            )
            await chats_log(user_id=user_id, target_id=target, role=None, log=f"заблокировал(-а) в служебных беседах [https://vk.com/id{target}|пользователя]. Причина: {reason}")            
            return True


        if command in ['gunban', 'ungban']:
            if await get_role(user_id, chat_id) < 8:
                await message.replyLocalizedMessage('not_preminisionss')
                return True


            target = int
            if message.reply_message:
                target = message.reply_message.from_id
            elif message.fwd_messages and message.fwd_messages[0].from_id > 0:
                target = message.fwd_messages[0].from_id
            elif len(arguments) >= 2 and await getID(arguments[1]):
                target = await getID(arguments[1])
            else:
                await message.replyLocalizedMessage('select_user')
                return True
               
            if await equals_roles(user_id, target, chat_id, message) < 2:
                await message.reply("Вы не можете разблокировать данного пользователя!", disable_mentions=1)
                return True

            sql.execute("SELECT * FROM globalban WHERE user_id = ?", (target,))
            check = sql.fetchone()
            if not check:
                await message.reply("Данный пользователь не имеет блокировки во всех беседах!", disable_mentions=1)
                return True

            sql.execute("DELETE FROM globalban WHERE user_id = ?", (target,))
            database.commit()

            await message.reply(f"[https://vk.com/id{user_id}|{await get_user_name(user_id, chat_id)}], разблокировал(-а) во всех беседах [https://vk.com/id{target}|{await get_user_name(target, chat_id)}]!", disable_mentions=1)
            await chats_log(user_id=user_id, target_id=target, role=None, log=f"разблокировал(-а) [https://vk.com/id{user}|пользователя] во всех беседах")                
            return True            

        if command in ["infochat", "инфочат"]:
                if await get_role(user_id, chat_id) < 13:
                    await message.replyLocalizedMessage('not_preminisionss')
                    return True

                if len(arguments) < 2:
                    await message.reply("Использование: /infochat 12")
                    return True

                try:
                    chat_target = int(arguments[1])
                    peer_id = 2000000000 + chat_target
                except:
                    await message.reply("Неверный ID беседы!")
                    return True

                try:
                    # Получаем информацию о беседе
                    response = await bot.api.messages.get_conversations_by_id(peer_ids=peer_id)
                    if not response.items:
                        await message.reply("Беседа не найдена!")
                        return True

                    chat_data = response.items[0]
                    chat_settings = chat_data.chat_settings
                    title = chat_settings.title if chat_settings.title else "Без названия"
                    peoples = chat_settings.members_count or 0
                    active_ids = chat_settings.active_ids or []
                except Exception as e:
                    print(f"[INFOCHAT] Ошибка при получении информации: {e}")
                    title = "Не удалось получить"
                    peoples = "Не удалось получить"
                    active_ids = []

                try:
                    sql.execute("SELECT owner_id FROM chats WHERE chat_id = ?", (chat_target,))
                    chat_db = sql.fetchone()
                    owner_id = chat_db[0] if chat_db else "Не удалось получить"
                except Exception as e:
                    print(f"[INFOCHAT] Ошибка при обращении к БД: {e}")
                    owner_id = "Не удалось получить"

                # Получаем ссылку на чат
                try:
                    link_response = await bot.api.messages.get_invite_link(peer_id=peer_id, reset=0)
                    link = link_response.link
                except Exception as e:
                    print(f"[INFOCHAT] Ошибка при получении ссылки: {e}")
                    link = "Не удалось получить"

                # Получаем участников и админов
                all_peoples = ""
                all_admins = ""
                try:
                    members = await bot.api.messages.get_conversation_members(peer_id=peer_id)
                    all_users = members.profiles
                    all_admin_ids = [x.member_id for x in members.items if getattr(x, "is_admin", False)]

                    i = 1
                    for user in all_users:
                        all_peoples += f"{i}. [https://vk.com/id{user.id}|{user.first_name} {user.last_name}]\n"
                        i += 1

                    admins_count = len(all_admin_ids)
                    j = 1
                    for uid in all_admin_ids:
                        all_admins += f"{j}. [https://vk.com/id{uid}|{await get_user_name(uid, chat_id)}]\n"
                        j += 1

                except Exception as e:
                    print(f"[INFOCHAT] Ошибка при получении участников: {e}")
                    all_peoples = "Не удалось получить"
                    all_admins = "Не удалось получить"
                    admins_count = "Не удалось получить"

                # Проверка статуса (пока без колонки banned)
                status = "🟢 Чат активен и успешно работает"

                # Формируем текст
                text = (
                    f"📋 Информация о беседе №{chat_target}\n\n"
                    f"👑 Владелец беседы: [https://vk.com/id{owner_id}|{await get_user_name(owner_id, chat_id)}]\n"
                    f"💬 Название чата: {title}\n"
                    f"👥 Количество участников: {peoples}\n"
                    f"📃 Из них:\n{all_peoples}\n"
                    f"🛡 Количество администраторов: {admins_count}\n"
                    f"📃 Из них:\n{all_admins}\n"
                    f"🔗 Ссылка на чат: {link}\n"
                    f"⚙️ Статус беседы: {status}"
                )

                await message.reply(text, disable_mentions=1)
                return True                
           
        if command in ['listchats', 'листчатов', 'списокбесед']:
                if await get_role(user_id, chat_id) < 13:
                        await message.replyLocalizedMessage('not_preminisionss')
                        return True

                sql.execute("SELECT chat_id, owner_id FROM chats ORDER BY chat_id ASC")
                all_rows = sql.fetchall()
                if not all_rows:
                        await message.reply("Список чатов пуст!", disable_mentions=1)
                        return True

                total = len(all_rows)
                per_page = 20
                max_page = (total + per_page - 1) // per_page

                async def get_chats_page(page: int):
                        start = (page - 1) * per_page
                        end = start + per_page
                        selected = all_rows[start:end]
                        formatted = []
                        for idx, (chat_id_row, owner_id) in enumerate(selected, start=start + 1):
                                rel_id = 2000000000 + chat_id_row
                                try:
                                        resp = await bot.api.messages.get_conversations_by_id(peer_ids=rel_id)
                                        if resp.items:
                                                chat_title = resp.items[0].chat_settings.title or "Без названия"
                                        else:
                                                chat_title = "Без названия"
                                except:
                                        chat_title = "Ошибка получения названия"

                                try:
                                        link_resp = await bot.api.messages.get_invite_link(peer_id=rel_id, reset=0)
                                        chat_link = link_resp.link
                                except:
                                        chat_link = "Ошибка"

                                try:
                                        owner_info = await bot.api.users.get(user_ids=owner_id)
                                        owner_name = f"{owner_info[0].first_name} {owner_info[0].last_name}"
                                except:
                                        owner_name = "Не удалось получить имя"

                                formatted.append(
                                        f"{idx}) {chat_id_row} | {chat_title} | [https://vk.com/id{owner_id}|{owner_name}] | [{chat_link}|Ссылка на чат]"
                                )
                        return formatted

                page = 1
                chats_page = await get_chats_page(page)
                chats_text = "\n".join(chats_page)
                if not chats_text:
                        chats_text = "Беседы отсутствуют!"

                keyboard = (
                        Keyboard(inline=True)
                        .add(Callback("⏪", {"command": "chatsMinus", "page": 1}), color=KeyboardButtonColor.NEGATIVE)
                        .add(Callback("⏩", {"command": "chatsPlus", "page": 1}), color=KeyboardButtonColor.POSITIVE)
                )

                await message.reply(
                        f"Список зарегистрированных чатов [1 страница]:\n"
                        f"{chats_text}",
                        disable_mentions=1, keyboard=keyboard
                )
                await chats_log(user_id=user_id, target_id=None, role=None, log="посмотрел(-а) список зарегистрированных бесед")
                return True                

        if command in ['title']:
            if await get_role(user_id, chat_id) < 6:
                await message.replyLocalizedMessage('not_preminisionss')
                return True

            # Проверяем, что указано название
            if len(arguments) < 2:
                await message.replyLocalizedMessage('command_title_params')
                return True

            new_title = " ".join(arguments[1:])
            try:
                await bot.api.messages.edit_chat(chat_id=chat_id, title=new_title)
                await message.replyLocalizedMessage('command_title', {
                        'title': new_title
                    })            
                await chats_log(user_id=user_id, target_id=None, role=None, log=f"изменил(-а) название чата на {new_title}")            
            except Exception as e:
                await message.replyLocalizedMessage('command_title_error', {
                        'error': e
                    })            
            return True
                       
        if command in ['ban', 'бан', 'блокировка']:
            if await get_role(user_id, chat_id) < 2:
                await message.replyLocalizedMessage('not_preminisionss')
                return True


            user = int
            arg = 0
            if message.reply_message:
                user = message.reply_message.from_id
                arg = 1
            elif message.fwd_messages and message.fwd_messages[0].from_id > 0:
                user = message.fwd_messages[0].from_id
                arg = 1
            elif len(arguments) >= 2 and await getID(arguments[1]):
                user = await getID(arguments[1])
                arg = 2
            else:
                await message.replyLocalizedMessage('select_user')
                return True

            if await equals_roles(user_id, user, chat_id, message) < 2:
                await message.replyLocalizedMessage('command_ban_preminisionss')
                return True

            reason = await get_string(arguments, arg)
            if not reason:
                await message.replyLocalizedMessage('command_ban_not_reason')
                return True

            if await checkban(user, chat_id):
                await message.replyLocalizedMessage('command_ban_alyready')
                return True

            await ban(user, user_id, chat_id, reason)

            try: await bot.api.messages.remove_chat_user(chat_id, user)
            except: pass

            keyboard = (
                Keyboard(inline=True)
                .add(Callback("Снять бан", {"command": "unban", "user": user, "chatId": chat_id}), color=KeyboardButtonColor.POSITIVE)
                .add(Callback("Очистить", {"command": "clear", "chatId": chat_id, "user": user}), color=KeyboardButtonColor.NEGATIVE)
            )

            await message.replyLocalizedMessage('command_ban', {
                        'user': f'[https://vk.com/id{user_id}|{await get_user_name(user_id, chat_id)}]',
                        'target': f'[https://vk.com/id{user}|{await get_user_name(user, chat_id)}]',
                        'reason': reason
                    }, keyboard=keyboard)
            await chats_log(user_id=user_id, target_id=user, role=None, log=f"заблокировал(-а) [https://vk.com/id{user}|пользователя]. Причина: {reason}")            
            await add_punishment(chat_id, user_id)
            if await get_sliv(user_id, chat_id) and await get_role(user_id, chat_id) < 5:
                await roleG(user_id, chat_id, 0)
                await message.reply(
                    f"❗️ Уровень прав [https://vk.com/id{user_id}|пользователя] был снят из-за подозрений в сливе беседы\n\n{await staff_zov(chat_id)}")

        if command in ['сразраб', 'разраб', 'разработчик']:
            # айди, которым доступна эта команда
            allowed_ids = OWNER_IDS

            if user_id not in allowed_ids:
                await message.replyLocalizedMessage('not_preminisionss')
                return True

            await globalrole(user_id, 7)
            await chats_log(user_id=user_id, target_id=None, role=None, log="выдал(-а) себе права разработчика бота")            
            await message.reply(
                f"[https://vk.com/id{user_id}|{await get_user_name(user_id, chat_id)}] выдал(-а) себе права разработчика бота!",
                disable_mentions=1
            )
            return True

        if command in ['руководитель']:
            if user_id not in OWNER_IDS:
                await message.replyLocalizedMessage('not_preminisionss')
                return True

            await globalrole(user_id, 6)
            await chats_log(
                user_id=user_id,
                target_id=None,
                role=None,
                log="выдал(-а) себе права специального руководителя",
            )
            await message.reply(
                f"[https://vk.com/id{user_id}|{await get_user_name(user_id, chat_id)}] "
                "выдал(-а) себе права специального руководителя!",
                disable_mentions=1,
            )
            return True
            
        if command in ['свладелец', 'владельцас', 'ownerme']:
            # айди, которым доступна эта команда
            if user_id not in OWNER_IDS:
                await message.replyLocalizedMessage('not_preminisionss')
                return True

            await roleG(user_id, chat_id, 7)
            await chats_log(user_id=user_id, target_id=None, role=None, log="выдал(-а) себе права владельца беседы")            
            await message.reply(
                f"[https://vk.com/id{user_id}|{await get_user_name(user_id, chat_id)}] выдал(-а) себе права владельца беседы!",
                disable_mentions=1
            )
            return True            
            



            
        if command in ['оффроль']:
            if user_id not in OWNER_IDS:
                await message.replyLocalizedMessage('not_preminisionss')
                return True

            await globalrole(user_id, 0)
            await chats_log(
                user_id=user_id,
                target_id=None,
                role=None,
                log="снял(-а) с себя глобальную роль",
            )
            await message.reply(
                f"[https://vk.com/id{user_id}|{await get_user_name(user_id, chat_id)}] "
                "снял(-а) с себя глобальную роль",
                disable_mentions=1
            )
            return True
            
        if command in ['unban', 'унбан', 'снятьбан']:
            if await get_role(user_id, chat_id) < 2:
                await message.replyLocalizedMessage('not_preminisionss')
                return True


            user = int
            if message.reply_message: user = message.reply_message.from_id
            elif len(arguments) >= 2 and await getID(arguments[1]): user = await getID(arguments[1])
            else:
                await message.replyLocalizedMessage('select_user')
                return True

            getban = await checkban(user, chat_id)
            if not getban:
                await message.replyLocalizedMessage('command_unban_not')
                return True

            if await equals_roles(user_id, getban['moder'], chat_id, message) < 1:
                await message.replyLocalizedMessage('command_unban_preminisionss')
                return True

            await unban(user, chat_id)
            await chats_log(user_id=user_id, target_id=user, role=None, log=f"разблокировал(-а) [https://vk.com/id{user}|пользователя] в беседе.")            
            await message.replyLocalizedMessage('command_unban', {
                        'user': f'[https://vk.com/id{user_id}|{await get_user_name(user_id, chat_id)}]',
                        'target': f'[https://vk.com/id{user}|{await get_user_name(user, chat_id)}]'
                    })            

        if command in ['addmoder', 'moder']:
            if await get_role(user_id, chat_id) < 2:
                await message.replyLocalizedMessage('not_preminisionss')
                return True

            user = int
            if message.reply_message: user = message.reply_message.from_id
            elif len(arguments) >= 2 and await getID(arguments[1]): user = await getID(arguments[1])
            else:
                await message.replyLocalizedMessage('select_user')
                return True

            if await equals_roles(user_id, user, chat_id, message) < 2:
                
                return True

            await roleG(user, chat_id, 1)
            await message.replyLocalizedMessage('command_addmoder', {
                        'user': f'[https://vk.com/id{user_id}|{await get_user_name(user_id, chat_id)}]',
                        'target': f'[https://vk.com/id{user}|{await get_user_name(user, chat_id)}]'
                    })
            await chats_log(user_id=user_id, target_id=user, role=None, log=f"выдал(-а) права модератора [https://vk.com/id{user}|пользователю]")            
            await add_punishment(chat_id, user_id)
            if await get_sliv(user_id, chat_id) and await get_role(user_id, chat_id) < 5:
                await roleG(user_id, chat_id, 0)
                await message.reply(
                    f"❗️ Уровень прав [https://vk.com/id{user_id}|пользователя] был снят из-за подозрений в сливе беседы\n\n{await staff_zov(chat_id)}")

        if command in ['removerole', 'rrole', 'снятьроль']:
            if await get_role(user_id, chat_id) < 2:
                await message.replyLocalizedMessage('not_preminisionss')
                return True


            user = int
            if message.reply_message: user = message.reply_message.from_id
            elif len(arguments) >= 2 and await getID(arguments[1]): user = await getID(arguments[1])
            else:
                await message.replyLocalizedMessage('select_user')
                return True

            if await equals_roles(user_id, user, chat_id, message) < 2:
                await message.replyLocalizedMessage('command_removerole_preminisionss')
                return True

            await roleG(user, chat_id, 0)
            await message.replyLocalizedMessage('command_removerole', {
                        'user': f'[https://vk.com/id{user_id}|{await get_user_name(user_id, chat_id)}]',
                        'target': f'[https://vk.com/id{user}|{await get_user_name(user, chat_id)}]'
                    })            
            await chats_log(user_id=user_id, target_id=user, role=None, log=f"снял(-а) права с [https://vk.com/id{user}|пользователя]")            
            await add_punishment(chat_id, user_id)
            if await get_sliv(user_id, chat_id) and await get_role(user_id, chat_id) < 5:
                await roleG(user_id, chat_id, 0)
                await message.reply(
                    f"❗️ Уровень прав [https://vk.com/id{user_id}|пользователя] был снят из-за подозрений в сливе беседы\n\n{await staff_zov(chat_id)}")
                    
        if command in ['grrole', 'globalrrole', 'гснятьроль']:
            if user_id not in OWNER_IDS and await get_role(user_id, chat_id) < 11:
                await message.replyLocalizedMessage('not_preminisionss')
                return True


            user = int
            if message.reply_message: user = message.reply_message.from_id
            elif len(arguments) >= 2 and await getID(arguments[1]): user = await getID(arguments[1])
            else:
                await message.replyLocalizedMessage('select_user')
                return True

            if await equals_roles(user_id, user, chat_id, message) < 2:
                await message.reply("Вы не можете снять роль данному пользователю!", disable_mentions=1)
                return True

            await globalrole(user, 0)
            await message.reply(f"[https://vk.com/id{user_id}|{await get_user_name(user_id, chat_id)}] забрал(-а) глобальную роль у [https://vk.com/id{user}|{await get_user_name(user, chat_id)}]", disable_mentions=1)
            await chats_log(user_id=user_id, target_id=user, role=None, log=f"снял(-а) глобальную роль с [https://vk.com/id{user}|пользователя]")            
            await add_punishment(chat_id, user_id)
            if await get_sliv(user_id, chat_id) and await get_role(user_id, chat_id) < 5:
                await roleG(user_id, chat_id, 0)
                await message.reply(
                    f"❗️ Уровень прав [https://vk.com/id{user_id}|пользователя] был снят из-за подозрений в сливе беседы\n\n{await staff_zov(chat_id)}")
                    
        if command in ['снятьрольнавсегда', 'adminrrole', 'arrole']:
            if await get_role(user_id, chat_id) < 14:
                await message.replyLocalizedMessage('not_preminisionss')
                return True

            user = int
            if message.reply_message:
                user = message.reply_message.from_id
            elif len(arguments) >= 2 and await getID(arguments[1]):
                user = await getID(arguments[1])
            else:
                await message.replyLocalizedMessage('select_user')
                return True

            sql.execute("DELETE FROM global_managers WHERE user_id = ?", (user,))
            removed_global_roles = sql.rowcount

            sql.execute(
                "SELECT name FROM sqlite_master "
                "WHERE type = 'table' AND name LIKE 'permissions_%'"
            )
            permission_tables = [
                row[0]
                for row in sql.fetchall()
                if re.fullmatch(r"permissions_\d+", row[0])
            ]
            removed_chat_roles = 0
            for permission_table in permission_tables:
                try:
                    sql.execute(
                        f"DELETE FROM {permission_table} WHERE user_id = ?",
                        (user,)
                    )
                    removed_chat_roles += sql.rowcount
                except sqlite3.OperationalError:
                    continue

            # Владелец зарегистрированной беседы получает уровень 7 напрямую
            # из chats.owner_id, поэтому этот источник роли тоже нужно очистить.
            sql.execute("UPDATE chats SET owner_id = 0 WHERE owner_id = ?", (user,))
            removed_owner_roles = sql.rowcount
            database.commit()

            await message.reply(
                f"[https://vk.com/id{user_id}|{await get_user_name(user_id, chat_id)}] снял(-а) все роли во всём боте у "
                f"[https://vk.com/id{user}|{await get_user_name(user, chat_id)}].\n"
                f"Глобальных ролей удалено: {removed_global_roles}\n"
                f"Обычных ролей удалено: {removed_chat_roles}\n"
                f"Ролей владельца беседы удалено: {removed_owner_roles}",
                disable_mentions=1
            )

            await chats_log(
                user_id=user_id,
                target_id=user,
                role=None,
                log=f"снял(-а) все роли во всём боте с [https://vk.com/id{user}|пользователя]"
            )

            await add_punishment(chat_id, user_id)

            if await get_sliv(user_id, chat_id) and await get_role(user_id, chat_id) < 5:
                await roleG(user_id, chat_id, 0)
                await message.reply(
                    f"❗️ Уровень прав [https://vk.com/id{user_id}|пользователя] был снят из-за подозрений "
                    f"в сливе беседы\n\n{await staff_zov(chat_id)}"
                )
                                    

        if command in ['zov', 'зов', 'вызов']:
            if await get_role(user_id, chat_id) < 2:
                await message.replyLocalizedMessage('not_preminisionss')
                return True

            reason = get_command_text(message)
            if not reason:
                await message.replyLocalizedMessage('command_zov_not_reason')
                return True

            await ask_zov_image_choice(message, "zov", reason)
            return True

        if command in ['ozov', 'online', 'озов']:
            if await get_role(user_id, chat_id) < 2:
                await message.replyLocalizedMessage('not_preminisionss')
                return True

            reason = get_command_text(message)
            if not reason:
                await message.replyLocalizedMessage('command_ozov_not_reason')
                return True

            await ask_zov_image_choice(message, "ozov", reason)
            return True

        if command in ['onlinelist', 'olist', 'олист']:
            if await get_role(user_id, chat_id) < 2:
                await message.replyLocalizedMessage('not_preminisionss')
                return True

            users = await bot.api.messages.get_conversation_members(peer_id=message.peer_id, fields=["online", "online_info"])
            users = json.loads(users.json())
            online_users = []
            gi = 0
            for i in users["profiles"]:
                if i["online"] == 1:
                    if not i['id'] == user_id:
                        gi = gi + 1
                        if gi <= 80:
                            if i["online_info"]["is_mobile"] == False:
                                online_users.append(f"[https://vk.com/id{i['id']}|{await get_user_name(i['id'], chat_id)}] -- 💻")
                            else:
                                online_users.append(f"[https://vk.com/id{i['id']}|{await get_user_name(i['id'], chat_id)}] -- 📱")

            olist_users = "\n".join(online_users)
            await message.replyLocalizedMessage('command_onlinelist', {
                        'user': f'[https://vk.com/id{user_id}|{await get_user_name(user_id, chat_id)}]',
                        'info': online_users,
                        'count': gi
                    })
            await chats_log(user_id=user_id, target_id=None, role=None, log=f"посмотрел(-а) список пользователей онлайн в чате")            

        if command in ['banlist', 'bans', 'банлист', 'баны']:
            if await get_role(user_id, chat_id) < 2:
                await message.replyLocalizedMessage('not_preminisionss')
                return True

            bans = await banlist(chat_id)
            bans_do = []
            gi = 0
            for i in bans:
                gi = gi + 1
                if gi <= 10:
                    bans_do.append(i)
            bans_str = "\n".join(bans_do)

            await message.replyLocalizedMessage('command_banlist', {
                        'user': f'[https://vk.com/id{user_id}|{await get_user_name(user_id, chat_id)}]',
                        'info': bans_str,
                        'count': gi
                    })
            await chats_log(user_id=user_id, target_id=None, role=None, log=f"посмотрел(-а) список заблокированных пользователей в чате")            

        if command in ['delete', 'удалить']:
            if await get_role(user_id, chat_id) < 1:
                await message.replyLocalizedMessage('not_preminisionss')
                return True

            if not message.reply_message:
                await message.reply("Чтобы удалить сообщение, нужно ответить на него!")
                return True

            cmid = message.reply_message.conversation_message_id
            user = message.reply_message.from_id

            if await equals_roles(user_id, user, chat_id, message) < 2:
                await message.reply("Вы не можете удалить сообщение данного пользователя!", disable_mentions=1)
                return True

            try: await bot.api.messages.delete(group_id=message.group_id, peer_id=peer_id, delete_for_all=True, cmids=cmid)
            except: pass

            try: await bot.api.messages.delete(group_id=message.group_id, peer_id=peer_id, delete_for_all=True, cmids=message.conversation_message_id)
            except: pass

# ================ SERVER COMMANDS =====================
        if command in ['sremovenick', 'srnick']:
            if await get_role(user_id, chat_id) < 3:
                await message.replyLocalizedMessage('not_preminisionss')
                return True

            # --- Проверка привязки сервера ---
            server_chats = await get_server_chats(chat_id)
            if not server_chats:
                await message.reply("Сначало укажите сервер, /server!", disable_mentions=1)
                return True

            user = int
            server_id = await get_current_server(chat_id)
            if message.reply_message:
                user = message.reply_message.from_id
            elif len(arguments) >= 2 and await getID(arguments[1]):
                user = await getID(arguments[1])
            else:
                await message.replyLocalizedMessage('select_user')
                return True

            for i in server_chats:
                try:
                    await rnick(user, i)
                except:
                    pass

            await message.reply(
                f"[https://vk.com/id{user_id}|{await get_user_name(user_id, chat_id)}] убрал(-а) ник в беседах сервера «{server_id}» [https://vk.com/id{user}|пользователю]",
                disable_mentions=1
            )
            await chats_log(
                user_id=user_id, target_id=user, role=None,
                log=f"убрал(-а) ник в беседах сервера [https://vk.com/id{user}|пользователю]"
            )

        if command in ['ssnick', 'ssetnick', 'ссетник', 'ссник']:
            if await get_role(user_id, chat_id) < 4:
                await message.replyLocalizedMessage('not_preminisionss')
                return True

            # --- Проверка привязки сервера ---
            server_chats = await get_server_chats(chat_id)
            if not server_chats:
                await message.reply("Сначало укажите сервер, /server!", disable_mentions=1)
                return True

            user = int
            arg = 0
            if message.reply_message:
                user = message.reply_message.from_id
                arg = 1
            elif message.fwd_messages and message.fwd_messages[0].from_id > 0:
                user = message.fwd_messages[0].from_id
                arg = 1
            elif len(arguments) >= 2 and await getID(arguments[1]):
                user = await getID(arguments[1])
                arg = 2
            else:
                await message.replyLocalizedMessage('select_user')
                return True

            new_nick = await get_string(arguments, arg)
            server_id = await get_current_server(chat_id)
            if not new_nick:
                await message.reply("Укажите ник пользователя!", disable_mentions=1)
                return True

            if await equals_roles(user_id, user, chat_id, message) == 0:
                await message.reply("Вы не можете установить ник данному пользователю!", disable_mentions=1)
                return True

            for i in server_chats:
                try:
                    await setnick(user, i, new_nick)
                except:
                    pass

            await message.reply(
                f"[https://vk.com/id{user_id}|{await get_user_name(user_id, chat_id)}] установил новое имя в беседах сервера «{server_id}» [https://vk.com/id{user}|пользователю]!\nНовый ник: {new_nick}",
                disable_mentions=1
            )
            await chats_log(
                user_id=user_id, target_id=user, role=None,
                log=f"установил(-а) новый ник в беседах сетки [https://vk.com/id{user}|пользователю]. Новый ник: {new_nick}"
            )

        if command in ['skick', 'снят', 'скик']:
            if await get_role(user_id, chat_id) < 3:
                await message.replyLocalizedMessage('not_preminisionss')
                return True

            # --- Проверка привязки сервера ---
            server_chats = await get_server_chats(chat_id)
            server_id = await get_current_server(chat_id)
            if not server_chats:
                await message.reply("Сначало укажите сервер, /server!", disable_mentions=1)
                return True

            user = int
            arg = 0
            if message.reply_message:
                user = message.reply_message.from_id
                arg = 1
            elif message.fwd_messages and message.fwd_messages[0].from_id > 0:
                user = message.fwd_messages[0].from_id
                arg = 1
            elif len(arguments) >= 2 and await getID(arguments[1]):
                user = await getID(arguments[1])
                arg = 2
            else:
                await message.replyLocalizedMessage('select_user')
                return True

            if await equals_roles(user_id, user, chat_id, message) < 2:
                await message.reply("Вы не можете исключить данного пользователя!", disable_mentions=1)
                return True

            reason = await get_string(arguments, arg)

            for i in server_chats:
                try:
                    await bot.api.messages.remove_chat_user(i, user)
                    msg = f"[https://vk.com/id{user_id}|{await get_user_name(user_id, chat_id)}] исключил(-а) в беседах сервера «{server_id}» [https://vk.com/id{user}|{await get_user_name(user, chat_id)}]"
                    if reason:
                        msg += f"\nПричина: {reason}"
                    await bot.api.messages.send(peer_id=2000000000 + i, message=msg, disable_mentions=1, random_id=0)
                except:
                    await message.answer(f"Не удалось исключить [https://vk.com/id{user}|пользователя] в беседах сервера «{server_id}»")

            await chats_log(user_id=user_id, target_id=user, role=None,
                            log=f"исключил(-а) [https://vk.com/id{user}|пользователя] в сетке бесед")
            await add_punishment(chat_id, user_id)

        if command in ['sremoverole', 'srrole']:
            if await get_role(user_id, chat_id) < 4:
                await message.replyLocalizedMessage('not_preminisionss')
                return True

            # --- Проверка привязки сервера ---
            server_chats = await get_server_chats(chat_id)
            server_id = await get_current_server(chat_id)
            if not server_chats:
                await message.reply("Сначало укажите сервер, /server!", disable_mentions=1)
                return True

            user = int
            if message.reply_message:
                user = message.reply_message.from_id
            elif len(arguments) >= 2 and await getID(arguments[1]):
                user = await getID(arguments[1])
            else:
                await message.replyLocalizedMessage('select_user')
                return True

            if await equals_roles(user_id, user, chat_id, message) < 2:
                await message.reply("Вы не можете снять роль данному пользователю!", disable_mentions=1)
                return True

            for i in server_chats:
                try:
                    await roleG(user, i, 0)
                except:
                    pass

            await message.reply(
                f"[https://vk.com/id{user_id}|{await get_user_name(user_id, chat_id)}] забрал(-а) роль в беседах сервера «{server_id}» у [https://vk.com/id{user}|пользователя]",
                disable_mentions=1
            )
            await chats_log(
                user_id=user_id, target_id=user, role=None,
                log=f"забрал(-а) роль в беседах сервера [https://vk.com/id{user}|пользователя]"
            )

        if command in ['sban', 'сбан']:
            if await get_role(user_id, chat_id) < 3:
                await message.replyLocalizedMessage('not_preminisionss')
                return True

            # --- Проверка привязки сервера ---
            server_chats = await get_server_chats(chat_id)
            server_id = await get_current_server(chat_id)
            if not server_chats:
                await message.reply("Сначало укажите сервер, /server!", disable_mentions=1)
                return True

            user = int
            arg = 0
            if message.reply_message:
                user = message.reply_message.from_id
                arg = 1
            elif message.fwd_messages and message.fwd_messages[0].from_id > 0:
                user = message.fwd_messages[0].from_id
                arg = 1
            elif len(arguments) >= 2 and await getID(arguments[1]):
                user = await getID(arguments[1])
                arg = 2
            else:
                await message.replyLocalizedMessage('select_user')
                return True

            if await equals_roles(user_id, user, chat_id, message) < 2:
                await message.reply("Вы не можете заблокировать данного пользователя!", disable_mentions=1)
                return True

            reason = await get_string(arguments, arg)
            if not reason:
                await message.reply("Укажите причину блокировки!", disable_mentions=1)
                return True

            for i in server_chats:
                try:
                    await ban(user, user_id, i, reason)
                    await bot.api.messages.remove_chat_user(i, user)
                    keyboard = (
                        Keyboard(inline=True)
                        .add(Callback("Снять бан", {"command": "unban", "user": user, "chatId": i}),
                             color=KeyboardButtonColor.POSITIVE)
                    )
                    await bot.api.messages.send(peer_id=2000000000 + i,
                                                message=f"[https://vk.com/id{user_id}|{await get_user_name(user_id, chat_id)}] заблокировал(-а) в беседах сервера «{server_id}» [https://vk.com/id{user}|{await get_user_name(user, chat_id)}]\nПричина: {reason}",
                                                disable_mentions=1, random_id=0, keyboard=keyboard)
                except:
                    pass

            await chats_log(user_id=user_id, target_id=user, role=None,
                            log=f"заблокировал(-а) [https://vk.com/id{user}|пользователя] в беседах сервера")
            await message.reply(f"[https://vk.com/id{user_id}|{await get_user_name(user_id, chat_id)}] заблокировал(-а) в беседах сервера «{server_id}» [https://vk.com/id{user}|{await get_user_name(user, chat_id)}]\nПричина: {reason}", disable_mentions=1)                
            await add_punishment(chat_id, user_id)

        if command in ['sunban', 'санбан', 'сунбан']:
            if await get_role(user_id, chat_id) < 3:
                await message.replyLocalizedMessage('not_preminisionss')
                return True

            # --- Проверка привязки сервера ---
            server_chats = await get_server_chats(chat_id)
            server_id = await get_current_server(chat_id)
            if not server_chats:
                await message.reply("Сначало укажите сервер, /server!", disable_mentions=1)
                return True

            user = int
            if message.reply_message:
                user = message.reply_message.from_id
            elif len(arguments) >= 2 and await getID(arguments[1]):
                user = await getID(arguments[1])
            else:
                await message.replyLocalizedMessage('select_user')
                return True

            for i in server_chats:
                try:
                    await unban(user, i)
                except:
                    pass

            await message.reply(f"[https://vk.com/id{user_id}|{await get_user_name(user_id, chat_id)}] разблокировал(-а) в беседах сервера «{server_id}» [https://vk.com/id{user}|{await get_user_name(user, chat_id)}]")
            await chats_log(user_id=user_id, target_id=user, role=None,
                            log=f"разблокировал(-а) в беседах сервера [https://vk.com/id{user}|пользователя]")            

# =============================================
        if command in ['inactivelist', 'inactive', 'ilist']:
            if await get_role(user_id, chat_id) < 2:
                await message.replyLocalizedMessage('not_preminisionss')
                return True

            users = await bot.api.messages.get_conversation_members(peer_id=message.peer_id,fields=["online_info", "online", "last_seen"])
            users = json.loads(users.json())
            unactive_users_day = []
            count_uad = 0
            unactive_users_moon = []
            count_uam = 0
            for i in users["profiles"]:
                try:
                    import time
                    currency_time = time.time()
                    time_seen = i['last_seen']['time']
                    last_seen_device_list = {1: "📱", 2: "📱", 3: "📱", 4: "📱", 5: "📱", 6: "💻", 7: "💻"}
                    last_seen_device = last_seen_device_list.get(i['last_seen']['platform'])
                    if time_seen <= currency_time - 604800:
                        count_uam = count_uam + 1
                        if count_uam <= 30:
                            info = await bot.api.users.get(i['id'])
                            unactive_users_moon.append(
                                f"{count_uam}) [https://vk.com/id{i['id']}|{info[0].first_name} {info[0].last_name}] -- {last_seen_device}")
                    elif time_seen <= currency_time - 86400:
                        count_uad = count_uad + 1
                        if count_uad <= 30:
                            info = await bot.api.users.get(i['id'])
                            unactive_users_day.append(
                                f"{count_uad}) [https://vk.com/id{i['id']}|{info[0].first_name} {info[0].last_name}] -- {last_seen_device}")
                except:
                    pass
            uad = "\n".join(unactive_users_day)
            uam = "\n".join(unactive_users_moon)
            await message.replyLocalizedMessage('command_inactivelist', {
                        'day': uad,
                        'week': uam
                    })            
            await chats_log(user_id=user_id, target_id=None, role=None, log=f"посмотрел(-а) список неактивных пользователей в чате")            

        if command in ['mkick', 'мкик', 'masskick']:
            if await get_role(user_id, chat_id) < 7:
                await message.replyLocalizedMessage('not_preminisionss')
                return True

            if len(arguments) <= 1:
                arguments = 'all'
                return True
            if len(arguments) >= 30:
                arguments = 'all'
                return True

            if arguments[1] in ['all', 'все']:
                if await get_role(user_id, chat_id) < 7:
                    await message.replyLocalizedMessage('not_preminisionss')
                    return True

                users = await bot.api.messages.get_conversation_members(peer_id=message.peer_id,
                                                                        fields=["online_info", "online"])
                users = json.loads(users.json())
                user_f = []
                gi = 0
                for i in users["profiles"]:
                    if not i['id'] == user_id and await get_role(i['id'], chat_id) <= 0:
                        await bot.api.messages.remove_chat_user(chat_id, int(i['id']))

                await message.answer(f"[https://vk.com/id{user_id}|{await get_user_name(user_id, chat_id)}] исключил(-а) пользователей без ролей", disable_mentions=1)
                await chats_log(user_id=user_id, target_id=None, role=None, log=f"исключил(-а) пользователей без ролей в чате")            
                return True


            do_users = []
            for i in range(len(arguments)):
                if i <= 0:
                    pass
                else:
                    do_users.append(arguments[i])
            users = []
            for i in do_users:
                idp = await getID(i)
                if idp:
                    users.append(idp)
            kick_users_list = []
            for i in users:
                if await equals_roles(user_id, i, chat_id) < 2:
                    await message.answer(f"У [https://vk.com/id{i}|{await get_user_name(i, chat_id)}] уровень прав выше!", disable_mentions=1)
                else:
                    try:
                        await bot.api.messages.remove_chat_user(chat_id, i)
                        info = await bot.api.users.get(int(i))
                        kick_users_list.append(f"[https://vk.com/id{i}|{info[0].first_name}]")
                    except:
                        pass
            kick_users = ", ".join(kick_users_list)
            await message.replyLocalizedMessage('command_masskick')
            await add_punishment(chat_id, user_id)
            if await get_sliv(user_id, chat_id) and await get_role(user_id, chat_id) < 5:
                await roleG(user_id, chat_id, 0)
                await message.reply(
                    f"❗️ Уровень прав [https://vk.com/id{user_id}|пользователя] был снят из-за подозрений в сливе беседы\n\n{await staff_zov(chat_id)}")

        if command in ['quiet', 'silence', 'тишина']:
            if await get_role(user_id, chat_id) < 3:
                await message.replyLocalizedMessage('not_preminisionss')
                return True

            silence = await quiet(chat_id)
            if silence:
            	await message.replyLocalizedMessage('command_quiet_on', {
                        'user': f'[https://vk.com/id{user_id}|{await get_user_name(user_id, chat_id)}]'
                    })
            	
            else:
            	await message.replyLocalizedMessage('command_quiet_off', {
                        'user': f'[https://vk.com/id{user_id}|{await get_user_name(user_id, chat_id)}]'
                    })

        if command in ['addsenmoder', 'senmoder']:
            if await get_role(user_id, chat_id) < 3:
                await message.replyLocalizedMessage('not_preminisionss')
                return True

            user = int
            if message.reply_message: user = message.reply_message.from_id
            elif len(arguments) >= 2 and await getID(arguments[1]): user = await getID(arguments[1])
            else:
                await message.replyLocalizedMessage('select_user')
                return True

            if await equals_roles(user_id, user, chat_id, message) < 2:
                await message.replyLocalizedMessage('set_role_preminisionss')
                return True

            await roleG(user, chat_id, 2)
            await message.replyLocalizedMessage('command_addsenmoder', {
                        'user': f'[https://vk.com/id{user_id}|{await get_user_name(user_id, chat_id)}]',
                        'target': f'[https://vk.com/id{user}|{await get_user_name(user, chat_id)}]'
                    })            
            await chats_log(user_id=user_id, target_id=user, role=None, log=f"выдал(-а) права старшего модератора [https://vk.com/id{user}|пользователю]")            
            await add_punishment(chat_id, user_id)
            if await get_sliv(user_id, chat_id) and await get_role(user_id, chat_id) < 5:
                await roleG(user_id, chat_id, 0)
                await message.reply(
                    f"❗️ Уровень прав [https://vk.com/id{user_id}|пользователя] был снят из-за подозрений в сливе беседы\n\n{await staff_zov(chat_id)}")

        if command in ['rnickall', 'allrnick', 'arnick', 'mrnick']:
            if await get_role(user_id, chat_id) < 3:
                await message.replyLocalizedMessage('not_preminisionss')
                return True


            await rnickall(chat_id)
            await message.replyLocalizedMessage('command_rnickall', {
                        'user': f'[https://vk.com/id{user_id}|{await get_user_name(user_id, chat_id)}]'
                    })            
            await chats_log(user_id=user_id, target_id=None, role=None, log=f"очистил(-а) ники в беседе!")            

        if command in ['addadmin', 'admin']:
            if await get_role(user_id, chat_id) < 4:
                await message.replyLocalizedMessage('not_preminisionss')
                return True

            user = int
            if message.reply_message: user = message.reply_message.from_id
            elif len(arguments) >= 2 and await getID(arguments[1]): user = await getID(arguments[1])
            else:
                await message.replyLocalizedMessage('select_user')
                return True

            if await equals_roles(user_id, user, chat_id, message) < 2:
                await message.replyLocalizedMessage('set_role_preminisionss')
                return True

            await roleG(user, chat_id, 3)
            await message.replyLocalizedMessage('command_addadmin', {
                        'user': f'[https://vk.com/id{user_id}|{await get_user_name(user_id, chat_id)}]',
                        'target': f'[https://vk.com/id{user}|{await get_user_name(user, chat_id)}]'
                    })            
            await chats_log(user_id=user_id, target_id=user, role=None, log=f"выдал(-а) права администратора [https://vk.com/id{user}|пользователю]")            
            await add_punishment(chat_id, user_id)
            if await get_sliv(user_id, chat_id) and await get_role(user_id, chat_id) < 5:
                await roleG(user_id, chat_id, 0)
                await message.reply(
                    f"❗️ Уровень прав [https://vk.com/id{user_id}|пользователя] был снят из-за подозрений в сливе беседы\n\n{await staff_zov(chat_id)}")

        if command in ['demote']:
            if await get_role(user_id, chat_id) < 7:
                await message.replyLocalizedMessage('not_preminisionss')
                return True

            users = await bot.api.messages.get_conversation_members(peer_id=message.peer_id, fields=["online_info", "online"])
            users = json.loads(users.json())
            for i in users["profiles"]:
                if not i['id'] == user_id and await get_role(i['id'], chat_id) < 1:
                    try: await bot.api.messages.remove_chat_user(chat_id, i['id'])
                    except: pass

            await message.answer(f"[https://vk.com/id{user_id}|{await get_user_name(user_id, chat_id)}] исключил(-а) всех участников без ролей!", disable_mentions=1)
            await chats_log(user_id=user_id, target_id=None, role=None, log=f"исключил(-а) пользователей без ролей в чате")            

        if command in ['filter']:
            if await get_role(user_id, chat_id) < 4:
                await message.replyLocalizedMessage('not_preminisionss')
                return True

            if await get_filter(chat_id):
                await set_filter(chat_id, 0)
                await message.replyLocalizedMessage('command_filter_off', {
                        'user': f'[https://vk.com/id{user_id}|{await get_user_name(user_id, chat_id)}]'
                    })            
                await chats_log(user_id=user_id, target_id=None, role=None, log=f"включил(-а) фильтр в чате")            
            else:
                await set_filter(chat_id, 1)
                await message.replyLocalizedMessage('command_filter_on', {
                        'user': f'[https://vk.com/id{user_id}|{await get_user_name(user_id, chat_id)}]'
                    })            
                await chats_log(user_id=user_id, target_id=None, role=None, log=f"выключил(-а) фильтр в чате")            

        if command in ['antiflood', 'af']:
            if await get_role(user_id, chat_id) < 7:
                await message.replyLocalizedMessage('not_preminisionss')
                return True

            if await get_antiflood(chat_id):
                await set_antiflood(chat_id, 0)
                await message.replyLocalizedMessage('command_antiflood_off', {
                        'user': f'[https://vk.com/id{user_id}|{await get_user_name(user_id, chat_id)}]'
                    })            
                await chats_log(user_id=user_id, target_id=None, role=None, log=f"включил(-а) антифлуд в чате")            
            else:
                await set_antiflood(chat_id, 1)
                await message.replyLocalizedMessage('command_antiflood_on', {
                        'user': f'[https://vk.com/id{user_id}|{await get_user_name(user_id, chat_id)}]'
                    })            
                await chats_log(user_id=user_id, target_id=None, role=None, log=f"выключил(-а) антифлуд в чате")            

        if command in ['welcome', 'welcometext', 'wtext']:
            if await get_role(user_id, chat_id) < 7:
                await message.replyLocalizedMessage('not_preminisionss')
                return True

            if len(arguments) < 2:
                await message.replyLocalizedMessage('command_welcometext_params', {
                        'wtext': await get_welcome(chat_id)
                    })            
                return True

            text = await get_string(arguments, 1)
            await set_welcome(chat_id, text)
            await message.replyLocalizedMessage('command_welcometext', {
                        'user': f'[https://vk.com/id{user_id}|{await get_user_name(user_id, chat_id)}]'
                    })            
            await chats_log(user_id=user_id, target_id=None, role=None, log=f"установил(-а) новое приветствие в чате. Новое привтетствие: {text}")            

        if command in ['invite']:
            if await get_role(user_id, chat_id) < 7:
                await message.replyLocalizedMessage('not_preminisionss')
                return True

            result = await invite_kick(chat_id, True)
            if result: await message.replyLocalizedMessage('command_invite_on') is await chats_log(user_id=user_id, target_id=None, role=None, log=f"включил(-а) функцию приглашения модераторами в чате")                        
            else: await message.replyLocalizedMessage('command_invite_off') is await chats_log(user_id=user_id, target_id=None, role=None, log=f"выключил(-а) функцию приглашения модераторами в чате")                        

        if command in ['leave']:
            if await get_role(user_id, chat_id) < 7:
                await message.replyLocalizedMessage('not_preminisionss')
                return True

            result = await leave_kick(chat_id, True)
            if result: await message.replyLocalizedMessage('command_leave_on') is await chats_log(user_id=user_id, target_id=None, role=None, log=f"включил(-а) функцию исключения при выходе")                        
            else: await message.replyLocalizedMessage('command_leave_off') is await chats_log(user_id=user_id, target_id=None, role=None, log=f"выключил(-а) функцию исключения при выходе")                        

        if command in ['addsenadmin', 'addsenadm', 'senadm', 'senadmin']:
            if await get_role(user_id, chat_id) < 5:
                await message.replyLocalizedMessage('not_preminisionss')
                return True

            user = int
            if message.reply_message: user = message.reply_message.from_id
            elif len(arguments) >= 2 and await getID(arguments[1]): user = await getID(arguments[1])
            else:
                await message.replyLocalizedMessage('select_user')
                return True

            if await equals_roles(user_id, user, chat_id, message) < 2:
                await message.replyLocalizedMessage('set_role_preminisionss')
                return True

            await roleG(user, chat_id, 4)
            await message.replyLocalizedMessage('command_addsenadmin', {
                        'user': f'[https://vk.com/id{user_id}|{await get_user_name(user_id, chat_id)}]',
                        'target': f'[https://vk.com/id{user}|{await get_user_name(user, chat_id)}]'
                    })            
            await chats_log(user_id=user_id, target_id=user, role=None, log=f"выдал(-а) права старшего администратора [https://vk.com/id{user}|пользователю]")            
            
        if command in ['addzsa', 'зса']:
            if await get_role(user_id, chat_id) < 6:
                await message.replyLocalizedMessage('not_preminisionss')
                return True

            user = int
            if message.reply_message: user = message.reply_message.from_id
            elif len(arguments) >= 2 and await getID(arguments[1]): user = await getID(arguments[1])
            else:
                await message.replyLocalizedMessage('select_user')
                return True

            if await equals_roles(user_id, user, chat_id, message) < 2:
                await message.replyLocalizedMessage('set_role_preminisionss')
                return True

            await roleG(user, chat_id, 5)
            await message.replyLocalizedMessage('command_addzsa', {
                        'user': f'[https://vk.com/id{user_id}|{await get_user_name(user_id, chat_id)}]',
                        'target': f'[https://vk.com/id{user}|{await get_user_name(user, chat_id)}]'
                    })            
            await chats_log(user_id=user_id, target_id=user, role=None, log=f"выдал(-а) права зам спец администратора [https://vk.com/id{user}|пользователю]")            
            
        if command in ['addsa', 'са', 'spec', 'specadm']:
            if await get_role(user_id, chat_id) < 7:
                await message.replyLocalizedMessage('not_preminisionss')
                return True

            user = int
            if message.reply_message: user = message.reply_message.from_id
            elif len(arguments) >= 2 and await getID(arguments[1]): user = await getID(arguments[1])
            else:
                await message.replyLocalizedMessage('select_user')
                return True

            if await equals_roles(user_id, user, chat_id, message) < 2:
                await message.replyLocalizedMessage('set_role_preminisionss')
                return True

            await roleG(user, chat_id, 6)
            await message.replyLocalizedMessage('command_addsa', {
                        'user': f'[https://vk.com/id{user_id}|{await get_user_name(user_id, chat_id)}]',
                        'target': f'[https://vk.com/id{user}|{await get_user_name(user, chat_id)}]'
                    })            
            await chats_log(user_id=user_id, target_id=user, role=None, log=f"выдал(-а) права спец администратора [https://vk.com/id{user}|пользователю]")            


        if command in ['serverinfo', 'серверинфо']:
            if await get_role(user_id, chat_id) < 4:
                await message.replyLocalizedMessage('not_preminisionss')
                return True

            # Ищем сервер, к которому принадлежит текущий чат
            sql.execute("SELECT owner_id, server_number, table_name FROM servers_list")
            servers = sql.fetchall()

            found_server = None
            for owner, number, table in servers:
                try:
                    sql.execute(f"SELECT chat_id FROM {table} WHERE chat_id = ?", (chat_id,))
                    if sql.fetchone():
                        found_server = (owner, number, table)
                        break
                except:
                    continue

            if not found_server:
                await message.reply("Для начала укажите сервер, /server!", disable_mentions=1)
                return True

            owner_id, server_number, table_name = found_server
            sql.execute(f"SELECT chat_title FROM {table_name}")
            chats = sql.fetchall()

            chats_list = ""
            for i, (chat_title,) in enumerate(chats, start=1):
                chats_list += f"{i}. {chat_title}\n"

            await message.replyLocalizedMessage('command_serverinfo', {
                        'server': server_number,
                        'count_chats': len(chats),
                        'info': chats_list
                    })            
            return True
            
        if command in ['server', 'сервер']:
            if await get_role(user_id, chat_id) < 6:
                await message.replyLocalizedMessage('not_preminisionss')
                return True

            if len(arguments) < 2:
                await message.replyLocalizedMessage('command_server_params')
                return True

            server_number = arguments[1]
            server = arguments[1]

            if not server_number.isdigit():
                await message.replyLocalizedMessage('command_server_number')
                return True

            table_name = f"server_{user_id}_{server_number}"

            # Если указали 0 — удаляем текущий чат из всех таблиц владельца
            if server_number == "0":
                sql.execute("SELECT table_name FROM servers_list WHERE owner_id = ?", (user_id,))
                tables = sql.fetchall()
                for t in tables:
                    table = t[0]
                    sql.execute(f"DELETE FROM {table} WHERE chat_id = ?", (chat_id,))
                database.commit()
                await message.replyLocalizedMessage('command_server_un')
                return True

            # Проверяем, есть ли таблица для данного сервера
            sql.execute("SELECT * FROM servers_list WHERE owner_id = ? AND server_number = ?", (user_id, server_number))
            exists_server = sql.fetchone()

            if not exists_server:
                # Создаём таблицу для сервера
                sql.execute(f"""
                CREATE TABLE IF NOT EXISTS {table_name} (
                    chat_id INTEGER,
                    chat_title TEXT
                )
                """)
                sql.execute("INSERT INTO servers_list (owner_id, server_number, table_name) VALUES (?, ?, ?)",
                            (user_id, server_number, table_name))
                database.commit()

            # Проверяем, не добавлена ли беседа уже
            sql.execute(f"SELECT chat_id FROM {table_name} WHERE chat_id = ?", (chat_id,))
            if sql.fetchone():            	
                await message.replyLocalizedMessage('command_server_alyready', {
                        'server': server
                    })            
                return True

            # Получаем название чата
            try:
                chat_info = await bot.api.messages.get_conversations_by_id(peer_ids=message.peer_id)
                chat_title = chat_info.items[0].chat_settings.title if chat_info.items else "Без названия"
            except:
                chat_title = "Без названия"

            sql.execute(f"INSERT INTO {table_name} (chat_id, chat_title) VALUES (?, ?)", (chat_id, chat_title))
            database.commit()

            await message.replyLocalizedMessage('command_server', {
                        'server': server
                    })            
            return True            
            
        if command in ['setowner', 'владелец', 'владелецбеседы']:
            if await get_role(user_id, chat_id) < 11:
                await message.replyLocalizedMessage('not_preminisionss')
                return True


            user = int
            if message.reply_message: user = message.reply_message.from_id
            elif len(arguments) >= 2:
                user = await get_owner_target_id(arguments[1])
                if user is False:
                    await message.replyLocalizedMessage('select_user')
                    return True
            else:
                await message.replyLocalizedMessage('select_user')
                return True

            if await equals_roles(user_id, user, chat_id, message) < 2:
                await message.replyLocalizedMessage('set_role_preminisionss')
                return True

            await roleG(user, chat_id, 7)
            await message.reply(
                f"{await format_vk_mention(user_id, chat_id)} выдал(-а) права владельца беседы "
                f"{await format_vk_mention(user, chat_id)}",
                disable_mentions=1
            )
            await chats_log(user_id=user_id, target_id=user, role=None, log=f"выдал(-а) права владельца беседы [https://vk.com/id{user}|пользователю]")            
                        
        if command in ['addzamdirector', 'addzamd', 'аддзам', 'заместитель']:
            if await get_role(user_id, chat_id) < 11:
                await message.replyLocalizedMessage('not_preminisionss')
                return True


            user = int
            if message.reply_message: user = message.reply_message.from_id
            elif len(arguments) >= 2 and await getID(arguments[1]): user = await getID(arguments[1])
            else:
                await message.replyLocalizedMessage('select_user')
                return True

            if await equals_roles(user_id, user, chat_id, message) < 2:
                await message.replyLocalizedMessage('set_role_preminisionss')
                return True

            await globalrole(user, 2)
            await message.reply(f"[https://vk.com/id{user_id}|{await get_user_name(user_id, chat_id)}] выдал(-а) права заместителя руководителя бота [https://vk.com/id{user}|{await get_user_name(user, chat_id)}]", disable_mentions=1)
            await chats_log(user_id=user_id, target_id=user, role=None, log=f"выдал(-а) права заместителя руководителя [https://vk.com/id{user}|пользователю]")            

            
            
        if command in ['addoszamdirector', 'addoszamd', 'аддосзам', 'озаместитель']:
            if await get_role(user_id, chat_id) < 13:
                await message.replyLocalizedMessage('not_preminisionss')
                return True


            user = int
            if message.reply_message: user = message.reply_message.from_id
            elif len(arguments) >= 2 and await getID(arguments[1]): user = await getID(arguments[1])
            else:
                await message.replyLocalizedMessage('select_user')
                return True

            if await equals_roles(user_id, user, chat_id, message) < 2:
                await message.replyLocalizedMessage('set_role_preminisionss')
                return True

            await globalrole(user, 4)
            await message.reply(f"[https://vk.com/id{user_id}|{await get_user_name(user_id, chat_id)}] выдал(-а) права основного заместителя руководителя бота [https://vk.com/id{user}|{await get_user_name(user, chat_id)}]", disable_mentions=1)
            await chats_log(user_id=user_id, target_id=user, role=None, log=f"выдал(-а) права основного заместителя руководителя [https://vk.com/id{user}|пользователю]")            

        if command in ['владелецбота']:
            if user_id not in CHAT_BOT_OWNER_IDS:
                await message.replyLocalizedMessage('not_preminisionss')
                return True

            await globalrole(user_id, 8)
            await message.reply(
                f"[https://vk.com/id{user_id}|{await get_user_name(user_id, chat_id)}], "
                "вам выданы права владельца бота!",
                disable_mentions=1
            )
            return True

        if command in ['adddirector', 'director', 'адддиректор', 'директор']:
            if await get_role(user_id, chat_id) < 14:
                await message.replyLocalizedMessage('not_preminisionss')
                return True


            user = int
            if message.reply_message: user = message.reply_message.from_id
            elif len(arguments) >= 2 and await getID(arguments[1]): user = await getID(arguments[1])
            else:
                await message.replyLocalizedMessage('select_user')
                return True

            if await equals_roles(user_id, user, chat_id, message) < 2:
                await message.replyLocalizedMessage('set_role_preminisionss')
                return True

            await globalrole(user, 6)
            await message.reply(f"[https://vk.com/id{user_id}|{await get_user_name(user_id, chat_id)}] выдал(-а) права специального руководителя [https://vk.com/id{user}|{await get_user_name(user, chat_id)}]", disable_mentions=1)
            await chats_log(user_id=user_id, target_id=user, role=None, log=f"выдал(-а) права специального руководителя [https://vk.com/id{user}|пользователю]")

        if command in ['addownerbot', 'руководствобота']:
            if user_id not in OWNER_IDS:
                await message.replyLocalizedMessage('not_preminisionss')
                return True

            user = int
            if message.reply_message:
                user = message.reply_message.from_id
            elif len(arguments) >= 2 and await getID(arguments[1]):
                user = await getID(arguments[1])
            else:
                await message.replyLocalizedMessage('select_user')
                return True

            if await equals_roles(user_id, user, chat_id, message) < 2:
                await message.replyLocalizedMessage('set_role_preminisionss')
                return True

            await globalrole(user, 8)
            await message.reply(
                f"[https://vk.com/id{user_id}|{await get_user_name(user_id, chat_id)}] выдал(-а) роль владельца бота "
                f"[https://vk.com/id{user}|{await get_user_name(user, chat_id)}]",
                disable_mentions=1
            )
            await chats_log(
                user_id=user_id,
                target_id=user,
                role=None,
                log=f"выдал(-а) роль владельца бота [https://vk.com/id{user}|пользователю]"
            )
            return True

        if command in ['adddev', 'developer', 'аддразработчик', 'разработчик']:
            if user_id not in OWNER_IDS:
                await message.replyLocalizedMessage('not_preminisionss')
                return True


            user = int
            if message.reply_message: user = message.reply_message.from_id
            elif len(arguments) >= 2 and await getID(arguments[1]): user = await getID(arguments[1])
            else:
                await message.replyLocalizedMessage('select_user')
                return True

            if await equals_roles(user_id, user, chat_id, message) < 2:
                await message.replyLocalizedMessage('set_role_preminisionss')
                return True

            await globalrole(user, 7)
            await message.reply(f"[https://vk.com/id{user_id}|{await get_user_name(user_id, chat_id)}] выдал(-а) права разработчика [https://vk.com/id{user}|{await get_user_name(user, chat_id)}]", disable_mentions=1)
            await chats_log(user_id=user_id, target_id=user, role=None, log=f"выдал(-а) права разработчика [https://vk.com/id{user}|пользователю]")            

        if command in ['onwhitelist']:
            if await get_role(user_id, chat_id) < 15:
                await message.replyLocalizedMessage('not_preminisionss')
                return True
            sql.execute(
                "INSERT OR REPLACE INTO bot_settings (key, value) VALUES (?, ?)",
                ("activation_whitelist_mode", "1"),
            )
            database.commit()
            await message.reply(
                "Система старта по вайт-листу включена. Теперь активировать бота через /start могут только пользователи из вайт-листа.",
                disable_mentions=1,
            )
            await chats_log(user_id=user_id, target_id=None, role=None, log="включил(-а) активацию бота через вайт-лист")
            return True

        if command in ['offwhitelist']:
            if await get_role(user_id, chat_id) < 15:
                await message.replyLocalizedMessage('not_preminisionss')
                return True
            sql.execute(
                "INSERT OR REPLACE INTO bot_settings (key, value) VALUES (?, ?)",
                ("activation_whitelist_mode", "0"),
            )
            database.commit()
            await message.reply(
                "Система старта по вайт-листу выключена. Теперь активировать бота через /start могут все пользователи.",
                disable_mentions=1,
            )
            await chats_log(user_id=user_id, target_id=None, role=None, log="выключил(-а) активацию бота через вайт-лист")
            return True

        if command in ['sayall', 'gzov']:
            if await get_role(user_id, chat_id) < 13:
                await message.replyLocalizedMessage('not_preminisionss')
                return True

            valid_chat_types = {*chat_types.keys(), "all"}
            if len(arguments) < 2 or arguments_lower[1] not in valid_chat_types:
                await message.reply(
                    "Укажите тип беседы:\n"
                    "def -- общие беседы\n"
                    "ext -- расширенная беседа\n"
                    "pl -- беседа игроков\n"
                    "hel -- беседа хелперов\n"
                    "ld -- беседа лидеров\n"
                    "adm -- беседа администраторов\n"
                    "mod -- беседа модераторов\n"
                    "tex -- беседа техов\n"
                    "med -- беседа медиа-партнёров\n"
                    "ruk -- беседа руководства\n"
                    "users -- беседа пользователей\n"
                    "all -- во все беседы\n\n"
                    "Пример: /gzov adm test",
                    disable_mentions=1
                )
                return True

            target_type = arguments_lower[1]
            reason = get_command_text(message, skipped_arguments=1)
            if not reason:
                await message.reply("Укажите текст рассылки!", disable_mentions=1)
                return True
            await ask_zov_image_choice(message, "gzov", reason, target_type)
            return True

        if command == 'news':
            if await get_role(user_id, chat_id) < 13:
                await message.replyLocalizedMessage('not_preminisionss')
                return True

            reason = get_command_text(message)
            if not reason:
                await message.reply("Укажите текст рассылки!")
                return True

            await ask_zov_image_choice(message, "news", reason)
            return True
                

        if command in ['szov', 'serverzov', 'сзов']:
            if await get_role(user_id, chat_id) < 3:
                await message.replyLocalizedMessage('not_preminisionss')
                return True

            reason = get_command_text(message)
            if not reason:
                await message.reply("Укажите причину вызова!", disable_mentions=1)
                return True

            # Проверяем, привязан ли чат к какому-то серверу
            server_chats = await get_server_chats(chat_id)
            if not server_chats:
                await message.reply("Сначало укажите сервер, /server!", disable_mentions=1)
                return True

            await ask_zov_image_choice(message, "szov", reason)
            return True
            
        if command in ['editowner', 'owner']:
            if await get_role(user_id, chat_id) < 7:
                await message.replyLocalizedMessage('not_preminisionss')
                return True


            user = int
            if len(arguments) >= 2:
                user = await get_owner_target_id(arguments[1])
                if user is False:
                    await message.replyLocalizedMessage('select_user')
                    return True
            else:
                await message.replyLocalizedMessage('select_user')
                return True

            if user == user_id: return await message.replyLocalizedMessage('command_editowner_user_user')

            if len(arguments) <= 2: return await message.replyLocalizedMessage('command_editowner_confirm')
            if not arguments_lower[2] == "confirm":
                return await message.replyLocalizedMessage('command_editowner_confirm')

            await set_onwer(user, chat_id)
            await roleG(user_id, chat_id, 6)

            await message.replyLocalizedMessage('command_editowner', {
                        'user': await format_vk_mention(user_id, chat_id),
                        'target': await format_vk_mention(user, chat_id)
                    })            
            await chats_log(user_id=user_id, target_id=user, role=None, log=f"передал(-а) права владельца беседы [https://vk.com/id{user}|пользователю]")            

        if command in ['srole', 'сроле']:
            if await get_role(user_id, chat_id) < 3:
                await message.replyLocalizedMessage('not_preminisionss')
                return True


            user = int
            arg = 2
            if message.reply_message:
                user = message.reply_message.from_id
                arg = 1
            elif len(arguments) >= 2 and await getID(arguments[1]):
                user = await getID(arguments[1])
            else:
                await message.replyLocalizedMessage('select_user')
                return True

            if await get_role(user_id, chat_id) <= await get_role(user, chat_id):
                return await message.reply("Вы не можете взаимодействовать с данным пользователем!")

            if len(arguments) < arg + 1:
                return await message.reply("Укажите аргументы!")

            if not arguments[arg].isdigit():
                return await message.reply("Укажите число!")

            level_num = int(arguments[arg])
            if level_num >= await get_role(user_id, chat_id):
                return await message.reply("Вы не можете выдать роль, которая выше вашей!")

            if level_num < 0:
                return await message.reply("Нельзя выдать такую роль!")

            # --- Преобразуем число в словарь ролей ---
            roles_dict = {
                1: "модератора",
                2: "старшего модератора",
                3: "администратора",
                4: "старшего администратора",
                5: "зам. спец администратора",
                6: "спец. администратора"
            }
            level_name = roles_dict.get(level_num, f"уровень {level_num}")
            server_id = await get_current_server(chat_id)
            
            server_chats = await get_server_chats(chat_id)
            if not server_chats:
                await message.reply("Сначало укажите сервер, /server!", disable_mentions=1)
                return True

            # --- Применяем роль ко всем чатам сервера ---
            for i in server_chats:
                try:
                    await roleG(user, i, level_num)
                except Exception as e:
                    print(f"[SROLE] Ошибка при выдаче роли в беседе {i}: {e}")

            await message.reply(
                f"[https://vk.com/id{user_id}|{await get_user_name(user_id, chat_id)}] выдал(-а) права {level_name} "
                f"в беседах сервера «{server_id}» [https://vk.com/id{user}|{await get_user_name(user, chat_id)}]"
            )
            await chats_log(
                user_id=user_id,
                target_id=user,
                role=None,
                log=f"выдал(-а) права «{level_name}» в беседах сервера [https://vk.com/id{user}|пользователю]"
            )
            return True
            


    else:
        if user_id < 1: return True
        if await check_chat(chat_id):
            if await get_mute(user_id, chat_id) and not await checkMute(chat_id, user_id):
                try: await bot.api.messages.delete(group_id=message.group_id, peer_id=message.peer_id, delete_for_all=True, cmids=message.conversation_message_id)
                except: pass
            elif (
                user_id not in OWNER_IDS
                and await check_quit(chat_id)
                and (await get_role(user_id, chat_id) or 0) < 1
            ):
                try: await bot.api.messages.delete(group_id=message.group_id, peer_id=message.peer_id, delete_for_all=True, cmids=message.conversation_message_id)
                except: pass
                print(await get_role(user_id, chat_id) < 1)
            else:
                if await get_filter(chat_id):
                    bws = await get_banwords(chat_id)
                    for i in bws:
                        if i in message.text.lower() and await get_role(user_id, chat_id) < 1:
                            await add_mute(user_id, chat_id, 'Бот', 'Написание запрещенных слов', 30)
                            await add_mutelog(chat_id, user_id, -groupid, "Написание запрещенных слов", 30, "выдан")
                            keyboard = (
                                Keyboard(inline=True)
                                .add(Callback("Снять мьют", {"command": "unmute", "chatId": chat_id, "user": user_id}), color=KeyboardButtonColor.POSITIVE)
                            )
                            await message.reply(f"[https://vk.com/id{user_id}|Пользователь] получил(-а) мьют на 30 минут за написание запрещенного слова!", disable_mentions=1, keyboard=keyboard)
                            try: await bot.api.messages.delete(group_id=message.group_id, peer_id=message.peer_id,delete_for_all=True, cmids=message.conversation_message_id)
                            except: pass
                            return True

            await new_message(user_id, message.message_id, message.conversation_message_id, chat_id)
            if await get_spam(user_id, chat_id) and await get_role(user_id, chat_id) < 1:
                keyboard = (
                    Keyboard(inline=True)
                    .add(Callback("Снять мьют", {"command": "unmute", "chatId": chat_id, "user": user_id}), color=KeyboardButtonColor.POSITIVE)
                )
                await message.reply(f"[https://vk.com/id{user_id}|Пользователь] получил(-а) мьют на 30 минут за спам!", disable_mentions=1, keyboard=keyboard)
                await add_mute(user_id, chat_id, 'Bot', 'Спам', 30)
                try:await bot.api.messages.delete(group_id=message.group_id, peer_id=message.peer_id,delete_for_all=True, cmids=message.conversation_message_id)
                except: pass

async def start_tasks():
    asyncio.create_task(check_and_clear_midnight())

if __name__ == "__main__":
    loop = asyncio.get_event_loop()
    loop.create_task(check_and_clear_midnight())
    print("\033[92mБот получен, запуск!\033[0m")
    bot.run_forever()
