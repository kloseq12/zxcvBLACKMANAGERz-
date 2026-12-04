import asyncio
import json
import random
import re
import time
from datetime import datetime, timedelta, timezone

from vkbottle import Callback, Keyboard, KeyboardButtonColor

VIP_PRICE = 500_000
VIP_DURATION = 30 * 24 * 60 * 60
PRIZE_COOLDOWN = 2 * 60 * 60
DUEL_LIFETIME = 2 * 60
DICE_TABLE_LIFETIME = 5 * 60
DICE_MIN_BET = 100_000
DICE_DEALER_COMMISSION_PERCENT = 10
CASINO_MIN_BET = 10_000
REGULAR_DAILY_TRANSFER_LIMIT = 2_500_000
VIP_DAILY_TRANSFER_LIMIT = 5_000_000
GLOBAL_ROLE_LEVEL = 9
# Новая экономика: полный запас на 2 дня стоит 20 млн и приносит 48–72 млн.
BUSINESS_PRICE = 500_000_000
BUSINESS_PRODUCT_PRICE = 200_000
BUSINESS_MIN_HOURLY_INCOME = 1_000_000
BUSINESS_MAX_HOURLY_INCOME = 1_500_000
# 100 продуктов обеспечивают работу одного бизнеса ровно на 48 часов.
BUSINESS_PRODUCT_DURATION = 2 * 24 * 60 * 60 // 100
BUSINESS_MAX_PRODUCTS = 100
BUSINESS_MENU_PAGE_SIZE = 8
BUSINESS_TYPE_LIMIT = 100
BUSINESS_TYPES = {
    1: {"name": "Кофейня", "price": 50_000_000, "product_price": 25_000, "income": (120_000, 180_000)},
    2: {"name": "Цветочный магазин", "price": 90_000_000, "product_price": 40_000, "income": (220_000, 320_000)},
    3: {"name": "Пекарня", "price": 150_000_000, "product_price": 65_000, "income": (350_000, 500_000)},
    4: {"name": "Автомойка", "price": 250_000_000, "product_price": 110_000, "income": (600_000, 850_000)},
    5: {"name": "Мини-маркет", "price": 400_000_000, "product_price": 160_000, "income": (950_000, 1_300_000)},
    6: {"name": "Ресторан", "price": 650_000_000, "product_price": 250_000, "income": (1_500_000, 2_100_000)},
    7: {"name": "АЗС", "price": 1_000_000_000, "product_price": 400_000, "income": (2_400_000, 3_400_000)},
    8: {"name": "Отель", "price": 1_600_000_000, "product_price": 650_000, "income": (3_800_000, 5_200_000)},
    9: {"name": "IT-компания", "price": 2_500_000_000, "product_price": 1_000_000, "income": (6_000_000, 8_500_000)},
    10: {"name": "Завод", "price": 4_000_000_000, "product_price": 1_600_000, "income": (10_000_000, 14_000_000)},
}
DEPOSIT_OPTIONS = {
    3: 25,
    6: 50,
    10: 100,
}

GAME_HELP_HOME_TEXT = "🎮 Выберите раздел игровых команд:"
GAME_HELP_SECTIONS = {
    "main": (
        "🎮 Основные команды:\n"
        "/баланс — посмотреть свой или чужой баланс\n"
        "/buyvip — купить VIP-статус\n"
        "/приз — получить ежедневный приз\n"
        "/топ — топ-10 богатых игроков"
    ),
    "bank": (
        "🏛 Банковские команды:\n"
        "/положить — положить деньги в банк\n"
        "/снять — снять деньги из банка\n"
        "/передать — передать деньги пользователю\n"
        "/открытьдепозит — открыть депозит\n"
        "/закрытьдепозит — закрыть завершённый депозит"
    ),
    "duels": (
        "⚔ Дуэли:\n"
        "/дуэль — начать денежную дуэль"
    ),
    "business": (
        "🏪 Бизнесы:\n"
        "/бизнес — статистика и меню отдельных бизнесов\n"
        "/купбиз <тип 1–10> [количество] — купить до 100 бизнесов типа\n"
        "/ппрод <ID> <1–100> — пополнить продукты одного бизнеса\n"
        "/ппрод все — заполнить все бизнесы до 100 продуктов\n"
        "/снятьбиз <сумма|всё> — вывести общую прибыль в банк\n"
        "/продатьбиз <1–100> — продать бизнесы за 67% стоимости\n"
        "/топбиз — топ-10 бизнесменов\n\n"
        "Типы: 1 Кофейня, 2 Цветочный магазин, 3 Пекарня, 4 Автомойка,\n"
        "5 Мини-маркет, 6 Ресторан, 7 АЗС, 8 Отель, 9 IT-компания, 10 Завод.\n"
        "У каждого типа максимум 100 бизнесов; 100 продуктов хватает на 2 дня."
    ),
    "entertainment": (
        "🎰 Развлечения:\n"
        "/казино — сыграть в казино\n"
        "/рулетка — сыграть в рулетку"
    ),
    "charity": (
        "💝 Благотворительность:\n"
        "/благо — пожертвовать деньги\n"
        "/топблаго — посмотреть топ благотворителей"
    ),
    "dealer": (
        "🎲 Команды крупье:\n"
        "/кости -- создать стол\n"
        "/удалитьстол — удалить свой активный стол"
    ),
}


def format_money(value: int) -> str:
    return f"{int(value):,}".replace(",", ".")


def format_businesses(value: int) -> str:
    value = int(value)
    last_two = value % 100
    last_one = value % 10
    if 11 <= last_two <= 14:
        word = "бизнесов"
    elif last_one == 1:
        word = "бизнес"
    elif 2 <= last_one <= 4:
        word = "бизнеса"
    else:
        word = "бизнесов"
    return f"{format_money(value)} {word}"


def parse_money(value: str):
    cleaned = re.sub(r"[.\s,_₽]", "", value.lower())
    if not cleaned.isdigit():
        return None
    amount = int(cleaned)
    return amount if amount > 0 else None


def is_all_amount(value: str) -> bool:
    return value.strip().lower().replace("ё", "е") in {"все", "all"}


def format_duration(seconds: int) -> str:
    seconds = max(0, int(seconds))
    days, seconds = divmod(seconds, 86400)
    hours, seconds = divmod(seconds, 3600)
    minutes = seconds // 60
    parts = []
    if days:
        parts.append(f"{days}д")
    if hours or days:
        parts.append(f"{hours}ч")
    parts.append(f"{minutes}м")
    return " ".join(parts)


