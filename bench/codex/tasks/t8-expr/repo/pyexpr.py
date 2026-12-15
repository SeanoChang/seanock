r"""pyexpr: evaluate a small subset of Python expressions without `eval`.

    evaluate(text: str, names: dict) -> object

Contract
--------
`evaluate(text, names)` gives what Python 3.12 gives for

    eval(text, {"__builtins__": BUILTINS}, names)

where BUILTINS holds exactly these eleven functions: `len`, `abs`, `min`,
`max`, `sum`, `sorted`, `int`, `float`, `str`, `bool`, `round`.

- When eval returns a value, `evaluate` returns a value of the same type with
  the same `repr`. So `1` and `True` differ, `1.0` and `1` differ, and
  `[1, 2]` and `(1, 2)` differ.
- When eval raises, `evaluate` raises an exception of the same class
  (`TypeError`, `ZeroDivisionError`, `IndexError`, `ValueError`, `NameError`,
  `OverflowError`, ...). The message does not count.
- `names` maps a name to an int, float, str, bool, None, or a list or tuple of
  those. `evaluate` must not change `names` or the values in it.

Grammar
-------
The text is ASCII. Tokens may be separated by spaces. The grader only sends
texts that this grammar makes and that Python compiles:

- an int literal: decimal digits, unbounded (`1000000000000` is an int);
- a float literal: `1.5`, `2.`, `.5`, `1e3`, `2.5e-3`, `1E2`, `1.5e+1`;
- a str literal in '...' or "...", with no backslash and no line break in it;
- `True`, `False`, `None`;
- a list `[a, b]` and a tuple `(a, b)`, `(a,)`, `()`; a trailing comma is
  allowed; `(a)` is just `a` in brackets;
- a name: a key of `names`, or one of the eleven builtins called with `( )`;
  any other name raises NameError; a key of `names` wins over a builtin;
- arithmetic: `+`, `-`, `*`, `/`, `//`, `%`, `**`, unary `-` and `+`;
- comparisons: `<`, `>`, `==`, `!=`, `<=`, `>=`, `in`, `not in`, in chains
  such as `a < b < c`;
- `and`, `or`, `not`;
- the conditional expression `a if c else b`;
- indexing `x[i]` and slicing `x[a:b]`, `x[a:b:c]`, with any part left out;
- a call `f(a, b, ...)` of a builtin, with positional arguments only.

Every rule of Python counts, among them:

- Precedence, from loosest to tightest: `if else`, `or`, `and`, `not`,
  comparisons, `+ -`, `* / // %`, unary `- +`, `**`, then indexing, slicing
  and calls. `**` groups from the right, and binds tighter than a unary
  minus on its left but not on its right: `-2 ** 2` is -4 and `2 ** -1` is
  0.5. `not a == b` is `not (a == b)`.
- Arithmetic is Python's: `//` floors and `%` takes the sign of the right
  side (`-7 // 2` is -4, `-7 % 2` is 1); `/` always gives a float; an int to
  a negative int power gives a float; int and float mix to float; bool acts as
  the int 0 or 1 in arithmetic; division or modulo by zero raises
  ZeroDivisionError; a float result that is too large raises OverflowError.
- `a < b < c` means `a < b and b < c`, but `b` is evaluated once, and `c` is
  not evaluated when `a < b` is false.
- `and` and `or` return one of their operands, not a bool, and do not
  evaluate the right side when the left side decides: `0 and 1 // 0` is 0.
- `a if c else b` evaluates only the branch it returns.
- Operands are evaluated from left to right, so the first error met is the
  one raised: `[missing, 1 // 0]` raises NameError.
- `+` and `*` join and repeat strings, lists and tuples; a sequence times a
  negative int is empty; mixing kinds raises TypeError.
- Indexing and slicing follow Python, with negative indexes and steps; an
  index out of range raises IndexError; a slice step of 0 raises ValueError.
- The builtins are Python's own, with Python's errors (`min([])` raises
  ValueError, `int('1.5')` raises ValueError, `len(5)` raises TypeError).

Rules
-----
- This file must not use `eval`, `exec` or `compile`, and must not import
  `ast`, `tokenize` or any module that parses Python for you. It must not
  reach them in another way (`__import__`, `importlib`, `__builtins__`,
  `globals()`, `sys.modules`). Allowed imports: `__future__`, `typing`,
  `dataclasses`, `functools`, `itertools`, `collections`, `enum`, `math`,
  `re`, `operator`.
- Calling the eleven builtins and using Python's operators on values is
  allowed: the task is to read the text and evaluate it in the right order.
- No single call may take longer than 2 seconds.
"""


def evaluate(text, names):
    raise NotImplementedError
