# VT13 控制与图传协议

本文描述 `robomaster_dual/vt13_protocol.py`、`transport.py` 和 `video.py` 使用的协议。设备名称统一为 VT13；旧 `rcn3` 名称只作为兼容入口保留。

协议依据所提供的 RoboMasterClient 12.0.0.213_Student 客户端分析，尚未取得真实设备 USB 抓包；固件兼容性和无线接收行为仍需实机验证。

## USB 接口

USB 设备标识为 **`2CA3:1020`**，不同接口承担不同职责：

| 接口 | 用途 |
|---|---|
| MI_00 / interface 0 | 图传，Bulk IN `0x81` |
| MI_01 / interface 1 | 诊断数据，IN `0x82`；不是视频 |
| MI_02 / interface 2 | 控制与关键帧请求的虚拟串口（`USB VCOM For Protocol`，默认自动选用） |
| MI_04 / interface 4 | 调试虚拟串口（`USB VCOM For Debug`，自动识别时跳过） |

控制串口为 **961200 baud、8N1**，无流控，打开后等待约 300ms。

原客户端将 interface 0 的数据直接交给 HEVC 解析器；本实现按原始 HEVC 码流交给 PyAV。实际设备是否稳定提供参数集、是否存在固件差异，仍需抓包确认。

## DUML 帧

帧由 11 字节头、负载和 2 字节 CRC16 组成，多字节字段均为小端。

| 偏移 | 字节数 | 内容 |
|---|---:|---|
| 0 | 1 | 帧头 `55` |
| 1 | 2 | 低 10 位为总长度，高 6 位为版本 1 |
| 3 | 1 | 前 3 字节 CRC8 |
| 4 | 1 | 发送方，当前为 `AA` |
| 5 | 1 | 接收方，低 5 位 type、高 3 位 ID |
| 6 | 2 | 序号，当前路径为 0 |
| 8 | 1 | 标志，当前为 `40` |
| 9 | 1 | 命令集 |
| 10 | 1 | 命令 ID |
| 11 | n | 负载 |
| 11+n | 2 | 此前全部字节的 CRC16 |

CRC8 初值 `0x77`，反射多项式 `0x8C`。CRC16 初值 **`0x3692`**，反射多项式 `0x8408`；与 DT07 的 CRC16 初值不同。

## 键鼠负载

控制帧总长 **26 字节**，命令集 `3F`、命令 ID `11`、接收方 `06`；负载为 13 字节：

| 负载偏移 | 类型 | 内容 |
|---|---|---|
| 0 | uint8 | sdr，置 0 |
| 1 | int16 | 鼠标 X |
| 3 | int16 | 鼠标 Y |
| 5 | int16 | 鼠标 Z / 滚轮 |
| 7 | uint8 | 左键 bits 0:1，右键 bits 2:3，中键 bits 4:5 |
| 8 | uint8 | 键盘低字节 |
| 9 | uint16 | ssfn，置 0 |
| 11 | uint8 | 键盘高字节 |
| 12 | uint8 | 保留，置 0 |

键盘 bit 0～15 为 `W S A D Shift Ctrl Q E R F G Z X C V B`。按钮值采用 0 / 1；当前 GUI 发送左右键，中键为编码接口的可选参数。

全部释放帧：

```text
55 1A 04 B1 AA 06 00 00 40 3F 11 00 00 00 00 00 00 00 00 00 00 00 00 00 66 1E
```

## 关键帧请求

请求与取消均使用命令集 `01`、命令 ID `01`、接收方 `0E`，总长 23 字节：

```text
请求：55 17 04 38 AA 0E 00 00 40 01 01 00 00 00 00 00 24 00 00 00 24 8F 06
取消：55 17 04 38 AA 0E 00 00 40 01 01 00 00 00 00 00 04 00 00 00 04 1C 47
```

DT07 为当前控制来源时，VT13 仍可发送图传所需的关键帧请求和取消命令，但不会周期发送键鼠控制或中性控制帧。

## API

```python
encode_input(state: InputState, seq=0, *, middle=False) -> bytes
encode_keyframe(request=True, seq=0) -> bytes
encode_packet(cmd_set, cmd_id, payload=b'', *, receiver=0x0e,
              sender=0xaa, seq=0, ack=0x40) -> bytes
decode_packet(frame) -> DumlPacket
```

离线生成样例：

```bash
python -m robomaster_dual frame --profile vt13 --keys W,SHIFT --mouse 12 -9 100
```
