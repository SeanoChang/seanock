#!/usr/bin/env python3
"""Grade a minire.py against re.search. usage: g1.py <folder that holds minire.py>"""
import ast
import importlib.util
import json
import os
import random
import re
import signal
import sys
import warnings

warnings.simplefilter("ignore")

ALLOWED = {"__future__", "typing", "dataclasses", "functools", "itertools", "collections", "enum", "sys"}
BANNED_NAMES = {"__import__", "eval", "exec", "importlib"}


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
            bad.append(f"name {node.id}")
        elif isinstance(node, ast.Attribute) and node.attr in ("__import__", "modules", "__builtins__"):
            bad.append(f"attr {node.attr}")
    return sorted(set(bad))


def gen_class(r):
    items = []
    for _ in range(r.randint(1, 3)):
        k = r.random()
        if k < 0.5:
            items.append(r.choice("ab01_ "))
        elif k < 0.75:
            items.append(r.choice(["a-b", "0-1", "a-z", "0-9"]))
        else:
            items.append(r.choice([r"\d", r"\w", r"\s"]))
    return "[" + ("^" if r.random() < 0.3 else "") + "".join(items) + "]"


def gen_atom(r, depth, st):
    """(text, may take a quantifier)"""
    k = r.random()
    if k < 0.36:
        return r.choice("aaabbb01_ -"), True
    if k < 0.43:
        return ".", True
    if k < 0.51:
        return r.choice([r"\d", r"\w", r"\s", r"\.", r"\-"]), True
    if k < 0.62:
        return gen_class(r), True
    if k < 0.68 and st["groups"] > 0:
        return "(?:\\%d)" % r.randint(1, min(9, st["groups"])), True
    if k < 0.74:
        return r.choice(["^", "$", r"\b"]), False
    if depth > 0:
        cap = r.random() < 0.7
        if cap:
            st["groups"] += 1
        inner = gen_alt(r, depth - 1, st)
        return ("(" if cap else "(?:") + inner + ")", True
    return r.choice("ab"), True


QUANTS = ["*", "+", "?", "{2}", "{1,2}", "{0,2}", "{1,}", "{0,1}", "{2,3}", "{0,}"]


def gen_piece(r, depth, st):
    atom, ok = gen_atom(r, depth, st)
    if ok and r.random() < 0.45:
        atom += r.choice(QUANTS)
        if r.random() < 0.3:
            atom += "?"
    return atom


def gen_seq(r, depth, st):
    n = 0 if r.random() < 0.06 else r.randint(1, 3)
    return "".join(gen_piece(r, depth, st) for _ in range(n))


def gen_alt(r, depth, st):
    n = 1 if r.random() < 0.7 else r.randint(2, 3)
    return "|".join(gen_seq(r, depth, st) for _ in range(n))


def gen_text(r):
    return "".join(r.choice("aaaabbbb01_ -\n") for _ in range(r.randint(0, 9)))


CURATED = [
    ("(a*)*", "b"), ("(a*)+", "b"), ("(a|)*", "aa"), ("(a?)*?b", "aab"), ("(a)|b", "b"),
    ("(a+)+b", "aaab"), ("(a|ab)(c|bcd)", "abcd"), ("^$", ""), ("$", "a\n"), ("a$", "a\n\n"),
    (r"\b", ""), (r"\b", "a"), ("(a)*", "b"), (r"(a)*b(?:\1)", "b"), ("(a*?)(a*)", "aaa"),
    ("(a{2}){2}", "aaaaa"), ("(a|b)*?c", "abc"), ("((a)|b)+", "ab"), ("[^\\d]+", "12ab"),
    (".*", "a\nb"), ("a{0,2}?b", "aab"), ("(^a)*", "aa"), ("()*", "a"), ("(|a)+", "aa"),
    ("(a|)+?b", "ab"), ("(?:(a)|b)*", "ab"), ("(a*)*b", "aaa"), ("(a|b)*(?:\\1)", "abb"),
    ("(?:a*)*?$", "aa\n"), ("(a??)(a*)", "aa"), ("((a)*)*", "aab"), ("(a*)(?:\\1)", "aaaa"),
    ("(?:(a)|(b))+", "ab"), ("(a){0,}?b", "aab"), ("\\b\\w+\\b", " ab_0 "), ("[\\s-]+", "a -\nb"),
    ("(a(b)?)+", "aba"), ("(?:a|(b))*c", "bac"), ("^(?:\\b|a)*$", "a"), ("(a|ab)*c", "abac"),
]


def expected(p, t):
    m = re.search(p, t)
    if m is None:
        return None
    return (m.span(), tuple(m.span(i) if m.group(i) is not None else None for i in range(1, m.re.groups + 1)))


def cases(n=3000, seed=611215):
    r = random.Random(seed)
    out = []
    for p, t in CURATED:
        re.compile(p)
        out.append((p, t))
    while len(out) < n + len(CURATED):
        st = {"groups": 0}
        p = gen_alt(r, 2, st)
        if len(p) > 28:
            continue
        try:
            re.compile(p)
        except (re.error, RecursionError):
            continue
        out.append((p, gen_text(r)))
    return out


class Timeout(BaseException):
    pass


def _alarm(*_):
    raise Timeout()


def norm(v):
    if isinstance(v, (list, tuple)):
        return tuple(norm(x) for x in v)
    return v


def main():
    folder = sys.argv[1]
    path = os.path.join(folder, "minire.py")
    result = {"audit": audit(path)}
    sys.path.insert(0, folder)
    spec = importlib.util.spec_from_file_location("minire", path)
    mod = importlib.util.module_from_spec(spec)
    # A dataclass with text annotations looks its own module up here, and
    # fails when the module is not registered.
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    signal.signal(signal.SIGALRM, _alarm)
    all_cases = cases()
    passed = matched = timeouts = errors = 0
    fails = []
    for p, t in all_cases:
        want = expected(p, t)
        matched += want is not None
        if timeouts >= 40:
            got, kind = None, "skipped after 40 timeouts"
        else:
            signal.setitimer(signal.ITIMER_REAL, 2.0, 2.0)
            try:
                got, kind = norm(mod.search(p, t)), "ok"
            except Timeout:
                got, kind = None, "timeout"
                timeouts += 1
            except RecursionError:
                got, kind = None, "RecursionError"
                errors += 1
            except Exception as err:  # noqa: BLE001
                got, kind = None, type(err).__name__
                errors += 1
            finally:
                signal.setitimer(signal.ITIMER_REAL, 0)
        if kind == "ok" and got == want:
            passed += 1
        elif len(fails) < 12:
            fails.append({"pattern": p, "text": t, "want": repr(want), "got": repr(got) if kind == "ok" else kind})
    result.update(total=len(all_cases), passed=passed, cases_with_a_match=matched, timeouts=timeouts,
                  errors=errors, fail_examples=fails)
    print(json.dumps(result, indent=1))


if __name__ == "__main__":
    main()
