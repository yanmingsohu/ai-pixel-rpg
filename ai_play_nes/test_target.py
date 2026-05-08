from . import util
from . import classify
from . import pixel

cfg = util.load_conf()
window_title = cfg.get('window_title')

hwnd = util.get_win_handel(window_title)
raw_img = util.shot_screen(hwnd)
raw_img.save('target0.png')

compressed = pixel.compress_img(pixel.add_grid(raw_img))
timg = pixel.draw_target(compressed, 9, 8)
timg.save("target1.png")

def nullfunc(a,b):
  pass

blocks = pixel.split_blocks(raw_img)
tiles = classify.Classify('d.tiles', nullfunc, (16, 16))
_, block_inf, _ = tiles.report_blocks(blocks)
tiles.mark_block(raw_img, block_inf)
timg.save("target2.png")

cimg = pixel.draw_coordinate(raw_img.copy())
cimg.save("target3.png")
