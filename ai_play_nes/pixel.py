import numpy as np
import base64
import io
from PIL import Image, ImageDraw, ImageFont
from . import util

cfg = util.load_conf()


def pixel_match(a, b):
    '''像素级比较'''
    a = np.array(a)
    b = np.array(b)
    same = np.sum(a == b)
    total = a.size
    return same / total
  
  
def add_grid(img: Image.Image) -> Image.Image:
    '''绘制网格'''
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


def draw_target(img, x, y):
    '''绘制一个目标'''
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
    '''绘制一个障碍'''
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
    '''绘制网格上的坐标'''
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
    '''把图像拆分成网格数组'''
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


# 避免使用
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
    '''coords坐标区域外(外扩1格)的部分涂黑'''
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