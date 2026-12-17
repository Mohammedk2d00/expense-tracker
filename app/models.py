"""The shapes of request and response bodies (Pydantic checks every request against these)."""

import datetime
from datetime import date
from decimal import Decimal
from typing import Annotated
from typing import Literal

from pydantic import BaseModel
from pydantic import Field

import auth
import rates
from app.common import MONTH


# The rules for one expense, written once and used by the create and update API routes.
# FastAPI checks every submitted body against these rules before our function runs;
# if any rule fails, it answers 422 with the reason and our code never sees the bad data.
Currency = Literal["USD", "IQD"]


class ExpenseIn(BaseModel):
    title: str = Field(max_length=100, pattern=r"\S")    # \S = must contain at least one non-space character
    price: Decimal = Field(gt=0, lt=10**12, allow_inf_nan=False)  # greater than 0; rejects "inf" and "nan"
    category_id: int
    spent_on: date                                        # must be a real YYYY-MM-DD date (2026-02-30 fails)
    currency: Currency | None = None                      # left out: the person's main currency
    paid_from: int | None = None                          # a savings category this was paid from


# What the JSON API sends back (F6). Separate from ExpenseIn so old rows never fail the input rules on the way out.
class ExpenseOut(BaseModel):
    id: int
    title: str
    price: float
    category_id: int
    category: str
    spent_on: date
    currency: Currency
    iqd_per_usd: float  # the rate on the day it was saved
    paid_from: int | None = None
    paid_from_name: str | None = None


class CategoryTotal(BaseModel):
    category_id: int
    name: str
    kind: str
    n: int
    total: float                  # in the report's currency
    monthly_limit: float | None   # converted to the report's currency; includes rolled_over
    rolled_over: float = 0        # unspent budget carried in from earlier months (rollover budgets only)


# every amount is in the person's main currency (currency), converted with each entry's own rate
class MonthlyReport(BaseModel):
    month: str
    prev_month: str
    next_month: str
    currency: Currency
    iqd_per_usd: float     # the rate used for budgets (the person's current rate)
    total: float           # spent this month (spending categories)
    prev_total: float      # spent the month before, for "vs last month"
    income: float
    put_aside: float       # moved into savings categories
    start: date            # the month runs from payday (see app/cycles.py) ...
    end: date              # ... to this day (the day before the next payday; expected if it hasn't come yet)
    carried: float         # left over from all earlier months (negative = more went out than came in)
    left: float            # carried + income - spent - put aside; negative means more went out than came in
    categories: list[CategoryTotal]


class IncomeIn(BaseModel):
    title: str = Field(max_length=100, pattern=r"\S")
    amount: Decimal = Field(gt=0, lt=10**12, allow_inf_nan=False)
    received_on: date
    currency: Currency | None = None
    salary: bool = False  # starts a new month (cycle) on the day it arrives


class IncomeOut(BaseModel):
    id: int
    title: str
    amount: float
    received_on: date
    currency: Currency
    iqd_per_usd: float
    salary: bool


CategoryKind = Literal["spending", "savings"]


class CategoryIn(BaseModel):
    name: str = Field(max_length=50, pattern=r"\S")
    kind: CategoryKind = "spending"


class Category(BaseModel):
    id: int
    name: str
    kind: CategoryKind


# monthly_limit null = remove the budget
class BudgetIn(BaseModel):
    monthly_limit: Decimal | None = Field(default=None, gt=0, lt=10**12, allow_inf_nan=False)
    currency: Currency | None = None
    rollover: bool | None = None  # carry unspent money into next month; left out = keep as it is


class Budget(BaseModel):
    category_id: int
    name: str
    monthly_limit: float | None
    currency: Currency | None
    rollover: bool = False


class GoalIn(BaseModel):
    name: str = Field(max_length=60, pattern=r"\S")
    target: Decimal = Field(gt=0, lt=10**12, allow_inf_nan=False)
    currency: Currency
    category_id: int  # the savings category whose money counts toward the goal


class GoalOut(BaseModel):
    id: int
    name: str
    target: float
    currency: Currency
    category_id: int
    category: str
    saved: float  # everything in the savings category, converted to the goal's currency
    created_at: int


