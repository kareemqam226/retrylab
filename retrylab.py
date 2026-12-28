#!/usr/bin/env python3
"""retrylab - retry policies for HTTP calls, and what they cost under load.

A retry is easy to write and easy to get wrong. The wrong versions do not fail
loudly: they turn one failing request into four, and when many callers retry on
the same fixed schedule the retries arrive together, which is exactly what a
recovering server does not need.

This module has the policy, the classification of what is worth retrying, and a
client function that takes a send callable so the retry logic can be tested and
measured without a network.

Policies
    none                 one attempt, no retry
    fixed                constant delay between attempts
    exponential          base * 2**(n-1), no jitter
    exponential_jitter   full jitter: uniform in [0, base * 2**(n-1)]

Standard library only.
"""
import random
import time
import urllib.error
import urllib.request

RETRYABLE_STATUS = {408, 425, 429, 500, 502, 503, 504}


class RetryPolicy:
    def __init__(self, strategy="exponential_jitter", max_attempts=4, base_delay=0.05,
                 max_delay=2.0, seed=None):
        if strategy not in ("none", "fixed", "exponential", "exponential_jitter"):
            raise ValueError("unknown strategy: %s" % strategy)
        if max_attempts < 1:
            raise ValueError("max_attempts must be at least 1")
        self.strategy = strategy
        self.max_attempts = max_attempts
        self.base_delay = base_delay
        self.max_delay = max_delay
        self._rng = random.Random(seed)

    def delay(self, attempt):
        """Seconds to wait after failed attempt number `attempt` (1-based)."""
        if self.strategy == "none":
            return 0.0
        if self.strategy == "fixed":
            d = self.base_delay
        elif self.strategy == "exponential":
            d = self.base_delay * (2 ** (attempt - 1))
        else:
            d = self._rng.uniform(0.0, self.base_delay * (2 ** (attempt - 1)))
        return min(d, self.max_delay)


class RetryableError(Exception):
    """Raised when an attempt failed in a way worth retrying."""


def is_retryable_status(status):
    return status in RETRYABLE_STATUS


def call_with_retry(send, policy, sleep=time.sleep):
    """Run send() under `policy`.

    send raises RetryableError for a retryable failure and any other exception
    for a permanent one. Returns (result, attempts). Raises the last error when
    every attempt fails.
    """
    last = None
    for attempt in range(1, policy.max_attempts + 1):
        try:
            return send(), attempt
        except RetryableError as exc:
            last = exc
            if attempt == policy.max_attempts:
                break
            wait = policy.delay(attempt)
            if wait:
                sleep(wait)
    raise last


def http_send(url, timeout=5.0):
    """One HTTP GET. Raises RetryableError for retryable failures."""
    try:
        with urllib.request.urlopen(url, timeout=timeout) as r:
            return r.read()
    except urllib.error.HTTPError as exc:
        if is_retryable_status(exc.code):
            raise RetryableError("HTTP %d" % exc.code) from exc
        raise
    except (urllib.error.URLError, TimeoutError, ConnectionError) as exc:
        raise RetryableError(str(exc)) from exc
