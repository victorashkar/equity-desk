"""Where a measurement was taken: the command, the machine and the code.

Every file the benchmark and the evaluation suite write under results/ carries
this record under "run", so each number in the README can be traced to the
command that produced it, the commit it ran on and the machine it ran on.
Timings depend on the machine; counts and scores do not.
"""

from __future__ import annotations

import os
import platform
import subprocess
import sys
from datetime import datetime
from importlib import metadata

from . import config

# Packages whose version can change a result or a timing.
PACKAGES = ("duckdb", "numpy", "pandas", "scikit-learn", "networkx")


def _sh(args: list[str]) -> str | None:
    try:
        out = subprocess.run(args, capture_output=True, text=True, timeout=5,
                             cwd=config.ROOT, check=True).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return None
    return out or None


# /usr/sbin is often not on PATH (cron, Airflow workers, some shells).
SYSCTL = next((p for p in ("/usr/sbin/sysctl", "/sbin/sysctl") if os.path.exists(p)), "sysctl")


def cpu_name() -> str | None:
    """The processor's marketing name (platform.processor() only says 'arm')."""
    if sys.platform == "darwin":
        return _sh([SYSCTL, "-n", "machdep.cpu.brand_string"])
    try:
        with open("/proc/cpuinfo") as f:
            for line in f:
                if line.lower().startswith("model name"):
                    return line.split(":", 1)[1].strip()
    except OSError:
        pass
    return platform.processor() or None


def memory_gb() -> float | None:
    if sys.platform == "darwin":
        b = _sh([SYSCTL, "-n", "hw.memsize"])
        return round(int(b) / 2**30, 1) if b and b.isdigit() else None
    try:
        return round(os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / 2**30, 1)
    except (ValueError, OSError, AttributeError):
        return None


def os_name() -> str:
    if sys.platform == "darwin":
        return f"macOS {platform.mac_ver()[0]}"
    return platform.platform(terse=True)


def versions() -> dict[str, str | None]:
    out: dict[str, str | None] = {"python": platform.python_version()}
    for p in PACKAGES:
        try:
            out[p] = metadata.version(p)
        except metadata.PackageNotFoundError:
            out[p] = None
    return out


def git_state() -> dict:
    commit = _sh(["git", "rev-parse", "--short=12", "HEAD"])
    status = _sh(["git", "status", "--porcelain", "--untracked-files=no", "--", "src", "data"])
    return {"commit": commit, "uncommitted_code_or_data": bool(status)}


def record(command: str) -> dict:
    """The run record written under "run" in a results file."""
    return {
        "command": command,
        "started_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "machine": {"os": os_name(), "arch": platform.machine(), "cpu": cpu_name(),
                    "cores": os.cpu_count(), "memory_gb": memory_gb()},
        "versions": versions(),
        **git_state(),
    }


def describe(run: dict) -> str:
    """One line for reports and the README: machine, Python and commit."""
    m = run["machine"]
    mem = f", {m['memory_gb']:g} GB" if m.get("memory_gb") else ""
    return (f"`{run['command']}` on {m['cpu'] or m['arch']} ({m['cores']} cores{mem}), "
            f"{m['os']}, Python {run['versions']['python']}, commit {run['commit']}"
            + (" with uncommitted changes" if run.get("uncommitted_code_or_data") else ""))
