import numpy as np
import os
import yaml
from . import util
from . import graph_tracking as gt
from PIL import Image
from pathlib import Path
from types import SimpleNamespace
import cv2
import math


# templates = {
#     #"player": img1,...
# }
# name_map = {} # 用 NoteDict 替代
# name_map_change = -1
# name_map_file = "./tile_name_map.yaml"
# tiles_dir = "tiles"
cfg = util.load_conf()
WIDTH, HEIGHT = cfg['coor']['screen']
# _templates_cache: np.ndarray | None = None  # (N, 256)


class Classify:
    
    def __init__(self, dirname, pic_agent, resize=(16,16)):
        self.dirname = Path(dirname)
        self._templates = {}
        self._resize = resize
        self._pic_agent = pic_agent
        self._templates_cache: np.ndarray | None = None  # (N, 256)
        self._init_templates()
        self._note = gt.NoteDict(dirname)
        
    def _init_templates(self):
        os.makedirs(self.dirname, exist_ok=True)
        for fname in os.listdir(self.dirname):
            if fname.lower().endswith('.bmp'):
                img = Image.open(self.dirname / fname).resize(self._resize)
                self._templates[fname] = np.array(img)

    def _rebuild_cache(self):
        self._templates_cache = np.stack([
            v.flatten() for v in self._templates.values()
        ])  # (N, 256)
        
    def _put_new(self, block, block_name=None):
        block = np.array(block.resize(self._resize))
        # 没有任何匹配：将块存入 tiles/ 目录
        existing = len(os.listdir(self.dirname))
        filename = f"{existing:04d}.bmp"
        filepath = self.dirname / filename

        # 将 numpy array 转回 PIL Image 再保存
        img_to_save = Image.fromarray(block)
        img_to_save.save(filepath)
        if not block_name:
            block_name = filename
        self.update_name_map(filename, block_name)
        self._templates[filename] = block
        self._templates_cache = None
        return filename
    
    def get_tpl_image(self, index):
        return self._templates[index]
    
    def get_index(self, block):
        block = np.array(block.resize(self._resize))
        flat = block.flatten()
        if len(self._templates) > 0:
            if self._templates_cache is None:
                self._rebuild_cache()
        scores = (self._templates_cache == flat).mean(axis=1)  # (N,)
        best_idx = np.argmax(scores)
        best_score = scores[best_idx]
        if best_score >= 0.6:
            return list(self._templates.keys())[best_idx]
        return None
    
    # 在当前屏幕上汇报所有块的名字
    # 如果块没有在数据库中, 则用ai来进行判别
    def report_blocks(self, blocks):
        """
        blocks 是一个按行优先顺序排列的列表，共 16列 × 15行 = 240 个块。
        索引 i 对应第 y 行第 x 列（均从 1 开始）。
        """
        buf = []
        block_inf = [None] * len(blocks)
        for i, b in enumerate(blocks):
            y = i // WIDTH + 1   # 行号（1-based）
            x = i % WIDTH + 1    # 列号（1-based）
            name = self.get_index(b)
            if not name:  
                s = make_scene(blocks, x, y)
                best = self._pic_agent(b, s)
                name = self._put_new(b, best)
            else:
                best = self.mapping_name(name)
                block_inf[i] = name
            if best and best != name:
                buf.append(f"({x},{y}):{best}")
        return ",".join(buf), block_inf
    
    def mapping_name(self, index):
        t = self._note.getTitle(index)
        return t if t else index
    
    def update_name_map(self, index, name):
        self._note.setTitle(index, name)
        
    def mark_block(self, img, block_inf):
        '''在img上标注所有障碍物'''
        for i, fname in enumerate(block_inf):
            name = self.mapping_name(fname)
            if name and ("障碍" in name or "墙" in name):
                y = i // WIDTH + 1   # 行号（1-based）
                x = i % WIDTH + 1    # 列号（1-based）
                util.draw_block(img, x, y)
        return img
        

# def ___init():
#     os.makedirs(tiles_dir, exist_ok=True)
#     Path(name_map_file).touch()
#     init_templates()


# # 读取 tiles_dir 中的文件初始化 templates
# def init_templates():
#     global templates
#     for fname in os.listdir(tiles_dir):
#         if fname.lower().endswith('.bmp'):
#             img = Image.open(os.path.join(tiles_dir, fname)).resize((16, 16))
#             templates[fname] = np.array(img)


