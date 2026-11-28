# -*- coding: utf-8 -*-
"""FR-01 测试数据获取脚本（阶段 0）。

只做：下载 -> SHA256 校验 -> 用 mne 实际读取确认可用 -> 打印/记录真实元信息。
不做任何预处理或指标计算。数据缓存到 data/raw/（不入库），
哈希与元信息写入 scripts/test_data_manifest.json（入库，保证可追溯）。

用法（在项目根目录，用项目虚拟环境）：
    .venv/Scripts/python.exe scripts/fetch_test_data.py             # 下载并校验
    .venv/Scripts/python.exe scripts/fetch_test_data.py --verify-only
    .venv/Scripts/python.exe scripts/fetch_test_data.py --force

首次运行时期望哈希未知：实测 SHA256 写入清单；之后运行据此校验。
下载失败或哈希不符：清晰报错并以非零码退出，不静默继续。
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import requests

PROJECT_ROOT = Path(__file__).resolve().parent.parent
MANIFEST_PATH = PROJECT_ROOT / "scripts" / "test_data_manifest.json"
RAW_DIR = PROJECT_ROOT / "data" / "raw"

# 下载清单：覆盖「有事件」（S001R04 运动想象 T1/T2）与
# 「无事件/少事件」（S001R01 静息基线、EEGLAB 连续示例）两条路径。
DOWNLOADS = [
    {
        "dataset": "physionet_eegmmidb",
        "reader": "edf",
        "url": "https://physionet.org/files/eegmmidb/1.0.0/S001/S001R01.edf",
        "local_path": "data/raw/physionet_eegmmidb/S001R01.edf",
        "note": "resting baseline (eyes open)",
    },
    {
        "dataset": "physionet_eegmmidb",
        "reader": "edf",
        "url": "https://physionet.org/files/eegmmidb/1.0.0/S001/S001R04.edf",
        "local_path": "data/raw/physionet_eegmmidb/S001R04.edf",
        "note": "motor imagery, T1/T2 events",
    },
    {
        "dataset": "eeglab_sample",
        "reader": "eeglab",
        "url": "https://raw.githubusercontent.com/sccn/eeglab/develop/sample_data/eeglab_data.set",
        "local_path": "data/raw/eeglab_sample/eeglab_data.set",
        "note": "EEGLAB sample .set (requires companion .fdt)",
    },
    {
        "dataset": "eeglab_sample",
        "reader": "companion",
        "url": "https://raw.githubusercontent.com/sccn/eeglab/develop/sample_data/eeglab_data.fdt",
        "local_path": "data/raw/eeglab_sample/eeglab_data.fdt",
        "note": "companion float data for eeglab_data.set",
    },
]

MAX_ATTEMPTS = 3
CONNECT_TIMEOUT = 20
READ_TIMEOUT = 180


def log(msg: str) -> None:
    print(msg, flush=True)


def sha256_of(path: Path) -> tuple[str, int]:
    h = hashlib.sha256()
    size = 0
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
            size += len(chunk)
    return h.hexdigest(), size


def load_manifest() -> dict:
    if MANIFEST_PATH.exists():
        with open(MANIFEST_PATH, "r", encoding="utf-8") as f:
            return json.load(f)
    return {"generated_by": "scripts/fetch_test_data.py", "files": {}}


def save_manifest(manifest: dict) -> None:
    MANIFEST_PATH.parent.mkdir(parents=True, exist_ok=True)
    with open(MANIFEST_PATH, "w", encoding="utf-8", newline="\n") as f:
        json.dump(manifest, f, ensure_ascii=False, indent=2, sort_keys=True)
        f.write("\n")


def download(url: str, dest: Path) -> tuple[str, int]:
    """流式下载（跟随重定向），边下边算 SHA256。失败抛异常。"""
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_suffix(dest.suffix + ".part")
    last_err: Exception | None = None
    for attempt in range(1, MAX_ATTEMPTS + 1):
        try:
            log(f"  downloading (attempt {attempt}/{MAX_ATTEMPTS}): {url}")
            with requests.get(
                url,
                stream=True,
                allow_redirects=True,  # PhysioNet 会 302 到 S3，必须跟随
                timeout=(CONNECT_TIMEOUT, READ_TIMEOUT),
            ) as resp:
                resp.raise_for_status()
                h = hashlib.sha256()
                size = 0
                with open(part, "wb") as f:
                    for chunk in resp.iter_content(chunk_size=1024 * 1024):
                        if chunk:
                            f.write(chunk)
                            h.update(chunk)
                            size += len(chunk)
            if size == 0:
                raise IOError("downloaded 0 bytes")
            os.replace(part, dest)
            return h.hexdigest(), size
        except Exception as err:  # noqa: BLE001 - 网络错误统一重试后报错
            last_err = err
            log(f"  attempt {attempt} failed: {type(err).__name__}: {err}")
            if part.exists():
                part.unlink()
            if attempt < MAX_ATTEMPTS:
                time.sleep(2 * attempt)
    raise RuntimeError(f"download failed after {MAX_ATTEMPTS} attempts: {url}") from last_err


def ensure_file(entry: dict, manifest: dict, force: bool, verify_only: bool) -> None:
    """保证本地文件存在且哈希与清单一致；首次运行把实测哈希写入清单。"""
    rel = entry["local_path"]
    dest = PROJECT_ROOT / rel
    record = manifest["files"].setdefault(rel, {})
    expected = record.get("sha256")

    if verify_only:
        if not dest.exists():
            raise FileNotFoundError(
                f"missing cached file: {rel} (run without --verify-only to download)"
            )
        actual, size = sha256_of(dest)
        if expected is None:
            raise ValueError(
                f"no expected sha256 in manifest for {rel}; run fetch first to record it"
            )
        if actual != expected:
            raise ValueError(
                f"SHA256 MISMATCH for {rel}\n  expected: {expected}\n  actual:   {actual}"
            )
        if size != record.get("size_bytes"):
            raise ValueError(
                f"size mismatch for {rel}: expected {record.get('size_bytes')}, actual {size}"
            )
        log(f"[verify-ok] {rel} sha256={actual} size={size}")
        return

    if dest.exists() and not force:
        actual, size = sha256_of(dest)
        if expected is None:
            log(f"[record] {rel}: expected hash unknown, recording measured sha256={actual}")
        elif actual == expected:
            log(f"[skip] {rel} already cached, sha256 matches ({actual[:16]}...)")
            return
        else:
            raise ValueError(
                f"SHA256 MISMATCH for cached {rel}\n  expected: {expected}\n"
                f"  actual:   {actual}\n  use --force to re-download"
            )
    else:
        if force and dest.exists():
            log(f"[force] re-downloading {rel}")
        actual, size = download(entry["url"], dest)
        if expected is not None and actual != expected:
            dest.unlink()
            raise ValueError(
                f"SHA256 MISMATCH after download for {rel}\n"
                f"  expected: {expected}\n  actual:   {actual}\n  bad file removed"
            )
        record["downloaded_at"] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        log(f"[downloaded] {rel} sha256={actual} size={size}")

    record.update(
        {
            "url": entry["url"],
            "local_path": rel,
            "dataset": entry["dataset"],
            "reader": entry["reader"],
            "note": entry["note"],
            "sha256": actual,
            "size_bytes": size,
        }
    )
    record.setdefault("downloaded_at", datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"))


def _events_summary(raw) -> dict:
    import mne

    desc = list(raw.annotations.description)
    counts: dict[str, int] = {}
    for d in desc:
        counts[str(d)] = counts.get(str(d), 0) + 1
    n_events = len(desc)
    try:
        events, event_id = mne.events_from_annotations(raw, verbose="ERROR")
        n_events = len(events)
    except Exception:
        event_id = {}
    montage = raw.get_montage()
    return {
        "format": "raw (continuous)",
        "is_epoched": False,
        "n_channels": len(raw.ch_names),
        "sfreq_hz": float(raw.info["sfreq"]),
        "duration_s": round(raw.n_times / raw.info["sfreq"], 3),
        "n_events": n_events,
        "event_types": counts,
        "event_id_map": {str(k): int(v) for k, v in event_id.items()},
        "has_montage": montage is not None,
        "ch_names": list(raw.ch_names),
        "ch_types": sorted(set(raw.get_channel_types())),
    }


def read_metadata(entry: dict) -> dict:
    """用 mne 实际读取文件，返回真实元信息。读取失败抛异常。"""
    import mne

    path = PROJECT_ROOT / entry["local_path"]
    reader = entry["reader"]

    if reader == "companion":
        # .fdt 是 .set 的伴随二进制数据，mne 不单独读取；只报告文件事实。
        _, size = sha256_of(path)
        return {"format": "companion binary (.fdt)", "read_by_mne": False, "size_bytes": size}

    if reader == "edf":
        raw = mne.io.read_raw_edf(path, preload=False, verbose="ERROR")
        meta = _events_summary(raw)
        meta["reader_used"] = "mne.io.read_raw_edf"
        return meta

    if reader == "eeglab":
        try:
            raw = mne.io.read_raw_eeglab(path, preload=False, verbose="ERROR")
            meta = _events_summary(raw)
            meta["reader_used"] = "mne.io.read_raw_eeglab"
            return meta
        except Exception as raw_err:  # noqa: BLE001 - 如实记录后尝试 epochs 读取
            log(f"  read_raw_eeglab failed ({type(raw_err).__name__}: {raw_err}); "
                f"trying mne.read_epochs_eeglab")
            epochs = mne.read_epochs_eeglab(path, verbose="ERROR")
            counts: dict[str, int] = {}
            for code in epochs.events[:, 2]:
                key = str(code)
                for name, val in epochs.event_id.items():
                    if val == code:
                        key = name
                        break
                counts[key] = counts.get(key, 0) + 1
            montage = epochs.get_montage()
            meta = {
                "format": "epochs (segmented)",
                "is_epoched": True,
                "reader_used": "mne.read_epochs_eeglab",
                "raw_reader_error": f"{type(raw_err).__name__}: {raw_err}",
                "n_channels": len(epochs.ch_names),
                "sfreq_hz": float(epochs.info["sfreq"]),
                "n_epochs": len(epochs),
                "epoch_length_s": round(len(epochs.times) / epochs.info["sfreq"], 3),
                "total_data_s": round(len(epochs) * len(epochs.times) / epochs.info["sfreq"], 3),
                "n_events": int(len(epochs.events)),
                "event_types": counts,
                "has_montage": montage is not None,
                "ch_names": list(epochs.ch_names),
                "ch_types": sorted(set(epochs.get_channel_types())),
            }
            return meta

    raise ValueError(f"unknown reader kind: {reader}")


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass

    parser = argparse.ArgumentParser(description="Fetch and verify FR-01 test data (no fake data).")
    parser.add_argument("--verify-only", action="store_true",
                        help="only verify cached files against manifest and read with mne")
    parser.add_argument("--force", action="store_true", help="re-download even if cached")
    args = parser.parse_args()
    if args.verify_only and args.force:
        parser.error("--verify-only and --force are mutually exclusive")

    log(f"project root: {PROJECT_ROOT}")
    log(f"manifest:     {MANIFEST_PATH}")
    log(f"mode:         {'verify-only' if args.verify_only else ('force' if args.force else 'fetch')}")

    manifest = load_manifest()
    errors: list[str] = []

    for entry in DOWNLOADS:
        log(f"\n== {entry['local_path']} ==")
        try:
            ensure_file(entry, manifest, force=args.force, verify_only=args.verify_only)
        except Exception as err:  # noqa: BLE001 - 汇总后非零退出
            errors.append(f"{entry['local_path']}: {type(err).__name__}: {err}")
            log(f"[ERROR] {errors[-1]}")

    # 即使部分文件失败，也尝试读取已就绪的文件并输出真实元信息
    for entry in DOWNLOADS:
        rel = entry["local_path"]
        if any(e.startswith(rel + ":") for e in errors):
            continue
        try:
            meta = read_metadata(entry)
            manifest["files"].setdefault(rel, {})["metadata"] = meta
            log(f"\n-- metadata (measured by mne): {rel}")
            for key, value in meta.items():
                if key == "ch_names":
                    log(f"   ch_names ({len(value)}): {', '.join(value)}")
                else:
                    log(f"   {key}: {value}")
        except Exception as err:  # noqa: BLE001
            errors.append(f"{rel}: read failed: {type(err).__name__}: {err}")
            log(f"[ERROR] {errors[-1]}")

    if args.verify_only:
        log("\nverify-only: manifest unchanged (read-only mode)")
    else:
        save_manifest(manifest)
        log(f"\nmanifest saved: {MANIFEST_PATH}")

    if errors:
        log(f"\nFAILED with {len(errors)} error(s):")
        for e in errors:
            log(f"  - {e}")
        return 1
    log("\nALL OK: all files verified and readable by mne.")
    return 0


if __name__ == "__main__":
    sys.exit(main())