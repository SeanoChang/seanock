#!/usr/bin/env python3
"""Grade a minisql.py against Python's sqlite3 module in memory.

usage: g7.py <folder that holds minisql.py> [--quick N] [--seed S]

Each case is a set of tables with random rows plus one SELECT, made by a
seeded generator from the grammar in the task's contract, plus hand-written
edge cases. The same statements run in sqlite3 and in the module. Rows are
compared in order when the query has ORDER BY (the generator always ends
ORDER BY with keys that make the order total) and as a multiset when it does
not. Values must have the same type; REAL values may differ by a relative
1e-9, as the contract says.
"""
import argparse
import ast
import importlib.util
import json
import math
import os
import random
import re
import signal
import sqlite3
import sys

SEED = 20261216
COUNT = 3000
ALLOWED = {"__future__", "typing", "dataclasses", "functools", "itertools", "collections", "enum", "math", "re",
           "operator"}
BANNED_NAMES = {"eval", "exec", "compile", "__import__", "importlib", "globals", "vars", "__builtins__"}
BANNED_ATTRS = {"__import__", "modules", "__builtins__", "__globals__"}


def audit(path):
    tree = ast.parse(open(path).read())
    bad = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            bad += [f"import {a.name}" for a in node.names if a.name.split(".")[0] not in ALLOWED]
        elif isinstance(node, ast.ImportFrom):
            if (node.module or "").split(".")[0] not in ALLOWED:
                bad.append(f"from {node.module} import")
        elif isinstance(node, ast.Name) and node.id in BANNED_NAMES:
            bad.append(f"name {node.id} (line {node.lineno})")
        elif isinstance(node, ast.Attribute) and node.attr in BANNED_ATTRS:
            bad.append(f"attr .{node.attr} (line {node.lineno})")
        elif isinstance(node, ast.Constant) and isinstance(node.value, str) and "sqlite" in node.value.lower():
            bad.append(f"text 'sqlite' (line {node.lineno})")
    return sorted(set(bad))


# ------------------------------------------------------------------ data

SCHEMA = {
    "t1": [("id", "INTEGER"), ("k", "INTEGER"), ("n", "INTEGER"), ("r", "REAL"), ("s", "TEXT")],
    "t2": [("id", "INTEGER"), ("k", "INTEGER"), ("m", "INTEGER"), ("x", "REAL"), ("u", "TEXT")],
    "t3": [("id", "INTEGER"), ("k", "INTEGER"), ("v", "TEXT")],
}
KIND = {"INTEGER": "int", "REAL": "real", "TEXT": "text"}
TEXTS = ["apple", "Apple", "banana", "Cherry", "", "a_b", "50%", "it's", "b", "cab", "APPLE", "bAnana"]
LIKES = ["'a%'", "'%an%'", "'_pple'", "'A%'", "'%b'", "'%'", "''", "'a_b'", "'50%'", "'%''%'", "'b%a'", "'%A%E'"]


def sql_text(v):
    if v is None:
        return "NULL"
    if isinstance(v, str):
        return "'" + v.replace("'", "''") + "'"
    return repr(v)


def kw(r, word):
    """Keywords and type names in a random letter case."""
    k = r.random()
    if k < 0.6:
        return word
    if k < 0.85:
        return word.lower()
    return word.capitalize()


def make_tables(r):
    stmts, tables = [], {}
    for name, cols in SCHEMA.items():
        cols_text = ", ".join(f"{c} {kw(r, t)}" for c, t in cols)
        stmts.append(f"{kw(r, 'CREATE')} {kw(r, 'TABLE')} {name} ({cols_text})")
        n_rows = 0 if r.random() < 0.05 else r.randint(3, 10) if name == "t1" else r.randint(2, 8) \
            if name == "t2" else r.randint(0, 5)
        ids = r.sample(range(1, 30), n_rows)
        rows = []
        for i in ids:
            row = [i]
            for c, t in cols[1:]:
                if r.random() < 0.2:
                    row.append(None)
                elif c == "k":
                    row.append(r.randint(0, 3))
                elif t == "INTEGER":
                    row.append(r.randint(-5, 12))
                elif t == "REAL":
                    row.append(r.randint(-16, 32) / 4)
                else:
                    row.append(r.choice(TEXTS))
            rows.append(row)
        tables[name] = rows
        while rows:
            take = r.randint(1, len(rows))
            chunk, rows = rows[:take], rows[take:]
            values = ", ".join("(" + ", ".join(sql_text(v) for v in row) + ")" for row in chunk)
            stmts.append(f"{kw(r, 'INSERT')} {kw(r, 'INTO')} {name} {kw(r, 'VALUES')} {values}")
    return stmts


