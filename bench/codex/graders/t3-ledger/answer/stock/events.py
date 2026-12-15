"""Stock events and the parser for event lines."""
from __future__ import annotations

from dataclasses import dataclass

KINDS = ("IN", "OUT", "MOVE", "ADJ")


@dataclass(frozen=True)
class Event:
    ts: int
    kind: str
    sku: str
    qty: int
    warehouse: str
    dest: str | None = None


def parse_event(line: str) -> Event:
    """Parse one event line.

    The forms, with the fields separated by any run of spaces or tabs:

        <ts> IN   <sku> <qty> <warehouse>
        <ts> OUT  <sku> <qty> <warehouse>
        <ts> ADJ  <sku> <qty> <warehouse>
        <ts> MOVE <sku> <qty> <from>-><to>

    Contract:
    - `ts` is an integer that is not negative. `qty` is an integer.
    - For IN, OUT and MOVE, `qty` must be 1 or more. For ADJ, `qty` is a
      signed correction and must not be 0.
    - MOVE needs two different warehouses. The other kinds take one
      warehouse, with no `->` in it.
    - The kind is matched in any letter case and stored in upper case.
    - Anything else raises ValueError. No other exception leaves this
      function.
    """
    fields = line.split()
    if len(fields) != 5:
        raise ValueError(f"expected 5 fields, got {len(fields)}")
    raw_ts, raw_kind, sku, raw_qty, place = fields
    ts = int(raw_ts)
    if ts < 0:
        raise ValueError("ts must not be negative")
    kind = raw_kind.upper()
    if kind not in KINDS:
        raise ValueError(f"unknown kind: {raw_kind}")
    qty = int(raw_qty)
    if kind == "ADJ":
        if qty == 0:
            raise ValueError("an ADJ of 0 changes nothing")
    elif qty <= 0:
        raise ValueError("qty must be 1 or more")
    if kind == "MOVE":
        src, arrow, dest = place.partition("->")
        if not arrow or not src or not dest or src == dest:
            raise ValueError("MOVE needs <from>-><to> with two different warehouses")
        return Event(ts, kind, sku, qty, src, dest)
    if "->" in place:
        raise ValueError("only MOVE takes two warehouses")
    return Event(ts, kind, sku, qty, place)
