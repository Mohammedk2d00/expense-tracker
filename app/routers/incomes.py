"""Income: list, summary, create, edit, delete."""

from contextlib import closing
from datetime import date
from typing import Annotated

from fastapi import APIRouter
from fastapi import Depends
from fastapi import HTTPException
from fastapi import Query
from fastapi import Response

import rates
from app.common import Limit, MAJOR, csv_download, plain_amount, minor_or_422, pick, sums
from app.db import get_conn
from app.models import IncomeIn, IncomeOut, Summary
from app.security import CurrentUser

router = APIRouter()


# ---------- income ----------

def income_filters(from_: Annotated[str, Query(alias="from")] = "", to: str = "", q: str = ""):
    return {"from": from_, "to": to, "q": q}


def income_where(user_id, filters, income_id=None):
    # same pattern as expense_where: always filtered by owner, user values only through ? placeholders
    where, params = ["user_id = ?"], [user_id]
    if income_id is not None:
        where.append("id = ?"); params.append(income_id)
    if filters.get("from"):
        where.append("received_on >= ?"); params.append(filters["from"])
    if filters.get("to"):
        where.append("received_on <= ?"); params.append(filters["to"])
    if filters.get("q"):
        where.append("title LIKE ?"); params.append(f"%{filters['q']}%")
    return " AND ".join(where), params


def query_incomes(conn, user_id, filters, income_id=None, limit=None):
    where, params = income_where(user_id, filters, income_id)
    sql = f"""SELECT id, title, received_on, currency, iqd_per_usd, is_salary AS salary,
                     {MAJOR.format(a="amount_minor", cur="currency")} AS amount
              FROM incomes WHERE {where} ORDER BY received_on DESC, id DESC"""
    if limit is not None:
        sql += " LIMIT ?"; params.append(limit)
    return [dict(r) for r in conn.execute(sql, params)]


def get_income_or_404(conn, user_id, income_id):
    rows = query_incomes(conn, user_id, {}, income_id)
    if not rows:
        raise HTTPException(status_code=404, detail="Income not found")
    return rows[0]


@router.get("/api/incomes", response_model=list[IncomeOut])
def api_list_incomes(user: CurrentUser, filters: Annotated[dict, Depends(income_filters)], limit: Limit = None):
    with closing(get_conn()) as conn:
        return query_incomes(conn, user["id"], filters, limit=limit)


@router.get("/api/incomes/export.csv")
def api_export_incomes(user: CurrentUser, filters: Annotated[dict, Depends(income_filters)]):
    with closing(get_conn()) as conn:
        rows = query_incomes(conn, user["id"], filters)
    return csv_download(f"income-{date.today().isoformat()}.csv", ["date", "title", "amount", "currency", "iqd_per_usd"],
                        [[r["received_on"], r["title"], plain_amount(r["amount"], r["currency"]), r["currency"],
                          r["iqd_per_usd"]] for r in rows])


@router.get("/api/incomes/summary", response_model=Summary)
def api_incomes_summary(user: CurrentUser, filters: Annotated[dict, Depends(income_filters)]):
    where, params = income_where(user["id"], filters)
    with closing(get_conn()) as conn:
        row = conn.execute(f"SELECT COUNT(*) AS n, {sums('i', 'i.amount_minor')} FROM incomes i WHERE {where}",
                           params).fetchone()
    return {"count": row["n"], "total": pick(row, user["main_currency"]), "currency": user["main_currency"]}


@router.get("/api/incomes/{income_id}", response_model=IncomeOut)
def api_get_income(user: CurrentUser, income_id: int):
    with closing(get_conn()) as conn:
        return get_income_or_404(conn, user["id"], income_id)


def insert_income(conn, user, title, amount_minor, received_on: date, currency, salary=False):
    """Saves one income with today's rate (no commit)."""
    return conn.execute("""INSERT INTO incomes (title, amount_minor, received_on, user_id, currency, iqd_per_usd, is_salary)
                           VALUES (?, ?, ?, ?, ?, ?, ?)""",
                        (title, amount_minor, received_on.isoformat(), user["id"], currency,
                         rates.effective_rate(conn, user), int(salary))).lastrowid


@router.post("/api/incomes", response_model=IncomeOut, status_code=201)
def api_create_income(user: CurrentUser, income: IncomeIn):
    with closing(get_conn()) as conn:
        currency = income.currency or user["main_currency"]
        income_id = insert_income(conn, user, income.title, minor_or_422(income.amount, currency), income.received_on, currency,
                                  income.salary)
        conn.commit()
        return get_income_or_404(conn, user["id"], income_id)


@router.put("/api/incomes/{income_id}", response_model=IncomeOut)
def api_update_income(user: CurrentUser, income_id: int, income: IncomeIn):
    with closing(get_conn()) as conn:
        existing = conn.execute("SELECT currency FROM incomes WHERE id = ? AND user_id = ?", (income_id, user["id"])).fetchone()
        if existing is None:
            raise HTTPException(status_code=404, detail="Income not found")
        currency = income.currency or existing["currency"]
        cursor = conn.execute("""UPDATE incomes SET title = ?, amount_minor = ?, received_on = ?, currency = ?, is_salary = ?
                                 WHERE id = ? AND user_id = ?""",
                              (income.title, minor_or_422(income.amount, currency), income.received_on.isoformat(),
                               currency, int(income.salary), income_id, user["id"]))
        conn.commit()
        if cursor.rowcount == 0:
            raise HTTPException(status_code=404, detail="Income not found")
        return get_income_or_404(conn, user["id"], income_id)


@router.delete("/api/incomes/{income_id}", status_code=204)
def api_delete_income(user: CurrentUser, income_id: int):
    with closing(get_conn()) as conn:
        cursor = conn.execute("DELETE FROM incomes WHERE id = ? AND user_id = ?", (income_id, user["id"]))
        conn.commit()
    if cursor.rowcount == 0:
        raise HTTPException(status_code=404, detail="Income not found")
    return Response(status_code=204)