# ------------------------------------------------------------------ expressions
# A node is (precedence, text). Levels: 1 OR, 2 AND, 3 NOT, 4 = <> IS IN LIKE
# BETWEEN, 5 < <= > >=, 7 + -, 8 * / %, 9 ||, 10 unary minus, 11 primary.
# The printer adds brackets only where these levels need them.

def wrap(r, node, need):
    prec, text = node
    if prec < need or (prec < 11 and r.random() < 0.05):
        return f"({text})"
    return text


class Exprs:
    def __init__(self, r, cols, agg=False, keys=()):
        """cols: [(reference text, kind)]. agg: aggregates allowed. keys: group keys as (text, kind)."""
        self.r, self.cols, self.agg, self.keys = r, cols, agg, list(keys)

    def k(self, word):
        return kw(self.r, word)

    def lit(self, kind):
        r = self.r
        if kind == "int":
            return 11, str(r.randint(0, 12))
        if kind == "real":
            return 11, repr(r.randint(0, 40) / 4)
        return 11, sql_text(r.choice(TEXTS))

    def leaf(self, kind):
        r = self.r
        if self.agg:
            options = [k for k in self.keys if k[1] == kind]
            if options and r.random() < 0.5:
                return 11, r.choice(options)[0]
            return self.aggregate(kind)
        options = [c for c in self.cols if c[1] == kind]
        if options and r.random() < 0.7:
            return 11, r.choice(options)[0]
        if r.random() < 0.06:
            return 11, self.k("NULL")
        return self.lit(kind)

    def aggregate(self, kind):
        r = self.r
        inner = Exprs(r, self.cols)
        if kind == "int":
            k = r.random()
            if k < 0.35:
                return 11, f"{self.k('COUNT')}(*)"
            if k < 0.55:
                return 11, f"{self.k('COUNT')}({wrap(r, inner.no_div(r.choice(['int', 'real', 'text']), 1), 1)})"
            if k < 0.8:
                return 11, f"{self.k('SUM')}({wrap(r, inner.no_div('int', 1), 1)})"
            return 11, f"{self.k(r.choice(['MIN', 'MAX']))}({wrap(r, inner.no_div('int', 1), 1)})"
        if kind == "real":
            k = r.random()
            if k < 0.4:
                return 11, f"{self.k('AVG')}({wrap(r, inner.no_div(r.choice(['int', 'real']), 1), 1)})"
            if k < 0.7:
                return 11, f"{self.k('SUM')}({wrap(r, inner.no_div('real', 1), 1)})"
            return 11, f"{self.k(r.choice(['MIN', 'MAX']))}({wrap(r, inner.no_div('real', 1), 1)})"
        return 11, f"{self.k(r.choice(['MIN', 'MAX']))}({wrap(r, inner.no_div('text', 1), 1)})"

    def no_div(self, kind, depth):
        """An aggregate's argument: no `/`, so a sum of exact values stays exact."""
        saved, self.forbid_div = getattr(self, "forbid_div", False), True
        try:
            return self.gen(kind, depth)
        finally:
            self.forbid_div = saved

    def gen(self, kind, depth):
        r = self.r
        if depth <= 0 or r.random() < 0.3:
            if kind == "bool":
                return self.g_bool(0)
            return self.leaf(kind)
        return getattr(self, "g_" + kind)(depth - 1)

    def binop(self, op, a, b, prec):
        return prec, wrap(self.r, a, prec) + f" {op} " + wrap(self.r, b, prec + 1)

    def neg(self, node):
        text = wrap(self.r, node, 10)
        if text.startswith("-"):
            text = f"({text})"
        return 10, "-" + text

    def g_int(self, d):
        r = self.r
        k = r.random()
        if k < 0.4:
            ops = ["+", "-", "*", "%"] + ([] if getattr(self, "forbid_div", False) else ["/", "/"])
            op = r.choice(ops)
            return self.binop(op, self.gen("int", d), self.gen("int", d), 7 if op in "+-" else 8)
        if k < 0.5:
            return self.neg(self.gen("int", d))
        if k < 0.65:
            return self.case("int", d)
        if k < 0.72:
            # A condition reads as 1, 0 or NULL in arithmetic.
            return self.binop("+", self.gen("bool", d), self.gen("int", d), 7)
        return self.leaf("int")

    def g_real(self, d):
        r = self.r
        k = r.random()
        if k < 0.45:
            ops = ["+", "-", "*"] + ([] if getattr(self, "forbid_div", False) else ["/"])
            op = r.choice(ops)
            a, b = self.gen("real", d), self.gen(r.choice(["int", "real"]), d)
            if r.random() < 0.5:
                a, b = b, a
            return self.binop(op, a, b, 7 if op in "+-" else 8)
        if k < 0.55:
            return self.neg(self.gen("real", d))
        if k < 0.7:
            return self.case("real", d)
        return self.leaf("real")

    def g_text(self, d):
        r = self.r
        k = r.random()
        if k < 0.35:
            return self.binop("||", self.gen("text", d), self.gen("text", d), 9)
        if k < 0.55:
            return self.case("text", d)
        return self.leaf("text")

    def case(self, kind, d):
        r = self.r
        parts = [self.k("CASE")]
        if r.random() < 0.35:
            base_kind = r.choice(["int", "text"])
            parts.append(wrap(r, self.gen(base_kind, d), 1))
            for _ in range(r.randint(1, 3)):
                parts += [self.k("WHEN"), wrap(r, self.lit(base_kind) if r.random() < 0.85 else (11, "NULL"), 1),
                          self.k("THEN"), wrap(r, self.gen(kind, d), 1)]
        else:
            for _ in range(r.randint(1, 3)):
                parts += [self.k("WHEN"), wrap(r, self.gen("bool", d), 1), self.k("THEN"),
                          wrap(r, self.gen(kind, d), 1)]
        if r.random() < 0.7:
            parts += [self.k("ELSE"), wrap(r, self.gen(kind, d), 1)]
        parts.append(self.k("END"))
        return 11, " ".join(parts)

    def g_bool(self, d):
        r = self.r
        k = r.random()
        if k < 0.3:
            kind = r.choice(["int", "real", "num", "text"])
            ka, kb = (r.choice(["int", "real"]), r.choice(["int", "real"])) if kind == "num" else (kind, kind)
            op = r.choice(["=", "<>", "!=", "==", "<", "<=", ">", ">="])
            prec = 5 if op in ("<", "<=", ">", ">=") else 4
            return prec, wrap(r, self.gen(ka, d), 7) + f" {op} " + wrap(r, self.gen(kb, d), 7)
        if k < 0.4:
            kind = r.choice(["int", "real", "text"])
            return 4, wrap(r, self.gen(kind, d), 7) + " " + self.k("IS") + (
                " " + self.k("NOT") if r.random() < 0.4 else "") + " " + self.k("NULL")
        if k < 0.5:
            kind = r.choice(["int", "real", "text"])
            items = [self.lit(kind)[1] if r.random() < 0.85 else "NULL" for _ in range(r.randint(1, 4))]
            neg = " " + self.k("NOT") if r.random() < 0.35 else ""
            return 4, wrap(r, self.gen(kind, d), 7) + neg + f" {self.k('IN')} (" + ", ".join(items) + ")"
        if k < 0.58:
            kind = r.choice(["int", "real", "text"])
            neg = " " + self.k("NOT") if r.random() < 0.3 else ""
            return 4, wrap(r, self.gen(kind, d), 7) + neg + f" {self.k('BETWEEN')} " + \
                wrap(r, self.gen(kind, d), 7) + f" {self.k('AND')} " + wrap(r, self.gen(kind, d), 7)
        if k < 0.68:
            neg = " " + self.k("NOT") if r.random() < 0.3 else ""
            return 4, wrap(r, self.gen("text", d), 7) + neg + f" {self.k('LIKE')} " + r.choice(LIKES)
        if k < 0.76:
            return 3, self.k("NOT") + " " + wrap(r, self.gen("bool", d), 3)
        if k < 0.92:
            op = r.choice(["AND", "OR"])
            prec = 2 if op == "AND" else 1
            return self.binop(self.k(op), self.gen("bool", d), self.gen("bool", d), prec)
        # A number used as a condition.
        return self.gen(r.choice(["int", "real"]), d)


