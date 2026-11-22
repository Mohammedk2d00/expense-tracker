from fastapi import FastAPI
from fastapi.responses import HTMLResponse
from fastapi import Request
from fastapi.templating import Jinja2Templates

app = FastAPI()

templets = Jinja2Templates(directory="templets")

@app.get("/expenses", response_class=HTMLResponse)
def home(request: Request):
    return templets.TemplateResponse(request, "index.html", {"expenses": expenses})

@app.get("/about", response_class=HTMLResponse)
def about():
    return  "<h1>About</h1><p>This app tracks my spending.</p>"

expenses = [
   {"title": "Gym membership", "price": 50, "category": "Health"},
    {"title": "Buying GTA VI", "price": 80, "category": "Personal"},
    {"title": "Food for a month", "price": 450, "category": "Food"},
   
]
