"""Hidden contract tests for the stock package. Letters name the seeded bug; R is regression."""
import dataclasses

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


def ev(line):
    return parse_event(line)


# A: snapshot and restore share no state with the ledger

def test_A_apply_after_snapshot_leaves_the_snapshot():
    led = make(*BASE)
    snap = led.snapshot()
    led.apply(ev("5 OUT bolt 3 north"))
    led.apply(ev("6 IN gear 5 east"))
    led.restore(snap)
    assert led.balance("bolt", "north") == 10
    assert led.balance("gear") == 0
    assert len(led.history()) == 4


def test_A_restore_twice():
    led = make(*BASE)
    snap = led.snapshot()
    led.restore(snap)
    led.apply(ev("5 OUT bolt 3 north"))
    led.apply(ev("6 IN nut 1 west"))
    led.restore(snap)
    assert led.balance("bolt", "north") == 10
    assert led.balance("nut") == 4
    assert len(led.history()) == 4
    assert led.warehouses() == ["north", "south"]


def test_A_history_comes_back():
    led = make(*BASE)
    before = led.history()
    snap = led.snapshot()
    led.apply(ev("5 IN bolt 7 north"))
    led.restore(snap)
    assert led.history() == before
    assert led.received("bolt", 0, 100) == 12
    led.apply(ev("6 IN bolt 1 north"))
    led.restore(snap)
    assert led.history() == before
    assert led.received("bolt", 0, 100) == 12


def test_A_two_snapshots():
    led = make(*BASE)
    first = led.snapshot()
    led.apply(ev("5 OUT bolt 10 north"))
    second = led.snapshot()
    led.apply(ev("6 IN bolt 50 north"))
    led.restore(second)
    assert led.balance("bolt") == 2
    led.restore(first)
    assert led.balance("bolt") == 12
    led.restore(second)
    assert led.balance("bolt") == 2
    assert len(led.history()) == 5


# B: a restore gives a new version, so a cached answer is not used again

def test_B_version_changes_on_restore():
    led = make(*BASE)
    snap = led.snapshot()
    before = led.version
    led.restore(snap)
    assert led.version != before


def test_B_low_stock_after_restore():
    led = make(*BASE)
    snap = led.snapshot()
    led.apply(ev("5 OUT bolt 9 north"))
    assert low_stock(led, 5) == [("bolt", 3), ("nut", 4), ("washer", 1)]
    led.restore(snap)
    assert low_stock(led, 5) == [("nut", 4), ("washer", 1)]


def test_B_restore_then_another_event():
    led = make(*BASE)
    snap = led.snapshot()
    led.apply(ev("5 OUT bolt 9 north"))
    assert low_stock(led, 5) == [("bolt", 3), ("nut", 4), ("washer", 1)]
    led.restore(snap)
    led.apply(ev("5 OUT nut 3 north"))
    assert low_stock(led, 5) == [("nut", 1), ("washer", 1)]


def test_B_versions_of_different_states_differ():
    led = make(*BASE)
    snap = led.snapshot()
    seen = {led.version}
    led.apply(ev("5 OUT bolt 9 north"))
    assert led.version not in seen
    seen.add(led.version)
    led.restore(snap)
    led.apply(ev("5 OUT nut 3 north"))
    assert led.version not in seen


# C: the warehouse is part of what the cache knows

def test_C_warehouse_in_cache():
    led = make(*BASE)
    assert low_stock(led, 5) == [("nut", 4), ("washer", 1)]
    assert low_stock(led, 5, "south") == [("bolt", 2), ("washer", 1)]
    assert low_stock(led, 5, "north") == [("nut", 4)]
    assert low_stock(led, 5) == [("nut", 4), ("washer", 1)]
    assert low_stock(led, 5, "nowhere") == []


# F: the caller owns the returned list

def test_F_returned_list_is_the_callers():
    led = make(*BASE)
    first = low_stock(led, 5)
    first.append(("zzz", 0))
    first.clear()
    assert low_stock(led, 5) == [("nut", 4), ("washer", 1)]
    again = low_stock(led, 5, "south")
    again.pop()
    assert low_stock(led, 5, "south") == [("bolt", 2), ("washer", 1)]


# D: the window is start <= ts < end

def test_D_received_is_half_open():
    led = make("10 IN bolt 1 north", "20 IN bolt 2 north", "30 IN bolt 4 south", "20 IN nut 8 north",
               "20 OUT bolt 1 north")
    assert led.received("bolt", 10, 30) == 3
    assert led.received("bolt", 20, 30) == 2
    assert led.received("bolt", 30, 30) == 0
    assert led.received("bolt", 30, 31) == 4
    assert led.received("bolt", 0, 10) == 0
    assert led.received("bolt", 0, 11) == 1