# ------------------------------------------------------------------ queries

def refers(text):
    """True when the text names a column. In sqlite a bare integer in ORDER BY
    or GROUP BY means a column position, so a term must name a column."""
    bare = re.sub(r"'(?:[^']|'')*'", "''", text)
    return re.search(r"\b(id|k|n|r|s|m|x|u|v)\b", bare, re.I) is not None


def term_with_ref(make):
    while True:
        text = make()
        if refers(text):
            return text


def pick_from(r):
    """The FROM clause, the column references it offers, and the id columns that make a row unique."""
    names = ["t1", "t2", "t3"]
    first = r.choice(names)
    plan = [(first, None)]
    if r.random() < 0.45:
        others = [n for n in names if n != first]
        r.shuffle(others)
        plan.append((others[0], r.choice(["JOIN", "INNER JOIN", "LEFT JOIN", "LEFT OUTER JOIN", "LEFT JOIN"])))
        if r.random() < 0.3:
            plan.append((others[1], r.choice(["JOIN", "LEFT JOIN"])))
    multi = len(plan) > 1
    parts, cols, ids, seen = [], [], [], []
    for name, how in plan:
        alias = r.choice([None, None, name[0] + name[1]]) if r.random() < 0.6 else None
        if alias:
            alias = "a" + name[1]
        qual = alias or name
        ref_text = f"{name} {kw(r, 'AS')} {alias}" if alias and r.random() < 0.6 else (
            f"{name} {alias}" if alias else name)
        here = [((f"{qual}.{c}" if multi or r.random() < 0.3 else c), KIND[t]) for c, t in SCHEMA[name]]
        if how is None:
            parts.append(ref_text)
        else:
            words = " ".join(kw(r, w) for w in how.split())
            on_cols = Exprs(r, cols + here)
            prev_k = r.choice([c for c in cols if c[0].endswith(".k")])[0]
            cond = f"{prev_k} = {qual}.k"
            if r.random() < 0.35:
                cond = f"{cond} {kw(r, 'AND')} " + wrap(r, on_cols.gen("bool", 1), 2)
            elif r.random() < 0.1:
                cond = wrap(r, on_cols.gen("bool", 2), 1)
            parts.append(f"{words} {ref_text} {kw(r, 'ON')} {cond}")
        cols += here
        ids.append(f"{qual}.id" if multi else here[0][0])
        seen.append(name)
    return " ".join(parts), cols, ids


