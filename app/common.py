"""Helpers shared by several routers: month maths, money in minor units, ownership checks, CSV downloads."""

import csv
import io

from typing import Annotated

from fastapi import HTTPException
from fastapi import Response
from fastapi import Query

import rates


MONTH = r"^\d{4}-(0[1-9]|1[0-2])$"  # YYYY-MM
MonthParam = Annotated[str | None, Query(pattern=MONTH)]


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
    """Returns its kind ('spending' or 'savings')."""
    row = conn.execute("SELECT kind FROM categories WHERE id = ? AND user_id = ?", (category_id, user_id)).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Category not found")
    return row["kind"]


def own_savings_category_or_422(conn, user_id, category_id, detail="A goal needs a savings category"):
    if own_category_or_404(conn, user_id, category_id) != "savings":
        raise HTTPException(status_code=422, detail=detail)


# newest first; limit = how many to show (the page asks for 50, then "Load more" asks for 100, ...)
Limit = Annotated[int | None, Query(ge=1, le=1000)]


def load_user(conn, user_id):
    return conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()


def csv_download(filename: str, header: list[str], rows: list[list]) -> Response:
    """A CSV file download. Starts with a UTF-8 marker so Excel shows Arabic correctly. A cell that starts with
    = + - @ (or a tab/CR) gets a leading ' so a spreadsheet treats it as text, never as a formula (CSV injection)."""
    def safe(value):
        text = "" if value is None else str(value)
        return "'" + text if text[:1] in ("=", "+", "-", "@", "\t", "\r") else text

    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(header)
    writer.writerows([[safe(v) for v in row] for row in rows])
    return Response("\ufeff" + out.getvalue(), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{filename}"'})


def plain_amount(amount: float, currency: str) -> str:
    """12.5 USD -> "12.50", 25000 IQD -> "25000" (no thousands separators: spreadsheets read it as a number)."""
    return f"{amount:.2f}" if currency == "USD" else f"{amount:.0f}"
