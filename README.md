# RoboMaster Dual

面向 **DT07 与 VT13** 的第三方 RoboMaster 桌面客户端，支持 Windows x64 和 Ubuntu。将键鼠控制、USB 图传与设备状态集中在一个窗口中。

当前版本：**1.6.1** · Python 3.12+ · PySide6 / Qt Quick · MIT

> 本项目不是 Robomaster 官方客户端。协议依据官方客户端的行为分析实现。

## 界面预览

浅色主题：

![RoboMaster Dual 浅色主界面](docs/images/light.png)

深色主题与设备设置：

![RoboMaster Dual 深色设备设置](docs/images/dark.png)

以上为程序实际运行截图，使用离线演示模式，设备连接状态为模拟状态。

## 功能

- **双设备自动路由**：DT07 优先，VT13 备用；图传连接独立于当前控制来源。
- **USB 图传、多核高速解码与 GPU 渲染**：通过 PyUSB 接收 VT13 HEVC 码流，使用 PyAV 多核低延迟解码（支持「自动智能选优 / 多核软解低延迟 / 极速软解高帧率 / 硬件解码 GPU」实时热切换，复用 `FAST_BILINEAR` 缩放器并合并突发帧跳过冗余转色），画面通过原生 GPU 纹理节点（`QSGSimpleTextureNode`）零 CPU 缩放上屏；支持等比完整/裁切铺满、页面全屏与无边框图传全屏。
- **截图录屏、遥测与辅助准星**：后台异步一键 PNG 截图与 H.264 MP4 录屏（绝不阻塞控制与解码）；可选实时性能遥测浮层（FPS、码率、解码后端、重同步/错误计数、控制发包率）和可调颜色/大小/透明度/偏移的调试辅助准星。
- **可自定义快捷键与参数持久化**：所有输入（含 X/Y 独立灵敏度滑块）、显示、准星、窗口尺寸及全部功能快捷键均自动持久化保存；支持在设置内直接点按修改各功能快捷键，并自动拦截裸绑机器人控制键防误触。
- **分级状态提示与顶部快捷交互**：新增信息 / 链路切换警告 / 错误三级提示浮条（全屏控制态自动提示 DT07↔VT13 切换）；顶部 `DT07 / VT13` 状态胶囊支持悬停查串口与一键直达设备设置。
- **原生键鼠输入**：Windows 使用 Raw Input，Ubuntu X11 / XWayland 使用 XInput 2.1+ 获取相对鼠标位移。
- **现代桌面界面**：Qt Quick / QML 无边框一体化顶栏（支持拖拽移动、双击最大化与边缘缩放）、专属应用图标、蓝色配色、太阳/月亮主题开关、平滑侧栏和分页动画，可开启“减少动画”。
- **清晰的自适应布局**：原生字体与 SVG 图标，窗口默认 1280×800、最小 640×480；小窗口设置内容可滚动。
- **控制释放机制**：打开设置、失焦、最小化、调整窗口尺寸、链路异常和退出时释放控制；保留 250ms 输入看门狗。
- **可配置参数**：设备串口、鼠标倍率、滚轮倍率、Y 轴方向、图传显示尺寸及帧率上限。
- **GitHub 版本更新检测与双模式升级**：启动时自动在后台静默检查 GitHub 最新 Release（离线无打扰），发现新版本时可自由选择 **「自动下载并安装更新」**（实时进度条 + 断点续传 + SHA-256 强制校验 + 原子替换重启 + 失败自动回滚，保留全部个人配置）或 **「前往 GitHub 手动下载压缩包」**；也可在「设置 → 显示外观」手动点击「检查更新」。
- **命令行工具**：查看串口、运行诊断、软件回环，以及离线生成和解析协议帧。

默认自动路由如下：

| 可用设备 | 控制来源 | 图传 |
|---|---|---|
| DT07 + VT13 | DT07 | VT13 |
| 仅 DT07 | DT07 | 无 |
| 仅 VT13 | VT13 | VT13 |
| 均不可用 | 禁止开始控制 | 无 |

切换控制来源前，先停止旧链路的输入发送并确认发送线程完成释放，再启用新链路。DT07 控制期间，VT13 保留图传所需的关键帧请求通道，不周期发送键鼠控制帧。

## 快速开始

### 下载发布版