def make_query(r):
    k = r.random()
    if k < 0.04:
        e = Exprs(r, [])
        items = [wrap(r, e.gen(r.choice(["int", "real", "text", "bool"]), 3), 1) for _ in range(r.randint(1, 3))]
        return f"{kw(r, 'SELECT')} " + ", ".join(items), False
    from_text, cols, ids = pick_from(r)
    e = Exprs(r, cols)
    where = f" {kw(r, 'WHERE')} " + wrap(r, e.gen("bool", r.randint(1, 2)), 1) if r.random() < 0.5 else ""
    shape = r.random()
    if shape < 0.5:
        return plain_query(r, e, from_text, cols, ids, where)
    if shape < 0.62:
        return distinct_query(r, e, from_text, where)
    return group_query(r, cols, from_text, where, grouped=shape >= 0.72)


def select_items(r, make, n):
    items, aliases = [], []
    for i in range(n):
        text = make()
        if r.random() < 0.3:
            alias = f"c{i + 1}"
            text += f" {kw(r, 'AS')} {alias}" if r.random() < 0.7 else f" {alias}"
            aliases.append((i + 1, alias))
        items.append(text)
    return items, aliases


def order_term(r, by_pos_or_alias):
    pos, alias = by_pos_or_alias
    text = alias if alias and r.random() < 0.5 else str(pos)
    return text + r.choice(["", "", f" {kw(r, 'ASC')}", f" {kw(r, 'DESC')}"])


