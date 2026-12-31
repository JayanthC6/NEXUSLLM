"""Opt-in diagnostic instrumentation, never imported by the production app."""
import asyncio
import math
import time
from collections import deque
from contextlib import suppress

SAMPLE_LIMIT = 100_000
INTERVAL = 0.05


class Latencies:
    def __init__(self):
        self.count = 0
        self.samples = deque(maxlen=SAMPLE_LIMIT)

    def add(self, milliseconds):
        self.count += 1
        self.samples.append(milliseconds)

    def snapshot(self):
        values = sorted(self.samples)
        def percentile(p):
            return round(values[max(0, math.ceil(len(values) * p) - 1)], 3) if values else None
        return {
            "count": self.count, "sample_count": len(values),
            "p50_ms": percentile(0.50), "p95_ms": percentile(0.95),
            "p99_ms": percentile(0.99),
        }


def cpu_accounting(cpu_start, wall_start):
    """Use the process's own cumulative CPU clock over the entire interval."""
    cpu_seconds = time.process_time() - cpu_start
    elapsed = time.perf_counter() - wall_start
    return {
        "cpu_seconds": round(cpu_seconds, 6),
        "elapsed_seconds": round(elapsed, 6),
        "mean_cpu_percent": round(cpu_seconds / elapsed * 100, 2) if elapsed > 0 and cpu_seconds >= 0 else None,
    }


class AppProfiler:
    def __init__(self):
        self.http = Latencies()
        self.loop = Latencies()
        self.commands = {}
        self._task = None
        self._original_execute = None
        self._client = None
        self._cpu_start = None
        self._wall_start = None

    async def _probe(self):
        loop = asyncio.get_running_loop()
        while True:
            target = loop.time() + INTERVAL
            await asyncio.sleep(INTERVAL)
            self.loop.add(max(0, (loop.time() - target) * 1000))

    def start(self, client):
        self._cpu_start = time.process_time()
        self._wall_start = time.perf_counter()
        self._client = client
        original = client.execute_command
        self._original_execute = original

        async def measured(*args, **kwargs):
            # No command arguments or Redis data are retained.
            command = str(args[0]).upper() if args else "UNKNOWN"
            samples = self.commands.setdefault(command, Latencies()) if command not in self.commands else self.commands[command]
            started = time.perf_counter()
            try:
                return await original(*args, **kwargs)
            finally:
                samples.add((time.perf_counter() - started) * 1000)

        client.execute_command = measured
        self._task = asyncio.create_task(self._probe())

    async def stop(self):
        if self._task:
            self._task.cancel()
            with suppress(asyncio.CancelledError):
                await self._task
        if self._client is not None:
            self._client.execute_command = self._original_execute

    def snapshot(self):
        return {
            "asgi_http": self.http.snapshot(),
            "event_loop_lag": self.loop.snapshot(),
            "redis_commands": {name: samples.snapshot() for name, samples in self.commands.items()},
            "process_cpu": cpu_accounting(self._cpu_start, self._wall_start) if self._cpu_start is not None else None,
            "sample_limit": SAMPLE_LIMIT,
            "loop_probe_interval_ms": INTERVAL * 1000,
        }


class TimingMiddleware:
    def __init__(self, app, profiler):
        self.app = app
        self.profiler = profiler

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope.get("path") != "/api/v1/chat":
            await self.app(scope, receive, send)
            return
        start = time.perf_counter()
        try:
            await self.app(scope, receive, send)
        finally:
            self.profiler.http.add((time.perf_counter() - start) * 1000)
