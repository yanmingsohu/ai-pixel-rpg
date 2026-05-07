"""
player.py - NES游戏AI智能体
使用AI模型通过视觉感知来玩NES模拟器游戏
"""
import os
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
import re
import sys
import math
import contextlib
from PIL import Image, ImageDraw, ImageFont
import io
import requests
from openai import OpenAI
import pydirectinput
from pathlib import Path
import yaml
import numpy as np
from tqdm import tqdm
from rich.console import Console
from rich.live import Live
from rich.panel import Panel
from rich.text import Text
from rich import box
from types import SimpleNamespace
from ctypes import windll
from .tools_def import TOOLS
from contextlib import contextmanager

user32 = windll.user32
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
CONFIG_FILE = "config.yaml"
cfg = None
client = None
_cfg_mtime = None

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


def __init():
    global cfg, client
    cfg = load_conf(True)
    client = OpenAI(
        base_url = cfg.get("base_url", "http://localhost:7001"), 
        api_key  = cfg.get("api_key", ""))


def load_conf(force_re_load=False):
    global cfg, _cfg_mtime
    mtime = os.path.getmtime(CONFIG_FILE)
    # 判断是否需要重新加载
    if (
        force_re_load
        or cfg is None
        or _cfg_mtime is None
        or mtime != _cfg_mtime
    ):
        with open(CONFIG_FILE, "r", encoding="utf-8") as f:
            cfg = yaml.safe_load(f)
            _cfg_mtime = mtime
    return cfg


# 测试函数执行时间
# with timer("report_block"): 包围
@contextmanager
def timer(label=""):
    t0 = time.perf_counter()
    yield
    ms = (time.perf_counter() - t0) * 1000
    print(f"{label}: {ms:.3f} ms")
    
    
__init()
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
    
    
def force_foreground(hwnd):
    if not win32gui.IsWindow(hwnd):
        return False

    placement = win32gui.GetWindowPlacement(hwnd)
    if placement[1] == win32con.SW_SHOWMINIMIZED:
        win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)

    # 将当前线程与目标窗口线程输入队列绑定
    cur_thread = win32api.GetCurrentThreadId()
    target_thread = win32process.GetWindowThreadProcessId(hwnd)[0]
    fg_hwnd = user32.GetForegroundWindow()
    fg_thread = win32process.GetWindowThreadProcessId(fg_hwnd)[0]

    attached = False
    try:
        if cur_thread != fg_thread:
            user32.AttachThreadInput(cur_thread, fg_thread, True)
            attached = True

        win32gui.ShowWindow(hwnd, win32con.SW_SHOW)
        user32.SetForegroundWindow(hwnd)
        user32.BringWindowToTop(hwnd)
        user32.SetFocus(hwnd)
    finally:
        if attached:
            user32.AttachThreadInput(cur_thread, fg_thread, False)

    return win32gui.GetForegroundWindow() == hwnd
    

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
    cl, ct, cr, cb = win32gui.GetClientRect(win_handel)
    width = cr - cl
    height = cb - ct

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
    
    
def add_grid(img: Image.Image) -> Image.Image:
    cols, rows = cfg['coor']['screen']
    #img = img.convert("RGB")
    draw = ImageDraw.Draw(img)
    w, h = img.size
    cell_w = w / cols
    cell_h = h / rows
    cl = (255, 255, 255)
    # 画竖线
    for c in range(1, cols):
        x = int(c * cell_w)
        draw.line([(x, 0), (x, h)], fill=cl, width=1)
    # 画横线
    for r in range(1, rows):
        y = int(r * cell_h)
        draw.line([(0, y), (w, y)], fill=cl, width=1)
    return img


# x/y 从 1 开始
def draw_target(img, x, y):
    width, height = cfg['coor']['screen']
    w, h = img.size
    cell_w = w / width
    cell_h = h / height
    x1 = int((x-1) * cell_w)
    y1 = int((y-1) * cell_h)
    x2 = int(x * cell_w)
    y2 = int(y * cell_h)
    draw = ImageDraw.Draw(img)
    b = 8
    c = (255, 0, 0)
    draw.rectangle([x1, y1, x2, y2], outline=c, width=5)
    draw.rectangle([x1+b, y1+b, x2-b, y2-b], outline=c, width=3)
    return img


