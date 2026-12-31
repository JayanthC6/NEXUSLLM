"""Process sampling for the local benchmark runner."""
import subprocess
import time
from statistics import mean

import psutil
from redis import Redis

from benchmarks.common import REDIS_URL


def redis_cpu():
    try:
        with Redis.from_url(REDIS_URL, socket_connect_timeout=2, socket_timeout=2) as client:
            info = client.info("cpu")
            return float(info["used_cpu_sys"]) + float(info["used_cpu_user"])
    except Exception:
        return None


def cpu_percent_delta(first, last, seconds):
    if first is None or last is None or last < first or seconds <= 0:
        return None
    return round((last - first) / seconds * 100, 2)


def summarize(samples, prefix):
    cpus = [r[f"{prefix}_cpu_percent"] for r in samples if r[f"{prefix}_cpu_percent"] is not None]
    memory = [r[f"{prefix}_rss_mib"] for r in samples if r[f"{prefix}_rss_mib"] is not None]
    return {
        "mean_cpu_percent": round(mean(cpus), 2) if cpus else None,
        "peak_cpu_percent": round(max(cpus), 2) if cpus else None,
        "peak_rss_mib": round(max(memory), 2) if memory else None,
        "cpu_sample_count": len(cpus),
    }


def process_sample(process):
    try:
        return round(process.cpu_percent(), 2), round(process.memory_info().rss / (1024 * 1024), 2)
    except (psutil.NoSuchProcess, psutil.AccessDenied):
        return None, None


def run_profiled(command, *, server_pid, timeout, **kwargs):
    """Run and sample Locust + the gateway. Always reap the child."""
    first_cpu = redis_cpu()
    started = time.monotonic()
    gateway = psutil.Process(server_pid)
    gateway.cpu_percent()
    psutil.cpu_percent()
    locust = subprocess.Popen(command, **kwargs)
    samples = []
    try:
        loadgen = psutil.Process(locust.pid)
        loadgen.cpu_percent()
        while True:
            remaining = timeout - (time.monotonic() - started)
            if remaining <= 0:
                raise subprocess.TimeoutExpired(command, timeout)
            try:
                locust.wait(timeout=min(0.5, remaining))
                break
            except subprocess.TimeoutExpired:
                g_cpu, g_rss = process_sample(gateway)
                l_cpu, l_rss = process_sample(loadgen)
                samples.append({
                    "elapsed_seconds": round(time.monotonic() - started, 3),
                    "gateway_cpu_percent": g_cpu, "gateway_rss_mib": g_rss,
                    "locust_cpu_percent": l_cpu, "locust_rss_mib": l_rss,
                    "host_cpu_percent": psutil.cpu_percent(),
                })
    finally:
        if locust.poll() is None:
            locust.terminate()
            try:
                locust.wait(timeout=5)
            except subprocess.TimeoutExpired:
                locust.kill()
                locust.wait()
    last_cpu = redis_cpu()
    elapsed = time.monotonic() - started
    result = subprocess.CompletedProcess(command, locust.returncode)
    return result, {
        "elapsed_seconds": round(elapsed, 3),
        "sample_interval_seconds": 0.5,
        "gateway": summarize(samples, "gateway"),
        "locust": summarize(samples, "locust"),
        "host_mean_cpu_percent": round(mean(r["host_cpu_percent"] for r in samples), 2) if samples else None,
        "redis_mean_cpu_percent": cpu_percent_delta(first_cpu, last_cpu, elapsed),
        "samples": samples,
    }
