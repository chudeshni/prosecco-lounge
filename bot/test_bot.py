import os, tempfile, unittest
from datetime import datetime, timedelta
import bot

def day(weekday):
    d = datetime.now(bot.MSK).date() + timedelta(days=1)
    while d.weekday() != weekday:
        d += timedelta(days=1)
    return d.isoformat()

def booking(date, hour, vip=False, number=1, chat=5):
    return {"id": number, "date": date, "hour": hour, "vip": vip, "chat": chat,
            "guests": "2", "name": "A", "phone": "", "ok": False}

class BotTest(unittest.TestCase):
    def setUp(self):
        self.sent = []
        bot.api = lambda method, **data: self.sent.append(data)
        bot.FILE = os.path.join(tempfile.mkdtemp(), "bookings.json")
        bot.bookings.clear()

    def test_hours_depend_on_weekday(self):
        self.assertEqual(bot.free_hours(day(0), False), list(range(14, 26)))
        self.assertEqual(bot.free_hours(day(4), False), list(range(14, 29)))

    def test_full_slot_is_hidden(self):
        date = day(0)
        bot.bookings.extend(booking(date, 18, number=i) for i in range(6))
        free = bot.free_hours(date, False)
        self.assertTrue({17, 18, 19}.isdisjoint(free))
        self.assertIn(20, free)
        self.assertIn(18, bot.free_hours(date, True))

    def test_only_owner_can_cancel(self):
        bot.bookings.append(booking(day(0), 18))
        bot.manage(99, "myyes", 1)
        bot.manage(99, "noyes", 1)
        self.assertEqual(len(bot.bookings), 1)
        bot.manage(5, "myyes", 1)
        self.assertEqual(bot.bookings, [])

    def test_admin_confirms(self):
        bot.bookings.append(booking(day(0), 18))
        bot.manage(int(bot.ADMIN_IDS[0]), "ok", 1)
        self.assertTrue(bot.bookings[0]["ok"])
        self.assertTrue(any(m["chat_id"] == 5 for m in self.sent))

    def test_manual_booking_through_buttons(self):
        admin = int(bot.ADMIN_IDS[0])
        msg = lambda t: bot.handle({"chat": {"id": admin, "type": "private"}, "text": t})
        tap = lambda d: bot.click({"id": "1", "data": d, "message": {"chat": {"id": admin}}})
        msg("➕ Занять стол"); tap("d:" + day(0)); tap("g:8"); tap("t:18"); msg("Звонок")
        self.assertEqual(bot.free_hours(day(0), True).count(18), 0)
        self.assertTrue(bot.bookings[0]["ok"])

if __name__ == "__main__":
    unittest.main()
