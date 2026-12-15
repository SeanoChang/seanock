import pytest

from pager import page_count, paginate


def test_first_page():
    assert paginate([1, 2, 3, 4, 5], 1, 2) == [1, 2]


def test_last_page_is_short():
    assert paginate([1, 2, 3, 4, 5], 3, 2) == [5]


def test_past_the_end():
    assert paginate([1, 2, 3], 9, 2) == []


def test_bad_page():
    with pytest.raises(ValueError):
        paginate([1, 2, 3], 0, 2)


def test_page_count():
    assert page_count(5, 2) == 3
    assert page_count(4, 2) == 2


def test_page_count_of_nothing():
    assert page_count(0, 10) == 1
