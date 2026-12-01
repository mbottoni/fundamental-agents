"""One spelling for each ticker, shared by everything that stores one."""

import re

INVALID_TICKER = "That is not a valid ticker symbol."


def normalise_ticker(ticker: str) -> str:
    """Upper case, with BRK.B written as BRK-B. ValueError if it cannot be a ticker."""
    ticker = ticker.strip()
    if not re.fullmatch(r"[A-Za-z0-9.\-]{1,10}", ticker):
        raise ValueError(INVALID_TICKER)
    return ticker.upper().replace(".", "-")