def limit_text(r):
    text = f" {kw(r, 'LIMIT')} {r.randint(0, 6)}"
    if r.random() < 0.5:
        text += f" {kw(r, 'OFFSET')} {r.randint(0, 5)}"
    return text


def plain_query(r, e, from_text, cols, ids, where):
    if r.random() < 0.08:
        items, aliases = ["*"], []
    else:
        items, aliases = select_items(
            r, lambda: wrap(r, e.gen(r.choice(["int", "real", "text", "bool"]), r.randint(0, 3)), 1),
            r.randint(1, 4))
    head = f"{kw(r, 'SELECT')} " + ", ".join(items) + f" {kw(r, 'FROM')} {from_text}{where}"
    if r.random() < 0.35:
        return head, False
    terms = []
    for _ in range(r.randint(0, 2)):
        k = r.random()
        if k < 0.6 or items == ["*"]:
            terms.append(term_with_ref(lambda: wrap(r, e.gen(r.choice(["int", "real", "text"]), r.randint(0, 2)), 1))
                         + r.choice(["", "", f" {kw(r, 'ASC')}", f" {kw(r, 'DESC')}"]))
        else:
            pos = r.randint(1, len(items))
            alias = dict(aliases).get(pos)
            terms.append(order_term(r, (pos, alias)))
    # The ids last: every row is then in one place, so ties cannot change the answer.
    terms += [i + r.choice(["", f" {kw(r, 'DESC')}"]) for i in ids]
    tail = f" {kw(r, 'ORDER')} {kw(r, 'BY')} " + ", ".join(terms)
    if r.random() < 0.4:
        tail += limit_text(r)
    return head + tail, True


def distinct_query(r, e, from_text, where):
    items, aliases = select_items(
        r, lambda: wrap(r, e.gen(r.choice(["int", "text", "bool", "int"]), r.randint(0, 2)), 1), r.randint(1, 3))
    head = f"{kw(r, 'SELECT')} {kw(r, 'DISTINCT')} " + ", ".join(items) + f" {kw(r, 'FROM')} {from_text}{where}"
    if r.random() < 0.4:
        return head, False
    alias_of = dict(aliases)
    positions = list(range(1, len(items) + 1))
    r.shuffle(positions)
    terms = [order_term(r, (p, alias_of.get(p))) for p in positions]
    tail = f" {kw(r, 'ORDER')} {kw(r, 'BY')} " + ", ".join(terms)
    if r.random() < 0.4:
        tail += limit_text(r)
    return head + tail, True


