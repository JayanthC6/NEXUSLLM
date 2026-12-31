"""Unit checks for diagnostic helpers; run with pytest benchmarks/test_profiling.py."""
import asyncio
from benchmarks.profiling import AppProfiler, Latencies
from benchmarks.resource_profile import cpu_percent_delta, summarize


def test_percentiles_empty_and_nearest_rank():
    values = Latencies()
    assert values.snapshot()["p95_ms"] is None
    for number in range(1, 101):
        values.add(number)
    assert values.snapshot() == {
        "count": 100, "sample_count": 100,
        "p50_ms": 50, "p95_ms": 95, "p99_ms": 99,
    }


def test_cpu_delta_and_missing_values():
    assert cpu_percent_delta(1, 1.5, 2) == 25
    assert cpu_percent_delta(None, 1, 2) is None
    assert cpu_percent_delta(2, 1, 2) is None
    assert cpu_percent_delta(1, 2, 0) is None
    assert summarize([], "gateway")["mean_cpu_percent"] is None


def test_wrap_counts_commands_and_restores_original():
    class FakeClient:
        async def execute_command(self, *args):
            if args[0] == "FAIL":
                raise ValueError("synthetic")
            return "ok"

    async def test():
        client = FakeClient()
        original = client.execute_command
        profiler = AppProfiler()
        profiler.start(client)
        try:
            assert await client.execute_command("GET", "ignored") == "ok"
            try:
                await client.execute_command("FAIL")
            except ValueError:
                pass
            profile = profiler.snapshot()
            assert profile["redis_commands"]["GET"]["count"] == 1
            assert profile["redis_commands"]["FAIL"]["count"] == 1
        finally:
            await profiler.stop()
        assert client.execute_command == original
    asyncio.run(test())


def test_in_process_cpu_accounting(monkeypatch):
    from benchmarks import profiling
    monkeypatch.setattr(profiling.time, "process_time", lambda: 5.5)
    monkeypatch.setattr(profiling.time, "perf_counter", lambda: 12.0)
    assert profiling.cpu_accounting(5.0, 10.0) == {
        "cpu_seconds": 0.5, "elapsed_seconds": 2.0, "mean_cpu_percent": 25.0,
    }
