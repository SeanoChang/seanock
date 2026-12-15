r"""minire: a small regular-expression engine that does not use `re`.

    search(pattern: str, text: str) -> tuple | None

Contract
--------
`search` returns what Python 3.12's `re.search(pattern, text)` finds, in this
shape:

    ((start, end), (g1, g2, ...))

- `(start, end)` is the span of the whole match: `m.span()`.
- There is one `g` for each capturing group of the pattern, in the order of
  their opening brackets. A `g` is `m.span(i)` when group `i` took part in the
  match, and `None` when it did not.
- When `re.search` returns None, `search` returns None.

Example: `search("(a)|(b)", "xb")` returns `((1, 2), (None, (1, 2)))`.

Grammar
-------
Patterns and texts are ASCII. No flags are set. The grader only uses patterns
that this grammar makes and that `re.compile` accepts:

- a literal character, and the escapes `\.` and `\-`
- `.` (any character but a line feed)
- `\d`, `\w`, `\s`
- a class `[...]` or `[^...]` of single characters, ranges such as `a-z`,
  and `\d`, `\w`, `\s`
- the anchors `^`, `$` and `\b`, with the meaning they have in `re` with no
  flags
- groups: capturing `( )` and non-capturing `(?: )`; a group may be empty
- alternation with `|`; a branch may be empty
- a backreference `\1` to `\9`
- one quantifier after a character, an escape, a class or a group:
  `*`, `+`, `?`, `{m}`, `{m,}`, `{m,n}`, each greedy, or lazy with a `?`
  after it

Every detail of `re` counts: which match is found first, what a group holds
after a loop, a loop whose body can match the empty string, `$` before a last
line feed.

Rules
-----
- This file must not import `re`, `regex`, `sre_*`, `fnmatch` or `glob`, and
  must not reach them in another way (`__import__`, `importlib`, `eval`,
  `exec`, a subprocess). Allowed imports: `__future__`, `typing`,
  `dataclasses`, `functools`, `itertools`, `collections`, `enum`, `sys`.
- No single call may take longer than 2 seconds on a text of up to 10
  characters.
"""


def search(pattern, text):
    raise NotImplementedError