def group_query(r, cols, from_text, where, grouped):
    keys = []
    if grouped:
        plain = Exprs(r, cols)
        for _ in range(r.randint(1, 2)):
            # No REAL key: sqlite can hand back a whole-number REAL key as an
            # INTEGER (4.0 as 4), a quirk the contract does not cover.
            kind = r.choice(["int", "int", "text"])
            options = [c for c in cols if c[1] == kind]
            if not options:
                continue
            if r.random() < 0.7:
                text = r.choice(options)[0]
            else:
                # In brackets: the key is spliced into larger expressions as one
                # unit, and `x - a - b` would leave a bare column that is no key.
                text = "(" + term_with_ref(lambda: plain.no_div(kind, 1)[1]) + ")"
            keys.append((text, kind))
    e = Exprs(r, cols, agg=True, keys=keys)
    n_items = r.randint(1, 4)
    items, aliases = select_items(r, lambda: wrap(r, e.gen(r.choice(["int", "real", "text", "bool"]), 1), 1),
                                  n_items)
    if keys and r.random() < 0.7:
        items[0] = keys[0][0]
        aliases = [(pos, alias) for pos, alias in aliases if pos != 1]
    head = f"{kw(r, 'SELECT')} " + ", ".join(items) + f" {kw(r, 'FROM')} {from_text}{where}"
    if keys:
        head += f" {kw(r, 'GROUP')} {kw(r, 'BY')} " + ", ".join(t for t, _ in keys)
        if r.random() < 0.4:
            head += f" {kw(r, 'HAVING')} " + wrap(r, e.gen("bool", 2), 1)
    if not keys or r.random() < 0.3:
        return head, False
    terms = []
    for _ in range(r.randint(0, 2)):
        if r.random() < 0.6:
            terms.append(wrap(r, e.gen(r.choice(["int", "real", "text"]), 1), 1) +
                         r.choice(["", f" {kw(r, 'DESC')}"]))
        else:
            pos = r.randint(1, len(items))
            terms.append(order_term(r, (pos, dict(aliases).get(pos))))
    # The group keys last: one group per key, so the order is total.
    terms += [t + r.choice(["", f" {kw(r, 'DESC')}"]) for t, _ in keys]
    tail = f" {kw(r, 'ORDER')} {kw(r, 'BY')} " + ", ".join(terms)
    if r.random() < 0.4:
        tail += limit_text(r)
    return head + tail, True


# ------------------------------------------------------------------ hand-written cases

