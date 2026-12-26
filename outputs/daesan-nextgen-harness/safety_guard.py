"""Production safety tripwires, worktree integrity checks, and full-span privacy firewall."""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
TDD_KIT_DIR = REPO_ROOT / "outputs" / "daesan-nextgen-tdd-kit"
if str(TDD_KIT_DIR) not in sys.path:
    sys.path.insert(0, str(TDD_KIT_DIR))

from contracts import assert_no_private_leak_fullspan  # noqa: E402

FORBIDDEN_PATH_TOKENS = (
    "LLMWiki",
    "daesan-wiki-sync",
    "raw/sources",
)


def assert_isolated_path(target_path: str | Path) -> Path:
    """Block any read/write target that points to production wiki or raw/sources."""
    resolved = Path(target_path).expanduser().resolve()
    raw_str = str(resolved)
    allowed_roots = (
        (REPO_ROOT / "outputs" / "daesan-nextgen-harness").resolve(),
        (REPO_ROOT / "outputs" / "daesan-nextgen-tdd-kit").resolve(),
        Path("/tmp").resolve(),
        Path("/private/tmp").resolve(),
    )
    if any(resolved == root or root in resolved.parents for root in allowed_roots):
        return resolved

    for token in FORBIDDEN_PATH_TOKENS:
        if token in raw_str:
            raise PermissionError(
                f"SAFETY TRIPWIRE: refusing to touch production path {raw_str!r} (matched {token!r})"
            )
    raise PermissionError(
        f"SAFETY TRIPWIRE: path {raw_str!r} is outside approved isolated harness sandboxes"
    )


def get_git_state() -> dict[str, Any]:
    """Read-only git snapshot (branch, HEAD, modified tracked files)."""
    def _run(args: list[str]) -> str:
        proc = subprocess.run(
            ["git", *args],
            cwd=str(REPO_ROOT),
            capture_output=True,
            text=True,
            check=False,
        )
        return proc.stdout.strip()

    branch = _run(["rev-parse", "--abbrev-ref", "HEAD"])
    head = _run(["rev-parse", "--short", "HEAD"])
    status_lines = [ln for ln in _run(["status", "--short"]).splitlines() if ln.strip()]
    modified_tracked = [
        ln[3:].strip() for ln in status_lines if not ln.startswith("??")
    ]
    return {
        "branch": branch,
        "head": head,
        "modified_tracked_count": len(modified_tracked),
        "modified_tracked": modified_tracked,
    }


class PrivacyFirewall:
    """Mandatory outbound prompt firewall blocking any private `w*` span leak."""

    def __init__(self, private_hits: dict[str, dict[str, Any]] | None = None, window: int = 10) -> None:
        self.private_hits = private_hits or {}
        self.window = window
        self.checked_calls = 0
        self.blocked_calls = 0

    def inspect_outbound(self, payload_text: str) -> None:
        self.checked_calls += 1
        try:
            assert_no_private_leak_fullspan(
                payload_text, self.private_hits, window=self.window
            )
        except ValueError:
            self.blocked_calls += 1
            raise
