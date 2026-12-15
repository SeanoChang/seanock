"""minisql: the known-good answer for t7-sql. See the task's minisql.py for the contract."""
from __future__ import annotations

import re

_TOKEN = re.compile(r"""
    (?P<space>\s+)
  | (?P<num>(?:\d+\.\d*|\.\d+|\d+)(?:[eE][+-]?\d+)?)
  | (?P<str>'(?:[^']|'')*')
  | (?P<name>[A-Za-z_][A-Za-z0-9_]*)
  | (?P<op><>|!=|==|<=|>=|\|\||[-+*/%(),.;=<>])
""", re.X)

KEYWORDS = {
    "SELECT", "DISTINCT", "ALL", "FROM", "WHERE", "GROUP", "BY", "HAVING", "ORDER", "ASC", "DESC", "LIMIT",
    "OFFSET", "AS", "JOIN", "INNER", "LEFT", "OUTER", "ON", "AND", "OR", "NOT", "IN", "BETWEEN", "LIKE", "IS",
    "NULL", "CASE", "WHEN", "THEN", "ELSE", "END", "CREATE", "TABLE", "INSERT", "INTO", "VALUES",
}
AGGREGATES = {"COUNT", "SUM", "AVG", "MIN", "MAX"}


def _tokens(sql):
    out, pos = [], 0
    while pos < len(sql):
        m = _TOKEN.match(sql, pos)
        if not m:
            raise ValueError(f"bad character at {pos}: {sql[pos]!r}")
        pos = m.end()
        kind, text = m.lastgroup, m.group()
        if kind == "space":
            continue
        if kind == "name":
            upper = text.upper()
            if upper in KEYWORDS:
                out.append(("kw", upper))
            else:
                out.append(("name", text.lower()))
        elif kind == "num":
            if "." in text or "e" in text or "E" in text:
                out.append(("lit", float(text)))
            else:
                out.append(("lit", int(text)))
        elif kind == "str":
            out.append(("lit", text[1:-1].replace("''", "'")))
        else:
            out.append(("op", "!=" if text == "<>" else "=" if text == "==" else text))
    out.append(("end", None))
    return out


# ------------------------------------------------------------------ values

def _rank(v):
    if v is None:
        return 0
    if isinstance(v, str):
        return 2
    return 1


def sort_key(v):
    """NULL first, then numbers by value, then text by code point."""
    return (_rank(v), 0 if v is None else v)


def compare(a, b):
    """-1, 0 or 1; None when either side is NULL."""
    if a is None or b is None:
        return None
    ka, kb = sort_key(a), sort_key(b)
    return (ka > kb) - (ka < kb)


def truth(v):
    """1, 0 or None: how a value reads as a condition."""
    if v is None:
        return None
    if isinstance(v, str):
        m = re.match(r"\s*[-+]?(\d+\.?\d*|\.\d+)", v)
        return int(bool(m and float(m.group()) != 0))
    return int(v != 0)


def _arith(op, a, b):
    if a is None or b is None:
        return None
    both_int = isinstance(a, int) and isinstance(b, int)
    if op == "+":
        return a + b if both_int else float(a) + float(b)
    if op == "-":
        return a - b if both_int else float(a) - float(b)
    if op == "*":
        return a * b if both_int else float(a) * float(b)
    if op == "/":
        if b == 0:
            return None
        if both_int:
            q = abs(a) // abs(b)
            return q if (a < 0) == (b < 0) else -q
        return float(a) / float(b)
    if op == "%":
        # Both sides become integers first; a REAL side makes the result REAL.
        a, b = int(a), int(b)
        if b == 0:
            return None
        r = abs(a) % abs(b)
        r = -r if a < 0 else r
        return r if both_int else float(r)
    raise ValueError(op)


def _like(value, pattern):
    if value is None or pattern is None:
        return None
    rx = "".join(".*" if c == "%" else "." if c == "_" else re.escape(c) for c in str(pattern).lower())
    return int(re.fullmatch(rx, str(value).lower(), re.S) is not None)


def _not(v):
    t = truth(v)
    return None if t is None else 1 - t


def _and(a, b):
    ta, tb = truth(a), truth(b)
    if ta == 0 or tb == 0:
        return 0
    if ta is None or tb is None:
        return None
    return 1


