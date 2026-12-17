"""Monthly budgets per category."""

from contextlib import closing
from datetime import date

from fastapi import APIRouter

import rates
from app.common import MAJOR, load_user, minor_or_422, own_category_or_404, pick, shift_month, sums
from app.cycles import Cycles
from app.db import get_conn
from app.models import Budget, BudgetIn, PlanIn, PlanOut
from app.security import CurrentUser

router = APIRouter()

today = date.today  # tests pin the date here


BUDGETS_SQL = f"""SELECT c.id AS category_id, c.name, {MAJOR.format(a="b.limit_minor", cur="b.currency")} AS monthly_limit,
                         b.currency, b.rollover_since IS NOT NULL AS rollover FROM categories c
                 LEFT JOIN budgets b ON b.category_id = c.id WHERE c.user_id = ?"""


# every category with its limit (null when it has no budget)
@router.get("/api/budgets", response_model=list[Budget])
def api_list_budgets(user: CurrentUser):
    with closing(get_conn()) as conn:
        return [dict(r) for r in conn.execute(BUDGETS_SQL + " ORDER BY c.name", (user["id"],))]


def rollover_carries(conn, user_id, month, cycles=None):
    """Unspent budget carried into `month` for each rollover budget, in the budget's own currency.
    Only leftovers carry: an overspent month passes on nothing (owner's choice), so it never goes below 0."""
    rows = conn.execute("""SELECT b.category_id, b.limit_minor, b.currency, b.rollover_since, b.carried_minor
                           FROM budgets b JOIN categories c ON c.id = b.category_id
                           WHERE c.user_id = ? AND b.rollover_since <= ?""", (user_id, month)).fetchall()
    if not rows:
        return {}
    cycles = cycles or Cycles(conn, user_id)
    months, m = [], min(r["rollover_since"] for r in rows)
    while m < month:
        months.append(m)
        m = shift_month(m, 1)
    if not months:
        return {r["category_id"]: rates.to_major(r["carried_minor"], r["currency"]) for r in rows}
    table, params = cycles.values(months)  # spending per cycle (payday to payday)
    spent = {(s["category_id"], s["m"]): s for s in conn.execute(f"""
        WITH {table} SELECT e.category_id, c.m, {sums("e", "e.price_minor")}
        FROM c JOIN expenses e ON e.spent_on >= c.s AND e.spent_on < c.e
        WHERE e.user_id = ? GROUP BY e.category_id, c.m""", (*params, user_id))}
    carries = {}
    for r in rows:
        cur, m = r["currency"], r["rollover_since"]
        limit, carry = rates.to_major(r["limit_minor"], cur), rates.to_major(r["carried_minor"], cur)
        while m < month:
            row = spent.get((r["category_id"], m))
            carry = max(0, carry + limit - (pick(row, cur) if row else 0))
            m = shift_month(m, 1)
        carries[r["category_id"]] = carry
    return carries


@router.put("/api/budgets/{category_id}", response_model=Budget)
def api_set_budget(user: CurrentUser, category_id: int, budget: BudgetIn):
    with closing(get_conn()) as conn:
        own_category_or_404(conn, user["id"], category_id)
        if budget.monthly_limit is None:
            conn.execute("DELETE FROM budgets WHERE category_id = ?", (category_id,))
        else:
            currency = budget.currency or user["main_currency"]
            month = Cycles(conn, user["id"]).of(today())
            old = conn.execute("SELECT rollover_since FROM budgets WHERE category_id = ?", (category_id,)).fetchone()
            on = (old is not None and old["rollover_since"] is not None) if budget.rollover is None else budget.rollover
            # restart the count from this month, keeping what already carried in (so a new limit only counts from now)
            carried = 0
            if on and old is not None and old["rollover_since"] is not None:
                carry = rollover_carries(conn, user["id"], month).get(category_id, 0)
                old_cur = conn.execute("SELECT currency FROM budgets WHERE category_id = ?", (category_id,)).fetchone()[0]
                carried = round(rates.convert(carry, old_cur, currency, rates.effective_rate(conn, user))
                                * rates.MINOR_PER_MAJOR[currency])
            conn.execute("""INSERT INTO budgets (category_id, limit_minor, currency, rollover_since, carried_minor)
                            VALUES (?, ?, ?, ?, ?)
                            ON CONFLICT(category_id) DO UPDATE SET limit_minor = excluded.limit_minor,
                            currency = excluded.currency, rollover_since = excluded.rollover_since,
                            carried_minor = excluded.carried_minor""",
                         (category_id, minor_or_422(budget.monthly_limit, currency), currency,
                          month if on else None, carried))
        conn.commit()
        return dict(conn.execute(BUDGETS_SQL + " AND c.id = ?", (user["id"], category_id)).fetchone())


# ---------- monthly plan: give every dinar a job ----------

def plan_out(conn, user):
    main, rate = user["main_currency"], rates.effective_rate(conn, user)

    def total(sql):  # rows of (minor units, currency) added up in the main currency at today's rate
        return sum(rates.convert(rates.to_major(minor, cur), cur, main, rate) for minor, cur in conn.execute(sql, (user["id"],)))

    repeating = total("SELECT amount_minor, currency FROM recurring WHERE user_id = ? AND kind = 'income'")
    assigned = total("SELECT b.limit_minor, b.currency FROM budgets b JOIN categories c ON c.id = b.category_id WHERE c.user_id = ?")
    own = load_user(conn, user["id"])
    typed = own["expected_income_minor"] is not None
    expected = (rates.convert(rates.to_major(own["expected_income_minor"], own["expected_income_currency"]),
                              own["expected_income_currency"], main, rate) if typed else repeating)
    r = lambda x: rates.round_money(x, main)
    return {"currency": main, "expected_income": r(expected), "expected_source": "typed" if typed else "repeating",
            "repeating_income": r(repeating), "assigned": r(assigned), "left_to_assign": r(r(expected) - r(assigned))}


@router.get("/api/plan", response_model=PlanOut)
def api_get_plan(user: CurrentUser):
    with closing(get_conn()) as conn:
        return plan_out(conn, user)


@router.put("/api/plan", response_model=PlanOut)
def api_set_plan(user: CurrentUser, body: PlanIn):
    currency = body.currency or user["main_currency"]
    minor = None if body.expected_income is None else minor_or_422(body.expected_income, currency)
    with closing(get_conn()) as conn:
        conn.execute("UPDATE users SET expected_income_minor = ?, expected_income_currency = ? WHERE id = ?",
                     (minor, None if minor is None else currency, user["id"]))
        conn.commit()
        return plan_out(conn, user)