EntryKind = Literal["expense", "income"]


class RecurringIn(BaseModel):
    kind: EntryKind
    title: str = Field(max_length=100, pattern=r"\S")
    amount: Decimal = Field(gt=0, lt=10**12, allow_inf_nan=False)
    currency: Currency | None = None       # left out: the person's main currency
    category_id: int | None = None         # needed for expenses, ignored for income
    day: int = Field(ge=1, le=31)          # day of the month it is due; 31 = the last day of shorter months
    next_month: str = Field(pattern=MONTH) # the first month still to add (YYYY-MM)
    salary: bool = False                   # income only: each entry it adds starts a new month


class RecurringOut(BaseModel):
    id: int
    kind: EntryKind
    title: str
    amount: float
    currency: Currency
    category_id: int | None
    category: str | None
    day: int
    next_month: str
    next_due: date  # the date the next entry is due
    salary: bool


# add the entry for "month" (the one shown as due); amount and date may differ from the usual ones
class RecurringAddIn(BaseModel):
    month: str = Field(pattern=MONTH)
    amount: Decimal | None = Field(default=None, gt=0, lt=10**12, allow_inf_nan=False)
    date: datetime.date | None = None  # "datetime." because the field's own name hides the type


class RecurringSkipIn(BaseModel):
    month: str = Field(pattern=MONTH)


# expected_income null = go back to the total of the repeating income items
class PlanIn(BaseModel):
    expected_income: Decimal | None = Field(default=None, ge=0, lt=10**12, allow_inf_nan=False)
    currency: Currency | None = None


# the monthly plan, every amount in the person's main currency: expected income - assigned = left to assign
class PlanOut(BaseModel):
    currency: Currency
    expected_income: float
    expected_source: Literal["repeating", "typed"]
    repeating_income: float  # total of the repeating income items, shown so the person can compare
    assigned: float          # all budgets together (savings categories too: putting money aside is a job)
    left_to_assign: float    # negative = more assigned than expected


class CurrencySettingsIn(BaseModel):
    main_currency: Currency
    rate_override: float | None = Field(default=None, gt=rates.SANE[0], lt=rates.SANE[1])


class Summary(BaseModel):
    count: int
    total: float       # in the person's main currency, each row converted with its own rate
    currency: Currency


class Alert(BaseModel):
    category_id: int
    name: str
    kind: Literal["over", "pace", "unusual"]  # over budget / on track to end the month over it / well above usual
    total: float                # spent this month so far
    limit: float | None         # the budget (over, pace)
    projected: float | None     # where this pace ends the month (pace)
    usual: float | None         # average of the earlier months with spending (unusual)


class Alerts(BaseModel):
    currency: Currency
    alerts: list[Alert]


class TrendPoint(BaseModel):
    month: str
    income: float
    spent: float  # spending categories only, like the monthly report


class Trend(BaseModel):
    currency: Currency
    points: list[TrendPoint]


# ---------- login ----------

Code = Annotated[str | None, Field(pattern=r"^\d{6}$")]


class LoginIn(BaseModel):
    username: str = Field(max_length=64)
    password: str = Field(max_length=auth.MAX_PASSWORD)
    code: Code = None  # only needed by people who turned 2FA on


class PasswordChangeIn(BaseModel):
    current_password: str = Field(max_length=auth.MAX_PASSWORD)
    new_password: str = Field(max_length=auth.MAX_PASSWORD)
    code: Code = None


class CodeIn(BaseModel):
    code: str = Field(pattern=r"^\d{6}$")


class PasswordAndCodeIn(BaseModel):
    password: str = Field(max_length=auth.MAX_PASSWORD)
    code: Code = None


class NewUserIn(BaseModel):
    username: str = Field(pattern=auth.USERNAME_PATTERN)
    password: str = Field(max_length=auth.MAX_PASSWORD)


class NewPasswordIn(BaseModel):
    password: str = Field(max_length=auth.MAX_PASSWORD)


class UserOut(BaseModel):
    id: int
    username: str
    is_admin: bool
    totp_enabled: bool
    created_at: int


class AuthEvent(BaseModel):
    at: int
    event: str
    ip: str | None
    user_agent: str | None
