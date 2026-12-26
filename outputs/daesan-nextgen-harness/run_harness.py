"""Unified Development Harness for Daesan 20x Knowledge Engine (P1 -> P3 -> LangGraph).

Stages:
  0. doctor     - Verify local toolchain, SQLite FTS5, production safety tripwire, and git state
  1. sandbox    - Provision isolated Markdown + SQLite sandbox (with misleading mtime & gypsum corpus)
  2. regression - Run existing repo gates (TS typecheck, search/RRF vitest, flow v2 suite, optional cargo)
  3. tdd        - Run all 7 TDD suites (22 tests) from outputs/daesan-nextgen-tdd-kit/
  4. gypsum     - Run Gypsum Board Current vs New 20x refinement benchmark (+45pt gate)
  5. artifacts  - Persist runs/latest.json and append runs/HISTORY.md
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import time
import unittest
from pathlib import Path
from typing import Any

HARNESS_DIR = Path(__file__).resolve().parent
REPO_ROOT = HARNESS_DIR.parents[1]
TDD_KIT_DIR = REPO_ROOT / "outputs" / "daesan-nextgen-tdd-kit"
ENGINE_DIR = REPO_ROOT / "outputs" / "daesan-nextgen-engine"
RUNS_DIR = HARNESS_DIR / "runs"

for p in (str(HARNESS_DIR), str(TDD_KIT_DIR), str(ENGINE_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

from gypsum_benchmark import compare_current_vs_new  # noqa: E402
from safety_guard import assert_isolated_path, get_git_state  # noqa: E402
from sandbox import IsolatedProjectSandbox  # noqa: E402


def _augmented_env() -> dict[str, str]:
    env = dict(os.environ)
    home = env.get("HOME", "")
    extra = f"{home}/.local-rust/bin:/opt/homebrew/bin:/usr/local/bin:/Users/zart/.cargo/bin"
    env["PATH"] = f"{extra}:{env.get('PATH', '')}"
    if home:
        env.setdefault("CARGO_HOME", f"{home}/.cargo")
    return env


def _run_cmd(cmd: list[str], cwd: Path = REPO_ROOT) -> dict[str, Any]:
    t0 = time.perf_counter()
    proc = subprocess.run(
        cmd,
        cwd=str(cwd),
        env=_augmented_env(),
        capture_output=True,
        text=True,
        check=False,
    )
    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 1)
    return {
        "cmd": " ".join(cmd),
        "exit_code": proc.returncode,
        "passed": proc.returncode == 0,
        "elapsed_ms": elapsed_ms,
        "stdout_tail": "\n".join(proc.stdout.strip().splitlines()[-8:]),
        "stderr_tail": "\n".join(proc.stderr.strip().splitlines()[-8:]),
    }


def stage_doctor() -> dict[str, Any]:
    env = _augmented_env()
    tools = {}
    for name in ("python3", "node", "npm", "npx", "cargo", "rustc"):
        tools[name] = shutil.which(name, path=env["PATH"])

    # Check SQLite FTS5
    fts5_ok = False
    try:
        conn = sqlite3.connect(":memory:")
        conn.execute("CREATE VIRTUAL TABLE _t USING fts5(x)")
        conn.close()
        fts5_ok = True
    except sqlite3.Error:
        fts5_ok = False

    # Verify production safety tripwire actively blocks ~/LLMWiki
    tripwire_ok = False
    try:
        assert_isolated_path("/Users/zart/LLMWiki/daesan-wiki-sync/wiki")
    except PermissionError:
        tripwire_ok = True

    git_state = get_git_state()
    passed = bool(tools["python3"] and tools["node"] and tools["npm"] and fts5_ok and tripwire_ok)
    return {
        "passed": passed,
        "python_version": sys.version.split()[0],
        "sqlite_version": sqlite3.sqlite_version,
        "fts5_available": fts5_ok,
        "safety_tripwire_active": tripwire_ok,
        "tools": tools,
        "cargo_warning": None if tools["cargo"] else "cargo not found in PATH — Rust cargo test will be SKIPPED until Rust toolchain is installed",
        "git": git_state,
    }


def stage_sandbox(run_id: str, keep: bool = False) -> dict[str, Any]:
    t0 = time.perf_counter()
    with IsolatedProjectSandbox(run_id=run_id, keep=keep) as sb:
        assert sb.ledger is not None
        # Verify real provisioned SQLite ledger + Markdown files
        mined = sb.ledger.mine_edge_candidates()
        gypsum_check = sb.ledger.search_hybrid_graph_rrf(
            "곰팡이가", as_of="2026-12-18", expand_hops=2
        )
        md_count = sum(1 for _ in (sb.root / "wiki").rglob("*.md"))
        elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 1)
        return {
            "passed": md_count == 17 and len(mined) >= 9 and any(
                r["rel_path"] == "wiki/gypsum/specs/knauf-catalog-g-e01.md" for r in gypsum_check
            ),
            "elapsed_ms": elapsed_ms,
            "markdown_files": md_count,
            "mined_candidates": len(mined),
            "kept_on_disk": keep,
            "sandbox_root": str(sb.root) if keep else "(cleaned up)",
        }


def stage_regression(cargo_path: str | None) -> dict[str, Any]:
    checks: dict[str, Any] = {}
    checks["ts_typecheck"] = _run_cmd(["npm", "run", "typecheck"])
    checks["vitest_search_p1"] = _run_cmd(
        [
            "npx",
            "vitest",
            "run",
            "src/lib/search-rrf.test.ts",
            "src/lib/search.scenarios.test.ts",
            "src/lib/search-p1.test.ts",
            "src/lib/embedding.test.ts",
        ]
    )
    checks["mcp_build"] = _run_cmd(["npm", "run", "mcp:build"])
    checks["mcp_test"] = _run_cmd(["npm", "run", "mcp:test"])
    checks["flow_v2_suite"] = _run_cmd(
        ["python3", "-B", "outputs/daesan-flow-2026-12-17/test_flow_suite.py"]
    )
    if cargo_path:
        checks["rust_cargo_test"] = _run_cmd(
            ["cargo", "test", "--manifest-path", "src-tauri/Cargo.toml"]
        )
    else:
        checks["rust_cargo_test"] = {
            "passed": True,
            "skipped": True,
            "reason": "cargo not installed in PATH",
        }

    passed = all(c["passed"] for c in checks.values())
    return {"passed": passed, "checks": checks}


def stage_tdd() -> dict[str, Any]:
    t0 = time.perf_counter()
    loader = unittest.TestLoader()
    suite = loader.discover(start_dir=str(TDD_KIT_DIR), pattern="test_*.py")
    stream = open(os.devnull, "w", encoding="utf-8")
    try:
        runner = unittest.TextTestRunner(stream=stream, verbosity=0)
        result = runner.run(suite)
    finally:
        stream.close()
    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 1)
    total = result.testsRun
    failed = len(result.failures) + len(result.errors)
    return {
        "passed": result.wasSuccessful(),
        "passed_count": total - failed,
        "total_count": total,
        "elapsed_ms": elapsed_ms,
        "failures": [str(f[0]) for f in result.failures] + [str(e[0]) for e in result.errors],
    }


def stage_gypsum() -> dict[str, Any]:
    t0 = time.perf_counter()
    report = compare_current_vs_new()
    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 1)
    passed = report["delta"] >= 45.0 and report["new_avg"] >= 95.0
    return {
        "passed": passed,
        "elapsed_ms": elapsed_ms,
        "current_avg": report["current_avg"],
        "new_avg": report["new_avg"],
        "delta": report["delta"],
        "new_insights_count": len(report["new_outputs"]),
    }


def stage_nextgen_e2e() -> dict[str, Any]:
    t0 = time.perf_counter()
    loader = unittest.TestLoader()
    suite = loader.discover(start_dir=str(ENGINE_DIR), pattern="test_*.py")
    stream = open(os.devnull, "w", encoding="utf-8")
    try:
        runner = unittest.TextTestRunner(stream=stream, verbosity=0)
        result = runner.run(suite)
    finally:
        stream.close()
    from p2_p5_pipeline import run_p2_p5_pipeline  # noqa: E402
    pipeline_summary = run_p2_p5_pipeline(":memory:", ":memory:", as_of="2026-12-18")
    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 1)
    total = result.testsRun
    failed = len(result.failures) + len(result.errors)
    return {
        "passed": result.wasSuccessful() and pipeline_summary["awaiting_human_count"] >= 4 and pipeline_summary["promoted_count"] == 0,
        "passed_count": total - failed,
        "total_count": total,
        "elapsed_ms": elapsed_ms,
        "multi_material_avg": pipeline_summary["multi_material_avg_score"],
        "avg_semantic_support_ratio": pipeline_summary["avg_semantic_support_ratio"],
        "awaiting_human_count": pipeline_summary["awaiting_human_count"],
        "cross_material_principles": len(pipeline_summary["cross_material_principles"]),
        "material_families": pipeline_summary["ingest"]["graph_stats"]["material_families"],
        "failures": [str(f[0]) for f in result.failures] + [str(e[0]) for e in result.errors],
    }


def save_artifacts(summary: dict[str, Any]) -> None:
    RUNS_DIR.mkdir(parents=True, exist_ok=True)
    latest_path = RUNS_DIR / "latest.json"
    latest_path.write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )

    history_path = RUNS_DIR / "HISTORY.md"
    if not history_path.exists():
        history_path.write_text(
            "# Daesan Next-Gen Harness Run History\n\n"
            "| Timestamp | HEAD | Mode | Overall | Regression | TDD | Gypsum (Cur -> New) | Cargo |\n"
            "| --- | --- | --- | :---: | :---: | :---: | :---: | :---: |\n",
            encoding="utf-8",
        )
    stages = summary["stages"]
    reg_s = "PASS" if stages.get("regression", {}).get("passed") else ("-" if "regression" not in stages else "FAIL")
    tdd = stages.get("tdd")
    tdd_s = f"{tdd['passed_count']}/{tdd['total_count']}" if tdd else "-"
    gyp = stages.get("gypsum")
    gyp_s = f"{gyp['current_avg']} -> {gyp['new_avg']} (+{gyp['delta']})" if gyp else "-"
    cargo_s = "OK" if stages.get("doctor", {}).get("tools", {}).get("cargo") else "SKIP"
    row = (
        f"| {summary['timestamp']} | `{summary['git_head']}` | `{summary['mode']}` | "
        f"{'PASS' if summary['overall_passed'] else 'FAIL'} | {reg_s} | {tdd_s} | {gyp_s} | {cargo_s} |\n"
    )
    with history_path.open("a", encoding="utf-8") as f:
        f.write(row)


def main() -> int:
    parser = argparse.ArgumentParser(description="Daesan 20x Knowledge Engine Dev Harness")
    parser.add_argument(
        "--mode",
        choices=("all", "doctor", "sandbox", "regression", "tdd", "gypsum", "nextgen_e2e"),
        default="all",
    )
    parser.add_argument("--keep-sandbox", action="store_true")
    args = parser.parse_args()

    now = dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    run_id = dt.datetime.now().strftime("run-%Y%m%d-%H%M%S")

    stages: dict[str, Any] = {}
    doc = stage_doctor()
    stages["doctor"] = doc

    if args.mode in ("all", "sandbox"):
        stages["sandbox"] = stage_sandbox(run_id=run_id, keep=args.keep_sandbox)
    if args.mode in ("all", "regression"):
        stages["regression"] = stage_regression(doc["tools"].get("cargo"))
    if args.mode in ("all", "tdd"):
        stages["tdd"] = stage_tdd()
    if args.mode in ("all", "gypsum"):
        stages["gypsum"] = stage_gypsum()
    if args.mode in ("all", "nextgen_e2e"):
        stages["nextgen_e2e"] = stage_nextgen_e2e()

    overall_passed = all(s["passed"] for s in stages.values())
    summary = {
        "timestamp": now,
        "run_id": run_id,
        "mode": args.mode,
        "git_branch": doc["git"]["branch"],
        "git_head": doc["git"]["head"],
        "overall_passed": overall_passed,
        "stages": stages,
    }
    save_artifacts(summary)

    print(f"=== DAESAN 20x DEV HARNESS [{args.mode}] ===")
    print(f"Branch: {summary['git_branch']} @ {summary['git_head']} | Safety Tripwire: {'ON' if doc['safety_tripwire_active'] else 'OFF'}")
    if doc["cargo_warning"]:
        print(f"Notice: {doc['cargo_warning']}")
    for name, res in stages.items():
        status = "PASS" if res["passed"] else "FAIL"
        extra = ""
        if name == "sandbox":
            extra = f" ({res['markdown_files']} md files, {res['mined_candidates']} mined candidates, {res['elapsed_ms']}ms)"
        elif name == "regression":
            parts = []
            for k, v in res["checks"].items():
                parts.append(f"{k}={'SKIP' if v.get('skipped') else ('PASS' if v['passed'] else 'FAIL')}")
            extra = " [" + ", ".join(parts) + "]"
        elif name == "tdd":
            extra = f" ({res['passed_count']}/{res['total_count']}, {res['elapsed_ms']}ms)"
        elif name == "gypsum":
            extra = f" (기존 {res['current_avg']}점 -> 신규 {res['new_avg']}점, +{res['delta']}점)"
        elif name == "nextgen_e2e":
            extra = f" ({res['passed_count']}/{res['total_count']}, 4개 자재군 평균 {res['multi_material_avg']}점, 공통원리 {res['cross_material_principles']}건, {res['elapsed_ms']}ms)"
        print(f"  - {name:<12}: {status}{extra}")
    print(f"Overall: {'GREEN (PASS)' if overall_passed else 'RED (FAIL)'}")
    print(f"Artifacts: outputs/daesan-nextgen-harness/runs/latest.json & HISTORY.md")
    return 0 if overall_passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
