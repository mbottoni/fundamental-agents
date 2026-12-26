"""
Things an operator does by hand, on the server.

    python -m app.manage verify <email>     mark an account's address as verified
    python -m app.manage reset-link <email> print a link that sets a new password
    python -m app.manage try-gmail          send a test email (see ops/setup-email.sh)
    python -m app.manage users              list accounts
    python -m app.manage usage              provider requests, last 24 hours
    python -m app.manage sec <ticker>       a company's statements, from the SEC
    python -m app.manage deleted-accounts   deleted accounts that a restore brought back

In production, with docker compose:

    docker compose -f docker-compose.prod.yml --env-file .env.prod \
        exec api python -m app.manage verify you@example.com

`verify` exists because verification is by emailed link, and a deployment may
not have email configured yet. The alternative, reading the link out of the
log, means writing working tokens to the log; production does not do that.

`reset-link` exists for the same reason. Whoever has the link can take over
the account for an hour, so run it in a private terminal and give it only to
the account's owner. It prints to that terminal, never to the log.
"""

import smtplib
import sys

from . import crud
from .core import email as email_service
from .core import sec, security
from .core.config import settings
from .core.db import SessionLocal
from .db import base as _models  # noqa: F401 - registers every model
from .models.user import User
from .services import deletion_record, provider_usage

USAGE = (
    "usage: python -m app.manage verify <email> | reset-link <email> | try-gmail | users | "
    "usage | sec <ticker> | deleted-accounts"
)
RESET_LINK_MINUTES = 60


def verify(email: str) -> int:
    db = SessionLocal()
    try:
        user = crud.get_user_by_email(db, email=email)
        if user is None:
            print(f"No account with the address {email!r}.")
            return 1
        if user.is_verified:
            print(f"{email} was already verified.")
            return 0
        user.is_verified = True
        db.commit()
        print(f"{email} is now verified.")
        return 0
    finally:
        db.close()


def reset_link(email: str) -> int:
    db = SessionLocal()
    try:
        user = crud.get_user_by_email(db, email=email)
        if user is None:
            print(f"No account with the address {email!r}.")
            return 1
        token = security.generate_timed_token(
            user.email,
            "password_reset",
            expires_minutes=RESET_LINK_MINUTES,
            version=user.token_version,
        )
    finally:
        db.close()
    print(f"Works once, for {RESET_LINK_MINUTES} minutes. Give it only to the account's owner:")
    print(email_service.password_reset_url(token))
    return 0


def try_gmail() -> int:
    """
    Send a test email from a Gmail address to itself, before it is saved.

    Reads the address and then the app password from standard input, so the
    password is in no command line. Changes settings in this process only.
    """
    address, password = (sys.stdin.readline().strip() for _ in range(2))
    settings.SMTP_HOST, settings.SMTP_PORT = "smtp.gmail.com", 587
    settings.SMTP_USER = settings.EMAILS_FROM_ADDRESS = address
    settings.SMTP_PASSWORD = password
    try:
        email_service.deliver(
            address,
            "StockAnalyzer email test",
            "<p>The test worked: this address can send StockAnalyzer's emails.</p>",
        )
    except smtplib.SMTPAuthenticationError:
        print("Gmail refused the address or the app password.")
        return 1
    except Exception as e:  # noqa: BLE001 - its text can hold the address
        print(f"The test email could not be sent ({type(e).__name__}).")
        return 1
    print("Gmail accepted the test email.")
    return 0


def users() -> int:
    db = SessionLocal()
    try:
        rows = db.query(User).order_by(User.id).all()
        for user in rows:
            print(
                f"{user.id}\t{user.email}\t"
                f"{'verified' if user.is_verified else 'unverified'}\t"
                f"{user.subscription_status or 'free'}"
            )
        print(f"{len(rows)} account(s)")
        return 0
    finally:
        db.close()


def usage() -> int:
    db = SessionLocal()
    try:
        used = provider_usage.requests_in_window(db)
        rows = provider_usage.by_endpoint(db)
    finally:
        db.close()

    print(f"FMP: {used} of {settings.PROVIDER_DAILY_QUOTA} daily requests, last 24 hours")
    if not rows:
        print("Nothing recorded.")
        return 0
    line = "{:<9} {:<30} {:>8} {:>9} {:>10} {:>6} {:>10} {:>8}"
    print(
        line.format(
            "provider",
            "endpoint",
            "requests",
            "throttled",
            "restricted",
            "errors",
            "cache hits",
            "hit rate",
        )
    )
    for row in rows:
        lookups = row["requests"] + row["cache_hits"]
        rate = f"{row['cache_hits'] / lookups:.0%}" if lookups else "-"
        print(
            line.format(
                row["provider"],
                row["endpoint"],
                row["requests"],
                row["throttled"],
                row["restricted"],
                row["errors"],
                row["cache_hits"],
                rate,
            )
        )
    return 0


def sec_statements(ticker: str) -> int:
    try:
        found = sec.client.statements(ticker)
    except (sec.SecNotConfigured, sec.SecUnavailable) as e:
        print(f"Could not ask the SEC: {e}")
        return 1
    if found is None:
        print(f"The SEC has no annual statements for {ticker!r}.")
        return 1

    print(f"{ticker.upper()}: {found.standard}, millions of {found.currency}. Source: SEC EDGAR")
    columns = (
        ("revenue", found.income_statement),
        ("netIncome", found.income_statement),
        ("totalDebt", found.balance_sheet),
        ("freeCashFlow", found.cash_flow),
    )
    print("{:<12}".format("year end") + "".join(f"{name:>16}" for name, _ in columns))
    for i, row in enumerate(found.income_statement):
        cells = (
            f"{rows[i][name] / 1e6:>16,.0f}" if name in rows[i] else f"{'not found':>16}"
            for name, rows in columns
        )
        print(f"{row['date']:<12}" + "".join(cells))
    print(f"Not found for the newest year: {', '.join(found.missing) or 'nothing'}")
    return 0


def deleted_accounts() -> int:
    """Changes nothing. 0 only if nothing needs looking into."""
    db = SessionLocal()
    try:
        lines, fine = deletion_record.report(db)
    finally:
        db.close()
    print("\n".join(lines))
    return 0 if fine else 1


def main(argv: list[str]) -> int:
    if len(argv) == 2 and argv[0] == "verify":
        return verify(argv[1])
    if len(argv) == 2 and argv[0] == "reset-link":
        return reset_link(argv[1])
    if argv == ["try-gmail"]:
        return try_gmail()
    if argv == ["users"]:
        return users()
    if argv == ["deleted-accounts"]:
        return deleted_accounts()
    if argv == ["usage"]:
        return usage()
    if len(argv) == 2 and argv[0] == "sec":
        return sec_statements(argv[1])
    print(USAGE)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
