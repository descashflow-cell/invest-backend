import re

from fastapi import HTTPException

MONTH_RE = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")
def validate_month(month: str) -> str:
    if not MONTH_RE.match(month):
        raise HTTPException(status_code=400, detail="Mese non valido. Formato YYYY-MM")
    return month

def get_previous_month(month: str) -> str:
    from datetime import datetime

    date = datetime.strptime(month, "%Y-%m")

    if date.month == 1:
        previous = date.replace(
            year=date.year - 1,
            month=12,
        )
    else:
        previous = date.replace(
            month=date.month - 1,
        )

    return previous.strftime("%Y-%m")