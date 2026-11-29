"""FR-10 复现包。规范：01-requirements.md FR-10、05-ui-report.md 第 3 节。"""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

from core.pipeline import run_pipeline
from export.repro import build_bundle
from interpret.engine import interpret

PROJECT_ROOT = Path(__file__).resolve().parents[1]
REQUIRED_FILES = {
    "config.yaml", "environment.txt", "seed.txt", "reproduce.py",
    "fetch_input.py", "manifest.json", "README.md", "requirements.lock.txt",
}
MACHINE_PATH = re.compile(r"(?<![A-Za-z])[A-Za-z]:[\\/]|file:///")


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _extract(bundle: Path, destination: Path) -> Path:
    with zipfile.ZipFile(bundle) as archive:
        archive.extractall(destination)
    return destination


def _run(command: list[str], env: dict, **kwargs) -> subprocess.CompletedProcess:
    prepared = {**env, "PYTHONIOENCODING": "utf-8"}
    return subprocess.run(
        command, capture_output=True, text=True, encoding="utf-8",
        errors="replace", env=prepared, **kwargs,
    )


def _venv_python(venv: Path) -> Path:
    if os.name == "nt":
        return venv / "Scripts" / "python.exe"
    return venv / "bin" / "python"


@pytest.fixture(scope="module")
def repro_setup(short_edf, default_config, tmp_path_factory):
    result = run_pipeline(short_edf, default_config)
    directory = tmp_path_factory.mktemp("repro_bundle")
    bundle = build_bundle(result, short_edf, directory / "repro.zip")
    return result, bundle, directory


def test_fr10_repro_bundle_contents(repro_setup, short_edf, default_config):
    _, bundle, _ = repro_setup
    with zipfile.ZipFile(bundle) as archive:
        names = set(archive.namelist())
        assert REQUIRED_FILES <= names
        assert not any(name.endswith((".edf", ".set", ".fdt")) for name in names)
        manifest = json.loads(archive.read("manifest.json"))
        input_info = manifest["input"]
        assert input_info["name"] == Path(short_edf).name
        assert input_info["sha256"] == _sha256(Path(short_edf))
        assert input_info["source_type"] == "local_file"
        assert input_info["url"] is None
        assert input_info["companions"] == []
        assert manifest["seed"] == default_config["meta"]["seed"]
        assert manifest["software"]["mne"]
        assert manifest["step_records"]
        assert manifest["tolerance_rel"] == default_config["repro"]["tolerance_rel"]
        assert archive.read("seed.txt").decode().strip() == str(default_config["meta"]["seed"])
        environment = archive.read("environment.txt").decode()
        assert "python:" in environment
        assert "requirements.lock.txt" in environment
        assert not any(
            line.startswith("-e ") for line in environment.splitlines()
        ), "environment.txt 不得包含本项目 editable 行"
        readme = archive.read("README.md").decode()
        assert "原始数据不在包内" in readme or "不包含项目源码与原始数据" in readme
        assert "fetch_input.py" in readme
        assert "uv pip install" in readme
        assert "pip install -r" in readme
        assert "pip install -e ." in readme
        assert "<复现包目录>" in readme


def test_fr10_manifest_audit_chain(repro_setup):
    """审查 02 M13：manifest 记录 S01–S16，S17_repro 随返回值提供。"""
    _, bundle, _ = repro_setup
    with zipfile.ZipFile(bundle) as archive:
        manifest = json.loads(archive.read("manifest.json"))
    ids = [record["step_id"] for record in manifest["step_records"]]
    assert ids == [
        "S01_read", "S02_healthcheck", "S03_notch", "S04_bandpass",
        "S05_bads_detect", "S06_bads_interpolate", "S07_rereference",
        "S08_ica_fit", "S09_ica_classify", "S10_ica_apply", "S11_epoch",
        "S12_spectrum", "S13_erp", "S14_metrics", "S15_interpret", "S16_report",
    ]
    assert manifest["audit_chain"]["s17_note"]
    assert bundle.record.step_id == "S17_repro"
    assert bundle.record.output_hash == _sha256(bundle.path)
    assert [record.step_id for record in bundle.records][-1] == "S17_repro"
    assert len(bundle.records) == 17


def test_fr10_manifest_dl_weights(repro_setup):
    """审查 02 M14：ICLabel 权重版本/文件名/SHA256 写入 manifest。"""
    _, bundle, _ = repro_setup
    with zipfile.ZipFile(bundle) as archive:
        manifest = json.loads(archive.read("manifest.json"))
    weights = manifest["dl_weights"]
    assert weights["library"] == "mne-icalabel"
    assert weights["model_name"] == "ICLabel"
    assert weights["status"] == "pinned"
    assert weights["weight_file"]
    assert len(weights["sha256"]) == 64
    assert "1–100" in weights["input_band_assumption"]


