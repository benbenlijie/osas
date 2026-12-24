"""Timing snapshots for in-flight Agent requests."""

from math import ceil

import watch85


def snapshot(s, now, last_output):
    """Report request timing without extending its deadline on output."""
    start = s["pending"]["at"]
    end = watch85.cutoff(s)
    valid_output = last_output is not None and start <= last_output <= now
    return {
        "cutoff": end,
        "projectLimited": end == s["deadline"],
        "elapsed": max(0, int(now - start)),
        "remaining": max(0, ceil(end - now)),
        "long": now >= start + 300,
        "lastOutput": last_output if valid_output else None,
    }
