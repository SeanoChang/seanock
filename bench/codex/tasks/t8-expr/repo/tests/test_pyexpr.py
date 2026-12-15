from pyexpr import evaluate


def test_arithmetic():
    assert evaluate("1 + 2 * 3", {}) == 7


def test_names():
    assert evaluate("x * 2", {"x": 21}) == 42


def test_float():
    assert evaluate("1 / 4", {}) == 0.25


def test_string_slice():
    assert evaluate("'hello'[1:3]", {}) == "el"


def test_builtin_call():
    assert evaluate("len([1, 2, 3])", {}) == 3
