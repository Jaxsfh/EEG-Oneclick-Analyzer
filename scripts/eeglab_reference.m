% EEGLAB 参考流程（真实 EEGLAB + MATLAB 运行），供 Python/MNE 工具对照 ERP 峰值与潜伏期。
%
% 需求追溯：FR-05（ERP 分析）、FR-03（预处理链对照）；规范 specs/02-pipeline.md 第 3、5 节。
% 参数转录自 config/default.yaml（config_version 1.0），见下方 P 结构体逐项注释。
% 本脚本不修改 src/ specs/ tests/ config/，只产出 outputs/eeglab_reference.json。
%
% 无人工干预运行方式（Windows，Git Bash）：
%   "/d/Develop Software/Matlab/MATLAB/bin/win64/MATLAB.exe" -batch \
%     "run('E:/Practise/Qoder-Workplace/脑电一键分析台项目/scripts/eeglab_reference.m')"
% 不要调用 eeglab 启动函数（实测会卡在 GUI/options 初始化）。
%
% 流程（两条变体，均实际运行）：
%   A reference_main      : 陷波 -> 带通 -> 平均重参考(排除EOG) -> ICA(runica) -> ICLabel 剔除
%                           -> 分段 -> 基线校正 -> 峰峰值拒绝 -> ERP
%   B eeglab_badchan_variant: 在 A 的重参考前插入 EEGLAB 惯例坏道判据(pop_rejchan 峰度 z>5)
%                           + 球面样条插值(pop_interp)，其余同 A。
%   任务指定的参考链不含坏道剔除，故 A 为主对照；B 用于量化「EEGLAB 坏道判据会插值 FPz」的影响。
%
% 所有数值均来自本次实际运行；未跑通的项在 JSON 中标注 status/原因。

%% ---------- 0. 参数（转录自 config/default.yaml v1.0） ----------
P = struct();
P.eeglab_root      = 'D:\Develop Software\Matlab\toolbox\eeglab';  % 本机实测路径
P.sample_subdir    = 'sample_data';
P.input_set        = 'eeglab_data.set';
P.epoched_set      = 'eeglab_data_epochs_ica.set';
P.notch_freq_hz    = 50.0;    % preprocess.notch.freqs
P.notch_width_hz   = 1.0;     % preprocess.notch.width_hz
P.bandpass_hz      = [1.0 40.0];  % preprocess.bandpass.l_freq / h_freq
P.badchan_kurt_z   = 5;       % EEGLAB pop_rejchan GUI 默认（峰度 + 归一化 + z=5），非 Python 阈值
P.ica_n_components = 20;      % preprocess.ica.n_components
P.ica_maxsteps     = 500;     % preprocess.ica.max_iter
P.ica_extended     = 1;       % Python fit_params={'extended': True}
P.ica_pca          = 20;      % 与 n_components 对齐（MNE 用 PCA 预白化降维）
P.epoch_tlim_s     = [-0.2 0.8];   % preprocess.epoch.tmin / tmax
P.baseline_ms      = [-200 0];     % preprocess.epoch.baseline / erp.baseline（EEGLAB 用 ms）
P.reject_p2p_uv    = 250;     % preprocess.epoch.reject_peak_to_peak_uv
P.peak_window_ms   = [50 600];% erp.peak_search_window [0.05 0.6] s
P.min_trials       = 30;      % erp.min_trials
P.ic_threshold     = 0.8;     % dl.ic_threshold
P.artifact_classes = {'Muscle','Eye','Heart','Line Noise','Channel Noise'};  % dl.reject_classes 的 ICLabel 类名
P.conditions       = {'square','rt'};
P.rep_channels     = {'FPz','Cz','Pz','Oz'};
P.config_source    = 'config/default.yaml (config_version 1.0)';

%% ---------- 1. 路径与版本 ----------
thisFile    = mfilename('fullpath');
projectRoot = fileparts(fileparts(thisFile));
outDir      = fullfile(projectRoot, 'outputs');
if ~exist(outDir, 'dir'), mkdir(outDir); end

