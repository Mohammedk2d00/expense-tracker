from fastapi import FastAPI
from fastapi.responses import HTMLResponse
from fastapi import Request
from fastapi.templating import Jinja2Templates
from fastapi import Form
from fastapi.responses import RedirectResponse


app = FastAPI()

templets = Jinja2Templates(directory="templets")

@app.get("/expenses", response_class=HTMLResponse)
def home(request: Request):
    return templets.TemplateResponse(request, "index.html", {"expenses": expenses})

@app.get("/about", response_class=HTMLResponse)
def about():
    return  "<h1>About</h1><p>This app tracks my spending.</p>"

@app.post("/expenses/add")
def add_expense(title:str = Form(), price:float = Form(), category:str = Form()):
    expenses.append({"title": title, "price": price, "category":  category})
    return RedirectResponse("/expenses", status_code=303)

expenses = [
   {"title": "Gym membership", "price": 50, "category": "Health"},
    {"title": "Buying GTA VI", "price": 80, "category": "Personal"},
    {"title": "Food for a month", "price": 450, "category": "Food"},
   
]
