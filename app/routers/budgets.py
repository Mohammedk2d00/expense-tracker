"""Monthly budgets per category."""

from contextlib import closing

from fastapi import APIRouter

import rates
from app.common import MAJOR, load_user, minor_or_422, own_category_or_404
from app.db import get_conn
from app.models import Budget, BudgetIn, PlanIn, PlanOut
from app.security import CurrentUser

router = APIRouter()


BUDGETS_SQL = f"""SELECT c.id AS category_id, c.name, {MAJOR.format(a="b.limit_minor", cur="b.currency")} AS monthly_limit,
                         b.currency FROM categories c
                 LEFT JOIN budgets b ON b.category_id = c.id WHERE c.user_id = ?"""


# every category with its limit (null when it has no budget)
@router.get("/api/budgets", response_model=list[Budget])
def api_list_budgets(user: CurrentUser):
    with closing(get_conn()) as conn:
        return [dict(r) for r in conn.execute(BUDGETS_SQL + " ORDER BY c.name", (user["id"],))]


@router.put("/api/budgets/{category_id}", response_model=Budget)
def api_set_budget(user: CurrentUser, category_id: int, budget: BudgetIn):
    with closing(get_conn()) as conn:
        own_category_or_404(conn, user["id"], category_id)
        if budget.monthly_limit is None:
            conn.execute("DELETE FROM budgets WHERE category_id = ?", (category_id,))
        else:
            currency = budget.currency or user["main_currency"]
            conn.execute("""INSERT INTO budgets (category_id, limit_minor, currency) VALUES (?, ?, ?)
                            ON CONFLICT(category_id) DO UPDATE SET limit_minor = excluded.limit_minor,
                            currency = excluded.currency""",
                         (category_id, minor_or_422(budget.monthly_limit, currency), currency))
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
