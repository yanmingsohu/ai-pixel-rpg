"""
图形追踪模块
包含 NoteDict, Config, GraphHelper, FixedGraphTracking, DynGraphTracking
"""

from __future__ import annotations

import uuid
from collections import OrderedDict
from dataclasses import dataclass
from difflib import SequenceMatcher
from pathlib import Path
from typing import Optional

import numpy as np
import yaml
from PIL import Image
from . import util
from scipy.signal import fftconvolve


# ──────────────────────────────────────────────
# 工具函数
# ──────────────────────────────────────────────

def text_similarity(a: str, b: str) -> float:
    """字符串相似度 0~1"""
    return SequenceMatcher(None, a, b).ratio()


def text_merge(a, b, similer=0.5):
    if text_similarity(a, b) < similer:
        return a + b
    return a


def _align_channels(a: np.ndarray, b: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """统一两个数组的通道数（灰度↔RGB）。"""
    if a.ndim == b.ndim:
        return a, b
    if a.ndim == 2:
        a = np.stack([a] * 3, axis=-1)
    if b.ndim == 2:
        b = np.stack([b] * 3, axis=-1)
    return a, b


def _make_canvas(h: int, w: int, ref: np.ndarray) -> np.ndarray:
    """创建与 ref 通道数一致的零画布。"""
    if ref.ndim == 2:
        return np.zeros((h, w), dtype=ref.dtype)
    return np.zeros((h, w, ref.shape[2]), dtype=ref.dtype)


# ──────────────────────────────────────────────
# NoteDict
# ──────────────────────────────────────────────

class NoteDict:
    """
    映射型笔记数据库。
    每个 id 对应一个独立的 <dir>/<id>.yaml 文件，结构：
        notes: [...]
        title: ""
        data: Any
    全量内存缓存，修改后立即写入对应文件。
    """

    def __init__(self, dir: str | Path):
        self._dir = Path(dir)
        self._dir.mkdir(parents=True, exist_ok=True)
        # 内存缓存：id → {"notes": [...], "title": str}
        self._data: dict[str, dict] = {}
        self._load_all()

    # ── 内部 ──────────────────────────────────

    def _yaml_path(self, id: str) -> Path:
        return self._dir / f"{id}.yaml"

    def _load_all(self):
        """启动时全量加载目录下所有 id.yaml 文件。"""
        for p in self._dir.glob("*.yaml"):
            id_ = p.stem
            try:
                text = p.read_text(encoding="utf-8")
                raw = yaml.safe_load(text) if text.strip() else {}
                if not isinstance(raw, dict):
                    raw = {}
                raw.setdefault("notes", [])
                raw.setdefault("title", "")
                raw.setdefault("data", {})
                self._data[id_] = raw
            except Exception:
                pass

    def _flush(self, id: str):
        """将单条记录写入对应 yaml 文件。"""
        p = self._yaml_path(id)
        p.write_text(
            yaml.dump(self._data[id], allow_unicode=True, default_flow_style=False),
            encoding="utf-8",
        )

    def _ensure(self, id: str):
        if id not in self._data:
            self._data[id] = {"notes": [], "title": ""}
            # touch 语义：文件不存在时写入空结构
            if not self._yaml_path(id).exists():
                self._flush(id)

    # ── 公共 API ──────────────────────────────

    def getNote(self, id: str) -> list[str]:
        """返回 id 对应的 notes 列表（不存在则返回空列表）。"""
        return list(self._data.get(id, {}).get("notes", []))

    def addNote(self, id: str, txt: str, similar: float = 0.0):
        """
        将 txt 压入 id 的 notes 列表。
        若列表中已有相似度 >= similar 的条目则跳过（similar=0 表示不去重）。
        修改后立即写入对应 yaml 文件。
        """
        self._ensure(id)
        notes: list[str] = self._data[id]["notes"]
        if similar > 0:
            for existing in notes:
                if text_similarity(existing, txt) >= similar:
                    return
        notes.append(txt)
        self._flush(id)

    def setTitle(self, id: str, name: str):
        """设置 id 的标题（唯一覆盖），立即写入文件。"""
        self._ensure(id)
        self._data[id]["title"] = name
        self._flush(id)

    def getTitle(self, id: str) -> str:
        """返回 id 对应的标题，不存在则返回空字符串。"""
        return self._data.get(id, {}).get("title", "")
    
    def setExtData(self, id: str, obj: dict):
        self._ensure(id)
        self._data[id]["data"] = obj
        self._flush(id)
        
    def getExtData(self, id: str):
        return self._data.get(id, {}).get("data", {})


# ──────────────────────────────────────────────
# Config
# ──────────────────────────────────────────────

@dataclass(frozen=True)
class Config:
    """不可变配置对象。"""
    scale: float = 1.0      # 0~1 图形缩放比例
    similar: float = 0.95   # 0~1 图形相似度阈值
    gray: bool = False       # 是否转为灰度
    dir: str = "./data"      # 保存目录
    fwidth: int = 64         # 固定图形宽度（FixedGraphTracking 用）
    fheight: int = 64        # 固定图形高度（FixedGraphTracking 用）


# ──────────────────────────────────────────────
# GraphHelper
# ──────────────────────────────────────────────

class GraphHelper:
    """
    图形辅助基类：id 管理、图形优化、图形读写。
    id 持久化在 <dir>/id.txt，每次变更立即写入。
    """

    _ID_FILE = "id.txt"

    def __init__(self, config: Config):
        self._config = config
        self._dir = Path(config.dir)
        self._dir.mkdir(parents=True, exist_ok=True)

        self._id_file = self._dir / self._ID_FILE
        self._ids = 1
        self._load_ids()

    # ── id 管理 ───────────────────────────────

    def _load_ids(self):
        if self._id_file.exists():
            text = self._id_file.read_text(encoding="utf-8").strip()
            self._ids = int(text)
        else:
            self._flush_ids()

    def _flush_ids(self):
        self._id_file.write_text(str(self._ids), encoding="utf-8")

    def nextid(self) -> str:
        """生成新 id，持久化到 id.txt 并返回。"""
        new_id = self._ids
        self._ids += 1
        self._flush_ids()
        return new_id

    # ── 图形处理 ──────────────────────────────

    def optimize(self, img: Image.Image) -> Image.Image:
        """
        对图像进行优化处理：
        1. 灰度转换（如果 Config.gray=True）
        2. 缩放（按 Config.scale）
        折中策略：scale < 1 时用 LANCZOS 保质量，gray 减少通道加快比对。
        """
        cfg = self._config

        if cfg.gray and img.mode != "L":
            img = img.convert("L")
        elif not cfg.gray and img.mode not in ("RGB", "RGBA"):
            img = img.convert("RGB")

        if cfg.scale != 1.0:
            w = max(1, int(img.width * cfg.scale))
            h = max(1, int(img.height * cfg.scale))
            img = img.resize((w, h), Image.LANCZOS)

        return img

    def saveImg(self, file: str | Path, img: Image.Image):
        """将图像保存为 BMP（加载速度快）。"""
        path = Path(file)
        path.parent.mkdir(parents=True, exist_ok=True)
        if img.mode == "RGBA":
            img = img.convert("RGB")
        img.save(str(path), format="BMP")

    def loadImg(self, file: str | Path) -> Image.Image:
        """从文件加载 BMP 图像。"""
        return Image.open(str(file))

    def imgPath(self, id: str) -> Path:
        return self._dir / f"{id}.bmp"


# ──────────────────────────────────────────────
# FixedGraphTracking
# ──────────────────────────────────────────────

class FixedGraphTracking(NoteDict, GraphHelper):
    """
    固定图形追踪。
    所有图形大小相同（Config.fwidth × Config.fheight），没有偏移。
    内存全量缓存（id → np.ndarray），用 numpy 向量化加速比对。
    所有修改立即写入文件。
    """

    def __init__(self, config: Config):
        NoteDict.__init__(self, config.dir)
        GraphHelper.__init__(self, config)
        self._cache: dict[str, np.ndarray] = {}
        self._load_cache()

    def _load_cache(self):
        for id_ in range(self._ids):
            p = self.imgPath(id_)
            if p.exists():
                try:
                    self._cache[id_] = np.array(self.loadImg(p))
                except Exception:
                    pass

    def ask(self, img: Image.Image) -> tuple[str, str]:
        """
        查询图形的 id。若不存在则保存并分配新 id。
        返回 (id, title)。
        """
        img = self.optimize(img)
        cfg = self._config
        img = img.resize((cfg.fwidth, cfg.fheight), Image.LANCZOS)
        arr = np.array(img)

        best_id, best_sim = self._find_similar(arr)
        if best_id is not None and best_sim >= cfg.similar:
            return best_id, self.getTitle(best_id)

        new_id = self.nextid()
        self.saveImg(self.imgPath(new_id), img)
        self._cache[new_id] = arr
        self._ensure(new_id)
        return new_id, self.getTitle(new_id)

    def _find_similar(self, arr: np.ndarray) -> tuple[Optional[str], float]:
        if not self._cache:
            return None, 0.0

        target_flat = arr.astype(np.float32).ravel()
        target_norm = np.linalg.norm(target_flat)
        best_id, best_sim = None, -1.0

        for id_, a in self._cache.items():
            if a.shape != arr.shape:
                continue
            flat = a.astype(np.float32).ravel()
            norm = np.linalg.norm(flat)
            if norm == 0 or target_norm == 0:
                sim = 1.0 if (norm == 0 and target_norm == 0) else 0.0
            else:
                sim = float(np.dot(flat, target_flat) / (norm * target_norm))
            if sim > best_sim:
                best_sim = sim
                best_id = id_

        return best_id, best_sim


# ──────────────────────────────────────────────
# DynGraphTracking
# ──────────────────────────────────────────────

class DynGraphTracking(NoteDict, GraphHelper):
    """
    动态扩展图形追踪。
    每个 id 对应一张不断扩展的 rawimg（最终将成为完整地图）。

    扩展方向：8 方向（上/下/左/右 + 左上/右上/左下/右下）。
    原理：允许 patch 左上角偏移量 (oy, ox) 覆盖全范围，
          滑动窗口找最优重叠位置后按实际偏移扩展画布。

    内存 LRU 缓存最近 10 张 rawimg。
    所有修改立即写入文件。
    """

    _CACHE_SIZE = 10

    def __init__(self, config: Config):
        NoteDict.__init__(self, config.dir)
        GraphHelper.__init__(self, config)
        self._cache: OrderedDict[str, np.ndarray] = OrderedDict()
        self._last_id: Optional[str] = None
        self._last_rawimg: Optional[np.ndarray] = None
        self._last_dirty: bool = False

    # ── 缓存管理 ──────────────────────────────

    def _cache_put(self, id_: str, arr: np.ndarray):
        if id_ in self._cache:
            self._cache.move_to_end(id_)
        self._cache[id_] = arr
        if len(self._cache) > self._CACHE_SIZE:
            self._cache.popitem(last=False)

    # ── 核心 API ──────────────────────────────

    # 必须每次移动1步后调用, 步数多识别失败
    def ask_expand(self, img: Image.Image) -> tuple[str, str]:
        """
        查询 img 所在 rawimg 的 id，并尝试向 8 个方向扩展 rawimg。
        返回 (id, title)。
        """
        img = self.optimize(img)
        arr = np.array(img)

        rawimg, found_id = self._findimg(arr)

        if found_id is None:
            # 全新图形
            new_id = self.nextid()
            self._ensure(new_id)
            rawimg = arr.copy()
            self._cache_put(new_id, rawimg)
            found_id = new_id
            self._last_dirty = True
        else:
            # 切换地图时落盘上一张
            if self._last_id is not None and self._last_id != found_id:
                self._persist_last()
            expanded = _expand(rawimg, arr)
            if expanded is not None:
                rawimg = expanded
                self._cache_put(found_id, rawimg)
                self._last_dirty = True

        self._last_id = found_id
        self._last_rawimg = rawimg
        return found_id, self.getTitle(found_id)

    def save_change(self):
        """手动触发最后操作的 rawimg 落盘。"""
        self._persist_last()

    # ── 查找 ──────────────────────────────────

    def _findimg(self, arr: np.ndarray) -> tuple[Optional[np.ndarray], Optional[str]]:
        """
        在缓存和磁盘中查找包含 arr 的 rawimg。
        找到多个匹配时抛出异常（数据冗余，不应发生）。
        """
        cfg = self._config
        # matches: list[tuple[np.ndarray, str]] = []

        for id_, raw in reversed(list(self._cache.items())):
            if _contains(raw, arr, cfg.similar):
                return (raw, id_)

        cached_ids = set(self._cache.keys())
        for id_ in range(self._ids):
            if id_ in cached_ids:
                continue
            p = self.imgPath(id_)
            if not p.exists():
                continue
            try:
                raw = np.array(self.loadImg(p))
                if _contains(raw, arr, cfg.similar):
                    self._cache_put(id_, raw)
                    return (raw, id_)
            except Exception:
                pass
        return (None, None)

    # ── 落盘 ──────────────────────────────────

    def _persist_last(self):
        if self._last_id is not None and self._last_rawimg is not None and self._last_dirty:
            p = self.imgPath(self._last_id)
            img = Image.fromarray(self._last_rawimg)
            self.saveImg(p, img)
            self._last_dirty = False

    def _ensure(self, id: str):
        NoteDict._ensure(self, id)


# ──────────────────────────────────────────────
# 模板匹配 / 扩展（模块级，供两个类共用）
# ──────────────────────────────────────────────
def _best_offset(rawimg: np.ndarray, patch: np.ndarray) -> tuple[int, int, float]:
    rh, rw = rawimg.shape[:2]
    ph, pw = patch.shape[:2]

    def _to_gray_f32(a: np.ndarray) -> np.ndarray:
        a = a.astype(np.float64)
        if a.ndim == 3:
            a = a.mean(axis=2)
        return a

    R = _to_gray_f32(rawimg)
    P = _to_gray_f32(patch)
    
    # 当 rawimg 和 patch 都是纯黑色（所有像素值为 0）时
    if R.var() < 1e-8:
        print(" - black raw")
        if P.var() < 1e-8:
          print("\t- black patch")
          return 0, 0, 1
        else:
          return 0, 0, 0

    # 1. FFT 互相关
    corr = fftconvolve(R, P[::-1, ::-1], mode="full")   # shape: (rh+ph-1, rw+pw-1)

    # 2. 准备坐标
    ci_arr = np.arange(rh + ph - 1)
    cj_arr = np.arange(rw + pw - 1)
    oy_arr = ci_arr - (ph - 1)
    ox_arr = cj_arr - (pw - 1)

    oh_arr = np.minimum(oy_arr + ph, rh) - np.maximum(oy_arr, 0)
    ow_arr = np.minimum(ox_arr + pw, rw) - np.maximum(ox_arr, 0)

    # 3. 积分图计算能量（加数值保护）
    def compute_energy_integral(img: np.ndarray, ry0, ry1, rx0, rx1):
        I = np.zeros((img.shape[0] + 1, img.shape[1] + 1), dtype=np.float64)
        I[1:, 1:] = np.cumsum(np.cumsum(img.astype(np.float64)**2, axis=0), axis=1)
        return (I[ry1, rx1] - I[ry0, rx1] - I[ry1, rx0] + I[ry0, rx0])

    ry0_arr = np.maximum(oy_arr, 0)
    ry1_arr = np.minimum(oy_arr + ph, rh)
    rx0_arr = np.maximum(ox_arr, 0)
    rx1_arr = np.minimum(ox_arr + pw, rw)

    raw_energy = compute_energy_integral(R, 
                                         ry0_arr[:, None], ry1_arr[:, None],
                                         rx0_arr[None, :], rx1_arr[None, :])

    py0_arr = ry0_arr - oy_arr
    py1_arr = ry1_arr - oy_arr
    px0_arr = rx0_arr - ox_arr
    px1_arr = rx1_arr - ox_arr

    patch_energy = compute_energy_integral(P,
                                           py0_arr[:, None], py1_arr[:, None],
                                           px0_arr[None, :], px1_arr[None, :])

    # 4. 归一化相似度 + 保护
    valid = (oh_arr[:, None] > 0) & (ow_arr[None, :] > 0)
    
    denom = np.sqrt(np.maximum(raw_energy * patch_energy, 0))
    denom = np.maximum(denom, 1e-12)          # 关键保护

    sim = np.full(corr.shape, -np.inf, dtype=np.float64)
    np.divide(corr, denom, out=sim, where=valid)   # 避免除零警告
    np.clip(sim, -1.0, 1.0, out=sim)

    # 5. 重叠面积加权（更温和）
    overlap_pixels = oh_arr[:, None] * ow_arr[None, :].astype(np.float64)
    overlap_ratio = overlap_pixels / max(ph * pw, 1)

    # 可以调低比例要求，或者用 sqrt(overlap_ratio) 做平滑惩罚
    score = sim * np.sqrt(overlap_ratio)          # sqrt 比直接乘更温和

    # 只在有效区域找最大值
    score[~valid] = -np.inf
    best_idx = np.argmax(score)
    best_ci, best_cj = np.unravel_index(best_idx, score.shape)

    best_oy = int(oy_arr[best_ci])
    best_ox = int(ox_arr[best_cj])
    best_sim = float(sim[best_ci, best_cj])
    # print(f"Best offset: ({best_oy}, {best_ox}), sim={best_sim:.4f}, overlap_ratio={overlap_ratio[best_ci, best_cj]:.3f}")
    return best_oy, best_ox, best_sim


def _contains(rawimg: np.ndarray, patch: np.ndarray, threshold: float) -> bool:
    """
    判断 patch 是否出现在 rawimg 中（任意位置，包括边界部分重叠）。
    """
    # with util.timer(f" - _contains -> _best_offset({rawimg.size},{patch.size})"):
    _, _, sim = _best_offset(rawimg, patch)
    return sim >= threshold


def _expand(rawimg: np.ndarray, patch: np.ndarray) -> Optional[np.ndarray]:
    """
    找到 patch 与 rawimg 重叠最优的偏移，计算扩展后的新 rawimg。
    支持 8 个方向（上/下/左/右及四对角）。

    若 patch 完全在 rawimg 内（无需扩展画布）则返回 None。

    扩展规则：
    - 计算新画布大小，将 rawimg 复制进去。
    - patch 中与 rawimg 不重叠的部分填入新画布（已有像素不覆盖）。
    """
    rawimg, patch = _align_channels(rawimg, patch)
    ph, pw = patch.shape[:2]
    rh, rw = rawimg.shape[:2]

    # with util.timer(f" - _expand -> _best_offset({rawimg.size},{patch.size})"):
    oy, ox, _ = _best_offset(rawimg, patch)

    # patch 完全在 rawimg 内 → 无需扩展
    if oy >= 0 and ox >= 0 and oy + ph <= rh and ox + pw <= rw:
        return None

    # 新画布边界
    top   = min(0, oy)
    left  = min(0, ox)
    bot   = max(rh, oy + ph)
    right = max(rw, ox + pw)

    new_h = bot - top
    new_w = right - left

    canvas = _make_canvas(new_h, new_w, rawimg)

    # 粘贴 rawimg
    ry0 = -top
    rx0 = -left
    canvas[ry0:ry0 + rh, rx0:rx0 + rw] = rawimg

    # 粘贴 patch（仅填充画布中为零的区域，保留已有像素）
    py0 = oy - top
    px0 = ox - left
    py1 = py0 + ph
    px1 = px0 + pw

    target = canvas[py0:py1, px0:px1]
    if target.ndim == 2:
        mask = target == 0
    else:
        mask = np.all(target == 0, axis=-1)  # (H, W) bool

    if target.ndim == 3:
        mask3 = mask[:, :, np.newaxis]        # broadcast to (H, W, C)
        target[:] = np.where(mask3, patch, target)
    else:
        target[:] = np.where(mask, patch, target)

    canvas[py0:py1, px0:px1] = target
    return canvas