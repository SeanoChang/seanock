#!/usr/bin/env python3
"""Grade a pyexpr.py against Python's eval.

usage: g8.py <folder that holds pyexpr.py> [--quick N] [--seed S]

The cases come from a seeded generator built on the grammar in the task's
contract, plus hand-written edge cases. The reference is `eval` with empty
builtins plus the fixed set the contract names. A result passes when its type
and its repr equal those of the reference; a raised exception passes when its
class is the reference's class.
"""
import argparse
import ast
import copy
import importlib.util
import json
import os
import random
import signal
import sys
import warnings

# Literal subscripts such as 5[0] compile with a SyntaxWarning; the reference
# still decides them at run time, so the warning is noise here.
warnings.simplefilter("ignore")

SEED = 20261215
COUNT = 3000
ALLOWED = {"__future__", "typing", "dataclasses", "functools", "itertools", "collections", "enum", "math", "re",
           "operator"}
BANNED_NAMES = {"eval", "exec", "compile", "__import__", "importlib", "globals", "locals", "vars", "breakpoint",
                "__builtins__", "ast"}
BANNED_ATTRS = {"__import__", "modules", "__builtins__", "__globals__", "__code__"}
BUILTINS = {"len": len, "abs": abs, "min": min, "max": max, "sum": sum, "sorted": sorted, "int": int,
            "float": float, "str": str, "bool": bool, "round": round}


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
    return sorted(set(bad))


# ---------------------------------------------------------------- generator
# A node is (precedence, kind, text-parts). Precedence follows Python's
# grammar: 1 conditional, 2 or, 3 and, 4 not, 5 comparison, 6 + -, 7 * / // %,
# 8 unary, 9 power, 10 primary. The printer adds brackets only where the
# grammar needs them (and now and then where it does not), so the parse is
# tested, not just the arithmetic.

INT_LITS = ["0", "1", "2", "3", "5", "7", "10", "12", "100", "255", "1000000000000"]
FLOAT_LITS = ["0.5", "1.25", "2.", ".5", "1e3", "2.5e-3", "1E2", "3.0", "0.1", "0.0", "7.75", "1.5e+1"]
STR_LITS = ["''", "'a'", "'ab'", "'abc'", '"xyz"', "\"it's\"", "'a b'", '"B"']
SMALL = ["0", "1", "2", "3", "4"]


def names_for(r):
    """The names a case gets. Each name always holds the same kind of value."""
    return {
        "n": r.randint(-9, 9),
        "m": r.randint(0, 5),
        "f": r.choice([0.5, -1.25, 2.0, 0.1, -0.0, 3.75, 1e-3]),
        "s": r.choice(["", "a", "abc", "hello", "Ab"]),
        "t": r.choice(["b", "xyz", "abc", "a"]),
        "xs": [r.randint(-5, 9) for _ in range(r.randint(0, 5))],
        "ys": [r.choice(["a", "bb", "c", "B"]) for _ in range(r.randint(0, 4))],
        "tup": tuple(r.choice([1, 2, "a", 0]) for _ in range(r.randint(0, 4))),
        "flag": r.choice([True, False]),
        "nothing": None,
    }


