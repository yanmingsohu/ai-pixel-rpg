from . import util
from . import classify

cfg = util.load_conf()
window_title = cfg.get('window_title')

hwnd = util.get_win_handel(window_title)
raw_img = util.shot_screen(hwnd)
raw_img.save('target0.png')

compressed = util.compress_img(util.add_grid(raw_img))
timg = util.draw_target(compressed, 9, 8)
timg.save("target1.png")

blocksimg = util.split_blocks(raw_img)
_, block_inf = classify.report_block(blocksimg)
timg = classify.mark_block(timg, block_inf)
timg.save("target2.png")

cimg = util.draw_coordinate(raw_img.copy())
cimg.save("target3.png")
