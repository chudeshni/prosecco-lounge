# pyright: basic
import json, os, time, urllib.request
from datetime import datetime, timedelta, timezone
import sys, io
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')
sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding='utf-8')
# ===== НАСТРОЙКИ =====
ADMIN_IDS = ["666923034", "976476491"]  # ты и Майда
TABLES = 7        # всего столов
VIP_TABLES = 1    # VIP-комната на балконе
DURATION = 2      # на сколько часов занимается стол
PHONE = "+7 899 130-63-562"
# Токен в код не вписываем: он лежит в файле token.txt рядом с ботом
# (или в переменной окружения BOT_TOKEN на сервере)
# =====================

HERE = os.path.dirname(os.path.abspath(__file__))
FOLDER = "/app/data" if os.path.isdir("/app/data") else HERE
FILE = os.path.join(FOLDER, "bookings.json")
MSK = timezone(timedelta(hours=3))
WEEK = ["Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс"]
ADMIN_MENU = {"keyboard": [[{"text": "📋 Брони"}, {"text": "➕ Занять стол"}]],
              "resize_keyboard": True}
TOKEN = ""
users = {}
bookings = []

def load_token():
    path = os.path.join(HERE, "token.txt")
    if os.environ.get("BOT_TOKEN"):
        return os.environ["BOT_TOKEN"].strip()
    if os.path.exists(path):
        with open(path, encoding="utf-8-sig") as f:
            return f.read().strip()
    raise SystemExit("Создай рядом с bot.py файл token.txt и вставь в него токен")

def load():
    if not os.path.exists(FILE):
        return
    with open(FILE, encoding="utf-8") as f:
        for n, b in enumerate(json.load(f)):
            if isinstance(b, list):   # брони из прошлой версии
                b = {"id": n + 1, "date": b[0], "hour": b[1], "vip": b[2],
                     "chat": None, "name": "", "phone": "", "guests": "", "ok": True}
            bookings.append(b)

def save():
    old = (datetime.now(MSK) - timedelta(days=2)).date().isoformat()
    bookings[:] = [b for b in bookings if b["date"] >= old]   # старые данные не храним
    with open(FILE + ".tmp", "w", encoding="utf-8") as f:
        json.dump(bookings, f, ensure_ascii=False)
    os.replace(FILE + ".tmp", FILE)

