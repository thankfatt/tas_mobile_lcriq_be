"""Chạy từng nhóm pytest trong process riêng và giới hạn thời gian mỗi nhóm."""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

GROUPS = ("tests/unit", "tests/integration", "tests/api", "tests/system")


def main() -> int:
    parser = argparse.ArgumentParser(description="Chạy test suite theo nhóm trong process riêng.")
    parser.add_argument("--timeout", type=int, default=90, help="Timeout mỗi nhóm, đơn vị giây.")
    args = parser.parse_args()
    if args.timeout <= 0:
        parser.error("--timeout phải lớn hơn 0")

    project_root = Path(__file__).resolve().parents[1]
    for group in GROUPS:
        print(f"\n=== Running {group} (timeout={args.timeout}s) ===", flush=True)
        try:
            result = subprocess.run(
                [sys.executable, "-m", "pytest", group, "-v"],
                cwd=project_root,
                check=False,
                timeout=args.timeout,
            )
        except subprocess.TimeoutExpired:
            print(
                f"[TIMEOUT] Nhóm {group} vượt quá {args.timeout}s. "
                "Runner dừng và KHÔNG đánh dấu nhóm này PASS.",
                file=sys.stderr,
                flush=True,
            )
            return 124
        if result.returncode != 0:
            print(
                f"[FAIL] Nhóm {group} trả exit code {result.returncode}.",
                file=sys.stderr,
                flush=True,
            )
            return result.returncode

    print("\nAll test groups completed successfully.", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