def _or(a, b):
    ta, tb = truth(a), truth(b)
    if ta == 1 or tb == 1:
        return 1
    if ta is None or tb is None:
        return None
    return 0


_CMP = {
    "=": lambda c: c == 0, "!=": lambda c: c != 0, "<": lambda c: c < 0, "<=": lambda c: c <= 0,
    ">": lambda c: c > 0, ">=": lambda c: c >= 0,
}


# ------------------------------------------------------------------ parser
# An expression is a nested tuple; ("col", index) refers to a position in the
# joined row, filled in by _bind once the FROM clause is known.

class _Parser:
    def __init__(self, sql):
        self.toks = _tokens(sql)
        self.i = 0

    def peek(self, kind=None, value=None, ahead=0):
        k, v = self.toks[self.i + ahead]
        return (kind is None or k == kind) and (value is None or v == value)

    def kw(self, word, ahead=0):
        return self.peek("kw", word, ahead)

    def op(self, sym):
        return self.peek("op", sym)

    def take(self, kind=None, value=None):
        if not self.peek(kind, value):
            raise ValueError(f"expected {value or kind}, got {self.toks[self.i][1]!r}")
        tok = self.toks[self.i]
        self.i += 1
        return tok[1]

    def accept(self, kind, value=None):
        if self.peek(kind, value):
            return self.take(kind, value)
        return None

    def done(self):
        self.accept("op", ";")
        if not self.peek("end"):
            raise ValueError(f"unexpected {self.toks[self.i][1]!r}")

    # expressions, loosest first
    def expr(self):
        node = self.and_expr()
        while self.accept("kw", "OR"):
            node = ("or", node, self.and_expr())
        return node

    def and_expr(self):
        node = self.not_expr()
        while self.accept("kw", "AND"):
            node = ("and", node, self.not_expr())
        return node

    def not_expr(self):
        if self.accept("kw", "NOT"):
            return ("not", self.not_expr())
        return self.equality()

    def equality(self):
        node = self.relational()
        while True:
            if self.peek("op") and self.toks[self.i][1] in ("=", "!="):
                op = self.take("op")
                node = ("cmp", op, node, self.relational())
            elif self.kw("IS"):
                self.take()
                negate = bool(self.accept("kw", "NOT"))
                self.take("kw", "NULL")
                node = ("isnull", node, negate)
            elif self.kw("NOT") and (self.kw("IN", 1) or self.kw("LIKE", 1) or self.kw("BETWEEN", 1)):
                self.take()
                node = ("not", self.postfix_test(node))
            elif self.kw("IN") or self.kw("LIKE") or self.kw("BETWEEN"):
                node = self.postfix_test(node)
            else:
                return node

    def postfix_test(self, left):
        if self.accept("kw", "IN"):
            self.take("op", "(")
            items = [self.expr()]
            while self.accept("op", ","):
                items.append(self.expr())
            self.take("op", ")")
            return ("in", left, items)
        if self.accept("kw", "LIKE"):
            return ("like", left, self.relational())
        self.take("kw", "BETWEEN")
        low = self.relational()
        self.take("kw", "AND")
        high = self.relational()
        return ("between", left, low, high)

    def relational(self):
        node = self.additive()
        while self.peek("op") and self.toks[self.i][1] in ("<", "<=", ">", ">="):
            op = self.take("op")
            node = ("cmp", op, node, self.additive())
        return node

    def additive(self):
        node = self.multiplicative()
        while self.peek("op") and self.toks[self.i][1] in ("+", "-"):
            op = self.take("op")
            node = ("arith", op, node, self.multiplicative())
        return node

    def multiplicative(self):
        node = self.concat()
        while self.peek("op") and self.toks[self.i][1] in ("*", "/", "%"):
            op = self.take("op")
            node = ("arith", op, node, self.concat())
        return node

    def concat(self):
        node = self.unary()
        while self.accept("op", "||"):
            node = ("concat", node, self.unary())
        return node

    def unary(self):
        if self.accept("op", "-"):
            return ("neg", self.unary())
        if self.accept("op", "+"):
            return self.unary()
        return self.primary()

    def primary(self):
        if self.peek("lit"):
            return ("lit", self.take())
        if self.accept("kw", "NULL"):
            return ("lit", None)
        if self.accept("op", "("):
            node = self.expr()
            self.take("op", ")")
            return node
        if self.accept("kw", "CASE"):
            return self.case()
        name = self.take("name")
        if self.op("(") and name.upper() in AGGREGATES:
            self.take()
            func = name.upper()
            if func == "COUNT" and self.accept("op", "*"):
                arg = None
            else:
                arg = self.expr()
            self.take("op", ")")
            return ("agg", func, arg)
        if self.accept("op", "."):
            return ("ref", name, self.take("name"))
        return ("ref", None, name)

    def case(self):
        base = None if self.kw("WHEN") else self.expr()
        arms = []
        while self.accept("kw", "WHEN"):
            cond = self.expr()
            self.take("kw", "THEN")
            arms.append((cond, self.expr()))
        other = self.expr() if self.accept("kw", "ELSE") else ("lit", None)
        self.take("kw", "END")
        return ("case", base, arms, other)

    # statements
    def statement(self):
        if self.accept("kw", "CREATE"):
            self.take("kw", "TABLE")
            name = self.take("name")
            self.take("op", "(")
            cols = []
            while True:
                col = self.take("name")
                kind = self.take("name").upper()
                cols.append((col, kind))
                if not self.accept("op", ","):
                    break
            self.take("op", ")")
            self.done()
            return ("create", name, cols)
        if self.accept("kw", "INSERT"):
            self.take("kw", "INTO")
            name = self.take("name")
            self.take("kw", "VALUES")
            rows = []
            while True:
                self.take("op", "(")
                row = [self.expr()]
                while self.accept("op", ","):
                    row.append(self.expr())
                self.take("op", ")")
                rows.append(row)
                if not self.accept("op", ","):
                    break
            self.done()
            return ("insert", name, rows)
        node = self.select()
        self.done()
        return node

    def select(self):
        self.take("kw", "SELECT")
        distinct = bool(self.accept("kw", "DISTINCT"))
        if not distinct:
            self.accept("kw", "ALL")
        items = []
        while True:
            if self.accept("op", "*"):
                items.append(("star", None))
            else:
                node = self.expr()
                alias = None
                if self.accept("kw", "AS"):
                    alias = self.take("name")
                elif self.peek("name"):
                    alias = self.take("name")
                items.append((node, alias))
            if not self.accept("op", ","):
                break
        q = {"distinct": distinct, "items": items, "from": [], "where": None, "group": [], "having": None,
             "order": [], "limit": None, "offset": None}
        if self.accept("kw", "FROM"):
            q["from"].append(("first", *self.table_ref(), None))
            while True:
                if self.accept("kw", "LEFT"):
                    self.accept("kw", "OUTER")
                    how = "left"
                elif self.accept("kw", "INNER"):
                    how = "inner"
                elif self.kw("JOIN"):
                    how = "inner"
                else:
                    break
                self.take("kw", "JOIN")
                name, alias = self.table_ref()
                self.take("kw", "ON")
                q["from"].append((how, name, alias, self.expr()))
        if self.accept("kw", "WHERE"):
            q["where"] = self.expr()
        if self.accept("kw", "GROUP"):
            self.take("kw", "BY")
            q["group"].append(self.expr())
            while self.accept("op", ","):
                q["group"].append(self.expr())
        if self.accept("kw", "HAVING"):
            q["having"] = self.expr()
        if self.accept("kw", "ORDER"):
            self.take("kw", "BY")
            while True:
                node = self.expr()
                desc = False
                if self.accept("kw", "DESC"):
                    desc = True
                else:
                    self.accept("kw", "ASC")
                q["order"].append((node, desc))
                if not self.accept("op", ","):
                    break
        if self.accept("kw", "LIMIT"):
            q["limit"] = self.expr()
            if self.accept("kw", "OFFSET"):
                q["offset"] = self.expr()
        return ("select", q)

    def table_ref(self):
        name = self.take("name")
        alias = None
        if self.accept("kw", "AS"):
            alias = self.take("name")
        elif self.peek("name"):
            alias = self.take("name")
        return name, alias


