import sqlite3

conn = sqlite3.connect("expenses.dp")
rows = conn.execute("SELECT title, price, category FROM expenses").fetchall()
# conn.execute("INSERT INTO expenses (title, price, category) VALUES (?, ?, ?)",  ('mouse', 39, 'tech'))
total_cost = conn.execute("SELECT SUM(price) FROM expenses").fetchone()[0]
print(f" your total cost is {total_cost}")
conn.commit()
conn.close()

for row in rows:
    if row[1] >= 100:
        print(row)
    print(f"{row[0]} costs {row[1]}")
 
