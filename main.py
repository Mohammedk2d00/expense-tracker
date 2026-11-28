# tools that python can use, and they dont exist by default in python
from fastapi import FastAPI
from fastapi.responses import HTMLResponse
from fastapi import Request
from fastapi.templating import Jinja2Templates
from fastapi import Form
from fastapi.responses import RedirectResponse
from fastapi import HTTPException
from pydantic import BaseModel, Field
from datetime import date
from typing import Annotated
import sqlite3
import os

# which database file to use. Tests and the deployed app set DB_PATH to their own file;
# when it is not set, we use tracker.db like before.
DB_PATH = os.environ.get("DB_PATH", "tracker.db")


# connect the database to the python app.
def get_conn():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn 

# create the web app. everytime fast api runs, it search for this variable, and it can create also other routes using it.
app = FastAPI()


# Migrations: every change to the database structure, in order. Never edit or remove an old one;
# only add new ones at the end. The database remembers how many have run (PRAGMA user_version),
# so on every start only the new ones run, and existing data is kept.
MIGRATIONS = [
    # 1: Create a table with 5 columns with each has its own rules.
    """
    CREATE TABLE IF NOT EXISTS expenses(
    id INTEGER PRIMARY KEY ,
    title TEXT NOT NULL,
    price FLOAT NOT NULL,
    category TEXT NOT NULL,
    spent_on TEXT NOT NULL)
    """,
    # 2: index on the date: the list page sorts by date, and monthly reports will filter by it
    "CREATE INDEX IF NOT EXISTS idx_expenses_spent_on ON expenses(spent_on)",
]

# in a function so tests can run the migrations again on a fresh test database.
def run_migrations():
    conn = get_conn()
    done = conn.execute("PRAGMA user_version").fetchone()[0]
    for number, sql in enumerate(MIGRATIONS[done:], start=done + 1):
        conn.execute(sql)
        conn.execute(f"PRAGMA user_version = {number}")  # number comes from our own list, not from a user
    # commits for the database, if we dont do it, the data will not be attached to the database.
    conn.commit()
    #close the connection between database and python app
    conn.close()


run_migrations()


# The rules for one expense, written once and used by the add and edit routes (and later by the JSON API).
# FastAPI checks every submitted form against these rules before our function runs;
# if any rule fails, it answers 422 with the reason and our code never sees the bad data.
class ExpenseIn(BaseModel):
    title: str = Field(max_length=100, pattern=r"\S")    # \S = must contain at least one non-space character
    price: float = Field(gt=0, allow_inf_nan=False)       # greater than 0; rejects "inf" and "nan"
    category: str = Field(max_length=50, pattern=r"\S")
    spent_on: date                                        # must be a real YYYY-MM-DD date (2026-02-30 fails)


#creates templet engine and tells which folder holds the html file.
templets = Jinja2Templates(directory="templets")

# it tells the app to fill the index.html with data from expenses and send back the html and this happen when the broweser send a GET request
@app.get("/expenses", response_class=HTMLResponse)
def home(request: Request):
    conn = get_conn()
    rows = conn.execute("SELECT * FROM expenses ORDER BY spent_on DESC").fetchall()
    conn.close()
    return templets.TemplateResponse(request, "index.html", {"expenses": rows})

#return a fixed html page about the idea of the app
@app.get("/about", response_class=HTMLResponse)
def about():
    return  "<h1>About</h1><p>This app tracks my spending.</p>"

# this function takes an input form the user and add it into the Database.
# Annotated[ExpenseIn, Form()] = "build an ExpenseIn from the form fields with the same names".
@app.post("/expenses/add")
def add_expense(expense: Annotated[ExpenseIn, Form()]):
    conn = get_conn()
    conn.execute("INSERT INTO expenses (title, price, category, spent_on) VALUES (?, ?, ?, ?)",
                 (expense.title, expense.price, expense.category, expense.spent_on.isoformat()))
    conn.commit()
    conn.close()
    return RedirectResponse("/expenses", status_code=303)

@app.post("/expenses/{expense_id}/delete")
def delete_expenses(expense_id: int):
    conn = get_conn()
    cursor = conn.execute("DELETE FROM expenses WHERE id = ?",(expense_id, ))
    conn.commit()
    conn.close()
    # rowcount = how many rows the DELETE removed; 0 means that id did not exist
    if cursor.rowcount == 0:
        raise HTTPException(status_code=404, detail="Expense not found")
    return RedirectResponse("/expenses", status_code=303)

@app.get("/expenses/{expense_id}/edit")
def edit_page(request: Request, expense_id: int):
    conn = get_conn()
    row = conn.execute("SELECT * FROM expenses WHERE id = ?", (expense_id, )).fetchone()
    conn.close()
    # fetchone() gives None when no row matches
    if row is None:
        raise HTTPException(status_code=404, detail="Expense not found")
    return templets.TemplateResponse(request, "edit.html", {"expense": row})

@app.post("/expenses/{expense_id}/edit")
def save_edited_expense(expense_id: int, expense: Annotated[ExpenseIn, Form()]):
    conn = get_conn()
    cursor = conn.execute("UPDATE expenses SET title = ?, price = ?, category = ?, spent_on = ? WHERE id = ?",
                          (expense.title, expense.price, expense.category, expense.spent_on.isoformat(), expense_id))
    conn.commit()
    conn.close()
    if cursor.rowcount == 0:
        raise HTTPException(status_code=404, detail="Expense not found")
    return RedirectResponse("/expenses", status_code=303)

