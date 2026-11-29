"""FR-10 复现包：配置、环境、种子、复现脚本、manifest 与说明。

规范来源：specs/05-ui-report.md 第 3 节。
原始数据不入包，只记录 SHA256 与获取说明；reproduce.py 先校验依赖再运行。
"""

from __future__ import annotations

import hashlib
import json
import platform
import subprocess
import sys
import tomllib
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from core.step_record import StepRecord, Timer, software_versions
from reading.companions import find_bdf_event_file

PROJECT_ROOT = Path(__file__).resolve().parents[2]
LOCK_PATH = PROJECT_ROOT / "requirements.lock.txt"
TEST_DATA_MANIFEST = PROJECT_ROOT / "scripts" / "test_data_manifest.json"

LOCAL_FILE_NOTE = (
    "本地/派生文件，无公开下载地址；用 fetch_input.py --check <路径> 校验 SHA256 后传给 reproduce.py。"
)
PUBLIC_FILE_NOTE = "公开数据集；运行 fetch_input.py 按 URL 下载并校验 SHA256。"


def _project_identity() -> dict[str, str]:
    version = "unknown"
    try:
        pyproject = tomllib.loads(
            (PROJECT_ROOT / "pyproject.toml").read_text(encoding="utf-8")
        )
        version = str(pyproject["project"]["version"])
    except Exception:
        pass
    try:
        commit = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=PROJECT_ROOT, capture_output=True, text=True, check=True,
        ).stdout.strip()
    except Exception:
        commit = "unknown"
    return {"project_version": version, "git_commit": commit or "unknown"}


def _public_records() -> dict[str, dict]:
    if not TEST_DATA_MANIFEST.exists():
        return {}
    data = json.loads(TEST_DATA_MANIFEST.read_text(encoding="utf-8"))
    return data.get("files", {})


def _companion_paths(source: Path) -> list[Path]:
    """多文件格式的伴随数据：SET→FDT，BrainVision→EEG/VM RK，BDF→evt.bdf。"""
    suffix = source.suffix.lower()
    candidates: list[Path] = []
    if suffix == ".set":
        candidates = [source.with_suffix(".fdt")]
    elif suffix == ".vhdr":
        candidates = [source.with_suffix(".eeg"), source.with_suffix(".vmrk")]
    elif suffix == ".eeg":
        candidates = [source.with_suffix(".vhdr"), source.with_suffix(".vmrk")]
    elif suffix == ".bdf":
        event = find_bdf_event_file(source)
        if event is not None:
            candidates = [event]
    return [path for path in candidates if path.is_file() and path != source]


def _input_source(source: Path, digest: str) -> dict[str, Any]:
    """匹配公开清单并登记全部伴随文件；本地文件不猜来源，但登记哈希。"""
    records = _public_records()
    matched = next(
        (
            record for record in records.values()
            if record.get("sha256") == digest and record.get("url")
        ),
        None,
    )
    public_urls = {
        record.get("sha256"): record.get("url")
        for record in records.values()
        if record.get("sha256") and record.get("url")
    }
    companions = []
    for path in _companion_paths(source):
        companion_digest = _sha256(path)
        companions.append({
            "name": path.name,
            "sha256": companion_digest,
            "size_bytes": path.stat().st_size,
            "url": public_urls.get(companion_digest),
        })
    base = {
        "companions": sorted(companions, key=lambda item: item["name"]),
    }
    if matched is None:
        return {
            **base,
            "source_type": "local_file",
            "url": None,
            "dataset": None,
            "note": LOCAL_FILE_NOTE,
        }
    return {
        **base,
        "source_type": "public_dataset",
        "url": matched["url"],
        "dataset": matched.get("dataset"),
        "note": PUBLIC_FILE_NOTE,
    }

