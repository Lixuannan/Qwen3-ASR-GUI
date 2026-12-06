# Qwen3-ASR 语音转字幕 GUI

一个安静的 macOS 桌面小工具：拖入音频 → 调两个参数 → 点一下 → 导出 SRT。
推理全部在本机完成（Apple Silicon + MLX），音频不上传、不联网（除首次下载模型）。

![主界面](tests/snapshot.png)

## 功能

- **导入音频**：拖拽或点击选择，支持 WAV / M4A / MP3 / FLAC / AIFF / OGG / OPUS / MP4 / AAC / CAF；
  非 WAV 会自动用 macOS 自带的 `afconvert` 转成 16 kHz 单声道 WAV（结果缓存，重复转写不用再转）。
- **推理参数**：模型（0.6B 轻快 / 1.7B 更准）、语言（自动检测或指定 14 种语言）、精度（fp16 / bf16 / fp32）、
  单段最大生成长度、上下文提示词（领域词汇，如 `交易 停滞 期货`）、词级时间戳开关。
- **批量转写**：一次导入多个文件，串行推理，列表里逐个显示状态；随时可取消。
- **编辑结果**：转出的文本可以直接在窗口里改，改完再导出。
- **导出**：SRT 字幕（默认按钮）、WebVTT、纯文本、JSON（含词级时间戳）。SRT/VTT 会自动按标点与停顿
  合并成合适的字幕条，而不是每个词一条。
- **时间戳按需生成**：如果转写时没开时间戳，导出字幕时会用 Qwen3-ForcedAligner 单独对齐一次（不重新解码），
  首次需要下载约 1.2 GB 的对齐模型。
- **记住设置**：窗口大小、上次目录、模型与参数都会保存。

## 环境要求

- macOS 14+，Apple Silicon（MLX 只支持 Apple GPU）
- Python 3.10+，**全局 pip** 已安装：

```bash
python3.14 -m pip install -U mlx-qwen3-asr PySide6
```

程序就是围绕全局安装的 `mlx_qwen3_asr`（PyPI 包名 `mlx-qwen3-asr`，导入名 `mlx_qwen3_asr`）写的。

## 启动

```bash
cd Qwen3-ASR-GUI
./run.sh
```

`run.sh` 会自动挑选那个同时装好 `mlx_qwen3_asr` 和 `PySide6` 的 Python；也可以显式指定：

```bash
QWEN3_ASR_PYTHON=/Library/Frameworks/Python.framework/Versions/3.14/bin/python3.14 ./run.sh
```

在访达里双击 `run.command` 也能启动（首次如被拦，右键 → 打开）。

## 使用

1. 把音频拖进上面的虚线框（或点「＋ 添加文件」）。
2. 需要时改参数：中文内容一般保持「自动检测」即可；专有名词多时在「上下文提示」里写上。
3. 点「开始转写」。第一次会从 Hugging Face 下载模型权重（1.7B 约 4.3 GB，0.6B 约 1.5 GB）：
   窗口底部会显示已下载量 / 总量、速度、剩余时间，右上角状态与「取消」按钮可用；中途取消后已下载的分片会保留，
   下次继续。下载完成后即可离线使用。
4. 结果出来后可直接编辑，然后点「导出 SRT」，或从「导出 ▾」选 VTT / TXT / JSON。

快捷键：`⌘O` 添加文件，`⌘S` 导出 SRT，`⌘↩` 开始转写。

## 关于两个模型

| 模型 | 用途 | 体积 |
| --- | --- | --- |
| `Qwen/Qwen3-ASR-1.7B` | 主转写模型，默认 | ≈ 4.4 GB |
| `Qwen/Qwen3-ASR-0.6B` | 更轻快的备选 | ≈ 1.5 GB |
| `Qwen/Qwen3-ForcedAligner-0.6B` | 词级时间戳对齐（SRT 需要） | ≈ 1.2 GB |

都缓存在 `~/.cache/huggingface/hub`，下载完成后可离线使用。

## 项目结构

