"""Monthly report and the multi-month trend for the dashboard."""

import calendar
from contextlib import closing
from datetime import date
from typing import Annotated

from fastapi import APIRouter
from fastapi import Query

import rates
from app.common import MonthParam, pick, shift_month, sums
from app.routers.budgets import rollover_carries
from app.db import get_conn
from app.models import Alerts, MonthlyReport, Trend
from app.security import CurrentUser

router = APIRouter()

today = date.today  # tests pin the date here


def monthly_report(month, user):
    if month is None:
        month = date.today().strftime("%Y-%m")
    next_month, prev_month = shift_month(month, 1), shift_month(month, -1)
    main, uid = user["main_currency"], user["id"]
    with closing(get_conn()) as conn:
        rate_now = rates.effective_rate(conn, user)
        # every category with spending this month or a budget; a date range (not LIKE '2026-11%') so the index is used
        # w = paid from savings this month: taken back out of that savings category
        rows = conn.execute(f"""
            SELECT c.id AS category_id, c.name, c.kind, COALESCE(s.n, 0) AS n, s.usd, s.iqd, w.usd AS out_usd, w.iqd AS out_iqd,
                   b.limit_minor, b.currency AS budget_currency
            FROM categories c
            LEFT JOIN (SELECT e.category_id, COUNT(*) AS n, {sums("e", "e.price_minor")} FROM expenses e
                       WHERE e.user_id = ? AND e.spent_on >= ? AND e.spent_on < ? GROUP BY e.category_id) s
                   ON s.category_id = c.id
            LEFT JOIN (SELECT e.paid_from, {sums("e", "e.price_minor")} FROM expenses e
                       WHERE e.user_id = ? AND e.paid_from IS NOT NULL AND e.spent_on >= ? AND e.spent_on < ?
                       GROUP BY e.paid_from) w ON w.paid_from = c.id
            LEFT JOIN budgets b ON b.category_id = c.id
            WHERE c.user_id = ? AND (s.n IS NOT NULL OR w.paid_from IS NOT NULL OR b.limit_minor IS NOT NULL)""",
            (uid, f"{month}-01", f"{next_month}-01", uid, f"{month}-01", f"{next_month}-01", uid)).fetchall()
        prev = conn.execute(f"""SELECT {sums("e", "e.price_minor")} FROM expenses e JOIN categories c ON c.id = e.category_id
                                WHERE e.user_id = ? AND c.kind = 'spending' AND e.spent_on >= ? AND e.spent_on < ?""",
                            (uid, f"{prev_month}-01", f"{month}-01")).fetchone()
        carries = rollover_carries(conn, uid, month)
        income = conn.execute(f"""SELECT {sums("i", "i.amount_minor")} FROM incomes i
                                  WHERE i.user_id = ? AND i.received_on >= ? AND i.received_on < ?""",
                              (uid, f"{month}-01", f"{next_month}-01")).fetchone()
        # everything left over from earlier months (income - every expense, spending and savings) carries into this one
        income_before = conn.execute(f"SELECT {sums('i', 'i.amount_minor')} FROM incomes i WHERE i.user_id = ? AND i.received_on < ?",
                                     (uid, f"{month}-01")).fetchone()
        # paid from savings: that money already left when it was put aside, so it doesn't go out twice
        out_before = conn.execute(f"""SELECT {sums('e', 'e.price_minor')} FROM expenses e
                                      WHERE e.user_id = ? AND e.spent_on < ? AND e.paid_from IS NULL""",
                                  (uid, f"{month}-01")).fetchone()
    categories = sorted(({
        "category_id": r["category_id"], "name": r["name"], "kind": r["kind"], "n": r["n"],
        "total": rates.round_money(pick(r, main) - pick({"usd": r["out_usd"], "iqd": r["out_iqd"]}, main), main),
        "monthly_limit": None if r["limit_minor"] is None else rates.round_money(rates.convert(
            rates.to_major(r["limit_minor"], r["budget_currency"]) + carries.get(r["category_id"], 0),
            r["budget_currency"], main, rate_now), main),
        "rolled_over": rates.round_money(rates.convert(carries.get(r["category_id"], 0), r["budget_currency"] or main,
                                                       main, rate_now), main),
    } for r in rows), key=lambda c: (-c["total"], c["name"].lower()))
    spent = sum(c["total"] for c in categories if c["kind"] == "spending")
    put_aside = sum(c["total"] for c in categories if c["kind"] == "savings")
    income_total = pick(income, main)
    carried = pick(income_before, main) - pick(out_before, main)
    r = lambda x: rates.round_money(x, main)
    return {"month": month, "prev_month": prev_month, "next_month": next_month, "currency": main, "iqd_per_usd": rate_now,
            "total": r(spent), "prev_total": r(pick(prev, main)), "income": r(income_total), "put_aside": r(put_aside),
            "carried": r(carried), "left": r(carried + income_total - spent - put_aside), "categories": categories}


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


# ---------- spending alerts (spending categories only; putting money aside is never a warning) ----------

PACE_FROM_DAY = 5      # before this day of the month there is too little to judge a pace
PACE_MARGIN = 1.10     # "too fast" = on track to end the month more than 10% over budget
UNUSUAL_FACTOR = 1.5   # "unusual" = at least 1.5x the usual monthly amount ...
UNUSUAL_MIN = {"USD": 20, "IQD": 30000}  # ... and at least this much more, so small amounts don't raise alarms
SEVERITY = {"over": 0, "pace": 1, "unusual": 2}


@router.get("/api/reports/alerts", response_model=Alerts)
def api_alerts(user: CurrentUser, month: MonthParam = None):
    now = today()
    month = month or now.strftime("%Y-%m")
    main = user["main_currency"]
    report = monthly_report(month, user)
    # usual amount: average of the last 3 months that had spending in the category (at least 2 such months)
    with closing(get_conn()) as conn:
        rows = conn.execute(f"""
            SELECT e.category_id, {sums("e", "e.price_minor")} FROM expenses e JOIN categories c ON c.id = e.category_id
            WHERE e.user_id = ? AND c.kind = 'spending' AND e.spent_on >= ? AND e.spent_on < ?
            GROUP BY e.category_id, substr(e.spent_on, 1, 7)""",
            (user["id"], f"{shift_month(month, -3)}-01", f"{month}-01")).fetchall()
    history = {}
    for r in rows:
        history.setdefault(r["category_id"], []).append(pick(r, main))
    is_current = month == now.strftime("%Y-%m")
    elapsed = now.day / calendar.monthrange(now.year, now.month)[1]

    alerts = []
    for c in report["categories"]:
        if c["kind"] != "spending" or c["total"] <= 0:
            continue
        total, limit = c["total"], c["monthly_limit"]
        base = {"category_id": c["category_id"], "name": c["name"], "total": total, "limit": limit, "projected": None, "usual": None}
        past = history.get(c["category_id"], [])
        usual = sum(past) / len(past) if len(past) >= 2 else None
        if limit is not None and total > limit:
            alerts.append({**base, "kind": "over"})
        elif limit is not None and is_current and now.day >= PACE_FROM_DAY and total / elapsed > limit * PACE_MARGIN:
            alerts.append({**base, "kind": "pace", "projected": rates.round_money(total / elapsed, main)})
        elif usual and total >= usual * UNUSUAL_FACTOR and total - usual >= UNUSUAL_MIN[main]:
            alerts.append({**base, "kind": "unusual", "usual": rates.round_money(usual, main)})
    alerts.sort(key=lambda a: (SEVERITY[a["kind"]], -a["total"]))
    return {"currency": main, "alerts": alerts}