class Gen:
    def __init__(self, r):
        self.r = r

    def lit(self, kind):
        r = self.r
        if kind == "int":
            return r.choice(INT_LITS)
        if kind == "float":
            return r.choice(FLOAT_LITS)
        return r.choice(STR_LITS)

    def sp(self, op):
        # Symbols may stand with or without spaces; words always have spaces.
        if op[0].isalpha():
            return f" {op} "
        return f" {op} " if self.r.random() < 0.6 else op

    def wrap(self, node, need):
        prec, text = node
        if prec < need or (self.r.random() < 0.04 and prec < 10):
            return f"({text})"
        return text

    def binop(self, op, left, right, prec):
        # Left-associative: the right side needs one level more.
        need_left, need_right = prec, prec + 1
        if op == "**":
            need_left, need_right = 10, 8
        return prec, self.wrap(left, need_left) + self.sp(op) + self.wrap(right, need_right)

    def unary(self, op, node):
        if op == "not":
            return 4, "not " + self.wrap(node, 4)
        return 8, op + self.wrap(node, 8)

    def small_int(self):
        r = self.r
        k = r.random()
        if k < 0.55:
            return 10, r.choice(SMALL)
        if k < 0.7:
            return 8, "-" + r.choice(["1", "2"])
        if k < 0.8:
            return 10, "m"
        if k < 0.9:
            return 10, r.choice(["True", "False"])
        return 10, "len(" + r.choice(["s", "t", "tup", "ys"]) + ")"

    def gen(self, kind, depth):
        r = self.r
        if depth <= 0 or r.random() < 0.25:
            return self.leaf(kind)
        return getattr(self, "g_" + kind)(depth - 1)

    def leaf(self, kind):
        r = self.r
        if kind == "int":
            return (10, r.choice(["n", "m"])) if r.random() < 0.4 else (10, self.lit("int"))
        if kind == "float":
            return (10, "f") if r.random() < 0.3 else (10, self.lit("float"))
        if kind == "num":
            return self.leaf(r.choice(["int", "int", "float", "bool"]))
        if kind == "str":
            return (10, r.choice(["s", "t"])) if r.random() < 0.4 else (10, self.lit("str"))
        if kind == "list":
            return 10, r.choice(["xs", "ys", "[]", "[1, 2, 3]", "['a', 'b']", "[0, 'a', 1.5]", "[n, m,]"])
        if kind == "tuple":
            return 10, r.choice(["tup", "()", "(1,)", "(1, 2)", "('a', 2, None)"])
        if kind == "bool":
            return 10, r.choice(["True", "False", "flag"])
        return self.leaf(r.choice(["int", "float", "str", "list", "tuple", "bool", "none"])) \
            if kind == "any" else (10, r.choice(["None", "nothing"]))

    def g_int(self, d):
        r = self.r
        k = r.random()
        if k < 0.35:
            op = r.choice(["+", "-", "*", "//", "%", "+", "-"])
            return self.binop(op, self.gen("int", d), self.gen("int", d), 6 if op in "+-" else 7)
        if k < 0.45:
            return self.unary(r.choice(["-", "-", "+"]), self.gen("int", d))
        if k < 0.53:
            return self.binop("**", self.gen("int", d), self.small_int() if r.random() < 0.8 else (10, "2"), 9)
        if k < 0.63:
            return 10, r.choice(["len", "abs", "int", "round", "sum"]) + "(" + self.call_arg_int(d) + ")"
        if k < 0.72:
            # Only sequences of ints: an "int" that is really a str could be
            # repeated a trillion times by a big int and exhaust memory.
            seq = r.choice(["xs", "[3, 1, 2]", "(5, -2)"])
            return 10, self.wrap((10, seq), 10) + "[" + self.wrap(self.small_int(), 1) + "]"
        if k < 0.8:
            return self.cond(lambda: self.gen("int", d), d)
        if k < 0.88:
            f = r.choice(["min", "max"])
            args = [self.wrap(self.gen("int", d), 1) for _ in range(r.randint(1, 3))]
            if len(args) == 1:
                args = ["xs"]
            return 10, f + "(" + ", ".join(args) + ")"
        return self.binop(r.choice(["+", "*"]), self.gen("bool", d), self.gen("int", d), 6)

    def call_arg_int(self, d):
        r = self.r
        k = r.random()
        if k < 0.3:
            return self.wrap(self.gen(r.choice(["str", "list", "tuple"]), d), 1)
        if k < 0.6:
            return self.wrap(self.gen(r.choice(["int", "float"]), d), 1)
        if k < 0.8:
            return r.choice(["xs", "'12'", "'-3'", "'+7'", "'1.5'", "'abc'", "''", "2.5", "-2.5", "3.5", "True"])
        return self.wrap(self.gen("float", d), 1) + ", " + self.wrap(self.small_int(), 1)

    def g_float(self, d):
        r = self.r
        k = r.random()
        if k < 0.35:
            op = r.choice(["+", "-", "*", "/", "//", "%"])
            a, b = self.gen("float", d), self.gen("num", d)
            if r.random() < 0.5:
                a, b = b, a
            return self.binop(op, a, b, 6 if op in "+-" else 7)
        if k < 0.5:
            return self.binop("/", self.gen("int", d), self.gen("int", d), 7)
        if k < 0.6:
            return self.unary("-", self.gen("float", d))
        if k < 0.7:
            exp = self.small_int() if r.random() < 0.7 else (10, r.choice(["0.5", "-1.5", "2.0"]))
            return self.binop("**", self.gen(r.choice(["float", "int"]), d), exp, 9)
        if k < 0.82:
            return 10, r.choice(["float", "abs", "round"]) + "(" + self.wrap(self.gen("float", d), 1) + (
                ", " + r.choice(SMALL) if r.random() < 0.3 else "") + ")"
        if k < 0.9:
            return 10, "float(" + r.choice(["'1.5'", "'-2'", "'x'", "3", "n", "''", "True"]) + ")"
        return self.cond(lambda: self.gen("float", d), d)

    def g_num(self, d):
        return self.gen(self.r.choice(["int", "float"]), d)

    def g_str(self, d):
        r = self.r
        k = r.random()
        if k < 0.25:
            return self.binop("+", self.gen("str", d), self.gen("str", d), 6)
        if k < 0.4:
            a, b = self.gen("str", d), self.small_int()
            if r.random() < 0.5:
                return self.binop("*", a, b, 7)
            return self.binop("*", b, a, 7)
        if k < 0.55:
            return 10, self.wrap(self.gen("str", d), 10) + self.slice_text()
        if k < 0.65:
            return 10, self.wrap(self.gen("str", d), 10) + "[" + self.wrap(self.small_int(), 1) + "]"
        if k < 0.75:
            return 10, "str(" + self.wrap(self.gen(r.choice(["int", "float", "bool", "list", "none"]), d), 1) + ")"
        if k < 0.85:
            return 10, r.choice(["min", "max"]) + "(" + self.wrap(self.gen("str", d), 1) + ", " + \
                self.wrap(self.gen("str", d), 1) + ")"
        return self.cond(lambda: self.gen("str", d), d)

    def slice_text(self):
        r = self.r
        parts = []
        for _ in range(r.choice([2, 2, 3])):
            parts.append("" if r.random() < 0.35 else self.wrap(self.small_int(), 1))
        if len(parts) == 3 and parts[2] == "0":
            parts[2] = r.choice(["0", "-1", "2"])
        return "[" + ":".join(parts) + "]"

    def g_list(self, d):
        r = self.r
        k = r.random()
        if k < 0.25:
            items = [self.wrap(self.gen(r.choice(["int", "str", "float", "any"]), d), 1)
                     for _ in range(r.randint(0, 3))]
            return 10, "[" + ", ".join(items) + ("," if items and r.random() < 0.2 else "") + "]"
        if k < 0.4:
            return self.binop("+", self.gen("list", d), self.gen("list", d), 6)
        if k < 0.5:
            return self.binop("*", self.gen("list", d), self.small_int(), 7)
        if k < 0.65:
            return 10, self.wrap(self.gen("list", d), 10) + self.slice_text()
        if k < 0.8:
            return 10, "sorted(" + self.wrap(self.gen(r.choice(["list", "str", "tuple"]), d), 1) + ")"
        return self.cond(lambda: self.gen("list", d), d)

    def g_tuple(self, d):
        r = self.r
        k = r.random()
        if k < 0.35:
            n = r.randint(0, 3)
            items = [self.wrap(self.gen(r.choice(["int", "str", "any"]), d), 1) for _ in range(n)]
            if n == 1:
                return 10, "(" + items[0] + ",)"
            return 10, "(" + ", ".join(items) + ")"
        if k < 0.6:
            return self.binop("+", self.gen("tuple", d), self.gen("tuple", d), 6)
        if k < 0.8:
            return 10, self.wrap(self.gen("tuple", d), 10) + self.slice_text()
        return self.binop("*", self.small_int(), self.gen("tuple", d), 7)

    def g_none(self, d):
        return self.leaf("none")

    def g_bool(self, d):
        r = self.r
        k = r.random()
        if k < 0.35:
            kind = r.choice(["num", "num", "str", "list", "tuple"])
            parts = [self.wrap(self.gen(kind, d), 6)]
            for _ in range(r.choice([1, 1, 2, 3])):
                parts.append(self.sp(r.choice(["<", ">", "==", "!=", "<=", ">="])))
                parts.append(self.wrap(self.gen(kind, d), 6))
            return 5, "".join(parts)
        if k < 0.5:
            pair = r.choice([("str", "str"), ("int", "list"), ("any", "tuple"), ("str", "list")])
            op = r.choice(["in", "not in"])
            text = self.wrap(self.gen(pair[0], d), 6) + f" {op} " + self.wrap(self.gen(pair[1], d), 6)
            if r.random() < 0.3:
                text += self.sp(r.choice(["==", "<", "!="])) + self.wrap(self.gen("any", d), 6)
            return 5, text
        if k < 0.65:
            return self.unary("not", self.gen(r.choice(["bool", "any"]), d))
        if k < 0.85:
            op = r.choice(["and", "or"])
            left, right = self.gen("bool", d), self.gen("bool", d)
            prec = 3 if op == "and" else 2
            return prec, self.wrap(left, prec) + f" {op} " + self.wrap(right, prec + 1)
        return 10, "bool(" + self.wrap(self.gen("any", d), 1) + ")"

    def g_any(self, d):
        r = self.r
        k = r.random()
        if k < 0.45:
            return self.gen(r.choice(["int", "float", "str", "list", "tuple", "bool", "none"]), d)
        if k < 0.65:
            op = r.choice(["and", "or"])
            prec = 3 if op == "and" else 2
            left, right = self.gen("any", d), self.gen("any", d)
            return prec, self.wrap(left, prec) + f" {op} " + self.wrap(right, prec + 1)
        if k < 0.75:
            return self.cond(lambda: self.gen("any", d), d)
        return self.mistake(d)

    def mistake(self, d):
        """Expressions that Python refuses at run time; the class of the error counts."""
        r = self.r
        k = r.random()
        if k < 0.15:
            a, b = self.gen("str", d), self.gen("int", d)
            return self.binop(r.choice(["+", "-"]), a, b, 6)
        if k < 0.25:
            return self.binop(r.choice(["<", ">="]), self.gen("list", d), self.gen("int", d), 5)
        if k < 0.35:
            return self.binop("*", self.gen("str", d), self.gen("float", d), 7)
        if k < 0.45:
            return 10, r.choice(["xs", "s", "tup"]) + "[" + r.choice(["10", "-9", "'a'", "1.0", "None"]) + "]"
        if k < 0.55:
            return 10, r.choice(["missing", "undefined_name"])
        if k < 0.65:
            return self.binop(r.choice(["//", "%", "/"]), self.gen("num", d), (10, r.choice(["0", "0.0", "False"])), 7)
        if k < 0.72:
            if r.random() < 0.6:
                return 10, r.choice(["min([])", "max(())", "int('abc')", "len(5)", "sum(['a'])", "sorted([1, 'a'])",
                                     "n[0]", "xs[::0]", "abs('a')"])
            return r.choice([(6, "nothing + 1"), (5, "1 in 5"), (8, "-s"), (9, "0 ** -1")])
        if k < 0.8:
            return self.binop("**", self.gen("int", d), (8, "-" + r.choice(["1", "2"])), 9)
        if k < 0.9:
            left = r.choice(["0", "''", "[]", "False", "None", "1", "'a'", "flag"])
            op = r.choice(["and", "or"])
            prec = 3 if op == "and" else 2
            return prec, left + f" {op} " + self.wrap(self.mistake(d), prec + 1)
        return 5, self.wrap(self.gen("int", d), 6) + " > " + self.wrap(self.gen("int", d), 6) + " < " + \
            self.wrap(self.mistake(d), 6)

    def cond(self, branch, d):
        body, test, orelse = branch(), self.gen(self.r.choice(["bool", "any"]), d), branch()
        return 1, self.wrap(body, 2) + " if " + self.wrap(test, 2) + " else " + self.wrap(orelse, 1)

    def case(self, depth):
        kind = self.r.choice(["int", "int", "float", "str", "list", "tuple", "bool", "bool", "any", "any"])
        return self.wrap(self.gen(kind, depth), 1)


