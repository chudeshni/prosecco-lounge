# pyright: basic
import json, os, time, urllib.request
from datetime import datetime, timedelta, timezone

# ===== НАСТРОЙКИ =====
TOKEN = "ВСТАВЬ_ТОКЕН"
ADMIN_IDS = ["", ""]
TABLES = 7        # всего столов
VIP_TABLES = 1    # VIP-комната на балконе
DURATION = 2      # на сколько часов занимается стол
# =====================

FOLDER = "/app/data" if os.path.isdir("/app/data") else os.path.dirname(os.path.abspath(__file__))
FILE = os.path.join(FOLDER, "bookings.json")
MSK = timezone(timedelta(hours=3))
WEEK = ["Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс"]
users = {}
bookings = []   # [дата, час, вип]
if os.path.exists(FILE):
    with open(FILE, encoding="utf-8") as f:
        bookings = json.load(f)

def save():
    with open(FILE, "w", encoding="utf-8") as f:
        json.dump(bookings, f)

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

def buttons(items, row):
    keys = [{"text": t, "callback_data": d} for t, d in items]
    return {"inline_keyboard": [keys[i:i + row] for i in range(0, len(keys), row)]}

def nice(date):
    d = datetime.fromisoformat(date)
    return f"{WEEK[d.weekday()]} {d:%d.%m}"

def when(date, hour):
    text = f"{nice(date)} в {hour % 24:02}:00"
    if hour >= 24:
        next_day = WEEK[(datetime.fromisoformat(date).weekday() + 1) % 7]
        text += f" (ночь на {next_day})"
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
        busy = sum(1 for b in bookings
                   if b[0] == date and b[2] == vip and abs(b[1] - h) < DURATION)
        if busy < limit and start + timedelta(hours=h) > datetime.now(MSK):
            result.append(h)
    return result

def ask_date(chat):
    users[chat] = {"step": "date"}
    items = [(nice(d), "d:" + d) for d in days()
             if free_hours(d, False) or free_hours(d, True)]
    say(chat, "Выберите дату:", buttons(items, 3))

def click(q):
    api("answerCallbackQuery", callback_query_id=q["id"])
    chat = q["message"]["chat"]["id"]
    kind, value = q["data"].split(":", 1)
    form = users.get(chat)
    if not form:
        return say(chat, "Чтобы начать заново, нажмите /start")
    if kind == "d" and form["step"] == "date":
        form.update(step="guests", date=value)
        items = [(str(n), f"g:{n}") for n in range(1, 9)]
        say(chat, "Сколько будет гостей? (7–8 человек размещаем в VIP-комнате на балконе)",
            buttons(items, 4))
    elif kind == "g" and form["step"] == "guests":
        vip = int(value) > 6
        hours = free_hours(form["date"], vip)
        if not hours:
            say(chat, "На эту дату нет свободного времени для такой компании.")
            return ask_date(chat)
        form.update(step="time", guests=value, vip=vip)
        items = [(f"{h % 24:02}:00", f"t:{h}") for h in hours]
        say(chat, f"{nice(form['date'])}. Свободное время:", buttons(items, 4))
    elif kind == "t" and form["step"] == "time":
        form.update(step="name", hour=int(value))
        say(chat, "Как вас зовут?")

def admin_command(chat, text):
    parts = text.lower().split()
    if parts[0] == "/list":
        rows = [when(d, h) + (" VIP" if v else "")
                for d, h, v in sorted(bookings) if d >= days()[0]]
        return say(chat, "\n".join(rows[:100]) or "Броней нет")
    try:
        date = next(d for d in days() if nice(d).endswith(parts[1]))
        hour = int(parts[2].split(":")[0])
        item = [date, hour + 24 if hour < 14 else hour, "vip" in parts]
        if parts[0] == "/busy":
            bookings.append(item)
        else:
            bookings.remove(item)
        save()
        say(chat, "Готово")
    except (StopIteration, IndexError, ValueError):
        say(chat, "Пример: /busy 31.12 19 (для VIP: /busy 31.12 19 vip)")

def finish(msg, chat, form, phone):
    if form["hour"] not in free_hours(form["date"], form["vip"]):
        say(chat, "Это время уже заняли.", {"remove_keyboard": True})
        return ask_date(chat)
    user = msg["from"].get("username")
    slot = when(form["date"], form["hour"])
    text = (f"Новая бронь{' (VIP)' if form['vip'] else ''}\nКогда: {slot}\n"
            f"Гостей: {form['guests']}\nИмя: {form['name']}\nТелефон: {phone}\n"
            f"Telegram: {'@' + user if user else 'нет username'}")
    delivered = False
    for admin in filter(None, ADMIN_IDS):
        try:
            say(admin, text)
            delivered = True
        except Exception as e:
            print("Не доставлено админу", admin, e)
    if delivered:
        bookings.append([form["date"], form["hour"], form["vip"]])
        save()
        answer = f"Заявка на {slot} отправлена. Мы свяжемся с вами для подтверждения."
    else:
        answer = "Не удалось отправить заявку. Позвоните нам: +7 991 306-35-62"
    say(chat, answer, {"remove_keyboard": True})
    del users[chat]

def handle(msg):
    if msg["chat"]["type"] != "private":
        return
    chat, text = msg["chat"]["id"], msg.get("text", "").strip()
    print("Пишет:", chat, msg["from"].get("username"))
    if text == "/id":
        return say(chat, f"Ваш ID: {chat}")
    if str(chat) in ADMIN_IDS and text.split(" ")[0] in ("/list", "/busy", "/free"):
        return admin_command(chat, text)
    if text.startswith("/start"):
        say(chat, "Здравствуйте! Это бронь столика в «Просекко Лаундж».")
        return ask_date(chat)
    form = users.get(chat)
    if form and form["step"] == "name" and text:
        form.update(step="phone", name=text[:100])
        keyboard = {"keyboard": [[{"text": "📱 Отправить мой номер", "request_contact": True}]],
                    "resize_keyboard": True, "one_time_keyboard": True}
        return say(chat, "Нажмите кнопку или напишите номер телефона.", keyboard)
    if form and form["step"] == "phone":
        phone = msg.get("contact", {}).get("phone_number") or text[:30]
        if sum(c.isdigit() for c in phone) < 10:
            return say(chat, "Напишите номер полностью, например +7 900 000-00-00")
        return finish(msg, chat, form, phone)
    say(chat, "Чтобы забронировать столик, нажмите /start")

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