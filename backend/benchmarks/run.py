"""Repeatable, local-only benchmark runner (Windows/Linux/macOS)."""
import argparse
import csv
import datetime as dt
import json
import os
import platform
import socket
import subprocess
import sys
import time
import uuid
from pathlib import Path
from urllib.request import build_opener, ProxyHandler

from redis import Redis
from benchmarks.common import REDIS_URL, SCENARIOS, RATE_LIMIT

HERE = Path(__file__).resolve().parent
BACKEND = HERE.parent
OPENER = build_opener(ProxyHandler({}))


def bounded(low, high):
    def parse(value):
        number = int(value)
        if not low <= number <= high:
            raise argparse.ArgumentTypeError(f"Must be between {low} and {high}")
        return number
    return parse


def get_json(url):
    with OPENER.open(url, timeout=3) as response:
        return json.load(response)


def save_json(path, data):
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")


def free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def run_case(args, folder, scenario, users, repeat, client_type):
    folder.mkdir()
    run_id = uuid.uuid4().hex
    port = free_port()
    host = f"http://127.0.0.1:{port}"
    obs_path = folder / "observations.json"
    env = os.environ.copy()
    env.update({
        "NEXUS_BENCHMARK_RUN_ID": run_id,
        "NEXUS_BENCHMARK_PROFILE": "1" if args.profile else "0",
        "NEXUS_BENCHMARK_CLIENT": client_type,
        "NEXUS_BENCHMARK_LOAD_SECONDS": str(args.duration),
        "NEXUS_BENCHMARK_SCENARIO": scenario,
        "NEXUS_BENCHMARK_DELAY_MS": str(args.delay_ms),
        "NEXUS_BENCHMARK_HOST": host,
        "NEXUS_BENCHMARK_OBSERVATIONS": str(obs_path),
        "NO_PROXY": "127.0.0.1,localhost", "no_proxy": "127.0.0.1,localhost",
        "PYTHONUNBUFFERED": "1", "PYTHONOPTIMIZE": "0",
    })
    prefix = folder / "locust"
    print(f"Running {scenario}, {users} users, repeat {repeat}, client {client_type} ...", flush=True)
    with (folder / "server.log").open("w", encoding="utf-8") as log:
        server = subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "benchmarks.bench_app:app",
             "--host", "127.0.0.1", "--port", str(port),
             "--no-access-log", "--log-level", "warning"],
            cwd=BACKEND, env=env, stdout=log, stderr=subprocess.STDOUT,
        )
        try:
            deadline = time.monotonic() + 30
            while time.monotonic() < deadline:
                if server.poll() is not None:
                    raise RuntimeError("Benchmark server exited; see server.log")
                try:
                    ready = get_json(host + "/__benchmark/ready")
                    if ready == {"run_id": run_id, "scenario": scenario}:
                        break
                except (OSError, ValueError):
                    pass
                time.sleep(0.2)
            else:
                raise RuntimeError("Benchmark server not ready; see server.log")

            command = [
                sys.executable, "-m", "locust", "-f", str(HERE / "locustfile.py"),
                "--headless", "--host", host, "-u", str(users), "-r", str(users),
                "-t", f"{args.duration + 2}s", "--stop-timeout", "2",
                "--csv", str(prefix), "--html", str(folder / "report.html"),
                "--exit-code-on-error", "1",
            ]
            with (folder / "locust.log").open("w", encoding="utf-8") as locust_log:
                if args.profile:
                    from benchmarks.resource_profile import run_profiled
                    result, resources = run_profiled(
                        command, server_pid=server.pid, cwd=BACKEND, env=env,
                        stdout=locust_log, stderr=subprocess.STDOUT, timeout=args.duration + 45,
                    )
                    save_json(folder / "resource_profile.json", resources)
                else:
                    result = subprocess.run(
                        command, cwd=BACKEND, env=env, stdout=locust_log,
                        stderr=subprocess.STDOUT, timeout=args.duration + 45,
                    )

            server_metrics = get_json(host + "/__benchmark/metrics")
            save_json(folder / "server_metrics.json", server_metrics)
            final = json.loads(obs_path.read_text(encoding="utf-8"))
            if final.get("client") != client_type:
                raise RuntimeError("Load generator client mismatch")
            obs = final["observations"]
            stats = final["stats"]
            total = int(stats["Request Count"])
            failures = int(stats["Failure Count"])
            gemini = server_metrics["providers"]["gemini"]
            groq = server_metrics["providers"]["groq"]
            cache = server_metrics["cache"]
            rate = server_metrics["rate_limiting"]
            valid = obs.get("valid_200", 0)
            blocked = obs.get("valid_429", 0)
            checks = {
                "requests_recorded": total > 0,
                "no_unexpected_failures": failures == 0 and valid + blocked == total,
                "locust_exit_ok": result.returncode == 0,
            }
            if scenario == "cache-hit":
                checks["all_cache_hits_no_provider_calls"] = (
                    cache["cache_hits"] == total and not cache["cache_misses"]
                    and gemini["attempts"] == 0 and groq["attempts"] == 0
                )
            elif scenario == "failover":
                checks["successful_failover"] = (
                    gemini["failures"] >= 1 and groq["successes"] == valid
                    and obs.get("fallback_after_circuit_skip", 0) > 0
                )
            elif scenario == "rate-limit":
                checks["rate_limit_enforced"] = (
                    valid > 0 and blocked > 0 and rate["allowed_requests"] == valid
                    and rate["blocked_requests"] == blocked and rate["redis_errors"] == 0
                )
                # At <= 60 seconds there should be at most one 10-request window
                # unless stopping/draining crosses the boundary.
                if args.duration < 55:
                    checks["single_window_quota"] = valid == RATE_LIMIT
            else:
                checks["provider_called_for_each_request"] = (
                    gemini["successes"] == valid and groq["attempts"] == 0
                )
            save_json(folder / "checks.json", checks)
            row = {
                "scenario": scenario, "users": users, "repeat": repeat, "client": client_type,
                "requests": total, "valid_200": valid, "expected_429": blocked,
                "unexpected_failures": failures, "requests_per_second": round(float(stats["Requests/s"]), 2),
                "p50_ms": float(stats["50%"]), "p95_ms": float(stats["95%"]),
                "p99_ms": float(stats["99%"]),
                "gemini_attempts": gemini["attempts"], "groq_attempts": groq["attempts"],
                "cache_hit_percent": cache["cache_hit_rate"] if scenario == "cache-hit" else None,
                "fallback_after_primary_attempt": obs.get("fallback_after_primary_attempt", 0),
                "fallback_after_circuit_skip": obs.get("fallback_after_circuit_skip", 0),
                "checks_passed": all(checks.values()),
            }
            if args.profile:
                profile = server_metrics["diagnostics"]
                if profile is None:
                    raise RuntimeError("Server diagnostics unavailable")
                save_json(folder / "app_profile.json", profile)
                redis_command = "GET" if scenario == "cache-hit" else "EVAL" if scenario == "rate-limit" else None
                command_stats = profile["redis_commands"].get(redis_command, {})
                gateway_cpu = (profile.get("process_cpu") or {}).get("mean_cpu_percent")
                locust_cpu = (final.get("process_cpu") or {}).get("mean_cpu_percent")
                row.update({
                    "gateway_sampled_mean_cpu": resources["gateway"]["mean_cpu_percent"],
                    "locust_sampled_mean_cpu": resources["locust"]["mean_cpu_percent"],
                    "asgi_p95_ms": profile["asgi_http"]["p95_ms"],
                    "loop_p95_ms": profile["event_loop_lag"]["p95_ms"],
                    "redis_command": redis_command,
                    "redis_command_p95_ms": command_stats.get("p95_ms"),
                    "redis_command_count": command_stats.get("count", 0),
                    "gateway_mean_cpu": gateway_cpu,
                    "gateway_peak_cpu": resources["gateway"]["peak_cpu_percent"],
                    "gateway_peak_rss_mib": resources["gateway"]["peak_rss_mib"],
                    "locust_mean_cpu": locust_cpu,
                    "locust_peak_cpu": resources["locust"]["peak_cpu_percent"],
                    "locust_peak_rss_mib": resources["locust"]["peak_rss_mib"],
                    "host_mean_cpu": resources["host_mean_cpu_percent"],
                    "redis_mean_cpu": resources["redis_mean_cpu_percent"],
                })
            print(f"  {total} requests | {row['requests_per_second']} req/s | "
                  f"p95 {row['p95_ms']} ms | {failures} unexpected failures | "
                  f"{'PASS' if row['checks_passed'] else 'FAIL'}", flush=True)
            return row
        finally:
            if server.poll() is None:
                server.terminate()
                try:
                    server.wait(timeout=8)
                except subprocess.TimeoutExpired:
                    server.kill()
                    server.wait()


