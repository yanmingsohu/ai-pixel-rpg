"""
player.py - NES游戏AI智能体
使用AI模型通过视觉感知来玩NES模拟器游戏
"""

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
from PIL import Image
import io
import requests
from openai import OpenAI
import pydirectinput
from pathlib import Path
import yaml
import numpy as np

# ─── 扩展键标志 ───────────────────────────────────────────────────────────────
# 方向键/Home/End等是扩展键，PostMessage WM_KEYDOWN 的 lParam 需要带 KF_EXTENDED
# 否则模拟器收到的 lParam 不对，可能被忽略
_EXTENDED_KEYS = {
    0x25, 0x26, 0x27, 0x28,   # VK_LEFT/UP/RIGHT/DOWN
    0x21, 0x22, 0x23, 0x24,   # VK_PRIOR/NEXT/END/HOME
    0x2D, 0x2E,                # VK_INSERT/DELETE
    0x6F,                      # VK_DIVIDE
}

# ─── 配置 ────────────────────────────────────────────────────────────────────

with open("config.yaml", "r", encoding="utf-8") as f:
    cfg = yaml.safe_load(f)
    window_title = cfg.get("window_title", "VirtuaNES")
    loop_interval = cfg.get("loop_interval", 1.5)
    base_url = cfg.get("base_url", "http://localhost:7001")
    api_key = cfg.get("api_key", "")
    MODEL = cfg.get("model", "gpt-4o")

# NES虚拟键码映射 (以FCEUx/MESEN等模拟器常用热键为例，可按需调整)
NES_KEY_MAP = {
    'up':     'w',
    'down':   's',
    'left':   'a',
    'right':  'd',
    'A':      'j',
    'B':      'k',
    'start':  'enter',
    'select': 'shift',
}


def load_conf():
  return cfg

# ─── 窗口操作 ─────────────────────────────────────────────────────────────────

def get_win_handel(windows_title_name: str) -> int:
    """
    获取指定标题的窗口句柄。
    :param windows_title_name: 窗口标题字符串（支持精确匹配）
    :return: 窗口句柄 (HWND)，未找到则抛出异常
    """
    hwnd = win32gui.FindWindow(None, windows_title_name)
    if hwnd == 0:
        # 模糊匹配：枚举所有窗口寻找含有该字符串的标题
        results = []
        def enum_cb(h, _):
            title = win32gui.GetWindowText(h)
            if windows_title_name.lower() in title.lower():
                results.append(h)
        win32gui.EnumWindows(enum_cb, None)
        if not results:
            raise RuntimeError(f"找不到标题含 '{windows_title_name}' 的窗口")
        hwnd = results[0]
    return hwnd


def shot_screen(win_handel: int) -> Image.Image:
    """
    对指定窗口进行截屏，返回 PIL RGB 图像对象。
    :param win_handel: 窗口句柄
    :return: PIL Image (RGB)
    """
    # 确保窗口不最小化
    if win32gui.IsIconic(win_handel):
        win32gui.ShowWindow(win_handel, win32con.SW_RESTORE)
        time.sleep(0.1)

    left, top, right, bottom = win32gui.GetWindowRect(win_handel)
    width = right - left
    height = bottom - top

    hwnd_dc = win32gui.GetWindowDC(win_handel)
    mfc_dc = win32ui.CreateDCFromHandle(hwnd_dc)
    save_dc = mfc_dc.CreateCompatibleDC()

    save_bitmap = win32ui.CreateBitmap()
    save_bitmap.CreateCompatibleBitmap(mfc_dc, width, height)
    save_dc.SelectObject(save_bitmap)

    # 使用 PrintWindow 以兼容硬件加速窗口
    result = ctypes.windll.user32.PrintWindow(win_handel, save_dc.GetSafeHdc(), 3)
    if not result:
        # 回退到 BitBlt
        save_dc.BitBlt((0, 0), (width, height), mfc_dc, (0, 0), win32con.SRCCOPY)

    bmpinfo = save_bitmap.GetInfo()
    bmpstr = save_bitmap.GetBitmapBits(True)
    img = Image.frombuffer('RGB', (bmpinfo['bmWidth'], bmpinfo['bmHeight']),
                           bmpstr, 'raw', 'BGRX', 0, 1)

    win32gui.DeleteObject(save_bitmap.GetHandle())
    save_dc.DeleteDC()
    mfc_dc.DeleteDC()
    win32gui.ReleaseDC(win_handel, hwnd_dc)

    return img


