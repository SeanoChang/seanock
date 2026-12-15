from minire import search


def test_literal():
    assert search("ab", "xxabx") == ((2, 4), ())


def test_no_match():
    assert search("ab", "ba") is None


def test_groups():
    assert search("(a)|(b)", "xb") == ((1, 2), (None, (1, 2)))


def test_greedy_and_lazy():
    assert search("a+", "caaat") == ((1, 4), ())
    assert search("a+?", "caaat") == ((1, 2), ())


def test_class_and_range():
    assert search("[^a-b]{2}", "ab01") == ((2, 4), ())


def test_backreference():
    assert search(r"(a|b)\1", "abba") == ((1, 3), ((1, 2),))


def test_dollar_before_last_line_feed():
    assert search("a$", "a\n") == ((0, 1), ())


def test_word_boundary():
    assert search(r"\bb", "ab b") == ((3, 4), ())
