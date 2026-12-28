"""Tests for retrylab. Run: python3 -m unittest -q test_retrylab"""
import unittest

import retrylab


class TestDelays(unittest.TestCase):
    def test_none_has_no_delay(self):
        p = retrylab.RetryPolicy("none", max_attempts=4, base_delay=0.1)
        self.assertEqual(p.delay(1), 0.0)
        self.assertEqual(p.delay(3), 0.0)

    def test_fixed_delay_is_constant(self):
        p = retrylab.RetryPolicy("fixed", max_attempts=4, base_delay=0.1)
        self.assertEqual([p.delay(n) for n in (1, 2, 3)], [0.1, 0.1, 0.1])

    def test_exponential_doubles(self):
        p = retrylab.RetryPolicy("exponential", max_attempts=4, base_delay=0.1)
        self.assertEqual([p.delay(n) for n in (1, 2, 3)], [0.1, 0.2, 0.4])

    def test_exponential_respects_max_delay(self):
        p = retrylab.RetryPolicy("exponential", max_attempts=6, base_delay=0.5, max_delay=0.6)
        self.assertEqual(p.delay(4), 0.6)

    def test_jitter_stays_under_the_cap(self):
        p = retrylab.RetryPolicy("exponential_jitter", max_attempts=5, base_delay=0.1, seed=7)
        for attempt in range(1, 5):
            cap = min(0.1 * 2 ** (attempt - 1), 2.0)
            for _ in range(20):
                self.assertGreaterEqual(p.delay(attempt), 0.0)
                self.assertLessEqual(p.delay(attempt), cap)

    def test_jitter_is_reproducible_with_a_seed(self):
        a = retrylab.RetryPolicy("exponential_jitter", base_delay=0.1, seed=11)
        b = retrylab.RetryPolicy("exponential_jitter", base_delay=0.1, seed=11)
        self.assertEqual([a.delay(n) for n in (1, 2, 3)], [b.delay(n) for n in (1, 2, 3)])

    def test_jitter_differs_between_seeds(self):
        a = retrylab.RetryPolicy("exponential_jitter", base_delay=1.0, seed=1)
        b = retrylab.RetryPolicy("exponential_jitter", base_delay=1.0, seed=2)
        self.assertNotEqual([a.delay(n) for n in (1, 2, 3)], [b.delay(n) for n in (1, 2, 3)])

    def test_unknown_strategy_rejected(self):
        with self.assertRaises(ValueError):
            retrylab.RetryPolicy("linear")

    def test_max_attempts_must_be_positive(self):
        with self.assertRaises(ValueError):
            retrylab.RetryPolicy("fixed", max_attempts=0)


class TestClassification(unittest.TestCase):
    def test_server_errors_are_retryable(self):
        for code in (500, 502, 503, 504, 429, 408):
            self.assertTrue(retrylab.is_retryable_status(code), code)

    def test_client_errors_are_not_retryable(self):
        for code in (400, 401, 403, 404, 422):
            self.assertFalse(retrylab.is_retryable_status(code), code)


class TestCallWithRetry(unittest.TestCase):
    def test_success_on_first_attempt(self):
        result, attempts = retrylab.call_with_retry(lambda: "ok", retrylab.RetryPolicy("none"))
        self.assertEqual((result, attempts), ("ok", 1))

    def test_retries_until_success(self):
        calls = {"n": 0}

        def send():
            calls["n"] += 1
            if calls["n"] < 3:
                raise retrylab.RetryableError("busy")
            return "ok"

        result, attempts = retrylab.call_with_retry(
            send, retrylab.RetryPolicy("fixed", max_attempts=4, base_delay=0), sleep=lambda s: None)
        self.assertEqual((result, attempts), ("ok", 3))

    def test_gives_up_after_max_attempts(self):
        def send():
            raise retrylab.RetryableError("always down")

        with self.assertRaises(retrylab.RetryableError):
            retrylab.call_with_retry(
                send, retrylab.RetryPolicy("fixed", max_attempts=3, base_delay=0),
                sleep=lambda s: None)

    def test_permanent_error_is_not_retried(self):
        calls = {"n": 0}

        def send():
            calls["n"] += 1
            raise ValueError("bad request")

        with self.assertRaises(ValueError):
            retrylab.call_with_retry(send, retrylab.RetryPolicy("fixed", max_attempts=4))
        self.assertEqual(calls["n"], 1)

    def test_sleep_gets_the_policy_delay(self):
        slept = []
        state = {"n": 0}

        def send():
            state["n"] += 1
            if state["n"] < 3:
                raise retrylab.RetryableError("busy")
            return "ok"

        retrylab.call_with_retry(
            send, retrylab.RetryPolicy("exponential", max_attempts=4, base_delay=0.1),
            sleep=slept.append)
        self.assertEqual([round(s, 6) for s in slept], [0.1, 0.2])


if __name__ == "__main__":
    unittest.main()
