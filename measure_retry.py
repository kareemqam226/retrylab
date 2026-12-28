"""Measure four retry policies against a server that fails 30% of the time.

Writes results.json. Every number in the README and the post comes from here.

What is measured, per policy
    success rate      requests that eventually returned 200
    attempts          total HTTP attempts made (amplification = attempts / requests)
    p95 latency       wall time per request, 95th percentile
    peak burst        most requests the server received inside any 100 ms window
"""
import json
import statistics
import threading
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor

import retrylab
from flaky_server import make_server

REQUESTS = 600
WORKERS = 20
FAILURE_RATE = 0.3


def peak_in_window(times, window=0.1):
    times = sorted(times)
    best = 0
    start = 0
    for end in range(len(times)):
        while times[end] - times[start] > window:
            start += 1
        best = max(best, end - start + 1)
    return best


def run_policy(url, policy):
    latencies = []
    attempts_total = 0
    ok = 0
    lock = threading.Lock()

    def one():
        nonlocal attempts_total, ok
        t0 = time.perf_counter()
        try:
            retrylab.call_with_retry(lambda: retrylab.http_send(url),
                                     retrylab.RetryPolicy(policy.strategy,
                                                          max_attempts=policy.max_attempts,
                                                          base_delay=policy.base_delay,
                                                          max_delay=policy.max_delay,
                                                          seed=None))
            with lock:
                attempts_total += 1
                ok += 1
        except Exception:
            pass
        finally:
            with lock:
                latencies.append(time.perf_counter() - t0)

    with ThreadPoolExecutor(max_workers=WORKERS) as pool:
        list(pool.map(lambda _: one(), range(REQUESTS)))
    return latencies, ok


def attempts_count(url):
    with urllib.request.urlopen(url) as r:
        parts = r.read().decode().split(" ", 2)
    return int(parts[0]), parts[2] if len(parts) > 2 else ""


def main():
    policies = [
        retrylab.RetryPolicy("none", max_attempts=1),
        retrylab.RetryPolicy("fixed", max_attempts=4, base_delay=0.05),
        retrylab.RetryPolicy("exponential", max_attempts=4, base_delay=0.05),
        retrylab.RetryPolicy("exponential_jitter", max_attempts=4, base_delay=0.05),
    ]
    results = []
    for policy in policies:
        httpd, rec = make_server(failure_rate=FAILURE_RATE, seed=42)
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        port = httpd.server_address[1]
        base = "http://127.0.0.1:%d/" % port
        try:
            latencies, ok = run_policy(base, policy)
            total_attempts, times_csv = attempts_count(base + "stats")
            times = [float(x) for x in times_csv.split(",") if x]
            # The stats request itself is counted; drop its timestamp.
            times = times[:-1] if times else []
        finally:
            httpd.shutdown()
            httpd.server_close()
        warm = latencies[20:]
        p95 = statistics.quantiles(warm, n=20)[-1]
        duration = max(times) - min(times) if len(times) > 1 else 0.0
        peak = peak_in_window(times)
        avg_per_100ms = (total_attempts / duration * 0.1) if duration else 0.0
        results.append({
            "policy": policy.strategy,
            "requests": REQUESTS,
            "success_rate": round(ok / REQUESTS, 4),
            "attempts": total_attempts,
            "amplification": round(total_attempts / REQUESTS, 3),
            "median_latency_s": round(statistics.median(warm), 4),
            "p95_latency_s": round(p95, 4),
            "peak_requests_per_100ms": peak,
            "avg_requests_per_100ms": round(avg_per_100ms, 1),
            "burst_ratio": round(peak / avg_per_100ms, 2) if avg_per_100ms else None,
            "duration_s": round(duration, 2),
        })
        print(json.dumps(results[-1]))

    # How the trade changes with how broken the server is: 4 attempts vs none.
    curve = []
    for rate in (0.05, 0.30, 0.60):
        for strategy in ("none", "exponential_jitter"):
            policy = retrylab.RetryPolicy(strategy, max_attempts=1 if strategy == "none" else 4,
                                          base_delay=0.05)
            httpd, rec = make_server(failure_rate=rate, seed=42)
            threading.Thread(target=httpd.serve_forever, daemon=True).start()
            base = "http://127.0.0.1:%d/" % httpd.server_address[1]
            try:
                latencies, ok = run_policy(base, policy)
                total_attempts, _ = attempts_count(base + "stats")
            finally:
                httpd.shutdown()
                httpd.server_close()
            curve.append({"failure_rate": rate, "policy": strategy,
                          "success_rate": round(ok / REQUESTS, 4),
                          "attempts": total_attempts,
                          "amplification": round(total_attempts / REQUESTS, 3)})
            print(json.dumps(curve[-1]))

    out = {"server": {"failure_rate": FAILURE_RATE, "requests": REQUESTS, "workers": WORKERS,
                      "note": "one local server per policy, fixed seed, 127.0.0.1"},
           "policies": results,
           "failure_curve": curve}
    with open("results.json", "w", encoding="utf-8") as f:
        json.dump(out, f, indent=2)
    print("wrote results.json")


if __name__ == "__main__":
    main()
