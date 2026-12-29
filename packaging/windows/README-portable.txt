RoboMaster Dual 1.6.0 — Windows x64

完整解压后双击 RoboMaster-Dual.exe。保留 _internal 文件夹，无需安装 Python。

DT07 优先控制，VT13 提供图传及备用控制。
默认快捷键（均可在“设置 → 键鼠输入”中自定义，自动防止与控制键冲突）：
F8：开始/停止控制；Esc：设置；F9：连接/断开图传；F10：页面全屏；F11（或双击画面）：图传全屏；F12：一键截图；F7：开始/停止录屏；F6：实时性能遥测。
打开设置立即释放控制；关闭设置后重新检查焦点和链路再决定是否恢复。
失焦、最小化或改变窗口尺寸后，回到窗口按 F8 重新开始。

右上角太阳/月亮开关切换主题。“显示外观”中可切换软解/硬解、画面填充模式、调试准星（含大小/颜色/透明度/偏移）、性能遥测、减少动画或检查更新（支持应用内自动下载校验安装或前往 GitHub 手动下载）。所有输入与显示参数自动持久化保存。
RoboMaster-Tools.exe 为命令行入口，可运行 ports、diagnose 或 gui --software-rendering。

沿用现有设备驱动，不安装或替换 USB 驱动。关闭占用相同串口的其他客户端。
本版本尚未完成真实遥控器、机器人及无线链路验证。

源码与完整说明：https://github.com/Situ-zzz/RoboMaster-Dual
配置：%LOCALAPPDATA%\RoboMasterDual\ui-settings.json
日志：%LOCALAPPDATA%\RoboMasterDual\logs\client.log

保留 LICENSE.txt、NOTICE.md、_internal 中的许可证和第三方声明。
本项目不是 DJI 官方客户端。
