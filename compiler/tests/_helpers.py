"""Shared path, environment, and CLI invocation helpers for compiler unit tests."""

import os
import subprocess
import sys
from typing import Dict, List, Optional, Sequence, Union

TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
COMPILER_DIR = os.path.dirname(TESTS_DIR)
SRC_DIR = os.path.join(COMPILER_DIR, "src")


def ensure_src_on_path() -> None:
    """Insert compiler/src on sys.path so tests work without an editable install."""
    if SRC_DIR not in sys.path:
        sys.path.insert(0, SRC_DIR)


ensure_src_on_path()


def cli_env() -> Dict[str, str]:
    """Return a subprocess environment with compiler/src prepended to PYTHONPATH."""
    env = os.environ.copy()
    existing = env.get("PYTHONPATH", "")
    env["PYTHONPATH"] = SRC_DIR + (os.pathsep + existing if existing else "")
    return env


def run_cli(
    args: Sequence[str],
    *,
    input_data: Optional[Union[str, bytes]] = None,
    text: bool = True,
    **kwargs,
) -> subprocess.CompletedProcess:
    """Run `python -m motif` with the provided arguments and compiler source environment."""
    cmd: List[str] = [sys.executable, "-m", "motif", *args]
    return subprocess.run(
        cmd,
        input=input_data,
        capture_output=True,
        text=text,
        env=cli_env(),
        **kwargs,
    )