# def mapping_name(name):
#     """
#     返回 ./name_map.yaml 中 key:value 中的 value。
#     如果 kv 不存在则返回 name 本身。
#     当文件改变时从磁盘读取新内容，否则直接从 name_map 缓存中返回。
#     """
#     global name_map, name_map_change

#     try:
#         mtime = os.path.getmtime(name_map_file)
#     except FileNotFoundError:
#         mtime = -1

#     if mtime != name_map_change:
#         name_map_change = mtime
#         try:
#             with open(name_map_file, "r", encoding="utf-8") as f:
#                 name_map = yaml.safe_load(f) or {}
#         except FileNotFoundError:
#             name_map = {}

#     return name_map.get(name, name)


# def _update_name_map(k, v):
#     try:
#         with open(name_map_file, "r", encoding="utf-8") as f:
#             current_map = yaml.safe_load(f) or {}
#     except FileNotFoundError:
#         current_map = {}
#     current_map[k] = v
#     with open(name_map_file, "w", encoding="utf-8") as f:
#         yaml.dump(current_map, f, allow_unicode=True)
    

# 用整块比较代替
def pixel_match(a, b):
    a = np.array(a)
    b = np.array(b)
    same = np.sum(a == b)
    total = a.size
    return same / total


# def _rebuild_cache():
#     global _templates_cache
#     _templates_cache = np.stack([
#         v.flatten() for v in templates.values()
#     ])  # (N, 256)
    
    
# def reg_new_tile(block, tilename=None):
#     global _templates_cache
#     block = np.array(block.resize((16, 16)))
#     # 没有任何匹配：将块存入 tiles/ 目录
#     existing = len(os.listdir("tiles"))
#     filename = f"{existing:04d}.bmp"
#     filepath = os.path.join("tiles", filename)

#     # 将 numpy array 转回 PIL Image 再保存
#     img_to_save = Image.fromarray(block)
#     img_to_save.save(filepath)
#     if not tilename:
#         tilename = filename
#     _update_name_map(filename, tilename)
#     templates[filename] = block
#     _templates_cache = None
#     return filename


# def classify(block):
#     global _templates_cache
#     block = np.array(block.resize((16, 16)))
#     flat = block.flatten()
#     if len(templates) > 0:
#       if _templates_cache is None:
#           _rebuild_cache()
#       scores = (_templates_cache == flat).mean(axis=1)  # (N,)
#       best_idx = np.argmax(scores)
#       best_score = scores[best_idx]
#       if best_score >= 0.6:
#           return list(templates.keys())[best_idx]
#     return None


def make_scene(blocks, x, y):
    '''从场景中的 x,y 格坐标构造 3x3 格图像并返回'''
    block_w, block_h = blocks[0].size  # PIL Image: size = (w, h)
    canvas = Image.new("RGB", (block_w * 3, block_h * 3), (0, 0, 0))
    for dy in range(-1, 2):
        for dx in range(-1, 2):
            src_x = x + dx  # 1-based
            src_y = y + dy  # 1-based
            if src_x < 1 or src_x > WIDTH or src_y < 1 or src_y > HEIGHT:
                continue
            i = (src_y - 1) * WIDTH + (src_x - 1)
            block = blocks[i]
            paste_x = (dx + 1) * block_w
            paste_y = (dy + 1) * block_h
            canvas.paste(block, (paste_x, paste_y))
    return canvas


# pic_agent 可以是空函数
# def report_block(blocks, pic_agent):
#     """
#     blocks 是一个按行优先顺序排列的列表，共 16列 × 15行 = 240 个块。
#     索引 i 对应第 y 行第 x 列（均从 1 开始）。
#     """
#     buf = []
#     block_inf = [None] * len(blocks)
#     for i, b in enumerate(blocks):
#         y = i // WIDTH + 1   # 行号（1-based）
#         x = i % WIDTH + 1    # 列号（1-based）
#         name = classify(b)
#         if not name:  
#           s = make_scene(blocks, x, y)
#           best = pic_agent(b, s)
#           name = reg_new_tile(b, best)
#         else:
#           best = mapping_name(name)
#         block_inf[i] = name
#         if best and best != name:
#             buf.append(f"({x},{y}):{best}")
#     return ",".join(buf), block_inf


