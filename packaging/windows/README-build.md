# Windows x64 构建

在 Windows x64 上安装 Python 3.12+ x64，从项目根目录运行：

```powershell
powershell -ExecutionPolicy Bypass -File packaging/windows/build.ps1
```

可选参数：

```powershell
packaging/windows/build.ps1 -Python python -BuildRoot C:/build/robomaster/work -DistRoot C:/build/robomaster/dist
```

构建脚本在 `%LOCALAPPDATA%/RoboMasterDual/build-venv-1.4` 安装固定版本依赖，避免较长 Qt 安装路径；不修改全局 Python，也不安装或替换 USB 设备驱动。

输出目录默认为 `dist/windows/RoboMaster-Dual-Windows-x64/`：

- `RoboMaster-Dual.exe`：窗口入口。
- `RoboMaster-Tools.exe`：命令行入口。
- `_internal/`：两入口共享的 Qt、QML、PyAV、串口及 USB 依赖。
- `LICENSE.txt`、`NOTICE.md`、`README.txt`：项目许可、第三方声明和启动说明。

`vendor/` 中保留运行所需的两个 x64 用户态 USB DLL、上游源码归档、许可证和校验值；它们不是内核驱动。构建文件将这些第三方声明和源码归档一并收集到 `_internal/licenses/usb/`。

请完整分发输出目录，并保留 Qt/PySide、PyAV/FFmpeg 等依赖自带的许可证目录。源码仓库不包含测试文件、演示码流及验证报告。

默认采用 Qt basic render loop；串口和视频解码使用后台线程。遇到图形兼容性问题可运行：

```powershell
.\RoboMaster-Tools.exe gui --software-rendering
```
