import numpy as np
import os
import yaml
from PIL import Image
from pathlib import Path

templates = {
    #"player": img1,...
}
name_map = {}
name_map_change = -1
name_map_file = "./tile_name_map.yaml"
tiles_dir = "tiles"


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

    try:
        with open(name_map_file, "r", encoding="utf-8") as f:
            current_map = yaml.safe_load(f) or {}
    except FileNotFoundError:
        current_map = {}

    current_map[filename] = filename
    with open(name_map_file, "w", encoding="utf-8") as f:
        yaml.dump(current_map, f, allow_unicode=True)
    templates[filename] = block
    return None


def report_block(blocks):
    """
    blocks 是一个按行优先顺序排列的列表，共 16列 × 15行 = 240 个块。
    索引 i 对应第 r 行第 c 列（均从 1 开始）。
    """
    COLS = 16
    ROWS = 15
    buf = []

    print('图像块信息:')
    for i, b in enumerate(blocks):
        name = classify(b)
        bast = mapping_name(name)
        if bast and bast != name:
            r = i // COLS + 1   # 行号（1-based）
            c = i % COLS + 1    # 列号（1-based）
            buf.append(f"({c},{r}):{bast}")
            print('\t', f"({c},{r}):{bast}", end='')
    print()
    return ",".join(buf)
    
    

os.makedirs(tiles_dir, exist_ok=True)
Path(name_map_file).touch()
init_templates()