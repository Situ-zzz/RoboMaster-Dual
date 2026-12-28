import argparse
from dataclasses import asdict
import json
import os
import signal
import sys
from . import __version__
from .protocol import DEFAULT_BAUD, DEFAULT_RATE, InputState, Key, decode, encode


def _print(value):
    print(json.dumps(value, ensure_ascii=False, indent=2))


def normalize_profile(value):
    return 'vt13' if value == 'rcn3' else value


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="robomaster-dual", description="RoboMaster DT07 优先控制 + VT13 图传与备用控制")
    parser.add_argument("--version", action="version", version=__version__)
    sub = parser.add_subparsers(dest="command")
    gui = sub.add_parser("gui", help="图形界面（默认）")
    gui.add_argument("--port", help="单路模式串口；auto 模式兼容为 VT13 串口，例如 COM3")
    gui.add_argument("--dt07-port", help="指定 DT07 串口；省略时自动识别")
    gui.add_argument("--vt13-port", help="指定 VT13 控制/图传命令串口；省略时自动识别")
    gui.add_argument("--rcn3-port", help=argparse.SUPPRESS)
    gui.add_argument("--baud", type=int, default=DEFAULT_BAUD)
    gui.add_argument("--rate", type=float, default=DEFAULT_RATE)
    gui.add_argument("--gain", type=float, default=None, help="相对鼠标移动倍率（覆盖已保存设置）")
    gui.add_argument("--wheel-gain", type=float, default=None, help="滚轮每格对应数值（覆盖已保存设置）")
    gui.add_argument("--no-invert-y", action="store_true", help="屏幕向下移动为正（覆盖已保存设置）")
    gui.add_argument("--demo", action="store_true", help="离线界面演示，不打开 USB")
    gui.add_argument("--record", help="将实际发送的原始帧追加到 JSONL 文件")
    gui.add_argument("--smoke-seconds", type=float, default=0, help=argparse.SUPPRESS)
    gui.add_argument("--profile", type=normalize_profile, choices=("auto", "vt13", "dt07"), default="auto",
                     help="默认双设备自动路由，DT07 优先；也可锁定单路协议")
    gui.add_argument("--theme", choices=("light", "dark"), help="覆盖保存的浅色 / 深色界面主题")
    gui.add_argument("--software-rendering", action="store_true", help="使用 Qt 软件渲染，适用于远程桌面或旧显卡")
    gui.add_argument("--no-video", action="store_true", help="不启动图传")
    gui.add_argument("--video-file", help="离线 HEVC 码流回放，测试解码和显示")
    gui.add_argument("--usb-bus", type=int, help="多个图传设备时指定 USB bus")
    gui.add_argument("--usb-address", type=int, help="多个图传设备时指定 USB address")
    sub.add_parser("ports", help="只读列出 USB 串口")
    sub.add_parser("diagnose", help="只读检查桌面会话、系统和串口")
    check = sub.add_parser("self-test", help="软件串口回环检查，不发送到遥控器")
    check.add_argument("--video-file", help="同时检查指定 HEVC 文件的实际解码，不打开 USB")
    frame = sub.add_parser("frame", help="离线生成控制帧")
    frame.add_argument("--keys", default="", help="例如 W,SHIFT,Q")
    frame.add_argument("--mouse", nargs=3, type=int, metavar=("X", "Y", "Z"), default=(0, 0, 0))
    frame.add_argument("--left", action="store_true")
    frame.add_argument("--right", action="store_true")
    frame.add_argument("--profile", type=normalize_profile, choices=("vt13", "dt07"), default="dt07",
                       help="离线帧类型；默认保留旧版 dt07 行为，VT13 请显式指定")
    decoder = sub.add_parser("decode", help="离线校验并解析 DT07 或 VT13 DUML 控制帧")
    decoder.add_argument("hex_frame")
    args = parser.parse_args(["gui"] if argv is None and len(sys.argv) == 1 else argv)
    try:
        if args.command in (None, "gui"):
            values = vars(args)
            if values.get('vt13_port') and values.get('rcn3_port') and values['vt13_port'] != values['rcn3_port']:
                raise ValueError('--vt13-port 与旧端口参数冲突，请只指定一个端口')
            if values.get('smoke_seconds') and not values.get('demo'):
                raise ValueError('界面自动检查必须与 --demo 一起使用')
            from .gui import App, Options
            options = Options(port=values.get("port"), baud=values.get("baud", DEFAULT_BAUD),
                              rate=values.get("rate", DEFAULT_RATE),
                              gain=1.0 if values.get("gain") is None else values["gain"],
                              wheel_gain=100.0 if values.get("wheel_gain") is None else values["wheel_gain"],
                              invert_y=not values.get("no_invert_y", False),
                              gain_explicit=values.get("gain") is not None,
                              wheel_gain_explicit=values.get("wheel_gain") is not None,
                              invert_y_explicit=bool(values.get("no_invert_y", False)),
                              demo=values.get("demo", False),
                              record=values.get("record"), smoke_seconds=values.get("smoke_seconds", 0),
                              profile=values.get("profile", "auto"),
                              video=not values.get("no_video", False) and values.get("profile", "auto") != "dt07",
                              dt07_port=values.get("dt07_port"),
                              vt13_port=values.get("vt13_port") or values.get('rcn3_port') or (values.get("port") if values.get("profile", "auto") == "auto" else None),
                              video_file=values.get("video_file"),
                              usb_bus=values.get("usb_bus"), usb_address=values.get("usb_address"),
                              theme=values.get("theme"), software_rendering=values.get('software_rendering', False))
            if options.smoke_seconds and not options.demo:
                raise ValueError("界面自动检查必须与 --demo 一起使用")
            app = App(options)
            def stop(signum, frame):
                # Only set a flag in a signal handler; acquiring input locks
                # here could deadlock if interrupted inside an input update.
                app.running = False
            previous = {sig: signal.signal(sig, stop) for sig in (signal.SIGINT, signal.SIGTERM)}
            try:
                return app.run()
            finally:
                for sig, handler in previous.items():
                    signal.signal(sig, handler)
        if args.command == "ports":
            from .devices import discover
            _print([d.to_dict() for d in discover()])
        elif args.command == "diagnose":
            from .devices import diagnose
            _print(diagnose())
        elif args.command == "frame":
            keys = 0
            for name in args.keys.upper().replace("+", ",").split(","):
                if name.strip():
                    keys |= int(Key[name.strip()])
            state = InputState(*args.mouse, int(args.left), int(args.right), keys)
            if args.profile == "vt13":
                from .vt13_protocol import encode_input
                data = encode_input(state)
            else:
                data = encode(state)
            _print({"profile": args.profile, "hex": data.hex(" "), "state": asdict(state), "keys": state.keys})
        elif args.command == "decode":
            data = bytes.fromhex(args.hex_frame)
            if data[:1] == b"\x55":
                from .vt13_protocol import decode_packet
                packet = decode_packet(data)
                _print({**asdict(packet), "payload": packet.payload.hex(" ")})
            else:
                state = decode(data)
                _print({**asdict(state), "keys": state.keys})
        elif args.command == "self-test":
            import serial
            from .vt13_protocol import encode_input, encode_keyframe, decode_packet
            states = [InputState(), InputState(12, -9, 100, 1, 0, int(Key.W | Key.SHIFT)),
                      InputState(-123, 456, -200, 0, 1, 0xFFFF)]
            frames = [encode(state) for state in states] + [encode_input(state) for state in states]
            frames += [encode_keyframe(True), encode_keyframe(False)]
            with serial.serial_for_url("loop://", baudrate=DEFAULT_BAUD, timeout=1, write_timeout=1) as port:
                for expected in frames:
                    if port.write(expected) != len(expected) or port.read(len(expected)) != expected:
                        raise RuntimeError("串口回环字节不一致")
                    if expected[0] == 0x55:
                        decode_packet(expected)
                    else:
                        decode(expected)
            result = {"software_loopback": "passed", "profiles": ["dt07", "vt13"],
                      "frames": len(frames), "hardware_tested": False}
            if args.video_file:
                from .video import VideoOptions, VideoReceiver
                receiver = VideoReceiver(VideoOptions(source_file=args.video_file,
                                                      file_loop=False, file_fps=120))
                receiver.start()
                if not receiver.join(20):
                    receiver.request_stop()
                    receiver.join(2)
                    raise RuntimeError("视频解码检查超时；请使用较短的 HEVC 测试文件")
                status = receiver.status
                if status.phase != "eof" or not status.frames_decoded:
                    raise RuntimeError(status.error or "视频文件没有可解码的画面")
                result["video_decode"] = "passed"
                result["video_frames"] = status.frames_decoded
            _print(result)
    except (ValueError, KeyError, ImportError, RuntimeError, OSError) as error:
        print(f"错误：{error}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
