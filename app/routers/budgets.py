"""Monthly budgets per category."""

from contextlib import closing

from fastapi import APIRouter

from app.common import MAJOR, minor_or_422, own_category_or_404
from app.db import get_conn
from app.models import Budget, BudgetIn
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
