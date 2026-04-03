import asyncio
import sqlite3
from datetime import datetime, timedelta
from aiogram import Bot, Dispatcher, types, F
from aiogram.filters import Command
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.context import FSMContext
from aiogram.types import ReplyKeyboardMarkup, KeyboardButton, ReplyKeyboardRemove, InlineKeyboardMarkup, InlineKeyboardButton

# --- НАСТРОЙКИ ---
API_TOKEN = '8719250029:AAEG854UWjvv-74bEh8GrCV420ZcX3SEbNA'
bot = Bot(token=API_TOKEN)
dp = Dispatcher()

DB_NAME = 'dating_v22.db'

# Стоимость суперлайка (10 монет)
SUPERLIKE_COST = 10
# Стоимость радара (5 звезд)
RADAR_COST = 5
# Ежедневный бонус
DAILY_BONUS = 10

# Хранилище для блокировки повторных нажатий
loading_users = set()

def add_column_if_not_exists(cur, table_name, column_name, column_type):
    """Добавляет колонку в таблицу, если она не существует"""
    try:
        cur.execute(f"SELECT {column_name} FROM {table_name} LIMIT 1")
    except sqlite3.OperationalError:
        cur.execute(f"ALTER TABLE {table_name} ADD COLUMN {column_name} {column_type}")
        return True
    return False

def init_db():
    with sqlite3.connect(DB_NAME) as conn:
        cur = conn.cursor()
        
        # Создаем основные таблицы
        cur.execute('''CREATE TABLE IF NOT EXISTS users 
               (id INTEGER PRIMARY KEY, name TEXT, age INTEGER, city TEXT, bio TEXT, photo_id TEXT, reg_date TEXT)''')
        
        cur.execute('''CREATE TABLE IF NOT EXISTS likes 
               (from_id INTEGER, to_id INTEGER, is_super INTEGER DEFAULT 0, PRIMARY KEY(from_id, to_id))''')
        
        cur.execute('''CREATE TABLE IF NOT EXISTS stats 
               (id INTEGER PRIMARY KEY, views INTEGER DEFAULT 0, likes_sent INTEGER DEFAULT 0, 
                likes_received INTEGER DEFAULT 0, matches INTEGER DEFAULT 0)''')
        
        cur.execute('''CREATE TABLE IF NOT EXISTS radar_activations 
               (user_id INTEGER PRIMARY KEY, activated_at TEXT)''')
        
        cur.execute('''CREATE TABLE IF NOT EXISTS complaints 
               (from_id INTEGER, to_id INTEGER, complaint_date TEXT, PRIMARY KEY(from_id, to_id))''')
        
        cur.execute('''CREATE TABLE IF NOT EXISTS matches 
               (user1_id INTEGER, user2_id INTEGER, match_date TEXT, PRIMARY KEY(user1_id, user2_id))''')
        
        # Добавляем недостающие колонки в таблицу users
        add_column_if_not_exists(cur, 'users', 'coins', 'INTEGER DEFAULT 20')
        add_column_if_not_exists(cur, 'users', 'stars', 'INTEGER DEFAULT 0')
        add_column_if_not_exists(cur, 'users', 'last_daily', 'TEXT')
        add_column_if_not_exists(cur, 'users', 'complaints', 'INTEGER DEFAULT 0')
        add_column_if_not_exists(cur, 'users', 'is_bot', 'INTEGER DEFAULT 0')
        
        # Добавляем колонку superlikes_sent в таблицу stats
        add_column_if_not_exists(cur, 'stats', 'superlikes_sent', 'INTEGER DEFAULT 0')
        
        # Обновляем существующих пользователей: устанавливаем значения по умолчанию
        cur.execute("UPDATE users SET coins = COALESCE(coins, 20)")
        cur.execute("UPDATE users SET stars = COALESCE(stars, 0)")
        cur.execute("UPDATE users SET complaints = COALESCE(complaints, 0)")
        cur.execute("UPDATE users SET is_bot = COALESCE(is_bot, 0)")
        cur.execute("UPDATE stats SET superlikes_sent = COALESCE(superlikes_sent, 0)")
        
        conn.commit()
        print("База данных обновлена")

init_db()

class Form(StatesGroup):
    name = State()
    age = State()
    city = State()
    bio = State()
    photo = State()
    chatting_with = State()

def get_main_kb():
    return ReplyKeyboardMarkup(keyboard=[
        [KeyboardButton(text="🔍 Смотреть анкеты")],
        [KeyboardButton(text="👤 Моя анкета"), KeyboardButton(text="📊 Статистика")],
        [KeyboardButton(text="⚙️ Редактировать профиль"), KeyboardButton(text="🎁 Магазин")],
        [KeyboardButton(text="📡 Радар")],
        [KeyboardButton(text="💰 Забрать бонус"), KeyboardButton(text="💌 Мои мэтчи")]
    ], resize_keyboard=True)

