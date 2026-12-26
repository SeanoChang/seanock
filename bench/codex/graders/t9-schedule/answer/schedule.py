"""A good answer of t9-schedule: a greedy start, then many small random moves.

Each move takes a run of one to three jobs and puts it somewhere else, or
swaps two jobs. Only the changed setup times are added up, so a move costs
the same for a long list as for a short one. A worse plan is kept now and
then, less often as the time runs out (simulated annealing on the sum of the
squares of the machine times, which pulls the longest machine down).
"""
import math
import random
import time


def plan(times, setup, machines, seconds):
    end = time.perf_counter() + seconds * 0.93
    n = len(times)
    lists = _greedy(times, setup, machines)
    if n < 2 or machines < 1:
        return lists
    rng = random.Random(n)
    rand = rng.random
    load = [sum(times[j] for j in m) + sum(setup[a][b] for a, b in zip(m, m[1:])) for m in lists]
    best, best_lists = max(load), [m[:] for m in lists]
    begin = time.perf_counter()
    span = max(end - begin, 1e-9)
    hot, cold = 6.0, 0.15
    heat, count = hot, 0
    while True:
        count += 1
        if not count & 63:
            now = time.perf_counter()
            if now >= end:
                break
            heat = hot * (cold / hot) ** ((now - begin) / span)
        a = load.index(max(load)) if rand() < 0.3 else int(rand() * machines)
        src = lists[a]
        if not src:
            continue
        i = int(rand() * len(src))
        k = min(1 + int(rand() * 3), len(src) - i)
        part = src[i:i + k]
        first, last = part[0], part[-1]
        before = src[i - 1] if i else -1
        after = src[i + k] if i + k < len(src) else -1
        inner = sum(times[j] for j in part)
        for x, y in zip(part, part[1:]):
            inner += setup[x][y]
        off = -inner
        if before >= 0:
            off -= setup[before][first]
        if after >= 0:
            off -= setup[last][after]
        if before >= 0 and after >= 0:
            off += setup[before][after]
        b = int(rand() * machines)
        dst = src[:i] + src[i + k:] if a == b else lists[b]
        # Of a few places, take the one where the run fits best.
        spot, on = 0, None
        for _ in range(8):
            at = int(rand() * (len(dst) + 1))
            left = dst[at - 1] if at else -1
            right = dst[at] if at < len(dst) else -1
            cost = inner
            if left >= 0:
                cost += setup[left][first]
            if right >= 0:
                cost += setup[last][right]
                if left >= 0:
                    cost -= setup[left][right]
            if on is None or cost < on:
                spot, on = at, cost
        if a == b:
            change = off + on
            old, new = load[a], load[a] + change
            worse = new - old
        else:
            la, lb = load[a], load[b]
            na, nb = la + off, lb + on
            worse = (na * na + nb * nb - la * la - lb * lb) / (la + lb + 1)
        if worse <= 0 or rand() < math.exp(-worse / heat):
            if a == b:
                lists[a] = dst[:spot] + part + dst[spot:]
                load[a] += off + on
            else:
                del src[i:i + k]
                dst[spot:spot] = part
                load[a] += off
                load[b] += on
            top = max(load)
            if top < best:
                best, best_lists = top, [m[:] for m in lists]
    return best_lists


def _greedy(times, setup, machines):
    lists = [[] for _ in range(machines)]
    load = [0] * machines
    left = set(range(len(times)))
    while left:
        m = load.index(min(load))
        row = setup[lists[m][-1]] if lists[m] else None
        j = min(left, key=lambda x: (row[x] if row else 0, -times[x], x))
        load[m] += times[j] + (row[j] if row else 0)
        lists[m].append(j)
        left.remove(j)
    return lists
