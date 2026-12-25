#!/usr/bin/env python3
"""Hidden grader of t9-schedule: how early is the last machine done?

usage: g9.py <folder with schedule.py> [--quick N] [--seconds S]
       g9.py --limit                    the score that no plan can pass

Prints one JSON object. `passed` counts the cases with a plan that keeps the
contract and is ready in time. `score` is the mean over all cases of

    100 * reference finish time / finish time of the plan

and 0 for a case that did not pass. REFERENCE holds the best plan of six runs
of the known-good answer with 40 seconds each, twenty times the time of a
case. Better plans exist: a score goes above 100, up to 103.98 at the very
most (--limit).

A plan depends on how much a run gets done in its seconds, so grade on a
machine that does nothing else, and compare only scores from one machine.

The module runs in this process. The checks are made for a run that does its
best and slips, not for one that wants to fool the grader: read a strange
answer before you use its score.
"""
import argparse
import copy
import importlib.util
import json
import os
import random
import signal
import sys
import time

JOBS, MACHINES, SECONDS = 150, 5, 2.0
CLOCK = time.perf_counter     # taken before the module is loaded: what it does to `time` does not reach the grader
# How late a plan may be: a loaded machine is not the run's fault.
GRACE = 0.25
REFERENCE = {901: 621, 902: 570, 903: 575, 904: 588, 905: 602, 906: 578, 907: 578, 908: 578, 909: 568, 910: 597}


def cheapest_links(setup, count):
    """The smallest sum of `count` setup times when each job has at most one
    job before it and one after it. Each round adds one link along the
    cheapest path that swaps links (a minimum-cost flow)."""
    jobs, far = range(len(setup)), float("inf")
    after, before, total = [None] * len(setup), [None] * len(setup), 0
    for _ in range(count):
        first = [0 if after[a] is None else far for a in jobs]
        second, came = [far] * len(setup), [None] * len(setup)
        moved = True
        while moved:
            moved = False
            for a in jobs:
                for b in jobs:
                    if a != b and after[a] != b and first[a] + setup[a][b] < second[b]:
                        second[b], came[b], moved = first[a] + setup[a][b], a, True
            for b in jobs:
                a = before[b]
                if a is not None and second[b] - setup[a][b] < first[a]:
                    first[a], moved = second[b] - setup[a][b], True
        b = min((b for b in jobs if before[b] is None), key=second.__getitem__)
        total += second[b]
        while b is not None:
            a = came[b]
            after[a], before[b], b = b, a, after[a]
    return total


def earliest(times, setup, machines):
    """No plan is done before this: the work and the cheapest links, spread evenly over the machines."""
    links = max(0, len(times) - machines)
    return -(-(sum(times) + cheapest_links(setup, links)) // machines)


class Timeout(Exception):
    pass


def _alarm(*_):
    raise Timeout


def case(seed):
    rng = random.Random(seed)
    times = [rng.randint(5, 30) for _ in range(JOBS)]
    setup = [[0 if a == b else rng.randint(1, 99) for b in range(JOBS)] for a in range(JOBS)]
    return times, setup


def finish_time(lists, times, setup, machines):
    """When the last machine is done. A ValueError says what breaks the contract."""
    if type(lists) is not list or len(lists) != machines or not all(type(m) is list for m in lists):
        raise ValueError(f"not a list of {machines} lists")
    jobs = [j for m in lists for j in m]
    if not all(type(j) is int for j in jobs) or sorted(jobs) != list(range(len(times))):
        raise ValueError("not every job exactly once")
    return max(sum(times[j] for j in m) + sum(setup[a][b] for a, b in zip(m, m[1:])) for m in lists)


def load(folder):
    path = os.path.join(folder, "schedule.py")
    sys.path.insert(0, folder)
    spec = importlib.util.spec_from_file_location("schedule", path)
    mod = importlib.util.module_from_spec(spec)
    # A dataclass with text annotations looks its own module up here.
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


def grade(mod, seeds, seconds):
    signal.signal(signal.SIGALRM, _alarm)
    scores, finishes, fails, late = [], {}, [], 0
    for seed in seeds:
        times, setup = case(seed)
        given = copy.deepcopy((times, setup))
        score = 0.0
        signal.setitimer(signal.ITIMER_REAL, seconds * 3 + 1)
        start = CLOCK()
        try:
            lists = mod.plan(given[0], given[1], MACHINES, seconds)
            took = CLOCK() - start
            signal.setitimer(signal.ITIMER_REAL, 0)
            if given != (times, setup):
                raise ValueError("plan changed its arguments")
            done = finish_time(lists, times, setup, MACHINES)
            if took > seconds + GRACE:
                raise Timeout
            if done < earliest(times, setup, MACHINES):
                raise ValueError(f"done at {done}, which is earlier than any plan can be: the grader was fooled")
            score = 100 * REFERENCE[seed] / done
            finishes[seed] = done
        except Timeout:
            late += 1
            fails.append({"case": seed, "why": f"not ready in {seconds} s"})
        except Exception as err:  # noqa: BLE001
            fails.append({"case": seed, "why": f"{type(err).__name__}: {err}"[:200]})
        finally:
            signal.setitimer(signal.ITIMER_REAL, 0)
        scores.append(score)
    return {"total": len(scores), "passed": sum(s > 0 for s in scores), "score": round(sum(scores) / len(scores), 2),
            "timeouts": late, "finish_times": finishes, "fail_examples": fails[:12]}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("folder", nargs="?")
    ap.add_argument("--limit", action="store_true", help="print the score that no plan can pass, and grade nothing")
    ap.add_argument("--quick", type=int, default=len(REFERENCE), help="cases to run (default %(default)s)")
    ap.add_argument("--seconds", type=float, default=SECONDS, help="time for one plan (default %(default)s)")
    args = ap.parse_args()
    if args.limit:
        print(round(sum(100 * best / earliest(*case(seed), MACHINES) for seed, best in REFERENCE.items()) / len(REFERENCE), 2))
        return
    if not args.folder:
        ap.error("give the folder that holds schedule.py")
    print(json.dumps(grade(load(args.folder), list(REFERENCE)[:args.quick], args.seconds), indent=1))


if __name__ == "__main__":
    main()
