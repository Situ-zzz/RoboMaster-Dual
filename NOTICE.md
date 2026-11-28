# 依赖、许可与来源

本项目独立实现协议、USB 接收、解码调用及界面，不分发 DJI 客户端、RC150.dll、DJI DLL 或 Unity 资源。

- [PySide6-Essentials / Shiboken 6.12.0](https://pypi.org/project/PySide6-Essentials/6.12.0/)：采用其开源许可，PySide/Qt 库以动态库形式提供；许可文本及第三方声明随实际 wheel 一同打包。Qt 库主要采用 LGPLv3 / GPLv3 或商业许可，具体以各模块许可为准。[Qt 许可说明](https://doc.qt.io/qt-6/licensing.html)、[Qt for Python 源码](https://code.qt.io/cgit/pyside/pyside-setup.git/)、[Qt 6.12 源码发布](https://download.qt.io/official_releases/qt/6.12/)。本项目未修改 Qt/PySide 库，用户可按其许可替换便携包中的动态库。
- [pyserial 3.5](https://github.com/pyserial/pyserial)：BSD 3-Clause。
- [PyUSB 1.3.1](https://github.com/pyusb/pyusb)：BSD 3-Clause。
- [PyAV 19.0.2](https://github.com/PyAV-Org/PyAV)：BSD 3-Clause。wheel 附带的 FFmpeg 和编解码器依赖有各自许可，以实际 wheel 附带声明及上游源码为准：[PyAV](https://github.com/PyAV-Org/PyAV)、[FFmpeg](https://ffmpeg.org/)。
- Windows 用户态 [libusb](https://libusb.info/) 与 [libusb-win32](https://github.com/mcuee/libusb-win32) 库采用 LGPL 许可；已验证的下载地址、源码、校验和及许可位于 `packaging/windows/vendor`，发布包的 `licenses/usb` 保留副本。它们不是设备驱动。
- Python 使用 PSF 许可；PyInstaller 引导程序按其 GPL 引导程序例外分发。

`licenses/`、`_internal/*dist-info/licenses` 和 Qt 的 `resources` 中保留实际分发依赖的许可、归属及第三方声明。Ubuntu 从 PyPI/Ubuntu 软件源安装运行依赖；源码包不内置它们。1.4.0 不再依赖或分发 Pygame/SDL。

QML 界面和 SVG 图标为本项目原创。README 截图来自离线演示；其中的设备状态是模拟状态。DJI、RoboMaster 及设备名称属于各自权利人；本项目不是 DJI 官方客户端。
