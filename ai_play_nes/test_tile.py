import sys
from PIL import Image
from .classify import pixel_match

if len(sys.argv) != 3:
    print("用法: python test_tile.py <图像1> <图像2>")
    sys.exit(1)

img_a = Image.open(sys.argv[1])
img_b = Image.open(sys.argv[2])

score = pixel_match(img_a, img_b)
print(f"相似度: {score:.4f} ({score*100:.2f}%)")