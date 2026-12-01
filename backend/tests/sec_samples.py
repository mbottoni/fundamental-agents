"""
Sample companies for tests, as `build_statements` would return them.

Not in a test file, because those import each other.
"""

from app.core.sec_statements import Statements
from tests.test_rating import M, statements


def valued(**changes) -> Statements:
    """Statements with enough years for an estimated value."""
    found = statements(**changes)
    for rows, row in (
        (found.income_statement, {"revenue": 900 * M, "interestExpense": 10 * M}),
        (found.cash_flow, {"freeCashFlow": 90 * M}),
    ):
        rows[1:] = [dict(row), dict(row)]
    return found


def reportable(**changes) -> Statements:
    """The same, with a date for each year, as real statements always have."""
    found = valued(**changes)
    for position, row in enumerate(found.income_statement):
        row["date"] = f"{int(found.income_statement[0]['date'][:4]) - position}-12-31"
    return found