def draw_block(img, x, y):
    width, height = cfg['coor']['screen']
    w, h = img.size
    cell_w = w / width
    cell_h = h / height
    x1 = int((x-1) * cell_w)
    y1 = int((y-1) * cell_h)
    x2 = int(x * cell_w)
    y2 = int(y * cell_h)
    draw = ImageDraw.Draw(img)
    b = 8
    c = (255,255,0)
    draw.rectangle([x1, y1, x2, y2], outline=c, width=3)
    draw.line([(x1+b, y1+b), (x2-b, y2-b)], fill=c, width=2)
    draw.line([(x2-b, y1+b), (x1+b, y2-b)], fill=c, width=2)
    return img


def draw_coordinate(img):
    width, height = cfg['coor']['screen']
    draw = ImageDraw.Draw(img)
    img_w, img_h = img.size
    cell_w = img_w / width
    cell_h = img_h / height
    font_size = 10

    font = ImageFont.truetype("truetype/dejavu/DejaVuSansMono.ttf", font_size)

    for row in range(height):
        for col in range(width):
            label = f"{col+1},{row+1}"
            # 格子中心
            cx = col * cell_w + cell_w / 2
            cy = row * cell_h + cell_h / 2 + 4
            bbox = draw.textbbox((0, 0), label, font=font)
            text_w = bbox[2] - bbox[0]
            text_h = bbox[3] - bbox[1]
            draw.text(
                (cx - text_w / 2, cy - text_h / 2),
                label,
                fill=(255, 255, 255),
                font=font
            )
    return img
    
    
def split_blocks(img):
    cols, rows = cfg['coor']['screen']
    w, h = img.size
    cell_w = w // cols
    cell_h = h // rows

    blocks = []
    for r in range(rows):
        for c in range(cols):
            box = (
                c * cell_w,
                r * cell_h,
                (c + 1) * cell_w,
                (r + 1) * cell_h
            )
            blocks.append(img.crop(box))
    return blocks


def compress_img(img: Image.Image) -> Image.Image:
    """
    压缩图像：转换为4bit调色板色彩（最多16色），有损压缩，减小体积以加速AI解析。
    :param img: PIL Image (RGB)
    :return: 压缩后的 PIL Image (P模式，调色板)
    """
    # 缩放到较小分辨率（NES原生256x240，保持宽高比）
    # max_size = (256, 240)
    #img = img.copy()
    #img.thumbnail(max_size, Image.LANCZOS)

    # 量化为16色（4bit调色板）
    img_p = img.quantize(colors=16, method=Image.Quantize.MEDIANCUT)
    # img_p.save("test.png")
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


def blackening(img, coords):
    mx, my = cfg['coor']['player']
    GRID_W, GRID_H = cfg['coor']['screen']
    cell_w = img.width // GRID_W
    cell_h = img.height // GRID_H
    if not coords:
        return img
    # 找出索引的边界框，外扩1格
    xs = [x for x, y, _ in coords] + [mx]
    ys = [y for x, y, _ in coords] + [my]
    x_min = max(1,       min(xs) - 1)
    x_max = min(16,      max(xs) + 1)
    y_min = max(1,       min(ys) - 1)
    y_max = min(15,      max(ys) + 1)

    # 转像素（1-based → 0-based）
    px_x_min = (x_min - 1) * cell_w
    px_x_max = x_max * cell_w
    px_y_min = (y_min - 1) * cell_h
    px_y_max = y_max * cell_h
    # 保留区域裁剪，其余涂黑
    result = Image.new("RGB", img.size, (0, 0, 0))
    region = img.crop((px_x_min, px_y_min, px_x_max, px_y_max))
    result.paste(region, (px_x_min, px_y_min))
    return result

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

