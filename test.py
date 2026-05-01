import time
import base64
import json
import threading
import ctypes
import ctypes.wintypes
import win32gui
import win32ui
import win32con
import win32api
import win32process
from PIL import Image
import io
import requests
from openai import OpenAI
import player

# ─── 按键测试工具 ─────────────────────────────────────────────────────────────

# 常用VK码候选表：对于方向键，模拟器有时用扫描码直接读，有时走numpad
# 格式: (显示名, vk_code, 备注)
_CANDIDATE_KEYS = [
    # 方向键两套
    ("UP(VK_UP)",        0x26, "标准方向键↑"),
    ("DOWN(VK_DOWN)",    0x28, "标准方向键↓"),
    ("LEFT(VK_LEFT)",    0x25, "标准方向键←"),
    ("RIGHT(VK_RIGHT)",  0x27, "标准方向键→"),
    # 字母键
    ("W",  0x57, "字母W"),
    ("S",  0x53, "字母S"),
    ("A",  0x41, "字母A"),
    ("D",  0x44, "字母D"),
    # 小键盘
    ("NUM8",  0x68, "数字键盘8"),
    ("NUM2",  0x6A, "数字键盘2(×)"),  # 注：2是0x62
    ("NUM2b", 0x62, "数字键盘2"),
    ("NUM4",  0x64, "数字键盘4"),
    ("NUM6",  0x66, "数字键盘6"),
    # 其他常见
    ("Z",     0x5A, "字母Z"),
    ("X",     0x58, "字母X"),
    ("ENTER", 0x0D, "回车"),
    ("SHIFT", 0x10, "Shift"),
    ("CTRL",  0x11, "Ctrl"),
    ("ALT",   0x12, "Alt"),
    ("F1",    0x70, "F1"),
    ("SPACE", 0x20, "空格"),
]


def testkey(win_handel: int):
    """
    交互式按键测试工具。
    功能：
      1. 遍历候选键表，每个键按下0.3秒后松开，用户观察游戏是否响应
      2. 支持手动输入VK十六进制码测试任意键
      3. 找到有效键后可直接更新 NES_KEY_MAP

    用法：直接运行脚本时选择 testkey 模式，或在代码中调用 testkey(hwnd)
    """
    print("\n" + "="*60)
    print("  NES 按键有效性测试工具")
    print("="*60)
    print(f"目标窗口句柄: {win_handel}  ({win32gui.GetWindowText(win_handel)})")
    print("每次按键前脚本会激活模拟器窗口，请观察游戏画面是否响应。\n")

    found: dict[str, int] = {}   # key方向 -> 有效vk

    directions = ['up', 'down', 'left', 'right']

    while True:
        print("\n选择操作:")
        print("  1. 自动遍历候选键（推荐先跑这个）")
        print("  2. 手动输入VK码测试")
        print("  3. 显示当前找到的有效键，并写入 NES_KEY_MAP")
        print("  4. 退出测试")
        choice = input(">>> ").strip()

        if choice == '1':
            print(f"\n开始遍历，共 {len(_CANDIDATE_KEYS)} 个候选键。")
            print("每个键会按下后等待 0.5 秒，请看游戏是否响应。\n")
            for name, vk, desc in _CANDIDATE_KEYS:
                input(f"  准备测试 [{name}] ({desc})  —— 按 Enter 发送...")
                player._focus_window(win_handel)
                player.send_button(win_handel, vk, 1)
                time.sleep(0.3)
                player.send_button(win_handel, vk, 0)
                resp = input(f"  [{name}] 游戏有响应吗？(y/n/s=跳过剩余) ").strip().lower()
                if resp == 'y':
                    print(f"    ✓ 有效键: {name} = 0x{vk:02X}")
                    # 猜测对应方向
                    for d in directions:
                        if d in name.lower() or (d == 'up' and '8' in name) \
                                or (d == 'down' and '2' in name) \
                                or (d == 'left' and ('4' in name or name in ('A','LEFT'))) \
                                or (d == 'right' and ('6' in name or name in ('D','RIGHT'))):
                            if d not in found:
                                found[d] = vk
                                print(f"    → 记录为方向: {d}")
                elif resp == 's':
                    break

        elif choice == '2':
            vk_str = input("  输入VK十六进制码（如 0x26 或 26）: ").strip()
            try:
                vk = int(vk_str, 16) if vk_str.startswith('0x') or len(vk_str) <= 2 else int(vk_str)
            except ValueError:
                print("  格式错误，请输入如 0x26 或 26")
                continue
            hold = input(f"  按住时长(秒，默认0.3): ").strip()
            hold = float(hold) if hold else 0.3
            player._focus_window(win_handel)
            print(f"  发送 VK=0x{vk:02X} ...")
            player.send_button(win_handel, vk, 1)
            time.sleep(hold)
            player.send_button(win_handel, vk, 0)
            resp = input("  游戏有响应吗？(y/n) ").strip().lower()
            if resp == 'y':
                label = input("  这个键对应哪个方向/功能（up/down/left/right/A/B/start/select）? ").strip()
                if label:
                    found[label] = vk
                    print(f"  ✓ 记录: {label} = 0x{vk:02X}")

        elif choice == '3':
            if not found:
                print("  还没有找到有效键。")
            else:
                print("\n  当前找到的有效键映射:")
                for k, v in found.items():
                    old = NES_KEY_MAP.get(k)
                    mark = " (与原配置相同)" if old == v else f" (原为 0x{old:02X})" if old else " (新增)"
                    print(f"    {k:8s} = 0x{v:02X}{mark}")
                yn = input("\n  写入 NES_KEY_MAP？(y/n) ").strip().lower()
                if yn == 'y':
                    NES_KEY_MAP.update(found)
                    print("  ✓ 已更新 NES_KEY_MAP（本次运行生效）")
                    print("  提示：请同步修改脚本中 NES_KEY_MAP 的对应值以永久保存。")

        elif choice == '4':
            print("退出测试。")
            break
        else:
            print("  请输入 1/2/3/4")


import sys
print(sys.argv)
title = sys.argv[1] if len(sys.argv) > 1 else input("请输入模拟器窗口标题: ").strip()
hwnd = player.get_win_handel(title)
testkey(hwnd)