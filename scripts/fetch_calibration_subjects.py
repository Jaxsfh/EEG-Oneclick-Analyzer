"""多被试校准数据获取（阶段 2）。

用途：阈值校准必须用多个被试，不能只靠单条记录（用户要求，重新核对 reject_peak_to_peak_uv）。
数据不入库，只入库哈希清单 scripts/calibration_manifest.json。

用法：.venv/Scripts/python.exe scripts/fetch_calibration_subjects.py [--subjects 6] [--verify-only]
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
import urllib.request
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
MANIFEST_PATH = PROJECT_ROOT / "scripts" / "calibration_manifest.json"
CACHE_DIR = PROJECT_ROOT / "data" / "raw" / "physionet_eegmmidb"
BASE_URL = "https://physionet.org/files/eegmmidb/1.0.0"
RUNS = ("R01", "R04")


def log(msg: str) -> None:
    print(msg, flush=True)


def sha256_of(path: Path) -> tuple[str, int]:
    digest = hashlib.sha256()
    size = 0
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
            size += len(chunk)
    return digest.hexdigest(), size


def download(url: str, dest: Path) -> tuple[str, int]:
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".part")
    request = urllib.request.Request(url, headers={"User-Agent": "eeg-assistant-calibration/1.0"})
    with urllib.request.urlopen(request, timeout=120) as response, tmp.open("wb") as out:
        while True:
            chunk = response.read(1 << 20)
            if not chunk:
                break
            out.write(chunk)
    tmp.replace(dest)
    return sha256_of(dest)


def load_manifest() -> dict:
    if MANIFEST_PATH.exists():
        return json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    return {"files": {}}


def main() -> int:
    parser = argparse.ArgumentParser(description="Fetch multi-subject calibration data (no fake data).")
    parser.add_argument("--subjects", type=int, default=6, help="被试数量 S001..S00N")
    parser.add_argument("--verify-only", action="store_true")
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args()

    manifest = load_manifest()
    failures: list[str] = []
    for index in range(1, args.subjects + 1):
        subject = f"S{index:03d}"
        for run in RUNS:
            name = f"{subject}{run}.edf"
            url = f"{BASE_URL}/{subject}/{name}"
            dest = CACHE_DIR / name
            key = str(dest.relative_to(PROJECT_ROOT)).replace("\\", "/")
            entry = manifest["files"].get(key, {})
            expected = entry.get("sha256")

            if dest.exists() and not args.force:
                actual, size = sha256_of(dest)
                if expected and actual != expected:
                    log(f"[MISMATCH] {name}: 哈希不符，重新下载")
                elif args.verify_only:
                    log(f"[verify-ok] {name} ({size} B)")
                    continue
                else:
                    log(f"[skip] {name} 已缓存且哈希匹配")
                    manifest["files"][key] = {
                        **entry, "url": url, "local_path": key,
                        "sha256": actual, "size_bytes": size,
                    }
                    continue
            if args.verify_only:
                log(f"[MISSING] {name}: 缓存缺失，--verify-only 不下载")
                failures.append(name)
                continue
            try:
                actual, size = download(url, dest)
            except Exception as exc:
                log(f"[FAIL] {name}: {exc}")
                failures.append(name)
                continue
            if expected and actual != expected:
                log(f"[MISMATCH] {name}: 下载后哈希与清单不符")
                failures.append(name)
                continue
            manifest["files"][key] = {
                "url": url, "local_path": key, "sha256": actual, "size_bytes": size,
                "subject": subject, "run": run,
                "downloaded_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            }
            log(f"[ok] {name} ({size} B)")

    MANIFEST_PATH.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8"
    )
    log(f"manifest saved: {MANIFEST_PATH}")
    if failures:
        log(f"FAILED: {failures}")
        return 1
    log("ALL OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())