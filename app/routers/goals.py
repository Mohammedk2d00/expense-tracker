"""Savings goals that follow a savings category."""

from contextlib import closing
import sqlite3
import time

from fastapi import APIRouter
from fastapi import HTTPException
from fastapi import Response

from app.common import AS_IQD, AS_USD, MAJOR, minor_or_422, pick
from app.db import get_conn
from app.models import GoalIn, GoalOut
from app.security import CurrentUser

router = APIRouter()


# ---------- savings goals ----------

GOALS_SQL = f"""SELECT g.id, g.name, {MAJOR.format(a="g.target_minor", cur="g.currency")} AS target, g.currency,
                       g.category_id, g.created_at, c.name AS category,
                       (SELECT {AS_USD.format(t="e", a="e.price_minor")} FROM expenses e WHERE e.category_id = g.category_id) AS usd,
                       (SELECT {AS_IQD.format(t="e", a="e.price_minor")} FROM expenses e WHERE e.category_id = g.category_id) AS iqd
                FROM goals g JOIN categories c ON c.id = g.category_id WHERE g.user_id = ?"""


def goal_out(row):
    return {**{k: row[k] for k in ("id", "name", "target", "currency", "category_id", "category", "created_at")},
            "saved": pick(row, row["currency"])}


def own_savings_category_or_422(conn, user_id, category_id):
    row = conn.execute("SELECT kind FROM categories WHERE id = ? AND user_id = ?", (category_id, user_id)).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Category not found")
    if row["kind"] != "savings":
        raise HTTPException(status_code=422, detail="A goal needs a savings category")


@router.get("/api/goals", response_model=list[GoalOut])
def api_list_goals(user: CurrentUser):
    with closing(get_conn()) as conn:
        return [goal_out(r) for r in conn.execute(GOALS_SQL + " ORDER BY g.created_at", (user["id"],))]


def save_goal(conn, user, goal: GoalIn, goal_id=None):
    own_savings_category_or_422(conn, user["id"], goal.category_id)
    target = minor_or_422(goal.target, goal.currency)
    try:
        if goal_id is None:
            goal_id = conn.execute("""INSERT INTO goals (user_id, category_id, name, target_minor, currency, created_at)
                                      VALUES (?, ?, ?, ?, ?, ?)""",
                                   (user["id"], goal.category_id, goal.name.strip(), target, goal.currency,
                                    int(time.time()))).lastrowid
        elif conn.execute("""UPDATE goals SET category_id = ?, name = ?, target_minor = ?, currency = ?
                             WHERE id = ? AND user_id = ?""",
                          (goal.category_id, goal.name.strip(), target, goal.currency, goal_id, user["id"])).rowcount == 0:
            raise HTTPException(status_code=404, detail="Goal not found")
    except sqlite3.IntegrityError:
        raise HTTPException(status_code=409, detail="That savings category already has a goal")
    conn.commit()
    return goal_out(conn.execute(GOALS_SQL + " AND g.id = ?", (user["id"], goal_id)).fetchone())


@router.post("/api/goals", response_model=GoalOut, status_code=201)
def api_create_goal(user: CurrentUser, goal: GoalIn):
    with closing(get_conn()) as conn:
        return save_goal(conn, user, goal)


@router.put("/api/goals/{goal_id}", response_model=GoalOut)
def api_update_goal(user: CurrentUser, goal_id: int, goal: GoalIn):
    with closing(get_conn()) as conn:
        return save_goal(conn, user, goal, goal_id)


# deleting a goal keeps the savings category and the money in it
@router.delete("/api/goals/{goal_id}", status_code=204)
def api_delete_goal(user: CurrentUser, goal_id: int):
    with closing(get_conn()) as conn:
        cursor = conn.execute("DELETE FROM goals WHERE id = ? AND user_id = ?", (goal_id, user["id"]))
        conn.commit()
    if cursor.rowcount == 0:
        raise HTTPException(status_code=404, detail="Goal not found")
    return Response(status_code=204)
