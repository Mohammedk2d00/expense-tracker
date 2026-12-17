"""Repeating entries (rent, salary, internet): set up once; each month's entry shows as due until it is added or skipped."""

import calendar
from contextlib import closing
from datetime import date
import time

from fastapi import APIRouter
from fastapi import HTTPException
from fastapi import Response

from app.common import MAJOR, minor_or_422, own_category_or_404, shift_month
from app.db import get_conn
from app.models import RecurringAddIn, RecurringIn, RecurringOut, RecurringSkipIn
from app.routers.expenses import insert_expense
from app.routers.incomes import insert_income
from app.security import CurrentUser

router = APIRouter()

RECURRING_SQL = f"""SELECT r.id, r.kind, r.title, r.amount_minor, {MAJOR.format(a="r.amount_minor", cur="r.currency")} AS amount,
                           r.currency, r.category_id, c.name AS category, r.day, r.next_month, r.is_salary
                    FROM recurring r LEFT JOIN categories c ON c.id = r.category_id WHERE r.user_id = ?"""


def due_date(month: str, day: int) -> date:
    """The day in that month, or its last day when the month is shorter (day 31 in February -> the 28th or 29th)."""
    year, m = int(month[:4]), int(month[5:])
    return date(year, m, min(day, calendar.monthrange(year, m)[1]))


def recurring_out(row):
    return {**{k: row[k] for k in ("id", "kind", "title", "amount", "currency", "category_id", "category", "day", "next_month")},
            "next_due": due_date(row["next_month"], row["day"]), "salary": bool(row["is_salary"])}


def get_recurring_or_404(conn, user_id, recurring_id):
    row = conn.execute(RECURRING_SQL + " AND r.id = ?", (user_id, recurring_id)).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Repeating item not found")
    return row


def checked_values(conn, user, item: RecurringIn):
    """The values to store: expenses need one of the person's own categories, income has none."""
    if item.kind == "expense":
        if item.category_id is None:
            raise HTTPException(status_code=422, detail="Choose a category")
        own_category_or_404(conn, user["id"], item.category_id)
    currency = item.currency or user["main_currency"]
    return (item.kind, item.title.strip(), minor_or_422(item.amount, currency), currency,
            item.category_id if item.kind == "expense" else None, item.day, item.next_month,
            int(item.salary and item.kind == "income"))


@router.get("/api/recurring", response_model=list[RecurringOut])
def api_list_recurring(user: CurrentUser):
    with closing(get_conn()) as conn:
        rows = conn.execute(RECURRING_SQL, (user["id"],)).fetchall()
    return sorted((recurring_out(r) for r in rows), key=lambda r: (r["next_due"], r["title"].lower()))


@router.post("/api/recurring", response_model=RecurringOut, status_code=201)
def api_create_recurring(user: CurrentUser, item: RecurringIn):
    with closing(get_conn()) as conn:
        recurring_id = conn.execute("""INSERT INTO recurring (kind, title, amount_minor, currency, category_id, day, next_month,
                                                              is_salary, user_id, created_at)
                                       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                                    (*checked_values(conn, user, item), user["id"], int(time.time()))).lastrowid
        conn.commit()
        return recurring_out(get_recurring_or_404(conn, user["id"], recurring_id))


@router.put("/api/recurring/{recurring_id}", response_model=RecurringOut)
def api_update_recurring(user: CurrentUser, recurring_id: int, item: RecurringIn):
    with closing(get_conn()) as conn:
        get_recurring_or_404(conn, user["id"], recurring_id)
        conn.execute("""UPDATE recurring SET kind = ?, title = ?, amount_minor = ?, currency = ?, category_id = ?, day = ?,
                        next_month = ?, is_salary = ? WHERE id = ? AND user_id = ?""",
                     (*checked_values(conn, user, item), recurring_id, user["id"]))
        conn.commit()
        return recurring_out(get_recurring_or_404(conn, user["id"], recurring_id))


@router.delete("/api/recurring/{recurring_id}", status_code=204)
def api_delete_recurring(user: CurrentUser, recurring_id: int):
    with closing(get_conn()) as conn:
        cursor = conn.execute("DELETE FROM recurring WHERE id = ? AND user_id = ?", (recurring_id, user["id"]))
        conn.commit()
    if cursor.rowcount == 0:
        raise HTTPException(status_code=404, detail="Repeating item not found")
    return Response(status_code=204)


def move_past(conn, user_id, recurring_id, month):
    """Marks "month" as done by moving next_month on, only if it is still the month due. Runs before the entry is
    saved, in the same transaction: a double tap or a stale page finds the month already done and gets 409."""
    moved = conn.execute("UPDATE recurring SET next_month = ? WHERE id = ? AND user_id = ? AND next_month = ?",
                         (shift_month(month, 1), recurring_id, user_id, month)).rowcount
    if not moved:
        raise HTTPException(status_code=409, detail="That month was already added or skipped")


@router.post("/api/recurring/{recurring_id}/add", response_model=RecurringOut)
def api_add_recurring(user: CurrentUser, recurring_id: int, body: RecurringAddIn):
    with closing(get_conn()) as conn:
        row = get_recurring_or_404(conn, user["id"], recurring_id)
        move_past(conn, user["id"], recurring_id, body.month)
        amount = minor_or_422(body.amount, row["currency"]) if body.amount is not None else row["amount_minor"]
        on = body.date or due_date(body.month, row["day"])
        if row["kind"] == "expense":
            insert_expense(conn, user, row["title"], amount, row["category_id"], on, row["currency"])
        else:
            insert_income(conn, user, row["title"], amount, on, row["currency"], bool(row["is_salary"]))
        conn.commit()
        return recurring_out(get_recurring_or_404(conn, user["id"], recurring_id))


@router.post("/api/recurring/{recurring_id}/skip", response_model=RecurringOut)
def api_skip_recurring(user: CurrentUser, recurring_id: int, body: RecurringSkipIn):
    with closing(get_conn()) as conn:
        get_recurring_or_404(conn, user["id"], recurring_id)
        move_past(conn, user["id"], recurring_id, body.month)
        conn.commit()
        return recurring_out(get_recurring_or_404(conn, user["id"], recurring_id))
