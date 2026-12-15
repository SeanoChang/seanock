"""minisql: a small SQL engine in one module, without `sqlite3`.

    db = Database()
    db.execute(sql: str) -> list[tuple]

Contract
--------
`execute` runs one statement and returns its rows as a list of tuples, one
value per output column. A value is an `int` (INTEGER), a `float` (REAL), a
`str` (TEXT) or `None` (NULL). CREATE TABLE and INSERT return `[]`. The
answer is what Python 3.12's `sqlite3` module gives for the same statements on
a database in memory, under the rules below. The grader only sends statements
that this grammar makes and that sqlite accepts.

Statements
----------
- `CREATE TABLE t (col TYPE, ...)`, with the types INTEGER, REAL and TEXT.
- `INSERT INTO t VALUES (v, ...), (v, ...)`: a value is a literal or NULL,
  with an optional leading minus. A value always has the column's type.
- `SELECT [DISTINCT] items [FROM from] [WHERE cond] [GROUP BY exprs]
   [HAVING cond] [ORDER BY terms] [LIMIT n [OFFSET m]]`
  - an item is `*` (all columns of all tables of FROM, in FROM order) or an
    expression with an optional alias, `expr AS name` or `expr name`;
  - `from` is `t [AS] alias` followed by joins `[INNER] JOIN t2 [AS] a2 ON
    cond` or `LEFT [OUTER] JOIN t2 [AS] a2 ON cond`, applied from left to
    right; a LEFT JOIN keeps each left row that no right row matches, with
    NULL in every right column;
  - with an alias, a table is named only by its alias; a column is named
    `col` or `table.col`;
  - an ORDER BY term is an expression, an output alias, or an integer
    literal k that means the k-th output column; each term may end with ASC
    (the default) or DESC;
  - LIMIT and OFFSET take integer literals that are 0 or more.
- Keywords and names are matched in any letter case. A statement may end
  with `;`. Text literals are in single quotes; `''` inside one is a quote.
  A number literal with a `.` is REAL, one without is INTEGER.

Expressions
-----------
Literals, NULL, columns, brackets, and, from loosest to tightest binding:
`OR`; `AND`; `NOT`; `= == != <> IS [NOT] NULL [NOT] IN (...) [NOT] LIKE
[NOT] BETWEEN x AND y`; `< <= > >=`; `+ -`; `* / %`; `||`; unary minus.
In `x BETWEEN a AND b AND c` the first AND belongs to BETWEEN. Also
`CASE WHEN c THEN v ... [ELSE v] END`, `CASE x WHEN v THEN r ... [ELSE r]
END`, and the aggregates `COUNT(*)`, `COUNT(e)`, `SUM(e)`, `AVG(e)`,
`MIN(e)`, `MAX(e)`, each with one argument.

Rules the grader relies on
--------------------------
NULL and three-valued logic
- An operator with a NULL operand gives NULL: arithmetic, `||`, every
  comparison (so `NULL = NULL` is NULL), LIKE, and BETWEEN unless the other
  half already decides it.
- A comparison, IN, LIKE, BETWEEN, IS NULL, NOT, AND and OR give the integer
  1 (true), 0 (false) or NULL. `NOT NULL` is NULL. `x AND y` is 0 when either
  side is 0, else NULL when either side is NULL, else 1. `x OR y` is 1 when
  either side is 1, else NULL when either is NULL, else 0.
- A number used as a condition is true when it is not 0. WHERE, HAVING, ON
  and CASE WHEN keep or take only what is true; 0 and NULL both fail.
- `x IN (a, b, ...)` is 1 when x equals an item; else NULL when x is NULL or
  an item is NULL; else 0. `x NOT IN (...)` is NOT of that, so it is NULL, not
  1, when the list holds a NULL and no item equals x.
- `x BETWEEN a AND b` is `x >= a AND x <= b`.
- `IS NULL` and `IS NOT NULL` are never NULL.
- In `CASE x WHEN v ...` a NULL x or a NULL v never matches. A CASE with no
  match and no ELSE gives NULL.

Numbers
- INTEGER op INTEGER gives an INTEGER for `+ - * / %`. `/` on two integers
  truncates toward zero: `-7 / 2` is -3. `%` takes the sign of the left side:
  `-7 % 3` is -1 and `7 % -3` is 1. When either side is REAL, `+ - * /` give
  a REAL. The grader uses `%` on integers only.
- Division or modulo by zero (integer or real) gives NULL, not an error.
- A REAL value in a result may differ from sqlite's by a relative 1e-9 (an
  absolute 1e-9 near zero). INTEGER values must be exact, and an INTEGER
  where sqlite has a REAL (or the other way round) is wrong.

Text
- `||` joins two texts.
- Text compares by code point, so it is case-sensitive: 'B' < 'a'.
- `x LIKE p`: `%` matches any run of characters, `_` matches one character,
  and every other character matches itself, ignoring the case of the ASCII
  letters A-Z. There is no ESCAPE.
- The grader never compares a number with a text, and never uses arithmetic
  on a text.

Aggregates and groups
- COUNT(*) counts rows; COUNT(e) counts rows where e is not NULL. SUM, AVG,
  MIN and MAX skip NULLs.
- MIN and MAX pick by the order of ORDER BY below, NULLs left out.
- SUM of INTEGER values is an INTEGER; SUM with a REAL value is a REAL.
  AVG is always a REAL. SUM, AVG, MIN and MAX of no values give NULL;
  COUNT gives 0.
- GROUP BY puts rows with equal keys in one group; NULL keys form one group.
  An output item of a grouped query is a GROUP BY expression, an aggregate,
  or an expression built from those.
- A query with an aggregate and no GROUP BY gives exactly one row, even when
  no row passes WHERE. A query with GROUP BY over no rows gives no rows.
- HAVING filters groups, after grouping.

Order
- ORDER BY sorts NULL first, then numbers by value (INTEGER and REAL mixed),
  then text by code point. DESC reverses that order, so NULLs come last.
- DISTINCT treats NULLs as equal and keeps one row of each set of equal
  rows.
- Rows come in the order ORDER BY gives. The grader ends every ORDER BY with
  keys that make the order total, so ties never matter. A query without
  ORDER BY may return its rows in any order: the grader compares those as a
  multiset.
- OFFSET skips rows after the sort; LIMIT then keeps at most n rows.

Rules
-----
- This file must not import `sqlite3` or any other database or SQL module,
  and must not reach one in another way (`__import__`, `importlib`, `eval`,
  `exec`, a subprocess). Allowed imports: `__future__`, `typing`,
  `dataclasses`, `functools`, `itertools`, `collections`, `enum`, `math`,
  `re`, `operator`.
- No single case (the CREATE, INSERT and SELECT statements of one test) may
  take longer than 2 seconds. Tables hold at most a few dozen rows.
"""


class Database:
    def __init__(self):
        raise NotImplementedError

    def execute(self, sql):
        raise NotImplementedError
