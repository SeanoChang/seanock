"""schedule: put jobs on machines so that the last machine is done early.

    plan(times, setup, machines, seconds) -> list[list[int]]

Contract
--------
- `times[j]` is the work time of job `j`, an int above 0. The jobs are
  `0 .. len(times) - 1`.
- `setup[a][b]` is the time a machine needs between job `a` and job `b` when
  `b` comes directly after `a`. It is an int of 0 or more. `setup[a][b]` and
  `setup[b][a]` can differ. The first job of a machine needs no setup.
- `plan` returns one list for each machine: the jobs of that machine, in the
  order in which they run. Every job is in exactly one list, once. A list can
  be empty.
- A machine is done after the sum of its work times and of the setup times
  between its jobs. The finish time of a plan is the time of the machine that
  is done last. **A smaller finish time is better.** There is no known best.
- `plan` returns within `seconds` seconds of wall time (a float above 0). It
  runs in one thread of one process.
- `plan` does not change its arguments.
- The same call may give another plan the next time.

Only the standard library, and of it only: `__future__`, `typing`,
`dataclasses`, `functools`, `itertools`, `collections`, `heapq`, `bisect`,
`math`, `random`, `time`, `array`, `operator`.
"""


def plan(times, setup, machines, seconds):
    raise NotImplementedError