# ------------------------------------------------------------------ evaluation

def _is_node(x):
    return isinstance(x, tuple) and bool(x) and isinstance(x[0], str)


def _has_agg(x):
    if _is_node(x):
        return x[0] == "agg" or any(_has_agg(part) for part in x[1:])
    if isinstance(x, (tuple, list)):
        return any(_has_agg(part) for part in x)
    return False


def _eval(node, row, group):
    """Evaluate on one joined row; `group` is the list of rows for aggregates."""
    kind = node[0]
    if kind == "lit":
        return node[1]
    if kind == "col":
        return row[node[1]]
    if kind == "arith":
        return _arith(node[1], _eval(node[2], row, group), _eval(node[3], row, group))
    if kind == "neg":
        v = _eval(node[1], row, group)
        return None if v is None else -v
    if kind == "concat":
        a, b = _eval(node[1], row, group), _eval(node[2], row, group)
        return None if a is None or b is None else str(a) + str(b)
    if kind == "cmp":
        c = compare(_eval(node[2], row, group), _eval(node[3], row, group))
        return None if c is None else int(_CMP[node[1]](c))
    if kind == "and":
        return _and(_eval(node[1], row, group), _eval(node[2], row, group))
    if kind == "or":
        return _or(_eval(node[1], row, group), _eval(node[2], row, group))
    if kind == "not":
        return _not(_eval(node[1], row, group))
    if kind == "isnull":
        is_null = _eval(node[1], row, group) is None
        return int(is_null != node[2])
    if kind == "in":
        v = _eval(node[1], row, group)
        if v is None:
            return None
        saw_null = False
        for item in node[2]:
            c = compare(v, _eval(item, row, group))
            if c is None:
                saw_null = True
            elif c == 0:
                return 1
        return None if saw_null else 0
    if kind == "like":
        return _like(_eval(node[1], row, group), _eval(node[2], row, group))
    if kind == "between":
        v = _eval(node[1], row, group)
        lo = compare(v, _eval(node[2], row, group))
        hi = compare(v, _eval(node[3], row, group))
        return _and(None if lo is None else int(lo >= 0), None if hi is None else int(hi <= 0))
    if kind == "case":
        base = None if node[1] is None else _eval(node[1], row, group)
        for cond, value in node[2]:
            if node[1] is None:
                hit = truth(_eval(cond, row, group)) == 1
            else:
                hit = compare(base, _eval(cond, row, group)) == 0
            if hit:
                return _eval(value, row, group)
        return _eval(node[3], row, group)
    if kind == "agg":
        func, arg = node[1], node[2]
        if arg is None:
            return len(group)
        values = [v for v in (_eval(arg, r, None) for r in group) if v is not None]
        if func == "COUNT":
            return len(values)
        if not values:
            return None
        if func == "SUM":
            if all(isinstance(v, int) for v in values):
                return sum(values)
            return float(sum(float(v) for v in values))
        if func == "AVG":
            return float(sum(values)) / len(values)
        pick = min if func == "MIN" else max
        return pick(values, key=sort_key)
    raise ValueError(kind)