def api(method, **data):
    req = urllib.request.Request(f"https://api.telegram.org/bot{TOKEN}/{method}",
        json.dumps(data).encode(), {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r)["result"]

def say(chat, text, markup=None):
    data = {"chat_id": chat, "text": text}
    if markup:
        data["reply_markup"] = markup
    api("sendMessage", **data)

def try_say(chat, text, markup=None):
    try:
        say(chat, text, markup)
        return True
    except Exception as e:
        print("Не доставлено:", chat, e)
        return False

def buttons(items, row):
    keys = [{"text": t, "callback_data": d} for t, d in items]
    return {"inline_keyboard": [keys[i:i + row] for i in range(0, len(keys), row)]}

def is_admin(chat):
    return str(chat) in ADMIN_IDS

def idle_keyboard(chat):
    return ADMIN_MENU if is_admin(chat) else {"remove_keyboard": True}

def nice(date):
    d = datetime.fromisoformat(date)
    return f"{WEEK[d.weekday()]} {d:%d.%m}"

def when(date, hour):
    text = f"{nice(date)} в {hour % 24:02}:00"
    if hour >= 24:
        text += f" (ночь на {WEEK[(datetime.fromisoformat(date).weekday() + 1) % 7]})"
    return text

def days():
    start = (datetime.now(MSK) - timedelta(hours=5)).date()
    return [(start + timedelta(days=i)).isoformat() for i in range(14)]

def free_hours(date, vip):
    start = datetime.fromisoformat(date).replace(tzinfo=MSK)
    close = 29 if start.weekday() in (4, 5) else 26   # пт, сб до 05:00
    limit = VIP_TABLES if vip else TABLES - VIP_TABLES
    result = []
    for h in range(14, close):
        busy = sum(1 for b in bookings if b["date"] == date and b["vip"] == vip
                   and abs(b["hour"] - h) < DURATION)
        if busy < limit and start + timedelta(hours=h) > datetime.now(MSK):
            result.append(h)
    return result

def card(b):
    lines = [when(b["date"], b["hour"]) + (" · VIP" if b["vip"] else "")]
    if b["guests"]:
        lines.append(f"Гостей: {b['guests']}")
    if b["name"]:
        lines.append(f"Имя: {b['name']}")
    if b["phone"]:
        lines.append(f"Телефон: {b['phone']}")
    lines.append("✅ Подтверждена" if b["ok"] else "⏳ Ждёт подтверждения")
    return "\n".join(lines)

def admin_buttons(b):
    items = [] if b["ok"] else [("✅ Подтвердить", f"ok:{b['id']}")]
    return buttons(items + [("❌ Отменить", f"no:{b['id']}")], 2)

def upcoming():
    return sorted((b for b in bookings if b["date"] >= days()[0]),
                  key=lambda b: (b["date"], b["hour"]))

def ask_date(chat, manual=False):
    users[chat] = {"step": "date", "manual": manual}
    items = [(nice(d), "d:" + d) for d in days()
             if free_hours(d, False) or free_hours(d, True)]
    say(chat, "Выберите дату:", buttons(items, 3))

def show_list(chat):
    rows = upcoming()
    if not rows:
        return say(chat, "Броней нет")
    for b in rows[:20]:
        say(chat, card(b), admin_buttons(b))
    if len(rows) > 20:
        say(chat, f"Показаны ближайшие 20 из {len(rows)}")

def show_mine(chat):
    rows = [b for b in upcoming() if b["chat"] == chat]
    if not rows:
        return say(chat, "У вас нет активных броней. Чтобы забронировать, нажмите /start")
    for b in rows:
        say(chat, card(b), buttons([("❌ Отменить бронь", f"my:{b['id']}")], 1))

def add(chat, form, name, phone, ok):
    b = {"id": max([x["id"] for x in bookings], default=0) + 1,
         "date": form["date"], "hour": form["hour"], "vip": form["vip"],
         "chat": None if form["manual"] else chat,
         "guests": form["guests"], "name": name, "phone": phone, "ok": ok}
    bookings.append(b)
    save()
    return b

def finish(chat, form, name, phone, username=None):
    users.pop(chat, None)
    if form["hour"] not in free_hours(form["date"], form["vip"]):
        say(chat, "Это время уже заняли.", idle_keyboard(chat))
        return ask_date(chat, form["manual"])
    if form["manual"]:
        b = add(chat, form, name, phone, True)
        return say(chat, "Стол занят:\n" + card(b), idle_keyboard(chat))
    b = add(chat, form, name, phone, False)
    text = "Новая бронь\n" + card(b) + f"\nTelegram: {'@' + username if username else 'нет username'}"
    sent = [try_say(a, text, admin_buttons(b)) for a in ADMIN_IDS]
    if not any(sent):
        bookings.remove(b)
        save()
        return say(chat, f"Не удалось отправить заявку. Позвоните нам: {PHONE}", idle_keyboard(chat))
    say(chat, f"Заявка на {when(b['date'], b['hour'])} отправлена. Напишем, когда подтвердим.",
        idle_keyboard(chat))
    say(chat, "Если планы изменятся:", buttons([("❌ Отменить бронь", f"my:{b['id']}")], 1))

def manage(chat, kind, number):
    b = next((x for x in bookings if x["id"] == number), None)
    admin_action = kind in ("ok", "no", "noyes")
    if admin_action and not is_admin(chat):
        return
    if not b or (not admin_action and b["chat"] != chat):
        return say(chat, "Эта бронь уже отменена или не найдена.")
    slot = when(b["date"], b["hour"])
    if kind in ("no", "my"):
        return say(chat, f"Точно отменить бронь на {slot}?",
                   buttons([("Да, отменить", f"{kind}yes:{number}")], 1))
    if kind == "ok":
        if b["ok"]:
            return say(chat, "Уже подтверждена.")
        b["ok"] = True
        save()
        if b["chat"]:
            try_say(b["chat"], f"✅ Ваша бронь на {slot} подтверждена. Ждём вас!")
        for a in ADMIN_IDS:
            try_say(a, "Бронь подтверждена:\n" + card(b))
        return
    bookings.remove(b)
    save()
    if kind == "noyes" and b["chat"]:
        try_say(b["chat"], f"К сожалению, бронь на {slot} отменена. Вопросы: {PHONE}")
    who = "администратором" if kind == "noyes" else "гостем"
    for a in ADMIN_IDS:
        try_say(a, f"Бронь отменена {who}:\n{card(b)}")
    if not is_admin(chat):
        say(chat, "Бронь отменена.")

def click(q):
    api("answerCallbackQuery", callback_query_id=q["id"])
    chat = q["message"]["chat"]["id"]
    kind, value = q["data"].split(":", 1)
    if kind in ("ok", "no", "noyes", "my", "myyes"):
        return manage(chat, kind, int(value))
    form = users.get(chat)
    if not form:
        return say(chat, "Чтобы начать заново, нажмите /start")
    if kind == "d" and form["step"] == "date":
        form.update(step="guests", date=value)
        say(chat, "Сколько будет гостей? (7–8 человек размещаем в VIP-комнате на балконе)",
            buttons([(str(n), f"g:{n}") for n in range(1, 9)], 4))
    elif kind == "g" and form["step"] == "guests":
        vip = int(value) > 6
        hours = free_hours(form["date"], vip)
        if not hours:
            say(chat, "На эту дату нет свободного времени для такой компании.")
            return ask_date(chat, form["manual"])
        form.update(step="time", guests=value, vip=vip)
        say(chat, f"{nice(form['date'])}. Свободное время:",
            buttons([(f"{h % 24:02}:00", f"t:{h}") for h in hours], 4))
    elif kind == "t" and form["step"] == "time":
        form.update(step="name", hour=int(value))
        say(chat, "Имя гостя или комментарий?" if form["manual"] else "Как вас зовут?")

def handle(msg):
    if msg["chat"]["type"] != "private":
        return
    chat, text = msg["chat"]["id"], msg.get("text", "").strip()
    if text == "/id":
        return say(chat, f"Ваш ID: {chat}")
    if is_admin(chat) and text == "📋 Брони":
        users.pop(chat, None)
        return show_list(chat)
    if is_admin(chat) and text == "➕ Занять стол":
        return ask_date(chat, manual=True)
    if text == "/my":
        users.pop(chat, None)
        return show_mine(chat)
    if text.startswith("/start"):
        hello = "Здравствуйте! Это бронь столика в «Просекко Лаундж». Ваши брони: /my"
        say(chat, hello, idle_keyboard(chat))
        return ask_date(chat)
    form = users.get(chat)
    if form and form["step"] == "name" and text:
        if form["manual"]:
            return finish(chat, form, text[:100], "")
        form.update(step="phone", name=text[:100])
        keyboard = {"keyboard": [[{"text": "📱 Отправить мой номер", "request_contact": True}]],
                    "resize_keyboard": True, "one_time_keyboard": True}
        return say(chat, "Нажмите кнопку или напишите номер телефона.", keyboard)
    if form and form["step"] == "phone":
        phone = msg.get("contact", {}).get("phone_number") or text[:30]
        if sum(c.isdigit() for c in phone) < 10:
            return say(chat, "Напишите номер полностью, например +7 900 000-00-00")
        return finish(chat, form, form["name"], phone, msg["from"].get("username"))
    say(chat, "Чтобы забронировать столик, нажмите /start")

def main():
    global TOKEN
    TOKEN = load_token()
    load()
    print("Бот запущен. Не закрывай это окно.")
    offset = 0
    while True:
        try:
            for u in api("getUpdates", offset=offset, timeout=30):
                offset = u["update_id"] + 1
                if "message" in u:
                    handle(u["message"])
                elif "callback_query" in u:
                    click(u["callback_query"])
        except Exception as e:
            print("Ошибка:", e)
            time.sleep(3)

if __name__ == "__main__":
    main()