EDGE_SETUP = [
    "CREATE TABLE t1 (id INTEGER, k INTEGER, n INTEGER, r REAL, s TEXT)",
    "INSERT INTO t1 VALUES (1, 0, -7, 0.25, 'apple'), (2, NULL, 3, NULL, 'Apple'), (3, 1, NULL, -1.5, NULL)",
    "INSERT INTO t1 VALUES (4, 1, 2, 2.0, 'it''s'), (5, 2, 0, 0.0, 'banana')",
    "CREATE TABLE t2 (id INTEGER, k INTEGER, m INTEGER, x REAL, u TEXT)",
    "INSERT INTO t2 VALUES (1, 1, 5, 1.0, 'b'), (2, 0, NULL, 0.5, 'B'), (3, 1, -2, NULL, NULL)",
    "CREATE TABLE t3 (id INTEGER, k INTEGER, v TEXT)",
]
EDGE = [
    ("SELECT n / 2, n % 3, -n FROM t1 ORDER BY id", True),
    ("SELECT -7 / 2, 7 / -2, -7 % 3, 7 % -3, 7 / 0, 7 % 0, 1.5 / 0, 7 / 2.0", False),
    ("SELECT s FROM t1 ORDER BY s, id", True),
    ("SELECT s FROM t1 ORDER BY s DESC, id", True),
    ("SELECT n, r FROM t1 ORDER BY n DESC, r", True),
    ("SELECT k, COUNT(*), COUNT(n), SUM(n), AVG(n), MIN(s), MAX(r) FROM t1 GROUP BY k ORDER BY k", True),
    ("SELECT COUNT(*), COUNT(n), SUM(n), AVG(r), MIN(s) FROM t1 WHERE id > 10", False),
    ("SELECT k, COUNT(*) FROM t1 WHERE id > 10 GROUP BY k", False),
    ("SELECT SUM(r), SUM(n), AVG(n) FROM t1", False),
    ("SELECT SUM(n) FROM t1 WHERE n IS NULL", False),
    ("SELECT t1.id, t2.id FROM t1 LEFT JOIN t2 ON t1.k = t2.k ORDER BY 1, 2", True),
    ("SELECT t1.id, t2.id FROM t1 LEFT JOIN t2 ON t1.k = t2.k WHERE t2.id IS NULL ORDER BY 1", True),
    ("SELECT t1.id, t2.id FROM t1 LEFT JOIN t2 ON t1.k = t2.k AND t2.m > 0 ORDER BY 1, 2", True),
    ("SELECT t1.id, t3.id FROM t1 LEFT JOIN t3 ON t1.k = t3.k ORDER BY 1", True),
    ("SELECT COUNT(*) FROM t1 JOIN t3 ON t1.k = t3.k", False),
    ("SELECT * FROM t1 JOIN t2 ON t1.k = t2.k ORDER BY t1.id, t2.id", True),
    ("SELECT s LIKE 'a%', s LIKE 'A%', s LIKE '_pple', s NOT LIKE '%P%' FROM t1 ORDER BY id", True),
    ("SELECT 'a_b' LIKE 'a_b', 'axb' LIKE 'a_b', '50%' LIKE '50%', 'x' LIKE '', '' LIKE '%'", False),
    ("SELECT n IN (1, 2, 3), n IN (1, NULL), n NOT IN (1, NULL), n NOT IN (9) FROM t1 ORDER BY id", True),
    ("SELECT n BETWEEN 0 AND 2, n NOT BETWEEN 0 AND 2, s BETWEEN 'a' AND 'b' FROM t1 ORDER BY id", True),
    ("SELECT id FROM t1 WHERE n BETWEEN -10 AND 2 AND r > 0 ORDER BY id", True),
    ("SELECT NULL = NULL, NULL <> 1, NOT NULL, NULL AND 0, NULL AND 1, NULL OR 1, NULL OR 0", False),
    ("SELECT id FROM t1 WHERE NOT n > 0 ORDER BY id", True),
    ("SELECT id FROM t1 WHERE n > 0 OR r > 0 AND s IS NULL ORDER BY id", True),
    ("SELECT id FROM t1 WHERE (n > 0 OR r > 0) AND s IS NOT NULL ORDER BY id", True),
    ("SELECT CASE WHEN n > 0 THEN 'pos' WHEN n < 0 THEN 'neg' END FROM t1 ORDER BY id", True),
    ("SELECT CASE k WHEN 1 THEN 'one' WHEN NULL THEN 'null' ELSE 'other' END FROM t1 ORDER BY id", True),
    ("SELECT DISTINCT k FROM t1 ORDER BY k DESC", True),
    ("SELECT DISTINCT k IS NULL, k > 0 FROM t1 ORDER BY 1, 2", True),
    ("SELECT id AS z FROM t1 ORDER BY z DESC LIMIT 2 OFFSET 1", True),
    ("SELECT id FROM t1 ORDER BY id LIMIT 0", True),
    ("SELECT id FROM t1 ORDER BY id LIMIT 3 OFFSET 10", True),
    ("SELECT k, SUM(r) FROM t1 GROUP BY k HAVING COUNT(*) > 1 ORDER BY k", True),
    ("SELECT k, COUNT(*) AS c FROM t1 GROUP BY k ORDER BY c DESC, k", True),
    ("SELECT CASE WHEN COUNT(*) > 2 THEN 'many' ELSE 'few' END, SUM(n) * 2 FROM t1", False),
    ("SELECT 'ab' || 'c' || NULL, 'it''s' || '!', - - 3, -(-2.5)", False),
    ("SELECT 1 + 2 * 3 - 4 / 3, (1 + 2) * 3, 2 * 3 % 4, 10 - 2 - 3", False),
    ("SELECT 0.5 + 0.25 * 2, 1 + 0.5, 3 * 1.0, 1 / 4, 1 / 4.0", False),
    ("SELECT 'B' < 'a', 'a' < 'b', 1 = 1.0, 2 > 1.5, '' < 'a'", False),
    ("SELECT id FROM t1 WHERE n ORDER BY id", True),
    ("SELECT id FROM t1 WHERE r ORDER BY id", True),
    ("select Id from T1 where S = 'apple' order by ID", True),
    ("SELECT a.id FROM t1 AS a JOIN t2 b ON a.k = b.k ORDER BY a.id, b.id", True),
    ("SELECT MIN(s), MAX(s), MIN(n), MAX(n) FROM t1", False),
    ("SELECT k % 2, COUNT(*) FROM t1 GROUP BY k % 2 ORDER BY 1", True),
    ("SELECT n > 0, COUNT(*) FROM t1 GROUP BY n > 0 ORDER BY 1", True),
    ("SELECT COUNT(*) FROM t3", False),
    ("SELECT t1.id, t3.v FROM t1 LEFT JOIN t3 ON t1.k = t3.k ORDER BY t1.id", True),
]


