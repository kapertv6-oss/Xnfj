import random
import json
import os
import asyncio
from datetime import datetime, timedelta
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    Application, CommandHandler, ContextTypes,
    CallbackQueryHandler
)

TOKEN = "8116678090:AAGs6ZYeoqnG8uFPolsemkvbofKFbHDW6XM"
RATING_FILE = "rating.json"

# ---------- БЕЗОПАСНАЯ РАБОТА С ФАЙЛОМ ----------
rating_lock = asyncio.Lock()

def load_rating():
    if not os.path.exists(RATING_FILE):
        return {}
    with open(RATING_FILE, "r", encoding="utf-8") as f:
        return json.load(f)

async def save_rating_safe():
    async with rating_lock:
        with open(RATING_FILE, "w", encoding="utf-8") as f:
            json.dump(rating, f, indent=4, ensure_ascii=False)

rating = load_rating()

def ensure_player(username):
    if username not in rating:
        rating[username] = {
            "wins":0,
            "losses":0,
            "beer":0,
            "last_pivo": None,
            "last_bonus": None
        }

# ---------- ДУЭЛИ ----------
duels = {}  # ключ: chat_id, значение: список дуэлей

def is_group(update: Update):
    return update.effective_chat.type in ("group", "supergroup")

# ---------- КОМАНДЫ ----------
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = (
        "🍺 Пивная Дуэль — ИГРА 🍺\n\n"
        "⚠️ Всё виртуально\n\n"
        "📜 Команды:\n"
        "/duel @username — вызвать на дуэль\n"
        "/accept — принять дуэль\n"
        "/drink — сделать ход\n"
        "/pivo — выпить случайное количество пива (раз в 30 мин)\n"
        "/status — посмотреть свою статистику\n"
        "/rating — рейтинг игроков (топ-5)\n"
        "/clear_rating @username — очистить рейтинг игрока\n"
        "/remove_rating @username — удалить игрока из рейтинга\n\n"
        "🎲 Правила:\n"
        "• 1–5 литров за ход\n"
        "• 35% шанс проиграть\n"
        "• Побеждает тот, кто выпил больше\n"
        "💡 Можно использовать кнопки для команд"
    )
    await update.message.reply_text(text)

# ---------- DUEL ----------
async def duel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_group(update):
        return
    if not context.args:
        await update.message.reply_text("❌ Укажи @username")
        return

    challenger = update.effective_user.username
    if not challenger:
        await update.message.reply_text("❌ У тебя нет username")
        return

    opponent = context.args[0].replace("@", "")
    chat_id = update.effective_chat.id

    if opponent == challenger:
        await update.message.reply_text("❌ Нельзя вызвать себя")
        return

    duels.setdefault(chat_id, [])
    duel_data = {
        "p1": challenger,
        "p2": opponent,
        "beer": {challenger:0, opponent:0},
        "turn": opponent
    }
    duels[chat_id].append(duel_data)
    duel_index = len(duels[chat_id])-1

    keyboard = [
        [InlineKeyboardButton("Принять дуэль ✅", callback_data=f"accept:{chat_id}:{duel_index}")],
        [InlineKeyboardButton("❌ Отказаться", callback_data=f"decline:{chat_id}:{duel_index}")]
    ]
    reply_markup = InlineKeyboardMarkup(keyboard)

    await update.message.reply_text(
        f"⚔️ ДУЭЛЬ! ⚔️\n\n"
        f"@{challenger} вызывает @{opponent}\n"
        f"@{opponent}, нажми кнопку чтобы принять или отказаться",
        reply_markup=reply_markup
    )

