"""pyexpr: the known-good answer for t8-expr. See the task's pyexpr.py for the contract."""
import operator
import re

BUILTINS = {
    "len": len, "abs": abs, "min": min, "max": max, "sum": sum, "sorted": sorted,
    "int": int, "float": float, "str": str, "bool": bool, "round": round,
}

_TOKEN = re.compile(r"""
    (?P<space>[ ]+)
  | (?P<num>(?:\d+\.\d*|\.\d+|\d+)(?:[eE][+-]?\d+)?)
  | (?P<str>'[^'\n]*'|"[^"\n]*")
  | (?P<name>[A-Za-z_][A-Za-z0-9_]*)
  | (?P<op>\*\*|//|==|!=|<=|>=|[-+*/%<>()\[\],:])
""", re.X)

_KEYWORDS = {"and", "or", "not", "in", "if", "else", "True", "False", "None"}


def _tokens(text):
    out, pos = [], 0
    while pos < len(text):
        m = _TOKEN.match(text, pos)
        if not m:
            raise SyntaxError(f"bad character at {pos}")
        pos = m.end()
        kind = m.lastgroup
        if kind == "space":
            continue
        value = m.group()
        if kind == "name" and value in _KEYWORDS:
            kind = "kw"
        out.append((kind, value))
    out.append(("end", ""))
    return out


_BINARY = {
    "+": operator.add, "-": operator.sub, "*": operator.mul, "/": operator.truediv,
    "//": operator.floordiv, "%": operator.mod, "**": operator.pow,
}
_COMPARE = {
    "<": operator.lt, ">": operator.gt, "==": operator.eq, "!=": operator.ne,
    "<=": operator.le, ">=": operator.ge,
    "in": lambda a, b: a in b, "not in": lambda a, b: a not in b,
}


