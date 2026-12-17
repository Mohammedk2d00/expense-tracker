"""Monthly report and the multi-month trend for the dashboard."""

from contextlib import closing
from datetime import date, timedelta
from typing import Annotated

from fastapi import APIRouter
from fastapi import Query

import rates
from app.common import MonthParam, pick, shift_month, sums
from app.cycles import Cycles
from app.routers.budgets import rollover_carries
from app.db import get_conn
from app.models import Alerts, MonthlyReport, Trend
from app.security import CurrentUser

router = APIRouter()

today = date.today  # tests pin the date here


def monthly_report(month, user):
    main, uid = user["main_currency"], user["id"]
    with closing(get_conn()) as conn:
        cycles = Cycles(conn, uid)
        month = month or cycles.of(today())
        next_month, prev_month = shift_month(month, 1), shift_month(month, -1)
        # "month" = a cycle from payday to payday (app/cycles.py)
        start, end = (d.isoformat() for d in cycles.range(month))
        prev_start = cycles.start(prev_month).isoformat()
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
            (uid, start, end, uid, start, end, uid)).fetchall()
        prev = conn.execute(f"""SELECT {sums("e", "e.price_minor")} FROM expenses e JOIN categories c ON c.id = e.category_id
                                WHERE e.user_id = ? AND c.kind = 'spending' AND e.spent_on >= ? AND e.spent_on < ?""",
                            (uid, prev_start, start)).fetchone()
        carries = rollover_carries(conn, uid, month, cycles)
        income = conn.execute(f"""SELECT {sums("i", "i.amount_minor")} FROM incomes i
                                  WHERE i.user_id = ? AND i.received_on >= ? AND i.received_on < ?""",
                              (uid, start, end)).fetchone()
        # everything left over from earlier months (income - every expense, spending and savings) carries into this one
        income_before = conn.execute(f"SELECT {sums('i', 'i.amount_minor')} FROM incomes i WHERE i.user_id = ? AND i.received_on < ?",
                                     (uid, start)).fetchone()
        # paid from savings: that money already left when it was put aside, so it doesn't go out twice
        out_before = conn.execute(f"""SELECT {sums('e', 'e.price_minor')} FROM expenses e
                                      WHERE e.user_id = ? AND e.spent_on < ? AND e.paid_from IS NULL""",
                                  (uid, start)).fetchone()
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
            "start": start, "end": (date.fromisoformat(end) - timedelta(days=1)).isoformat(),
            "total": r(spent), "prev_total": r(pick(prev, main)), "income": r(income_total), "put_aside": r(put_aside),
            "carried": r(carried), "left": r(carried + income_total - spent - put_aside), "categories": categories}


# income and spending for several months in two grouped queries (the chart used to make one report call per month)
@router.get("/api/reports/trend", response_model=Trend)
def api_trend(user: CurrentUser, month: MonthParam = None, months: Annotated[int, Query(ge=1, le=24)] = 6):
    with closing(get_conn()) as conn:
        cycles = Cycles(conn, user["id"])
        month = month or cycles.of(today())
        keys = [shift_month(month, n) for n in range(-(months - 1), 1)]
        table, params = cycles.values(keys)  # rows grouped by cycle (payday to payday), not by calendar month
        spent = {r["m"]: r for r in conn.execute(f"""
            WITH {table} SELECT c.m, {sums("e", "e.price_minor")}
            FROM c JOIN expenses e ON e.spent_on >= c.s AND e.spent_on < c.e JOIN categories k ON k.id = e.category_id
            WHERE e.user_id = ? AND k.kind = 'spending' GROUP BY c.m""", (*params, user["id"]))}
        income = {r["m"]: r for r in conn.execute(f"""
            WITH {table} SELECT c.m, {sums("i", "i.amount_minor")}
            FROM c JOIN incomes i ON i.received_on >= c.s AND i.received_on < c.e
            WHERE i.user_id = ? GROUP BY c.m""", (*params, user["id"]))}
    cur = user["main_currency"]
    zero = {"usd": 0, "iqd": 0}
    return {"currency": cur, "points": [{"month": m, "income": pick(income.get(m, zero), cur),
                                         "spent": pick(spent.get(m, zero), cur)} for m in keys]}


@router.get("/api/reports/monthly", response_model=MonthlyReport)
def api_monthly_report(user: CurrentUser, month: MonthParam = None):
    return monthly_report(month, user)


# ---------- spending alerts (spending categories only; putting money aside is never a warning) ----------

PACE_FROM_DAY = 5      # before this day of the month (cycle) there is too little to judge a pace
PACE_MARGIN = 1.10     # "too fast" = on track to end the month more than 10% over budget
UNUSUAL_FACTOR = 1.5   # "unusual" = at least 1.5x the usual monthly amount ...
UNUSUAL_MIN = {"USD": 20, "IQD": 30000}  # ... and at least this much more, so small amounts don't raise alarms
SEVERITY = {"over": 0, "pace": 1, "unusual": 2}


@router.get("/api/reports/alerts", response_model=Alerts)
def api_alerts(user: CurrentUser, month: MonthParam = None):
    now = today()
    main = user["main_currency"]
    # usual amount: average of the last 3 months that had spending in the category (at least 2 such months)
    with closing(get_conn()) as conn:
        cycles = Cycles(conn, user["id"])
        month = month or cycles.of(now)
        table, params = cycles.values([shift_month(month, n) for n in (-3, -2, -1)])
        rows = conn.execute(f"""
            WITH {table} SELECT e.category_id, {sums("e", "e.price_minor")}
            FROM c JOIN expenses e ON e.spent_on >= c.s AND e.spent_on < c.e JOIN categories k ON k.id = e.category_id
            WHERE e.user_id = ? AND k.kind = 'spending' GROUP BY e.category_id, c.m""", (*params, user["id"])).fetchall()
        start, end = cycles.range(month)
    report = monthly_report(month, user)
    history = {}
    for r in rows:
        history.setdefault(r["category_id"], []).append(pick(r, main))
    is_current = start <= now < end
    day = (now - start).days + 1  # day of the cycle, 1 = payday
    elapsed = day / (end - start).days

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
        elif limit is not None and is_current and day >= PACE_FROM_DAY and total / elapsed > limit * PACE_MARGIN:
            alerts.append({**base, "kind": "pace", "projected": rates.round_money(total / elapsed, main)})
        elif usual and total >= usual * UNUSUAL_FACTOR and total - usual >= UNUSUAL_MIN[main]:
            alerts.append({**base, "kind": "unusual", "usual": rates.round_money(usual, main)})
    alerts.sort(key=lambda a: (SEVERITY[a["kind"]], -a["total"]))
    return {"currency": main, "alerts": alerts}