REPRODUCE_SCRIPT = r'''"""复现脚本：校验依赖版本 → 校验输入哈希 → 运行流水线 → 输出指标与解读 JSON。"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from importlib import metadata
from pathlib import Path


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def lock_pins(lock_path: Path) -> dict[str, str]:
    pins = {}
    for line in lock_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if "==" not in line or line.startswith("-"):
            continue
        name, version = line.split("==", 1)
        pins[name.split("[")[0].strip().lower()] = version.strip()
    return pins


def check_dependencies(lock_path: Path) -> bool:
    mismatches = []
    for name, expected in lock_pins(lock_path).items():
        try:
            actual = metadata.version(name)
        except metadata.PackageNotFoundError:
            mismatches.append(f"{name}: 未安装（期望 {expected}）")
            continue
        if actual != expected:
            mismatches.append(f"{name}: 实际 {actual}，期望 {expected}")
    if mismatches:
        print("[STOP] 依赖版本与复现包不一致，停止运行：", file=sys.stderr)
        for item in mismatches:
            print("  - " + item, file=sys.stderr)
        return False
    return True


def main() -> int:
    parser = argparse.ArgumentParser(description="EEG 分析复现脚本")
    parser.add_argument("--input", required=True, help="原始脑电主文件路径")
    parser.add_argument("--output", default="reproduced_metrics.json")
    parser.add_argument("--skip-dependency-check", action="store_true")
    args = parser.parse_args()

    base = Path(__file__).resolve().parent
    if not args.skip_dependency_check and not check_dependencies(base / "requirements.lock.txt"):
        return 2

    manifest = json.loads((base / "manifest.json").read_text(encoding="utf-8"))
    input_path = Path(args.input)
    if not input_path.exists():
        print(f"[STOP] 输入文件不存在：{input_path}", file=sys.stderr)
        return 3
    actual_hash = sha256_file(input_path)
    if actual_hash != manifest["input"]["sha256"]:
        print("[STOP] 输入文件哈希与 manifest 不一致。", file=sys.stderr)
        return 4
    companions = manifest["input"].get("companions", [])
    for companion in companions:
        companion_path = input_path.with_name(companion["name"])
        if not companion_path.exists():
            print(f"[STOP] 缺少伴随文件：{companion_path}", file=sys.stderr)
            return 5
        if sha256_file(companion_path) != companion["sha256"]:
            print(f"[STOP] 伴随文件哈希与 manifest 不一致：{companion_path}", file=sys.stderr)
            return 5

    import yaml
    from core.pipeline import run_pipeline
    from interpret.engine import interpret

    config = yaml.safe_load((base / "config.yaml").read_text(encoding="utf-8"))
    result = run_pipeline(input_path, config)
    metrics = {row["metric_id"]: row["value"] for row in result.analysis["metrics"]["table"]}
    interpretations = [item.to_dict() for item in interpret(result, config)]
    payload = {
        "input_hash": result.meta["input_hash"],
        "seed": config["meta"]["seed"],
        "n_records": len(result.records),
        "metrics": metrics,
        "interpretation": interpretations,
    }
    Path(args.output).write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, default=str), encoding="utf-8"
    )
    print(f"saved: {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
'''

FETCH_INPUT_SCRIPT = r'''"""按 manifest.json 记录的来源获取输入数据，并用 SHA256 校验。

原始数据不在复现包内。公开数据集从 manifest 记录的 URL 下载；
本地/派生文件无公开地址，只输出放置与校验指引，不猜来源。
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import urllib.request
from pathlib import Path


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def verify(path: Path, expected: str) -> bool:
    if not path.exists():
        print(f"[FAIL] 文件不存在：{path}", file=sys.stderr)
        return False
    actual = sha256_file(path)
    if actual != expected:
        print(
            f"[FAIL] SHA256 不匹配：{path}\n  期望: {expected}\n  实际: {actual}",
            file=sys.stderr,
        )
        return False
    print(f"[OK] SHA256 校验通过：{path}")
    return True


def download(url: str, dest: Path, expected: str) -> bool:
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_suffix(dest.suffix + ".part")
    print(f"[download] {url}")
    try:
        with urllib.request.urlopen(url, timeout=120) as response, part.open("wb") as handle:
            for chunk in iter(lambda: response.read(1 << 20), b""):
                handle.write(chunk)
        actual = sha256_file(part)
        if actual != expected:
            part.unlink(missing_ok=True)
            print(
                f"[FAIL] 下载后 SHA256 不匹配：{dest}\n  期望: {expected}\n  实际: {actual}",
                file=sys.stderr,
            )
            return False
        part.replace(dest)
    except Exception as err:  # noqa: BLE001 - 网络错误统一报错并以非零码退出
        part.unlink(missing_ok=True)
        print(f"[FAIL] 下载失败：{url}\n  {type(err).__name__}: {err}", file=sys.stderr)
        return False
    print(f"[OK] 已下载并校验：{dest}")
    return True


def main() -> int:
    parser = argparse.ArgumentParser(description="获取并校验复现输入数据")
    parser.add_argument("--output-dir", default="inputs", help="公开数据集的下载目录")
    parser.add_argument("--check", help="只校验指定文件的 SHA256，不下载")
    args = parser.parse_args()

    manifest_path = Path(__file__).resolve().parent / "manifest.json"
    info = json.loads(manifest_path.read_text(encoding="utf-8"))["input"]
    expected = info["sha256"]

    if args.check:
        input_path = Path(args.check)
        ok = verify(input_path, expected)
        for companion in info.get("companions", []):
            ok = verify(input_path.with_name(companion["name"]), companion["sha256"]) and ok
        return 0 if ok else 1

    if info.get("source_type") != "public_dataset" or not info.get("url"):
        print("该输入是本地/派生文件，无公开下载地址，不猜来源。")
        print(f"1) 向数据提供方取得 {info['name']}；")
        if info.get("companions"):
            print("   同时需要伴随文件：" + "、".join(
                companion["name"] for companion in info["companions"]
            ))
        print(
            f"2) 运行：python fetch_input.py --check <文件路径>"
            f"（校验主文件及伴随文件 SHA256；期望 {expected}）；"
        )
        print("3) 校验通过后：python reproduce.py --input <文件路径> --output metrics.json")
        return 1

    target = Path(args.output_dir) / info["name"]
    if target.exists() and sha256_file(target) == expected:
        print(f"[skip] 已存在且校验通过：{target}")
    elif not download(info["url"], target, expected):
        return 1

    for companion in info.get("companions", []):
        companion_path = target.with_name(companion["name"])
        if companion_path.exists() and sha256_file(companion_path) == companion["sha256"]:
            print(f"[skip] 已存在且校验通过：{companion_path}")
        elif not download(companion["url"], companion_path, companion["sha256"]):
            return 1

    print(f"\n下一步：python reproduce.py --input {target} --output metrics.json")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
'''