def get_shop_kb():
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="⭐ Купить 1 звезду (10 монет)", callback_data="buy_stars_1")],
        [InlineKeyboardButton(text="⭐ Купить 10 звезд (90 монет)", callback_data="buy_stars_10")],
        [InlineKeyboardButton(text="⭐ Купить 50 звезд (400 монет)", callback_data="buy_stars_50")],
        [InlineKeyboardButton(text="⭐ Купить 100 звезд (800 монет)", callback_data="buy_stars_100")],
        [InlineKeyboardButton(text="🔙 Назад", callback_data="back_to_menu")]
    ], resize_keyboard=True)

@dp.message(Command("start"))
async def start(message: types.Message, state: FSMContext):
    # Проверяем, не бот ли это
    if message.from_user.is_bot:
        return
    
    with sqlite3.connect(DB_NAME) as conn:
        cur = conn.cursor()
        cur.execute("SELECT id FROM users WHERE id = ?", (message.from_user.id,))
        if cur.fetchone():
            await check_daily_bonus(message)
            await message.answer("👋 Привет! Рады тебя видеть снова!", reply_markup=get_main_kb())
        else:
            await message.answer("✨ Добро пожаловать! Ты получаешь 20 монет бонусом!\nДавай создадим твою анкету.\nКак тебя зовут?")
            await state.set_state(Form.name)

async def check_daily_bonus(message: types.Message, silent: bool = False):
    with sqlite3.connect(DB_NAME) as conn:
        cur = conn.cursor()
        cur.execute("SELECT last_daily, coins FROM users WHERE id = ?", (message.from_user.id,))
        result = cur.fetchone()
        
        today = datetime.now().strftime("%Y-%m-%d")
        
        if result:
            last_claim = result[0]
            if last_claim != today:
                cur.execute("UPDATE users SET coins = coins + ?, last_daily = ? WHERE id = ?", 
                           (DAILY_BONUS, today, message.from_user.id))
                conn.commit()
                if not silent:
                    await message.answer(f"💰 Ежедневный бонус получен! +{DAILY_BONUS} монет!", reply_markup=get_main_kb())
                return True
            elif last_claim is None:
                cur.execute("UPDATE users SET coins = coins + ?, last_daily = ? WHERE id = ?", 
                           (DAILY_BONUS, today, message.from_user.id))
                conn.commit()
                if not silent:
                    await message.answer(f"💰 Ежедневный бонус получен! +{DAILY_BONUS} монет!", reply_markup=get_main_kb())
                return True
        else:
            cur.execute("UPDATE users SET coins = coins + ?, last_daily = ? WHERE id = ?", 
                       (DAILY_BONUS, today, message.from_user.id))
            conn.commit()
            if not silent:
                await message.answer(f"💰 Ежедневный бонус получен! +{DAILY_BONUS} монет!", reply_markup=get_main_kb())
            return True
        
        if not silent:
            await message.answer(f"⏰ Ты уже получил бонус сегодня! Возвращайся завтра.", reply_markup=get_main_kb())
        return False

@dp.message(F.text == "💰 Забрать бонус")
async def claim_bonus(m: types.Message):
    await check_daily_bonus(m, silent=False)

@dp.message(Form.name)
async def proc_name(m: types.Message, state: FSMContext):
    if len(m.text) > 50:
        return await m.answer("⚠️ Имя слишком длинное! Максимум 50 символов.")
    await state.update_data(name=m.text)
    await m.answer("🔢 Твой возраст?")
    await state.set_state(Form.age)

@dp.message(Form.age)
async def proc_age(m: types.Message, state: FSMContext):
    if not m.text.isdigit():
        return await m.answer("⚠️ Пиши цифрами!")
    age = int(m.text)
    if age < 7:
        return await m.answer("⚠️ Минимальный возраст - 7 лет!")
    if age > 85:
        return await m.answer("⚠️ Максимальный возраст - 85 лет!")
    await state.update_data(age=age)
    await m.answer("📍 Из какого ты города?")
    await state.set_state(Form.city)

@dp.message(Form.city)
async def proc_city(m: types.Message, state: FSMContext):
    if len(m.text) > 50:
        return await m.answer("⚠️ Название города слишком длинное!")
    await state.update_data(city=m.text)
    await m.answer("📝 Расскажи о себе:")
    await state.set_state(Form.bio)

@dp.message(Form.bio)
async def proc_bio(m: types.Message, state: FSMContext):
    if len(m.text) > 500:
        return await m.answer("⚠️ Описание слишком длинное! Максимум 500 символов.")
    await state.update_data(bio=m.text)
    await m.answer("📸 Отправь своё фото:", reply_markup=ReplyKeyboardMarkup(keyboard=[[KeyboardButton(text="❌ Отмена регистрации")]], resize_keyboard=True))
    await state.set_state(Form.photo)

