from . import graph_tracking as gt
from . import util
from . import gui
import numpy as np
import time

cfg = util.load_conf()
window_title = cfg.get('window_title')
hwnd = util.get_win_handel(window_title)
retw = util.get_win_handel('Command')

'''
[执行移动] left
 - _contains -> _best_offset(1130496,737280): 272.853 ms
 - _expand -> _best_offset(1130496,737280): 283.262 ms
ask_expand: 567.186 ms
id: (14, '')
'''
# gconfig = gt.Config(dir='test_gk')
'''
> w
[执行移动] up
 - _contains -> _best_offset(11118,9792): 7.597 ms
 - _expand -> _best_offset(11118,9792): 8.594 ms
ask_expand: 19.138 ms
'''
gconfig = gt.Config(dir='d.test_gk', gray=True, scale=0.2)

dyn = gt.DynGraphTracking(gconfig)
last_img = None


def move(d):
  if d:
    util.force_foreground(hwnd)
    util.vm_walk(d, 1)
  raw_img = util.shot_screen(hwnd)
  gui.showPic(raw_img)
  with util.timer("ask_expand"):
    # 必须每次移动1步后调用
    iid = dyn.ask_expand(raw_img)
  dyn.save_change()
  print(f"id: {iid}")
  util.force_foreground(retw)
  
  
def test_off():
  global last_img
  raw_img = util.shot_screen(hwnd)
  gui.showPic(raw_img)
  if last_img:
    with util.timer("_best_offset"):
      r = gt._best_offset(np.array(last_img), np.array(raw_img))
    print(r)
  last_img = raw_img
  
  
while True:
    key = input("> ").strip().lower()
    if not key:
      move('')
    match key:
        case 'o':
            test_off()
        case "w":
            move("up")
        case "s":
            move("down")
        case "a":
            move("left")
        case "d":
            move("right")
        case 'n':
            move('')
        case 'q':
            break