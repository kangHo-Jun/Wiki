"""CLI runner for the Daesan 20x Knowledge Engine TDD Test Kit."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def main() -> int:
    loader = unittest.TestLoader()
    suite = loader.discover(start_dir=str(ROOT), pattern="test_*.py")
    runner = unittest.TextTestRunner(verbosity=2)
    result = runner.run(suite)
    total = result.testsRun
    failed = len(result.failures) + len(result.errors)
    print(f"\n=== TDD KIT SUMMARY: {total - failed}/{total} PASSED ===")

    from gypsum_benchmark import compare_current_vs_new

    report = compare_current_vs_new()
    print("\n=== 석고보드 지식 추출 정교도 비교 (100점 만점) ===")
    print(
        f"기존 시스템 평균: {report['current_avg']}점  |  "
        f"신규 20x 엔진 평균: {report['new_avg']}점  (격차: +{report['delta']}점)"
    )
    print("\n[기존 시스템 실측]")
    for out, sc in zip(report["current_outputs"], report["current_scores"]):
        print(f" - ({sc['total']}점) [{out['verdict']}] {out['claim']}")
        print(f"   세부: {sc['breakdown']}")
    print("\n[신규 20x 엔진 추출]")
    for out, sc in zip(report["new_outputs"], report["new_scores"]):
        print(f" - ({sc['total']}점) [{out['principle_tag']}] {out['claim']}")
        print(f"   출처 {len(out['sources'])}건 | 세부: {sc['breakdown']}")
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    raise SystemExit(main())
