"""Monthly report and the multi-month trend for the dashboard."""

from contextlib import closing
from datetime import date
from typing import Annotated

from fastapi import APIRouter
from fastapi import Query

import rates
from app.common import MonthParam, pick, shift_month, sums
from app.db import get_conn
from app.models import MonthlyReport, Trend
from app.security import CurrentUser

router = APIRouter()


def monthly_report(month, user):
    if month is None:
        month = date.today().strftime("%Y-%m")
    next_month, prev_month = shift_month(month, 1), shift_month(month, -1)
    main, uid = user["main_currency"], user["id"]
    with closing(get_conn()) as conn:
        rate_now = rates.effective_rate(conn, user)
        # every category with spending this month or a budget; a date range (not LIKE '2026-11%') so the index is used
        rows = conn.execute(f"""
            SELECT c.id AS category_id, c.name, c.kind, COALESCE(s.n, 0) AS n, s.usd, s.iqd,
                   b.limit_minor, b.currency AS budget_currency
            FROM categories c
            LEFT JOIN (SELECT e.category_id, COUNT(*) AS n, {sums("e", "e.price_minor")} FROM expenses e
                       WHERE e.user_id = ? AND e.spent_on >= ? AND e.spent_on < ? GROUP BY e.category_id) s
                   ON s.category_id = c.id
            LEFT JOIN budgets b ON b.category_id = c.id
            WHERE c.user_id = ? AND (s.n IS NOT NULL OR b.limit_minor IS NOT NULL)""",
            (uid, f"{month}-01", f"{next_month}-01", uid)).fetchall()
        prev = conn.execute(f"""SELECT {sums("e", "e.price_minor")} FROM expenses e JOIN categories c ON c.id = e.category_id
                                WHERE e.user_id = ? AND c.kind = 'spending' AND e.spent_on >= ? AND e.spent_on < ?""",
                            (uid, f"{prev_month}-01", f"{month}-01")).fetchone()
        income = conn.execute(f"""SELECT {sums("i", "i.amount_minor")} FROM incomes i
                                  WHERE i.user_id = ? AND i.received_on >= ? AND i.received_on < ?""",
                              (uid, f"{month}-01", f"{next_month}-01")).fetchone()
    categories = sorted(({
        "category_id": r["category_id"], "name": r["name"], "kind": r["kind"], "n": r["n"],
        "total": pick(r, main),
        "monthly_limit": None if r["limit_minor"] is None else rates.round_money(rates.convert(
            rates.to_major(r["limit_minor"], r["budget_currency"]), r["budget_currency"], main, rate_now), main),
    } for r in rows), key=lambda c: (-c["total"], c["name"].lower()))
    spent = sum(c["total"] for c in categories if c["kind"] == "spending")
    put_aside = sum(c["total"] for c in categories if c["kind"] == "savings")
    income_total = pick(income, main)
    r = lambda x: rates.round_money(x, main)
    return {"month": month, "prev_month": prev_month, "next_month": next_month, "currency": main, "iqd_per_usd": rate_now,
            "total": r(spent), "prev_total": r(pick(prev, main)), "income": r(income_total), "put_aside": r(put_aside),
            "left": r(income_total - spent - put_aside), "categories": categories}


# income and spending for several months in two grouped queries (the chart used to make one report call per month)
@router.get("/api/reports/trend", response_model=Trend)
def api_trend(user: CurrentUser, month: MonthParam = None, months: Annotated[int, Query(ge=1, le=24)] = 6):
    month = month or date.today().strftime("%Y-%m")
    keys = [shift_month(month, n) for n in range(-(months - 1), 1)]
    span = (user["id"], f"{keys[0]}-01", f"{shift_month(month, 1)}-01")
    with closing(get_conn()) as conn:
        spent = {r["m"]: r for r in conn.execute(f"""
            SELECT substr(e.spent_on, 1, 7) AS m, {sums("e", "e.price_minor")}
            FROM expenses e JOIN categories c ON c.id = e.category_id
            WHERE e.user_id = ? AND c.kind = 'spending' AND e.spent_on >= ? AND e.spent_on < ? GROUP BY m""", span)}
        income = {r["m"]: r for r in conn.execute(f"""
            SELECT substr(i.received_on, 1, 7) AS m, {sums("i", "i.amount_minor")}
            FROM incomes i WHERE i.user_id = ? AND i.received_on >= ? AND i.received_on < ? GROUP BY m""", span)}
    cur = user["main_currency"]
    zero = {"usd": 0, "iqd": 0}
    return {"currency": cur, "points": [{"month": m, "income": pick(income.get(m, zero), cur),
                                         "spent": pick(spent.get(m, zero), cur)} for m in keys]}


@router.get("/api/reports/monthly", response_model=MonthlyReport)
def api_monthly_report(user: CurrentUser, month: MonthParam = None):
    return monthly_report(month, user)