# ---------- DRINK ----------
async def drink_logic(chat_id, duel_index, user, query):
    duel = duels[chat_id][duel_index]
    if user != duel["turn"]:
        await query.answer("⏳ Сейчас не твой ход", show_alert=True)
        return

    if random.random() < 0.35:
        winner = duel["p1"] if user == duel["p2"] else duel["p2"]
        ensure_player(winner)
        ensure_player(user)
        rating[winner]["wins"] += 1
        rating[user]["losses"] += 1
        await save_rating_safe()

        await query.edit_message_text(
            f"💥 @{user} проиграл дуэль!\n"
            f"🏆 Победитель: @{winner}\n\n"
            f"📊 Итог:\n"
            f"@{duel['p1']}: {duel['beer'][duel['p1']]} л\n"
            f"@{duel['p2']}: {duel['beer'][duel['p2']]} л"
        )
        duels[chat_id].pop(duel_index)
        return

    liters = random.randint(1,5)
    duel["beer"][user] += liters
    ensure_player(user)
    rating[user]["beer"] += liters
    await save_rating_safe()

    duel["turn"] = duel["p1"] if user == duel["p2"] else duel["p2"]

    keyboard = [[InlineKeyboardButton("🍺 Выпить", callback_data=f"drink:{chat_id}:{duel_index}")],
                [InlineKeyboardButton("❌ Отказаться", callback_data=f"decline:{chat_id}:{duel_index}")]]
    reply_markup = InlineKeyboardMarkup(keyboard)

    await query.edit_message_text(
        f"🍺 @{user} выпил {liters} л\n"
        f"➡️ Всего за дуэль: {duel['beer'][user]} л\n\n"
        f"📊 Счёт:\n"
        f"@{duel['p1']}: {duel['beer'][duel['p1']]} л\n"
        f"@{duel['p2']}: {duel['beer'][duel['p2']]} л\n\n"
        f"➡️ Ход @{duel['turn']}",
        reply_markup=reply_markup
    )

