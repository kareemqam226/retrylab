# retrylab

What a retry policy costs the server it is retrying against.

A retry is three lines of code and it usually works, which is why nobody measures it. The cost is
hidden on the other side: every attempt that fails is another request arriving at something that is
already struggling. This repo has the policy, a deliberately unreliable server, and the measurement
that puts a number on both sides of the trade.

## Policies

| policy | delay after failed attempt n |
| --- | --- |
| `none` | one attempt, no retry |
| `fixed` | constant |
| `exponential` | base * 2^(n-1) |
| `exponential_jitter` | uniform in [0, base * 2^(n-1)] |

Retryable: 408, 425, 429, 500, 502, 503, 504, and connection or timeout errors. Not retryable: any
other 4xx. A permanent error is raised on the first attempt and never retried.

## What I measured

600 requests, 20 concurrent workers, against a local server that fails a fixed share of them,
one fresh server per policy, fixed seed. Rebuild with `python3 measure_retry.py`; every number below
is in `results.json`.

At 30% failure, four attempts:

| policy | completion | requests sent | amplification |
| --- | --- | --- | --- |
| none | 68.2% | 599 | 1.00x |
| fixed 50 ms | 99.2% | 849 | 1.42x |
| exponential | 99.3% | 851 | 1.42x |
| full jitter | 99.7% | 854 | 1.42x |

The arithmetic says a request makes 1 + 0.3 + 0.09 + 0.027 = 1.417 attempts at that failure rate.
The server counted 1.415 to 1.423. The retry policy you pick does not change that number; it only
changes when the retries land.

How it scales with how broken the server is, four attempts with full jitter against no retry:

| failure rate | no retry | four attempts | requests sent with retries |
| --- | --- | --- | --- |
| 5% | 95.3% | 100.0% | 1.05x |
| 30% | 68.2% | 99.2% | 1.42x |
| 60% | 41.5% | 88.2% | 2.15x |

That is the whole trade. At 5% failure retries are nearly free and close the gap. At 60% failure they
double the load on a server that is already failing and still lose one request in eight. Retries cover
a blip; they do not cover an outage, and past a point they are the thing making it worse.

## What did not show up

I expected fixed-delay retries to synchronise into visible bursts and full jitter to break them. In
this setup the peak arrival rate relative to the average was 1.5x to 2.4x for every policy, including
the one with no retries, and it moved between runs. With 20 workers on a local server the arrival
pattern is dominated by the queue of first attempts, not by retries landing together, so this
measurement cannot support that claim either way. It is in `results.json` as `burst_ratio` with that
caveat rather than dropped.

p95 latency differs by policy in every run (plain exponential is consistently the worst, because it
waits the longest before the last attempt) but the exact figures moved by 20 ms between runs, so I am
not publishing a ranking from them.

## Limits

- Local loopback, so the network costs nothing; a real server adds latency and its own queueing.
- One process, one machine, 600 requests. This is a shape, not a capacity plan.
- The server fails independently per request. Real failures cluster, and clustering makes retries
  worse than this.
- No `Retry-After` handling, no circuit breaker, no deadline budget. Those are the next three things
  a real client needs.

## Tests

```
python3 -m unittest -q test_retrylab
```

16 tests: delay schedules for each policy, the max-delay cap, jitter bounds and seed reproducibility,
strategy and attempt-count validation, retryable and non-retryable status codes, and the client
behaviour (first-attempt success, retry until success, giving up, never retrying a permanent error,
and the delays handed to sleep).

Standard library only.
