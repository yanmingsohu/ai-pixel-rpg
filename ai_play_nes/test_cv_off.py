from . import util
from . import classify

from PIL import Image
import numpy as np
import cv2
import sys

# def load_gray_f32(path: str) -> np.ndarray:
#     return np.array(Image.open(path).convert("L")).astype(np.float32)

if len(sys.argv) != 3:
    print("用法: python script.py image1.png image2.png")
    sys.exit(1)

g1 = Image.open(sys.argv[1])
g2 = Image.open(sys.argv[2])

shift = classify.detect_offset_phase(g1, g2)

print(f"X偏移: {shift[0]:.2f} px")
print(f"Y偏移: {shift[1]:.2f} px")
# print(f"置信度: {response:.4f}")