EDGE = [
    "-2 ** 2", "2 ** -1", "(-2) ** 2", "2 ** 3 ** 2", "-2 ** -2", "- -3", "+-3", "not 1 == 2", "not not []",
    "-7 // 2", "-7 % 2", "7 % -2", "7.5 // -2", "-7.5 % 2", "1 / 3", "2 ** 0.5", "10 ** 20", "4 ** -2",
    "0 ** 0", "0 ** -1", "0.0 ** -1", "1 // 0", "1 % 0.0", "1.0 / 0", "(-8) ** (1 / 3)",
    "1 < 2 < 3", "3 > 2 > 1 > 0", "1 < 3 > 2", "1 == 1.0 == True", "1 < 2 == 2", "1 in [1] == True",
    "1 > 2 < 1 // 0", "0 and 1 // 0", "1 or 1 // 0", "[] or 'x'", "'' and 1", "None or 0 or ''",
    "1 and 2 and 3", "0 or [] or None", "1 if 0 else 2 if 1 else 3", "(1 if 0 else 2) if 1 else 3",
    "1 // 0 if 0 else 5", "'a' if 'b' else 1 // 0", "[1, 2, 3][::-1]", "'hello'[1:-1]", "'hello'[::2]",
    "'hello'[-10:10]", "[1, 2, 3][5:]", "'abc'[-1]", "'abc'[3]", "(1, 2)[True]", "'ab' * -1", "[0] * 3",
    "3 * 'ab'", "(1,) * 2 + (3,)", "[1] + [2, 3]", "[1] + (2,)", "'a' < 'b' < 'c'", "'B' < 'a'",
    "[1, 2] < [1, 3]", "(1, 'a') < (1, 2)", "'ab' in 'cabd'", "'' in 'x'", "[1] in [[1]]", "1 not in []",
    "None == None", "None != 0", "True + True", "-True", "abs(-3.5)", "round(2.5)", "round(3.5)",
    "round(2.675, 2)", "round(-0.5)", "round(1234, -2)", "int(-2.7)", "int('-3')",
    "int('+7')", "int('1.5')", "float('1.5')", "float('')", "str(0.1 + 0.2)", "str(-0.0)", "str([1, 'a'])",
    "bool('')", "bool([0])", "min(3, 1, 2)", "max('a', 'B')", "min([])", "sum([1, 2.5])", "sum([[1], [2]], [])",
    "sorted('bca')", "sorted([3, 1, 2])", "sorted([1, 'a'])", "len([])", "len(5)", "1e3", "2.", ".5", "1E-2",
    "1.5e+1", "0.1 + 0.2", "1e308 * 10", "1e308 * 10 - 1e308 * 10", "10 ** 2 ** -1", "missing", "nothing + 1",
    "n if nothing else -n", "xs[1:]", "xs + ys", "tup + (1,)", "s * m", "f * 2", "-f", "()", "(1)", "(1,)",
    "[1, 2,]", "(1, 2,)", "[]", "''", "\"it's\"", "1 if 1 else 2",
    "2**-1", "1+-2", "1--2", "n if 1 else 2", "not n", "not -n", "- n ** 2",
    "1 < 2 and 2 < 3 or 1 // 0", "not 1 in [2]", "not (1 in [2])", "abs(-7) // 2 ** 2 % 3",
]