addpath(genpath(P.eeglab_root));
% Biosig 插件附带 Octave 兼容函数，会遮蔽 MATLAB 内置 unique/filter/sign/numel 等（实测
% 导致 unique(cellstr) 打印 usage 错误、图形初始化失败）。本脚本只用 EEGLAB 核心 + firfilt
% + ICLabel，不用 Biosig，故将其移出路径。此为环境修正，不改变任何数据或参数。
biosigDir = fullfile(P.eeglab_root, 'plugins', 'Biosig3.8.5');
if exist(biosigDir, 'dir'), rmpath(genpath(biosigDir)); end

R = struct();
R.script            = 'scripts/eeglab_reference.m';
R.generated_utc     = datestr(datetime('now', 'TimeZone', 'UTC'), 'yyyy-mm-ddTHH:MM:SSZ');
R.matlab_version    = version;
R.eeglab_version    = eeg_getversion;
R.params            = P;
R.config_source     = P.config_source;
R.path_fix          = 'rmpath(genpath(plugins/Biosig3.8.5))：移除遮蔽 MATLAB 内置函数的 Octave 兼容函数';
R.which_unique      = which('unique');
R.which_filter      = which('filter');

fprintf('EEGLAB %s / MATLAB %s\n', R.eeglab_version, R.matlab_version);

%% ---------- 2. 载入真实输入 ----------
sd = fullfile(P.eeglab_root, P.sample_subdir);
EEG0 = pop_loadset('filename', P.input_set, 'filepath', sd);
R.input = struct();
R.input.file            = fullfile(sd, P.input_set);
R.input.sha256_set      = sha256_file(fullfile(sd, P.input_set));
R.input.sha256_fdt      = sha256_file(fullfile(sd, 'eeglab_data.fdt'));
R.input.project_manifest = 'scripts/test_data_manifest.json';
R.input.identity_crosscheck = '与本项目 data/raw/eeglab_sample/ 的下载副本用 sha256sum 比对：.set 与 .fdt 均逐字节一致（2026-11-26 实测）';
R.input.metadata        = dataset_info(EEG0);

% 通道类型：EEGLAB 样例 .set 的 chanlocs.type 为空；按 EEGLAB 惯例（其 epochs_ica 样例
% history 中即如此做）把 EOG1/EOG2 标为 EOG，其余标为 EEG。Python 侧 loader 亦显式识别 EOG。
labels0 = {EEG0.chanlocs.labels};
eogMask = contains(labels0, 'EOG');
for k = 1:EEG0.nbchan
    if eogMask(k), EEG0.chanlocs(k).type = 'EOG'; else, EEG0.chanlocs(k).type = 'EEG'; end
end
R.input.eog_channels = labels0(eogMask);
R.input.n_eeg_channels = sum(~eogMask);
fprintf('输入：%d 通道（EEG %d / EOG %d），%g Hz，%d 点\n', EEG0.nbchan, ...
    sum(~eogMask), sum(eogMask), EEG0.srate, EEG0.pnts);

%% ---------- 3. 滤波（陷波先于带通，OI-01） ----------
% EEGLAB 无 MNE 式 IIR/FIR notch；firfilt 惯例用 Hamming 窗 sinc 带阻（revfilt=1）。
% 阻带边缘取 notch_freq ± width/2，与 Python notch_widths=1 Hz 的口径对齐（实现不同，见差异说明）。
notchLo = P.notch_freq_hz - P.notch_width_hz/2;
notchHi = P.notch_freq_hz + P.notch_width_hz/2;
EEGf = EEG0;
txt = evalc('[EEGf, com, b] = pop_eegfiltnew(EEGf, ''locutoff'', notchLo, ''hicutoff'', notchHi, ''revfilt'', 1);');
R.filter.notch = filter_info(txt, b, [notchLo notchHi], 'bandstop(revfilt=1)');
fprintf('陷波：order=%d\n', R.filter.notch.filter_order);

txt = evalc('[EEGf, com, b] = pop_eegfiltnew(EEGf, ''locutoff'', P.bandpass_hz(1), ''hicutoff'', P.bandpass_hz(2));');
R.filter.bandpass = filter_info(txt, b, P.bandpass_hz, 'bandpass');
fprintf('带通：order=%d\n', R.filter.bandpass.filter_order);

%% ---------- 4. 坏道判据诊断（EEGLAB 惯例，indexonly 不删除） ----------
eegidx0 = find(strcmp({EEGf.chanlocs.type}, 'EEG'));
[EEGdiag, relbad, kurtz] = pop_rejchan(EEGf, 'elec', eegidx0, 'threshold', P.badchan_kurt_z, ...
    'norm', 'on', 'measure', 'kurt', 'indexonly', 'on');