@dp.message(Form.photo)
async def proc_photo(m: types.Message, state: FSMContext):
    if m.text == "❌ Отмена регистрации":
        await state.clear()
        await m.answer("❌ Регистрация отменена", reply_markup=get_main_kb())
        return
    
    if not m.photo:
        await m.answer("📸 Пожалуйста, отправьте фото!")
        return
    
    try:
        photo_id = m.photo[-1].file_id
        data = await state.get_data()
        reg_now = datetime.now().strftime("%d.%m.%Y")
        today = datetime.now().strftime("%Y-%m-%d")
        
        with sqlite3.connect(DB_NAME) as conn:
            cur = conn.cursor()
            cur.execute("SELECT id FROM users WHERE id = ?", (m.from_user.id,))
            exists = cur.fetchone()
            
            if exists:
                cur.execute("""UPDATE users SET 
                    name = ?, age = ?, city = ?, bio = ?, photo_id = ?, reg_date = ?,
                    last_daily = ?
                    WHERE id = ?""",
                    (data['name'], data['age'], data['city'], data['bio'], photo_id, reg_now, today, m.from_user.id))
            else:
                cur.execute("""INSERT INTO users 
                    (id, name, age, city, bio, photo_id, reg_date, coins, stars, last_daily, complaints, is_bot) 
                    VALUES (?, ?, ?, ?, ?, ?, ?, 20, 0, ?, 0, 0)""",
                    (m.from_user.id, data['name'], data['age'], data['city'], data['bio'], photo_id, reg_now, today))
            
            cur.execute("INSERT OR IGNORE INTO stats (id) VALUES (?)", (m.from_user.id,))
            conn.commit()
        
        await m.answer("✅ Анкета сохранена! Ты получил 20 монет!", reply_markup=get_main_kb())
        await state.clear()
    except Exception as e:
        await m.answer(f"❌ Ошибка при сохранении: {str(e)}\nПопробуй еще раз отправить фото.")

async def send_card(to_id, user, prefix=""):
    if not user or len(user) < 6:
        return
    
    # Проверяем наличие photo_id
    if not user[5] or user[5] == '':
        kb = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="❤️ Лайк", callback_data=f"like_{user[0]}"),
             InlineKeyboardButton(text="⭐ Суперлайк (10💎)", callback_data=f"superlike_{user[0]}")],
            [InlineKeyboardButton(text="👎 Пропустить", callback_data=f"skip_{user[0]}"),
             InlineKeyboardButton(text="⚠️ Пожаловаться", callback_data=f"complain_{user[0]}")],
            [InlineKeyboardButton(text="🏠 Главное меню", callback_data="main_menu")]
        ])
        
        with sqlite3.connect(DB_NAME) as conn:
            cur = conn.cursor()
            cur.execute("SELECT complaints FROM users WHERE id = ?", (user[0],))
            complaints_result = cur.fetchone()
            complaints = complaints_result[0] if complaints_result else 0
            cur.execute("SELECT likes_received, matches FROM stats WHERE id = ?", (user[0],))
            stats_data = cur.fetchone()
            if stats_data:
                likes_received, matches = stats_data
            else:
                likes_received, matches = 0, 0
        
        caption = f"{prefix}👤 **{user[1]}, {user[2]}**\n📍 {user[3]}\n\n📝 {user[4]}\n\n📊 **Статистика анкеты:**\n❤️ Получил лайков: {likes_received}\n🔥 Мэтчей: {matches}\n⚠️ Жалоб: {complaints}\n\n📸 У пользователя нет фото"
        
        try:
            await bot.send_message(to_id, caption, reply_markup=kb, parse_mode="Markdown")
        except Exception as e:
            print(f"Ошибка отправки сообщения: {e}")
        return
    
    if to_id == user[0]:
        kb = ReplyKeyboardMarkup(keyboard=[[KeyboardButton(text="🏠 Главное меню")]], resize_keyboard=True)
        caption = f"{prefix}👤 **{user[1]}, {user[2]}**\n📍 {user[3]}\n\n📝 {user[4]}\n\n⚠️ Это твоя анкета, ты не можешь взаимодействовать с ней!"
        try:
            await bot.send_photo(to_id, user[5], caption=caption, reply_markup=kb, parse_mode="Markdown")
        except:
            await bot.send_message(to_id, caption, reply_markup=kb, parse_mode="Markdown")
        return
    
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="❤️ Лайк", callback_data=f"like_{user[0]}"),
         InlineKeyboardButton(text="⭐ Суперлайк (10💎)", callback_data=f"superlike_{user[0]}")],
        [InlineKeyboardButton(text="👎 Пропустить", callback_data=f"skip_{user[0]}"),
         InlineKeyboardButton(text="⚠️ Пожаловаться", callback_data=f"complain_{user[0]}")],
        [InlineKeyboardButton(text="🏠 Главное меню", callback_data="main_menu")]
    ])
    
    with sqlite3.connect(DB_NAME) as conn:
        cur = conn.cursor()
        cur.execute("SELECT complaints FROM users WHERE id = ?", (user[0],))
        complaints_result = cur.fetchone()
        complaints = complaints_result[0] if complaints_result else 0
        cur.execute("SELECT likes_received, matches FROM stats WHERE id = ?", (user[0],))
        stats_data = cur.fetchone()
        if stats_data:
            likes_received, matches = stats_data
        else:
            likes_received, matches = 0, 0
    
    caption = f"{prefix}👤 **{user[1]}, {user[2]}**\n📍 {user[3]}\n\n📝 {user[4]}\n\n📊 **Статистика анкеты:**\n❤️ Получил лайков: {likes_received}\n🔥 Мэтчей: {matches}\n⚠️ Жалоб: {complaints}"
    
    try:
        await bot.send_photo(to_id, user[5], caption=caption, reply_markup=kb, parse_mode="Markdown")
    except Exception as e:
        print(f"Ошибка отправки фото: {e}")
        try:
            await bot.send_message(to_id, caption, reply_markup=kb, parse_mode="Markdown")
        except Exception as e2:
            print(f"Ошибка отправки сообщения: {e2}")

