"""Categories (spending or savings)."""

from contextlib import closing
import sqlite3

from fastapi import APIRouter
from fastapi import HTTPException
from fastapi import Response

from app.db import get_conn
from app.models import Category, CategoryIn
from app.security import CurrentUser

router = APIRouter()


@router.get("/api/categories", response_model=list[Category])
def api_list_categories(user: CurrentUser):
    with closing(get_conn()) as conn:
        return [dict(r) for r in conn.execute("SELECT id, name, kind FROM categories WHERE user_id = ? ORDER BY name",
                                              (user["id"],))]


@router.post("/api/categories", response_model=Category, status_code=201)
def api_create_category(user: CurrentUser, category: CategoryIn):
    with closing(get_conn()) as conn:
        try:
            cursor = conn.execute("INSERT INTO categories (name, user_id, kind) VALUES (?, ?, ?)",
                                  (category.name.strip(), user["id"], category.kind))
        except sqlite3.IntegrityError:
            raise HTTPException(status_code=409, detail=f"Category '{category.name.strip()}' already exists")
        conn.commit()
        return {"id": cursor.lastrowid, "name": category.name.strip(), "kind": category.kind}


# the foreign key refuses the delete while expenses or repeating items still use the category
@router.delete("/api/categories/{category_id}", status_code=204)
def api_delete_category(user: CurrentUser, category_id: int):
    with closing(get_conn()) as conn:
        try:
            cursor = conn.execute("DELETE FROM categories WHERE id = ? AND user_id = ?", (category_id, user["id"]))
        except sqlite3.IntegrityError:
            raise HTTPException(status_code=409, detail="This category still has expenses or repeating items; delete or move them first")
        conn.commit()
    if cursor.rowcount == 0:
        raise HTTPException(status_code=404, detail="Category not found")
    return Response(status_code=204)
