"""Main currency, live USD->IQD rate and the optional own rate."""

from contextlib import closing

from fastapi import APIRouter

import rates
from app.db import get_conn
from app.models import CurrencySettingsIn
from app.security import CurrentUser

router = APIRouter()


# ---------- currency: main currency, live rate, optional own rate ----------

def currency_out(conn, user, override=None, main=None):
    live = rates.live_rate(conn)
    override = user["rate_override"] if override is None and main is None else override
    return {"main_currency": main or user["main_currency"], "rate_override": override, "live": live,
            "iqd_per_usd": override or live["rate"]}


@router.get("/api/currency")
def api_get_currency(user: CurrentUser):
    with closing(get_conn()) as conn:
        return currency_out(conn, user)


@router.put("/api/currency")
def api_set_currency(user: CurrentUser, body: CurrencySettingsIn):
    with closing(get_conn()) as conn:
        conn.execute("UPDATE users SET main_currency = ?, rate_override = ? WHERE id = ?",
                     (body.main_currency, body.rate_override, user["id"]))
        conn.commit()
        return currency_out(conn, user, override=body.rate_override, main=body.main_currency)
