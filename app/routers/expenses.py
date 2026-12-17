"""Expenses: list (with filters and paging), summary, create, edit, delete."""

from contextlib import closing
from datetime import date
from typing import Annotated

from fastapi import APIRouter
from fastapi import Depends
from fastapi import HTTPException
from fastapi import Query
from fastapi import Response

import rates
from app.common import (Limit, MAJOR, csv_download, plain_amount, minor_or_422, own_category_or_404,
                        own_savings_category_or_422, pick, sums)
from app.db import get_conn
from app.models import ExpenseIn, ExpenseOut, Summary
from app.security import CurrentUser

router = APIRouter()


# Optional filters from the URL, e.g. /expenses?category=1&from=2026-11-01&to=2026-11-30&q=pizza
# Empty values (a blank field in the filter form) mean "no filter". "from" is a Python keyword, hence the alias.
# Used by GET /api/expenses through Depends.
def expense_filters(category: str = "", from_: Annotated[str, Query(alias="from")] = "", to: str = "", q: str = ""):
    return {"category": category, "from": from_, "to": to, "q": q}


def expense_where(user_id, filters, expense_id=None):
    # each condition is our own fixed text; user values only go in through ? placeholders.
    # The first condition is always the owner: nobody ever sees another person's rows.
    where, params = ["e.user_id = ?"], [user_id]
    if expense_id is not None:
        where.append("e.id = ?"); params.append(expense_id)
    if filters.get("category"):
        where.append("e.category_id = ?"); params.append(filters["category"])
    if filters.get("from"):
        where.append("e.spent_on >= ?"); params.append(filters["from"])  # YYYY-MM-DD text sorts like a date
    if filters.get("to"):
        where.append("e.spent_on <= ?"); params.append(filters["to"])
    if filters.get("q"):
        where.append("e.title LIKE ?"); params.append(f"%{filters['q']}%")  # LIKE ignores upper/lower case
    return " AND ".join(where), params


def query_expenses(conn, user_id, filters, expense_id=None, limit=None):
    where, params = expense_where(user_id, filters, expense_id)
    sql = f"""SELECT e.id, e.title, e.category_id, e.spent_on, e.currency, e.iqd_per_usd, e.paid_from,
                     {MAJOR.format(a="e.price_minor", cur="e.currency")} AS price, c.name AS category,
                     pf.name AS paid_from_name
              FROM expenses e JOIN categories c ON c.id = e.category_id LEFT JOIN categories pf ON pf.id = e.paid_from
              WHERE {where} ORDER BY e.spent_on DESC, e.id DESC"""
    if limit is not None:
        sql += " LIMIT ?"; params.append(limit)
    return [dict(r) for r in conn.execute(sql, params)]


# ---------- JSON API: everything the React app (frontend/) uses; listed at /docs ----------

def get_expense_or_404(conn, user_id, expense_id):
    rows = query_expenses(conn, user_id, {}, expense_id)
    if not rows:
        raise HTTPException(status_code=404, detail="Expense not found")
    return rows[0]


@router.get("/api/expenses", response_model=list[ExpenseOut])
def api_list_expenses(user: CurrentUser, filters: Annotated[dict, Depends(expense_filters)], limit: Limit = None):
    with closing(get_conn()) as conn:
        return query_expenses(conn, user["id"], filters, limit=limit)


# count and total of everything matching the filters (not just the rows on screen)
# every expense matching the filters as a spreadsheet file (newest first)
@router.get("/api/expenses/export.csv")
def api_export_expenses(user: CurrentUser, filters: Annotated[dict, Depends(expense_filters)]):
    with closing(get_conn()) as conn:
        rows = query_expenses(conn, user["id"], filters)
    return csv_download(f"expenses-{date.today().isoformat()}.csv", ["date", "title", "category", "amount", "currency", "iqd_per_usd"],
                        [[r["spent_on"], r["title"], r["category"], plain_amount(r["price"], r["currency"]), r["currency"],
                          r["iqd_per_usd"]] for r in rows])


