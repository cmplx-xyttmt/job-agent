"""Quiet hours: no push between 22:00 and 07:00 Kampala time (UTC+3). Whatever would have been sent
then waits for the Worker's 08:00 learning nudge. NOTIFY=1 overrides it (for the demo)."""
import datetime as dt
import os

KAMPALA = dt.timezone(dt.timedelta(hours=3))


def quiet_now() -> bool:
    if os.environ.get("NOTIFY") == "1":
        return False
    h = dt.datetime.now(KAMPALA).hour
    return h >= 22 or h < 7
