"""Locust HTTP workload; launch via benchmarks.run rather than directly."""
import json
import os
import time
import gevent
from collections import Counter
from pathlib import Path
from urllib.parse import urlsplit

from locust import HttpUser, FastHttpUser, constant, events, task
from benchmarks.profiling import cpu_accounting
from benchmarks.common import SCENARIOS, payload

RUN_ID = os.environ.get("NEXUS_BENCHMARK_RUN_ID")
SCENARIO = os.environ.get("NEXUS_BENCHMARK_SCENARIO")
HOST = os.environ.get("NEXUS_BENCHMARK_HOST", "")
if not RUN_ID or SCENARIO not in SCENARIOS or urlsplit(HOST).hostname != "127.0.0.1":
    raise RuntimeError("Use the local benchmark runner")

LOAD_SECONDS = int(os.environ["NEXUS_BENCHMARK_LOAD_SECONDS"])
CLIENT = os.environ.get("NEXUS_BENCHMARK_CLIENT", "requests")
if CLIENT not in ("requests", "fast"):
    raise RuntimeError("Invalid benchmark HTTP client")
USER_BASE = FastHttpUser if CLIENT == "fast" else HttpUser
OBS = Counter()
BODY = payload(RUN_ID, SCENARIO)
CPU_START = None
WALL_START = None


@events.test_start.add_listener
def start_cpu_measurement(environment, **kwargs):
    global CPU_START, WALL_START
    CPU_START = time.process_time()
    WALL_START = time.perf_counter()


class BenchmarkUser(USER_BASE):
    host = HOST
    wait_time = constant(0.01)
    network_timeout = 10.0
    connection_timeout = 10.0
    max_retries = 0

    @task
    def chat(self):
        # Stop generating new work before Locust shuts down. Both HTTP clients
        # get the same active interval and a 2-second quiet drain.
        if WALL_START is not None and time.perf_counter() - WALL_START >= LOAD_SECONDS:
            gevent.sleep(0.2)
            return
        if self.host != HOST:
            raise RuntimeError("Remote targets are not allowed")
        timeout = {"timeout": 10} if CLIENT == "requests" else {}
        with self.client.post(
            "/api/v1/chat", json=BODY, name=SCENARIO,
            catch_response=True, allow_redirects=False, **timeout,
        ) as response:
            OBS[f"http_{response.status_code}"] += 1
            if SCENARIO == "rate-limit" and response.status_code == 429:
                try:
                    assert int(response.headers.get("Retry-After", "0")) >= 1
                except (ValueError, AssertionError):
                    response.failure("429 without valid Retry-After")
                else:
                    OBS["valid_429"] += 1
                    response.success()
                return
            if response.status_code != 200:
                response.failure(f"Unexpected HTTP {response.status_code}")
                return
            try:
                data = response.json()
                assert data["provider"] == ("groq" if SCENARIO == "failover" else "gemini")
                assert data["cache_hit"] == (SCENARIO == "cache-hit")
                assert data["fallback_used"] == (SCENARIO == "failover")
                if SCENARIO == "cache-hit":
                    assert not data["attempted_providers"]
                if SCENARIO == "failover":
                    assert "groq" in data["attempted_providers"]
                    if "gemini" in data["attempted_providers"]:
                        OBS["fallback_after_primary_attempt"] += 1
                    elif "gemini" in data["skipped_providers"]:
                        OBS["fallback_after_circuit_skip"] += 1
                    else:
                        raise AssertionError("Missing primary routing metadata")
                if SCENARIO in ("uncached", "rate-limit"):
                    assert data["attempted_providers"] == ["gemini"]
            except (ValueError, KeyError, TypeError, AssertionError):
                OBS["invalid_response"] += 1
                response.failure("Unexpected response content or routing metadata")
            else:
                OBS["valid_200"] += 1
                response.success()


@events.test_stop.add_listener
def save_observations(environment, **kwargs):
    stats = environment.stats.total
    final = {
        "observations": dict(OBS),
        "client": CLIENT,
        "process_cpu": cpu_accounting(CPU_START, WALL_START) if CPU_START is not None else None,
        "stats": {
            "Request Count": stats.num_requests,
            "Failure Count": stats.num_failures,
            "Requests/s": stats.total_rps,
            "50%": stats.get_response_time_percentile(0.50) if stats.num_requests else 0,
            "95%": stats.get_response_time_percentile(0.95) if stats.num_requests else 0,
            "99%": stats.get_response_time_percentile(0.99) if stats.num_requests else 0,
        },
    }
    Path(os.environ["NEXUS_BENCHMARK_OBSERVATIONS"]).write_text(
        json.dumps(final, indent=2), encoding="utf-8"
    )