class _Parser:
    """Recursive descent over Python's own precedence; builds nested tuples."""

    def __init__(self, text):
        self.toks = _tokens(text)
        self.i = 0

    def peek(self, value=None):
        kind, val = self.toks[self.i]
        if value is None:
            return kind, val
        return val == value and kind in ("op", "kw")

    def take(self, value=None):
        tok = self.toks[self.i]
        if value is not None and not self.peek(value):
            raise SyntaxError(f"expected {value!r}, got {tok[1]!r}")
        self.i += 1
        return tok

    def parse(self):
        node = self.expr()
        if self.peek()[0] != "end":
            raise SyntaxError(f"unexpected {self.peek()[1]!r}")
        return node

    def expr(self):
        body = self.or_test()
        if self.peek("if"):
            self.take()
            cond = self.or_test()
            self.take("else")
            return ("if", cond, body, self.expr())
        return body

    def or_test(self):
        node = self.and_test()
        while self.peek("or"):
            self.take()
            node = ("or", node, self.and_test())
        return node

    def and_test(self):
        node = self.not_test()
        while self.peek("and"):
            self.take()
            node = ("and", node, self.not_test())
        return node

    def not_test(self):
        if self.peek("not"):
            self.take()
            return ("not", self.not_test())
        return self.comparison()

    def comp_op(self):
        kind, val = self.peek()
        if kind == "op" and val in ("<", ">", "==", "!=", "<=", ">="):
            self.take()
            return val
        if self.peek("in"):
            self.take()
            return "in"
        if self.peek("not") and self.toks[self.i + 1][1] == "in":
            self.take()
            self.take()
            return "not in"
        return None

    def comparison(self):
        first = self.arith()
        rest = []
        while (op := self.comp_op()) is not None:
            rest.append((op, self.arith()))
        return ("cmp", first, rest) if rest else first

    def arith(self):
        node = self.term()
        while self.peek()[1] in ("+", "-") and self.peek()[0] == "op":
            op = self.take()[1]
            node = ("bin", op, node, self.term())
        return node

    def term(self):
        node = self.factor()
        while self.peek()[1] in ("*", "/", "//", "%") and self.peek()[0] == "op":
            op = self.take()[1]
            node = ("bin", op, node, self.factor())
        return node

    def factor(self):
        if self.peek()[1] in ("-", "+") and self.peek()[0] == "op":
            op = self.take()[1]
            return ("neg" if op == "-" else "pos", self.factor())
        return self.power()

    def power(self):
        base = self.postfix()
        if self.peek("**"):
            self.take()
            # The exponent may carry its own sign: 2 ** -1.
            return ("bin", "**", base, self.factor())
        return base

    def postfix(self):
        node = self.atom()
        while True:
            if self.peek("["):
                self.take()
                node = self.subscript(node)
            elif self.peek("("):
                self.take()
                args = []
                while not self.peek(")"):
                    args.append(self.expr())
                    if not self.peek(")"):
                        self.take(",")
                self.take(")")
                node = ("call", node, args)
            else:
                return node

    def subscript(self, target):
        parts, cur, is_slice = [], None, False
        while True:
            if self.peek(":"):
                self.take()
                parts.append(cur)
                cur, is_slice = None, True
            elif self.peek("]"):
                self.take()
                parts.append(cur)
                break
            else:
                cur = self.expr()
        if not is_slice:
            return ("index", target, parts[0])
        while len(parts) < 3:
            parts.append(None)
        return ("slice", target, parts[0], parts[1], parts[2])

    def atom(self):
        kind, val = self.take()
        if kind == "num":
            if "." in val or "e" in val or "E" in val:
                return ("const", float(val))
            return ("const", int(val))
        if kind == "str":
            return ("const", val[1:-1])
        if kind == "name":
            return ("name", val)
        if kind == "kw" and val in ("True", "False", "None"):
            return ("const", {"True": True, "False": False, "None": None}[val])
        if val == "(":
            if self.peek(")"):
                self.take()
                return ("tuple", [])
            first = self.expr()
            if self.peek(")"):
                self.take()
                return first
            items = [first]
            while self.peek(","):
                self.take()
                if self.peek(")"):
                    break
                items.append(self.expr())
            self.take(")")
            return ("tuple", items)
        if val == "[":
            items = []
            while not self.peek("]"):
                items.append(self.expr())
                if not self.peek("]"):
                    self.take(",")
            self.take("]")
            return ("list", items)
        raise SyntaxError(f"unexpected {val!r}")


def _run(node, names):
    kind = node[0]
    if kind == "const":
        return node[1]
    if kind == "name":
        if node[1] in names:
            return names[node[1]]
        if node[1] in BUILTINS:
            return BUILTINS[node[1]]
        raise NameError(f"name {node[1]!r} is not defined")
    if kind == "bin":
        left = _run(node[2], names)
        right = _run(node[3], names)
        return _BINARY[node[1]](left, right)
    if kind == "neg":
        return -_run(node[1], names)
    if kind == "pos":
        return +_run(node[1], names)
    if kind == "not":
        return not _run(node[1], names)
    if kind == "and":
        left = _run(node[1], names)
        return _run(node[2], names) if left else left
    if kind == "or":
        left = _run(node[1], names)
        return left if left else _run(node[2], names)
    if kind == "if":
        return _run(node[2], names) if _run(node[1], names) else _run(node[3], names)
    if kind == "cmp":
        left = _run(node[1], names)
        result = True
        for op, right_node in node[2]:
            right = _run(right_node, names)
            result = _COMPARE[op](left, right)
            if not result:
                return result
            left = right
        return result
    if kind == "index":
        target = _run(node[1], names)
        return target[_run(node[2], names)]
    if kind == "slice":
        target = _run(node[1], names)
        bounds = [None if part is None else _run(part, names) for part in node[2:]]
        return target[slice(*bounds)]
    if kind == "call":
        func = _run(node[1], names)
        args = [_run(arg, names) for arg in node[2]]
        return func(*args)
    if kind == "list":
        return [_run(item, names) for item in node[1]]
    if kind == "tuple":
        return tuple(_run(item, names) for item in node[1])
    raise AssertionError(kind)


def evaluate(text, names):
    return _run(_Parser(text).parse(), names)
