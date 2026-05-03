import tkinter as tk
from PIL import Image, ImageTk
import threading
import json
import os
import re


class DesktopWindow:
		"""
		在桌面上创建一个 600x600 的窗口，事件循环自动在后台线程运行。
		- close()       关闭窗口
		- setpos(x, y)  设置窗口位置
		- draw(image)   在 (0,0) 处绘制 PIL.Image，覆盖已有图像但不清除窗口
		"""

		def __init__(self, title: str = "Window"):
				self._title = title
				self._ready = threading.Event()
				self._config_file = f"window[{self._sanitize(title)}].json"
				self._thread = threading.Thread(target=self._run, args=(title,), daemon=True)
				self._thread.start()
				# 等待 Tk 初始化完成后再返回
				self._ready.wait()

		def _sanitize(self, title: str) -> str:
				"""将标题中不合法的文件名字符替换掉"""
				return re.sub(r'[\\/*?:"<>|]', "_", title)

		def _load_pos(self):
				if os.path.exists(self._config_file):
						try:
								with open(self._config_file, "r") as f:
										data = json.load(f)
										return data.get("x", 100), data.get("y", 100)
						except (json.JSONDecodeError, KeyError):
								pass
				return 100, 100

		def _save_pos(self, x: int, y: int) -> None:
				with open(self._config_file, "w") as f:
						json.dump({"x": x, "y": y}, f)

		def _on_move(self, event=None) -> None:
				"""窗口移动时触发，保存当前位置"""
				try:
						x = self._root.winfo_x()
						y = self._root.winfo_y()
						# 过滤掉最小化时的异常坐标
						if x >= 0 and y >= 0:
								self._save_pos(x, y)
				except tk.TclError:
						pass

		def _run(self, title: str) -> None:
				self._root = tk.Tk()
				self._root.title(title)
				x, y = self._load_pos()
				self._root.geometry(f"600x600+{x}+{y}")
				self._root.resizable(False, False)

				self._canvas = tk.Canvas(
						self._root,
						width=600,
						height=600,
						highlightthickness=0,
						bd=0,
				)
				self._canvas.pack()

				self._photo: ImageTk.PhotoImage | None = None
				self._image_item: int | None = None
				self._bg: Image.Image | None = None

				self._root.protocol("WM_DELETE_WINDOW", self._root.withdraw)
				self._root.bind("<Configure>", self._on_move)
				self._root.configure(bg="black")
				self._canvas.configure(bg="black")

				# 通知主线程：Tk 已就绪
				self._ready.set()
				self._root.mainloop()

		# ------------------------------------------------------------------
		# 公开 API
		# ------------------------------------------------------------------

		def close(self) -> None:
				"""关闭并销毁窗口。"""
				try:
						self._root.after(0, self._root.destroy)
				except tk.TclError:
						pass

		def setpos(self, x: int, y: int) -> None:
				"""将窗口左上角移动到屏幕坐标 (x, y)。"""
				self._root.after(0, lambda: self._root.geometry(f"600x600+{x}+{y}"))

		def draw(self, image: Image.Image, x=0, y=0, scale=1) -> None:
				"""
				在画布 (0, 0) 处绘制 PIL.Image。
				覆盖已有图像，不清除画布上的其他内容。
				"""
				# PhotoImage 必须在 Tk 线程创建，用 after 调度
				self._root.after(0, self._draw_in_thread, image.copy(), x, y, scale)

		def _draw_in_thread(self, image: Image.Image, x, y, scale) -> None:
				if scale != 1:
					w, h = image.size
					image = image.resize((int(w * scale), int(h * scale)), Image.NEAREST)

				if self._bg is None:
						self._bg = Image.new("RGB", (600, 600), "black")
						self._photo = ImageTk.PhotoImage(self._bg)
						self._image_item = self._canvas.create_image(0, 0, anchor=tk.NW, image=self._photo)
				
				self._bg.paste(image, (x, y))  # 像素级合成到背景
				self._photo.paste(self._bg)    # 整体刷新到画布
    
    
_default_window = None

def showPic(image, x=0, y=0, s=1):
  global _default_window
  if not _default_window:
    _default_window = DesktopWindow('Image')
  _default_window.draw(image, x, y, s)