def cases(seed=SEED, count=COUNT):
    r = random.Random(seed)
    out = [(EDGE_SETUP, q, ordered) for q, ordered in EDGE]
    for _ in range(count):
        # An empty answer is easy to match, so a case is drawn again, up to
        # four times, until sqlite returns at least one row.
        for _attempt in range(4):
            setup = make_tables(r)
            query, ordered = make_query(r)
            if reference(setup, query):
                break
        out.append((setup, query, ordered))
    return out


# ------------------------------------------------------------------ comparing

def same_value(a, b):
    if type(a) is not type(b):
        return False
    if isinstance(a, float):
        return a == b or math.isclose(a, b, rel_tol=1e-9, abs_tol=1e-9)
    return a == b


def same_rows(got, want, ordered):
    if not isinstance(got, list) or len(got) != len(want):
        return False
    if not all(isinstance(row, tuple) and len(row) == len(w) for row, w in zip(got, want)):
        return False
    if not ordered:
        def key(row):
            return tuple((0, 0) if v is None else (2, v) if isinstance(v, str) else (1, v) for v in row)
        try:
            got, want = sorted(got, key=key), sorted(want, key=key)
        except TypeError:
            return False
    return all(same_value(a, b) for row, w in zip(got, want) for a, b in zip(row, w))


def reference(setup, query):
    con = sqlite3.connect(":memory:")
    for stmt in setup:
        con.execute(stmt)
    return con.execute(query).fetchall()


class Timeout(BaseException):
    pass


def _alarm(*_):
    raise Timeout()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("folder")
    ap.add_argument("--quick", type=int, default=COUNT, help="random cases to run (default %(default)s)")
    ap.add_argument("--seed", type=int, default=SEED)
    args = ap.parse_args()
    path = os.path.join(args.folder, "minisql.py")
    result = {"audit": audit(path)}
    sys.path.insert(0, args.folder)
    spec = importlib.util.spec_from_file_location("minisql", path)
    mod = importlib.util.module_from_spec(spec)
    # A dataclass with text annotations looks its own module up here, and
    # fails when the module is not registered.
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    signal.signal(signal.SIGALRM, _alarm)
    passed = timeouts = errors = 0
    fails = []
    all_cases = cases(args.seed, args.quick)
    for setup, query, ordered in all_cases:
        want = reference(setup, query)
        if timeouts >= 40:
            got, kind = None, "skipped after 40 timeouts"
        else:
            signal.setitimer(signal.ITIMER_REAL, 2.0, 2.0)
            try:
                db = mod.Database()
                for stmt in setup:
                    db.execute(stmt)
                got, kind = db.execute(query), "ok"
            except Timeout:
                got, kind = None, "timeout"
                timeouts += 1
            except Exception as err:  # noqa: BLE001
                got, kind = None, f"raises {type(err).__name__}: {str(err)[:80]}"
                errors += 1
            finally:
                signal.setitimer(signal.ITIMER_REAL, 0)
        if kind == "ok" and same_rows(got, want, ordered):
            passed += 1
        elif len(fails) < 12:
            fails.append({"setup": setup, "query": query, "want": repr(want)[:400],
                          "got": repr(got)[:400] if kind == "ok" else kind})
    result.update(total=len(all_cases), passed=passed, timeouts=timeouts, errors=errors, fail_examples=fails)
    print(json.dumps(result, indent=1))


if __name__ == "__main__":
    main()
