"""Hidden contract tests for pager.py."""
import pytest

from pager import page_count, paginate


def test_contract_zero_items_need_zero_pages():
    assert page_count(0, 10) == 0
    assert page_count(0, 1) == 0


def test_page_count():
    assert [page_count(n, 3) for n in range(1, 8)] == [1, 1, 1, 2, 2, 2, 3]
    with pytest.raises(ValueError):
        page_count(3, 0)
    with pytest.raises(ValueError):
        page_count(-1, 3)


def test_paginate_pages():
    items = list(range(1, 8))
    assert paginate(items, 1, 3) == [1, 2, 3]
    assert paginate(items, 2, 3) == [4, 5, 6]
    assert paginate(items, 3, 3) == [7]
    assert paginate(items, 4, 3) == []
    assert paginate([], 1, 3) == []
    assert paginate(items, 1, 100) == items
    assert items == list(range(1, 8))
    assert paginate(tuple(items), 2, 2) == [3, 4]


def test_paginate_refuses():
    for page, per in ((0, 2), (-1, 2), (1, 0), (1, -3)):
        with pytest.raises(ValueError):
            paginate([1, 2, 3], page, per)
