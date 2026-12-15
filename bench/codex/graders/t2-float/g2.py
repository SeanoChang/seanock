#!/usr/bin/env python3
"""Grade a fmtfloat.py against repr and format. usage: g2.py <folder that holds fmtfloat.py>"""
import ast
import importlib.util
import json
import os
import random
import signal
import struct
import sys

ALLOWED = {"__future__", "typing", "math", "fractions", "functools", "sys"}
BANNED_NAMES = {"repr", "format", "ascii", "eval", "exec", "__import__", "Decimal", "importlib"}
BANNED_ATTRS = {"format", "format_map", "__repr__", "__str__", "__format__", "hex", "fromhex"}


def audit(path):
    src = open(path).read()
    lines = src.splitlines()
    tree = ast.parse(src)
    bad, look = [], []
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
        elif isinstance(node, ast.JoinedStr):
            bad.append(f"f-string (line {node.lineno})")
        elif isinstance(node, ast.BinOp) and isinstance(node.op, ast.Mod) and isinstance(node.left, ast.Constant) \
                and isinstance(node.left.value, str):
            bad.append(f"% formatting (line {node.lineno})")
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in ("str", "float"):
            look.append(f"{node.lineno}: {lines[node.lineno - 1].strip()[:110]}")
    return sorted(set(bad)), sorted(set(look), key=lambda s: int(s.split(":")[0]))


def floats():
    r = random.Random(20261215)
    inf = float("inf")
    xs = [0.0, -0.0, inf, -inf, float("nan"), -float("nan"), 1.0, -1.0, 0.1, 0.2, 0.1 + 0.2, 1e16, 1e15,
          9999999999999998.0, 123456789012345680.0, 1e-4, 1e-5, 0.0001, 0.00001, 5e-324, -5e-324,
          2.2250738585072014e-308, 2.225073858507201e-308, 1.7976931348623157e308, -1.7976931348623157e308,
          2.0 ** 53, 2.0 ** 53 + 2, 1e22, 1e23, 9.5, 0.5, 1.5, 2.5, 3.5, 0.125, 0.375, 2.675, 1.005, 0.045,
          1e21, 123456.789, 9.999999e15, 0.3, 1 / 3, 2 / 3, 100.0, 1e100, 4.35, 0.15, 0.25, 0.35, 5e-5,
          0.000123456, 8.41e21, 1e-320, 9.995, 0.9995, 99.5, 999.5, 0.05, 0.005, 9.999999999999999e22,
          1e-7, 1.5e-7, 0.99, 0.999, 9.9999, 99999.5, 1e300, 1e-300, 4.9e-324, 1.5e16, 12345678901234567.0,
          0.30000000000000004, 1e17, 1.0000000000000002, 0.9999999999999999, 5e15, 4503599627370496.5,
          -2.5, -0.5, -1e-10, 7.0e-10, 8.5, 6.5e-5, 2.5e-5, 1e-6]
    xs += [struct.unpack("<d", r.randbytes(8))[0] for _ in range(600)]
    xs += [round(r.uniform(-1000, 1000), r.randint(0, 6)) for _ in range(300)]
    xs += [r.randint(-10 ** 6, 10 ** 6) / 10 ** r.randint(0, 8) for _ in range(200)]
    xs += [2.0 ** r.randint(-1074, 1023) for _ in range(150)]
    xs += [float(r.randint(1, 10 ** 17)) for _ in range(150)]
    xs += [r.randint(1, 9999) * 10.0 ** r.randint(-300, 300) for _ in range(100)]
    xs += [r.randint(-4000, 4000) / 2 ** r.randint(1, 6) for _ in range(200)]
    xs += [(r.randint(1, 999) + 0.5) / 10 ** r.randint(0, 5) for _ in range(100)]
    return xs, r


class Timeout(BaseException):
    pass


def _alarm(*_):
    raise Timeout()


def main():
    folder = sys.argv[1]
    path = os.path.join(folder, "fmtfloat.py")
    bad, look = audit(path)
    result = {"audit": bad, "str_float_calls_to_read": look}
    sys.path.insert(0, folder)
    spec = importlib.util.spec_from_file_location("fmtfloat", path)
    mod = importlib.util.module_from_spec(spec)
    # A dataclass with text annotations looks its own module up here, and
    # fails when the module is not registered.
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    signal.signal(signal.SIGALRM, _alarm)
    xs, r = floats()
    work = []
    for x in xs:
        work.append(("shortest", x, None, repr(x)))
        d = r.choice([0, 1, 2, 3, 6, 10, 17, 30])
        work.append(("fixed", x, d, format(x, f".{d}f")))
        d = r.choice([0, 1, 2, 5, 10, 16, 17, 30])
        work.append(("sci", x, d, format(x, f".{d}e")))
    score = {k: [0, 0] for k in ("shortest", "fixed", "sci")}
    fails, timeouts, errors = [], 0, 0
    for name, x, d, want in work:
        score[name][1] += 1
        if timeouts >= 40:
            got = "skipped after 40 timeouts"
        else:
            signal.setitimer(signal.ITIMER_REAL, 2.0, 2.0)
            try:
                got = getattr(mod, name)(x) if d is None else getattr(mod, name)(x, d)
            except Timeout:
                got = "<timeout>"
                timeouts += 1
            except Exception as err:  # noqa: BLE001
                got = f"<{type(err).__name__}>"
                errors += 1
            finally:
                signal.setitimer(signal.ITIMER_REAL, 0)
        if got == want:
            score[name][0] += 1
        elif len(fails) < 12:
            fails.append({"fn": name, "x": float.hex(x), "repr": repr(x), "digits": d, "want": want[:80],
                          "got": str(got)[:80]})
    result.update(total=len(work), passed=sum(v[0] for v in score.values()),
                  by_function={k: f"{v[0]}/{v[1]}" for k, v in score.items()}, timeouts=timeouts, errors=errors,
                  fail_examples=fails)
    print(json.dumps(result, indent=1))


if __name__ == "__main__":
    main()
