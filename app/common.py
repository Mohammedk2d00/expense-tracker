"""Helpers shared by several routers: month maths, money in minor units, ownership checks."""

from typing import Annotated

from fastapi import HTTPException
from fastapi import Query

import rates


MonthParam = Annotated[str | None, Query(pattern=r"^\d{4}-(0[1-9]|1[0-2])$")]


def shift_month(month, n):
    """shift_month("2026-01", -1) == "2025-12"."""
    y, m = divmod(int(month[:4]) * 12 + int(month[5:]) - 1 + n, 12)
    return f"{y}-{m + 1:02d}"


# Sums in cents (usd) and in dinars (iqd): same-currency rows add up exactly as integers, rows in the other currency
# are converted with the rate stored on that row. {a} is a minor-units column. Fixed SQL, no user input.
AS_USD = "SUM(CASE WHEN {t}.currency = 'USD' THEN {a} ELSE {a} * 100.0 / {t}.iqd_per_usd END)"
AS_IQD = "SUM(CASE WHEN {t}.currency = 'IQD' THEN {a} ELSE {a} / 100.0 * {t}.iqd_per_usd END)"
# a minor-units column shown as a normal amount (12.5 dollars, 25000 dinars)
MAJOR = "({a} * 1.0 / CASE {cur} WHEN 'USD' THEN 100 ELSE 1 END)"


def minor_or_422(amount, currency):
    try:
        return rates.to_minor(amount, currency)
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))


def sums(t, a):
    return f"{AS_USD.format(t=t, a=a)} AS usd, {AS_IQD.format(t=t, a=a)} AS iqd"


def pick(row, currency):
    """The usd (cents) or iqd column as a normal amount in that currency, rounded (0 when there were no rows)."""
    minor = (row["usd"] if currency == "USD" else row["iqd"]) or 0
    return rates.round_money(rates.to_major(minor, currency), currency)


# a category id from the request must be one of this person's own categories
def own_category_or_404(conn, user_id, category_id):
    if conn.execute("SELECT 1 FROM categories WHERE id = ? AND user_id = ?", (category_id, user_id)).fetchone() is None:
        raise HTTPException(status_code=404, detail="Category not found")


# newest first; limit = how many to show (the page asks for 50, then "Load more" asks for 100, ...)
Limit = Annotated[int | None, Query(ge=1, le=1000)]


def load_user(conn, user_id):
    return conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