# СЛУЧАЙНЫЙ ПОКАЗ АНКЕТ С ЗАЩИТОЙ ОТ ПОВТОРОВ
@dp.message(F.text == "🔍 Смотреть анкеты")
async def show(m: types.Message, state: FSMContext):
    user_id = m.from_user.id
    
    # Защита от повторных нажатий
    if user_id in loading_users:
        await m.answer("⏳ Подождите, анкета загружается...")
        return
    
    loading_users.add(user_id)
    
    try:
        # Получаем список уже просмотренных анкет из состояния
        data = await state.get_data()
        viewed = data.get('viewed_announcements', [])
        
        with sqlite3.connect(DB_NAME) as conn:
            cur = conn.cursor()
            
            # Формируем запрос с исключением просмотренных и ботов
            if viewed:
                placeholders = ','.join('?' * len(viewed))
                query = f"""
                    SELECT * FROM users 
                    WHERE id != ? AND (is_bot = 0 OR is_bot IS NULL) AND id NOT IN ({placeholders})
                    ORDER BY RANDOM() 
                    LIMIT 1
                """
                params = [user_id] + viewed
                cur.execute(query, params)
            else:
                cur.execute("""
                    SELECT * FROM users 
                    WHERE id != ? AND (is_bot = 0 OR is_bot IS NULL)
                    ORDER BY RANDOM() 
                    LIMIT 1
                """, (user_id,))
            
            user = cur.fetchone()
            
            if user:
                # Добавляем просмотренную анкету в список
                viewed.append(user[0])
                # Ограничиваем список последними 50 анкетами
                if len(viewed) > 50:
                    viewed = viewed[-50:]
                await state.update_data(viewed_announcements=viewed)
                
                cur.execute("UPDATE stats SET views = views + 1 WHERE id = ?", (user_id,))
                conn.commit()
                await send_card(user_id, user)
            else:
                # Если все анкеты просмотрены, очищаем список и начинаем заново
                await state.update_data(viewed_announcements=[])
                await m.answer("🎉 Вы просмотрели все доступные анкеты! Начинаем заново...", reply_markup=get_main_kb())
                # Показываем новую анкету
                await show(m, state)
    finally:
        # Удаляем пользователя из списка загрузки
        loading_users.discard(user_id)

@dp.message(F.text == "🎁 Магазин")
async def shop(m: types.Message):
    with sqlite3.connect(DB_NAME) as conn:
        cur = conn.cursor()
        cur.execute("SELECT coins, stars FROM users WHERE id = ?", (m.from_user.id,))
        result = cur.fetchone()
        if result:
            coins, stars = result
        else:
            coins, stars = 20, 0
    
    await m.answer(f"🛒 **Магазин**\n\n💰 Монет: {coins}\n⭐ Звезд: {stars}\n\n⭐ 1 звезда = 10 монет\n\nВыбери товар:", 
                   parse_mode="Markdown", reply_markup=get_shop_kb())

@dp.callback_query(F.data.startswith("buy_"))
async def buy_item(callback: types.CallbackQuery):
    action = callback.data.split("_")
    
    with sqlite3.connect(DB_NAME) as conn:
        cur = conn.cursor()
        cur.execute("SELECT coins, stars FROM users WHERE id = ?", (callback.from_user.id,))
        result = cur.fetchone()
        if not result:
            await callback.answer("❌ Пользователь не найден!", show_alert=True)
            return
        coins, stars = result
        
        if action[1] == "stars":
            amount = int(action[2])
            if amount == 1:
                cost = 10
            elif amount == 10:
                cost = 90
            elif amount == 50:
                cost = 400
            elif amount == 100:
                cost = 800
            else:
                cost = amount * 10
            
            if coins >= cost:
                cur.execute("UPDATE users SET coins = coins - ?, stars = stars + ? WHERE id = ?", 
                           (cost, amount, callback.from_user.id))
                conn.commit()
                await callback.answer(f"✅ Куплено {amount} звезд!", show_alert=True)
            else:
                await callback.answer(f"❌ Недостаточно монет! Нужно {cost} монет.", show_alert=True)
                return
        elif action[1] == "coins":
            amount = int(action[2])
            cost = 80
            if stars >= cost:
                cur.execute("UPDATE users SET stars = stars - ?, coins = coins + ? WHERE id = ?", 
                           (cost, amount, callback.from_user.id))
                conn.commit()
                await callback.answer(f"✅ Куплено {amount} монет за {cost} звезд!", show_alert=True)
            else:
                await callback.answer(f"❌ Недостаточно звезд! Нужно {cost} звезд.", show_alert=True)
                return
    
    await callback.message.delete()
    await shop(callback.message)

