"""The stock ledger."""
from __future__ import annotations
from .events import Event

class InsufficientStock(Exception):
    """An event would take a warehouse below zero units of a sku."""

class Ledger:
    """Units of each sku in each warehouse, and the events that led there.

    Contract:
    - `apply(event)` changes the stock and adds the event to the history, or
      it raises and changes nothing. OUT, MOVE and a negative ADJ raise
      InsufficientStock when the warehouse holds fewer units than they take.
    - `version` is an integer. It has a new value after each `apply` that
      did not raise and after each `restore`. Two different states of one
      ledger never have the same version.
    - `snapshot()` returns a value that later calls of `apply` and `restore`
      never change. `restore(snapshot)` puts the stock and the history back
      exactly as they were when the snapshot was taken. One snapshot can be
      restored any number of times.
    - `balance(sku, warehouse=None)`: the units of a sku in one warehouse,
      or in all of them when `warehouse` is None. Unknown names give 0.
    - `totals(warehouse=None)`: units per sku, in one warehouse or in all.
    - `received(sku, start, end)`: the sum of `qty` over the IN events of
      the sku with `start <= ts < end`.
    - `warehouses()`: the sorted names of the warehouses that hold at least
      one unit of anything.
    - `history()`: the applied events, oldest first, as a tuple.
    """

    def __init__(self) -> None:
        raise NotImplementedError

    def apply(self, event: Event) -> None:
        raise NotImplementedError

    def snapshot(self):
        raise NotImplementedError

    def restore(self, snapshot) -> None:
        raise NotImplementedError

    def balance(self, sku: str, warehouse: str | None=None) -> int:
        raise NotImplementedError

    def totals(self, warehouse: str | None=None) -> dict[str, int]:
        raise NotImplementedError

    def received(self, sku: str, start: int, end: int) -> int:
        raise NotImplementedError

    def warehouses(self) -> list[str]:
        raise NotImplementedError

    def history(self) -> tuple[Event, ...]:
        raise NotImplementedError