def test_fr10_manifest_dl_weights_not_used(real_epoched_set, default_config, tmp_path):
    """未调用 ICLabel 时必须显式写 not_used + 原因，不得只留 null。"""
    result = run_pipeline(real_epoched_set, default_config)
    bundle = build_bundle(result, real_epoched_set, tmp_path / "epoched_repro.zip")
    with zipfile.ZipFile(bundle) as archive:
        manifest = json.loads(archive.read("manifest.json"))
    weights = manifest["dl_weights"]
    assert weights["status"] == "not_used"
    assert weights["reason"]
    assert "ICA" in weights["reason"] or "分段" in weights["reason"]


def test_fr10_manifest_software_identity(repro_setup):
    """审查 03 L4：manifest.software 记录项目版本与 git commit（或 unknown）。"""
    _, bundle, _ = repro_setup
    with zipfile.ZipFile(bundle) as archive:
        software = json.loads(archive.read("manifest.json"))["software"]
    assert software["project_version"] == "1.1.0"
    assert software["git_commit"] == "unknown" or re.fullmatch(
        r"[0-9a-f]{40}", software["git_commit"]
    )


def test_fr10_input_hash_recorded(repro_setup, short_edf):
    _, bundle, _ = repro_setup
    with zipfile.ZipFile(bundle) as archive:
        manifest = json.loads(archive.read("manifest.json"))
    assert manifest["input"]["sha256"] == _sha256(Path(short_edf))
    assert manifest["input"]["size_bytes"] == Path(short_edf).stat().st_size


def test_fr10_input_source_for_public_dataset(
    repro_setup, physionet_r04, eeglab_set, tmp_path
):
    """公开数据输入必须记录真实来源 URL；.set 必须带 .fdt 伴随来源。"""
    result, _, _ = repro_setup

    edf_bundle = build_bundle(result, physionet_r04, tmp_path / "edf.zip")
    with zipfile.ZipFile(edf_bundle) as archive:
        edf_input = json.loads(archive.read("manifest.json"))["input"]
    assert edf_input["source_type"] == "public_dataset"
    assert edf_input["dataset"] == "physionet_eegmmidb"
    assert edf_input["url"] == (
        "https://physionet.org/files/eegmmidb/1.0.0/S001/S001R04.edf"
    )
    assert edf_input["sha256"] == _sha256(Path(physionet_r04))
    assert edf_input["companions"] == []

    set_bundle = build_bundle(result, eeglab_set, tmp_path / "set.zip")
    with zipfile.ZipFile(set_bundle) as archive:
        set_input = json.loads(archive.read("manifest.json"))["input"]
    assert set_input["source_type"] == "public_dataset"
    assert set_input["dataset"] == "eeglab_sample"
    assert set_input["url"].endswith("/sample_data/eeglab_data.set")
    companions = {item["name"]: item for item in set_input["companions"]}
    assert "eeglab_data.fdt" in companions
    assert companions["eeglab_data.fdt"]["url"].endswith("/sample_data/eeglab_data.fdt")
    assert companions["eeglab_data.fdt"]["sha256"] == _sha256(
        Path(eeglab_set).with_suffix(".fdt")
    )


def test_fr10_fetch_input_local_and_check(repro_setup, short_edf, tmp_path, subprocess_env):
    _, bundle, _ = repro_setup
    extract = _extract(bundle, tmp_path / "bundle")
    fetch = extract / "fetch_input.py"

    guidance = _run([sys.executable, str(fetch)], subprocess_env, cwd=str(extract), timeout=120)
    assert guidance.returncode == 1
    assert "本地/派生文件" in guidance.stdout
    assert _sha256(Path(short_edf)) in guidance.stdout

    passed = _run(
        [sys.executable, str(fetch), "--check", str(short_edf)],
        subprocess_env, cwd=str(extract), timeout=120,
    )
    assert passed.returncode == 0
    assert "SHA256 校验通过" in passed.stdout

    tampered = tmp_path / "tampered.edf"
    tampered.write_bytes(Path(short_edf).read_bytes() + b"x")
    failed = _run(
        [sys.executable, str(fetch), "--check", str(tampered)],
        subprocess_env, cwd=str(extract), timeout=120,
    )
    assert failed.returncode == 1
    assert "SHA256 不匹配" in failed.stderr


def test_fr10_fetch_input_downloads_and_verifies(
    repro_setup, short_edf, tmp_path, subprocess_env
):
    """下载路径实测：用本地 file:// 源，不访问外网。"""
    _, bundle, _ = repro_setup
    extract = _extract(bundle, tmp_path / "bundle")
    manifest_path = extract / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

    source = tmp_path / "source" / manifest["input"]["name"]
    source.parent.mkdir()
    shutil.copy2(short_edf, source)
    manifest["input"].update({
        "source_type": "public_dataset",
        "url": source.as_uri(),
        "dataset": "test_local_url",
        "companions": [],
        "note": "测试用本地 URL",
    })
    manifest_path.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    downloads = tmp_path / "downloads"
    completed = _run(
        [sys.executable, str(extract / "fetch_input.py"), "--output-dir", str(downloads)],
        subprocess_env, cwd=str(extract), timeout=120,
    )
    assert completed.returncode == 0, completed.stderr[-1000:]
    downloaded = downloads / manifest["input"]["name"]
    assert _sha256(downloaded) == manifest["input"]["sha256"]

    again = _run(
        [sys.executable, str(extract / "fetch_input.py"), "--output-dir", str(downloads)],
        subprocess_env, cwd=str(extract), timeout=120,
    )
    assert again.returncode == 0
    assert "已存在且校验通过" in again.stdout