@dp.callback_query(F.data == "back_to_menu")
async def back_to_menu(callback: types.CallbackQuery):
    await callback.message.delete()
    await callback.message.answer("🏠 Главное меню", reply_markup=get_main_kb())

@dp.callback_query(F.data == "main_menu")
async def main_menu_callback(callback: types.CallbackQuery):
    await callback.message.delete()
    await callback.message.answer("🏠 Главное меню", reply_markup=get_main_kb())
    await callback.answer()

@dp.callback_query(F.data.startswith("like_"))
async def like_callback(callback: types.CallbackQuery, state: FSMContext):
    target_id = int(callback.data.split("_")[1])
    my_id = callback.from_user.id
    
    if my_id == target_id:
        await callback.answer("❌ Нельзя лайкать свою анкету!", show_alert=True)
        return
    
    with sqlite3.connect(DB_NAME) as conn:
        cur = conn.cursor()
        
        cur.execute("SELECT * FROM likes WHERE from_id = ? AND to_id = ?", (my_id, target_id))
        if cur.fetchone():
            await callback.answer("⚠️ Ты уже лайкал эту анкету!", show_alert=True)
            return
        
        cur.execute("INSERT INTO likes (from_id, to_id, is_super) VALUES (?, ?, 0)", (my_id, target_id))
        cur.execute("UPDATE stats SET likes_sent = likes_sent + 1 WHERE id = ?", (my_id,))
        cur.execute("UPDATE stats SET likes_received = likes_received + 1 WHERE id = ?", (target_id,))
        
        # Проверка на взаимность
        cur.execute("SELECT * FROM likes WHERE from_id = ? AND to_id = ?", (target_id, my_id))
        if cur.fetchone():
            cur.execute("UPDATE stats SET matches = matches + 1 WHERE id IN (?, ?)", (my_id, target_id))
            cur.execute("INSERT OR IGNORE INTO matches (user1_id, user2_id, match_date) VALUES (?, ?, ?)", 
                       (min(my_id, target_id), max(my_id, target_id), datetime.now().strftime("%Y-%m-%d %H:%M:%S")))
            conn.commit()
            
            await callback.message.delete()
            await callback.message.answer("🔥 Взаимно! Теперь вы можете общаться!\nПерейдите в 'Мои мэтчи' чтобы начать чат.", reply_markup=get_main_kb())
            
            try:
                await bot.send_message(target_id, f"🔥 У вас взаимная симпатия! Перейдите в 'Мои мэтчи' чтобы начать чат.", reply_markup=get_main_kb())
            except:
                pass
        else:
            conn.commit()
            await callback.answer("🚀 Лайк отправлен!", show_alert=True)
            
            cur.execute("SELECT * FROM users WHERE id = ?", (my_id,))
            me = cur.fetchone()
            if me and len(me) > 5 and me[5]:
                try:
                    response_kb = InlineKeyboardMarkup(inline_keyboard=[
                        [InlineKeyboardButton(text="❤️ Ответить лайком", callback_data=f"reply_like_{my_id}"),
                         InlineKeyboardButton(text="👎 Пропустить", callback_data=f"skip_notification_{my_id}")]
                    ])
                    caption = f"✨ Тебе понравился пользователь **{me[1]}, {me[2]}**!\n📍 {me[3]}\n\n📝 {me[4]}"
                    await bot.send_photo(target_id, me[5], caption=caption, reply_markup=response_kb, parse_mode="Markdown")
                except: 
                    try:
                        response_kb = InlineKeyboardMarkup(inline_keyboard=[
                            [InlineKeyboardButton(text="❤️ Ответить лайком", callback_data=f"reply_like_{my_id}"),
                             InlineKeyboardButton(text="👎 Пропустить", callback_data=f"skip_notification_{my_id}")]
                        ])
                        caption = f"✨ Тебе понравился пользователь **{me[1]}, {me[2]}**!\n📍 {me[3]}\n\n📝 {me[4]}"
                        await bot.send_message(target_id, caption, reply_markup=response_kb, parse_mode="Markdown")
                    except:
                        pass
            
            await callback.message.delete()
            await state.update_data(viewed_announcements=[])
    
    await callback.answer()

@dp.callback_query(F.data.startswith("reply_like_"))
async def reply_like_callback(callback: types.CallbackQuery):
    target_id = int(callback.data.split("_")[2])
    my_id = callback.from_user.id
    
    if my_id == target_id:
        await callback.answer("❌ Нельзя ответить самому себе!", show_alert=True)
        return
    
    with sqlite3.connect(DB_NAME) as conn:
        cur = conn.cursor()
        
        cur.execute("SELECT * FROM likes WHERE from_id = ? AND to_id = ?", (my_id, target_id))
        if cur.fetchone():
            await callback.answer("⚠️ Ты уже лайкал эту анкету!", show_alert=True)
            return
        
        cur.execute("INSERT INTO likes (from_id, to_id, is_super) VALUES (?, ?, 0)", (my_id, target_id))
        cur.execute("UPDATE stats SET likes_sent = likes_sent + 1 WHERE id = ?", (my_id,))
        cur.execute("UPDATE stats SET likes_received = likes_received + 1 WHERE id = ?", (target_id,))
        cur.execute("UPDATE stats SET matches = matches + 1 WHERE id IN (?, ?)", (my_id, target_id))
        
        cur.execute("INSERT OR IGNORE INTO matches (user1_id, user2_id, match_date) VALUES (?, ?, ?)", 
                   (min(my_id, target_id), max(my_id, target_id), datetime.now().strftime("%Y-%m-%d %H:%M:%S")))
        conn.commit()
        
        await callback.message.delete()
        await callback.message.answer("🔥 Взаимно! Теперь вы можете общаться!\nПерейдите в 'Мои мэтчи' чтобы начать чат.", reply_markup=get_main_kb())
        
        try:
            await bot.send_message(target_id, f"🔥 У вас взаимная симпатия! Перейдите в 'Мои мэтчи' чтобы начать чат.", reply_markup=get_main_kb())
        except:
            pass
    
    await callback.answer()

