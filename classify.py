import numpy as np
import os
import yaml
import util
from PIL import Image
from pathlib import Path

templates = {
    #"player": img1,...
}
name_map = {}
name_map_change = -1
name_map_file = "./tile_name_map.yaml"
tiles_dir = "tiles"
width = 16
height = 15

def ___init():
    os.makedirs(tiles_dir, exist_ok=True)
    Path(name_map_file).touch()
    init_templates()


# 读取 tiles_dir 中的文件初始化 templates
def init_templates():
    global templates
    for fname in os.listdir(tiles_dir):
        if fname.lower().endswith('.bmp'):
            img = Image.open(os.path.join(tiles_dir, fname)).resize((16, 16))
            templates[fname] = img
  

def pixel_match(a, b):
    a = np.array(a)
    b = np.array(b)
    same = np.sum(a == b)
    total = a.size
    return same / total


def mapping_name(name):
    """
    返回 ./name_map.yaml 中 key:value 中的 value。
    如果 kv 不存在则返回 name 本身。
    当文件改变时从磁盘读取新内容，否则直接从 name_map 缓存中返回。
    """
    global name_map, name_map_change

    try:
        mtime = os.path.getmtime(name_map_file)
    except FileNotFoundError:
        mtime = -1

    if mtime != name_map_change:
        name_map_change = mtime
        try:
            with open(name_map_file, "r", encoding="utf-8") as f:
                name_map = yaml.safe_load(f) or {}
        except FileNotFoundError:
            name_map = {}

    return name_map.get(name, name)


def _update_name_map(k, v):
    try:
        with open(name_map_file, "r", encoding="utf-8") as f:
            current_map = yaml.safe_load(f) or {}
    except FileNotFoundError:
        current_map = {}
    current_map[k] = v
    with open(name_map_file, "w", encoding="utf-8") as f:
        yaml.dump(current_map, f, allow_unicode=True)
    

def classify(block):
    block = np.array(block.resize((16, 16)))
    best = None
    best_score = 0.6
    for name, temp in templates.items():
        temp = np.array(temp)
        score = pixel_match(block, temp)
        if score >= best_score:
            best_score = score
            best = name
    
    if best is not None:
        return best

    # 没有任何匹配：将块存入 tiles/ 目录
    existing = len(os.listdir("tiles"))
    filename = f"{existing:04d}.bmp"
    filepath = os.path.join("tiles", filename)

    # 将 numpy array 转回 PIL Image 再保存
    img_to_save = Image.fromarray(block)
    img_to_save.save(filepath)
    _update_name_map(filename, filename)
    templates[filename] = block
    return None


def report_block(blocks):
    """
    blocks 是一个按行优先顺序排列的列表，共 16列 × 15行 = 240 个块。
    索引 i 对应第 y 行第 x 列（均从 1 开始）。
    """
    buf = []
    block_inf = [None] * len(blocks)

    for i, b in enumerate(blocks):
        name = classify(b)
        bast = mapping_name(name)
        block_inf[i] = name
        if bast and bast != name:
            y = i // width + 1   # 行号（1-based）
            x = i % width + 1    # 列号（1-based）
            buf.append(f"({x},{y}):{bast}")
    return ",".join(buf), block_inf


def make_tile_setter(block_inf):
    def set_tile(x, y, txt):
        i = (y-1) * width + (x-1)
        name = block_inf[int(i)]
        old = mapping_name(name)
        print(f"\t标注 ({x},{y}){i}: {name} - {txt} / {old}")
        _update_name_map(name, txt)
    return set_tile


def make_tile_getter(block_inf):
    def get_tile(x, y):
        i = (y-1) * width + (x-1)
        fname = block_inf[int(i)]
        mname = mapping_name(fname)
        return fname, mname
    return get_tile


def get_tile_img(index):
    img = templates[index]
    if isinstance(img, np.ndarray):
        return Image.fromarray(img)
    return img


# 相对于主角位置做标注
def make_block_setter(raw_img):
    blocksimg = util.split_blocks(raw_img)
    _, block_inf = report_block(blocksimg)
    st = make_tile_setter(block_inf)
    def _set(x, y):
        i = (y-1) * width + (x-1)
        fname = block_inf[int(i)]
        name = mapping_name(fname)
        if "障碍" in name or "墙" in name:
            return
        st(x, y, '(障碍)')
        
    return {
        'block_up'      : lambda: _set(9, 7),
        'block_down'    : lambda: _set(9, 9),
        'block_left'    : lambda: _set(8, 8),
        'block_right'   : lambda: _set(10, 8),
        'block_inf'     : block_inf,
    }


def mark_block(img, block_inf):
    for i, fname in enumerate(block_inf):
        name = mapping_name(fname)
        if name and ("障碍" in name or "墙" in name):
            y = i // width + 1   # 行号（1-based）
            x = i % width + 1    # 列号（1-based）
            util.draw_block(img, x, y)
    return img


def compute_target_coor(block_inf):
    tar_coors = []
    ox = 0
    oy = 0
    def walk(direction, steps):
        nonlocal ox, oy
        util.vm_walk(direction, steps)
        
    def push(**kwargs):
        nonlocal ox, oy
        util.vm_push(**kwargs)

    def draw(img):
        nonlocal ox, oy, tar_coors
        for tx, ty in tar_coors:
            x = tx + ox
            y = ty + oy
            mark_block(img, block_inf)

    def add(x, y):
        nonlocal tar_coors
        tar_coors.push((x, y))

    return {
        'vm': {
            'walk': walk,
            'push': push,
        },
        'draw': draw,
        'add_target': add,
    }


___init()