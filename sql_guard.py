"""Read-only protection for the SQL agent.

Two layers stop the agent from changing data:
1. `ReadOnlySQLDatabase` checks every query before it runs and rejects anything
   that is not a single SELECT statement (see `validate_read_only`).
2. The database connection itself is opened read-only
   (SQLite `mode=ro`, MySQL `SET SESSION TRANSACTION READ ONLY`), see app.py.

So even if the LLM ignores its instructions, a write cannot reach the database.
"""

import logging

import sqlglot
from sqlglot import exp
from langchain_community.utilities import SQLDatabase

# sqlglot logs a warning for statements it can't fully parse (e.g. GRANT);
# those are blocked anyway, so keep the console quiet.
logging.getLogger("sqlglot").setLevel(logging.ERROR)

# Statement types the agent is allowed to run.
ALLOWED_ROOTS = (exp.Select, exp.Union, exp.Intersect, exp.Except)

# Nodes that must never appear anywhere inside a query, even nested.
FORBIDDEN_NODES = (
    exp.Insert, exp.Update, exp.Delete, exp.Merge,
    exp.Drop, exp.Create, exp.Alter, exp.TruncateTable,
    exp.Command,  # GRANT, SET, CALL and other statements sqlglot can't fully parse
    exp.Into,     # SELECT ... INTO OUTFILE / INTO new_table
)


class UnsafeQueryError(ValueError):
    """Raised when a query is not a read-only SELECT."""


def validate_read_only(query: str, dialect: str | None = None) -> None:
    """Raise UnsafeQueryError unless `query` is exactly one read-only SELECT."""
    try:
        statements = [s for s in sqlglot.parse(query, read=dialect) if s is not None]
    except sqlglot.errors.ParseError as e:
        raise UnsafeQueryError(f"Could not parse the query, so it was not run: {e}") from e

    if len(statements) != 1:
        raise UnsafeQueryError("Only one SQL statement can be run at a time.")

    stmt = statements[0]
    if not isinstance(stmt, ALLOWED_ROOTS):
        raise UnsafeQueryError(
            f"Only SELECT queries are allowed (got {stmt.key.upper()})."
        )
    for node in stmt.walk():
        if isinstance(node, FORBIDDEN_NODES):
            raise UnsafeQueryError(
                f"Query contains a forbidden operation ({node.key.upper()})."
            )


class ReadOnlySQLDatabase(SQLDatabase):
    """SQLDatabase that validates every query before executing it.

    The agent's query tool calls `run_no_throw`, which calls `run`. A rejected
    query comes back to the agent as an "Error: ..." message, so it can explain
    to the user that it can only read data.
    """

    def run(self, command, *args, **kwargs):
        validate_read_only(str(command), dialect=self.dialect)
        return super().run(command, *args, **kwargs)

    def run_no_throw(self, command, *args, **kwargs):
        # The base class only catches database errors, so a blocked query would
        # crash the app. Return it to the agent as an error message instead.
        try:
            validate_read_only(str(command), dialect=self.dialect)
        except UnsafeQueryError as e:
            return f"Error: {e} This assistant can only read data, not change it."
        return super().run_no_throw(command, *args, **kwargs)