absbad = eegidx0(relbad);
R.badchan_diagnostic = struct();
R.badchan_diagnostic.method = 'pop_rejchan(measure=kurt, norm=on, threshold=5, indexonly=on)';
R.badchan_diagnostic.flagged_indices = absbad;
R.badchan_diagnostic.flagged_labels  = {EEGdiag.chanlocs(absbad).labels};
R.badchan_diagnostic.kurtosis_z      = kurtz;
R.badchan_diagnostic.channel_order   = {EEGdiag.chanlocs(eegidx0).labels};
R.badchan_diagnostic.note = 'EEGLAB 峰度判据标记的通道；主变体 A 不剔除/不插值，变体 B 剔除并球面插值';
fprintf('坏道诊断（峰度 z>%g）：%s\n', P.badchan_kurt_z, strjoin(R.badchan_diagnostic.flagged_labels, ','));

%% ---------- 5. 两条变体 ----------
R.variants = struct();
R.variants.reference_main = run_chain(EEGf, P, false, 'reference_main');
R.variants.eeglab_badchan_variant = run_chain(EEGf, P, true, 'eeglab_badchan_variant');

%% ---------- 6. 已分段样例的真实元信息 ----------
EEGe = pop_loadset('filename', P.epoched_set, 'filepath', sd);
E = struct();
E.file = fullfile(sd, P.epoched_set);
E.sha256_set = sha256_file(fullfile(sd, P.epoched_set));
E.sha256_fdt = sha256_file(fullfile(sd, 'eeglab_data_epochs_ica.fdt'));
E.metadata = dataset_info(EEGe);
E.channel_types = {EEGe.chanlocs.type};
E.has_ica = isfield(EEGe, 'icaweights') && ~isempty(EEGe.icaweights);
if E.has_ica
    E.icaweights_size = size(EEGe.icaweights);
    E.icasphere_size  = size(EEGe.icasphere);
    E.icachansind     = EEGe.icachansind;
    E.icawinv_size    = size(EEGe.icawinv);
end
E.etc_fields = fieldnames(EEGe.etc)';
E.has_iclabel = isfield(EEGe.etc, 'ic_classification');
E.gcompreject = EEGe.reject.gcompreject;
E.n_components_marked_reject = sum(EEGe.reject.gcompreject ~= 0);
E.history = EEGe.history;
E.load_messages = 'pop_loadset 打印 "Scaling components to RMS microvolt" 与 "recomputing the ICA activation matrix"';
R.epoched_sample = E;
fprintf('已分段样例：%d 通道 %g Hz %d epochs [%g, %g] s，ICA=%d\n', EEGe.nbchan, ...
    EEGe.srate, EEGe.trials, EEGe.xmin, EEGe.xmax, E.has_ica);

