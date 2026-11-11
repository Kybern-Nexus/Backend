"""Observe only the probe-owned API process; missing observations stay unknown."""

import asyncio
import time
from pathlib import Path


def snapshot(pid, proxies, started):
    values = {}
    try:
        for line in Path(f"/proc/{pid}/status").read_text().splitlines():
            key, _, value = line.partition(":")
            if key in {"VmRSS", "VmHWM", "Threads"}:
                values[key] = int(value.split()[0])
    except (OSError, ValueError):
        values = {}
    return {
        "elapsed_seconds": round(time.perf_counter() - started, 3),
        "rss_kib": values.get("VmRSS"),
        "peak_rss_kib": values.get("VmHWM"),
        "threads": values.get("Threads"),
        "proxy_writer_handles": [len(proxy.writers) for proxy in proxies],
    }


async def monitored(pid, proxies, operation, samples, interval=15):
    started = time.perf_counter()
    samples.append(snapshot(pid, proxies, started))

    async def collect():
        while True:
            await asyncio.sleep(interval)
            samples.append(snapshot(pid, proxies, started))

    collector = asyncio.create_task(collect(), name="reliability-resource-sampler")
    try:
        return await operation
    finally:
        collector.cancel()
        await asyncio.gather(collector, return_exceptions=True)
        samples.append(snapshot(pid, proxies, started))