def test_fr10_no_machine_paths_in_bundle(repro_setup):
    """S1：复现包与 lock 不得写死本机盘符或绝对路径。"""
    _, bundle, _ = repro_setup
    with zipfile.ZipFile(bundle) as archive:
        texts = {
            name: archive.read(name).decode("utf-8", errors="ignore")
            for name in archive.namelist()
        }
    root_variants = (str(PROJECT_ROOT), PROJECT_ROOT.as_posix())
    for name, text in texts.items():
        match = MACHINE_PATH.search(text)
        assert match is None, f"{name} 含本机路径：{match.group(0)}"
        for root in root_variants:
            assert root not in text, f"{name} 含项目绝对路径：{root}"
        if name == "requirements.lock.txt":
            assert not any(line.startswith("-e ") for line in text.splitlines())


def test_fr10_dependency_mismatch_stops(repro_setup, short_edf, tmp_path, subprocess_env):
    _, bundle, _ = repro_setup
    extract = _extract(bundle, tmp_path / "bundle")
    lock = extract / "requirements.lock.txt"
    lock.write_text(
        lock.read_text(encoding="utf-8").replace("mne==1.13.2", "mne==0.0.1"),
        encoding="utf-8",
    )
    completed = _run(
        [
            sys.executable, str(extract / "reproduce.py"),
            "--input", str(short_edf), "--output", str(tmp_path / "out.json"),
        ],
        subprocess_env, timeout=300,
    )
    assert completed.returncode == 2
    assert "依赖版本与复现包不一致" in completed.stderr


@pytest.mark.slow
def test_fr10_isolated_clean_env_rerun_consistent(
    repro_setup, short_edf, default_config, tmp_path, subprocess_env
):
    """隔离目录：复现包与项目源码复制到系统临时目录，从包内 lock 安装后重跑。"""
    result, bundle, _ = repro_setup
    if shutil.which("uv") is None:
        pytest.skip("uv 不可用，无法创建干净环境")

    isolated = tmp_path / "isolated"
    source = isolated / "project"
    source.mkdir(parents=True)
    shutil.copytree(
        PROJECT_ROOT / "src", source / "src",
        ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "*.egg-info", ".pytest_cache"),
    )
    shutil.copy2(PROJECT_ROOT / "pyproject.toml", source / "pyproject.toml")
    bundle_dir = _extract(bundle, isolated / "bundle")
    input_dir = isolated / "input"
    input_dir.mkdir()
    input_copy = input_dir / Path(short_edf).name
    shutil.copy2(short_edf, input_copy)

    root_variants = (str(PROJECT_ROOT), PROJECT_ROOT.as_posix())
    for path in bundle_dir.rglob("*"):
        if not path.is_file():
            continue
        text = path.read_text(encoding="utf-8", errors="ignore")
        assert MACHINE_PATH.search(text) is None, f"{path.name} 含本机盘符"
        for root in root_variants:
            assert root not in text, f"{path.name} 含项目绝对路径"

    venv = isolated / "venv"
    python = _venv_python(venv)
    created = _run(
        ["uv", "venv", "--python", "3.12", str(venv)],
        subprocess_env, timeout=300,
    )
    assert created.returncode == 0, created.stderr[-1500:]
    installed = _run(
        ["uv", "pip", "install", "-p", str(python), "-r", str(bundle_dir / "requirements.lock.txt")],
        subprocess_env, timeout=1200,
    )
    assert installed.returncode == 0, installed.stderr[-1500:]
    installed = _run(
        ["uv", "pip", "install", "-p", str(python), "-e", str(source)],
        subprocess_env, timeout=600,
    )
    assert installed.returncode == 0, installed.stderr[-1500:]

    output = isolated / "metrics.json"
    completed = _run(
        [
            str(python), str(bundle_dir / "reproduce.py"),
            "--input", str(input_copy), "--output", str(output),
        ],
        subprocess_env, cwd=str(isolated), timeout=1200,
    )
    assert completed.returncode == 0, completed.stderr[-1500:]
    payload = json.loads(output.read_text(encoding="utf-8"))

    expected_metrics = {
        row["metric_id"]: row["value"] for row in result.analysis["metrics"]["table"]
    }
    for metric_id, value in expected_metrics.items():
        actual = payload["metrics"].get(metric_id)
        if value is None:
            assert actual is None, metric_id
        elif isinstance(value, (int, float)) and not isinstance(value, bool):
            assert math.isclose(float(actual), float(value), rel_tol=1e-6), metric_id
        else:
            assert actual == value, metric_id

    expected_texts = [item.to_dict() for item in interpret(result, default_config)]
    assert payload["interpretation"] == expected_texts