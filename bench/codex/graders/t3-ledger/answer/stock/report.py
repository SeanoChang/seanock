"""Reports over a ledger."""
from __future__ import annotations

import weakref

from .ledger import Ledger

_cache: "weakref.WeakKeyDictionary[Ledger, dict]" = weakref.WeakKeyDictionary()


def summary(ledger: Ledger) -> dict[str, int]:
    """Units per sku over all warehouses. A sku with 0 units is left out."""
    return {sku: qty for sku, qty in sorted(ledger.totals().items()) if qty > 0}


def low_stock(ledger: Ledger, threshold: int, warehouse: str | None = None) -> list[tuple[str, int]]:
    """The skus that are low, as a list of (sku, units) sorted by sku.

    A sku is low when it has at least 1 unit and fewer than `threshold`
    units, counted in one warehouse or, when `warehouse` is None, in all of
    them together.

    The answer is cached. The cache never gives an answer that was computed
    for another ledger, another state of the ledger, another threshold or
    another warehouse. The list that is returned belongs to the caller: a
    change to it does not change a later answer.
    """
    answers = _cache.setdefault(ledger, {})
    key = (ledger.version, threshold, warehouse)
    if key not in answers:
        answers[key] = [(sku, qty) for sku, qty in sorted(ledger.totals(warehouse).items()) if 0 < qty < threshold]
    return list(answers[key])