%% ---------- 7. 流程差异说明（如实记录） ----------
R.differences = { ...
 'ICA 算法：EEGLAB runica（Extended Infomax，natural gradient，legacy rand(''state'',0) 固定种子）；Python MNE infomax（extended=True，random_state=42，MT19937）。两者实现与随机数流不同，成分不可一一对应。'; ...
 'ICA 降维：EEGLAB 用 ''pca'',20 选项；MNE 用 n_components=20 的 PCA 预白化。口径相近但白化/缩放实现不同。'; ...
 'ICA 拟合数据：EEGLAB 直接在 1–40 Hz 带通+平均重参考后的连续数据上拟合；Python 在带通数据再做 1 Hz 高通的副本上拟合（本数据带通已含 1 Hz 高通，二者近似等价）。'; ...
 'ICA 通道：pop_runica 默认 chanind=1:nbchan（含 EOG）；本脚本显式传 EEG 通道（30 个）以对齐 Python picks=eeg 与 EEGLAB 教程惯例。'; ...
 '成分剔除：两侧都用 ICLabel 概率矩阵，剔除伪迹类且概率>=0.8，brain/other 不剔除。EEGLAB ICLabel 类名为 Brain/Muscle/Eye/Heart/Line Noise/Channel Noise/Other，与 mne-icalabel 的 brain/muscle artifact/eye blink/heart beat/line noise/channel noise/other 一一对应；但 MATLAB 版（matconvnet）与 Python 版（onnxruntime）权重/实现不同，概率值会有差异。'; ...
 '滤波实现：EEGLAB pop_eegfiltnew 为 Hamming 窗 sinc FIR（零相位 filtfilt），阶数由内置启发式决定；Python MNE 为 firwin 窗 sinc FIR。窗函数与阶数启发式不同，通带/过渡带边缘不同（实测值见 filter 字段）。'; ...
 '工频陷波：EEGLAB 用 49–51 Hz 带阻 FIR（revfilt=1）；Python MNE notch_filter(method=fir, notch_widths=1)。二者阻带形状不同。'; ...
 '坏道判据：EEGLAB 惯例 pop_rejchan 峰度归一化 z>5；Python 为噪声 z>3 + 邻域相关<0.2。本数据上 EEGLAB 判据标记 FPz/F3（见 badchan_diagnostic），主变体 A 未插值，变体 B 插值后前额 ERP 明显改变。'; ...
 '重参考：两侧均为平均参考且排除 EOG（EEGLAB 用 pop_reref(...,''exclude'',eogidx)，Python set_eeg_reference(''average'') 默认 picks=eeg）。'; ...
 '分段采样网格：EEGLAB pop_epoch([-0.2 0.8]) 在 128 Hz 下实测得 128 点、-203.125~789.062 ms；MNE 源码 epochs.py:639 为 arange(round(tmin*sfreq), round(tmax*sfreq)+1)，即 129 点、-203.125~796.875 ms。末点差 1 个采样（7.8125 ms），峰搜索窗 [50,600] ms 内网格一致。'; ...
 '基线校正：EEGLAB pop_rmbase([-200 0]) 用 find(times>=-200 & times<=0) 取点（含端点），与 MNE baseline 掩码口径一致；实测校正后基线均值见 baseline_check。'; ...
 'epoch 拒绝口径：EEGLAB pop_eegthresh/pop_epoch(valuelim) 惯例是绝对幅度阈值；为对齐 Python reject=dict(eeg=250e-6) 的峰峰值口径，本脚本手工计算每 epoch 各 EEG 通道峰峰值再取最大，>250 uV 用 pop_select(''notrial'') 剔除。'; ...
 '拒绝与基线顺序：MNE 源码 epochs.py 先 _detrend_offset_decim（含基线）再 _is_good_epoch，即基线后拒绝；本脚本同序（pop_rmbase 后再算峰峰值）。EEGLAB 图形界面惯例常为先拒绝后基线，此处按 Python 口径。'; ...
 'ERP 峰值定义：与 src/analysis/erp.py 一致，取搜索窗内 |幅值| 最大点的带符号幅值与潜伏期；另附窗内正峰/负峰供参考。'; ...
 'rt 条件语义：rt 为反应时事件（非刺激锁定），其平均为反应锁定 ERP，不能做刺激相关的认知表述（OI-06）。'; ...
 '精度：EEGLAB .set 数据为 single，本脚本在 ICA/ERP 计算前转 double；MNE 读取后为 float64。'; ...
 '环境修正：移除 Biosig 插件路径以避免其 Octave 兼容函数遮蔽 MATLAB 内置函数（实测会破坏 unique(cellstr) 与图形初始化）。' ...
};

%% ---------- 8. 写 JSON ----------
outFile = fullfile(outDir, 'eeglab_reference.json');
txt = jsonencode(R, 'PrettyPrint', true);
fid = fopen(outFile, 'w', 'n', 'UTF-8');
if fid < 0, error('无法写入 %s', outFile); end
fwrite(fid, unicode2native(txt, 'UTF-8'));
fclose(fid);
fprintf('已写出 %s（%d 字节）\n', outFile, numel(txt));

%% ---------- 9. 控制台摘要 ----------
vn = fieldnames(R.variants);
for iv = 1:numel(vn)
    V = R.variants.(vn{iv});
    fprintf('--- 变体 %s ---\n', vn{iv});
    fprintf('ICA %s，ICLabel 剔除 %d 个成分\n', V.ica.status, numel(V.ica_rejection.rejected_components));
    cn = fieldnames(V.conditions);
    for ic = 1:numel(cn)
        C = V.conditions.(cn{ic});
        fprintf('条件 %s：保留 %d/%d epoch\n', cn{ic}, C.n_trials_kept, C.n_trials_candidate);
        for k = 1:numel(P.rep_channels)
            pk = C.peaks.(P.rep_channels{k});
            if isfield(pk, 'peak_amplitude_uv')
                fprintf('  %-4s 峰值 %8.3f uV @ %7.2f ms (%s)\n', P.rep_channels{k}, ...
                    pk.peak_amplitude_uv, pk.peak_latency_ms, pk.polarity);
            end
        end
    end