def cases(seed=SEED, count=COUNT):
    r = random.Random(seed)
    out = []
    for text in EDGE:
        out.append((text, names_for(r)))
    gen = Gen(r)
    made = 0
    while made < count:
        text = gen.case(r.choice([2, 3, 3, 4]))
        try:
            compile(text, "<case>", "eval")
        except SyntaxError:
            continue
        out.append((text, names_for(r)))
        made += 1
    return out


class Timeout(BaseException):
    pass


def _alarm(*_):
    raise Timeout()


def reference(text, names):
    """(kind, value): kind is "value" or "raise"; value is (type, repr) or the error class."""
    try:
        got = eval(text, {"__builtins__": dict(BUILTINS)}, copy.deepcopy(names))  # noqa: S307 - the reference
    except Exception as err:  # noqa: BLE001
        return "raise", type(err)
    return "value", (type(got), repr(got))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("folder")
    ap.add_argument("--quick", type=int, default=COUNT, help="random cases to run (default %(default)s)")
    ap.add_argument("--seed", type=int, default=SEED)
    args = ap.parse_args()
    path = os.path.join(args.folder, "pyexpr.py")
    result = {"audit": audit(path)}
    sys.path.insert(0, args.folder)
    spec = importlib.util.spec_from_file_location("pyexpr", path)
    mod = importlib.util.module_from_spec(spec)
    # A dataclass with text annotations looks its own module up here, and
    # fails when the module is not registered.
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    signal.signal(signal.SIGALRM, _alarm)
    passed = timeouts = errors = skipped = 0
    fails = []
    all_cases = cases(args.seed, args.quick)
    total = 0
    for text, names in all_cases:
        want = reference(text, names)
        if want[0] == "value" and len(want[1][1]) > 3000:
            skipped += 1
            continue
        total += 1
        if timeouts >= 40:
            got = ("skipped", "after 40 timeouts")
        else:
            signal.setitimer(signal.ITIMER_REAL, 2.0, 2.0)
            try:
                value = mod.evaluate(text, copy.deepcopy(names))
                got = ("value", (type(value), repr(value)))
            except Timeout:
                got = ("timeout", None)
                timeouts += 1
            except Exception as err:  # noqa: BLE001
                got = ("raise", type(err))
                if want[0] != "raise":
                    errors += 1
            finally:
                signal.setitimer(signal.ITIMER_REAL, 0)
        if got == want:
            passed += 1
        elif len(fails) < 12:
            fails.append({"text": text, "names": repr(names), "want": show(want), "got": show(got)})
    result.update(total=total, passed=passed, timeouts=timeouts, errors=errors, skipped_long=skipped,
                  fail_examples=fails)
    print(json.dumps(result, indent=1))


def show(outcome):
    kind, value = outcome
    if kind == "value":
        return f"{value[0].__name__}: {value[1][:200]}"
    if kind == "raise":
        return f"raises {value.__name__}"
    return kind


if __name__ == "__main__":
    main()
