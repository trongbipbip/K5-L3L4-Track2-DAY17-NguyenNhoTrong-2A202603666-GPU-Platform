"""Section 2 · autoscaling policies.  YOU EDIT THIS FILE (policy_queue).

A policy is called every DECIDE_EVERY seconds with an observation and a dict it may use
as memory. It returns the number of workers it wants (the controller clamps to [MIN, MAX]).

    Obs fields:
      t            seconds since start
      waiting      tasks in the queue, not started
      running      tasks being served right now
      ready        workers that finished cold start and take work
      starting     workers still in cold start (they cost money, serve nothing)
      cpu          mean CPU utilisation of ready workers, 0..1
      cold_s       cold start of one worker, seconds (from your Section 1 result)
      capacity     tasks/s one ready worker can serve
"""
from __future__ import annotations

import math
from dataclasses import dataclass

MIN_WORKERS, MAX_WORKERS = 1, 16
DECIDE_EVERY = 5


@dataclass
class Obs:
    t: float
    waiting: int
    running: int
    ready: int
    starting: int
    cpu: float
    cold_s: float
    capacity: float


def policy_cpu(obs: Obs, mem: dict) -> int:
    """Baseline, shaped like the Kubernetes HPA: desired = ceil(current * metric / target),
    tolerance 10 %, scale-down only after the recommendation has stayed lower for 30 s."""
    target, tol, window = 0.60, 0.10, 30
    current = obs.ready + obs.starting
    ratio = obs.cpu / target
    desired = current if abs(ratio - 1) <= tol else math.ceil(current * ratio)
    hist = mem.setdefault("recs", [])
    hist.append((obs.t, desired))
    mem["recs"] = hist = [(t, d) for t, d in hist if obs.t - t <= window]
    if desired < current:
        desired = max(d for _, d in hist)
    return desired


def policy_queue(obs: Obs, mem: dict) -> int:
    """Scale from observed queue/service rate; include starting workers and cold start."""
    current = max(MIN_WORKERS, obs.ready + obs.starting)
    previous_t = mem.get("previous_t", obs.t)
    previous_waiting = mem.get("previous_waiting", obs.waiting)
    elapsed = max(1.0, obs.t - previous_t)
    queue_rate = (obs.waiting - previous_waiting) / elapsed

    # In the simulator `running` is tasks served during the last second. In the live
    # controller it is in-flight work, so estimate service rate from worker occupancy.
    if obs.running > obs.ready:
        service_rate = float(obs.running)
    elif obs.ready > 0:
        service_rate = obs.capacity * min(1.0, max(0.0, obs.running / obs.ready))
    else:
        service_rate = 0.0

    sample_rate = max(0.0, service_rate + queue_rate)
    old_rate = mem.get("arrival_rate", sample_rate)
    arrival_rate = 0.65 * sample_rate + 0.35 * old_rate
    mem["arrival_rate"] = arrival_rate
    mem["previous_t"] = obs.t
    mem["previous_waiting"] = obs.waiting

    # Estimate the capacity needed for sustained arrivals plus backlog to clear
    # while new workers are starting. Starting workers count toward desired total.
    horizon = max(float(DECIDE_EVERY), float(obs.cold_s))
    backlog_rate = obs.waiting / horizon
    target_util = 0.75
    usable_capacity = max(0.1, obs.capacity * target_util)
    desired = max(MIN_WORKERS, math.ceil((arrival_rate + backlog_rate) / usable_capacity))

    # Scale down only after a lower recommendation has persisted for 30 seconds.
    window = 6 * DECIDE_EVERY
    hist = mem.setdefault("recs", [])
    hist.append((obs.t, desired))
    mem["recs"] = hist = [(t, d) for t, d in hist if obs.t - t <= window]
    if desired < current:
        desired = max(d for _, d in hist)
    return max(MIN_WORKERS, desired)


POLICIES = {"cpu": policy_cpu, "queue": policy_queue}
