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

blocksimg = pixel.split_blocks(raw_img)
_, block_inf = classify.report_block(blocksimg)
timg = classify.mark_block(timg, block_inf)
timg.save("target2.png")

cimg = pixel.draw_coordinate(raw_img.copy())
cimg.save("target3.png")
