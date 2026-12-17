from config import KYIV_TZ, MAX_ACTIVE_GAMES
from datetime import datetime, timezone

from database.db import get_db


class ActiveGameLimitReached(Exception):
    def __init__(self, active_count, check_date):
        self.active_count = active_count
        self.check_date = check_date
        super().__init__(
            f"Active game limit reached on {check_date}: "
            f"{active_count}/{MAX_ACTIVE_GAMES}"
        )


def parse_game_date(value):
    if not value:
        return None

    value = str(value).strip()

    # Current format: date only.
    try:
        return datetime.strptime(
            value,
            "%d.%m.%Y",
        ).date()
    except ValueError:
        pass

    # Backward compatibility for older records with time.
    try:
        return datetime.strptime(
            value,
            "%d.%m.%Y %H:%M",
        ).date()
    except ValueError:
        pass

    # Backward compatibility for ISO datetime/date records.
    try:
        dt = datetime.fromisoformat(value)
        if isinstance(dt, datetime):
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=KYIV_TZ)
            return dt.astimezone(KYIV_TZ).date()
    except (TypeError, ValueError):
        pass

    try:
        return datetime.strptime(
            value,
            "%Y-%m-%d",
        ).date()
    except ValueError:
        return None


def _status_from_start(start_date, today):
    if start_date <= today:
        return "active"
    return "pending"


def _refresh_game_statuses_in_db(db, chat_id=None, now=None):
    today = (now or datetime.now(KYIV_TZ)).date()

    if chat_id is None:
        rows = db.execute(
            """
            SELECT id, start_at, status
            FROM games
            WHERE status IN ('pending', 'active')
            """
        ).fetchall()
    else:
        rows = db.execute(
            """
            SELECT id, start_at, status
            FROM games
            WHERE chat_id = ?
              AND status IN ('pending', 'active')
            """,
            (chat_id,),
        ).fetchall()

    for row in rows:
        try:
            start_date = parse_game_date(
                row["start_at"]
            )
        except (TypeError, ValueError):
            continue

        if not start_date:
            continue

        new_status = _status_from_start(
            start_date,
            today,
        )

        if new_status != row["status"]:
            db.execute(
                """
                UPDATE games
                SET status = ?
                WHERE id = ?
                  AND status IN ('active', 'pending')
                """,
                (new_status, row["id"]),
            )


def refresh_game_statuses(chat_id=None):
    """Synchronize time-derived statuses before critical checks.

    completed is terminal. Games with a start date in the past or
    on the current Kyiv calendar day are active. Future dates are
    pending. finish_at never auto-completes a game.
    """
    with get_db() as db:
        _refresh_game_statuses_in_db(
            db,
            chat_id=chat_id,
        )
        db.commit()


def _check_game_period_limit(rows, start, finish, today):
    """Reject the first day on which adding one game exceeds capacity.

    Check today and later only; historic occupancy cannot be changed.
    Start and finish are inclusive. Completed and cancelled are terminal.
    Every other status reserves its scheduled interval. An overdue
    unfinished game or one with an unknown/invalid finish retains a slot
    indefinitely. An unknown start is conservatively treated as already
    started. The sweep uses calendar-day boundaries, not a daily loop.
    """
    first = max(start, today)
    if finish < first:
        raise ValueError("Invalid game dates")

    first_day, last_day = first.toordinal(), finish.toordinal()
    events = {}
    for game in rows:
        if game["status"] in ("completed", "cancelled"):
            continue

        existing_start = parse_game_date(game["start_at"])
        existing_finish = parse_game_date(game["finish_at"])
        lower = max(first_day, existing_start.toordinal()) if existing_start else first_day

        indefinite = (
            existing_finish is None
            or (existing_start is not None and existing_finish < existing_start)
            or existing_finish < today
        )
        upper = last_day if indefinite else min(last_day, existing_finish.toordinal())
        if lower > upper:
            continue

        events[lower] = events.get(lower, 0) + 1
        events[upper + 1] = events.get(upper + 1, 0) - 1

    active_count = 0
    for day in sorted(events):
        if day > last_day:
            break
        active_count += events[day]
        if active_count >= MAX_ACTIVE_GAMES:
            raise ActiveGameLimitReached(active_count, datetime.fromordinal(day).date())