README_TEMPLATE = """# EEG 分析复现包

## 内容

- `config.yaml`：本次运行的完整配置快照
- `environment.txt`：Python / 平台 / 依赖锁文件
- `seed.txt`：随机种子
- `reproduce.py`：复现脚本（依赖校验 → 输入哈希校验 → 流水线 → 指标与解读 JSON）
- `fetch_input.py`：按 manifest 记录的 URL 获取输入并校验 SHA256（本地文件只给校验指引）
- `manifest.json`：输入 SHA256 与来源、软件版本、S01–S16 步骤记录摘要、ICLabel 权重版本/哈希
- `requirements.lock.txt`：第三方依赖锁定文件（复现脚本据此校验版本）

复现包不包含项目源码与原始数据。源码版本见 `manifest.json` 的 `software.project_version` 与 `software.git_commit`。
`manifest.json` 的 `audit_chain` 说明 S17_repro 记录为何不在包内（zip 自引用边界）。

**哈希口径**：报告概览中的「数据指纹（fingerprint）」是采样率 + 通道名 + 数据字节的指纹，
不是输入文件 SHA256；复现包 `manifest.json` 的 `input.sha256` 才是原始文件的 SHA256，
用于下载/放置前的文件校验，两者用途不同。

## 获取输入

公开数据集（`manifest.json` 的 `input.source_type` 为 `public_dataset`）：

```bash
python fetch_input.py --output-dir inputs
```

本地/派生文件（`source_type` 为 `local_file`，无公开下载地址）：

```bash
python fetch_input.py --check <原始文件路径>
```

`fetch_input.py` 只校验 SHA256，不猜测本地文件来源；校验通过后把该路径传给 `reproduce.py`。

## 干净环境重跑

以下命令在**项目源码根目录**（含 `pyproject.toml` 与 `src/`）执行；
`<复现包目录>` 指本包解压目录。`requirements.lock.txt` 只锁定第三方依赖，
不包含本项目，项目本体用 `-e .` 安装。

### uv

```bash
uv venv --python 3.12 .venv-repro
uv pip install -p .venv-repro/Scripts/python.exe -r <复现包目录>/requirements.lock.txt
uv pip install -p .venv-repro/Scripts/python.exe -e .
.venv-repro/Scripts/python.exe <复现包目录>/reproduce.py --input <原始文件路径> --output metrics.json
```

### pip

```bash
python -m venv .venv-repro
.venv-repro/Scripts/python.exe -m pip install -r <复现包目录>/requirements.lock.txt
.venv-repro/Scripts/python.exe -m pip install -e .
.venv-repro/Scripts/python.exe <复现包目录>/reproduce.py --input <原始文件路径> --output metrics.json
```

Linux / macOS 把 `Scripts/python.exe` 换成 `bin/python`。

依赖版本与 `requirements.lock.txt` 不一致时脚本会停止并列出差异。
指标一致性的占位容差为相对误差 ≤ {tolerance}（见 config.yaml 的 `repro.tolerance_rel`）。
"""


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _record_summary(record: StepRecord) -> dict[str, Any]:
    """manifest 用记录摘要：不含 figures 等本机路径，避免把绝对路径写入包内。"""
    return {
        "step_id": record.step_id,
        "order": record.order,
        "name": record.name,
        "requirement": record.requirement,
        "status": record.status,
        "reason": record.reason,
        "params": record.params,
        "metrics_after": record.metrics_after,
        "duration_s": record.duration_s,
        "input_hash": record.input_hash,
        "output_hash": record.output_hash,
        "software": record.software,
    }