def check_tools(tool_calls, win_handel: int, vm_funcs_ext={}):
    report = []
    vm = {
        'walk': vm_walk,
        'push': vm_push,
    } | vm_funcs_ext

    for tc in tool_calls:
        fn = tc['function']['name']
        try:
            params = json.loads(tc['function']['arguments'])
            report.append(f"调用工具成功 {fn}")
        except json.JSONDecodeError:
            report.append(f"[警告] 无法解析工具参数: {fn}({tc['function']['arguments']}")
            continue
        try:
            func = vm.get(fn, None)
            if func:
                func(**params)
            else:
                report.append(f"[不存在的工具 {fn}]")
        except Exception as e:
            report.append(f"调用工具异常 {fn}(..): {e}")
    return report


def ctrl_c(func):
  try:
    func()
  except KeyboardInterrupt:
    try:
        print("\n[退出] 用户中断")
        # 释放所有可能按住的键
        # for key_name, kc in NES_KEY_MAP.items():
        #     send_button(0, key_name, 0)
        #     _stop_auto_repeat(key_name)
        print("[退出] 完成")
    except Exception:
        pass
    
    
def dict_to_ns(d: dict) -> SimpleNamespace:
    """递归将 dict 转为支持点访问的对象"""
    ns = SimpleNamespace()
    for k, v in d.items():
        setattr(ns, k, dict_to_ns(v) if isinstance(v, dict) else v)
    return ns


def chat(messages):
    response = client.chat.completions.create(
        model=cfg.get("model", "gpt-4o"),
        messages=messages
    )
    return response.choices[0].message.content
    
    
def chat_with_stream(
    messages: list[dict],
    hasTool=True,
) -> tuple[bool, str, str, list]:
    """
    流式调用 OpenAI 兼容 API，实时回显思考和应答，完成后清除回显。
    Args:
        messages: 消息数组，格式同 OpenAI messages
    Returns:
        (success, reasoning_content, response_content, tool_calls)
    """
    reasoning_buf: list[str] = []
    response_buf:  list[str] = []
    tool_calls_buf: dict[int, dict] = {}   # index → partial tool_call
    console = Console()
    reas_i = -150

    def build_display() -> Text:
        nonlocal reas_i
        t = Text()
        if reasoning_buf:
            t.append(f"💭 思考中… {len(reasoning_buf)}\n", style="bold yellow")
            t.append("".join(reasoning_buf[reas_i:]), style="dim yellow")
            t.append("\n")
        if response_buf:
            t.append(f"🤖 回答 {len(response_buf)}\n", style="bold cyan")
            t.append("".join(response_buf[:]), style="cyan") #[-200:]
            if reas_i < -10:
                reas_i = reas_i + 2
        return t

    try:
        stream = client.chat.completions.create(
            model=cfg.get("model", "gpt-4o"),
            messages=messages,
            stream=True,
            tools=TOOLS if hasTool else None,
            tool_choice="auto",
        )
        serr = Console(file=sys.stderr)
        with Live(
            build_display(),
            console=serr,
            refresh_per_second=5,
            #transient=True, 结束时清除
        ) as live:
            for chunk in stream:
                delta = chunk.choices[0].delta if chunk.choices else None
                if delta is None:
                    continue

                # reasoning_content —— DeepSeek-R1 / o1 系列思考块
                rc = getattr(delta, "reasoning_content", None)
                if rc:
                    reasoning_buf.append(rc)

                # content —— 正式回答
                if delta.content:
                    response_buf.append(delta.content)

                # tool_calls —— 流式拼接工具调用
                if delta.tool_calls:
                    for tc in delta.tool_calls:
                        idx = tc.index
                        if idx not in tool_calls_buf:
                            tool_calls_buf[idx] = {
                                "id":       tc.id or "",
                                "type":     tc.type or "function",
                                "function": {"name": "", "arguments": ""},
                            }
                        entry = tool_calls_buf[idx]
                        if tc.id:
                            entry["id"] = tc.id
                        if tc.type:
                            entry["type"] = tc.type
                        if tc.function:
                            if tc.function.name:
                                entry["function"]["name"] += tc.function.name
                            if tc.function.arguments:
                                entry["function"]["arguments"] += tc.function.arguments
                                
                if delta.function_call:
                    print("检测到无效function_call调用", delta.function_call)

                live.update(build_display())

        rea = "".join(reasoning_buf)
        res = "".join(response_buf)
        # 按 index 顺序整理，返回 list[dict]
        tool_calls = [tool_calls_buf[i] for i in sorted(tool_calls_buf)]
        return True, rea, res, tool_calls

    except Exception as exc:
        console.print(f"[red]请求失败：{exc}[/red]")
        return False, "", "", []
        
        