def add_game_with_limit(
    chat_id,
    name,
    rules,
    start_at,
    finish_at,
    author,
    author_user_id,
    prizes,
    hashtag,
):
    """Create a game only if capacity is available throughout its period."""
    created_at = datetime.now(timezone.utc).isoformat()
    now = datetime.now(KYIV_TZ)
    parsed_start = parse_game_date(start_at)
    parsed_finish = parse_game_date(finish_at)
    today = now.date()
    if not parsed_start or not parsed_finish or parsed_finish < max(parsed_start, today):
        raise ValueError("Invalid game dates")
    status = _status_from_start(parsed_start, today)

    with get_db() as db:
        # Serialize the refresh/count/insert sequence to avoid two
        # simultaneous forms both claiming the final active slot.
        db.execute("BEGIN IMMEDIATE")
        _refresh_game_statuses_in_db(
            db,
            chat_id=chat_id,
            now=now,
        )

        rows = db.execute(
            """
            SELECT start_at, finish_at, status
            FROM games
            WHERE chat_id = ?
              AND status NOT IN ('completed', 'cancelled')
            """,
            (chat_id,),
        ).fetchall()

        _check_game_period_limit(rows, parsed_start, parsed_finish, today)

        cursor = db.execute(
            """
            INSERT INTO games (
                chat_id,
                name,
                rules,
                start_at,
                finish_at,
                author,
                author_user_id,
                prizes,
                hashtag,
                status,
                created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                chat_id,
                name,
                rules,
                start_at,
                finish_at,
                author,
                author_user_id,
                prizes,
                hashtag,
                status,
                created_at,
            ),
        )
        db.commit()

    return cursor.lastrowid, status



def get_known_chat_ids():
    """Return chat IDs already known to the bot.

    This intentionally combines several persistent tables so private
    /cipagames can recover the source group even when no game exists yet.
    """
    with get_db() as db:
        rows = db.execute(
            """
            SELECT chat_id FROM games
            UNION
            SELECT chat_id FROM messages
            UNION
            SELECT chat_id FROM daily_report_usage
            UNION
            SELECT chat_id FROM daily_cipa_visuals
            UNION
            SELECT chat_id FROM cipa_portrait_visuals
            ORDER BY chat_id
            """
        ).fetchall()

    return [
        int(row["chat_id"])
        for row in rows
        if row["chat_id"] is not None
    ]


def get_active_games_count(chat_id):
    refresh_game_statuses(chat_id)
    with get_db() as db:
        row = db.execute(
            """
            SELECT COUNT(*) AS count
            FROM games
            WHERE chat_id = ?
              AND status = 'active'
            """,
            (chat_id,),
        ).fetchone()
    return int(row["count"] if row else 0)


def get_active_games(chat_id):
    refresh_game_statuses(chat_id)
    with get_db() as db:
        return db.execute(
            """
            SELECT *
            FROM games
            WHERE chat_id = ?
              AND status = 'active'
            ORDER BY start_at ASC, id ASC
            """,
            (chat_id,),
        ).fetchall()


def get_unfinished_games(chat_id):
    refresh_game_statuses(chat_id)
    with get_db() as db:
        return db.execute(
            """
            SELECT *
            FROM games
            WHERE chat_id = ?
              AND status IN ('active', 'pending')
            ORDER BY CASE status WHEN 'active' THEN 0 ELSE 1 END,
                     start_at ASC, id ASC
            """,
            (chat_id,),
        ).fetchall()


def mark_game_completed(chat_id, game_id):
    with get_db() as db:
        cursor = db.execute(
            """
            UPDATE games
            SET status = 'completed'
            WHERE chat_id = ?
              AND id = ?
              AND status = 'active'
            """,
            (chat_id, game_id),
        )
        return cursor.rowcount > 0


def update_game_dates(chat_id, game_id, start_at, finish_at, previous_start, previous_finish):
    """Validate and update dates atomically; return False for stale/closed games.

    Check capacity throughout the new period, excluding the edited game.
    A moved start date resets the scheduled reminder claim.
    """
    now = datetime.now(KYIV_TZ)
    today = now.date()
    start = parse_game_date(start_at)
    finish = parse_game_date(finish_at)
    if not start or not finish or finish < start or finish < today:
        raise ValueError("Invalid game dates")

    with get_db() as db:
        db.execute("BEGIN IMMEDIATE")
        _refresh_game_statuses_in_db(db, chat_id=chat_id, now=now)
        game = db.execute(
            """SELECT start_at, finish_at, status FROM games
               WHERE chat_id = ? AND id = ?""",
            (chat_id, game_id),
        ).fetchone()
        if (
            not game or game["status"] not in ("active", "pending")
            or game["start_at"] != previous_start or game["finish_at"] != previous_finish
        ):
            return False

        rows = db.execute(
            """SELECT start_at, finish_at, status FROM games
               WHERE chat_id = ? AND id != ? AND status NOT IN ('completed', 'cancelled')""",
            (chat_id, game_id),
        ).fetchall()
        _check_game_period_limit(rows, start, finish, today)

        # Preserve legacy strings for dates whose calendar day did not change.
        # Compare parsed dates so normalizing a date alone never re-arms a reminder.
        start_changed = start != parse_game_date(previous_start)
        finish_changed = finish != parse_game_date(previous_finish)
        if not start_changed and not finish_changed:
            return False
        cursor = db.execute(
            """UPDATE games
               SET start_at = ?, finish_at = ?, status = ?,
                   start_reminder_claimed_at =
                       CASE WHEN ? THEN NULL ELSE start_reminder_claimed_at END
               WHERE chat_id = ? AND id = ? AND status IN ('active', 'pending')""",
            (
                start.strftime("%d.%m.%Y") if start_changed else previous_start,
                finish.strftime("%d.%m.%Y") if finish_changed else previous_finish,
                _status_from_start(start, today), int(start_changed), chat_id, game_id,
            ),
        )
        return cursor.rowcount == 1


def cancel_pending_game(chat_id, game_id, previous_start, previous_finish):
    """Retain history but release a pending game's slot, never cancel an active game."""
    with get_db() as db:
        db.execute("BEGIN IMMEDIATE")
        _refresh_game_statuses_in_db(db, chat_id=chat_id)
        cursor = db.execute(
            """UPDATE games SET status = 'cancelled'
               WHERE chat_id = ? AND id = ? AND status = 'pending'
                 AND start_at = ? AND finish_at = ?""",
            (chat_id, game_id, previous_start, previous_finish),
        )
        return cursor.rowcount == 1


def update_game_name(chat_id, game_id, name, previous_name):
    """Rename an unfinished game only if its previous name still matches."""
    with get_db() as db:
        cursor = db.execute(
            """
            UPDATE games
            SET name = ?
            WHERE chat_id = ?
              AND id = ?
              AND status IN ('active', 'pending')
              AND name = ?
            """,
            (name, chat_id, game_id, previous_name),
        )
        return cursor.rowcount == 1


def update_game_rules(chat_id, game_id, rules, previous_rules):
    with get_db() as db:
        cursor = db.execute(
            """
            UPDATE games
            SET rules = ?
            WHERE chat_id = ?
              AND id = ?
              AND status IN ('active', 'pending')
              AND rules = ?
            """,
            (rules, chat_id, game_id, previous_rules),
        )
        db.commit()
        return cursor.rowcount > 0


def get_game_by_id(chat_id, game_id):
    refresh_game_statuses(chat_id)
    with get_db() as db:
        return db.execute(
            """
            SELECT *
            FROM games
            WHERE chat_id = ?
              AND id = ?
            """,
            (chat_id, game_id),
        ).fetchone()


def get_pending_start_reminders(start_date):
    """Find pending group games starting on the requested Kyiv date."""
    with get_db() as db:
        rows = db.execute(
            """
            SELECT id, chat_id, name, start_at, rules, hashtag, prizes
            FROM games
            WHERE status = 'pending'
              AND chat_id < 0
              AND start_reminder_claimed_at IS NULL
            ORDER BY chat_id, id
            """
        ).fetchall()

    return [
        row for row in rows
        if parse_game_date(row["start_at"]) == start_date
    ]


def claim_game_start_reminders(chat_id, games):
    """Atomically claim the group's reminders as one batch."""
    claimed = []
    claimed_at = datetime.now(timezone.utc).isoformat()
    with get_db() as db:
        db.execute("BEGIN IMMEDIATE")
        for game in games:
            cursor = db.execute(
                """
                UPDATE games
                SET start_reminder_claimed_at = ?
                WHERE chat_id = ?
                  AND id = ?
                  AND status = 'pending'
                  AND start_at = ?
                  AND start_reminder_claimed_at IS NULL
                """,
                (claimed_at, chat_id, game["id"], game["start_at"]),
            )
            if cursor.rowcount == 1:
                claimed.append(game)
    return claimed