```
Qwen3-ASR-GUI/
├── app.py                 # 入口：QApplication、字体、QSS、self-test 分发
├── selfcheck.py           # 冻结包自检（布局 / UI / 转写 / 下载）
├── run.sh / run.command   # 启动脚本
├── packaging/
│   ├── Qwen3ASR.spec      # PyInstaller 打包配置（mlx Metal 内核、Qt、ad-hoc 签名）
│   └── build_app.sh       # 一键构建 dist/Qwen3-ASR.app
├── tools/make_icon.py     # 从内置图标生成 assets/icon.icns
├── asrgui/
│   ├── main_window.py     # 主窗口与交互逻辑
│   ├── widgets.py         # 卡片、拖拽区、文件行、开关
│   ├── engine.py          # MLX 推理封装（转写 / 对齐）
│   ├── worker.py          # QThread 串行任务队列
│   ├── audio.py           # 时长探测与非 WAV 转码
│   ├── export.py          # SRT / VTT / TXT / JSON 写出
│   ├── theme.py           # 调色板与全局 QSS
│   └── icons.py           # 内联 SVG 图标
└── tests/
    ├── e2e.py             # 无界面端到端：转写 + 四种格式导出
    ├── gui_flow.py        # offscreen 驱动真实窗口：批量转写 + 导出 SRT
    ├── audio_check.py     # 音频层：时长探测、转码、扩展头 WAV 归一化
    ├── download_ui_check.py  # 离屏验证首次下载的进度 / 取消 / 重试状态
    └── ui_snapshot.py        # 离屏截图，便于检查布局
```

## 打包成 macOS App

```bash
./packaging/build_app.sh          # 或 PYTHON=/path/to/python3.14 ./packaging/build_app.sh
open dist/Qwen3-ASR.app
```

产物是自包含的 `dist/Qwen3-ASR.app`（约 380 MB）：Python 3.14、PySide6/Qt、MLX（含 Metal 内核）、
`mlx_qwen3_asr` 以及 `afconvert` 调用都在包里，**不包含模型权重**。首次转写时按上一节说明下载到
`~/.cache/huggingface/hub`（遵循 `HF_HOME`），所以 App 体积与模型解耦，换模型也不用重新打包。

App 以 ad-hoc 签名构建、未做公证；从别的机器拷贝过去首次打开若被 Gatekeeper 拦下，右键 → 打开，
或执行 `xattr -dr com.apple.quarantine Qwen3-ASR.app`。

打包后的自检（排查“别人机器上打不开”时用）：

```bash
BIN=dist/Qwen3-ASR.app/Contents/MacOS/Qwen3-ASR
$BIN --self-test-info --out /tmp/info.json                    # 包内文件与 MLX 设备
$BIN --self-test-ui /tmp/ui.png --out /tmp/ui.json            # offscreen 起窗口并截图
$BIN --self-test-transcribe /path/to/audio.wav --out /tmp/asr.json
$BIN --self-test-download --out /tmp/download.json            # 用 HF 上的 tiny 仓库验证下载器
```

## 测试

```bash
unset NO_PROXY no_proxy
python3.14 tests/audio_check.py                  # 不加载模型，几秒钟
python3.14 tests/e2e.py /path/to/audio.wav      # 引擎 + 导出
QT_QPA_PLATFORM=offscreen python3.14 tests/gui_flow.py   # 完整 UI 流程
QT_QPA_PLATFORM=offscreen python3.14 tests/download_ui_check.py  # 下载进度/取消/失败状态（不联网）
```

## 排错

- **首次下载报 `httpx2.InvalidURL: Invalid port: ':1]'`**：shell 的 `NO_PROXY` 里有 `[::1]` 这类带方括号的地址，
  httpx 解析不了。`run.sh` 和 `engine.py` 都会移除这两个变量，直接从 `run.sh` 启动即可。
- **`ModuleNotFoundError: mlx_qwen3_asr`**：启动用的 Python 不对。用 `run.sh`，或设置 `QWEN3_ASR_PYTHON`。
- **非 WAV 转码失败**：确认 `/usr/bin/afconvert` 存在（macOS 自带）；或者先自己转成 16 kHz WAV 再导入。
- **导入后报 `ffmpeg not found on PATH`**：旧版 WAV 兼容问题。`afconvert` 会写出扩展头（`WAVE_FORMAT_EXTENSIBLE`）的 WAV，
  引擎自带的快速读取器不认，就会退回去调用 ffmpeg。现在 `asrgui/audio.py` 会把扩展头改写成标准 PCM 头再交给引擎，
  并且不会改动你的原文件（缓存副本）。若仍报错，说明文件本身不是 PCM/float WAV，转成 16 kHz 单声道 WAV 即可。
- **内存不足 / 很慢**：换 0.6B 模型，或把精度降到 bf16；长音频会按 30 秒分段处理，进度条会显示分段进度。
