import asyncio
import os
import re
import easyocr
import aiosqlite
from aiogram import Bot, Dispatcher, F
from aiogram.filters import CommandStart
from aiogram.types import (
    Message, CallbackQuery,
    InlineKeyboardMarkup, InlineKeyboardButton,
    ReplyKeyboardMarkup, KeyboardButton
)
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.webhook.aiohttp_server import SimpleRequestHandler, setup_application
from aiohttp import web

BOT_TOKEN = os.getenv("9263562372:AAGQ50BBbigfMtuvZKiy-n39o8kDMhHellI")
ADMIN_ID = int(os.getenv("5954749708", "0"))
WEBHOOK_HOST = os.getenv("https://laliga-bot-xf3f.onrender.com", "")
WEBHOOK_PATH = "/webhook"
WEBHOOK_URL = f"{WEBHOOK_HOST}{WEBHOOK_PATH}"
PORT = int(os.getenv("PORT", "10000"))

# ID премиум-эмодзи — замени на реальные
EMOJI_HEART = "5267102644886853973"
EMOJI_SHIELD = "5251203410396458957"
EMOJI_PIN = "5794035320391475771"
EMOJI_CHART = "5192777389721034415"
EMOJI_CAMERA = "5195302250670476252"
EMOJI_CROSS = "5210952531676504517"
EMOJI_CHECK = "5206607081334906820"
EMOJI_HOURGLASS = "5451646226975955576"
EMOJI_CLIPBOARD = "5283187967425268516"

bot = Bot(token=BOT_TOKEN)
dp = Dispatcher(storage=MemoryStorage())

reader = easyocr.Reader(['ru', 'en'], gpu=False)


def e(emoji_id: str, fallback: str) -> str:
    return f'<tg-emoji emoji-id="{emoji_id}">{fallback}</tg-emoji>'


# ---------- БАЗА ----------
async def init_db():
    async with aiosqlite.connect("liga.db") as db:
        await db.execute("""CREATE TABLE IF NOT EXISTS clubs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT UNIQUE)""")
        await db.execute("""CREATE TABLE IF NOT EXISTS matches (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            club1 TEXT, club2 TEXT,
            result TEXT, created_by INTEGER)""")
        await db.execute("""CREATE TABLE IF NOT EXISTS users (
            user_id INTEGER PRIMARY KEY,
            username TEXT)""")
        await db.commit()


async def get_clubs():
    async with aiosqlite.connect("liga.db") as db:
        cur = await db.execute("SELECT name FROM clubs ORDER BY name")
        return [row[0] for row in await cur.fetchall()]


async def add_club(name):
    async with aiosqlite.connect("liga.db") as db:
        await db.execute("INSERT OR IGNORE INTO clubs (name) VALUES (?)", (name,))
        await db.commit()


async def get_users():
    async with aiosqlite.connect("liga.db") as db:
        cur = await db.execute("SELECT user_id FROM users")
        return [row[0] for row in await cur.fetchall()]


async def save_match(club1, club2, result, user_id):
    async with aiosqlite.connect("liga.db") as db:
        await db.execute(
            "INSERT INTO matches (club1, club2, result, created_by) VALUES (?, ?, ?, ?)",
            (club1, club2, result, user_id)
        )
        await db.commit()


# ---------- СОСТОЯНИЯ ----------
class AddMatch(StatesGroup):
    club1 = State()
    club2 = State()
    photos = State()


class Otpis(StatesGroup):
    waiting_roster = State()


# ---------- КЛАВИАТУРЫ ----------
def menu_kb(is_admin: bool):
    kb = [[KeyboardButton(text="Просмотр матчей")]]
    if is_admin:
        kb.append([KeyboardButton(text="Добавить матч")])
        kb.append([KeyboardButton(text="Команды")])
        kb.append([KeyboardButton(text="Запустить отпись")])
    return ReplyKeyboardMarkup(keyboard=kb, resize_keyboard=True)


def clubs_inline(clubs, exclude=None):
    buttons = []
    for c in clubs:
        if c == exclude:
            continue
        buttons.append([InlineKeyboardButton(text=c, callback_data=f"club:{c}")])
    return InlineKeyboardMarkup(inline_keyboard=buttons)


def otpis_inline(club1, club2):
    return InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text=f"отпись ({club1})", callback_data=f"otpis:{club1}"),
            InlineKeyboardButton(text=f"отпись ({club2})", callback_data=f"otpis:{club2}"),
        ]
    ])


# ---------- /start ----------
@dp.message(CommandStart())
async def start(message: Message):
    async with aiosqlite.connect("liga.db") as db:
        await db.execute(
            "INSERT OR IGNORE INTO users (user_id, username) VALUES (?, ?)",
            (message.from_user.id, message.from_user.username or "")
        )
        await db.commit()

    await message.answer(
        f"<b>{e(EMOJI_HEART, '❤️')}• // — ПРИВЕТСТВУЮ В LALIGA TF</b>",
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="Перейти в меню", callback_data="menu")]
        ])
    )