@dp.callback_query(F.data.startswith("superlike_"))
async def superlike_callback(callback: types.CallbackQuery, state: FSMContext):
    target_id = int(callback.data.split("_")[1])
    my_id = callback.from_user.id
    
    if my_id == target_id:
        await callback.answer("❌ Нельзя суперлайкать свою анкету!", show_alert=True)
        return
    
    with sqlite3.connect(DB_NAME) as conn:
        cur = conn.cursor()
        cur.execute("SELECT coins FROM users WHERE id = ?", (my_id,))
        coins_result = cur.fetchone()
        coins = coins_result[0] if coins_result else 0
        
        cur.execute("SELECT * FROM likes WHERE from_id = ? AND to_id = ?", (my_id, target_id))
        if cur.fetchone():
            await callback.answer("⚠️ Ты уже взаимодействовал с этой анкетой!", show_alert=True)
            return
        
        if coins >= SUPERLIKE_COST:
            cur.execute("UPDATE users SET coins = coins - ? WHERE id = ?", (SUPERLIKE_COST, my_id))
            cur.execute("INSERT INTO likes (from_id, to_id, is_super) VALUES (?, ?, 1)", (my_id, target_id))
            cur.execute("UPDATE stats SET likes_sent = likes_sent + 1, superlikes_sent = superlikes_sent + 1 WHERE id = ?", (my_id,))
            cur.execute("UPDATE stats SET likes_received = likes_received + 1 WHERE id = ?", (target_id,))
            
            cur.execute("SELECT * FROM likes WHERE from_id = ? AND to_id = ?", (target_id, my_id))
            if cur.fetchone():
                cur.execute("UPDATE stats SET matches = matches + 1 WHERE id IN (?, ?)", (my_id, target_id))
                cur.execute("INSERT OR IGNORE INTO matches (user1_id, user2_id, match_date) VALUES (?, ?, ?)", 
                           (min(my_id, target_id), max(my_id, target_id), datetime.now().strftime("%Y-%m-%d %H:%M:%S")))
                conn.commit()
                
                await callback.message.delete()
                await callback.message.answer("🔥 Взаимный суперлайк! Это судьба!\nПерейдите в 'Мои мэтчи' чтобы начать чат.", reply_markup=get_main_kb())
                
                try:
                    await bot.send_message(target_id, f"🔥 У вас взаимная симпатия! Перейдите в 'Мои мэтчи' чтобы начать чат.", reply_markup=get_main_kb())
                except:
                    pass
            else:
                conn.commit()
                await callback.answer("✨ Суперлайк отправлен!", show_alert=True)
                
                cur.execute("SELECT * FROM users WHERE id = ?", (my_id,))
                me = cur.fetchone()
                if me and len(me) > 5 and me[5]:
                    try:
                        response_kb = InlineKeyboardMarkup(inline_keyboard=[
                            [InlineKeyboardButton(text="❤️ Ответить лайком", callback_data=f"reply_like_{my_id}"),
                             InlineKeyboardButton(text="👎 Пропустить", callback_data=f"skip_notification_{my_id}")]
                        ])
                        caption = f"💫 **СУПЕРЛАЙК!** Пользователь **{me[1]}, {me[2]}** очень заинтересован в тебе!\n📍 {me[3]}\n\n📝 {me[4]}"
                        await bot.send_photo(target_id, me[5], caption=caption, reply_markup=response_kb, parse_mode="Markdown")
                    except: 
                        try:
                            response_kb = InlineKeyboardMarkup(inline_keyboard=[
                                [InlineKeyboardButton(text="❤️ Ответить лайком", callback_data=f"reply_like_{my_id}"),
                                 InlineKeyboardButton(text="👎 Пропустить", callback_data=f"skip_notification_{my_id}")]
                            ])
                            caption = f"💫 **СУПЕРЛАЙК!** Пользователь **{me[1]}, {me[2]}** очень заинтересован в тебе!\n📍 {me[3]}\n\n📝 {me[4]}"
                            await bot.send_message(target_id, caption, reply_markup=response_kb, parse_mode="Markdown")
                        except:
                            pass
                
                await callback.message.delete()
                await state.update_data(viewed_announcements=[])
        else:
            await callback.answer(f"❌ Недостаточно монет! Нужно {SUPERLIKE_COST} монет.", show_alert=True)
    
    await callback.answer()

