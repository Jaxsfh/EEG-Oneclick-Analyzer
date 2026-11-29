# EEG 一键分析助手

上传 EDF、BDF（含 Neuracle/博睿康双 BDF）、SET、BrainVision（.vhdr）、FIF、GDF 或 CNT 脑电文件，一键完成预处理、频谱和 ERP 分析，导出带解读的 HTML 报告和可复现包。纯软件网页工具，不涉及硬件采集，不用于临床判断。

> **当前状态：v1.2（阶段 0–4 封版后维护版，2026-11-29 发布），可作为纯软件 EEG 一键分析工具交付使用；阶段 5（FR-12 并列对照 / FR-13 深度学习去噪）按可选规划暂缓。**
> **v1.2 更新**：博睿康 Neuracle `data.bdf` + `evt.bdf` 双文件联合导入；移除不稳定后端 PDF，改为 HTML 离线打印/另存为 PDF；专家模式新增「剔除无用电极」；前后对比曲线配色层级优化；交互波形全通道增益、稳健量化与窗口去直流修复。核心算法、`250 µV` 阈值与历史验证数值未变。
> 已可用：EDF/BDF/SET/BrainVision/FIF/GDF/CNT 读取、数据体检、陷波/带通/坏道插值/重参考/ICA/分段（同采样点重复事件默认 drop/merge 显式记录）、专家剔除无用电极、频谱与五频段功率、ERP、质量指标与红黄绿评级、Streamlit 宽屏暮蓝毛玻璃界面（背景图本地 Data URI、侧栏开关、KPI 卡、18 项评级徽章、全量数据标签页、200 DPI 全宽图 + 单击灯箱、5 模式/0.10–256× 全通道双滚动条 Canvas 交互波形、稳健量化/窗口去直流/处理前虚线、卡片/遮罩不透明度滑块）、HTML 离线报告（固定表格列宽与跨页表头、单张中文平均 PSD、逐通道/全部峰值明细、本地灯箱、打印/另存为 PDF）、**24 条已实现规则解读**（规则表共 26 条，另有 2 条阶段 5 占位 R-DL-01/02 未实现）、复现包；FR-11 异常提示与 NFR-01~04 已验证。
> **未实现**：FR-12 两方法并列对照、FR-13 去噪（阶段 5，暂缓）；FR-11 的 200 MB 上限仍为占位、读取超时未实现。FR-12 的默认 ICLabel 路径、权重 SHA256 与降级边界已落地。
> 工程审计留痕：`docs/reviews/` 仅本地保留，不纳入 Git 仓库。
> 当前全量测试 **320 项通过，0 失败 0 跳过**（2026-11-29；`pytest -q`，278.30 s；含 Neuracle 双 BDF、HTML 打印、剔除无用电极、稳健量化/窗口去直流/配色层级、暮蓝主题、图片灯箱与 5 模式交互波形）。非慢速回归 **316 passed, 4 deselected**（`pytest -m "not slow" -q`，248.50 s）。NFR-01 单独实测 **14.32 s**。

---

## 1. 环境要求

