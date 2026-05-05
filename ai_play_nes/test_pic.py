from . import agent
from . import util
from . import classify

from PIL import Image
import numpy as np
import cv2
import sys

g1 = Image.open(sys.argv[1])
r = agent.pic_agent(g1)
print(":::", r)