@dataclass
class ReproBundle:
    path: Path
    record: StepRecord
    records: list[StepRecord] = field(default_factory=list)

    def __fspath__(self) -> str:
        return str(self.path)


def build_bundle(
    result: Any,
    input_path: str | Path,
    output_zip: str | Path,
    records: list[StepRecord] | None = None,
) -> ReproBundle:
    """生成复现包 zip；manifest 记录 S01–S16，S17_repro 随返回值提供。"""
    with Timer() as timer:
        source = Path(input_path)
        if not source.exists():
            raise FileNotFoundError(f"输入文件不存在：{source}")
        output = Path(output_zip)
        output.parent.mkdir(parents=True, exist_ok=True)

        if records is None:
            from export.report import build_report

            records = build_report(result, result.config_snapshot).records
        chain = [
            record for record in records
            if record.step_id not in ("S17_repro",)
        ]

        seed = result.config_snapshot["meta"]["seed"]
        tolerance = result.config_snapshot["repro"]["tolerance_rel"]
        environment = "\n".join([
            f"python: {sys.version.split()[0]}",
            f"platform: {platform.platform()}",
            f"machine: {platform.machine()}",
            "",
            "# requirements.lock.txt（仅第三方依赖；本项目用 -e . 单独安装）",
            LOCK_PATH.read_text(encoding="utf-8"),
        ])
        digest = _sha256(source)
        input_info = {
            "name": source.name,
            "sha256": digest,
            "size_bytes": source.stat().st_size,
        }
        input_info.update(_input_source(source, digest))
        s09 = next((record for record in chain if record.step_id == "S09_ica_classify"), None)
        weight = (s09.metrics_after or {}).get("iclabel_weight") if s09 else None
        if weight:
            dl_weights = weight
        elif s09 is not None:
            dl_weights = {
                "status": "not_used",
                "reason": s09.reason or "S09_ica_classify 未调用 ICLabel。",
            }
        else:
            dl_weights = {
                "status": "not_used",
                "reason": "S09_ica_classify 未执行，未调用 ICLabel。",
            }
        manifest = {
            "input": input_info,
            "software": {
                **(chain[0].software if chain else {}),
                **_project_identity(),
            },
            "seed": seed,
            "tolerance_rel": tolerance,
            "step_records": [_record_summary(record) for record in chain],
            "audit_chain": {
                "record_ids": [record.step_id for record in chain],
                "s17_note": (
                    "S17_repro 的 output_hash 是 zip 自身哈希；为避免自引用，"
                    "该记录随 build_bundle 返回值提供，不写入包内 manifest。"
                ),
            },
            "dl_weights": dl_weights,
        }
        files = {
            "config.yaml": yaml.safe_dump(
                result.config_snapshot, allow_unicode=True, sort_keys=False
            ),
            "environment.txt": environment,
            "seed.txt": f"{seed}\n",
            "reproduce.py": REPRODUCE_SCRIPT,
            "fetch_input.py": FETCH_INPUT_SCRIPT,
            "manifest.json": json.dumps(manifest, ensure_ascii=False, indent=2, default=str),
            "README.md": README_TEMPLATE.format(tolerance=tolerance),
            "requirements.lock.txt": LOCK_PATH.read_text(encoding="utf-8"),
        }
        with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            for name, content in files.items():
                archive.writestr(name, content)
        zip_hash = _sha256(output)
        repro_record = StepRecord(
            step_id="S17_repro", order=17, name="复现包生成", requirement="FR-10",
            params={"input_name": source.name, "n_chain_records": len(chain)},
            status="ok",
            reason=(
                f"生成复现包 {output.name}；manifest 记录 S01–S{len(chain):02d}，"
                "S17 记录随返回值提供（避免 zip 自引用）。"
            ),
            metrics_after={
                "bundle_size_bytes": output.stat().st_size,
                "n_step_records": len(chain),
                "s17_embedded_in_manifest": False,
            },
            duration_s=timer.elapsed,
            input_hash=chain[-1].output_hash if chain else "",
            output_hash=zip_hash,
            software=software_versions(),
        )
    repro_record.duration_s = timer.elapsed
    return ReproBundle(path=output, record=repro_record, records=[*chain, repro_record])