class _Scope:
    def __init__(self, tables):
        self.tables = tables  # [(qualifier, column names, start index)]

    def resolve(self, qual, col):
        hits = []
        for name, cols, start in self.tables:
            if qual is not None and qual != name:
                continue
            if col in cols:
                hits.append(start + cols.index(col))
        if len(hits) != 1:
            raise ValueError(f"no such column or ambiguous: {qual}.{col}" if qual else f"column {col}")
        return hits[0]


def _bind(x, scope):
    """Replace each column reference with its position in the joined row."""
    if _is_node(x):
        if x[0] == "ref":
            return ("col", scope.resolve(x[1], x[2]))
        if x[0] == "lit":
            return x
        return (x[0],) + tuple(_bind(part, scope) for part in x[1:])
    if isinstance(x, list):
        return [_bind(part, scope) for part in x]
    if isinstance(x, tuple):
        return tuple(_bind(part, scope) for part in x)
    return x


class Database:
    def __init__(self):
        self.tables = {}  # name -> (columns [(name, type)], rows)

    def execute(self, sql):
        stmt = _Parser(sql).statement()
        if stmt[0] == "create":
            self.tables[stmt[1]] = (stmt[2], [])
            return []
        if stmt[0] == "insert":
            cols, rows = self.tables[stmt[1]]
            for raw in stmt[2]:
                values = [_eval(v, (), None) for v in raw]
                rows.append(tuple(_affinity(v, kind) for v, (_, kind) in zip(values, cols)))
            return []
        return self._select(stmt[1])

    def _select(self, q):
        scope_tables, width, joins = [], 0, []
        for how, name, alias, on in q["from"]:
            cols, rows = self.tables[name]
            names = [c for c, _ in cols]
            scope_tables.append((alias or name, names, width))
            joins.append((how, rows, len(names), on, _Scope(list(scope_tables))))
            width += len(names)
        scope = _Scope(scope_tables)
        # The joined rows, left to right.
        rows = [()]
        for how, table_rows, n, on, on_scope in joins:
            if how == "first":
                rows = [r + t for r in rows for t in table_rows]
                continue
            cond = _bind(on, on_scope)
            out = []
            for r in rows:
                matched = False
                for t in table_rows:
                    joined = r + t
                    if truth(_eval(cond, joined, None)) == 1:
                        out.append(joined)
                        matched = True
                if how == "left" and not matched:
                    out.append(r + (None,) * n)
            rows = out
        if q["where"] is not None:
            where = _bind(q["where"], scope)
            rows = [r for r in rows if truth(_eval(where, r, None)) == 1]

        items = []
        for node, alias in q["items"]:
            if node == "star":
                for _, cols, start in scope_tables:
                    items.extend((("col", start + i), c) for i, c in enumerate(cols))
            else:
                items.append((_bind(node, scope), alias))
        aliases = {alias: i for i, (_, alias) in enumerate(items) if alias}

        group_by = [_bind(g, scope) for g in q["group"]]
        having = _bind(q["having"], scope) if q["having"] is not None else None
        order = []
        for node, desc in q["order"]:
            if node[0] == "lit" and isinstance(node[1], int):
                order.append(("pos", node[1] - 1, desc))
            elif node[0] == "ref" and node[1] is None and node[2] in aliases:
                order.append(("pos", aliases[node[2]], desc))
            else:
                order.append(("expr", _bind(node, scope), desc))

        aggregate = bool(group_by) or having is not None or any(_has_agg(n) for n, _ in items) or any(
            kind == "expr" and _has_agg(node) for kind, node, _ in order)
        # Each context is (row, group): the row for plain columns, the group for aggregates.
        if aggregate:
            if group_by:
                groups = {}
                for r in rows:
                    key = tuple(sort_key(_eval(g, r, None)) for g in group_by)
                    groups.setdefault(key, []).append(r)
                contexts = [(members[0], members) for members in groups.values()]
            else:
                contexts = [(rows[0] if rows else (None,) * width, rows)]
            if having is not None:
                contexts = [c for c in contexts if truth(_eval(having, *c)) == 1]
        else:
            contexts = [(r, None) for r in rows]

        result = [(tuple(_eval(node, *ctx) for node, _ in items), ctx) for ctx in contexts]
        if q["distinct"]:
            seen, unique = set(), []
            for out, ctx in result:
                key = tuple(sort_key(v) for v in out)
                if key not in seen:
                    seen.add(key)
                    unique.append((out, ctx))
            result = unique
        # Stable sorts from the last key to the first give a sort on all keys.
        for kind, ref, desc in reversed(order):
            if kind == "pos":
                result.sort(key=lambda pair, i=ref: sort_key(pair[0][i]), reverse=desc)
            else:
                result.sort(key=lambda pair, e=ref: sort_key(_eval(e, *pair[1])), reverse=desc)
        rows_out = [out for out, _ in result]
        if q["limit"] is not None:
            limit = _eval(q["limit"], (), None)
            offset = _eval(q["offset"], (), None) if q["offset"] is not None else 0
            rows_out = rows_out[offset:] if limit < 0 else rows_out[offset:offset + limit]
        return rows_out


def _affinity(value, kind):
    if value is None:
        return None
    if "INT" in kind and isinstance(value, float) and value.is_integer():
        return int(value)
    if kind in ("REAL", "FLOAT", "DOUBLE") and isinstance(value, int):
        return float(value)
    return value
