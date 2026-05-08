# /// script
# requires-python = ">=3.9"
# ///
"""Project-root discovery.

Resolution order:
  1. --project-root CLI arg (if the caller passed one to argparse)
  2. AGENT_PROJECT_ROOT env var
  3. Walk up from cwd looking for a `.git/` directory or an explicit
     `.agent-root` marker file
  4. Fall back to cwd

If the project isn't a git repo, drop an empty `.agent-root` file at the
project root to mark it explicitly.
"""

from __future__ import annotations

import os
from pathlib import Path

DEFAULT_MARKERS: tuple[str, ...] = (".git", ".agent-root")


def find_project_root(
    start: Path | None = None,
    markers: tuple[str, ...] = DEFAULT_MARKERS,
    override: str | Path | None = None,
) -> Path:
    if override:
        return Path(override).expanduser().resolve()
    if env := os.environ.get("AGENT_PROJECT_ROOT"):
        return Path(env).expanduser().resolve()
    start = (start or Path.cwd()).resolve()
    for candidate in [start, *start.parents]:
        if any((candidate / m).exists() for m in markers):
            return candidate
    return start
