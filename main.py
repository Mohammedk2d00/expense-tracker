# tools that python can use, and they dont exist by default in python
from fastapi import FastAPI
from fastapi.responses import HTMLResponse
from fastapi import Request
from fastapi.templating import Jinja2Templates
from fastapi import Form
from fastapi.responses import RedirectResponse
import sqlite3

# create the web app. everytime fast api runs, it search for this variable, and it can create also other routes using it.
app = FastAPI()

# connect the database to the python app.
conn = sqlite3.connect("tracker.db")
# Create a table with 5 columns with each has its own rules.
conn.execute("""
CREATE TABLE IF NOT EXISTS expenses(
id INTEGER PRIMARY KEY , 
title TEXT NOT NULL,
price FLOAT NOT NULL,
category TEXT NOT NULL,
spent_on TEXT NOT NULL)

""")
# commits for the database, if we dont do it, the data will not be attached to the database.
conn.commit()
#close the connection between database and python app
conn.close()


#creates templet engine and tells which folder holds the html file.
templets = Jinja2Templates(directory="templets")

# it tells the app to fill the index.html with data from expenses and send back the html and this happen when the broweser send a GET request
@app.get("/expenses", response_class=HTMLResponse)
def home(request: Request):
    return templets.TemplateResponse(request, "index.html", {"expenses": expenses})

#return a fixed html page about the idea of the app
@app.get("/about", response_class=HTMLResponse)
def about():
    return  "<h1>About</h1><p>This app tracks my spending.</p>"

# this function takes an input form the user and add it into the expenses list.
@app.post("/expenses/add")
def add_expense(title:str = Form(), price:float = Form(), category:str = Form()):
    expenses.append({"title": title, "price": price, "category":  category})
    return RedirectResponse("/expenses", status_code=303)

# a list for test, erased after every restart
expenses = [
   {"title": "Gym membership", "price": 50, "category": "Health"},
    {"title": "Buying GTA VI", "price": 135, "category": "Personal"},
    {"title": "Food for a month", "price": 150, "category": "Food"},
   
]