def report(root, rows, metadata):
    save_json(root / "summary.json", {"metadata": metadata, "cases": rows})
    if not rows:
        return
    with (root / "summary.csv").open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)

    lines = [
        "# NexusLLM synthetic benchmark report", "",
        "Single-process, local HTTP and Redis; simulated providers; no real LLM API or PostgreSQL logging.",
        "All latencies are client-observed milliseconds. Rate-limit latencies mix accepted and rejected requests.",
        "Throughput is total HTTP responses/requests recorded per second, not LLM completions per second.",
        "Load starts at test_start and lasts for the configured duration including ramp; a 2-second quiet drain follows. Locust reports throughput through its last recorded request.", "",
        f"Provider delay: {metadata['delay_ms']} ms; duration: {metadata['duration_seconds']} s per case; Redis: {metadata['redis_version']}.", "",
        "| Scenario | Users | Repeat | Client | Requests | Valid 200 | Expected 429 | Unexpected failures | Req/s | p50 ms | p95 ms | p99 ms | Checks |",
        "|---|---:|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|---|",
    ]
    for row in rows:
        fields = ["scenario", "users", "repeat", "client", "requests", "valid_200", "expected_429",
                  "unexpected_failures", "requests_per_second", "p50_ms", "p95_ms", "p99_ms"]
        lines.append("| " + " | ".join(str(row[key]) for key in fields) + " | " +
                     ("PASS" if row["checks_passed"] else "FAIL") + " |")
    lines.extend(["", "## Paired latency comparisons", "",
                  "Comparisons use rounded Locust p50 percentiles for the same concurrency and repeat. "
                  "Negative overhead is retained; small differences may be measurement noise.", ""])
    for client_type in metadata["clients"]:
        for users in sorted({row["users"] for row in rows}):
            for repeat in sorted({row["repeat"] for row in rows}):
                group = {r["scenario"]: r for r in rows if r["client"] == client_type and r["users"] == users and r["repeat"] == repeat and r["checks_passed"]}
                if "baseline" in group and "uncached" in group:
                    overhead = group["uncached"]["p50_ms"] - group["baseline"]["p50_ms"]
                    lines.append(f"- {client_type}, {users} users, repeat {repeat}: uncached minus baseline p50 = {overhead:.2f} ms.")
                if "uncached" in group and "cache-hit" in group and group["uncached"]["p50_ms"] > 0:
                    reduction = (1 - group["cache-hit"]["p50_ms"] / group["uncached"]["p50_ms"]) * 100
                    lines.append(f"- {client_type}, {users} users, repeat {repeat}: prewarmed cache p50 latency reduction = {reduction:.2f}%.")
    lines.extend(["", "## Interpretation limits", "",
                  "- Warm-cache results are not an observed production hit rate.",
                  "- Failover is a sustained synthetic outage; circuit recovery timing is not measured.",
                  "- Expected 429 responses are not counted as failures. See valid 200 separately.",
                  "- These results do not measure real model latency, cost, PostgreSQL logging, or production capacity.",
                  "- Inspect the per-case JSON, CSV, HTML and logs for supporting evidence."])
    if metadata.get("profile"):
        profile_report(root, rows)
    (root / "summary.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def profile_report(root, rows):
    lines = [
        "# NexusLLM diagnostic profile", "",
        "Profiling adds overhead; compare only like-for-like runs and use unprofiled runs for headline throughput.",
        "Mean gateway and Locust CPU use in-process cumulative CPU clock deltas relative to wall time, rather than sampled psutil CPU percentages.",
        "Process CPU is percent of one logical core (100% = one fully occupied core; may exceed 100%).",
        "Gateway CPU window starts after cache warmup and ends at the snapshot; Locust CPU covers test_start to test_stop. Sampled CPU and RSS remain in per-case resource profiles.",
        "Host CPU is percent of total logical CPU capacity. Redis CPU uses INFO CPU counter deltas.",
        "ASGI time includes request handling, serialization and send waits; Redis command time includes pool, network and scheduling.",
        "Event-loop delay is timer overshoot; it is not an exact measurement of blocking time.",
        "Sampled CPU and loop sampling include load-generator launch/ramp/drain. Values are diagnostic, not causal proof.",
        "Client vs server p95 cannot be subtracted to isolate network cost. Missing values are N/A.", "",
        "| Scenario | Users | Repeat | Client | Req/s | Client p95 ms | ASGI p95 ms | Redis command p95 ms | Loop lag p95 ms | Gateway mean CPU % | Locust mean CPU % | Redis mean CPU % | Host mean CPU % |",
        "|---|---:|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    keys = ["scenario", "users", "repeat", "client", "requests_per_second", "p95_ms", "asgi_p95_ms",
            "redis_command_p95_ms", "loop_p95_ms", "gateway_mean_cpu", "locust_mean_cpu",
            "redis_mean_cpu", "host_mean_cpu"]
    for row in rows:
        lines.append("| " + " | ".join(str(row[k]) if row[k] is not None else "N/A" for k in keys) + " |")
    if "requests" in {r["client"] for r in rows} and "fast" in {r["client"] for r in rows}:
        lines.extend(["", "## Paired load-generator comparison", "",
                      "Different HTTP clients exercise the same workload but have different implementation costs. Changes are not production speedups.", "",
                      "| Scenario | Users | Repeat | Requests client req/s | Fast client req/s | Difference % |",
                      "|---|---:|---:|---:|---:|---:|"])
        cases = {(r["scenario"], r["users"], r["repeat"], r["client"]): r for r in rows if r["checks_passed"]}
        for key in sorted({k[:3] for k in cases}):
            original = cases.get((*key, "requests"))
            fast = cases.get((*key, "fast"))
            if original and fast and original["requests_per_second"] > 0:
                old, new = original["requests_per_second"], fast["requests_per_second"]
                lines.append(f"| {key[0]} | {key[1]} | {key[2]} | {old:.2f} | {new:.2f} | {(new/old-1)*100:+.2f}% |")
    lines.extend(["", "Per-case resource_profile.json contains CPU/RSS samples; app_profile.json contains counts and timing percentiles. Summary CSV also includes peak CPU and RSS.", ""])
    (root / "profile_summary.md").write_text("\n".join(lines), encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--users", nargs="+", type=bounded(1, 100), default=[10])
    parser.add_argument("--duration", type=bounded(3, 120), default=15)
    parser.add_argument("--delay-ms", type=bounded(1, 2000), default=80)
    parser.add_argument("--repeats", type=bounded(1, 5), default=1)
    parser.add_argument("--scenarios", nargs="+", choices=SCENARIOS, default=list(SCENARIOS))
    parser.add_argument("--profile", action="store_true", help="Collect diagnostic timings, CPU and memory")
    parser.add_argument("--clients", nargs="+", choices=("requests", "fast"), default=["requests"],
                        help="Select original requests-based or FastHttpUser HTTP clients")
    args = parser.parse_args()
    args.users = list(dict.fromkeys(args.users))
    args.scenarios = list(dict.fromkeys(args.scenarios))
    args.clients = list(dict.fromkeys(args.clients))

    try:
        with Redis.from_url(REDIS_URL, socket_connect_timeout=3, socket_timeout=3) as redis:
            redis.ping()
            version = redis.info("server")["redis_version"]
    except Exception as error:
        parser.exit(1, f"Dedicated benchmark Redis unavailable: {type(error).__name__}. Start benchmarks/compose.yml first.\n")

    timestamp = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    root = HERE / "results" / f"{timestamp}-{uuid.uuid4().hex[:8]}"
    root.mkdir(parents=True)
    metadata = {
        "python": platform.python_version(), "platform": platform.platform(),
        "logical_cpus": os.cpu_count(), "redis_version": version,
        "delay_ms": args.delay_ms, "duration_seconds": args.duration,
        "users": args.users, "repeats": args.repeats, "scenarios": args.scenarios,
        "think_time_seconds": 0.01, "profile": args.profile, "clients": args.clients, "quiet_drain_seconds": 2,
    }
    save_json(root / "metadata.json", metadata)
    print(f"Results: {root}", flush=True)
    rows = []
    try:
        for users in args.users:
            for repeat in range(1, args.repeats + 1):
                clients = args.clients if repeat % 2 else list(reversed(args.clients))
                for scenario in args.scenarios:
                    for client_type in clients:
                        rows.append(run_case(args, root / f"{scenario}-u{users}-r{repeat}-{client_type}",
                                             scenario, users, repeat, client_type))
                        report(root, rows, metadata)
    except (Exception, KeyboardInterrupt) as error:
        print(f"Benchmark stopped: {error}. Inspect logs in {root}", file=sys.stderr)
        return 1
    print(f"Summary: {root / 'summary.md'}")
    if args.profile:
        print(f"Profile: {root / 'profile_summary.md'}")
    return 0 if all(row["checks_passed"] for row in rows) else 1


if __name__ == "__main__":
    sys.exit(main())