end
fprintf('EEGLAB_REFERENCE_DONE\n');

%% ================= 局部函数 =================
function info = dataset_info(EEG)
info = struct();
info.setname = EEG.setname;
info.srate = EEG.srate;
info.nbchan = EEG.nbchan;
info.pnts = EEG.pnts;
info.trials = EEG.trials;
info.xmin = EEG.xmin;
info.xmax = EEG.xmax;
info.ref = EEG.ref;
info.data_class = class(EEG.data);
info.data_size = size(EEG.data);
info.channel_labels = {EEG.chanlocs.labels};
info.has_chanlocs_X = isfield(EEG.chanlocs, 'X') && ~isempty([EEG.chanlocs.X]);
info.has_chanlocs_theta = isfield(EEG.chanlocs, 'theta') && ~isempty([EEG.chanlocs.theta]);
info.is_epoched = EEG.trials > 1;
if isfield(EEG, 'times') && ~isempty(EEG.times)
    info.times_ms_first = EEG.times(1);
    info.times_ms_last  = EEG.times(end);
end
et = {EEG.event.type};
u = unique(et);
info.event_types = u;
info.event_counts = struct();
for k = 1:numel(u)
    info.event_counts.(matlab.lang.makeValidName(u{k})) = sum(strcmp(et, u{k}));
end
info.n_events = numel(et);
info.event_fields = fieldnames(EEG.event)';
info.history = EEG.history;
end

function fi = filter_info(txt, b, edges, kind)
fi = struct();
fi.kind = kind;
fi.passband_edges_hz = edges;
fi.filter_order = numel(b) - 1;
fi.n_taps = numel(b);
lines = splitlines(string(txt));
keep = lines(startsWith(lines, 'pop_eegfiltnew()'));
fi.eeglab_messages = cellstr(keep);
fi.window = 'Hamming windowed sinc FIR (firfilt), zero-phase non-causal';
end

function V = run_chain(EEGf, P, doBadChan, tag)
V = struct();
V.tag = tag;
V.badchan_interpolation = doBadChan;
EEG = EEGf;

% --- 坏道剔除 + 插值（仅变体 B） ---
if doBadChan
    eegidx = find(strcmp({EEG.chanlocs.type}, 'EEG'));
    [~, relbad, kz] = pop_rejchan(EEG, 'elec', eegidx, 'threshold', P.badchan_kurt_z, ...
        'norm', 'on', 'measure', 'kurt', 'indexonly', 'on');
    absbad = eegidx(relbad);
    V.badchan = struct();
    V.badchan.flagged_labels = {EEG.chanlocs(absbad).labels};
    V.badchan.kurtosis_z = kz;
    if ~isempty(absbad)
        EEG = pop_interp(EEG, absbad, 'spherical');
        V.badchan.interpolated_labels = {EEG.chanlocs(absbad).labels};
        V.badchan.nbchan_after = EEG.nbchan;
    end
else
    V.badchan = struct();
    V.badchan.flagged_labels = {};
    V.badchan.note = '主变体不做坏道剔除/插值';
end

% --- 平均重参考（排除 EOG） ---
eogidx = find(strcmp({EEG.chanlocs.type}, 'EOG'));
eegidx = find(strcmp({EEG.chanlocs.type}, 'EEG'));
EEG = pop_reref(EEG, [], 'exclude', eogidx);
V.rereference = struct();
V.rereference.method = 'average';
V.rereference.excluded_channels = {EEG.chanlocs(eogidx).labels};
V.rereference.ref_after = EEG.ref;
V.rereference.n_eeg_averaged = numel(eegidx);

% --- ICA ---
t0 = tic;
icaCmd = sprintf([...
    '[EEG, com] = pop_runica(EEG, ''icatype'', ''runica'', ''extended'', %d, ' ...
    '''pca'', %d, ''maxsteps'', %d, ''chanind'', eegidx, ' ...
    '''interrupt'', ''off'', ''rndreset'', ''off'', ''verbose'', ''on'');'], ...
    P.ica_extended, P.ica_pca, P.ica_maxsteps);