@router.get("/api/expenses/summary", response_model=Summary)
def api_expenses_summary(user: CurrentUser, filters: Annotated[dict, Depends(expense_filters)]):
    where, params = expense_where(user["id"], filters)
    with closing(get_conn()) as conn:
        row = conn.execute(f"SELECT COUNT(*) AS n, {sums('e', 'e.price_minor')} FROM expenses e WHERE {where}", params).fetchone()
    return {"count": row["n"], "total": pick(row, user["main_currency"]), "currency": user["main_currency"]}


@router.get("/api/expenses/{expense_id}", response_model=ExpenseOut)
def api_get_expense(user: CurrentUser, expense_id: int):
    with closing(get_conn()) as conn:
        return get_expense_or_404(conn, user["id"], expense_id)


def insert_expense(conn, user, title, price_minor, category_id, spent_on: date, currency, paid_from=None):
    """Saves one expense with today's rate (no commit). The categories must already be checked (check_categories)."""
    return conn.execute("""INSERT INTO expenses (title, price_minor, category_id, spent_on, user_id, currency, iqd_per_usd,
                           paid_from) VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                        (title, price_minor, category_id, spent_on.isoformat(), user["id"], currency,
                         rates.effective_rate(conn, user), paid_from)).lastrowid


def check_categories(conn, user_id, expense: ExpenseIn):
    """The category is the person's own; "paid from" (optional) is one of their savings categories, and only a
    spending category can be paid from savings (savings to savings would just move money around)."""
    kind = own_category_or_404(conn, user_id, expense.category_id)
    if expense.paid_from is not None:
        own_savings_category_or_422(conn, user_id, expense.paid_from, "Paid from must be a savings category")
        if kind != "spending":
            raise HTTPException(status_code=422, detail="Only spending can be paid from savings")


@router.post("/api/expenses", response_model=ExpenseOut, status_code=201)
def api_create_expense(user: CurrentUser, expense: ExpenseIn):
    with closing(get_conn()) as conn:
        check_categories(conn, user["id"], expense)
        currency = expense.currency or user["main_currency"]
        expense_id = insert_expense(conn, user, expense.title, minor_or_422(expense.price, currency), expense.category_id,
                                    expense.spent_on, currency, expense.paid_from)
        conn.commit()
        return get_expense_or_404(conn, user["id"], expense_id)


@router.put("/api/expenses/{expense_id}", response_model=ExpenseOut)
def api_update_expense(user: CurrentUser, expense_id: int, expense: ExpenseIn):
    with closing(get_conn()) as conn:
        check_categories(conn, user["id"], expense)
        existing = conn.execute("SELECT currency FROM expenses WHERE id = ? AND user_id = ?", (expense_id, user["id"])).fetchone()
        if existing is None:
            raise HTTPException(status_code=404, detail="Expense not found")
        currency = expense.currency or existing["currency"]
        # the stored rate stays the one from the day the entry was first saved
        cursor = conn.execute("""UPDATE expenses SET title = ?, price_minor = ?, category_id = ?, spent_on = ?,
                                 currency = ?, paid_from = ? WHERE id = ? AND user_id = ?""",
                              (expense.title, minor_or_422(expense.price, currency), expense.category_id,
                               expense.spent_on.isoformat(), currency, expense.paid_from, expense_id, user["id"]))
        conn.commit()
        if cursor.rowcount == 0:
            raise HTTPException(status_code=404, detail="Expense not found")
        return get_expense_or_404(conn, user["id"], expense_id)


@router.delete("/api/expenses/{expense_id}", status_code=204)
def api_delete_expense(user: CurrentUser, expense_id: int):
    with closing(get_conn()) as conn:
        cursor = conn.execute("DELETE FROM expenses WHERE id = ? AND user_id = ?", (expense_id, user["id"]))
        conn.commit()
    if cursor.rowcount == 0:
        raise HTTPException(status_code=404, detail="Expense not found")
    return Response(status_code=204)
