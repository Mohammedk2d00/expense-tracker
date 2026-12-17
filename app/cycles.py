"""A person's "month" (cycle) starts on the day their salary arrives, not on the 1st.

Cycles keep month names: cycle "2026-12" runs from December's salary up to the day before January's.
- A month with a salary entry (an income marked as salary) starts on that day; two in one month: the first counts.
- A month without one yet (e.g. December 5th, salary not in) is expected on the same day of the month as the latest
  salary before it, so on December 5th the person is still in November's cycle.
- Before the first salary entry, months start on the 1st, as they always did.
"""

import calendar
from datetime import date

from app.common import shift_month


class Cycles:
    def __init__(self, conn, user_id):
        self.salaries = {m: date.fromisoformat(d) for m, d in conn.execute(
            """SELECT substr(received_on, 1, 7), MIN(received_on) FROM incomes
               WHERE user_id = ? AND is_salary = 1 GROUP BY 1""", (user_id,))}

    def start(self, month: str) -> date:
        if month in self.salaries:
            return self.salaries[month]
        earlier = [m for m in self.salaries if m < month]
        year, mon = int(month[:4]), int(month[5:7])
        day = self.salaries[max(earlier)].day if earlier else 1
        return date(year, mon, min(day, calendar.monthrange(year, mon)[1]))

    def range(self, month: str) -> tuple[date, date]:
        """First day, and the day after the last (a SQL range: >= start AND < end)."""
        return self.start(month), self.start(shift_month(month, 1))

    def of(self, day: date) -> str:
        """The cycle a day belongs to (today's cycle = the current one)."""
        month = day.strftime("%Y-%m")
        return month if self.start(month) <= day else shift_month(month, -1)

    def values(self, months: list[str]) -> tuple[str, list]:
        """A SQL table c(m, s, e) of these cycles, to group rows by cycle: JOIN c ON x.day >= c.s AND x.day < c.e."""
        rows = [self.range(m) for m in months]
        sql = "c(m, s, e) AS (VALUES " + ", ".join("(?, ?, ?)" for _ in months) + ")"
        return sql, [v for m, (s, e) in zip(months, rows) for v in (m, s.isoformat(), e.isoformat())]
