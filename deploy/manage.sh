#!/usr/bin/env bash
# Runs manage.py on the server as the service user, against the real database:
#   bash deploy/manage.sh create-user | reset-password <user> | reset-2fa <user> | sign-out-all | unlock
exec sudo -u expense-tracker env DB_PATH=/var/lib/expense-tracker/tracker.db \
  /opt/expense-tracker/.venv/bin/python /opt/expense-tracker/manage.py "$@"