def compress_img(img: Image.Image) -> Image.Image:
    """
    压缩图像：转换为4bit调色板色彩（最多16色），有损压缩，减小体积以加速AI解析。
    :param img: PIL Image (RGB)
    :return: 压缩后的 PIL Image (P模式，调色板)
    """
    # 缩放到较小分辨率（NES原生256x240，保持宽高比）
    max_size = (256, 240)
    img = img.copy()
    img.thumbnail(max_size, Image.LANCZOS)

    # 量化为16色（4bit调色板）
    img_p = img.quantize(colors=16, method=Image.Quantize.MEDIANCUT)
    return img_p


def _img_to_base64(img: Image.Image) -> str:
    """将 PIL Image 转为 base64 JPEG 字符串（用于API传输）。"""
    # 转回 RGB 再编码（调色板图不能直接JPEG）
    if img.mode != 'RGB':
        img = img.convert('RGB')
    buf = io.BytesIO()
    img.save(buf, format='JPEG', quality=40, optimize=True)
    return base64.b64encode(buf.getvalue()).decode('utf-8')


def img_to_url(img):
    return f"data:image/jpeg;base64,{_img_to_base64(img)}"


def image_diff(img1: Image.Image, img2: Image.Image):
    a = np.array(img1)
    b = np.array(img2)

    # 保证尺寸一致
    if a.shape != b.shape:
        return 1.0

    diff = np.mean(np.abs(a - b)) / 255.0
    return diff  # 0 = 完全相同，1 = 完全不同
# ─── 按键控制 ─────────────────────────────────────────────────────────────────

# 用于管理"连按"线程的字典 {key_name: threading.Event}
_auto_repeat_events: dict[str, threading.Event] = {}
# 用于管理"按住"状态 {key_name: bool}
_held_keys: dict[str, bool] = {}


def send_button(__win_handel, key_name: str, key_down: bool):
    """
    用 pydirectinput 发送按键。
    :param key_name: NES_KEY_MAP 中的键名，如 'up' / 'A' / 'start'
    :param key_down: True=按下, False=松开
    """
    key = NES_KEY_MAP.get(key_name)
    if key is None:
        raise ValueError(f"未知按键: {key_name}，可用: {list(NES_KEY_MAP)}")
    
    if key_down:
        pydirectinput.keyDown(key)
    else:
        pydirectinput.keyUp(key)
        

def _press_once(win_handel, key_code, hold_secs: float = 0.08):
    key = NES_KEY_MAP.get(key_code)
    if key is None:
        raise ValueError(f"未知按键: {key_name}，可用: {list(NES_KEY_MAP)}")
    """按下再松开一次。"""
    pydirectinput.press(key)


def _start_auto_repeat(win_handel: int, key_name: str, key_code: int, interval: float = 0.1):
    """开始连按线程（10次/秒）。"""
    if key_name in _auto_repeat_events:
        return  # 已在连按
    stop_event = threading.Event()
    _auto_repeat_events[key_name] = stop_event

    def _repeat():
        while not stop_event.is_set():
            send_button(win_handel, key_code, 1)
            time.sleep(0.05)
            send_button(win_handel, key_code, 0)
            time.sleep(interval - 0.05)

    t = threading.Thread(target=_repeat, daemon=True)
    t.start()


def _stop_auto_repeat(key_name: str):
    """停止连按线程。"""
    ev = _auto_repeat_events.pop(key_name, None)
    if ev:
        ev.set()


