"""Live USD -> IQD exchange rate.

The free sources publish the official rate once a day, so we ask at most once an hour and keep the answer in the
database (one row). If every source is down we keep using the last rate we got; if we never got one, a fallback.
"""
import sqlite3
import threading
import time
from decimal import Decimal
from email.utils import parsedate_to_datetime

import httpx

REFRESH_SECONDS = 3600          # ask the sources at most once an hour
RETRY_SECONDS = 300             # if they are all down, try again in 5 minutes, not on every request
FALLBACK_RATE = 1500.0          # only used if no source has ever answered
FALLBACK_SOURCE = "fallback (no source reachable yet)"
SANE = (500, 5000)              # IQD per USD; anything outside this is a broken answer, not a rate

SOURCES = [
    ("Central Bank of Iraq", "https://api.frankfurter.dev/v2/rate/USD/IQD?providers=CBI",
     lambda d: (d["rate"], d["date"])),
    ("ExchangeRate-API", "https://open.er-api.com/v6/latest/USD",
     lambda d: (d["rates"]["IQD"], parsedate_to_datetime(d["time_last_update_utc"]).date().isoformat())),
]


def fetch_live():
    """(rate, source name, date of the rate) from the first source that answers sensibly, or None."""
    for name, url, parse in SOURCES:
        try:
            response = httpx.get(url, timeout=5)
            response.raise_for_status()
            rate, as_of = parse(response.json())
            rate = float(rate)
            if SANE[0] < rate < SANE[1]:
                return rate, name, str(as_of)
        except Exception:  # any network, format or parsing problem: try the next source
            continue
    return None


def refresh(conn) -> dict | None:
    """Ask the sources now and save the answer. If they are all down, keep the old rate (or save the fallback when
    there is none yet, so requests stop waiting for the sources) and retry in 5 minutes."""
    now = int(time.time())
    fresh = fetch_live()
    if fresh:
        conn.execute("""INSERT INTO exchange_rate (id, iqd_per_usd, source, as_of, fetched_at) VALUES (1, ?, ?, ?, ?)
                        ON CONFLICT(id) DO UPDATE SET iqd_per_usd = excluded.iqd_per_usd, source = excluded.source,
                        as_of = excluded.as_of, fetched_at = excluded.fetched_at""", (*fresh, now))
        conn.commit()
        return {"rate": fresh[0], "source": fresh[1], "as_of": fresh[2]}
    conn.execute("""INSERT INTO exchange_rate (id, iqd_per_usd, source, as_of, fetched_at) VALUES (1, ?, ?, '', ?)
                    ON CONFLICT(id) DO UPDATE SET fetched_at = excluded.fetched_at""",
                 (FALLBACK_RATE, FALLBACK_SOURCE, now - REFRESH_SECONDS + RETRY_SECONDS))
    conn.commit()
    return None


_refresh_lock = threading.Lock()
_refresher: threading.Thread | None = None  # the running background refresh, if any (tests wait on it)


def _refresh_in_background(db_file: str) -> None:
    """Refresh on a separate thread with its own connection, so no request waits for the rate sources."""
    global _refresher
    if not _refresh_lock.acquire(blocking=False):
        return  # one refresh at a time

    def run():
        try:
            conn = sqlite3.connect(db_file)
            conn.row_factory = sqlite3.Row
            try:
                row = conn.execute("SELECT fetched_at FROM exchange_rate WHERE id = 1").fetchone()
                if row is None or int(time.time()) - row["fetched_at"] >= REFRESH_SECONDS:  # nobody beat us to it
                    refresh(conn)
            finally:
                conn.close()
        finally:
            _refresh_lock.release()

    _refresher = threading.Thread(target=run, name="rate-refresh", daemon=True)
    _refresher.start()


def live_rate(conn) -> dict:
    """{"rate", "source", "as_of"}: always the saved rate, straight away. When it is more than an hour old, a
    background refresh starts; only the very first time (nothing saved yet) does the request wait for the sources."""
    row = conn.execute("SELECT iqd_per_usd, source, as_of, fetched_at FROM exchange_rate WHERE id = 1").fetchone()
    if row is None:
        fresh = refresh(conn)
        return fresh or {"rate": FALLBACK_RATE, "source": FALLBACK_SOURCE, "as_of": ""}
    if int(time.time()) - row["fetched_at"] >= REFRESH_SECONDS:
        db_file = conn.execute("PRAGMA database_list").fetchone()[2]
        if db_file:
            _refresh_in_background(db_file)
        else:  # in-memory database: no second connection possible
            fresh = refresh(conn)
            if fresh:
                return fresh
    return {"rate": row["iqd_per_usd"], "source": row["source"], "as_of": row["as_of"]}


def effective_rate(conn, user) -> float:
    """The rate this person's numbers use: their own rate if they set one, otherwise the live one."""
    return user["rate_override"] or live_rate(conn)["rate"]


def convert(amount: float, from_currency: str, to_currency: str, iqd_per_usd: float) -> float:
    if from_currency == to_currency:
        return amount
    return amount / iqd_per_usd if to_currency == "USD" else amount * iqd_per_usd


# Money is stored in whole "minor units" so sums are exact: cents for dollars, whole dinars for IQD
# (fils aren't used in practice). Floats only appear when converting between currencies, rounded once at the end.
MINOR_PER_MAJOR = {"USD": 100, "IQD": 1}


def to_minor(amount: Decimal, currency: str) -> int:
    """Decimal("12.50"), "USD" -> 1250. Refuses amounts finer than the currency allows (12.345 USD, 1500.5 IQD)."""
    scaled = amount * MINOR_PER_MAJOR[currency]
    if scaled != scaled.to_integral_value():
        places = len(str(MINOR_PER_MAJOR[currency])) - 1
        raise ValueError(f"{currency} amounts can have at most {places} decimal places")
    return int(scaled)


def to_major(minor: float, currency: str) -> float:
    return minor / MINOR_PER_MAJOR[currency]


def round_money(amount: float, currency: str) -> float:
    return round(amount) if currency == "IQD" else round(amount, 2)  # dinars are used without fractions