def no_latex_tool_call(text: str):
    """
    如果检测到类似 $\text{xxx} = ...$ 的格式，直接抛错
    """
    pattern = r'\$\$?\\text\{[^}]*\}\s*=.*?\$\$?'
    if re.search(pattern, text):
      return "检测到非法 LaTeX 工具调用格式, 转换为工具调用重试!"
    if re.search(r'push=.*', text):
      return "无效的函数/工具调用, 转换为工具调用重试!"
      

def _safe_builtins():
  return {k: __builtins__[k] if isinstance(__builtins__, dict) else getattr(__builtins__, k)
      for k in ["print","range","len","int","float","str","list","dict",
                "tuple","set","bool","enumerate","zip","map","filter",
                "sorted","sum","min","max","abs","round","isinstance","type"]}
                
                
def vm_walk(direction, steps):
  for i in range(0, steps):
    print(f"[执行移动] {direction}")
    _press_once(0, direction)
    time.sleep(0.3)
  
def vm_push(**kwargs):
  apply_push(0, kwargs)
  time.sleep(0.3)
  
                  
def run_python(txt, vm_funcs_ext={}):
    pattern = r"```python\s*\n(.*?)```"
    snippets = re.findall(pattern, txt, re.DOTALL)
    code = '\n'.join(snippets)
    vm_funcs = {
      'walk': vm_walk,
      'push': vm_push,
    } | vm_funcs_ext
    # 构建沙箱：只暴露白名单内置 + vm_funcs
    sandbox = {
        "__builtins__": _safe_builtins(),
    }
    if isinstance(vm_funcs, dict):
        sandbox.update(vm_funcs)
    else:
        for fn in vm_funcs:
            sandbox[fn.__name__] = fn
    buf = io.StringIO()
    results = ''
    try:
        with contextlib.redirect_stdout(buf):
            exec(compile(code, "<sandbox>", "exec"), sandbox)
        results = f"\n\tok, output:{buf.getvalue()}"
    except Exception as e:
        results = (f"\n\terror, {type(e).__name__}: {e};"
                   f"output:{buf.getvalue()}" )
    return results


def remove_coordinate(txt):
    pattern = r"\(\d+,\s*\d+\)"
    return re.sub(pattern, "", txt)


def get_section(md_text: str, name: str) -> str:
    """
    从 Markdown 文本中提取所有指定语言的代码块内容，合并为一个字符串返回。
    
    :param md_text: Markdown 文档的字符串内容
    :param name:    代码块语言标识，如 'json'、'cmd'、'python' 等（大小写不敏感）
    :return:        所有匹配代码块的内容，块之间用换行分隔
    """
    pattern = re.compile(
        r'```' + re.escape(name) + r'\s*\n(.*?)```',
        re.IGNORECASE | re.DOTALL
    )
    matches = pattern.findall(md_text)
    return '\n'.join(block.rstrip('\n') for block in matches)


def parse_target(txt: str) -> list[tuple[float, float, str]]:
    pattern = r'target\(\s*([+-]?\d*\.?\d+)\s*,\s*([+-]?\d*\.?\d+)\s*,\s*[\'"]([^\'"]+)[\'"]\s*\)'
    return [
        (int(x), int(y), name)
        for x, y, name in re.findall(pattern, txt)
    ]
    
    
def calculate_distance(x1, y1, x2, y2):
    """计算两点之间的欧式距离"""
    return math.sqrt((x2 - x1)**2 + (y2 - y1)**2)