# ---------- CALLBACK ----------
async def button(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    data = query.data
    parts = data.split(":")
    action = parts[0]
    chat_id = int(parts[1])
    duel_index = int(parts[2])

    if action == "accept":
        duel = duels[chat_id][duel_index]
        user = query.from_user.username
        if user == duel["p2"]:
            keyboard = [[InlineKeyboardButton("🍺 Выпить", callback_data=f"drink:{chat_id}:{duel_index}")],
                        [InlineKeyboardButton("❌ Отказаться", callback_data=f"decline:{chat_id}:{duel_index}")]]
            reply_markup = InlineKeyboardMarkup(keyboard)
            await query.edit_message_text(f"🍻 @{user} принял дуэль! Первым ходит @{duel['turn']}",
                                          reply_markup=reply_markup)

    elif action == "decline":
        duel = duels[chat_id][duel_index]
        user = query.from_user.username
        if user == duel["p2"] or user == duel["p1"]:
            await query.edit_message_text(f"❌ @{user} отказался от дуэли. Дуэль отменена.")
            duels[chat_id].pop(duel_index)

    elif action == "drink":
        user = query.from_user.username
        await drink_logic(chat_id, duel_index, user, query)

# ---------- РЕЙТИНГ ----------
async def rating_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    try:
        if not rating:
            await update.message.reply_text("❌ Рейтинг пуст")
            return

        top = sorted(rating.items(), key=lambda x: x[1]["wins"], reverse=True)[:5]
        text = "🏆 🌟 ТОП-5 ИГРОКОВ ПИВНОЙ ДУЭЛИ 🌟 🏆\n\n"

        for i, (user, data) in enumerate(top, 1):
            username = user if user else f"User{i}"
            wins = data.get("wins",0)
            losses = data.get("losses",0)
            beer = data.get("beer",0)
            text += (
                f"{i}. 🍺 {username}\n"
                f"   🏆 Побед: {wins}  💀 Поражений: {losses}  🍻 Выпито: {beer} л\n\n"
            )

        await update.message.reply_text(text)
    except Exception as e:
        await update.message.reply_text(f"❌ Ошибка при выводе рейтинга: {e}")

# ---------- СЕКРЕТНАЯ КОМАНДА ----------
async def add_rating(update: Update, context: ContextTypes.DEFAULT_TYPE):
    args = context.args
    if len(args) != 2:
        await update.message.reply_text("❌ Использование: /add_rating @username количество(1-5000)")
        return

    username = args[0].replace("@", "")
    try:
        count = int(args[1])
    except:
        await update.message.reply_text("❌ Количество должно быть числом от 1 до 5000")
        return

    if count < 1 or count > 5000:
        await update.message.reply_text("❌ Количество должно быть от 1 до 5000")
        return

    ensure_player(username)
    rating[username]["wins"] += count
    await save_rating_safe()

    msg = await update.message.reply_text(f"✅ {username} получил {count} побед(ы)!")
    try:
        await msg.delete()
        await update.message.delete()
    except:
        pass

# ---------- ОЧИСТКА РЕЙТИНГА ----------
async def clear_rating(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not context.args:
        await update.message.reply_text("❌ Укажи @username для очистки рейтинга")
        return

    username = context.args[0].replace("@", "")
    if username not in rating:
        await update.message.reply_text(f"❌ Игрок @{username} не найден в рейтинге")
        return

    rating[username] = {"wins":0,"losses":0,"beer":0, "last_pivo": None, "last_bonus": None}
    await save_rating_safe()
    await update.message.reply_text(f"✅ Рейтинг @{username} очищен!")

# ---------- УДАЛЕНИЕ ИЗ РЕЙТИНГА ----------
async def remove_rating(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not context.args:
        await update.message.reply_text("❌ Укажи @username для удаления из рейтинга")
        return

    username = context.args[0].replace("@", "")
    if username not in rating:
        await update.message.reply_text(f"❌ Игрок @{username} не найден в рейтинге")
        return

    del rating[username]
    await save_rating_safe()
    await update.message.reply_text(f"🗑️ Игрок @{username} удалён из рейтинга!")

# ---------- КОМАНДА /PIVO ----------
async def pivo(update: Update, context: ContextTypes.DEFAULT_TYPE):
    username = update.effective_user.username
    ensure_player(username)
    now = datetime.utcnow()

    last = rating[username].get("last_pivo")
    if last:
        last_time = datetime.fromisoformat(last)
        if now - last_time < timedelta(minutes=30):
            remaining = timedelta(minutes=30) - (now - last_time)
            minutes = remaining.seconds // 60
            await update.message.reply_text(f"⏳ @{username}, можно пить через {minutes} минут")
            return

    liters = random.randint(1,50)
    rating[username]["beer"] += liters
    rating[username]["last_pivo"] = now.isoformat()

    bonus_text = ""
    last_bonus = rating[username].get("last_bonus")
    if not last_bonus or now - datetime.fromisoformat(last_bonus) >= timedelta(hours=1):
        if random.random() < 0.2:  # 20% шанс бонуса
            bonus = random.randint(1,20)
            rating[username]["beer"] += bonus
            rating[username]["last_bonus"] = now.isoformat()
            bonus_text = f"\n🎁 Бонус: +{bonus} л пива!"

    await save_rating_safe()
    await update.message.reply_text(f"🍺 @{username} выпил {liters} л пива!{bonus_text}")

# ---------- НОВАЯ КОМАНДА /STATUS ----------
async def status(update: Update, context: ContextTypes.DEFAULT_TYPE):
    username = update.effective_user.username
    ensure_player(username)
    data = rating[username]

    text = (
        f"📊 Статистика игрока @{username} 📊\n\n"
        f"🏆 Победы: {data.get('wins',0)}\n"
        f"💀 Поражения: {data.get('losses',0)}\n"
        f"🍻 Всего выпито пива: {data.get('beer',0)} л\n"
    )

    last_pivo = data.get("last_pivo")
    if last_pivo:
        last_time = datetime.fromisoformat(last_pivo)
        remaining = timedelta(minutes=30) - (datetime.utcnow() - last_time)
        if remaining.total_seconds() > 0:
            minutes = remaining.seconds // 60
            text += f"⏳ Можно выпить снова через: {minutes} мин\n"

    last_bonus = data.get("last_bonus")
    if last_bonus:
        last_time = datetime.fromisoformat(last_bonus)
        remaining = timedelta(hours=1) - (datetime.utcnow() - last_time)
        if remaining.total_seconds() > 0:
            minutes = remaining.seconds // 60
            text += f"🎁 Бонусный шанс через: {minutes} мин\n"

    await update.message.reply_text(text)

# ---------- ЗАПУСК ----------
def main():
    app = Application.builder().token(TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("duel", duel))
    app.add_handler(CommandHandler("rating", rating_cmd))
    app.add_handler(CommandHandler("add_rating", add_rating))  # секретная команда
    app.add_handler(CommandHandler("clear_rating", clear_rating))
    app.add_handler(CommandHandler("remove_rating", remove_rating))  # удаление участника
    app.add_handler(CommandHandler("pivo", pivo))  # новая команда
    app.add_handler(CommandHandler("status", status))  # новая команда статистики
    app.add_handler(CallbackQueryHandler(button))
    print("🍺 Пивная Дуэль запущена")
    app.run_polling()

if __name__ == "__main__":
    main()