@dp.callback_query(F.data.startswith("skip_"))
async def skip_callback(callback: types.CallbackQuery, state: FSMContext):
    await callback.message.delete()
    await callback.answer()
    # Показываем следующую анкету
    await show(callback.message, state)

@dp.callback_query(F.data.startswith("skip_notification_"))
async def skip_notification_callback(callback: types.CallbackQuery):
    await callback.message.delete()
    await callback.answer("👎 Пропущено")
    await callback.message.answer("🏠 Главное меню", reply_markup=get_main_kb())

@dp.callback_query(F.data.startswith("complain_"))
async def complain_callback(callback: types.CallbackQuery, state: FSMContext):
    target_id = int(callback.data.split("_")[1])
    my_id = callback.from_user.id
    
    if my_id == target_id:
        await callback.answer("❌ Нельзя жаловаться на себя!", show_alert=True)
        return
    
    with sqlite3.connect(DB_NAME) as conn:
        cur = conn.cursor()
        cur.execute("SELECT * FROM complaints WHERE from_id = ? AND to_id = ?", (my_id, target_id))
        if cur.fetchone():
            await callback.answer("⚠️ Вы уже жаловались на этого пользователя!", show_alert=True)
            return
        
        cur.execute("INSERT INTO complaints (from_id, to_id, complaint_date) VALUES (?, ?, ?)",
                   (my_id, target_id, datetime.now().strftime("%Y-%m-%d %H:%M:%S")))
        cur.execute("UPDATE users SET complaints = complaints + 1 WHERE id = ?", (target_id,))
        conn.commit()
    
    try:
        await bot.send_message(8719250029, f"⚠️ **Новая жалоба!**\n\nОт: {my_id}\nНа: {target_id}")
    except:
        pass
    
    await callback.answer("✅ Жалоба на этого пользователя отправлена!", show_alert=True)
    await callback.message.delete()
    await show(callback.message, state)

@dp.message(F.text == "📡 Радар")
async def radar(m: types.Message):
    my_id = m.from_user.id
    
    with sqlite3.connect(DB_NAME) as conn:
        cur = conn.cursor()
        cur.execute("SELECT stars FROM users WHERE id = ?", (my_id,))
        result = cur.fetchone()
        stars = result[0] if result else 0
        
        cur.execute("SELECT activated_at FROM radar_activations WHERE user_id = ?", (my_id,))
        radar_data = cur.fetchone()
        
        if radar_data and radar_data[0]:
            try:
                activated_at = datetime.strptime(radar_data[0], "%Y-%m-%d %H:%M:%S")
                if datetime.now() - activated_at < timedelta(hours=24):
                    cur.execute("SELECT from_id, is_super FROM likes WHERE to_id = ?", (my_id,))
                    likes = cur.fetchall()
                    
                    if likes:
                        message_text = "📡 **Радар обнаружил:**\n\n"
                        for from_id, is_super in likes:
                            cur.execute("SELECT name FROM users WHERE id = ?", (from_id,))
                            name_result = cur.fetchone()
                            name = name_result[0] if name_result else "Неизвестный"
                            emoji = "⭐" if is_super else "❤️"
                            message_text += f"{emoji} {name} (ID: {from_id})\n"
                        
                        message_text += "\n💡 Напиши им, ответь на лайк!"
                        await m.answer(message_text, parse_mode="Markdown", reply_markup=get_main_kb())
                    else:
                        await m.answer("📡 Пока никто не поставил тебе лайк. Продолжай искать!", reply_markup=get_main_kb())
                    return
            except:
                pass
        
        if stars >= RADAR_COST:
            confirm_kb = InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text="✅ Активировать", callback_data="activate_radar")],
                [InlineKeyboardButton(text="❌ Отмена", callback_data="back_to_menu")]
            ])
            await m.answer(f"📡 Активировать радар на 24 часа?\n\nСтоимость: {RADAR_COST} ⭐\nУ тебя: {stars} ⭐\n\nРадар покажет всех, кто поставил тебе лайк!", 
                          parse_mode="Markdown", reply_markup=confirm_kb)
        else:
            await m.answer(f"❌ Недостаточно звезд! Нужно {RADAR_COST} звезд. Купи их в магазине за монеты!", 
                          reply_markup=get_main_kb())

@dp.callback_query(F.data == "activate_radar")
async def activate_radar(callback: types.CallbackQuery):
    with sqlite3.connect(DB_NAME) as conn:
        cur = conn.cursor()
        cur.execute("SELECT stars FROM users WHERE id = ?", (callback.from_user.id,))
        stars_result = cur.fetchone()
        stars = stars_result[0] if stars_result else 0
        
        if stars >= RADAR_COST:
            cur.execute("UPDATE users SET stars = stars - ? WHERE id = ?", (RADAR_COST, callback.from_user.id))
            cur.execute("INSERT OR REPLACE INTO radar_activations (user_id, activated_at) VALUES (?, ?)", 
                       (callback.from_user.id, datetime.now().strftime("%Y-%m-%d %H:%M:%S")))
            conn.commit()
            await callback.answer("✅ Радар активирован на 24 часа!", show_alert=True)
            await callback.message.delete()
            await callback.message.answer("📡 Радар активирован! Используй кнопку 'Радар' чтобы увидеть кто тебя лайкнул.", 
                                         reply_markup=get_main_kb())
        else:
            await callback.answer("❌ Недостаточно звезд!", show_alert=True)