- Python **3.12**（项目 venv 实测使用 CPython 3.12.16）
- [uv](https://docs.astral.sh/uv/)（本机实测 0.13.9）；也可用 pip，见 3.3
- Windows / Linux / macOS 均可；本项目在 Windows 上开发，路径含中文已验证可用

不要使用 Python 3.15——部分科学计算依赖尚无对应 wheel。

PDF 由浏览器打印生成：打开 HTML 报告后点击顶部「打印 / 另存为 PDF」，或在浏览器中按 Ctrl+P 选择另存为 PDF。报告后端只生成 HTML，不再依赖 xhtml2pdf/ReportLab 或后端字体探测；打印时由系统浏览器和本机字体渲染。

## 2. 快速开始

```bash
# 1) 创建项目本地虚拟环境（不动全局 Python）
uv venv --python 3.12 .venv

# 2) 按锁文件安装依赖（版本精确锁定，保证可复现）
uv pip install -p .venv/Scripts/python.exe -r requirements.lock.txt

# 3) 安装本项目（src 布局，使各子包可导入）
uv pip install -p .venv/Scripts/python.exe -e .

# 4) 下载并校验测试数据（数据不入库，缓存到 data/raw/）
.venv/Scripts/python.exe scripts/fetch_test_data.py

# 5) 运行全部测试
.venv/Scripts/python.exe -m pytest
```

Linux / macOS 把 `.venv/Scripts/python.exe` 换成 `.venv/bin/python`。

锁文件只含第三方依赖，**不含本项目**（没有 editable 行或本机绝对路径）；第 3 步用 `-e .` 单独安装本项目。
先按 lock 安装依赖、再安装项目本体，顺序不能省略。

## 3. 常用命令

### 3.1 测试数据脚本

```bash
# 下载 + 校验 + 用 mne 读取确认（已存在且哈希匹配则跳过下载）
.venv/Scripts/python.exe scripts/fetch_test_data.py

# 只校验已有文件与可读性，不下载
.venv/Scripts/python.exe scripts/fetch_test_data.py --verify-only

# 强制重新下载
.venv/Scripts/python.exe scripts/fetch_test_data.py --force
```

下载失败或 SHA256 不符时脚本**非零退出并报错**，不会静默继续，也不会用假数据替代。
真实哈希、大小、来源 URL 与实测元信息记录在 `scripts/test_data_manifest.json`（该文件入库，数据本体不入库）。

### 3.2 测试

```bash
.venv/Scripts/python.exe -m pytest              # 全量
.venv/Scripts/python.exe -m pytest -q           # 简洁输出
.venv/Scripts/python.exe -m pytest tests/test_skeleton.py -v
.venv/Scripts/python.exe -m pytest -m "not slow"  # 跳过耗时测试
```

marker：`slow`（耗时）、`requires_data`（需已下载数据，缺失时 skip）、`unverified`（验收目标或依赖待决，当前 skip）。

**OpenBLAS 线程数**：`tests/conftest.py` 在导入时设置 `OPENBLAS_NUM_THREADS=1`，验证类测试的子进程也显式使用该值。
原因：OpenBLAS 默认按 CPU 核数预留缓冲，验证脚本子进程在父进程已占用大量内存时会报
`Memory allocation still failed after 10 retries`（审查 01 M1）。因此默认 `pytest -q` 不需要额外环境变量；
若手动设置了更大的值，请改为 1 后再跑全量测试。

### 3.3 不用 uv 的路径

```bash
python -m venv .venv
.venv/Scripts/python.exe -m pip install -r requirements.lock.txt
.venv/Scripts/python.exe -m pip install -e .
```

### 3.4 启动界面

可直接双击 `1_首次安装环境.bat` 安装，再双击 `2_启动脑电分析工作台.bat` 启动；详见 `同学试用指南.md`。命令行方式：

```bash
.venv/Scripts/python.exe -m streamlit run src/ui/app.py
# 或先激活 .venv，再运行：
streamlit run src/ui/app.py
```

上传 EDF/BDF（Neuracle 需 data.bdf + evt.bdf）/SET（配 .fdt）/BrainVision（.vhdr + .eeg + 可选 .vmrk）/FIF/GDF/CNT
→ 一键分析 → 体检概览/质量评级 →
两个开关控制「每一步结果」与「执行步骤」→ 下载 HTML 报告与复现包；如需 PDF，打开 HTML 报告点击顶部「打印 / 另存为 PDF」。
界面使用暮蓝雪山背景与本地毛玻璃主题；侧栏「显示背景图」可关闭背景，切换为纯净渐变模式。背景图只影响工作台，不写入 HTML 报告。
初学者档隐藏参数；专家档按 S03–S13 折叠区可改陷波/带通/坏道/插值/重参考/ICA/ICLabel/分段/频谱/ERP 全部参数（10 组 40 个控件）并重跑。专家档另有「剔除无用电极」：上传后仅读文件头列出全部通道，支持搜索多选、自动勾选常见辅助通道和逗号分隔手动输入；剔除在 S01 读取后、S02 前执行，未找到的名称安全忽略，报告与复现包均记录。
每步结果展示真实图表（坏道 z/相关、ICA 地形图、分类概率、分段统计、PSD/频段功率、ERP 波形等）；单击图片进入全屏灯箱（滚轮缩放、拖拽平移、双击重置、Esc 关闭）。多通道时域图按全脑区均匀抽样并标注通道名；时域对比步骤的「查看全部通道 / 指定时间段」中勾选「启动交互绘图」后，使用双滚动条 Canvas 浏览全部公共通道和长时间段。交互数据仅在启动时按需重建，默认一键分析路径不额外序列化信号。非法参数以中文错误提示，不显示 traceback。

**支持的上传格式**：`.edf`、`.bdf`、`.set`（配 `.fdt`）、BrainVision `.vhdr`（配 `.eeg` 与可选 `.vmrk`）、`.fif`（连续/已分段）、`.gdf`、`.cnt`。`.eeg` 必须与同名 `.vhdr` 一起上传；孤立 `.fdt/.vmrk/.eeg` 会给出补传提示。Neuracle/博睿康 BDF 需同时选中 `data.bdf`（波形）与 `evt.bdf`（事件）；单独上传 `evt.bdf` 会提示补传波形文件。

也可用 Python API：

```python
from core.pipeline import run_pipeline
result = run_pipeline("data/raw/eeglab_sample/eeglab_data.set", figures_dir="outputs/demo/figures")
print(result.analysis["metrics"]["rating_counts"])
```

生成两份示例报告（EDF 与 SET）、无事件路径报告与一个复现包示例：

```bash
.venv/Scripts/python.exe scripts/demo_stage4.py
# 产物在 outputs/demo/stage4/（不入库）：
#   eeglab_set_report.html          SET，有事件
#   physionet_edf_report.html       EDF，有事件
#   physionet_no_events_report.html EDF，无事件（S11/S13 skipped）
#   repro_example.zip               复现包示例
#   summary.json                    事件数、S11/S13 状态、字节数与耗时
```

阶段 4 实测：典型 64 通道、186 s 拼接数据默认流程（含图表）约 13.3 s（两轮 13.33 / 13.81 s）；v1.0 前 200 DPI + 多通道时域图版本复测 **13.92 s**；2026-11-28 坏道 PSD 对齐修复后复测 **14.96 s**；2026-11-29 暮蓝界面/PDF 字体版本复测 **13.41 s**；图片灯箱/交互波形版本复测 **12.93 s**；PDF 排版/交互增益版本复测 **13.26 s**；后端 PDF 移除/Neuracle 双 BDF 版本复测 **14.24 s**；专家剔除/交互增益版本复测 **14.32 s**，均远低于 120 s。无事件输入正常生成报告并注明 ERP 未执行。

## 4. 目录结构

```
specs/                  规范文档集（唯一事实来源）
  00-constitution.md    项目原则 P1~P7、范围硬边界、诚实性约束
  01-requirements.md    FR-01~13 / NFR-01~04，含输入输出边界与测试名
  02-pipeline.md        StepRecord、17 步步骤链、读取/体检/预处理/频谱/ERP
  03-validation.md      18 项质量指标、工具验证、阈值校准流程与校准登记表
  04-interpretation.md  规则 schema、禁用词、26 条规则表（24 条已实现 + 2 条阶段 5 占位）
  05-ui-report.md       界面开关、报告 8 章节、复现包
  06-deep-learning.md   ICLabel 与去噪增强模块
  traceability.md       追溯矩阵（需求→规范→测试→模块，无空行）
  open-issues.md        计划书矛盾/缺漏/不可行清单（28 项）
config/default.yaml     全部参数与阈值（逐项校准标记；仅 reject 与 performance.max_runtime_s 已实测，其余指标阈值为占位）
src/                    实现（core / reading / healthcheck / preprocess /
                        analysis / metrics / interpret / export / ui / dl）
tests/                  测试，用例名带需求编号
scripts/                测试数据获取与校验、阶段 3/4 示例生成
data/raw/               数据缓存（不入库）
plan.md                 骨架落地后的实际技术决策与已验证事实
tasks.md                阶段 0~5 任务清单
requirements.in         直接依赖
requirements.lock.txt   精确版本锁定（94 个第三方包；不含本项目，项目用 -e . 单独安装）
```

## 5. 开发方式：规范驱动开发

1. **先读规范再动手**。`specs/` 是唯一事实来源，冲突时以 `00-constitution.md` 为先。
2. 任何实现必须追溯到一个需求编号（FR-xx / NFR-xx）。
3. 变更顺序：**改规范 → 改测试 → 改代码**，并在规范文末记录日期、原因、影响。
4. 每完成一项就更新 `tasks.md` 与 `specs/traceability.md`，矩阵不得留空行。
5. 每个阶段结束、汇报之前先调用 `stage-check` skill。

### 诚实性硬约束

- 所有数值、指标、结论必须来自实际运行结果；没跑过的不得声称已通过，无法验证的标注「未验证」。
- 不得用随机信号冒充公开数据集；下载失败就停下来上报。
- 除 `preprocess.epoch.reject_peak_to_peak_uv`（6 被试校准）外，指标阈值均为**占位值、未校准**；必须用测试数据校准后写回规范并注明依据，不得为达标而调阈值。逐项状态见 `specs/03-validation.md` 第 3 节。
- 解读只做描述性陈述，每句对应规则编号并附证据数值，数据不足时拒绝解读。

## 6. 测试数据集

| 数据集 | 用途 | 实测规模 |
| --- | --- | --- |
| PhysioNet EEGMMIDB S001R01 | 静息基线，少事件路径 | 64 通道 / 160 Hz / 61 s / 1 事件 |
| PhysioNet EEGMMIDB S001R04 | 运动想象，有事件路径 | 64 通道 / 160 Hz / 125 s / 30 事件 |
| EEGLAB 示例 `.set` + `.fdt` | 有 montage、有真实 EOG、ERP 参考 | 32 通道 / 128 Hz / 238 s / 154 事件 |

数据不入库。EEGdenoiseNet（FR-13 去噪训练）留到阶段 5。

## 7. 已知局限与待决问题

- **不能用于临床判断**：解读只做描述性陈述，不推断认知或临床状态。
- **半合成验收未全部达标**：V-02/03/04 未达标，主因为坏道 z 分数掩蔽导致漏检（OI-27 待裁决）；未为达标调阈值。
- **阈值仍多为占位**：除 `reject_peak_to_peak_uv`（6 被试校准）与 `performance.max_runtime_s`（演示机实测）外，质量指标阈值为占位、未校准。
- **复现容差**：1e-6 仍为 OI-12 占位；跨平台一致性未验证。
- **输入限制**：200 MB 上限为 OI-13 占位；读取超时未实现。
- **GDF/CNT 格式验证范围**：读取接口已接入 MNE 1.13.2；由于 MNE 无 GDF/CNT 写出器，自动化测试用注入 Raw 验证分发与全流程接线，未在本仓库真实 GDF/CNT 文件上做格式解码验证。
- **无事件/已分段输入**：S11 分段与 S13 ERP 会跳过，报告注明原因；无法评价其预处理质量。
- **ERP 语义**：PhysioNet 运动想象事件非刺激锁定，ERP 解读按事件语义降级（OI-06 待裁决）。
- **性能**：约 13.3 s（两轮 13.33 / 13.81 s）；2026-11-28 复测 14.96 s；2026-11-29 复测 13.41 s / 12.93 s / 13.26 s / 14.24 s / 14.32 s。均为单机、单数据集实测；未做跨机器/跨平台性能保证。
- **打印 / 另存为 PDF**：后端只生成 HTML；PDF 由 Chrome/Edge/Firefox 等浏览器打印生成，排版和字体依赖浏览器与操作系统。报告提供 A4 打印样式、跨页表头与展开明细；不承诺跨浏览器像素级一致。
- **Neuracle 双 BDF**：支持 `data.bdf` + `evt.bdf` 联合读取及 `meas_date` 时间校准；事件文件命名需包含独立 `evt` 或 `event` 词元（如 `evt.bdf`、`data_evt.bdf`、`data_event.bdf`）。
- **阶段 5 未实现**：FR-12 两方法并列对照、FR-13 去噪、R-DL-01/02；当前规则表 26 条中 24 条已实现。

完整问题清单见 `specs/open-issues.md`（28 项）。OI-02（默认 ICLabel）、OI-11（HTML 打印/另存为 PDF）已处置；OI-27、OI-12、OI-06、OI-13、OI-15 等仍需裁决或后续处理。