@dp.callback_query(F.data == "menu")
async def open_menu(call: CallbackQuery):
    is_admin = call.from_user.id == ADMIN_ID
    await call.message.answer(
        f"{e(EMOJI_SHIELD, '🛡️')}• // — ТЫ НАХОДИШЬСЯ В МЕНЮ LALIGA TF",
        parse_mode="HTML",
        reply_markup=menu_kb(is_admin)
    )
    await call.answer()


# ---------- ПРОСМОТР МАТЧЕЙ ----------
@dp.message(F.text == "Просмотр матчей")
async def view_matches(message: Message):
    await message.answer(
        f"{e(EMOJI_HOURGLASS, '⏳')} Раздел «Просмотр матчей» будет настроен позже.",
        parse_mode="HTML"
    )


# ---------- КОМАНДЫ ----------
@dp.message(F.text == "Команды")
async def clubs_menu(message: Message):
    if message.from_user.id != ADMIN_ID:
        return
    clubs = await get_clubs()
    text = "Список команд:\n" + ("\n".join("• " + c for c in clubs) if clubs else "пусто")
    await message.answer(text + "\n\nЧтобы добавить — напиши /addclub Название")


@dp.message(F.text.startswith("/addclub"))
async def addclub_cmd(message: Message):
    if message.from_user.id != ADMIN_ID:
        return
    parts = message.text.split(maxsplit=1)
    if len(parts) == 2 and parts[1].strip():
        name = parts[1].strip()
        await add_club(name)
        await message.answer(
            f"{e(EMOJI_CHECK, '✅')} Команда «{name}» добавлена.",
            parse_mode="HTML"
        )
    else:
        await message.answer("Напиши: /addclub Название")


# ---------- СЦЕНАРИЙ A: ОТПИСЬ ----------
@dp.message(F.text == "Запустить отпись")
async def start_otpis(message: Message, state: FSMContext):
    if message.from_user.id != ADMIN_ID:
        return
    clubs = await get_clubs()
    if len(clubs) < 2:
        await message.answer("Сначала добавь минимум 2 команды через /addclub")
        return
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=c, callback_data=f"otpis_pick1:{c}")] for c in clubs
    ])
    await message.answer("Выбери первый клуб для отписи:", reply_markup=kb)
    await state.set_state(Otpis.waiting_roster)


@dp.callback_query(F.data.startswith("otpis_pick1:"))
async def otpis_pick1(call: CallbackQuery, state: FSMContext):
    club1 = call.data.split(":", 1)[1]
    await state.update_data(otpis_club1=club1)
    clubs = [c for c in await get_clubs() if c != club1]
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=c, callback_data=f"otpis_pick2:{c}")] for c in clubs
    ])
    await call.message.edit_text(f"Первый клуб: {club1}\nВыбери второй клуб:", reply_markup=kb)
    await call.answer()


@dp.callback_query(F.data.startswith("otpis_pick2:"))
async def otpis_pick2(call: CallbackQuery, state: FSMContext):
    club2 = call.data.split(":", 1)[1]
    data = await state.get_data()
    club1 = data["otpis_club1"]
    await state.update_data(otpis_club2=club2)
    await call.message.edit_text(f"Отпись на матч: {club1} vs {club2}")

    users = await get_users()
    text = f"{e(EMOJI_CHART, '📊')}• // — ОТПИСЬ НА МАТЧ:"
    kb = otpis_inline(club1, club2)
    for uid in users:
        try:
            await bot.send_message(uid, text, parse_mode="HTML", reply_markup=kb)
        except Exception:
            pass
    await call.message.answer(
        f"{e(EMOJI_CHECK, '✅')} Отпись отправлена {len(users)} пользователям.",
        parse_mode="HTML"
    )
    await call.answer()


@dp.callback_query(F.data.startswith("otpis:"))
async def otpis_button(call: CallbackQuery, state: FSMContext):
    club = call.data.split(":", 1)[1]
    await state.update_data(otpis_selected_club=club, otpis_roster=[])
    await call.message.answer(
        f"{e(EMOJI_PIN, '📍')}• // — ОТПРАВЬТЕ СОСТАВ В ТАКОМ ВИДЕ:\n"
        f"&gt; НАП: ник\n&gt; ЦП: ник\n&gt; ЦП: ник\n&gt; ГК: ник",
        parse_mode="HTML"
    )
    await state.set_state(Otpis.waiting_roster)
    await call.answer()


def parse_roster(text: str):
    players = []
    for line in text.splitlines():
        line = line.strip().lstrip(">").strip()
        m = re.match(r"^(НАП|ЦП|ГК)\s*[:—-]\s*(.+)$", line, re.IGNORECASE)
        if m:
            players.append((m.group(1).upper(), m.group(2).strip()))
    return players