def apply_push(win_handel: int, params: dict):
    """
    根据 push 工具参数执行按键操作。
    params 键: up, down, left, right, A, B, start, select
    值含义: 1=按一下, >=2=按N下, -1=按住, 0=松开, -2=开始连按
    """
    key_order = ['up', 'down', 'left', 'right', 'A', 'B', 'start', 'select']
    for key_name in key_order:
        val = params.get(key_name, 0)
        kc = key_name
        if kc is None:
            continue

        if val == 0:
            # 松开：停止连按/按住
            send_button(win_handel, kc, 0)
            _stop_auto_repeat(key_name)
            _held_keys.pop(key_name, None)

        elif val == -1:
            # 按住
            if not _held_keys.get(key_name):
                send_button(win_handel, kc, 1)
                _held_keys[key_name] = True

        elif val == -2:
            # 连按（10次/秒）
            _start_auto_repeat(win_handel, key_name, kc, interval=0.1)

        elif val >= 1:
            # 按 val 次
            for _ in range(int(val)):
                _press_once(win_handel, kc)


# ─── AI 对话 ──────────────────────────────────────────────────────────────────

# 工具定义（OpenAI function calling 格式）
TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "push",
            "description": "控制NES手柄按键。每个参数对应一个按键。",
            "parameters": {
                "type": "object",
                "properties": {
                    "up":     {"type": "integer", "description": "上: 1按一下,≥2按多下,-1按住,0松开,-2连按"},
                    "down":   {"type": "integer", "description": "下"},
                    "left":   {"type": "integer", "description": "左"},
                    "right":  {"type": "integer", "description": "右"},
                    "A":      {"type": "integer", "description": "A键"},
                    "B":      {"type": "integer", "description": "B键"},
                    "start":  {"type": "integer", "description": "Start键"},
                    "select": {"type": "integer", "description": "Select键"},
                },
                "required": []
            }
        }
    }
]

client = OpenAI(base_url=base_url, api_key=api_key)


def chat(messages: list[dict], img: Image.Image) -> str:
    """
    与AI模型对话，发送压缩后的图像。
    在控制台打印AI返回内容。
    :param messages: 对话历史列表（含系统提示词）
    :param img:      经 compress_img 压缩后的图像
    :return:         AI完整应答文本
    """
    img_b64 = _img_to_base64(img)

    # 把图像附到最后一条 user 消息，或新建一条
    vision_message = {
        "role": "user",
        "content": [
            {
                "type": "image_url",
                "image_url": {
                    "url": f"data:image/jpeg;base64,{img_b64}",
                    "detail": "low"
                }
            },
            {
                "type": "text",
                "text": "以上是当前游戏画面截图，请分析并决定下一步操作。"
            }
        ]
    }

    send_messages = messages + [vision_message]

    response = client.chat.completions.create(
        model=MODEL,
        messages=send_messages,
        tools=TOOLS,
        tool_choice="auto",
        max_tokens=1024,
    )

    choice = response.choices[0]
    msg = choice.message

    # 打印文本部分
    if msg.content:
        print(f"\n[AI] {msg.content}")

    # 打印工具调用
    if msg.tool_calls:
        for tc in msg.tool_calls:
            print(f"[工具调用] {tc.function.name}({tc.function.arguments})")

    # 返回完整应答（文本 + 序列化的 tool_calls）
    parts = []
    if msg.content:
        parts.append(msg.content)
    if msg.tool_calls:
        for tc in msg.tool_calls:
            parts.append(f"[push] {tc.function.arguments}")
    return "\n".join(parts)


def check_push(resp_message, win_handel: int):
    """
    检查AI应答中的工具调用，提取 push 参数并执行按键操作。
    :param resp_message: client.chat.completions 返回的 message 对象
    :param win_handel:   窗口句柄
    """
    if not resp_message.tool_calls:
        return

    for tc in resp_message.tool_calls:
        if tc.function.name != 'push':
            continue
        try:
            params = json.loads(tc.function.arguments)
        except json.JSONDecodeError:
            print(f"[警告] 无法解析工具参数: {tc.function.arguments}")
            continue

        print(f"[执行按键] {params}")
        apply_push(win_handel, params)


def ctrl_c(func, end):
  try:
    print("[启动] 开始游戏循环，按 Ctrl+C 退出\n")
    func()
  except KeyboardInterrupt:
    print("\n[退出] 用户中断，正在释放所有按键...")
    # 释放所有可能按住的键
    for key_name, kc in NES_KEY_MAP.items():
        send_button(hwnd, key_name, 0)
        _stop_auto_repeat(key_name)
    print("[退出] 完成")