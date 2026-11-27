# 技术方案落地记录（plan.md）

版本 v1.0 ｜ 日期 2026-11-26

> **阶段 0 快照**：本文件保留骨架落地时（2026-11-26）的技术决策与实测事实，**不随后续阶段更新**。
> 其中「63 个包」「specparam 待裁决」「任何业务逻辑未验证」等表述是当时状态；
> 当前状态、计数与验证结果以 `README.md`、`specs/traceability.md`、`specs/03-validation.md` 为准。
> 更新记录：2026-11-27 审查 01 L2 将本文件标记为阶段 0 快照。

**职责边界（OI-18）**：本文件**不复制**计划书第 5 节的技术方案。规范性内容以 `specs/` 为唯一事实来源；本文件只记录骨架落地后的**实际技术决策、已验证事实与偏差**。

---

## 1. 解释器与依赖管理（已实测）

| 项 | 决策 | 依据 |
| --- | --- | --- |
| 项目解释器 | CPython **3.12.16**，项目本地 `.venv/`（uv 管理） | 本机默认 `python` 是 3.15.0，过于新；另有 3.13.14。选 3.12 以获得最广的 wheel 覆盖 |
| 环境隔离 | 只用项目本地 venv，**不修改全局 Python** | 保护现有环境 |
| 包管理 | uv 0.13.9 | 本机已装，解析与安装快 |
| 依赖锁定 | `requirements.in`（直接依赖）+ `requirements.lock.txt`（`uv pip freeze`，63 个包，全精确版本） | P2 可复现 |
| 安装方式 | `uv pip install -p .venv/Scripts/python.exe -r requirements.lock.txt` | 锁文件是唯一版本来源 |
| torch | **当前未安装**，阶段 5 引入 FR-13 时才加入锁文件 | FR-13 为 P2，默认关闭，不应拖累 P0 安装 |

### 1.1 已验证的关键版本

mne 1.13.2 ｜ numpy 2.5.5 ｜ scipy 1.18.1 ｜ matplotlib 3.11.2 ｜ pandas 3.1.1 ｜ streamlit 1.67.0 ｜ jinja2 3.1.6 ｜ specparam **2.0.0rc7** ｜ mne-icalabel 0.10.0 ｜ onnxruntime 1.32.0 ｜ scikit-learn 1.9.1 ｜ python-picard 0.8.2 ｜ pytest（见锁文件）

全部导入成功（venv 内实测）。

### 1.2 依赖风险

- **specparam 无稳定版**（PyPI 仅 2.0.0rc0–rc7）→ OI-08，待裁决是否改用 fooof 1.1.1。
- **mne-icalabel 后端是 extra** → 必须 `[onnx,ica]`，已处置，OI-09。

## 2. 目录结构落地（计划书 2.3 / 5.2）

```
specs/            00-constitution / 01-requirements / 02-pipeline / 03-validation
                  04-interpretation / 05-ui-report / 06-deep-learning
                  traceability.md（追溯矩阵）  open-issues.md（问题清单）
config/default.yaml   全部参数与占位阈值
src/
  core/           config.py（配置管理）、logging_setup.py（日志）
  reading/        FR-01 / FR-11 读取与输入校验
  healthcheck/    FR-02 体检
  preprocess/     FR-03 预处理步骤链
    ica/          FR-12 成分分类（ICLabel / 规则法）
  analysis/       FR-04 spectrum.py、FR-05 erp.py
  metrics/        FR-07 指标与评级
  interpret/      FR-09 规则引擎
  export/         FR-08 report.py、FR-10 repro.py、templates/
  ui/             FR-06 Streamlit 界面
  dl/             FR-13 去噪推理
tests/            用例名带需求编号
scripts/          fetch_test_data.py、test_data_manifest.json
data/raw/         测试数据缓存（**不入库**）
plan.md  tasks.md  README.md  requirements.in  requirements.lock.txt  pyproject.toml
```

### 2.1 与计划书的偏差（工程决策）

| 偏差 | 原因 |
| --- | --- |
| 读取模块用 `src/reading/` 而非 `src/io/` | src 布局下顶层包名 `io` 会**遮蔽 Python 标准库 `io`**，导致不可预期的导入故障。计划书 8.2 矩阵未规定读取模块名，此为填补空白 |
| 新增 `src/core/`、`src/healthcheck/`、`src/analysis/`、`src/ui/` | 计划书 5.2 数据流含这些环节，但 8.2 矩阵示例只列了部分模块 |
| `src/validation/` 留到阶段 2 创建 | 半合成验证属阶段 2，不提前建空壳 |
| 包导入方式：`pyproject.toml` 用 src 布局（`package-dir = {"" = "src"}`），pytest 另设 `pythonpath = ["src"]` | 测试无需安装即可跑；应用运行用 `uv pip install -e .` |

## 3. 数据源（已实测可达并下载成功）

| 数据集 | URL | 实测元信息 |
| --- | --- | --- |
| PhysioNet EEGMMIDB S001R01 | `https://physionet.org/files/eegmmidb/1.0.0/S001/S001R01.edf` | 64 通道、160 Hz、61.0 s、1 事件（T0）、连续、原始无 montage（规范化后有） |
| PhysioNet EEGMMIDB S001R04 | `https://physionet.org/files/eegmmidb/1.0.0/S001/S001R04.edf` | 64 通道、160 Hz、125.0 s、30 事件（T0×15/T1×8/T2×7）、连续 |
| EEGLAB 示例 | `https://raw.githubusercontent.com/sccn/eeglab/develop/sample_data/eeglab_data.set` + 同名 `.fdt` | 32 通道、128 Hz、238.312 s、154 事件（square×80/rt×74）、连续、有 montage、含 EOG1/EOG2 |

- PhysioNet 会 302 跳转到 S3，下载必须跟随重定向。
- `eeglab.org/tutorials/tutorial_data/` 路径实测 **404**，改用 GitHub 镜像。
- 真实 SHA256、大小、下载日期记录在 `scripts/test_data_manifest.json`（**入库**）；数据本体在 `data/raw/`（**不入库**）。
- EEGdenoiseNet 留阶段 5。

## 4. 阶段 0 已验证事实汇总

| 事实 | 验证方式 |
| --- | --- |
| 核心栈全部可导入 | venv 内 import 实测 |
| 骨架测试 7 项通过 | `pytest tests/test_skeleton.py -q` → 7 passed |
| 数据可用性测试 4 项通过 | `pytest tests/test_data_availability.py -v` → 4 passed |
| 全量测试 11 项通过 | `pytest -q` → 11 passed |
| 下载幂等、哈希校验有效 | 重跑 4 skip；`--verify-only` 4 verify-ok；篡改 1 字节后报 SHA256 MISMATCH 且 exit=1 |
| PhysioNet 通道名规范化后 64 通道全匹配 standard_1020 | 去尾点 + 大小写不敏感匹配，`set_montage(on_missing='raise')` 通过 |
| EEGLAB 需 `eog='auto'` 才识别 EOG | 默认 32 eeg；`eog='auto'` → 30 eeg + 2 eog |

**未验证**：任何业务逻辑（预处理、频谱、ERP、指标、解读、报告、复现包、界面）；ICLabel 权重下载与推理；torch 相关全部功能。

## 5. 变更记录

| 日期 | 版本 | 变更 | 原因 | 影响范围 |
| --- | --- | --- | --- | --- |
| 2026-11-26 | v1.0 | 记录解释器选型、依赖锁定、目录偏差、数据源与阶段 0 实测事实 | 阶段 0 骨架落地 | 后续全部阶段 |