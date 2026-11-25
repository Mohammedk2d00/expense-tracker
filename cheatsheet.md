# Cheat Sheet

Examples use a "books" app on purpose. Adapt them to the expense tracker yourself.
Add your own notes at the bottom as you learn new things.

---

## Terminal

```bash
cd ~/Desktop/Coding/learning/python/backend/expense-tracker
source .venv/bin/activate      # every new terminal; prompt shows (.venv)
fastapi dev main.py            # run the server, auto-reloads on save
                               # Ctrl+C stops it
ls -a                          # list files, including hidden ones (.gitignore)
```

## Git

```bash
git status                     # what changed (red = not added, green = added)
git add .                      # add all changes to the next snapshot
git commit -m "what I did"     # take the snapshot
git log --oneline              # list snapshots
git restore main.py            # undo uncommitted changes to a file
```

`.gitignore`: one pattern per line, e.g. `.venv/`, `*.db`.

---

## FastAPI routes

```python
from fastapi import FastAPI, Request, Form
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

app = FastAPI()
templates = Jinja2Templates(directory="templates")

# GET = browser asks for a page
@app.get("/books", response_class=HTMLResponse)
def book_list(request: Request):
    return templates.TemplateResponse(request, "books.html", {"books": books})
#                                     visit    file         {"name in HTML": python_variable}

# POST = browser sends form data
@app.post("/books/add")
def add_book(title: str = Form(), pages: int = Form()):
#            ^ must match <input name="title">
    ...
    return RedirectResponse("/books", status_code=303)   # Post/Redirect/Get
```

- The decorator attaches to the function directly below it.
- A route = method + address. GET /books and POST /books are different routes.
- Typing a URL in the address bar always sends a GET.

## HTML form

```html
<form method="post" action="/books/add">
  <input name="title" required>                  <!-- name = label the value is sent under -->
  <input name="pages" type="number" required>    <!-- type = what the box accepts -->
  <input name="read_on" type="date" required>    <!-- sends 'YYYY-MM-DD' -->
  <button>Add</button>
</form>
```

No `name` = the value is not sent.

## Jinja2 templates

```html
{% for book in books %}            {# logic: loop / if #}
  <li>{{ book.title }}</li>        {# print a value #}
{% endfor %}

{{ books|length }}                 {# filter: count #}
{{ books|sum(attribute="pages") }} {# filter: add up one key #}
```

---

## SQL

```sql
-- create (safe to run every start)
CREATE TABLE IF NOT EXISTS books (
    id INTEGER PRIMARY KEY,        -- numbers itself
    title TEXT NOT NULL,
    pages INTEGER NOT NULL,
    read_on TEXT NOT NULL          -- dates as 'YYYY-MM-DD'
);

-- C: insert one row / several rows
INSERT INTO books (title, pages, read_on) VALUES ('Dune', 412, '2026-11-01');
INSERT INTO books (title, pages, read_on) VALUES
    ('Hobbit', 310, '2026-10-05'),
    ('Emma', 474, '2026-09-12');

-- R: read. Order of pieces is always: SELECT what FROM table WHERE ... ORDER BY ...
SELECT * FROM books;
SELECT title, pages FROM books WHERE pages > 400 ORDER BY read_on DESC;
SELECT SUM(pages) FROM books;

-- U: update   (no WHERE = EVERY row changes)
UPDATE books SET pages = 420 WHERE id = 1;

-- D: delete   (no WHERE = EVERY row deleted). SELECT with the same WHERE first.
DELETE FROM books WHERE id = 3;
```

Types: `INTEGER` = int, `REAL` = float, `TEXT` = str. Text values use single quotes.

SQLite tool: `sqlite3 file.db` then `.tables`, `.schema`, `.mode box`, `.quit`.

---

## Python + SQLite (sqlite3)

```python
import sqlite3

# READ
conn = sqlite3.connect("library.db")
conn.row_factory = sqlite3.Row          # rows by name: row["title"] (set BEFORE execute)
rows = conn.execute("SELECT * FROM books ORDER BY read_on DESC").fetchall()   # list of rows
total = conn.execute("SELECT SUM(pages) FROM books").fetchone()[0]           # one value
conn.close()

# WRITE
conn = sqlite3.connect("library.db")
conn.execute(
    "INSERT INTO books (title, pages, read_on) VALUES (?, ?, ?)",
    (title, pages, read_on),            # one value per ?, same order
)
conn.commit()                           # without commit, the change is thrown away
conn.close()
```

- ALWAYS `?` placeholders for user input. Never f-strings or `+` in SQL (SQL injection).
- Store a result in a variable only if you use it later (SELECT yes, INSERT no).
- `connect()` creates an empty file if the name is wrong, so check the filename.
- Code at the top level runs on every start; code inside a function runs when it's called.

---

## Python basics

```python
book = {"title": "Dune", "pages": 412}   # dict: "key": value
book["title"]                            # "Dune"
books = [book, book2]                    # list
books.append(book3)                      # add to end
row = ("Dune", 412)                      # tuple; row[0] = "Dune"
(5.0,)                                   # 1-item tuple needs the comma
(5)                                      # NOT a tuple, just 5 in brackets
                                         #   execute("... id = ?", (book_id,))  ← comma!

for b in books:                          # loop
    if b["pages"] > 400:                 # condition
        print(f"{b['title']} has {b['pages']} pages")   # f-string

func()      # ( ) calls a function
result[0]   # [ ] picks an item
```

## Routes with an id (path parameters)

```python
# {book_id} in the path captures whatever is there; the function parameter has the SAME name
@app.post("/books/{book_id}/delete")
def delete_book(book_id: int):          # int: "/books/abc/delete" is rejected with 422
    ...

@app.get("/books/{book_id}/edit")       # same address, different method = different route
def edit_page(request: Request, book_id: int):
    ...                                 # SELECT ... WHERE id = ?  +  fetchone()
```

- Python side: `{book_id}` (single braces, the parameter's name) = "capture the value here".
- HTML side: `{{ book.id }}` (Jinja) = "print this row's id into the URL".
- A function can take a path parameter AND `Form()` parameters at the same time.

```html
<!-- changes data → POST form (crawlers/previews follow GET links on their own) -->
<form method="post" action="/books/{{ book.id }}/delete" style="display:inline">
  <button>Delete</button>
</form>

<!-- only opens a page, changes nothing → a plain link (GET) is fine -->
<a href="/books/{{ book.id }}/edit">Edit</a>

<!-- pre-filled input: value = already typed in the box (placeholder = grey hint only) -->
<input name="title" value="{{ book.title }}" required>
```

## Reading errors

- Browser says `500 Internal Server Error` = Python crashed. Look at the terminal.
- Read the **last line** of the red text first.
- `404 Not Found` = no route for that address at all, with any method. (No shop at this address.)
- `405 Method Not Allowed` = the address exists, but not for this method. (Shop exists, doesn't do that.)
- `422` = a form field or path value is missing or the wrong type.
- `'builtin_function_or_method' object has no attribute ...` = you forgot `( )` when calling something.
- `no such column: X` / `no such table: X` = typo in SQL, or wrong database file.

---

## My notes