@dp.message(F.text == "👤 Моя анкета")
async def my(m: types.Message):
    with sqlite3.connect(DB_NAME) as conn:
        cur = conn.cursor()
        cur.execute("SELECT * FROM users WHERE id = ?", (m.from_user.id,))
        user = cur.fetchone()
        if user: 
            await send_card(m.from_user.id, user, "Твоя карточка:\n\n")
        else: 
            await m.answer("Зарегистрируйся через /start", reply_markup=get_main_kb())

@dp.message(F.text == "📊 Статистика")
async def stats(m: types.Message):
    with sqlite3.connect(DB_NAME) as conn:
        cur = conn.cursor()
        cur.execute("SELECT u.reg_date, u.coins, u.stars, u.complaints, s.views, s.likes_sent, s.likes_received, s.matches, s.superlikes_sent "
                    "FROM users u JOIN stats s ON u.id = s.id WHERE u.id = ?", (m.from_user.id,))
        data = cur.fetchone()
        if data:
            await m.answer(f"📊 **Твоя статистика:**\n\n📅 С нами с: `{data[0]}`\n💰 Монет: `{data[1]}`\n⭐ Звезд: `{data[2]}`\n⚠️ Жалоб: `{data[3]}`\n👀 Просмотров: `{data[4]}`\n📤 Лайков: `{data[5]}`\n❤️ Тебя лайкнули: `{data[6]}`\n🔥 Мэтчей: `{data[7]}`\n⭐ Суперлайков: `{data[8]}`", 
                          parse_mode="Markdown", reply_markup=get_main_kb())
        else:
            await m.answer("❌ Данные не найдены. Зарегистрируйтесь заново.", reply_markup=get_main_kb())

@dp.message(F.text == "💌 Мои мэтчи")
async def my_matches(m: types.Message):
    my_id = m.from_user.id
    
    with sqlite3.connect(DB_NAME) as conn:
        cur = conn.cursor()
        cur.execute("""SELECT DISTINCT 
                    CASE WHEN user1_id = ? THEN user2_id ELSE user1_id END as match_id
                    FROM matches WHERE user1_id = ? OR user2_id = ?""", (my_id, my_id, my_id))
        matches = cur.fetchall()
        
        if not matches:
            await m.answer("😔 У вас пока нет мэтчей. Продолжайте просматривать анкеты и ставить лайки!", reply_markup=get_main_kb())
            return
        
        keyboard = []
        for match in matches:
            match_id = match[0]
            cur.execute("SELECT name FROM users WHERE id = ?", (match_id,))
            name_result = cur.fetchone()
            if name_result:
                name = name_result[0]
                keyboard.append([InlineKeyboardButton(text=f"💬 {name}", callback_data=f"chat_{match_id}")])
        
        keyboard.append([InlineKeyboardButton(text="🔙 Назад", callback_data="back_to_menu")])
        
        if keyboard:
            kb = InlineKeyboardMarkup(inline_keyboard=keyboard)
            await m.answer("💌 **Ваши мэтчи:**\n\nВыберите человека для общения:", parse_mode="Markdown", reply_markup=kb)
        else:
            await m.answer("😔 У вас пока нет мэтчей.", reply_markup=get_main_kb())

@dp.callback_query(F.data.startswith("chat_"))
async def start_chat(callback: types.CallbackQuery, state: FSMContext):
    partner_id = int(callback.data.split("_")[1])
    
    await state.set_state(Form.chatting_with)
    await state.update_data(chatting_with=partner_id)
    
    await callback.message.delete()
    await callback.message.answer(f"🤐 Чат с пользователем открыт. Напиши /exit для выхода.", reply_markup=ReplyKeyboardRemove())
    await callback.answer()

@dp.message(Form.chatting_with)
async def chat_proc(m: types.Message, state: FSMContext):
    if m.text == "/exit":
        await state.clear()
        return await m.answer("🚪 Вышли из чата.", reply_markup=get_main_kb())
    
    data = await state.get_data()
    partner_id = data.get('chatting_with')
    try:
        await bot.send_message(partner_id, f"💬 Сообщение от пользователя:\n{m.text}")
        await m.answer("✅ Сообщение отправлено!")
    except Exception as e:
        await m.answer(f"❌ Ошибка отправки: {str(e)}")

@dp.message(F.text == "⚙️ Редактировать профиль")
async def edit(m: types.Message, state: FSMContext):
    await m.answer("Давай обновим анкету. Как тебя зовут?")
    await state.set_state(Form.name)

@dp.message(F.text == "🏠 Главное меню")
async def menu(m: types.Message, state: FSMContext):
    await state.clear()
    await m.answer("🏠 Меню", reply_markup=get_main_kb())

async def main():
    print("Бот запущен!")
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())