@dp.message(Otpis.waiting_roster)
async def otpis_roster(message: Message, state: FSMContext):
    players = parse_roster(message.text or "")
    if len(players) < 3:
        await message.answer(
            f"{e(EMOJI_CROSS, '❌')}• // — ОТМЕНА: МАЛЕНЬКОЕ КОЛИЧЕСТВО ИГРОКОВ",
            parse_mode="HTML"
        )
        return
    data = await state.get_data()
    club = data.get("otpis_selected_club", "?")
    text = (
        f"{e(EMOJI_CHART, '📊')}• // — ОТПИСЬ: {club}\n"
        f"{e(EMOJI_CLIPBOARD, '📋')} Состав:\n" +
        "\n".join(f"{pos}: {nick}" for pos, nick in players)
    )
    await bot.send_message(ADMIN_ID, text, parse_mode="HTML")
    await message.answer(
        f"{e(EMOJI_CHECK, '✅')} Состав отправлен.",
        parse_mode="HTML"
    )
    await state.clear()


# ---------- СЦЕНАРИЙ B: ДОБАВИТЬ МАТЧ ----------
@dp.message(F.text == "Добавить матч")
async def add_match_start(message: Message, state: FSMContext):
    if message.from_user.id != ADMIN_ID:
        await message.answer("⛔ Нет доступа.")
        return
    clubs = await get_clubs()
    if len(clubs) < 2:
        await message.answer("Сначала добавь минимум 2 команды через /addclub")
        return
    await state.clear()
    await state.set_state(AddMatch.club1)
    await message.answer("Выбери первую команду:", reply_markup=clubs_inline(clubs))


@dp.callback_query(AddMatch.club1, F.data.startswith("club:"))
async def pick_club1(call: CallbackQuery, state: FSMContext):
    club = call.data.split(":", 1)[1]
    await state.update_data(club1=club)
    await state.set_state(AddMatch.club2)
    clubs = await get_clubs()
    await call.message.edit_text(
        f"Первая: {club}\nВыбери вторую команду:",
        reply_markup=clubs_inline(clubs, exclude=club)
    )
    await call.answer()


@dp.callback_query(AddMatch.club2, F.data.startswith("club:"))
async def pick_club2(call: CallbackQuery, state: FSMContext):
    club2 = call.data.split(":", 1)[1]
    data = await state.get_data()
    club1 = data["club1"]
    await state.update_data(club2=club2, photos=[])
    await state.set_state(AddMatch.photos)
    await call.message.edit_text(
        f"Матч: {club1} vs {club2}\n\n"
        f"{e(EMOJI_CAMERA, '📸')}• // — ОТПРАВЬТЕ ФОТО ДВУХ ТАБОВ",
        parse_mode="HTML"
    )
    await call.answer()


@dp.message(AddMatch.photos, F.photo)
async def get_photo(message: Message, state: FSMContext):
    data = await state.get_data()
    photos = data.get("photos", [])
    photos.append(message.photo[-1].file_id)
    await state.update_data(photos=photos)
    if len(photos) < 2:
        await message.answer(f"Фото {len(photos)}/2 получено. Отправь второе.")
        return
    await message.answer(
        f"{e(EMOJI_HOURGLASS, '⏳')} Распознаю фото...",
        parse_mode="HTML"
    )
    texts = []
    for fid in photos[:2]:
        f = await bot.get_file(fid)
        path = f"tmp_{fid}.jpg"
        await bot.download_file(f.file_path, path)
        res = reader.readtext(path, detail=0)
        texts.append("\n".join(res))
    await state.update_data(ocr=texts)
    await build_result(message, state)


def normalize_ocr_lines(ocr_text: str):
    lines = []
    for line in ocr_text.splitlines():
        line = line.strip()
        if not line:
            continue
        parts = re.split(r"\s*[|I]\s*", line)
        if len(parts) >= 3:
            name = parts[0].strip()
            pos = parts[1].strip().upper()
            stats = re.sub(r"[^0-9+]", "", parts[2].strip())
            lines.append(f"{name} | {pos} | {stats}")
    return lines


async def build_result(message: Message, state: FSMContext):
    data = await state.get_data()
    club1, club2 = data["club1"], data["club2"]
    ocr1, ocr2 = data["ocr"]
    parsed1 = normalize_ocr_lines(ocr1)
    parsed2 = normalize_ocr_lines(ocr2)
    result_text = f"{club1}:\n" + "\n".join(parsed1) + "\n\n" + f"{club2}:\n" + "\n".join(parsed2)
    await save_match(club1, club2, result_text, message.from_user.id)
    await message.answer(result_text)
    await bot.send_message(ADMIN_ID, f"📊 Новый матч:\n\n{result_text}")
    await state.clear()


# ---------- WEBHOOK ----------
async def on_startup(bot: Bot):
    await bot.set_webhook(WEBHOOK_URL, drop_pending_updates=True)


async def main():
    await init_db()
    dp.startup.register(on_startup)

    app = web.Application()
    webhook = SimpleRequestHandler(dispatcher=dp, bot=bot)
    webhook.register(app, path=WEBHOOK_PATH)
    setup_application(app, dp, bot=bot)

    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "0.0.0.0", PORT)
    await site.start()
    await asyncio.Event().wait()


if __name__ == "__main__":
    asyncio.run(main())
