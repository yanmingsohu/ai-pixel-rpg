from .astart import AStarPathfinder
from . import util, classify, gui, talk, server

cfg = util.load_conf()
hwnd = util.get_win_handel(cfg['window_title'])
raw_img = util.shot_screen(hwnd)
target = (15, 2, '')

def shot_show():
    img = util.shot_screen(hwnd)
    classify.move_draw_target(raw_img, img, img, [target])
    gui.showPic(img)
    util.force_foreground(hwnd)
    return img
  
def null_func():
  pass
  
_, block_inf = classify.report_block(pixel.split_blocks(raw_img), null_func)

astar = AStarPathfinder(*cfg['coor']['screen'], raw_img)
astar.set_player(*cfg['coor']['player'])
astar.set_target(*target)
astar.add_blocks(block_inf)
ok = astar.go(util.vm_walk, shot_show)
log = astar.get_log()
print(ok, log)