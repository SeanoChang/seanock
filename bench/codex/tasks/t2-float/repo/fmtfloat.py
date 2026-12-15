"""fmtfloat: turn a float into text without Python's own float formatting.

    shortest(x) -> str         the same text as repr(x)
    fixed(x, digits) -> str    the same text as format(x, ".<digits>f")
    sci(x, digits) -> str      the same text as format(x, ".<digits>e")

`x` is any Python float: zero and minus zero, subnormal numbers, the largest
and the smallest float, the infinities and NaN. `digits` is an integer from 0
to 30.

Rules
-----
The digits must come from your own arithmetic on the exact value of `x`.

- Not allowed anywhere in this file: `repr`, `format`, `ascii`, an f-string,
  `%` formatting, `str.format`, `float.hex`, the `decimal` module, and `str()`
  or `float()` on anything but an `int`. So Python makes no text from a float
  and reads no float from text.
- Allowed: `x.as_integer_ratio()`, the `math` module, `fractions.Fraction`,
  integer arithmetic, `int(x)`, `str()` on an `int`.
- Allowed imports: `__future__`, `typing`, `math`, `fractions`, `functools`,
  `sys`.
- No single call may take longer than 2 seconds.
"""


def shortest(x):
    raise NotImplementedError


def fixed(x, digits):
    raise NotImplementedError


def sci(x, digits):
    raise NotImplementedError