txt = evalc(icaCmd);
V.ica = struct();
V.ica.status = 'ok';
V.ica.algorithm = 'runica (Extended Infomax, EEGLAB)';
V.ica.options = {'extended', P.ica_extended, 'pca', P.ica_pca, 'maxsteps', P.ica_maxsteps, ...
    'chanind', 'EEG channels only', 'interrupt', 'off', 'rndreset', 'off'};
V.ica.elapsed_s = toc(t0);
V.ica.icaweights_size = size(EEG.icaweights);
V.ica.icasphere_size = size(EEG.icasphere);
V.ica.n_icachansind = numel(EEG.icachansind);
V.ica.random_seed_note = 'runica 默认 rndreset=off -> rand(''state'',0)，确定性但与 MNE random_state=42 不同';
tl = splitlines(string(txt));
V.ica.log_tail = cellstr(tl(max(1, numel(tl)-7):end));
EEG = eeg_checkset(EEG);
V.ica.icawinv_size = size(EEG.icawinv);

% --- ICLabel 分类 ---
t0 = tic;
txt = evalc('EEG = pop_iclabel(EEG, ''default'');');
cls = EEG.etc.ic_classification.ICLabel;
V.iclabel = struct();
V.iclabel.status = 'ok';
V.iclabel.version = cls.version;
V.iclabel.classes = cls.classes;
V.iclabel.classifications = double(cls.classifications);
V.iclabel.elapsed_s = toc(t0);
[mx, imx] = max(cls.classifications, [], 2);
topNames = cls.classes(imx(:));
topNames = topNames(:)';                  % 强制行向量，避免与 topProb 隐式扩展
topProb  = double(mx(:)');                % 1 x ncomp
V.iclabel.top_class = topNames;
V.iclabel.top_prob = topProb;

% --- 剔除伪迹类且概率 >= 阈值 ---
isArt = ismember(topNames, P.artifact_classes);
isArt = isArt(:)';
rej = find(isArt & (topProb(:)' >= P.ic_threshold));
V.ica_rejection = struct();
V.ica_rejection.rule = 'top class in artifact classes AND prob >= 0.8 (brain/other kept)';
V.ica_rejection.rejected_components = rej;
V.ica_rejection.rejected_labels = topNames(rej);
V.ica_rejection.rejected_probs = topProb(rej);
V.ica_rejection.n_rejected = numel(rej);
if ~isempty(rej)
    EEG = pop_subcomp(EEG, rej, 0);
    V.ica_rejection.applied = true;
else
    V.ica_rejection.applied = false;
end
V.ica_rejection.n_components_after = size(EEG.icaweights, 1);

% --- 逐条件分段 + 基线 + 拒绝 + ERP ---
V.conditions = struct();
for ic = 1:numel(P.conditions)
    cond = P.conditions{ic};
    V.conditions.(cond) = epoch_and_erp(EEG, P, cond);
end
end

function C = epoch_and_erp(EEG, P, cond)
C = struct();
C.condition = cond;
E = pop_epoch(EEG, {cond}, P.epoch_tlim_s, 'newname', [cond ' epochs'], 'epochinfo', 'yes');
C.n_trials_candidate = E.trials;
C.epoch_pnts = E.pnts;
C.epoch_xmin_s = E.xmin;
C.epoch_xmax_s = E.xmax;
C.times_ms_first = E.times(1);
C.times_ms_last = E.times(end);
if E.trials == 0
    C.status = 'no_epochs';
    C.n_trials_kept = 0;
    return;
end
E = pop_rmbase(E, P.baseline_ms);

% 基线校正核验：校正后基线窗内均值应约为 0
eegidx = find(strcmp({E.chanlocs.type}, 'EEG'));
bmask = E.times >= P.baseline_ms(1) & E.times <= P.baseline_ms(2);
d = double(E.data(eegidx, :, :));
C.baseline_check = struct();
C.baseline_check.n_baseline_samples = sum(bmask);
C.baseline_check.baseline_times_ms = E.times(bmask);
C.baseline_check.max_abs_mean_uv = max(abs(mean(mean(d(:, bmask, :), 2), 3)));

% 峰峰值拒绝（每 epoch 取各 EEG 通道峰峰值的最大值），与 MNE reject=dict(eeg=...) 口径一致
pp = squeeze(max(d, [], 2) - min(d, [], 2));   % nchan x ntrials
p2p_trial = max(pp, [], 1);                    % 1 x ntrials
bad = find(p2p_trial > P.reject_p2p_uv);
C.rejection = struct();
C.rejection.criterion = 'per-epoch max over EEG channels of (max-min) > 250 uV, after baseline';
C.rejection.p2p_max_uv = max(p2p_trial);
C.rejection.p2p_median_uv = median(p2p_trial);
srt = sort(p2p_trial);
idx90 = max(1, min(numel(srt), ceil(0.9 * numel(srt))));
C.rejection.p2p_p90_uv = srt(idx90);   % 不用 prctile，避免依赖 Statistics Toolbox
C.rejection.n_rejected = numel(bad);
C.rejection.rejected_trial_indices = bad;
if ~isempty(bad)
    E = pop_select(E, 'notrial', bad);
end
C.n_trials_kept = E.trials;
C.retention = E.trials / C.n_trials_candidate;
C.meets_min_trials = E.trials >= P.min_trials;
if E.trials == 0
    C.status = 'all_rejected';
    return;
end
C.status = 'ok';

% ERP 平均与峰值
erp = mean(double(E.data), 3);
times = E.times;
mask = times >= P.peak_window_ms(1) & times <= P.peak_window_ms(2);
tw = times(mask);
C.peak_search_window_ms = P.peak_window_ms;
C.peak_search_n_samples = sum(mask);
C.peak_search_grid_ms = tw;
C.n_channels = numel({E.chanlocs.labels});
C.peaks = struct();
labs = {E.chanlocs.labels};
for k = 1:numel(labs)
    seg = erp(k, mask);
    if isempty(seg)
        continue;
    end
    [~, ai] = max(abs(seg));
    [posmax, pi] = max(seg);
    [negmin, ni] = min(seg);
    pk = struct();
    pk.peak_amplitude_uv = seg(ai);
    pk.peak_latency_ms = tw(ai);
    pk.polarity = 'positive';
    if seg(ai) < 0, pk.polarity = 'negative'; end
    pk.positive_peak_uv = posmax;
    pk.positive_peak_latency_ms = tw(pi);
    pk.negative_peak_uv = negmin;
    pk.negative_peak_latency_ms = tw(ni);
    pk.channel_type = E.chanlocs(k).type;
    C.peaks.(matlab.lang.makeValidName(labs{k})) = pk;
end
% 代表性通道单独列出，便于对照
C.representative = struct();
for k = 1:numel(P.rep_channels)
    nm = P.rep_channels{k};
    if isfield(C.peaks, matlab.lang.makeValidName(nm))
        C.representative.(nm) = C.peaks.(matlab.lang.makeValidName(nm));
    end
end
% ERP 波形（仅 EEG 通道，µV），便于主 agent 逐点对照
C.erp_waveform_uv = erp(eegidx, :);
C.erp_channel_labels = labs(eegidx);
C.erp_times_ms = times;
end

function h = sha256_file(path)
% 用 MATLAB fread 读字节后再交给 Java MessageDigest。两个实测坑：
%  1) 把 MATLAB 数组交给 java.io.FileInputStream.read(buf) 不会回填（按值传递），摘要错误；
%  2) fread 精度 'uint8=>int8' 是**饱和数值转换**（>=128 的字节被截为 127），摘要错误。
%     必须 'uint8=>uint8' 读出后再 typecast 成 int8（按位重解释）。
% 本实现已用 'abc' 与 eeglab_data.set/.fdt 对照 sha256sum 校验通过。
h = '';
try
    md = java.security.MessageDigest.getInstance('SHA-256');
    fid = fopen(path, 'r');
    if fid < 0, error('无法打开 %s', path); end
    while true
        chunk = fread(fid, 1048576, 'uint8=>uint8');
        if isempty(chunk), break; end
        md.update(typecast(chunk, 'int8'));
    end
    fclose(fid);
    h = lower(sprintf('%02x', typecast(md.digest(), 'uint8')));
catch err
    fprintf('SHA256 计算失败（%s）：%s\n', path, err.message);
end
end