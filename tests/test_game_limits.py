"""Regression tests for full-period game capacity (no Telegram/OpenAI calls)."""

import importlib.util
import sqlite3
import sys
import types
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path
from unittest.mock import patch
from zoneinfo import ZoneInfo


# Load the production DB module without initializing external API clients.
config = types.ModuleType("config")
config.KYIV_TZ = ZoneInfo("Europe/Kyiv")
config.MAX_ACTIVE_GAMES = 5
db_module = types.ModuleType("database.db")
db_module.get_db = lambda: None
spec = importlib.util.spec_from_file_location(
    "game_db_under_test", Path(__file__).resolve().parents[1] / "database" / "game_db.py",
)
game_db = importlib.util.module_from_spec(spec)
with patch.dict(sys.modules, {"config": config, "database.db": db_module}):
    spec.loader.exec_module(game_db)


class PeriodLimitTests(unittest.TestCase):
    today = date(2026, 12, 17)

    def row(self, start, finish, status="pending"):
        return {"start_at": start, "finish_at": finish, "status": status}

    def check(self, rows, start, finish):
        game_db._check_game_period_limit(
            rows, date.fromisoformat(start), date.fromisoformat(finish), self.today,
        )

    def test_conflict_after_start(self):
        rows = [self.row("20.12.2026", "25.12.2026")] * 5
        with self.assertRaises(game_db.ActiveGameLimitReached) as raised:
            self.check(rows, "2026-12-18", "2026-12-30")
        self.assertEqual(raised.exception.check_date, date(2026, 12, 20))
        self.assertEqual(raised.exception.active_count, 5)

    def test_sequential_games_do_not_sum_across_period(self):
        rows = [self.row("18.12.2026", "20.12.2026")] * 4
        rows += [self.row("21.12.2026", "25.12.2026")] * 4
        self.check(rows, "2026-12-18", "2026-12-25")

    def test_finish_is_inclusive(self):
        rows = [self.row("18.12.2026", "20.12.2026")] * 5
        with self.assertRaises(game_db.ActiveGameLimitReached):
            self.check(rows, "2026-12-20", "2026-12-20")
        self.check(rows, "2026-12-21", "2026-12-21")

    def test_terminal_statuses_ignored(self):
        rows = [self.row("18.12.2026", "25.12.2026", "completed")] * 5
        rows += [self.row("18.12.2026", "25.12.2026", "cancelled")] * 5
        self.check(rows, "2026-12-18", "2026-12-25")

    def test_other_nonterminal_statuses_count(self):
        rows = [self.row("18.12.2026", "25.12.2026", "other")] * 5
        with self.assertRaises(game_db.ActiveGameLimitReached):
            self.check(rows, "2026-12-18", "2026-12-25")

    def test_overdue_and_unknown_finish_keep_slots(self):
        rows = [self.row("01.12.2026", "10.12.2026", "active")] * 3
        rows += [self.row("01.12.2026", None, "active")] * 2
        with self.assertRaises(game_db.ActiveGameLimitReached):
            self.check(rows, "2027-01-01", "2027-01-05")

    def test_unknown_start_is_conservative(self):
        rows = [self.row(None, "25.12.2026")] * 5
        with self.assertRaises(game_db.ActiveGameLimitReached):
            self.check(rows, "2026-12-18", "2026-12-25")

    def test_past_start_checks_from_today(self):
        rows = [self.row("01.12.2026", "31.12.2026", "active")] * 5
        with self.assertRaises(game_db.ActiveGameLimitReached) as raised:
            self.check(rows, "2026-12-01", "2026-12-31")
        self.assertEqual(raised.exception.check_date, self.today)


class DatabaseLimitTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.db.row_factory = sqlite3.Row
        self.db.execute("""
            CREATE TABLE games (
                id INTEGER PRIMARY KEY, chat_id INTEGER, name TEXT, rules TEXT,
                start_at TEXT, finish_at TEXT, author TEXT, author_user_id INTEGER,
                prizes TEXT, hashtag TEXT, status TEXT, created_at TEXT,
                start_reminder_claimed_at TEXT
            )
        """)
        self.patch = patch.object(game_db, "get_db", return_value=self.db)
        self.patch.start()
        self.addCleanup(self.patch.stop)
        self.addCleanup(self.db.close)
        today = datetime.now(config.KYIV_TZ).date()
        self.start = (today + timedelta(days=2)).strftime("%d.%m.%Y")
        self.later = (today + timedelta(days=4)).strftime("%d.%m.%Y")
        self.end = (today + timedelta(days=8)).strftime("%d.%m.%Y")

    def add(self, start, finish, chat_id=-100):
        return game_db.add_game_with_limit(
            chat_id, "Game", "Rules", start, finish, "Author", 1, "None", "#game",
        )[0]

    def test_insert_conflict_rolls_back_and_is_chat_scoped(self):
        for _ in range(5):
            self.add(self.later, self.end)
        with self.assertRaises(game_db.ActiveGameLimitReached):
            self.add(self.start, self.end)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM games").fetchone()[0], 5)
        self.add(self.start, self.end, chat_id=-200)

    def test_update_excludes_self_and_rolls_back_conflicting_extension(self):
        game_id = self.add(self.start, self.later)
        for _ in range(4):
            self.add(self.start, self.later)
        # Moving the finish earlier at full capacity must not count itself.
        self.assertTrue(game_db.update_game_dates(
            -100, game_id, self.start, self.start, self.start, self.later,
        ))
        self.add(self.later, self.end)
        with self.assertRaises(game_db.ActiveGameLimitReached):
            game_db.update_game_dates(
                -100, game_id, self.start, self.end, self.start, self.start,
            )
        row = self.db.execute("SELECT finish_at FROM games WHERE id = ?", (game_id,)).fetchone()
        self.assertEqual(row["finish_at"], self.start)


if __name__ == "__main__":
    unittest.main()