class GameManager:
    COMMANDS = {
        "игры", "games", "баланс", "balance", "buyvip", "положить",
        "снять", "передать", "дуэль", "duel", "приз", "выдать", "обнулить",
        "топ", "top", "топблаго", "благо", "пожертвовать",
        "казино", "casino", "рулетка", "раздача", "бизнес", "ппрод", "снятьбиз", "купитьбиз",
        "купбиз", "продбиз", "продатьбиз", "топбиз",
        "открытьдепозит", "закрытьдепозит",
        "выдатьбиз", "обнулитьбиз",
        "сетлимит", "setlimit",
        "сброситьбаланс", "выдатьсмс", "обнулитьсмс",
        "поставитькрупье", "снятькрупье", "крупьелист", "удалитьстол", "кости",
    }

    def __init__(self, bot, database):
        self.bot = bot
        self.database = database
        self.sql = database.cursor()
        self._pending_resets = {}
        self._pending_business_resets = {}
        self._dice_lock = asyncio.Lock()
        self._create_tables()

    def _create_tables(self):
        self.sql.execute(
            """
            CREATE TABLE IF NOT EXISTS message_count_adjustments (
                user_id INTEGER NOT NULL,
                chat_id INTEGER NOT NULL,
                amount INTEGER NOT NULL DEFAULT 0,
                PRIMARY KEY (user_id, chat_id)
            )
            """
        )
        self.sql.execute(
            """
            CREATE TABLE IF NOT EXISTS game_users (
                user_id INTEGER PRIMARY KEY,
                balance TEXT NOT NULL DEFAULT '0',
                bank TEXT NOT NULL DEFAULT '0',
                duel_wins INTEGER NOT NULL DEFAULT 0,
                duel_losses INTEGER NOT NULL DEFAULT 0,
                total_won TEXT NOT NULL DEFAULT '0',
                total_lost TEXT NOT NULL DEFAULT '0',
                transfers_sent TEXT NOT NULL DEFAULT '0',
                transfers_received TEXT NOT NULL DEFAULT '0',
                charity TEXT NOT NULL DEFAULT '0',
                vip_until INTEGER NOT NULL DEFAULT 0,
                last_prize INTEGER NOT NULL DEFAULT 0
            )
            """
        )
        self.sql.execute("PRAGMA table_info(game_users)")
        game_user_columns = {row[1] for row in self.sql.fetchall()}
        if "charity" not in game_user_columns:
            self.sql.execute(
                "ALTER TABLE game_users ADD COLUMN charity TEXT NOT NULL DEFAULT '0'"
            )
        self.sql.execute(
            """
            CREATE TABLE IF NOT EXISTS game_duels (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                creator_id INTEGER NOT NULL,
                opponent_id INTEGER,
                chat_id INTEGER NOT NULL,
                peer_id INTEGER NOT NULL,
                message_id INTEGER,
                amount TEXT NOT NULL,
                created_at INTEGER NOT NULL,
                status TEXT NOT NULL DEFAULT 'open',
                winner_id INTEGER
            )
            """
        )
        self.sql.execute(
            """
            CREATE TABLE IF NOT EXISTS game_top_visibility (
                user_id INTEGER PRIMARY KEY,
                is_visible INTEGER NOT NULL CHECK (is_visible IN (0, 1))
            )
            """
        )
        self.sql.execute(
            """
            CREATE TABLE IF NOT EXISTS game_daily_transfers (
                user_id INTEGER NOT NULL,
                transfer_day TEXT NOT NULL,
                amount TEXT NOT NULL DEFAULT '0',
                PRIMARY KEY (user_id, transfer_day)
            )
            """
        )
        self.sql.execute(
            """
            CREATE TABLE IF NOT EXISTS game_transfer_limits (
                user_id INTEGER PRIMARY KEY,
                daily_limit TEXT NOT NULL
            )
            """
        )
        self.sql.execute(
            """
            CREATE TABLE IF NOT EXISTS game_businesses (
                user_id INTEGER PRIMARY KEY,
                business_count INTEGER NOT NULL DEFAULT 0,
                products INTEGER NOT NULL DEFAULT 0,
                account TEXT NOT NULL DEFAULT '0',
                last_update INTEGER NOT NULL DEFAULT 0
            )
            """
        )
        self.sql.execute(
            """
            CREATE TABLE IF NOT EXISTS game_business_units (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                business_type INTEGER NOT NULL DEFAULT 1,
                products INTEGER NOT NULL DEFAULT 0 CHECK (products BETWEEN 0 AND 100),
                account TEXT NOT NULL DEFAULT '0',
                last_update INTEGER NOT NULL,
                created_at INTEGER NOT NULL
            )
            """
        )
        self.sql.execute("PRAGMA table_info(game_business_units)")
        business_unit_columns = {row[1] for row in self.sql.fetchall()}
        if "business_type" not in business_unit_columns:
            self.sql.execute(
                "ALTER TABLE game_business_units ADD COLUMN business_type INTEGER NOT NULL DEFAULT 1"
            )
        self.sql.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_game_business_units_user
            ON game_business_units (user_id, id)
            """
        )
        self.sql.execute(
            """
            CREATE TABLE IF NOT EXISTS game_settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            )
            """
        )
        # Новая система использует отдельную запись на каждый бизнес. Старые
        # агрегированные бизнесы нельзя корректно преобразовать в неё, поэтому
        # сбрасываем их один раз при первой установке этой версии.
        self.sql.execute(
            "SELECT value FROM game_settings WHERE key = 'business_system_version'"
        )
        business_system_version = self.sql.fetchone()
        if not business_system_version or business_system_version[0] != "2":
            self.sql.execute("DELETE FROM game_business_units")
            self.sql.execute("DELETE FROM game_businesses")
            self.sql.execute(
                "INSERT OR REPLACE INTO game_settings (key, value) VALUES (?, ?)",
                ("business_system_version", "2"),
            )
        self.sql.execute(
            """
            CREATE TABLE IF NOT EXISTS game_business_duels (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                creator_id INTEGER NOT NULL,
                opponent_id INTEGER,
                chat_id INTEGER NOT NULL,
                peer_id INTEGER NOT NULL,
                message_id INTEGER,
                amount INTEGER NOT NULL,
                created_at INTEGER NOT NULL,
                status TEXT NOT NULL DEFAULT 'open',
                winner_id INTEGER
            )
            """
        )
        if not business_system_version or business_system_version[0] != "2":
            self.sql.execute("DELETE FROM game_business_duels")
        self.sql.execute(
            """
            CREATE TABLE IF NOT EXISTS game_deposits (
                user_id INTEGER PRIMARY KEY,
                amount TEXT NOT NULL,
                duration_days INTEGER NOT NULL,
                interest_percent INTEGER NOT NULL,
                opened_at INTEGER NOT NULL,
                ends_at INTEGER NOT NULL
            )
            """
        )
        self.sql.execute(
            """
            CREATE TABLE IF NOT EXISTS game_giveaways (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                creator_id INTEGER NOT NULL,
                chat_id INTEGER NOT NULL,
                peer_id INTEGER NOT NULL,
                message_id INTEGER,
                amount TEXT NOT NULL,
                duration_label TEXT NOT NULL,
                ends_at INTEGER NOT NULL,
                status TEXT NOT NULL DEFAULT 'open'
            )
            """
        )
        self.sql.execute(
            """
            CREATE TABLE IF NOT EXISTS game_giveaway_participants (
                giveaway_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                PRIMARY KEY (giveaway_id, user_id)
            )
            """
        )
        self.sql.execute(
            """
            CREATE TABLE IF NOT EXISTS game_dice_dealers (
                user_id INTEGER PRIMARY KEY,
                appointed_by INTEGER NOT NULL,
                appointed_at INTEGER NOT NULL
            )
            """
        )
        self.sql.execute(
            """
            CREATE TABLE IF NOT EXISTS game_dice_tables (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                dealer_id INTEGER NOT NULL,
                chat_id INTEGER NOT NULL,
                peer_id INTEGER NOT NULL,
                message_id INTEGER,
                max_players INTEGER NOT NULL,
                bet TEXT NOT NULL,
                created_at INTEGER NOT NULL,
                status TEXT NOT NULL DEFAULT 'open',
                winner_id INTEGER,
                bank TEXT NOT NULL DEFAULT '0',
                commission TEXT NOT NULL DEFAULT '0'
            )
            """
        )
        self.sql.execute(
            """
            CREATE TABLE IF NOT EXISTS game_dice_participants (
                table_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                score INTEGER,
                PRIMARY KEY (table_id, user_id)
            )
            """
        )
        self.database.commit()
        self._recover_unfinished_duels()
        self._recover_unfinished_business_duels()

    def _recover_unfinished_duels(self):
        """После перезапуска возвращает зарезервированные ставки создателям."""
        self.sql.execute(
            "SELECT id, creator_id, amount FROM game_duels WHERE status = 'open'"
        )
        duels = self.sql.fetchall()
        for duel_id, creator_id, amount in duels:
            creator = self._user(creator_id)
            self.sql.execute(
                "UPDATE game_users SET balance = ? WHERE user_id = ?",
                (str(creator[0] + int(amount)), creator_id),
            )
            self.sql.execute(
                "UPDATE game_duels SET status = 'expired' WHERE id = ?",
                (duel_id,),
            )
        self.database.commit()

    def _recover_unfinished_business_duels(self):
        self.sql.execute(
            """
            SELECT id, creator_id, amount
            FROM game_business_duels WHERE status = 'open'
            """
        )
        duels = self.sql.fetchall()
        for duel_id, creator_id, amount in duels:
            business_count, _, _, _ = self._business(creator_id)
            self.sql.execute(
                """
                UPDATE game_businesses SET business_count = ?
                WHERE user_id = ?
                """,
                (business_count + int(amount), int(creator_id)),
            )
            self.sql.execute(
                """
                UPDATE game_business_duels SET status = 'expired'
                WHERE id = ?
                """,
                (duel_id,),
            )
        self.database.commit()

    def _ensure_user(self, user_id: int):
        self.sql.execute(
            "INSERT OR IGNORE INTO game_users (user_id) VALUES (?)",
            (int(user_id),),
        )
        self.database.commit()

    def _user(self, user_id: int):
        self._ensure_user(user_id)
        self.sql.execute(
            """
            SELECT balance, bank, duel_wins, duel_losses, total_won,
                   total_lost, transfers_sent, transfers_received,
                   vip_until, last_prize
            FROM game_users WHERE user_id = ?
            """,
            (int(user_id),),
        )
        row = list(self.sql.fetchone())
        for index in (0, 1, 4, 5, 6, 7):
            row[index] = int(row[index])
        return row

    def _ensure_business(self, user_id: int):
        # Таблица game_businesses сохранена для совместимости со старой БД.
        # Актуальные данные находятся в game_business_units.
        return None

    def _business(self, user_id: int, accrue: bool = True):
        units = self._business_units(user_id, accrue=accrue)
        return (
            len(units),
            sum(unit[3] for unit in units),
            sum(unit[4] for unit in units),
            min((unit[5] for unit in units), default=int(time.time())),
        )

    def _business_units(self, user_id: int, accrue: bool = True):
        """Return the user's individual businesses after accruing their income."""
        self.sql.execute(
            """
            SELECT id, user_id, business_type, products, account, last_update, created_at
            FROM game_business_units
            WHERE user_id = ?
            ORDER BY id
            """,
            (int(user_id),),
        )
        units = [
            (int(row[0]), int(row[1]), int(row[2]), int(row[3]), int(row[4]), int(row[5]), int(row[6]))
            for row in self.sql.fetchall()
        ]
        if not accrue or not units:
            return units

        now = int(time.time())
        updated_units = []
        for business_id, owner_id, business_type, products, account, last_update, created_at in units:
            elapsed_products = max(0, (now - last_update) // BUSINESS_PRODUCT_DURATION)
            used_products = min(products, elapsed_products)
            if used_products:
                income_min, income_max = BUSINESS_TYPES.get(business_type, BUSINESS_TYPES[1])["income"]
                min_income = income_min * used_products * BUSINESS_PRODUCT_DURATION // 3600
                max_income = income_max * used_products * BUSINESS_PRODUCT_DURATION // 3600
                account += random.randint(min_income, max_income)
                products -= used_products
                last_update += elapsed_products * BUSINESS_PRODUCT_DURATION
                self.sql.execute(
                    """
                    UPDATE game_business_units
                    SET products = ?, account = ?, last_update = ?
                    WHERE id = ? AND user_id = ?
                    """,
                    (products, str(account), last_update, business_id, int(user_id)),
                )
            updated_units.append((business_id, owner_id, business_type, products, account, last_update, created_at))
        self.database.commit()
        return updated_units

    def _business_unit(self, user_id: int, business_id: int, accrue: bool = True):
        for unit in self._business_units(user_id, accrue=accrue):
            if unit[0] == int(business_id):
                return unit
        return None

    def _create_businesses(self, user_id: int, business_type: int, count: int):
        now = int(time.time())
        self.sql.executemany(
            """
            INSERT INTO game_business_units (user_id, business_type, products, account, last_update, created_at)
            VALUES (?, ?, 0, '0', ?, ?)
            """,
            [(int(user_id), int(business_type), now, now) for _ in range(int(count))],
        )

    def _withdraw_business_income(self, user_id: int, amount: int, business_id=None):
        units = (
            [self._business_unit(user_id, business_id)]
            if business_id is not None
            else self._business_units(user_id)
        )
        units = [unit for unit in units if unit]
        available = sum(unit[4] for unit in units)
        if amount < 1 or amount > available:
            return 0
        remaining = int(amount)
        for unit in units:
            if not remaining:
                break
            taken = min(unit[4], remaining)
            self.sql.execute(
                "UPDATE game_business_units SET account = ? WHERE id = ? AND user_id = ?",
                (str(unit[4] - taken), unit[0], int(user_id)),
            )
            remaining -= taken
        data = self._user(user_id)
        self.sql.execute(
            "UPDATE game_users SET bank = ? WHERE user_id = ?",
            (str(data[1] + amount), int(user_id)),
        )
        self.database.commit()
        return int(amount)

    def _business_menu_keyboard(self, user_id: int, units, page: int):
        page = max(1, int(page))
        start = (page - 1) * BUSINESS_MENU_PAGE_SIZE
        visible_units = units[start:start + BUSINESS_MENU_PAGE_SIZE]
        keyboard = Keyboard(inline=True)
        for unit in visible_units:
            keyboard.add(
                Callback(
                    f"#{unit[0]} {BUSINESS_TYPES[unit[2]]['name']} ({unit[3]}/100)",
                    {
                        "command": "game_business_view",
                        "business_id": unit[0],
                        "viewer": int(user_id),
                        "page": page,
                    },
                ),
                color=KeyboardButtonColor.PRIMARY,
            ).row()
        if len(units) > BUSINESS_MENU_PAGE_SIZE:
            if page > 1:
                keyboard.add(
                    Callback("◀", {"command": "game_business_menu", "viewer": int(user_id), "page": page - 1}),
                    color=KeyboardButtonColor.SECONDARY,
                )
            if start + BUSINESS_MENU_PAGE_SIZE < len(units):
                keyboard.add(
                    Callback("▶", {"command": "game_business_menu", "viewer": int(user_id), "page": page + 1}),
                    color=KeyboardButtonColor.SECONDARY,
                )
        return keyboard

    def _business_card_keyboard(self, user_id: int, business_id: int, page: int):
        return (
            Keyboard(inline=True)
            .add(Callback("Пополнить до 100", {"command": "game_business_refill", "business_id": business_id, "viewer": int(user_id), "page": page}), color=KeyboardButtonColor.PRIMARY)
            .row()
            .add(Callback("Снять прибыль", {"command": "game_business_withdraw", "business_id": business_id, "viewer": int(user_id), "page": page}), color=KeyboardButtonColor.POSITIVE)
            .row()
            .add(Callback("Продать бизнес", {"command": "game_business_sell", "business_id": business_id, "viewer": int(user_id), "page": page}), color=KeyboardButtonColor.NEGATIVE)
            .row()
            .add(Callback("← К списку", {"command": "game_business_menu", "viewer": int(user_id), "page": page}), color=KeyboardButtonColor.SECONDARY)
        )

    def _business_card_text(self, unit):
        business_type = BUSINESS_TYPES[unit[2]]
        work_seconds = unit[3] * BUSINESS_PRODUCT_DURATION
        min_income, max_income = business_type["income"]
        return (
            f"🏪 Бизнес #{unit[0]} — {business_type['name']}\n\n"
            f"📦 Продукты: {unit[3]}/{BUSINESS_MAX_PRODUCTS}\n"
            f"⏳ Осталось работы: {format_duration(work_seconds)}\n"
            f"📈 Доход в час: {format_money(min_income)}–{format_money(max_income)}₽\n"
            f"🏢 Прибыль на счёте: {format_money(unit[4])}₽\n\n"
            "100 продуктов хватает на 2 дня работы."
        )

    def _deposit(self, user_id: int):
        self.sql.execute(
            """
            SELECT amount, duration_days, interest_percent, opened_at, ends_at
            FROM game_deposits WHERE user_id = ?
            """,
            (int(user_id),),
        )
        row = self.sql.fetchone()
        if not row:
            return None
        return (
            int(row[0]),
            int(row[1]),
            int(row[2]),
            int(row[3]),
            int(row[4]),
        )

    def _is_global_manager(self, user_id: int) -> bool:
        try:
            self.sql.execute(
                "SELECT 1 FROM global_managers WHERE user_id = ?",
                (int(user_id),),
            )
            return self.sql.fetchone() is not None
        except Exception:
            return False

    def _daily_transfer_amount(self, user_id: int, transfer_day: str) -> int:
        self.sql.execute(
            """
            SELECT amount FROM game_daily_transfers
            WHERE user_id = ? AND transfer_day = ?
            """,
            (int(user_id), transfer_day),
        )
        row = self.sql.fetchone()
        return int(row[0]) if row else 0

    @staticmethod
    def _moscow_transfer_day() -> str:
        """Calendar day used for transfer limits, reset at 00:00 Moscow time."""
        return datetime.now(timezone(timedelta(hours=3))).date().isoformat()

    def _custom_daily_transfer_limit(self, user_id: int):
        self.sql.execute(
            "SELECT daily_limit FROM game_transfer_limits WHERE user_id = ?",
            (int(user_id),),
        )
        row = self.sql.fetchone()
        return int(row[0]) if row else None

    def _daily_transfer_limit(self, user_id: int, vip_until: int, role: int):
        """Return limit, or None when transfers are unlimited."""
        custom_limit = self._custom_daily_transfer_limit(user_id)
        if custom_limit is not None:
            return custom_limit
        if role >= GLOBAL_ROLE_LEVEL:
            return None
        return VIP_DAILY_TRANSFER_LIMIT if vip_until > int(time.time()) else REGULAR_DAILY_TRANSFER_LIMIT

    async def _name(self, user_id: int) -> str:
        try:
            users = await self.bot.api.users.get(user_ids=[int(user_id)])
            if users:
                return f"{users[0].first_name} {users[0].last_name}"
        except Exception:
            pass
        return str(user_id)

    async def _mention(self, user_id: int) -> str:
        return f"[id{int(user_id)}|{await self._name(user_id)}]"

    async def _resolve_user(self, value: str):
        value = value.strip().rstrip("/")
        mention_match = re.match(r"^\[(?:id)?(\d+)\|", value, flags=re.IGNORECASE)
        if mention_match:
            return int(mention_match.group(1))
        value = re.sub(r"^https?://(?:www\.)?(?:vk\.com|vk\.ru)/", "", value)
        value = value.lstrip("@")
        match = re.fullmatch(r"(?:id)?(\d+)", value, flags=re.IGNORECASE)
        if match:
            return int(match.group(1))
        if not value:
            return None
        try:
            users = await self.bot.api.users.get(user_ids=[value])
            if users:
                return int(users[0].id)
        except Exception:
            pass
        return None

    def _is_dice_dealer(self, user_id: int) -> bool:
        self.sql.execute(
            "SELECT 1 FROM game_dice_dealers WHERE user_id = ?",
            (int(user_id),),
        )
        return self.sql.fetchone() is not None

    def _game_help_keyboard(self, viewer_id: int, dealer: bool, visited=None):
        visited = set(visited or [])
        sections = [
            ("🎮 Основное", "main"),
            ("🏛 Банк", "bank"),
            ("⚔ Дуэли", "duels"),
            ("🏪 Бизнесы", "business"),
            ("🎰 Развлечения", "entertainment"),
            ("💝 Благотворительность", "charity"),
        ]
        if dealer:
            sections.append(("🎲 Крупье", "dealer"))

        keyboard = Keyboard(inline=True)
        for index, (label, section) in enumerate(sections):
            if index and index % 2 == 0:
                keyboard.row()
            keyboard.add(
                Callback(
                    label,
                    {
                        "command": "game_help_section",
                        "section": section,
                        "viewer": int(viewer_id),
                        "visited": list(visited),
                    },
                ),
                color=(
                    KeyboardButtonColor.POSITIVE
                    if section in visited
                    else KeyboardButtonColor.SECONDARY
                ),
            )
        return keyboard

    @staticmethod
    def _game_help_back_keyboard(viewer_id: int, visited=None):
        return Keyboard(inline=True).add(
            Callback(
                "Назад",
                {
                    "command": "game_help_home",
                    "viewer": int(viewer_id),
                    "visited": list(visited or []),
                },
            ),
            color=KeyboardButtonColor.NEGATIVE,
        )

    async def _dice_target(self, message, arguments):
        if message.reply_message:
            return int(message.reply_message.from_id)
        if len(arguments) > 1:
            return await self._resolve_user(arguments[1])
        return None

    def _dice_keyboard(self, table_id: int):
        return (
            Keyboard(inline=True)
            .add(
                Callback(
                    "💰 Поставить ставку",
                    {"command": "game_dice_join", "table_id": int(table_id)},
                ),
                color=KeyboardButtonColor.PRIMARY,
            )
            .row()
            .add(
                Callback(
                    "🎲 Бросить кости",
                    {"command": "game_dice_roll", "table_id": int(table_id)},
                ),
                color=KeyboardButtonColor.POSITIVE,
            )
        )

    async def _dice_open_text(self, table_id: int) -> str:
        self.sql.execute(
            """
            SELECT dealer_id, max_players, bet
            FROM game_dice_tables WHERE id = ?
            """,
            (int(table_id),),
        )
        table = self.sql.fetchone()
        if not table:
            return "🎲 Стол не найден."
        dealer_id, max_players, bet = int(table[0]), int(table[1]), int(table[2])
        self.sql.execute(
            """
            SELECT user_id FROM game_dice_participants
            WHERE table_id = ? ORDER BY rowid
            """,
            (int(table_id),),
        )
        participant_ids = [int(row[0]) for row in self.sql.fetchall()]
        participant_mentions = []
        for participant_id in participant_ids:
            participant_mentions.append(f"• {await self._mention(participant_id)}")
        participants = (
            "\n".join(participant_mentions)
            if participant_mentions
            else "• Пока никто не поставил ставку"
        )
        bank = bet * len(participant_ids)
        return (
            "🎲 Началась игра в кости!\n"
            "Успейте сыграть!\n\n"
            f"Ставка: {format_money(bet)}₽\n"
            f"Количество участников: {len(participant_ids)}/{max_players}\n\n"
            f"Участники:\n{participants}\n\n"
            f"Крупье: {await self._mention(dealer_id)}\n"
            f"Банк: {format_money(bank)}₽"
        )

    async def _edit_dice_table(
        self,
        table_id: int,
        peer_id: int = None,
        conversation_message_id: int = None,
    ):
        self.sql.execute(
            """
            SELECT peer_id, message_id, status
            FROM game_dice_tables WHERE id = ?
            """,
            (int(table_id),),
        )
        table = self.sql.fetchone()
        if not table or table[2] != "open":
            return False
        text = await self._dice_open_text(table_id)
        keyboard = self._dice_keyboard(table_id)
        if peer_id is not None and conversation_message_id is not None:
            try:
                await self.bot.api.messages.edit(
                    peer_id=int(peer_id),
                    conversation_message_id=int(conversation_message_id),
                    message=text,
                    keyboard=keyboard,
                )
                return True
            except Exception:
                pass
        if table[1]:
            try:
                await self.bot.api.messages.edit(
                    peer_id=int(table[0]),
                    message_id=int(table[1]),
                    message=text,
                    keyboard=keyboard,
                )
                return True
            except Exception:
                try:
                    await self.bot.api.messages.edit(
                        peer_id=int(table[0]),
                        conversation_message_id=int(table[1]),
                        message=text,
                        keyboard=keyboard,
                    )
                    return True
                except Exception:
                    pass
        return False

    async def handle_message(self, message, command: str, arguments, role: int) -> bool:
        pending_key = (int(message.from_id), int(message.peer_id))
        pending_reset = self._pending_resets.get(pending_key)
        if pending_reset:
            if role < 14:
                self._pending_resets.pop(pending_key, None)
                await message.reply("Недостаточно прав.", disable_mentions=1)
                return True

            amount = parse_money((message.text or "").strip())
            if not amount:
                await message.reply(
                    "Напишите корректную сумму обнуления числом.",
                    disable_mentions=1,
                )
                return True

            target_id = int(pending_reset["target_id"])
            target = self._user(target_id)
            deducted = min(amount, target[0])
            self.sql.execute(
                "UPDATE game_users SET balance = ? WHERE user_id = ?",
                (str(target[0] - deducted), target_id),
            )
            self.database.commit()
            self._pending_resets.pop(pending_key, None)
            await message.reply(
                f"💰 С баланса пользователя {await self._mention(target_id)} "
                f"обнулено {format_money(deducted)}₽.",
                disable_mentions=1,
            )
            return True

        pending_business_reset = self._pending_business_resets.get(pending_key)
        if pending_business_reset:
            if role < 14:
                self._pending_business_resets.pop(pending_key, None)
                await message.reply("Недостаточно прав.", disable_mentions=1)
                return True

            count = parse_money((message.text or "").strip())
            if not count:
                await message.reply(
                    "Напишите корректное количество бизнесов числом.",
                    disable_mentions=1,
                )
                return True

            target_id = int(pending_business_reset["target_id"])
            business_count, _, _, _ = self._business(target_id)
            removed = min(count, business_count)
            self.sql.execute(
                "UPDATE game_businesses SET business_count = ? WHERE user_id = ?",
                (business_count - removed, target_id),
            )
            self.database.commit()
            self._pending_business_resets.pop(pending_key, None)
            await message.reply(
                f"👔 У пользователя {await self._mention(target_id)} "
                f"обнулено {format_businesses(removed)}.",
                disable_mentions=1,
            )
            return True

        if command not in self.COMMANDS:
            return False

        user_id = int(message.from_id)

        if command == "удалитьстол":
            if not self._is_dice_dealer(user_id):
                await message.reply(
                    "Эта команда доступна только крупье.",
                    disable_mentions=1,
                )
                return True
            async with self._dice_lock:
                self.sql.execute(
                    """
                    SELECT id, peer_id, message_id, bet
                    FROM game_dice_tables
                    WHERE peer_id = ? AND dealer_id = ? AND status = 'open'
                    ORDER BY id
                    """,
                    (int(message.peer_id), user_id),
                )
                tables = self.sql.fetchall()
                if not tables:
                    await message.reply(
                        "У вас нет активного стола с костями в этой беседе.",
                        disable_mentions=1,
                    )
                    return True

                table_messages = []
                refunded_players = 0
                for table_id, peer_id, message_id, bet in tables:
                    table_id, bet = int(table_id), int(bet)
                    self.sql.execute(
                        """
                        SELECT user_id FROM game_dice_participants
                        WHERE table_id = ?
                        """,
                        (table_id,),
                    )
                    participant_ids = [int(row[0]) for row in self.sql.fetchall()]
                    for participant_id in participant_ids:
                        player = self._user(participant_id)
                        self.sql.execute(
                            "UPDATE game_users SET balance = ? WHERE user_id = ?",
                            (str(player[0] + bet), participant_id),
                        )
                        refunded_players += 1
                    self.sql.execute(
                        """
                        UPDATE game_dice_tables SET status = 'deleted'
                        WHERE id = ? AND dealer_id = ? AND status = 'open'
                        """,
                        (table_id, user_id),
                    )
                    table_messages.append((int(peer_id), message_id))
                self.database.commit()

            for peer_id, message_id in table_messages:
                if not message_id:
                    continue
                try:
                    await self.bot.api.messages.delete(
                        cmids=[int(message_id)],
                        peer_id=peer_id,
                        delete_for_all=True,
                    )
                except Exception:
                    try:
                        await self.bot.api.messages.delete(
                            message_ids=[int(message_id)],
                            delete_for_all=True,
                        )
                    except Exception:
                        pass
            await message.reply(
                (
                    f"🎲 Ваш стол удалён.\n"
                    f"Ставки возвращены участникам: {refunded_players}."
                ),
                disable_mentions=1,
            )
            return True

        if command in {"поставитькрупье", "снятькрупье", "крупьелист"}:
            if role < 15:
                await message.reply("Недостаточно прав.", disable_mentions=1)
                return True

            if command == "крупьелист":
                self.sql.execute(
                    "SELECT user_id FROM game_dice_dealers ORDER BY appointed_at, user_id"
                )
                dealer_ids = [int(row[0]) for row in self.sql.fetchall()]
                dealer_lines = []
                for index, dealer_id in enumerate(dealer_ids, start=1):
                    dealer_lines.append(
                        f"{index}. {await self._mention(dealer_id)}"
                    )
                text = (
                    "\n".join(dealer_lines)
                    if dealer_lines
                    else "Список крупье пуст."
                )
                await message.reply(f"🎲 Список крупье:\n\n{text}", disable_mentions=1)
                return True

            target_id = await self._dice_target(message, arguments)
            if not target_id:
                await message.reply(
                    f"Использование: /{command} <пользователь> или ответом на сообщение.",
                    disable_mentions=1,
                )
                return True

            if command == "поставитькрупье":
                self.sql.execute(
                    """
                    INSERT OR IGNORE INTO game_dice_dealers
                        (user_id, appointed_by, appointed_at)
                    VALUES (?, ?, ?)
                    """,
                    (target_id, user_id, int(time.time())),
                )
                added = self.sql.rowcount > 0
                self.database.commit()
                await message.reply(
                    (
                        f"🎲 {await self._mention(target_id)} назначен(-а) крупье."
                        if added
                        else f"🎲 {await self._mention(target_id)} уже является крупье."
                    ),
                    disable_mentions=1,
                )
                return True

            self.sql.execute(
                "DELETE FROM game_dice_dealers WHERE user_id = ?",
                (target_id,),
            )
            removed = self.sql.rowcount > 0
            self.database.commit()
            await message.reply(
                (
                    f"🎲 {await self._mention(target_id)} снят(-а) с роли крупье."
                    if removed
                    else f"🎲 {await self._mention(target_id)} не является крупье."
                ),
                disable_mentions=1,
            )
            return True

        if command == "кости":
            if not self._is_dice_dealer(user_id):
                await message.reply("Эта команда доступна только крупье.", disable_mentions=1)
                return True
            if len(arguments) < 3:
                await message.reply(
                    "Использование: /кости <количество участников> <ставка>",
                    disable_mentions=1,
                )
                return True
            try:
                max_players = int(arguments[1])
            except (TypeError, ValueError):
                max_players = 0
            bet = parse_money(arguments[2])
            if max_players < 2:
                await message.reply(
                    "Минимальное количество участников — 2.",
                    disable_mentions=1,
                )
                return True
            if not bet:
                await message.reply("Укажите корректную ставку.", disable_mentions=1)
                return True
            if bet < DICE_MIN_BET:
                await message.reply(
                    f"Минимальная ставка в кости — {format_money(DICE_MIN_BET)}₽.",
                    disable_mentions=1,
                )
                return True
            self.sql.execute(
                """
                SELECT 1 FROM game_dice_tables
                WHERE dealer_id = ? AND status = 'open'
                """,
                (user_id,),
            )
            if self.sql.fetchone():
                await message.reply(
                    "У вас уже есть активный стол в кости.",
                    disable_mentions=1,
                )
                return True

            self.sql.execute(
                """
                INSERT INTO game_dice_tables
                    (dealer_id, chat_id, peer_id, max_players, bet, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    user_id,
                    int(message.chat_id),
                    int(message.peer_id),
                    max_players,
                    str(bet),
                    int(time.time()),
                ),
            )
            table_id = int(self.sql.lastrowid)
            self.database.commit()
            sent_id = await message.reply(
                await self._dice_open_text(table_id),
                disable_mentions=1,
                keyboard=self._dice_keyboard(table_id),
            )
            if isinstance(sent_id, int):
                self.sql.execute(
                    "UPDATE game_dice_tables SET message_id = ? WHERE id = ?",
                    (sent_id, table_id),
                )
                self.database.commit()
            asyncio.create_task(self._expire_empty_dice_table(table_id))
            return True

        if command in {"выдатьбиз", "обнулитьбиз"}:
            if role < 14:
                await message.reply("Недостаточно прав.", disable_mentions=1)
                return True

            target_id = None
            arg_index = 1
            if message.reply_message:
                target_id = int(message.reply_message.from_id)
            elif len(arguments) > 1:
                match = re.search(r"(?:id)?(\d+)", arguments[1])
                if match:
                    target_id = int(match.group(1))
                    arg_index = 2

            if not target_id:
                await message.reply(
                    "Укажите пользователя ответом на сообщение или по ID.",
                    disable_mentions=1,
                )
                return True

            if len(arguments) <= arg_index + 1:
                await message.reply(
                    f"Использование: /{command} <пользователь> <тип 1–10> <количество 1–100>",
                    disable_mentions=1,
                )
                return True
            try:
                business_type_id = int(arguments[arg_index])
            except ValueError:
                business_type_id = 0
            count = parse_money(arguments[arg_index + 1])
            if business_type_id not in BUSINESS_TYPES or not count or count > BUSINESS_TYPE_LIMIT:
                await message.reply(
                    "Укажите тип от 1 до 10 и количество от 1 до 100.",
                    disable_mentions=1,
                )
                return True

            units = self._business_units(target_id, accrue=False)
            typed_units = [unit for unit in units if unit[2] == business_type_id]
            business_name = BUSINESS_TYPES[business_type_id]["name"]
            if command == "выдатьбиз":
                if len(typed_units) + count > BUSINESS_TYPE_LIMIT:
                    await message.reply(
                        f"У пользователя уже {len(typed_units)}/{BUSINESS_TYPE_LIMIT} бизнесов типа «{business_name}».",
                        disable_mentions=1,
                    )
                    return True
                self._create_businesses(target_id, business_type_id, count)
                self.database.commit()
                await message.reply(
                    f"👔 Пользователю {await self._mention(target_id)} выдано "
                    f"{format_businesses(count)} типа «{business_name}».",
                    disable_mentions=1,
                )
                return True

            removed_units = typed_units[-count:]
            if len(removed_units) < count:
                await message.reply(
                    f"У пользователя только {len(typed_units)} бизнесов типа «{business_name}».",
                    disable_mentions=1,
                )
                return True
            placeholders = ", ".join("?" for _ in removed_units)
            self.sql.execute(
                f"DELETE FROM game_business_units WHERE user_id = ? AND id IN ({placeholders})",
                (target_id, *(unit[0] for unit in removed_units)),
            )
            self.database.commit()
            await message.reply(
                f"👔 У пользователя {await self._mention(target_id)} обнулено "
                f"{format_businesses(count)} типа «{business_name}».",
                disable_mentions=1,
            )
            return True

        if command in {"сетлимит", "setlimit"}:
            if role < 15:
                await message.reply("Недостаточно прав.", disable_mentions=1)
                return True

            target_id = None
            limit_index = 1
            if message.reply_message:
                target_id = int(message.reply_message.from_id)
            elif len(arguments) >= 3:
                target_id = await self._resolve_user(arguments[1])
                limit_index = 2

            if not target_id or len(arguments) <= limit_index:
                await message.reply(
                    "Использование: /сетлимит <пользователь> <сумма|-1> или ответом: /сетлимит <сумма|-1>",
                    disable_mentions=1,
                )
                return True

            try:
                daily_limit = int(arguments[limit_index].replace(".", "").replace(" ", ""))
            except ValueError:
                daily_limit = -2
            if daily_limit < -1:
                await message.reply("Укажите положительную сумму или -1 для снятия лимита.", disable_mentions=1)
                return True

            if daily_limit == -1:
                self.sql.execute("DELETE FROM game_transfer_limits WHERE user_id = ?", (target_id,))
                self.database.commit()
                await message.reply(
                    f"💸 Персональный дневной лимит для {await self._mention(target_id)} снят.",
                    disable_mentions=1,
                )
                return True

            self.sql.execute(
                "INSERT INTO game_transfer_limits (user_id, daily_limit) VALUES (?, ?) "
                "ON CONFLICT(user_id) DO UPDATE SET daily_limit = excluded.daily_limit",
                (target_id, str(daily_limit)),
            )
            self.database.commit()
            await message.reply(
                f"💸 Для {await self._mention(target_id)} установлен дневной лимит "
                f"{format_money(daily_limit)}₽. Он учитывается и сбрасывается в 00:00 МСК.",
                disable_mentions=1,
            )
            return True

        if command == "сброситьбаланс":
            if role < 15:
                await message.reply("Недостаточно прав.", disable_mentions=1)
                return True

            target_id = None
            if message.reply_message:
                target_id = int(message.reply_message.from_id)
            elif len(arguments) > 1:
                target_id = await self._resolve_user(arguments[1])

            if not target_id:
                await message.reply(
                    "Укажите пользователя ответом на сообщение или по ID.",
                    disable_mentions=1,
                )
                return True

            self._ensure_user(target_id)
            self._ensure_business(target_id)
            self.sql.execute(
                """
                UPDATE game_users
                SET balance = '0', bank = '0', duel_wins = 0,
                    duel_losses = 0, total_won = '0', total_lost = '0',
                    transfers_sent = '0', transfers_received = '0',
                    charity = '0', last_prize = 0
                WHERE user_id = ?
                """,
                (target_id,),
            )
            self.sql.execute("DELETE FROM game_business_units WHERE user_id = ?", (target_id,))
            self.sql.execute("DELETE FROM game_deposits WHERE user_id = ?", (target_id,))
            self.sql.execute("DELETE FROM game_daily_transfers WHERE user_id = ?", (target_id,))
            self.database.commit()
            await message.reply(
                f"💰 Баланс и вся статистика пользователя "
                f"{await self._mention(target_id)} полностью сброшены.",
                disable_mentions=1,
            )
            return True

        if command in {"выдатьсмс", "обнулитьсмс"}:
            if role < 15:
                await message.reply("Недостаточно прав.", disable_mentions=1)
                return True

            target_id = None
            amount_index = 1
            if message.reply_message:
                target_id = int(message.reply_message.from_id)
            elif len(arguments) > 1:
                target_id = await self._resolve_user(arguments[1])
                amount_index = 2

            if not target_id or target_id < 1:
                await message.reply(
                    "Укажите пользователя ответом на сообщение или по ID.",
                    disable_mentions=1,
                )
                return True

            try:
                self.sql.execute(
                    f"SELECT COUNT(*) FROM messages_{int(message.chat_id)} WHERE user_id = ?",
                    (target_id,),
                )
                real_count = int(self.sql.fetchone()[0])
            except Exception:
                real_count = 0

            if command == "выдатьсмс":
                if len(arguments) <= amount_index:
                    await message.reply(
                        "Использование: /выдатьсмс <пользователь> <количество> "
                        "или /выдатьсмс <количество> ответом на сообщение.",
                        disable_mentions=1,
                    )
                    return True
                try:
                    amount = int(arguments[amount_index])
                except (TypeError, ValueError):
                    amount = 0
                if amount <= 0:
                    await message.reply(
                        "Укажите количество сообщений больше нуля.",
                        disable_mentions=1,
                    )
                    return True
                self.sql.execute(
                    """
                    INSERT INTO message_count_adjustments (user_id, chat_id, amount)
                    VALUES (?, ?, ?)
                    ON CONFLICT(user_id, chat_id) DO UPDATE
                    SET amount = amount + excluded.amount
                    """,
                    (target_id, int(message.chat_id), amount),
                )
                response = (
                    f"💬 Пользователю {await self._mention(target_id)} "
                    f"выдано {amount} сообщений."
                )
            else:
                self.sql.execute(
                    """
                    INSERT INTO message_count_adjustments (user_id, chat_id, amount)
                    VALUES (?, ?, ?)
                    ON CONFLICT(user_id, chat_id) DO UPDATE SET amount = excluded.amount
                    """,
                    (target_id, int(message.chat_id), -real_count),
                )
                response = (
                    f"💬 Количество сообщений пользователя "
                    f"{await self._mention(target_id)} обнулено."
                )

            self.database.commit()
            await message.reply(response, disable_mentions=1)
            return True

        if command in {"игры", "games"}:
            await message.reply(
                GAME_HELP_HOME_TEXT,
                disable_mentions=1,
                keyboard=self._game_help_keyboard(
                    user_id,
                    self._is_dice_dealer(user_id),
                ),
            )
            return True

        if command in {"топ", "top"}:
            self.sql.execute(
                "SELECT user_id, balance, bank, vip_until FROM game_users"
            )
            game_users = self.sql.fetchall()

            self.sql.execute("SELECT user_id FROM global_managers")
            global_role_users = {int(row[0]) for row in self.sql.fetchall()}
            self.sql.execute("SELECT user_id, is_visible FROM game_top_visibility")
            visibility_overrides = {
                int(user_id): bool(is_visible)
                for user_id, is_visible in self.sql.fetchall()
            }

            visible_users = [
                row
                for row in game_users
                if visibility_overrides.get(
                    int(row[0]),
                    int(row[0]) not in global_role_users
                )
            ]
            richest_users = sorted(
                visible_users,
                key=lambda row: int(row[1]),
                reverse=True
            )[:10]

            if not richest_users:
                await message.reply(
                    "Топ еще не сформирован!",
                    disable_mentions=1
                )
                return True

            now = int(time.time())
            top_entries = []
            for place, (rich_user_id, balance, bank, vip_until) in enumerate(
                richest_users,
                start=1
            ):
                icon = "👑" if place == 1 else "🔱"
                status = "VIP" if int(vip_until) > now else "Отсутствует"
                top_entries.append(
                    f"Топ: {place} {icon}: {await self._mention(rich_user_id)} | "
                    f"{format_money(balance)}₽\n"
                    f"🏛 Счет в банке: {format_money(bank)}₽\n"
                    f"⭐️ Статус: {status}"
                )

            await message.reply(
                "💰 Самые богатые пользователи:\n\n" + "\n\n\n".join(top_entries),
                disable_mentions=1
            )
            return True

        if command == "раздача":
            if role < 14:
                await message.reply("Недостаточно прав.", disable_mentions=1)
                return True

            if len(arguments) < 3:
                await message.reply(
                    "💰 Пример: /раздача 1000000 10m\n\n"
                    "s - секунды\n"
                    "m - минуты\n"
                    "h - часы\n"
                    "d - дни",
                    disable_mentions=1
                )
                return True

            amount = parse_money(arguments[1])
            duration_match = re.fullmatch(r"(\d+)([smhd])", arguments[2].lower())
            if not amount or not duration_match:
                await message.reply(
                    "💰 Пример: /раздача 1000000 10m\n\n"
                    "s - секунды\n"
                    "m - минуты\n"
                    "h - часы\n"
                    "d - дни",
                    disable_mentions=1
                )
                return True

            duration_value = int(duration_match.group(1))
            if duration_value < 1:
                await message.reply("Время раздачи должно быть больше нуля.", disable_mentions=1)
                return True

            duration_unit = duration_match.group(2)
            duration_seconds = duration_value * {
                "s": 1,
                "m": 60,
                "h": 60 * 60,
                "d": 24 * 60 * 60,
            }[duration_unit]
            duration_label = f"{duration_value}{duration_unit}"
            ends_at = int(time.time()) + duration_seconds

            self.sql.execute(
                """
                INSERT INTO game_giveaways
                    (creator_id, chat_id, peer_id, amount, duration_label, ends_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    user_id,
                    message.chat_id,
                    message.peer_id,
                    str(amount),
                    duration_label,
                    ends_at
                )
            )
            giveaway_id = self.sql.lastrowid
            self.database.commit()

            keyboard = (
                Keyboard(inline=True)
                .add(
                    Callback(
                        "Вступить в раздачу",
                        {"command": "game_giveaway_join", "giveaway_id": giveaway_id}
                    ),
                    color=KeyboardButtonColor.POSITIVE
                )
            )
            sent_id = await message.reply(
                f"@all Новая раздача!\n\n"
                f"🎁 Создана раздача на {format_money(amount)}₽.\n"
                f"⏳ Время ожидания: {duration_label}\n"
                f"Нажмите кнопку ниже, чтобы вступить в розыгрыш.",
                keyboard=keyboard
            )
            if isinstance(sent_id, int):
                self.sql.execute(
                    "UPDATE game_giveaways SET message_id = ? WHERE id = ?",
                    (sent_id, giveaway_id)
                )
                self.database.commit()

            asyncio.create_task(self._finish_giveaway(giveaway_id))
            return True

        if command == "рулетка":
            if len(arguments) < 2:
                await message.reply(
                    "🎯 Использование: /рулетка <ставка>",
                    disable_mentions=1,
                )
                return True
            bet = parse_money(arguments[-1])
            if not bet:
                await message.reply(
                    "Ставка должна быть положительным числом.",
                    disable_mentions=1,
                )
                return True
            data = self._user(user_id)
            if bet > data[0]:
                await message.reply(
                    "Недостаточно денег для этой ставки.",
                    disable_mentions=1,
                )
                return True

            if random.random() < 0.30:
                payout = bet * 3
                profit = payout - bet
                self.sql.execute(
                    """
                    UPDATE game_users
                    SET balance = ?, total_won = ?
                    WHERE user_id = ?
                    """,
                    (
                        str(data[0] - bet + payout),
                        str(data[4] + profit),
                        user_id,
                    ),
                )
                result_text = (
                    "✅ ВЫИГРЫШ!\n"
                    f"💰 Выплата: {format_money(payout)}₽ (×3)"
                )
            else:
                self.sql.execute(
                    """
                    UPDATE game_users
                    SET balance = ?, total_lost = ?
                    WHERE user_id = ?
                    """,
                    (str(data[0] - bet), str(data[5] + bet), user_id),
                )
                result_text = (
                    "❌ ПРОИГРЫШ!\n"
                    f"💸 Потеряно: {format_money(bet)}₽"
                )
            self.database.commit()
            await message.reply(
                f"🎯 Рулетка\n"
                f"Ставка: {format_money(bet)}₽\n\n"
                f"{result_text}",
                disable_mentions=1,
            )
            return True

        if command in {"казино", "casino"}:
            if len(arguments) < 2:
                await message.reply(
                    "🎰 Укажи сумму ставки: /казино 10000",
                    disable_mentions=1
                )
                return True

            bet = parse_money(arguments[-1])
            if not bet:
                await message.reply(
                    "Ставка должна быть числом!",
                    disable_mentions=1
                )
                return True

            if bet < CASINO_MIN_BET:
                await message.reply(
                    f"Минимальная ставка должна быть — {format_money(CASINO_MIN_BET)}₽",
                    disable_mentions=1
                )
                return True

            data = self._user(user_id)
            if bet > data[0]:
                await message.reply(
                    "Недостаточно средств для ставки!",
                    disable_mentions=1
                )
                return True

            # Ровно 50% на выигрыш и 50% на проигрыш.
            if random.random() >= 0.5:
                self.sql.execute(
                    """
                    UPDATE game_users
                    SET balance = ?, total_lost = ?
                    WHERE user_id = ?
                    """,
                    (str(data[0] - bet), str(data[5] + bet), user_id)
                )
                self.database.commit()
                await message.reply(
                    f"🎰 Вы сыграли на ставку «{format_money(bet)}₽»\n"
                    f"Результат: ❌ ПРОИГРЫШ\n\n"
                    f"❌ В этот раз удача не на вашей стороне — вы проиграли!",
                    disable_mentions=1
                )
                return True

            bonus_emojis = ["💎", "🌑", "🔔"]
            result = random.choices(bonus_emojis, k=3)
            jackpot = result[0] == result[1] == result[2]
            base_win = bet * 2

            bonus_percent = 0
            if random.random() < 0.04:
                bonus_percent = random.choice([10, 20, 30, 40, 50])

            bonus_amount = int(base_win * bonus_percent / 100)
            win_amount = base_win + bonus_amount
            jackpot_text = ""
            if jackpot:
                win_amount *= 3
                jackpot_text = (
                    "\n🎰 ДЖЕКПОТ: 3 одинаковых значка! "
                    "Итоговый выигрыш x3"
                )

            profit = win_amount - bet
            self.sql.execute(
                """
                UPDATE game_users
                SET balance = ?, total_won = ?
                WHERE user_id = ?
                """,
                (
                    str(data[0] - bet + win_amount),
                    str(data[4] + win_amount),
                    user_id
                )
            )
            self.database.commit()

            if bonus_percent > 0:
                bonus_text = (
                    f"📈 Бонус к выигрышу: +{bonus_percent}% "
                    f"({format_money(bonus_amount)}₽)\n"
                )
            else:
                bonus_text = "📈 Бонус к выигрышу: не выпал\n"

            await message.reply(
                f"🎰 Вы сыграли на ставку «{format_money(bet)}₽»\n"
                f"Результат: {' '.join(result)}\n"
                f"Статус: ✅ ВЫИГРЫШ{jackpot_text}\n\n"
                f"💵 Базовый выигрыш: {format_money(base_win)}₽\n"
                f"{bonus_text}"
                f"💰 Итого выигрыш: {format_money(win_amount)}₽ "
                f"(чистая прибыль: {format_money(profit)}₽)",
                disable_mentions=1
            )
            return True

        if command == "топблаго":
            self.sql.execute(
                "SELECT user_id, charity FROM game_users"
            )
            game_users = self.sql.fetchall()

            self.sql.execute("SELECT user_id FROM global_managers")
            global_role_users = {int(row[0]) for row in self.sql.fetchall()}
            self.sql.execute("SELECT user_id, is_visible FROM game_top_visibility")
            visibility_overrides = {
                int(user_id): bool(is_visible)
                for user_id, is_visible in self.sql.fetchall()
            }

            visible_users = [
                row
                for row in game_users
                if visibility_overrides.get(
                    int(row[0]),
                    int(row[0]) not in global_role_users
                )
            ]
            top_donors = sorted(
                visible_users,
                key=lambda row: int(row[1]),
                reverse=True
            )[:10]

            if not top_donors or int(top_donors[0][1]) <= 0:
                await message.reply(
                    "Топ не сформирован!",
                    disable_mentions=1
                )
                return True

            entries = []
            for place, (donor_id, donated_amount) in enumerate(top_donors, start=1):
                if int(donated_amount) <= 0:
                    continue
                entries.append(
                    f"{place}. {await self._mention(donor_id)} — "
                    f"{format_money(donated_amount)}₽"
                )

            await message.reply(
                "🏆 Топ 10 благотворителей:\n\n" + "\n".join(entries),
                disable_mentions=1
            )
            return True

        if command in {"благо", "пожертвовать"}:
            if len(arguments) < 2:
                await message.reply(
                    "💰 Сумма должна быть числом, например: /благо 10",
                    disable_mentions=1
                )
                return True

            amount = parse_money(arguments[1])
            if not amount:
                await message.reply(
                    "💰 Сумма должна быть числом, например: /благо 10",
                    disable_mentions=1
                )
                return True

            self._ensure_user(user_id)
            self.sql.execute(
                "SELECT balance, charity FROM game_users WHERE user_id = ?",
                (user_id,)
            )
            balance, charity = self.sql.fetchone()
            balance = int(balance)
            charity = int(charity)

            if amount > balance:
                await message.reply(
                    "Недостаточно денег для пожертвования.",
                    disable_mentions=1
                )
                return True

            self.sql.execute(
                "UPDATE game_users SET balance = ?, charity = ? WHERE user_id = ?",
                (str(balance - amount), str(charity + amount), user_id)
            )
            self.database.commit()
            await message.reply(
                f"💝 {await self._mention(user_id)} пожертвовал "
                f"{format_money(amount)}₽ на благотворительность!",
                disable_mentions=1
            )
            return True

        if command == "бизнес":
            units = self._business_units(user_id)
            business_count = len(units)
            products = sum(unit[3] for unit in units)
            business_account = sum(unit[4] for unit in units)
            min_income = sum(BUSINESS_TYPES[unit[2]]["income"][0] for unit in units)
            max_income = sum(BUSINESS_TYPES[unit[2]]["income"][1] for unit in units)
            full_businesses = sum(1 for unit in units if unit[3] == BUSINESS_MAX_PRODUCTS)
            keyboard = self._business_menu_keyboard(user_id, units, page=1)
            await message.reply(
                "🏪 Ваши бизнесы\n\n"
                f"👔 Количество: {business_count}\n"
                f"📈 Доход в час: {format_money(min_income)}–"
                f"{format_money(max_income)}₽\n\n"
                f"📦 Продуктов всего: {format_money(products)}\n"
                f"✅ Полностью заполнено: {full_businesses}/{business_count}\n"
                f"🏢 На счету бизнесов: {format_money(business_account)}₽\n\n"
                "Цена продуктов зависит от типа бизнеса.\n"
                "Один продукт обеспечивает бизнес работой на 28 минут 48 секунд.\n"
                "100 продуктов хватает одному бизнесу на 2 дня.\n\n"
                "Выберите бизнес кнопкой ниже.",
                disable_mentions=1,
                keyboard=keyboard,
            )
            return True

        if command == "топбиз":
            self.sql.execute(
                """
                SELECT user_id, COUNT(*)
                FROM game_business_units
                GROUP BY user_id
                """
            )
            business_users = self.sql.fetchall()
            self.sql.execute("SELECT user_id FROM global_managers")
            global_role_users = {int(row[0]) for row in self.sql.fetchall()}
            richest_business_users = sorted(
                (
                    (int(target_id), int(count))
                    for target_id, count in business_users
                    if int(target_id) not in global_role_users
                ),
                key=lambda row: row[1],
                reverse=True,
            )[:10]
            if not richest_business_users:
                await message.reply(
                    "Топ бизнесменов ещё не сформирован.",
                    disable_mentions=1,
                )
                return True
            entries = [
                f"{place}. {await self._mention(target_id)} — "
                f"{format_businesses(count)}"
                for place, (target_id, count) in enumerate(
                    richest_business_users,
                    start=1,
                )
            ]
            await message.reply(
                "🏪 Топ-10 бизнесменов:\n\n" + "\n".join(entries),
                disable_mentions=1,
            )
            return True

        if command == "рулеткабиз":
            if len(arguments) < 2:
                await message.reply(
                    "🎯 Использование: /рулеткабиз <количество бизнесов>",
                    disable_mentions=1,
                )
                return True
            bet = parse_money(arguments[-1])
            if not bet:
                await message.reply(
                    "Ставка должна быть положительным числом.",
                    disable_mentions=1,
                )
                return True
            business_count, _, _, _ = self._business(user_id)
            if bet > business_count:
                await message.reply(
                    "Недостаточно бизнесов для этой ставки.",
                    disable_mentions=1,
                )
                return True

            if random.random() < 0.30:
                payout = bet * 3
                new_count = business_count - bet + payout
                result_text = (
                    "✅ ВЫИГРЫШ!\n"
                    f"👔 Выплата: {format_businesses(payout)} (×3)"
                )
            else:
                new_count = business_count - bet
                result_text = (
                    "❌ ПРОИГРЫШ!\n"
                    f"👔 Потеряно: {format_businesses(bet)}"
                )
            self.sql.execute(
                """
                UPDATE game_businesses SET business_count = ?
                WHERE user_id = ?
                """,
                (new_count, user_id),
            )
            self.database.commit()
            await message.reply(
                f"🎯 Рулетка бизнесов\n"
                f"Ставка: {format_businesses(bet)}\n\n"
                f"{result_text}",
                disable_mentions=1,
            )
            return True

        if command in {"продбиз", "продатьбиз"}:
            if len(arguments) < 2:
                await message.reply(
                    "Использование: /продатьбиз <количество>",
                    disable_mentions=1,
                )
                return True
            count = parse_money(arguments[1])
            if not count or count > BUSINESS_TYPE_LIMIT:
                await message.reply(
                    "Укажите количество от 1 до 100.",
                    disable_mentions=1,
                )
                return True
            units = self._business_units(user_id)
            if len(units) < count:
                await message.reply(
                    "У вас недостаточно бизнесов для продажи.",
                    disable_mentions=1,
                )
                return True
            business_ids = [unit[0] for unit in units[-count:]]
            refund = sum(BUSINESS_TYPES[unit[2]]["price"] * 67 // 100 for unit in units[-count:])
            data = self._user(user_id)
            self.sql.execute(
                "UPDATE game_users SET bank = ? WHERE user_id = ?",
                (str(data[1] + refund), user_id),
            )
            placeholders = ", ".join("?" for _ in business_ids)
            self.sql.execute(
                f"DELETE FROM game_business_units WHERE user_id = ? AND id IN ({placeholders})",
                (user_id, *business_ids),
            )
            self.database.commit()
            await message.reply(
                f"🏪 Продано: {format_businesses(count)}.\n"
                f"🏛 На банковский счёт возвращено {format_money(refund)}₽.",
                disable_mentions=1,
            )
            return True

        if command in {"купитьбиз", "купбиз"}:
            count = 1
            try:
                business_type_id = int(arguments[1])
            except (IndexError, ValueError):
                business_type_id = 0
            if len(arguments) > 2:
                count = parse_money(arguments[2])
            if business_type_id not in BUSINESS_TYPES or not count or count > BUSINESS_TYPE_LIMIT:
                await message.reply(
                    "Использование: /купбиз <тип 1–10> [количество 1–100]",
                    disable_mentions=1,
                )
                return True

            units = self._business_units(user_id, accrue=False)
            type_count = sum(1 for unit in units if unit[2] == business_type_id)
            if type_count + count > BUSINESS_TYPE_LIMIT:
                await message.reply(
                    f"У вас уже {type_count}/{BUSINESS_TYPE_LIMIT} бизнесов типа «{BUSINESS_TYPES[business_type_id]['name']}».",
                    disable_mentions=1,
                )
                return True

            data = self._user(user_id)
            business_type = BUSINESS_TYPES[business_type_id]
            total_price = business_type["price"] * count
            if data[1] < total_price:
                await message.reply(
                    f"Недостаточно денег на банковском счёте. Нужно "
                    f"{format_money(total_price)}₽.",
                    disable_mentions=1,
                )
                return True

            self.sql.execute(
                "UPDATE game_users SET bank = ? WHERE user_id = ?",
                (str(data[1] - total_price), user_id),
            )
            self._create_businesses(user_id, business_type_id, count)
            self.database.commit()
            await message.reply(
                f"🏪 Куплено: {format_businesses(count)} типа «{business_type['name']}».\n"
                f"💳 С банковского счёта списано {format_money(total_price)}₽.",
                disable_mentions=1,
            )
            return True

        if command == "ппрод":
            if len(arguments) < 2:
                await message.reply(
                    "Использование: /ппрод <ID бизнеса> <1–100> или /ппрод все",
                    disable_mentions=1,
                )
                return True
            buy_all = is_all_amount(arguments[1])
            if not buy_all and len(arguments) < 3:
                await message.reply(
                    "Укажите ID бизнеса и количество продуктов от 1 до 100.",
                    disable_mentions=1,
                )
                return True
            units = self._business_units(user_id)
            if not units:
                await message.reply(
                    "Сначала купите хотя бы один бизнес.",
                    disable_mentions=1,
                )
                return True
            data = self._user(user_id)
            if buy_all:
                empty_slots = sum(BUSINESS_MAX_PRODUCTS - unit[3] for unit in units)
                if empty_slots < 1:
                    await message.reply("Все бизнесы уже заполнены продуктами.", disable_mentions=1)
                    return True
                total_price = sum(
                    (BUSINESS_MAX_PRODUCTS - unit[3]) * BUSINESS_TYPES[unit[2]]["product_price"]
                    for unit in units
                )
                if data[1] < total_price:
                    await message.reply(
                        f"Недостаточно денег на банковском счёте. Нужно {format_money(total_price)}₽.",
                        disable_mentions=1,
                    )
                    return True
                for unit in units:
                    if unit[3] < BUSINESS_MAX_PRODUCTS:
                        self.sql.execute(
                            "UPDATE game_business_units SET products = ? WHERE id = ?",
                            (BUSINESS_MAX_PRODUCTS, unit[0]),
                        )
                product_count = empty_slots
            else:
                try:
                    business_id = int(arguments[1])
                except ValueError:
                    business_id = 0
                product_count = parse_money(arguments[2])
                unit = self._business_unit(user_id, business_id)
                if not unit:
                    await message.reply("Бизнес с таким ID не найден.", disable_mentions=1)
                    return True
                if not product_count or product_count > BUSINESS_MAX_PRODUCTS:
                    await message.reply("Можно пополнить от 1 до 100 продуктов.", disable_mentions=1)
                    return True
                if unit[3] + product_count > BUSINESS_MAX_PRODUCTS:
                    await message.reply(
                        f"В бизнесе #{business_id} осталось места только для "
                        f"{BUSINESS_MAX_PRODUCTS - unit[3]} продуктов.",
                        disable_mentions=1,
                    )
                    return True
                total_price = BUSINESS_TYPES[unit[2]]["product_price"] * product_count
                if data[1] < total_price:
                    await message.reply(
                        f"Недостаточно денег на банковском счёте. Нужно {format_money(total_price)}₽.",
                        disable_mentions=1,
                    )
                    return True
                self.sql.execute(
                    "UPDATE game_business_units SET products = ? WHERE id = ? AND user_id = ?",
                    (unit[3] + product_count, business_id, user_id),
                )
            self.sql.execute("UPDATE game_users SET bank = ? WHERE user_id = ?", (str(data[1] - total_price), user_id))
            self.database.commit()
            await message.reply(
                f"📦 Куплено продуктов: {format_money(product_count)}.\n"
                f"💳 С банковского счёта списано {format_money(total_price)}₽.",
                disable_mentions=1,
            )
            return True

        if command == "снятьбиз":
            _, _, business_account, _ = self._business(user_id)
            if len(arguments) < 2:
                await message.reply(
                    "Использование: /снятьбиз <сумма|всё>",
                    disable_mentions=1,
                )
                return True
            amount = (
                business_account
                if is_all_amount(arguments[1])
                else parse_money(arguments[1])
            )
            if not amount:
                await message.reply(
                    "На счету бизнесов пока нет денег.",
                    disable_mentions=1,
                )
                return True
            if amount > business_account:
                await message.reply(
                    "На счету бизнесов недостаточно денег.",
                    disable_mentions=1,
                )
                return True

            self._withdraw_business_income(user_id, amount)
            await message.reply(
                f"🏛 На банковский счёт зачислено {format_money(amount)}₽.",
                disable_mentions=1,
            )
            return True

        if command == "открытьдепозит":
            data = self._user(user_id)
            if data[8] <= int(time.time()):
                await message.reply(
                    "Открытие депозитов доступно только с активным VIP-статусом.",
                    disable_mentions=1,
                )
                return True
            if len(arguments) < 3:
                await message.reply(
                    "Использование: /открытьдепозит <3|6|10> <сумма>",
                    disable_mentions=1,
                )
                return True
            try:
                duration_days = int(arguments[1])
            except (TypeError, ValueError):
                duration_days = 0
            if duration_days not in DEPOSIT_OPTIONS:
                await message.reply(
                    "Депозит можно открыть только на 3, 6 или 10 дней.",
                    disable_mentions=1,
                )
                return True
            amount = parse_money(arguments[2])
            if not amount:
                await message.reply(
                    "Укажите корректную сумму депозита.",
                    disable_mentions=1,
                )
                return True
            if self._deposit(user_id):
                await message.reply(
                    "У вас уже есть открытый депозит. Сначала закройте его.",
                    disable_mentions=1,
                )
                return True
            if data[1] < amount:
                await message.reply(
                    "Недостаточно денег на банковском счёте.",
                    disable_mentions=1,
                )
                return True

            interest_percent = DEPOSIT_OPTIONS[duration_days]
            opened_at = int(time.time())
            ends_at = opened_at + duration_days * 24 * 60 * 60
            self.sql.execute(
                "UPDATE game_users SET bank = ? WHERE user_id = ?",
                (str(data[1] - amount), user_id),
            )
            self.sql.execute(
                """
                INSERT INTO game_deposits
                    (user_id, amount, duration_days, interest_percent,
                     opened_at, ends_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    user_id,
                    str(amount),
                    duration_days,
                    interest_percent,
                    opened_at,
                    ends_at,
                ),
            )
            self.database.commit()
            await message.reply(
                f"💸 Депозит {format_money(amount)}₽ на {duration_days} дн. "
                f"под {interest_percent}% успешно открыт!",
                disable_mentions=1,
            )
            return True

        if command == "закрытьдепозит":
            data = self._user(user_id)
            if data[8] <= int(time.time()):
                await message.reply(
                    "Закрытие депозитов доступно только с активным VIP-статусом.",
                    disable_mentions=1,
                )
                return True
            deposit = self._deposit(user_id)
            if not deposit:
                await message.reply(
                    "У вас нет открытого депозита.",
                    disable_mentions=1,
                )
                return True
            amount, duration_days, interest_percent, _, ends_at = deposit
            now = int(time.time())
            if now < ends_at:
                await message.reply(
                    f"Закрыть депозит можно через "
                    f"{format_duration(ends_at - now)}.",
                    disable_mentions=1,
                )
                return True

            payout = amount * (100 + interest_percent) // 100
            profit = payout - amount
            self.sql.execute(
                "UPDATE game_users SET bank = ? WHERE user_id = ?",
                (str(data[1] + payout), user_id),
            )
            self.sql.execute(
                "DELETE FROM game_deposits WHERE user_id = ?",
                (user_id,),
            )
            self.database.commit()
            await message.reply(
                f"💸 Депозит успешно закрыт!\n"
                f"🏛 На банковский счёт зачислено {format_money(payout)}₽.\n"
                f"📈 Прибыль: {format_money(profit)}₽.",
                disable_mentions=1,
            )
            return True

        if command in {"баланс", "balance"}:
            target_id = user_id
            if message.reply_message:
                target_id = int(message.reply_message.from_id)
            elif len(arguments) > 1:
                resolved_target = await self._resolve_user(arguments[1])
                if not resolved_target:
                    await message.reply(
                        "Не удалось определить пользователя.",
                        disable_mentions=1,
                    )
                    return True
                target_id = resolved_target

            target_is_global = self._is_global_manager(target_id)
            if (
                target_id != user_id
                and role < GLOBAL_ROLE_LEVEL
                and target_is_global
            ):
                await message.reply(
                    "Вы не можете посмотреть баланс данного пользователя!",
                    disable_mentions=1,
                )
                return True

            data = self._user(target_id)
            business_count, _, business_account, _ = self._business(target_id)
            deposit = self._deposit(target_id)
            now = int(time.time())
            status = "VIP" if data[8] > now else "отсутствует"
            transfer_day = self._moscow_transfer_day()
            daily_transferred = self._daily_transfer_amount(target_id, transfer_day)
            target_role = GLOBAL_ROLE_LEVEL if target_is_global else 0
            daily_limit = self._daily_transfer_limit(target_id, data[8], target_role)
            if daily_limit is None:
                transfer_limit_text = "без лимита"
            else:
                transfer_limit_text = (
                    f"{format_money(daily_transferred)}/"
                    f"{format_money(daily_limit)}"
                )
                if daily_transferred >= daily_limit:
                    transfer_limit_text += " — лимит уже закончился"
            text = (
                f"💰 У пользователя {await self._mention(target_id)} "
                f"{format_money(data[0])}₽\n"
                f"🏛 Счет в банке: {format_money(data[1])}₽\n"
                f"🏆 Дуэлей выиграно: {data[2]}\n"
                f"💔 Дуэлей проиграно: {data[3]}\n"
                f"🎉 Всего выиграно: {format_money(data[4])}₽\n"
                f"💰 Всего проиграно: {format_money(data[5])}₽\n"
                f"📤 Отправлено переводами: {format_money(data[6])}₽\n"
                f"📥 Получено переводами: {format_money(data[7])}₽\n"
                f"💸 Лимит на сегодня: {transfer_limit_text}\n"
                f"👔 Кол-во бизнесов: {format_money(business_count)}\n"
                f"🏢 На счету бизнесов: {format_money(business_account)}₽\n"
            )
            if deposit:
                deposit_amount, deposit_days, deposit_percent, _, deposit_ends = deposit
                withdraw_text = (
                    format_duration(deposit_ends - now)
                    if now < deposit_ends
                    else "можно выводить!"
                )
                text += (
                    f"💸 Депозит: {format_money(deposit_amount)}₽ "
                    f"на {deposit_days} дн. под {deposit_percent}%\n"
                    f"⏳ До вывода: {withdraw_text}\n"
                )
            text += f"⭐ Статус: {status}"
            if data[8] > now:
                text += f"\n⏳ До окончания статуса: {format_duration(data[8] - now)}"
            await message.reply(text, disable_mentions=1)
            return True

        if command == "buyvip":
            data = self._user(user_id)
            now = int(time.time())
            if data[8] > now:
                await message.reply(
                    f"VIP статус уже активен. До окончания: "
                    f"{format_duration(data[8] - now)}.",
                    disable_mentions=1,
                )
                return True
            if data[0] < VIP_PRICE:
                await message.reply(
                    f"Недостаточно денег. VIP стоит {format_money(VIP_PRICE)}₽.",
                    disable_mentions=1,
                )
                return True
            vip_until = now + VIP_DURATION
            self.sql.execute(
                "UPDATE game_users SET balance = ?, vip_until = ? WHERE user_id = ?",
                (str(data[0] - VIP_PRICE), vip_until, user_id),
            )
            self.database.commit()
            await message.reply(
                f"⭐ VIP статус куплен на 30 дней за {format_money(VIP_PRICE)}₽.",
                disable_mentions=1,
            )
            return True

        if command in {"положить", "снять"}:
            if len(arguments) < 2:
                await message.reply(f"Использование: /{command} <сумма|все>", disable_mentions=1)
                return True
            data = self._user(user_id)
            source = data[0] if command == "положить" else data[1]
            amount = source if is_all_amount(arguments[1]) else parse_money(arguments[1])
            if not amount:
                await message.reply("Укажите корректную сумму.", disable_mentions=1)
                return True
            if amount > source:
                await message.reply("Недостаточно денег.", disable_mentions=1)
                return True
            if command == "положить":
                values = (str(data[0] - amount), str(data[1] + amount), user_id)
                query = "UPDATE game_users SET balance = ?, bank = ? WHERE user_id = ?"
                action = "положили в банк"
            else:
                values = (str(data[1] - amount), str(data[0] + amount), user_id)
                query = "UPDATE game_users SET bank = ?, balance = ? WHERE user_id = ?"
                action = "сняли с банковского счета"
            self.sql.execute(query, values)
            self.database.commit()
            await message.reply(f"🏛 Вы {action} {format_money(amount)}₽.", disable_mentions=1)
            return True

        if command == "передать":
            target_id = None
            amount_index = 1
            if message.reply_message:
                target_id = int(message.reply_message.from_id)
            elif len(arguments) > 1:
                target_id = await self._resolve_user(arguments[1])
                if target_id:
                    # VK может развернуть @id в упоминание с именем из нескольких слов,
                    # поэтому сумма в прямой команде всегда берётся последним аргументом.
                    amount_index = len(arguments) - 1

            if (
                not target_id
                or len(arguments) <= amount_index
                or (not message.reply_message and len(arguments) < 3)
            ):
                await message.reply(
                    "💸 Пример: /передать @letsgggoo 1000",
                    disable_mentions=1,
                )
                return True
            if target_id == user_id:
                await message.reply("Нельзя передать деньги самому себе.", disable_mentions=1)
                return True

            amount = parse_money(arguments[amount_index])
            if not amount:
                await message.reply("Укажите корректную сумму.", disable_mentions=1)
                return True

            sender = self._user(user_id)
            if sender[0] < amount:
                await message.reply("Недостаточно денег для перевода.", disable_mentions=1)
                return True

            now = int(time.time())
            transfer_day = self._moscow_transfer_day()
            daily_transferred = self._daily_transfer_amount(user_id, transfer_day)
            daily_limit = self._daily_transfer_limit(user_id, sender[8], role)
            if daily_limit is not None:
                if daily_transferred >= daily_limit:
                    await message.reply(
                        "💸 Лимит переводов на сегодня уже закончился.",
                        disable_mentions=1,
                    )
                    return True
                if daily_transferred + amount > daily_limit:
                    remaining = daily_limit - daily_transferred
                    await message.reply(
                        f"💸 Сумма превышает дневной лимит переводов.\n"
                        f"Доступно на сегодня: {format_money(remaining)}₽.",
                        disable_mentions=1,
                    )
                    return True
            recipient = self._user(target_id)

            self.sql.execute(
                """
                UPDATE game_users
                SET balance = ?, transfers_sent = ?
                WHERE user_id = ?
                """,
                (str(sender[0] - amount), str(sender[6] + amount), user_id),
            )
            self.sql.execute(
                """
                UPDATE game_users
                SET balance = ?, transfers_received = ?
                WHERE user_id = ?
                """,
                (str(recipient[0] + amount), str(recipient[7] + amount), target_id),
            )
            if daily_limit is not None:
                self.sql.execute(
                    """
                    INSERT INTO game_daily_transfers (user_id, transfer_day, amount)
                    VALUES (?, ?, ?)
                    ON CONFLICT(user_id, transfer_day)
                    DO UPDATE SET amount = excluded.amount
                    """,
                    (user_id, transfer_day, str(daily_transferred + amount)),
                )
            self.database.commit()
            await message.reply(
                f"💸 {await self._mention(user_id)} передал "
                f"{format_money(amount)}₽ пользователю {await self._mention(target_id)}.",
                disable_mentions=1,
            )
            return True

        if command in {"приз"}:
            data = self._user(user_id)
            now = int(time.time())
            elapsed = now - data[9]
            if elapsed < PRIZE_COOLDOWN:
                await message.reply(
                    f"Следующий приз можно получить через "
                    f"{format_duration(PRIZE_COOLDOWN - elapsed)}.",
                    disable_mentions=1,
                )
                return True
            is_vip = data[8] > now
            prize = random.randint(70_000, 90_000) if is_vip else random.randint(50_000, 70_000)
            self.sql.execute(
                "UPDATE game_users SET balance = ?, last_prize = ? WHERE user_id = ?",
                (str(data[0] + prize), now, user_id),
            )
            self.database.commit()
            await message.reply(
                f"🎁 Вы получили приз: {format_money(prize)}₽!\n"
                "Следующий приз будет доступен через 2 часа.",
                disable_mentions=1,
            )
            return True

        if command == "дуэльбиз":
            if len(arguments) < 2:
                await message.reply(
                    "Использование: /дуэльбиз <количество бизнесов>",
                    disable_mentions=1,
                )
                return True
            amount = parse_money(arguments[1])
            if not amount:
                await message.reply(
                    "Укажите корректное количество бизнесов для ставки.",
                    disable_mentions=1,
                )
                return True
            business_count, _, _, _ = self._business(user_id)
            if business_count < amount:
                await message.reply(
                    "Недостаточно бизнесов для этой ставки.",
                    disable_mentions=1,
                )
                return True
            self.sql.execute(
                """
                SELECT 1 FROM game_business_duels
                WHERE creator_id = ? AND status = 'open'
                """,
                (user_id,),
            )
            if self.sql.fetchone():
                await message.reply(
                    "У вас уже есть активная дуэль на бизнесы.",
                    disable_mentions=1,
                )
                return True

            now = int(time.time())
            self.sql.execute(
                """
                UPDATE game_businesses SET business_count = ?
                WHERE user_id = ?
                """,
                (business_count - amount, user_id),
            )
            self.sql.execute(
                """
                INSERT INTO game_business_duels
                    (creator_id, chat_id, peer_id, amount, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (user_id, message.chat_id, message.peer_id, amount, now),
            )
            duel_id = self.sql.lastrowid
            self.database.commit()
            keyboard = Keyboard(inline=True).add(
                Callback(
                    "⚔ Сразиться",
                    {
                        "command": "game_business_duel_join",
                        "duel_id": duel_id,
                    },
                ),
                color=KeyboardButtonColor.NEGATIVE,
            )
            sent_id = await message.reply(
                f"⚔ {await self._mention(user_id)} начал дуэль на "
                f"{format_businesses(amount)}!\n"
                "Нажмите кнопку, чтобы сразиться.",
                disable_mentions=1,
                keyboard=keyboard,
            )
            if isinstance(sent_id, int):
                self.sql.execute(
                    """
                    UPDATE game_business_duels SET message_id = ?
                    WHERE id = ?
                    """,
                    (sent_id, duel_id),
                )
                self.database.commit()
            asyncio.create_task(self._expire_business_duel(duel_id))
            return True

        if command in {"дуэль", "duel"}:
            if len(arguments) < 2:
                await message.reply("Использование: /дуэль <ставка>", disable_mentions=1)
                return True
            amount = parse_money(arguments[1])
            if not amount:
                await message.reply("Укажите корректную ставку.", disable_mentions=1)
                return True
            data = self._user(user_id)
            if data[0] < amount:
                await message.reply("Недостаточно денег для этой ставки.", disable_mentions=1)
                return True
            self.sql.execute(
                "SELECT 1 FROM game_duels WHERE creator_id = ? AND status = 'open'",
                (user_id,),
            )
            if self.sql.fetchone():
                await message.reply("У вас уже есть активная дуэль.", disable_mentions=1)
                return True

            now = int(time.time())
            self.sql.execute(
                "UPDATE game_users SET balance = ? WHERE user_id = ?",
                (str(data[0] - amount), user_id),
            )
            self.sql.execute(
                """
                INSERT INTO game_duels
                    (creator_id, chat_id, peer_id, amount, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (user_id, message.chat_id, message.peer_id, str(amount), now),
            )
            duel_id = self.sql.lastrowid
            self.database.commit()
            keyboard = Keyboard(inline=True).add(
                Callback(
                    "⚔️ Вступить в дуэль",
                    {"command": "game_duel_join", "duel_id": duel_id},
                ),
                color=KeyboardButtonColor.POSITIVE,
            )
            sent_id = await message.reply(
                f"⚔️ {await self._mention(user_id)} начал дуэль на "
                f"{format_money(amount)}₽!\n"
                "Нажми на кнопку чтобы вступить.",
                disable_mentions=1,
                keyboard=keyboard,
            )
            if isinstance(sent_id, int):
                self.sql.execute(
                    "UPDATE game_duels SET message_id = ? WHERE id = ?",
                    (sent_id, duel_id),
                )
                self.database.commit()
            asyncio.create_task(self._expire_duel(duel_id))
            return True

        if command in {"выдать", "обнулить"}:
            if role < 14:
                await message.reply("Недостаточно прав.", disable_mentions=1)
                return True
            target_id = None
            arg_index = 1
            if message.reply_message:
                target_id = message.reply_message.from_id
            elif len(arguments) > 1:
                match = re.search(r"(?:id)?(\d+)", arguments[1])
                if match:
                    target_id = int(match.group(1))
                    arg_index = 2
            if not target_id:
                await message.reply("Укажите пользователя ответом или по ID.", disable_mentions=1)
                return True
            self._ensure_user(target_id)
            if command == "выдать":
                if len(arguments) <= arg_index:
                    await message.reply("Использование: /выдать <пользователь> <сумма>", disable_mentions=1)
                    return True
                amount = parse_money(arguments[arg_index])
                if not amount:
                    await message.reply("Укажите корректную сумму.", disable_mentions=1)
                    return True
                target = self._user(target_id)
                self.sql.execute(
                    "UPDATE game_users SET balance = ? WHERE user_id = ?",
                    (str(target[0] + amount), target_id),
                )
                text = f"💰 Пользователю {await self._mention(target_id)} выдано {format_money(amount)}₽."
            else:
                keyboard = (
                    Keyboard(inline=True)
                    .add(
                        Callback(
                            "Сумму",
                            {
                                "command": "game_reset_choice",
                                "action": "amount",
                                "target_id": target_id,
                                "viewer": user_id,
                            },
                        ),
                        color=KeyboardButtonColor.POSITIVE,
                    )
                    .add(
                        Callback(
                            "Всё",
                            {
                                "command": "game_reset_choice",
                                "action": "all",
                                "target_id": target_id,
                                "viewer": user_id,
                            },
                        ),
                        color=KeyboardButtonColor.NEGATIVE,
                    )
                )
                await message.reply(
                    "Выберите способ обнуления :",
                    disable_mentions=1,
                    keyboard=keyboard,
                )
                return True
            self.database.commit()
            await message.reply(text, disable_mentions=1)
            return True

        return False

    async def _handle_reset_choice(self, event, payload) -> bool:
        user_id = int(event.object.user_id)
        if user_id != int(payload.get("viewer", 0)):
            await self._snackbar(event, "Эта кнопка доступна только владельцу команды.")
            return True

        try:
            target_id = int(payload["target_id"])
        except (KeyError, TypeError, ValueError):
            await self._snackbar(event, "Не удалось определить пользователя.")
            return True

        action = payload.get("action")
        if action == "amount":
            self._pending_resets[(user_id, int(event.object.peer_id))] = {
                "target_id": target_id,
            }
            await self.bot.api.messages.edit(
                peer_id=event.object.peer_id,
                conversation_message_id=event.object.conversation_message_id,
                message="Напишите сумму обнуления сообщением ниже:",
                keyboard=None,
            )
            return True

        if action == "all":
            self._ensure_user(target_id)
            self.sql.execute(
                "UPDATE game_users SET balance = '0', bank = '0' WHERE user_id = ?",
                (target_id,),
            )
            self.database.commit()
            self._pending_resets.pop((user_id, int(event.object.peer_id)), None)
            await self.bot.api.messages.edit(
                peer_id=event.object.peer_id,
                conversation_message_id=event.object.conversation_message_id,
                message="Выберите способ обнуления :",
                keyboard=None,
            )
            await self.bot.api.messages.send(
                peer_id=event.object.peer_id,
                random_id=0,
                message=(
                    f"💰 Баланс пользователя {await self._mention(target_id)} "
                    "обнулён."
                ),
                disable_mentions=1,
            )
            return True

        await self._snackbar(event, "Неизвестный способ обнуления.")
        return True

    async def _handle_business_reset_choice(self, event, payload) -> bool:
        user_id = int(event.object.user_id)
        if user_id != int(payload.get("viewer", 0)):
            await self._snackbar(event, "Эта кнопка доступна только владельцу команды.")
            return True

        try:
            target_id = int(payload["target_id"])
        except (KeyError, TypeError, ValueError):
            await self._snackbar(event, "Не удалось определить пользователя.")
            return True

        action = payload.get("action")
        if action == "amount":
            self._pending_business_resets[
                (user_id, int(event.object.peer_id))
            ] = {"target_id": target_id}
            await self.bot.api.messages.edit(
                peer_id=event.object.peer_id,
                conversation_message_id=event.object.conversation_message_id,
                message="Напишите количество бизнесов для обнуления сообщением ниже:",
                keyboard=None,
            )
            return True

        if action == "all":
            self._ensure_business(target_id)
            self.sql.execute(
                """
                UPDATE game_businesses
                SET business_count = 0, products = 0, account = '0',
                    last_update = ?
                WHERE user_id = ?
                """,
                (int(time.time()), target_id),
            )
            self.database.commit()
            self._pending_business_resets.pop(
                (user_id, int(event.object.peer_id)),
                None,
            )
            await self.bot.api.messages.edit(
                peer_id=event.object.peer_id,
                conversation_message_id=event.object.conversation_message_id,
                message="Выберите способ обнуления бизнесов :",
                keyboard=None,
            )
            await self.bot.api.messages.send(
                peer_id=event.object.peer_id,
                random_id=0,
                message=(
                    f"👔 Все бизнесы пользователя "
                    f"{await self._mention(target_id)} обнулены."
                ),
                disable_mentions=1,
            )
            return True

        await self._snackbar(event, "Неизвестный способ обнуления.")
        return True

    async def _join_business_duel(self, event, payload) -> bool:
        try:
            duel_id = int(payload.get("duel_id"))
        except (TypeError, ValueError):
            return True

        self.sql.execute(
            """
            SELECT creator_id, amount, created_at, status
            FROM game_business_duels WHERE id = ?
            """,
            (duel_id,),
        )
        duel = self.sql.fetchone()
        user_id = int(event.object.user_id)
        if not duel or duel[3] != "open":
            await self._snackbar(event, "Эта дуэль уже завершена.")
            return True

        creator_id = int(duel[0])
        amount = int(duel[1])
        if user_id == creator_id:
            await self._snackbar(event, "Нельзя принять собственную дуэль.")
            return True
        if int(time.time()) - int(duel[2]) >= DUEL_LIFETIME:
            await self._expire_business_duel(duel_id)
            await self._snackbar(event, "Время дуэли истекло.")
            return True

        opponent_count, _, _, _ = self._business(user_id)
        if opponent_count < amount:
            await self._snackbar(
                event,
                "Недостаточно бизнесов для этой ставки.",
            )
            return True
        creator_count, _, _, _ = self._business(creator_id)
        winner_id = random.choice([creator_id, user_id])
        pot = amount * 2

        if winner_id == creator_id:
            creator_after = creator_count + pot
            opponent_after = opponent_count - amount
        else:
            creator_after = creator_count
            opponent_after = opponent_count - amount + pot

        self.sql.execute(
            """
            UPDATE game_businesses SET business_count = ?
            WHERE user_id = ?
            """,
            (creator_after, creator_id),
        )
        self.sql.execute(
            """
            UPDATE game_businesses SET business_count = ?
            WHERE user_id = ?
            """,
            (opponent_after, user_id),
        )
        self.sql.execute(
            """
            UPDATE game_business_duels
            SET opponent_id = ?, status = 'finished', winner_id = ?
            WHERE id = ? AND status = 'open'
            """,
            (user_id, winner_id, duel_id),
        )
        self.database.commit()
        await self.bot.api.messages.edit(
            peer_id=event.object.peer_id,
            conversation_message_id=event.object.conversation_message_id,
            message=(
                "⚔ Дуэль на бизнесы завершена!\n\n"
                f"{await self._mention(creator_id)} против "
                f"{await self._mention(user_id)}\n"
                f"🏆 Победитель: {await self._mention(winner_id)}\n\n"
                f"👔 Победитель забирает {format_businesses(pot)}."
            ),
            keyboard=None,
        )
        return True

    async def _join_dice_table(self, event, payload) -> bool:
        try:
            table_id = int(payload.get("table_id"))
        except (TypeError, ValueError):
            return True
        user_id = int(event.object.user_id)

        async with self._dice_lock:
            self.sql.execute(
                """
                SELECT dealer_id, max_players, bet, status
                FROM game_dice_tables WHERE id = ?
                """,
                (table_id,),
            )
            table = self.sql.fetchone()
            if not table or table[3] != "open":
                await self._snackbar(event, "Эта игра уже завершена.")
                return True
            dealer_id, max_players, bet = int(table[0]), int(table[1]), int(table[2])
            if user_id == dealer_id:
                await self._snackbar(event, "Крупье не может участвовать в своей игре.")
                return True
            self.sql.execute(
                """
                SELECT 1 FROM game_dice_participants
                WHERE table_id = ? AND user_id = ?
                """,
                (table_id, user_id),
            )
            if self.sql.fetchone():
                await self._snackbar(event, "Вы уже поставили ставку.")
                return True
            self.sql.execute(
                "SELECT COUNT(*) FROM game_dice_participants WHERE table_id = ?",
                (table_id,),
            )
            participant_count = int(self.sql.fetchone()[0])
            if participant_count >= max_players:
                await self._snackbar(event, "За столом больше нет свободных мест.")
                return True
            player = self._user(user_id)
            if player[0] < bet:
                await self._snackbar(event, "Недостаточно денег для этой ставки.")
                return True

            self.sql.execute(
                "UPDATE game_users SET balance = ? WHERE user_id = ?",
                (str(player[0] - bet), user_id),
            )
            self.sql.execute(
                """
                INSERT INTO game_dice_participants (table_id, user_id)
                VALUES (?, ?)
                """,
                (table_id, user_id),
            )
            self.sql.execute(
                """
                UPDATE game_dice_tables SET bank = ? WHERE id = ?
                """,
                (str(bet * (participant_count + 1)), table_id),
            )
            self.database.commit()

        await self._edit_dice_table(
            table_id,
            peer_id=int(event.object.peer_id),
            conversation_message_id=int(event.object.conversation_message_id),
        )
        await self._snackbar(event, f"Ставка {format_money(bet)}₽ принята!")
        return True

    async def _roll_dice_table(self, event, payload) -> bool:
        try:
            table_id = int(payload.get("table_id"))
        except (TypeError, ValueError):
            return True
        user_id = int(event.object.user_id)

        async with self._dice_lock:
            self.sql.execute(
                """
                SELECT dealer_id, peer_id, message_id, bet, status
                FROM game_dice_tables WHERE id = ?
                """,
                (table_id,),
            )
            table = self.sql.fetchone()
            if not table or table[4] != "open":
                await self._snackbar(event, "Эта игра уже завершена.")
                return True
            dealer_id = int(table[0])
            if user_id != dealer_id:
                await self._snackbar(event, "Бросить кости может только крупье этого стола.")
                return True
            self.sql.execute(
                """
                SELECT user_id FROM game_dice_participants
                WHERE table_id = ? ORDER BY rowid
                """,
                (table_id,),
            )
            participant_ids = [int(row[0]) for row in self.sql.fetchall()]
            if len(participant_ids) < 2:
                await self._snackbar(event, "Для начала игры нужно минимум 2 участника.")
                return True

            scores = {participant_id: random.randint(1, 6) for participant_id in participant_ids}
            leaders = [
                participant_id
                for participant_id, score in scores.items()
                if score == max(scores.values())
            ]
            while len(leaders) > 1:
                scores = {
                    participant_id: random.randint(1, 6)
                    for participant_id in participant_ids
                }
                best_reroll = max(scores.values())
                leaders = [
                    participant_id
                    for participant_id, score in scores.items()
                    if score == best_reroll
                ]
            winner_id = leaders[0]
            bet = int(table[3])
            bank = bet * len(participant_ids)
            commission = bank * DICE_DEALER_COMMISSION_PERCENT // 100
            winnings = bank - commission

            winner = self._user(winner_id)
            dealer = self._user(dealer_id)
            self.sql.execute(
                "UPDATE game_users SET balance = ? WHERE user_id = ?",
                (str(winner[0] + winnings), winner_id),
            )
            self.sql.execute(
                "UPDATE game_users SET balance = ? WHERE user_id = ?",
                (str(dealer[0] + commission), dealer_id),
            )
            for participant_id, score in scores.items():
                self.sql.execute(
                    """
                    UPDATE game_dice_participants SET score = ?
                    WHERE table_id = ? AND user_id = ?
                    """,
                    (score, table_id, participant_id),
                )
            self.sql.execute(
                """
                UPDATE game_dice_tables
                SET status = 'finished', winner_id = ?, bank = ?, commission = ?
                WHERE id = ? AND status = 'open'
                """,
                (winner_id, str(bank), str(commission), table_id),
            )
            self.database.commit()

        result_participant_lines = []
        for participant_id in sorted(
            participant_ids, key=lambda item: scores[item], reverse=True
        ):
            result_participant_lines.append(
                f"• {await self._mention(participant_id)} — "
                f"{scores[participant_id]} очков"
            )
        participant_lines = "\n\n".join(result_participant_lines)
        result_text = (
            "🎲 Игра в кости завершена!\n\n"
            f"Победитель: {await self._mention(winner_id)} — {scores[winner_id]} очков\n"
            f"Выигрыш: {format_money(winnings)}₽\n\n"
            f"Участники:\n{participant_lines}\n\n"
            f"Крупье: {await self._mention(dealer_id)}\n\n"
            f"Комиссия крупье: {format_money(commission)}₽\n"
            f"Банк: {format_money(bank)}₽"
        )
        result_sent = False
        try:
            await self.bot.api.messages.send(
                peer_id=int(table[1]),
                random_id=0,
                message=result_text,
            )
            result_sent = True
        except Exception:
            pass
        if result_sent:
            try:
                await self.bot.api.messages.delete(
                    cmids=[int(event.object.conversation_message_id)],
                    peer_id=int(event.object.peer_id),
                    delete_for_all=True,
                )
            except Exception:
                try:
                    await self.bot.api.messages.delete(
                        message_ids=[int(table[2])],
                        delete_for_all=True,
                    )
                except Exception:
                    pass
        else:
            try:
                await self.bot.api.messages.edit(
                    peer_id=int(event.object.peer_id),
                    conversation_message_id=int(event.object.conversation_message_id),
                    message=result_text,
                    keyboard=None,
                )
            except Exception:
                pass
        try:
            await self._snackbar(event, "Кости брошены!")
        except Exception:
            pass
        return True

    async def handle_callback(self, event) -> bool:
        payload = event.object.payload or {}
        callback_command = str(payload.get("command", "")).lower()
        if callback_command.startswith("game_business_") and callback_command not in {
            "game_business_duel_join", "game_business_reset_choice"
        }:
            try:
                viewer_id = int(payload.get("viewer"))
                user_id = int(event.object.user_id)
                page = max(1, int(payload.get("page", 1)))
            except (TypeError, ValueError):
                return True
            if user_id != viewer_id:
                await self._snackbar(event, "Меню доступно только тому, кто его открыл.")
                return True

            if callback_command == "game_business_menu":
                units = self._business_units(user_id)
                total_products = sum(unit[3] for unit in units)
                total_income = sum(unit[4] for unit in units)
                await self.bot.api.messages.edit(
                    peer_id=event.object.peer_id,
                    conversation_message_id=event.object.conversation_message_id,
                    message=(
                        "🏪 Ваши бизнесы\n\n"
                        f"👔 Количество: {len(units)}\n"
                        f"📦 Продуктов всего: {format_money(total_products)}\n"
                        f"🏢 На счету бизнесов: {format_money(total_income)}₽\n\n"
                        "Выберите бизнес."
                    ),
                    keyboard=self._business_menu_keyboard(user_id, units, page),
                )
                return True

            try:
                business_id = int(payload.get("business_id"))
            except (TypeError, ValueError):
                return True
            unit = self._business_unit(user_id, business_id)
            if not unit:
                await self._snackbar(event, "Бизнес больше не существует.")
                return True

            if callback_command == "game_business_view":
                await self.bot.api.messages.edit(
                    peer_id=event.object.peer_id,
                    conversation_message_id=event.object.conversation_message_id,
                    message=self._business_card_text(unit),
                    keyboard=self._business_card_keyboard(user_id, business_id, page),
                )
                return True

            if callback_command == "game_business_refill":
                missing_products = BUSINESS_MAX_PRODUCTS - unit[3]
                price = missing_products * BUSINESS_TYPES[unit[2]]["product_price"]
                data = self._user(user_id)
                if missing_products < 1:
                    await self._snackbar(event, "Продукты уже заполнены.")
                    return True
                if data[1] < price:
                    await self._snackbar(event, "Недостаточно денег на банковском счёте.")
                    return True
                self.sql.execute(
                    "UPDATE game_business_units SET products = ? WHERE id = ? AND user_id = ?",
                    (BUSINESS_MAX_PRODUCTS, business_id, user_id),
                )
                self.sql.execute(
                    "UPDATE game_users SET bank = ? WHERE user_id = ?",
                    (str(data[1] - price), user_id),
                )
                self.database.commit()
                unit = self._business_unit(user_id, business_id, accrue=False)
                await self.bot.api.messages.edit(
                    peer_id=event.object.peer_id,
                    conversation_message_id=event.object.conversation_message_id,
                    message=self._business_card_text(unit),
                    keyboard=self._business_card_keyboard(user_id, business_id, page),
                )
                await self._snackbar(event, "Продукты пополнены до 100.")
                return True

            if callback_command == "game_business_withdraw":
                withdrawn = self._withdraw_business_income(user_id, unit[4], business_id)
                if not withdrawn:
                    await self._snackbar(event, "На счету бизнеса пока нет прибыли.")
                    return True
                unit = self._business_unit(user_id, business_id, accrue=False)
                await self.bot.api.messages.edit(
                    peer_id=event.object.peer_id,
                    conversation_message_id=event.object.conversation_message_id,
                    message=self._business_card_text(unit),
                    keyboard=self._business_card_keyboard(user_id, business_id, page),
                )
                await self._snackbar(event, f"На счёт зачислено {format_money(withdrawn)}₽.")
                return True

            if callback_command == "game_business_sell":
                refund = BUSINESS_TYPES[unit[2]]["price"] * 67 // 100
                data = self._user(user_id)
                self.sql.execute(
                    "DELETE FROM game_business_units WHERE id = ? AND user_id = ?",
                    (business_id, user_id),
                )
                self.sql.execute(
                    "UPDATE game_users SET bank = ? WHERE user_id = ?",
                    (str(data[1] + refund), user_id),
                )
                self.database.commit()
                units = self._business_units(user_id)
                await self.bot.api.messages.edit(
                    peer_id=event.object.peer_id,
                    conversation_message_id=event.object.conversation_message_id,
                    message=(
                        f"🏪 Бизнес #{business_id} продан за {format_money(refund)}₽.\n\n"
                        "Выберите следующий бизнес."
                    ),
                    keyboard=self._business_menu_keyboard(user_id, units, page),
                )
                return True
        if callback_command in {"game_help_section", "game_help_home"}:
            user_id = int(event.object.user_id)
            try:
                viewer_id = int(payload.get("viewer"))
            except (TypeError, ValueError):
                return True
            if user_id != viewer_id:
                await self._snackbar(event, "Меню доступно только тому, кто его открыл.")
                return True

            dealer = self._is_dice_dealer(user_id)
            visited = list(payload.get("visited") or [])
            if callback_command == "game_help_home":
                text = GAME_HELP_HOME_TEXT
                keyboard = self._game_help_keyboard(user_id, dealer, visited)
            else:
                section = str(payload.get("section", ""))
                if section == "dealer" and not dealer:
                    await self._snackbar(event, "Раздел доступен только крупье.")
                    return True
                text = GAME_HELP_SECTIONS.get(section)
                if not text:
                    return True
                if section not in visited:
                    visited.append(section)
                keyboard = self._game_help_back_keyboard(user_id, visited)

            await self.bot.api.messages.edit(
                peer_id=event.object.peer_id,
                conversation_message_id=event.object.conversation_message_id,
                message=text,
                keyboard=keyboard,
            )
            return True
        if callback_command == "game_dice_join":
            return await self._join_dice_table(event, payload)
        if callback_command == "game_dice_roll":
            return await self._roll_dice_table(event, payload)
        if callback_command == "game_business_duel_join":
            return await self._join_business_duel(event, payload)
        if callback_command == "game_business_reset_choice":
            return await self._handle_business_reset_choice(event, payload)
        if callback_command == "game_reset_choice":
            return await self._handle_reset_choice(event, payload)
        if callback_command == "game_giveaway_join":
            return await self._join_giveaway(event, payload)
        if callback_command != "game_duel_join":
            return False
        try:
            duel_id = int(payload.get("duel_id"))
        except (TypeError, ValueError):
            return True

        self.sql.execute(
            """
            SELECT creator_id, chat_id, peer_id, amount, created_at, status
            FROM game_duels WHERE id = ?
            """,
            (duel_id,),
        )
        duel = self.sql.fetchone()
        if duel:
            duel = list(duel)
            duel[3] = int(duel[3])
        user_id = int(event.object.user_id)
        if not duel or duel[5] != "open":
            await self._snackbar(event, "Эта дуэль уже завершена.")
            return True
        if user_id == duel[0]:
            await self._snackbar(event, "Нельзя принять собственную дуэль.")
            return True
        if int(time.time()) - duel[4] >= DUEL_LIFETIME:
            await self._expire_duel(duel_id)
            await self._snackbar(event, "Время дуэли истекло.")
            return True

        opponent = self._user(user_id)
        if opponent[0] < duel[3]:
            await self._snackbar(event, "Недостаточно денег для этой ставки.")
            return True

        creator = self._user(duel[0])
        winner_id = random.choice([duel[0], user_id])
        loser_id = user_id if winner_id == duel[0] else duel[0]
        pot = duel[3] * 2
        opponent_after_stake = opponent[0] - duel[3]
        if winner_id == duel[0]:
            self.sql.execute(
                """
                UPDATE game_users SET balance = ?, duel_wins = duel_wins + 1,
                    total_won = ? WHERE user_id = ?
                """,
                (str(creator[0] + pot), str(creator[4] + duel[3]), duel[0]),
            )
            self.sql.execute(
                """
                UPDATE game_users SET balance = ?, duel_losses = duel_losses + 1,
                    total_lost = ? WHERE user_id = ?
                """,
                (str(opponent_after_stake), str(opponent[5] + duel[3]), user_id),
            )
        else:
            self.sql.execute(
                """
                UPDATE game_users SET balance = ?, duel_losses = duel_losses + 1,
                    total_lost = ? WHERE user_id = ?
                """,
                (str(creator[0]), str(creator[5] + duel[3]), duel[0]),
            )
            self.sql.execute(
                """
                UPDATE game_users SET balance = ?, duel_wins = duel_wins + 1,
                    total_won = ? WHERE user_id = ?
                """,
                (str(opponent_after_stake + pot), str(opponent[4] + duel[3]), user_id),
            )
        self.sql.execute(
            """
            UPDATE game_duels
            SET opponent_id = ?, status = 'finished', winner_id = ?
            WHERE id = ? AND status = 'open'
            """,
            (user_id, winner_id, duel_id),
        )
        self.database.commit()
        text = (
            "💥 Дуэль завершена!\n\n"
            f"{await self._mention(duel[0])} vs {await self._mention(user_id)}\n"
            f"👑 Победитель: {await self._mention(winner_id)}\n\n"
            f"💰 Он забирает {format_money(pot)}₽"
        )
        await self.bot.api.messages.edit(
            peer_id=event.object.peer_id,
            conversation_message_id=event.object.conversation_message_id,
            message=text,
            keyboard=None,
        )
        return True

    async def _join_giveaway(self, event, payload) -> bool:
        try:
            giveaway_id = int(payload.get("giveaway_id"))
        except (TypeError, ValueError):
            return True

        self.sql.execute(
            """
            SELECT creator_id, ends_at, status
            FROM game_giveaways WHERE id = ?
            """,
            (giveaway_id,)
        )
        giveaway = self.sql.fetchone()
        user_id = int(event.object.user_id)

        if not giveaway or giveaway[2] != "open":
            await self._snackbar(event, "Раздача уже завершена.")
            return True
        if int(time.time()) >= int(giveaway[1]):
            await self._finish_giveaway(giveaway_id)
            await self._snackbar(event, "Раздача уже завершена.")
            return True
        if user_id == int(giveaway[0]):
            await self._snackbar(event, "Организатор не может участвовать в своей раздаче.")
            return True

        self.sql.execute(
            """
            INSERT OR IGNORE INTO game_giveaway_participants (giveaway_id, user_id)
            VALUES (?, ?)
            """,
            (giveaway_id, user_id)
        )
        joined = self.sql.rowcount > 0
        self.database.commit()
        await self._snackbar(
            event,
            "Вы вступили в раздачу!" if joined else "Вы уже участвуете в этой раздаче."
        )
        return True

    async def restore_giveaways(self):
        self.sql.execute("SELECT id FROM game_giveaways WHERE status = 'open'")
        for (giveaway_id,) in self.sql.fetchall():
            asyncio.create_task(self._finish_giveaway(int(giveaway_id)))

    async def restore_dice_tables(self):
        self.sql.execute("SELECT id FROM game_dice_tables WHERE status = 'open'")
        for (table_id,) in self.sql.fetchall():
            asyncio.create_task(self._expire_empty_dice_table(int(table_id)))

    async def _expire_empty_dice_table(self, table_id: int):
        self.sql.execute(
            """
            SELECT peer_id, message_id, created_at, status
            FROM game_dice_tables WHERE id = ?
            """,
            (int(table_id),),
        )
        table = self.sql.fetchone()
        if not table or table[3] != "open":
            return
        delay = DICE_TABLE_LIFETIME - (int(time.time()) - int(table[2]))
        if delay > 0:
            await asyncio.sleep(delay)

        async with self._dice_lock:
            self.sql.execute(
                """
                SELECT status, peer_id, message_id, bet
                FROM game_dice_tables WHERE id = ?
                """,
                (int(table_id),),
            )
            current = self.sql.fetchone()
            if not current or current[0] != "open":
                return
            bet = int(current[3])
            self.sql.execute(
                """
                SELECT user_id FROM game_dice_participants
                WHERE table_id = ?
                """,
                (int(table_id),),
            )
            participant_ids = [int(row[0]) for row in self.sql.fetchall()]
            for participant_id in participant_ids:
                player = self._user(participant_id)
                self.sql.execute(
                    "UPDATE game_users SET balance = ? WHERE user_id = ?",
                    (str(player[0] + bet), participant_id),
                )
            self.sql.execute(
                """
                UPDATE game_dice_tables SET status = 'expired'
                WHERE id = ? AND status = 'open'
                """,
                (int(table_id),),
            )
            self.database.commit()

        if current[2]:
            expired_text = (
                "Время ожидания вышло! Игра удалена.\n"
                "Все ставки возвращены участникам."
                if participant_ids
                else "В игру никто не зашел! Время ожидания вышло"
            )
            try:
                await self.bot.api.messages.edit(
                    peer_id=int(current[1]),
                    message_id=int(current[2]),
                    message=expired_text,
                    keyboard=None,
                )
            except Exception:
                try:
                    await self.bot.api.messages.edit(
                        peer_id=int(current[1]),
                        conversation_message_id=int(current[2]),
                        message=expired_text,
                        keyboard=None,
                    )
                except Exception:
                    pass

    async def _finish_giveaway(self, giveaway_id: int):
        self.sql.execute(
            """
            SELECT creator_id, peer_id, message_id, amount, ends_at, status
            FROM game_giveaways WHERE id = ?
            """,
            (giveaway_id,)
        )
        giveaway = self.sql.fetchone()
        if not giveaway or giveaway[5] != "open":
            return

        delay = int(giveaway[4]) - int(time.time())
        if delay > 0:
            await asyncio.sleep(delay)

        self.sql.execute(
            "UPDATE game_giveaways SET status = 'finished' WHERE id = ? AND status = 'open'",
            (giveaway_id,)
        )
        if self.sql.rowcount == 0:
            self.database.commit()
            return

        creator_id = int(giveaway[0])
        peer_id = int(giveaway[1])
        message_id = giveaway[2]
        amount = int(giveaway[3])
        self.sql.execute(
            """
            SELECT user_id FROM game_giveaway_participants
            WHERE giveaway_id = ? ORDER BY rowid
            """,
            (giveaway_id,)
        )
        participant_ids = [int(row[0]) for row in self.sql.fetchall()]

        participant_lines = []
        for place, participant_id in enumerate(participant_ids, start=1):
            participant = self._user(participant_id)
            self.sql.execute(
                "UPDATE game_users SET balance = ? WHERE user_id = ?",
                (str(participant[0] + amount), participant_id)
            )
            participant_lines.append(
                f"{place}. {await self._mention(participant_id)} получил(-а) "
                f"{format_money(amount)}₽"
            )
        self.database.commit()

        if message_id:
            try:
                await self.bot.api.messages.edit(
                    peer_id=peer_id,
                    message_id=message_id,
                    message="🎁 Раздача завершена.",
                    keyboard=None
                )
            except Exception:
                pass

        participants_text = (
            "\n".join(participant_lines)
            if participant_lines
            else "Участников нет."
        )
        await self.bot.api.messages.send(
            peer_id=peer_id,
            random_id=0,
            message=(
                f"@all Раздача завершена!\n\n"
                f"Организатор: @id{creator_id}\n"
                f"Награда: {format_money(amount)}₽ каждому участнику\n"
                f"Подтверждённые участники:\n{participants_text}"
            )
        )

    async def _snackbar(self, event, text: str):
        await self.bot.api.messages.send_message_event_answer(
            event_id=event.object.event_id,
            peer_id=event.object.peer_id,
            user_id=event.object.user_id,
            event_data=json.dumps({"type": "show_snackbar", "text": text}),
        )

    async def _expire_duel(self, duel_id: int):
        self.sql.execute(
            """
            SELECT creator_id, peer_id, message_id, amount, created_at, status
            FROM game_duels WHERE id = ?
            """,
            (duel_id,),
        )
        duel = self.sql.fetchone()
        if duel:
            duel = list(duel)
            duel[3] = int(duel[3])
        if not duel or duel[5] != "open":
            return
        delay = DUEL_LIFETIME - (int(time.time()) - duel[4])
        if delay > 0:
            await asyncio.sleep(delay)
        self.sql.execute(
            "UPDATE game_duels SET status = 'expired' WHERE id = ? AND status = 'open'",
            (duel_id,),
        )
        if self.sql.rowcount == 0:
            self.database.commit()
            return
        creator = self._user(duel[0])
        self.sql.execute(
            "UPDATE game_users SET balance = ? WHERE user_id = ?",
            (str(creator[0] + duel[3]), duel[0]),
        )
        self.database.commit()
        if duel[2]:
            try:
                await self.bot.api.messages.edit(
                    peer_id=duel[1],
                    message_id=duel[2],
                    message=(
                        f"⌛ Дуэль на {format_money(duel[3])}₽ не была принята "
                        "за 2 минуты. Ставка возвращена."
                    ),
                    keyboard=None,
                )
            except Exception:
                pass

    async def _expire_business_duel(self, duel_id: int):
        self.sql.execute(
            """
            SELECT creator_id, peer_id, message_id, amount, created_at, status
            FROM game_business_duels WHERE id = ?
            """,
            (duel_id,),
        )
        duel = self.sql.fetchone()
        if not duel or duel[5] != "open":
            return
        delay = DUEL_LIFETIME - (int(time.time()) - int(duel[4]))
        if delay > 0:
            await asyncio.sleep(delay)
        self.sql.execute(
            """
            UPDATE game_business_duels SET status = 'expired'
            WHERE id = ? AND status = 'open'
            """,
            (duel_id,),
        )
        if self.sql.rowcount == 0:
            self.database.commit()
            return

        creator_id = int(duel[0])
        amount = int(duel[3])
        business_count, _, _, _ = self._business(creator_id)
        self.sql.execute(
            """
            UPDATE game_businesses SET business_count = ?
            WHERE user_id = ?
            """,
            (business_count + amount, creator_id),
        )
        self.database.commit()
        if duel[2]:
            try:
                await self.bot.api.messages.edit(
                    peer_id=int(duel[1]),
                    message_id=int(duel[2]),
                    message=(
                        f"⌛ Дуэль на {format_businesses(amount)} не была "
                        "принята за 2 минуты. Ставка возвращена."
                    ),
                    keyboard=None,
                )
            except Exception:
                pass
