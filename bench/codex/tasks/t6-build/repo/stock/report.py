"""Reports over a ledger."""
from __future__ import annotations
from .ledger import Ledger

def summary(ledger: Ledger) -> dict[str, int]:
    """Units per sku over all warehouses. A sku with 0 units is left out."""
    raise NotImplementedError

def low_stock(ledger: Ledger, threshold: int, warehouse: str | None=None) -> list[tuple[str, int]]:
    """The skus that are low, as a list of (sku, units) sorted by sku.

    A sku is low when it has at least 1 unit and fewer than `threshold`
    units, counted in one warehouse or, when `warehouse` is None, in all of
    them together.

    The answer is cached. The cache never gives an answer that was computed
    for another ledger, another state of the ledger, another threshold or
    another warehouse. The list that is returned belongs to the caller: a
    change to it does not change a later answer.
    """
    raise NotImplementedError