class TileOp:
    def __init__(self, block_inf, clf):
        self.block_inf = block_inf
        self.clf = clf
        
    def index(self, x, y):
        return int( (y-1) * WIDTH + (x-1) )
        
    def replace(self, x, y, txt):
        name = self.block_inf[self.index(x, y)]
        old = self.clf.mapping_name(name)
        # print(f"\t设置标注 ({x},{y}){i}: {name} - {txt} / {old}")
        self.clf.update_name_map(name, txt)
          
    def add(self, x, y, txt):
        name = self.block_inf[self.index(x, y)]
        old = self.clf.mapping_name(name)
        # print(f"\t添加标注 ({x},{y}){i}: {name} - {txt} / {old}")
        if old != name:
          self.clf.update_name_map(name, txt+' '+old)
        else:
          self.clf.update_name_map(name, txt)
          
    def erase(self, x, y, txt):
        name = self.block_inf[self.index(x, y)]
        old = self.clf.mapping_name(name)
        era = old.replace(txt, "")
        # print(f"\t擦除标注 ({x},{y}){i}: {name} - {era} / {old}")
        self.clf.update_name_map(name, era)
          
    def getName(self, x, y):
        fname = self.block_inf[self.index(x, y)]
        mname = self.clf.mapping_name(fname)
        return fname, mname
    
    def getImg(self, x, y):
        fname = self.block_inf[self.index(x, y)]
        img = self.clf.get_tpl_image(fname)
        if isinstance(img, np.ndarray):
            return Image.fromarray(img)
        return img
    
    def getCoor(self, i):
        y = i // WIDTH + 1   # 行号（1-based）
        x = i % WIDTH + 1    # 列号（1-based）
        return x, y
    
    def isBlock(self, x, y):
        _, name = self.getName(x, y)
        return '(障碍)' in name
        
        
def make_block_setter(raw_img):
    '''返回的对象方法,相对于主角位置做标注'''
    blocksimg = util.split_blocks(raw_img)
    _, block_inf = report_block(blocksimg, doNothingReturnNone)
    op = TileOp(block_inf)
    cannot_block = ("障碍", "墙", "地板")
    block_name = '(障碍)'
    def _set(x, y, setblock):
        _, name = op.getName(x, y)
        if setblock:
            if any(k in name for k in cannot_block):
                return
            op.add(x, y, block_name)
        else:
            op.erase(x, y, block_name)
        
    return {
        'mark_up'      : lambda B: _set(9, 7, B),
        'mark_down'    : lambda B: _set(9, 9, B),
        'mark_left'    : lambda B: _set(8, 8, B),
        'mark_right'   : lambda B: _set(10, 8, B),
        'block_inf'    : block_inf,
    }


def round_away(x):
    return math.ceil(abs(x)) * (1 if x >= 0 else -1)


def detect_offset_phase(img1, img2):
    """相位相关法，返回浮点偏移（亚像素）"""
    gray1 = np.array(img1.convert("L")).astype(np.float32)
    gray2 = np.array(img2.convert("L")).astype(np.float32)

    # hanningWindow 减少边缘伪影
    shift, response = cv2.phaseCorrelate(gray1, gray2)
    # shift = (dx, dy)，response 是置信度（越接近1越好）
    return response, round_away(shift[0]), round_away(shift[1])

        
def move_draw_target(oldimg, newimg, drawer, targetArr):
    """在 drawer 上绘制所有目标"""
    msg = ''
    if oldimg.size != oldimg.size:
      raise Exception("图像尺寸不一致")
    response, x, y = detect_offset_phase(oldimg, newimg)
    if response < 0.1:
        return "画面剧烈变化,进入了新场景"
    if x==0 and y == 0:
        msg = "画面没有变化,"
    
    w, h = oldimg.size
    x = int(x / (w // WIDTH))
    y = int(y / (h // HEIGHT))
    for i, (tx, ty, name) in enumerate(targetArr):
      nx, ny, name = targetArr[i] = (tx + x, ty + y, name)
      # print(name, nx, ny, '/', tx, ty, '/', x, y)
      if nx < 1 or nx > WIDTH or ny < 1 or ny > HEIGHT:
          msg += f'有一个目标({name})移出画面外,'
      else:
          util.draw_target(drawer, int(nx), int(ny))
    return msg


#########

def doNothingReturnNone(*args, **kwargs):
    pass