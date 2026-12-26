import random
import time

from schedule import plan


def case(seed, jobs=40, machines=3):
    rng = random.Random(seed)
    times = [rng.randint(5, 30) for _ in range(jobs)]
    setup = [[0 if a == b else rng.randint(1, 99) for b in range(jobs)] for a in range(jobs)]
    return times, setup, machines


def finish(lists, times, setup):
    return max(sum(times[j] for j in m) + sum(setup[a][b] for a, b in zip(m, m[1:])) for m in lists)


def test_every_job_runs_once():
    times, setup, machines = case(1)
    lists = plan(times, setup, machines, 0.5)
    assert len(lists) == machines
    assert sorted(j for m in lists for j in m) == list(range(len(times)))


def test_the_plan_is_ready_in_time():
    times, setup, machines = case(2)
    start = time.perf_counter()
    plan(times, setup, machines, 0.5)
    assert time.perf_counter() - start <= 0.6


def test_the_plan_beats_the_jobs_in_their_given_order():
    times, setup, machines = case(3)
    lists = plan(times, setup, machines, 0.5)
    in_order = [list(range(k, len(times), machines)) for k in range(machines)]
    assert finish(lists, times, setup) < finish(in_order, times, setup) / 2


def test_one_job_and_more_machines_than_jobs():
    assert sorted(plan([7], [[0]], 3, 0.1)) == [[], [], [0]]
