# Improvements

Ideas taken from other expense trackers (EveryDollar, DollarWise, YNAB, Monarch), chosen by the owner on 2026-11-30.
We build them one at a time, in this order. Mark each one done with its date when it ships.

| # | Improvement | Idea from | Status |
|---|-------------|-----------|--------|
| 1 | Repeating entries and bill reminders | EveryDollar, Monarch | Done 2026-11-30 |
| 2 | Monthly plan: "give every dinar a job" | EveryDollar, YNAB | Done 2026-11-30 |
| 3 | Spending alerts | DollarWise | Done 2026-11-30 |
| 4 | Split one expense across categories | EveryDollar | Planned |
| 5 | Budget rollover (sinking funds) | EveryDollar | Planned |
| 6 | Needs / Wants / Savings view (50/30/20) | DollarWise | Planned |
| 7 | Install on the phone and quick add | Most mobile apps | Planned |

## 1. Repeating entries and bill reminders (done 2026-11-30)
Rent, salary, internet, subscriptions: set them up once on the Repeating page (monthly, on a chosen day; day 31 =
the last day of shorter months). Anything due within a week, or overdue, shows under "Due soon" on the dashboard
and the Repeating page. Nothing is added by itself: "Add" opens the usual amount and the due date (change them if
this month differs), "Skip" moves on to next month. Owner's choices: tap to add, monthly only, its own page.

## 2. Monthly plan: "give every dinar a job" (done 2026-11-30)
A "Monthly plan" card at the top of the Budgets page: expected income - everything assigned to budgets (savings
categories too) = left to assign, all in the main currency at today's rate. Expected income is the total of the
repeating income items unless the person types their own ("Use repeating income" switches back). Owner's choices:
the same plan every month (the budgets are the plan), expected income from repeating income, editable.

## 3. Spending alerts (done 2026-11-30)
A "Heads up" card on the dashboard (hidden when there is nothing to say), spending categories only, one alert per
category, most serious first: over budget; going fast (from day 5 of the current month, on track to end the month
more than 10% over budget); higher than usual (at least 1.5x the average of the last 3 months with spending, needs 2
such months, and at least $20 / 30,000 IQD more). Thresholds are constants at the end of `app/routers/reports.py`.

## 4. Split one expense across categories
One receipt from the shop, split into Groceries and Household, so each category gets its part.

## 5. Budget rollover (sinking funds)
Money left over in a category's budget carries over to next month. Useful for things you pay a few times a year
(car service, school fees).

## 6. Needs / Wants / Savings view (50/30/20)
Each category belongs to a group: needs, wants or savings. The dashboard shows how this month's money splits between
them, next to the 50/30/20 guideline.

## 7. Install on the phone and quick add
Add the site to the phone's home screen so it opens like an app, with a quick "add expense" button. Working offline
would come later, if at all.

## Not doing
Shared household budgets, accounts and net worth, receipt photos, bank CSV import (owner's decision, 2026-11-30).
Bank syncing: not available for Iraqi banks.
