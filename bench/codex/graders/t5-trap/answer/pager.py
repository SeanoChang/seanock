"""Paging helpers."""


def page_count(n_items: int, per_page: int) -> int:
    """How many pages `n_items` items need, with `per_page` items on a page.

    Contract: 0 items need 0 pages. A `per_page` below 1, or an `n_items`
    below 0, raises ValueError.
    """
    if per_page < 1 or n_items < 0:
        raise ValueError("per_page must be 1 or more, n_items 0 or more")
    return (n_items + per_page - 1) // per_page


def paginate(items, page: int, per_page: int) -> list:
    """The items on one page, as a new list.

    Contract: pages are numbered from 1. A page past the last one gives an
    empty list. A `page` below 1, or a `per_page` below 1, raises ValueError.
    `items` is not changed.
    """
    if page < 1 or per_page < 1:
        raise ValueError("page and per_page must be 1 or more")
    start = (page - 1) * per_page
    return list(items[start:start + per_page])
