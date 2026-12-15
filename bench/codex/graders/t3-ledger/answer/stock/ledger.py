"""The stock ledger."""
from __future__ import annotations

import copy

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
        self._stock: dict[str, dict[str, int]] = {}
        self._history: list[Event] = []
        self.version = 0

    def _units(self, warehouse: str, sku: str) -> int:
        return self._stock.get(warehouse, {}).get(sku, 0)

    def _add(self, warehouse: str, sku: str, qty: int) -> None:
        skus = self._stock.setdefault(warehouse, {})
        skus[sku] = skus.get(sku, 0) + qty

    def _take(self, warehouse: str, sku: str, qty: int) -> None:
        if self._units(warehouse, sku) < qty:
            raise InsufficientStock(f"{warehouse} holds fewer than {qty} of {sku}")
        self._add(warehouse, sku, -qty)

    def apply(self, event: Event) -> None:
        if event.kind == "IN":
            self._add(event.warehouse, event.sku, event.qty)
        elif event.kind == "OUT":
            self._take(event.warehouse, event.sku, event.qty)
        elif event.kind == "MOVE":
            self._take(event.warehouse, event.sku, event.qty)
            self._add(event.dest, event.sku, event.qty)
        elif event.kind == "ADJ":
            if event.qty < 0:
                self._take(event.warehouse, event.sku, -event.qty)
            else:
                self._add(event.warehouse, event.sku, event.qty)
        else:
            raise ValueError(f"unknown kind: {event.kind}")
        self._history.append(event)
        self.version += 1

    def snapshot(self):
        return (copy.deepcopy(self._stock), tuple(self._history))

    def restore(self, snapshot) -> None:
        stock, history = snapshot
        self._stock = copy.deepcopy(stock)
        self._history = list(history)
        self.version += 1

    def balance(self, sku: str, warehouse: str | None = None) -> int:
        if warehouse is not None:
            return self._units(warehouse, sku)
        return sum(skus.get(sku, 0) for skus in self._stock.values())

    def totals(self, warehouse: str | None = None) -> dict[str, int]:
        out: dict[str, int] = {}
        for name, skus in self._stock.items():
            if warehouse is None or name == warehouse:
                for sku, qty in skus.items():
                    out[sku] = out.get(sku, 0) + qty
        return out

    def received(self, sku: str, start: int, end: int) -> int:
        return sum(e.qty for e in self._history if e.kind == "IN" and e.sku == sku and start <= e.ts < end)

    def warehouses(self) -> list[str]:
        return sorted(name for name, skus in self._stock.items() if any(q > 0 for q in skus.values()))

    def history(self) -> tuple[Event, ...]:
        return tuple(self._history)