在 [v1.6.1 Release](https://github.com/Situ-zzz/RoboMaster-Dual/releases/tag/v1.6.1) 下载对应系统的文件：

| 平台 | 下载 | 运行方式 |
|---|---|---|
| Windows x64 | [Windows 便携包 ZIP](https://github.com/Situ-zzz/RoboMaster-Dual/releases/download/v1.6.1/RoboMaster-Dual-Windows-x64-1.6.1.zip) | 完整解压，双击 `RoboMaster-Dual.exe`，无需安装 Python |
| Ubuntu x64 | [Ubuntu 源码安装包 TAR.GZ](https://github.com/Situ-zzz/RoboMaster-Dual/releases/download/v1.6.1/RoboMaster-Dual-Ubuntu-1.6.1.tar.gz) | 解压后运行 `bash install-ubuntu.sh`，再运行 `bash launch.sh` |

Ubuntu 安装包不内置 Python 虚拟环境，首次安装需要联网下载系统和 Python 依赖。两个系统的发布包均不附带项目测试文件、验证日志或演示码流。

可使用 Release 中的 [SHA256SUMS.txt](https://github.com/Situ-zzz/RoboMaster-Dual/releases/download/v1.6.1/SHA256SUMS.txt) 核对文件完整性。需要修改程序或自行构建时，请继续阅读下面的源码说明。

### 获取源码

```bash
git clone https://github.com/Situ-zzz/RoboMaster-Dual.git
cd RoboMaster-Dual
```

仓库保留运行源码、界面资源、安装与构建脚本、协议文档和许可证；不包含测试文件、演示码流、日志、虚拟环境或预编译客户端。

### Windows x64

安装 **Python 3.12 或更高版本的 x64 Python**，在 PowerShell 中运行：

```powershell
python -m venv .venv-qt
.\.venv-qt\Scripts\python.exe -m pip install -r requirements.txt
.\.venv-qt\Scripts\python.exe -m robomaster_dual gui
```

USB 用户态运行库及对应源码、校验值和许可证位于 `packaging/windows/vendor/`。程序沿用系统已安装的设备驱动，不安装或替换 USB 驱动。使用前关闭占用相同串口的其他客户端。

需要生成无需安装 Python 的便携版时，运行：

```powershell
powershell -ExecutionPolicy Bypass -File packaging/windows/build.ps1
```

构建结果位于 `dist/windows/RoboMaster-Dual-Windows-x64/`。完整保留目录内容，双击 `RoboMaster-Dual.exe` 启动；`RoboMaster-Tools.exe` 为命令行入口。详见 [Windows 构建说明](packaging/windows/README-build.md)。

### Ubuntu

以普通桌面用户运行，安装脚本会在需要时调用 `sudo`：

```bash
bash install-ubuntu.sh
bash launch.sh
```

脚本安装系统依赖、创建 `.venv-qt`、配置设备访问权限并添加应用菜单入口。若提示已加入 `dialout` 组，请注销并重新登录；已插入的设备需重新插拔。旧 `.venv` 会保留。

目前验证环境为 **Ubuntu 26.04.1 x64、X11 软件渲染虚拟机**。原生 Wayland 会话尚不支持相对鼠标捕获；需要键鼠控制时，请使用 X11 或可用的 XWayland 环境。捕获失败时程序会拒绝进入控制。

## 使用方法

1. 连接 DT07 和/或 VT13，启动客户端，检查顶部设备状态和当前控制来源。
2. 按 `F9` 或点击“连接图传”接入画面。
3. 在设置中检查串口和输入参数，应用修改后关闭设置。
4. 按 `F8` 或点击“开始控制”捕获键鼠，再按 `F8` 停止。

| 默认快捷键 | 操作（均可在设置中自定义） |
|---|---|
| `F8` | 开始 / 停止控制 |
| `Esc` | 打开 / 关闭设置 |
| `F9` | 连接 / 断开图传 |
| `F10` | 页面全屏 / 退出页面全屏（保留顶栏与底栏） |
| `F11` | 图传画面全屏 / 退出图传全屏（非控制态也可双击图传区域） |
| `F12` | 一键截图（保存 PNG 至系统图片目录） |
| `F7` | 开始 / 停止录屏（保存 MP4 至系统图片目录） |
| `F6` | 开启 / 关闭实时性能遥测浮层 |

支持的协议键位为 `W S A D Shift Ctrl Q E R F G Z X C V B`，并发送鼠标相对移动、左右键和滚轮输入。

打开设置会立即释放控制；关闭设置动画结束后，重新检查焦点、输入和链路条件，再决定是否恢复。失焦、最小化或调整窗口尺寸后，需要回到窗口并按 `F8` 重新开始。程序发出释放帧不代表无线接收端已确认接收。

右上角太阳/月亮开关切换主题；在“显示外观”中可开启“减少动画”。图传默认本地显示上限为 **540p / 30 FPS**，可选原始尺寸、540p、720p、1080p，以及 15 / 30 / 60 FPS。这些选项只影响本地显示，不修改遥控端编码参数。

## 命令行

以下示例使用源码环境的 `python`。Windows 便携版可将 `python -m robomaster_dual` 替换为 `RoboMaster-Tools.exe`；Ubuntu 安装后可替换为 `bash launch.sh`。

在已激活的 Python 虚拟环境中，执行 `python -m pip install --no-deps -e .` 安装源码入口后，也可直接使用 `robomaster-dual` 命令，例如 `robomaster-dual gui`。

```bash
# 自动识别设备并启动
python -m robomaster_dual gui

# 手动指定两路串口（Windows 示例）
python -m robomaster_dual gui --profile auto --dt07-port COM3 --vt13-port COM4

# 仅使用 VT13
python -m robomaster_dual gui --profile vt13 --vt13-port COM4

# 离线查看界面，不打开 USB
python -m robomaster_dual gui --demo --no-video

# 深色主题与软件渲染
python -m robomaster_dual gui --theme dark --software-rendering

# 只读查看设备和运行环境
python -m robomaster_dual ports
python -m robomaster_dual diagnose

# 离线生成 VT13 控制帧
python -m robomaster_dual frame --profile vt13 --keys W,SHIFT
```

Ubuntu 串口通常为 `/dev/ttyACM0` 等设备路径，以 `ports` 输出为准。两路控制串口默认使用 **961200 baud、8N1**。

仍兼容旧参数 `--rcn3-port`、`--profile rcn3` 及旧导入名，进入程序后统一使用 VT13 命名。新旧端口参数指定不同端口时会明确报错；旧名称不代表额外支持另一种遥控器。

## 配置与日志

| 平台 | 配置文件 |
|---|---|
| Windows | `%LOCALAPPDATA%\RoboMasterDual\ui-settings.json` |
| Ubuntu | `$XDG_CONFIG_HOME/robomaster-dual/ui-settings.json`，未设置时为 `~/.config/robomaster-dual/ui-settings.json` |

主题和减少动画偏好自动保存。Windows 新目录不存在配置时，会读取并迁移旧 `RoboMasterRCN3` 配置，保留原文件。

Windows 便携版窗口入口将启动和异常信息写入 `%LOCALAPPDATA%\RoboMasterDual\logs\client.log`；源码运行和命令行入口将信息输出到终端。

可通过 `ROBOMASTER_CONFIG_DIR` 覆盖配置目录，通过 `ROBOMASTER_LOG_DIR` 覆盖 Windows 便携版日志目录，通过 `VT13_USB_BACKEND=auto|libusb0|libusb1` 选择 Windows USB 后端。对应旧 `RCN3_*` 环境变量保留兼容，新变量优先。

## 技术与协议

- **界面**：PySide6-Essentials 6.12.0、Qt Quick / QML、Qt Quick Controls。
- **串口**：pyserial；DT07 与 VT13 各自独立发送，控制器负责自动路由。
- **视频**：PyUSB + PyAV；读取、解码与界面刷新分别调度，最新帧通过 `QImage` 显示。
- **输入**：Windows Raw Input / Linux XInput 2.1+，键盘和鼠标按钮由 Qt 接收。
- **软件渲染**：`--software-rendering` 关闭昂贵阴影并采用快速视频缩放，适用于远程桌面或图形兼容性排查。

| 项目 | DT07 | VT13 |
|---|---|---|
| USB VID:PID | `fff0:0008` | `2ca3:1020` |
| 键鼠控制通道 | USB 虚拟串口 | USB 接口 2 对应的虚拟串口 |
| 视频通道 | 本次未发现该路径 | 接口 0，Bulk IN `0x81` |
| 日志通道 | — | 接口 1，IN `0x82` |
| 原串口配置 | `961200 / 8N1` | `961200 / 8N1` |
| 控制帧 | `0x5A` 帧头，22 字节键鼠帧 | `0x55` DUML，26 字节键鼠帧 |

协议细节见 [DT07 协议](docs/PROTOCOL.md) 与 [VT13 协议](docs/VT13_PROTOCOL.md)。Python 包名统一为 `robomaster_dual`，Python 发行包和命令行入口名为 `robomaster-dual`；Windows 与 Ubuntu 共用此代码。

## 已知限制

- 已完成 Windows 桌面、100% / 125% / 150% Qt 缩放、软件渲染与便携运行检查；Ubuntu 完成隔离 X11 虚拟机启动、输入和离线视频检查。
- Ubuntu 原生 Wayland 相对输入暂不支持。
- 软件渲染或较慢的虚拟环境同时解码和频繁切换界面时，可能触发 250ms 看门狗并释放控制；需要重新检查状态后启动控制。

## 许可与声明

项目代码采用 [MIT License](LICENSE)。Qt / PySide、PyAV / FFmpeg、USB 库等依赖遵循各自许可，第三方来源和分发说明见 [NOTICE.md](NOTICE.md)。分发便携版时请保留随包的许可证和第三方声明。

本项目不分发 DJI 客户端、DJI 专有 DLL 或 Unity 资源。DJI、RoboMaster 及设备名称属于各自权利人。