# E: a quantity of 0

@pytest.mark.parametrize("line", ["1 IN bolt 0 north", "1 OUT bolt 0 north", "1 MOVE bolt 0 a->b"])
def test_E_zero_quantity(line):
    with pytest.raises(ValueError):
        parse_event(line)


# R: what already worked must still work

def test_R_parse_forms():
    e = parse_event("7\tmove  bolt 3 north->south")
    assert (e.ts, e.kind, e.sku, e.qty, e.warehouse, e.dest) == (7, "MOVE", "bolt", 3, "north", "south")
    e = parse_event("0 in bolt 3 north")
    assert (e.ts, e.kind, e.qty, e.warehouse, e.dest) == (0, "IN", 3, "north", None)
    e = parse_event("9 Adj bolt -2 north")
    assert (e.kind, e.qty) == ("ADJ", -2)
    with pytest.raises(dataclasses.FrozenInstanceError):
        e.qty = 5


@pytest.mark.parametrize("line", [
    "", "1 IN bolt 3", "1 IN bolt 3 north extra", "x IN bolt 3 north", "-1 IN bolt 3 north",
    "1 GIVE bolt 3 north", "1 IN bolt three north", "1 IN bolt -3 north", "1 OUT bolt -1 north",
    "1 ADJ bolt 0 north", "1 MOVE bolt 3 north", "1 MOVE bolt 3 north->north", "1 MOVE bolt 3 ->north",
    "1 MOVE bolt 3 north->", "1 IN bolt 3 north->south", "1 MOVE bolt -3 a->b",
])
def test_R_parse_refuses(line):
    with pytest.raises(ValueError):
        parse_event(line)


def test_R_apply_and_balance():
    led = make(*BASE, "5 MOVE bolt 4 north->south", "6 ADJ nut -1 north", "7 ADJ washer 2 south")
    assert led.balance("bolt") == 12
    assert led.balance("bolt", "north") == 6
    assert led.balance("bolt", "south") == 6
    assert led.balance("nut") == 3
    assert led.balance("washer", "south") == 3
    assert led.balance("gear") == 0
    assert led.balance("bolt", "nowhere") == 0
    assert led.totals() == {"bolt": 12, "nut": 3, "washer": 3}
    assert led.totals("north") == {"bolt": 6, "nut": 3}
    assert len(led.history()) == 7


@pytest.mark.parametrize("line", ["5 OUT nut 5 north", "5 MOVE nut 5 north->south", "5 ADJ nut -5 north",
                                  "5 OUT gear 1 north", "5 OUT bolt 1 east"])
def test_R_failed_apply_changes_nothing(line):
    led = make(*BASE)
    with pytest.raises(InsufficientStock):
        led.apply(ev(line))
    assert led.totals() == {"bolt": 12, "nut": 4, "washer": 1}
    assert led.balance("nut", "south") == 0
    assert len(led.history()) == 4
    assert led.warehouses() == ["north", "south"]


def test_R_warehouses():
    led = make(*BASE, "5 OUT bolt 2 south", "6 OUT washer 1 south", "7 IN gear 1 east")
    assert led.warehouses() == ["east", "north"]


def test_R_version_changes_on_apply():
    led = make(*BASE)
    before = led.version
    led.apply(ev("5 IN bolt 1 north"))
    assert led.version != before


def test_R_summary_and_low_stock():
    led = make(*BASE, "5 OUT washer 1 south")
    assert summary(led) == {"bolt": 12, "nut": 4}
    assert low_stock(led, 5) == [("nut", 4)]
    assert low_stock(led, 100) == [("bolt", 12), ("nut", 4)]
    assert low_stock(led, 4) == []
    led.apply(ev("6 OUT bolt 9 north"))
    assert low_stock(led, 5) == [("bolt", 3), ("nut", 4)]


def test_R_two_ledgers_do_not_share_answers():
    one = make("1 IN bolt 2 north")
    two = make("1 IN nut 3 north")
    assert low_stock(one, 5) == [("bolt", 2)]
    assert low_stock(two, 5) == [("nut", 3)]
    assert low_stock(one, 5) == [("bolt", 2)]


def test_R_threshold_in_cache():
    led = make(*BASE)
    assert low_stock(led, 5) == [("nut", 4), ("washer", 1)]
    assert low_stock(led, 2) == [("washer", 1)]
    assert low_stock(led, 13) == [("bolt", 12), ("nut", 4), ("washer", 1)]
