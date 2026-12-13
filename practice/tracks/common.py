"""Shared helpers: JSON Lines I/O, p95 timing and peak memory."""
import json
import math
import resource
import sys
import time
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Sequence

Row = Dict[str, Any]


def read_jsonl(path: Path) -> List[Row]:
    """Read a UTF-8 JSON Lines file, skipping blank lines."""
    with Path(path).open(encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def write_jsonl(path: Path, rows: Iterable[Row]) -> None:
    """Write one compact JSON object per line (UTF-8, nulls kept)."""
    with Path(path).open("w", encoding="utf-8") as f:
        for row in rows:
            f.write(json.dumps(row, separators=(",", ":"), ensure_ascii=False) + "\n")


def p95(samples: Sequence[float]) -> float:
    """Value at 1-based position ceil(0.95 * n) of the sorted samples."""
    ordered = sorted(samples)
    return ordered[math.ceil(0.95 * len(ordered)) - 1]


def time_lookups(fn: Callable[[Any], Any], items: Sequence[Any], passes: int = 5) -> List[int]:
    """Time every call separately, `passes` times over `items`; nanoseconds."""
    samples: List[int] = []
    for _ in range(passes):
        for item in items:
            start = time.perf_counter_ns()
            fn(item)
            samples.append(time.perf_counter_ns() - start)
    return samples


def peak_memory_mib() -> float:
    """Peak resident set size of this process in MiB."""
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return peak / (1024 * 1024 if sys.platform == "darwin" else 1024)
