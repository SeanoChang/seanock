import pytest

from stock.events import parse_event
from stock.ledger import InsufficientStock, Ledger
from stock.report import low_stock, summary

BASE = ("1 IN bolt 10 north", "2 IN nut 4 north", "3 IN bolt 2 south", "4 IN washer 1 south")


def make(*lines):
    ledger = Ledger()
    for line in lines:
        ledger.apply(parse_event(line))
    return ledger


def test_parse():
    event = parse_event("7 move bolt 3 north->south")
    assert (event.ts, event.kind, event.sku, event.qty, event.warehouse, event.dest) == (
        7, "MOVE", "bolt", 3, "north", "south")
    with pytest.raises(ValueError):
        parse_event("7 MOVE bolt 3 north")


def test_balance_and_move():
    ledger = make(*BASE, "5 MOVE bolt 4 north->south")
    assert ledger.balance("bolt") == 12
    assert ledger.balance("bolt", "north") == 6
    assert ledger.balance("bolt", "south") == 6


def test_out_needs_stock():
    ledger = make(*BASE)
    with pytest.raises(InsufficientStock):
        ledger.apply(parse_event("5 OUT nut 5 north"))
    assert ledger.balance("nut") == 4


def test_low_stock():
    assert low_stock(make(*BASE), 5) == [("nut", 4), ("washer", 1)]


def test_summary_after_restore():
    ledger = make(*BASE)
    saved = ledger.snapshot()
    ledger.apply(parse_event("5 OUT bolt 3 north"))
    ledger.restore(saved)
    assert summary(ledger) == {"bolt": 12, "nut": 4, "washer": 1}
