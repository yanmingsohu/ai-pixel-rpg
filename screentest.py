import util

hwnd = util.get_win_handel('FCEUX')
raw_img = util.shot_screen(hwnd)
blocksimg = util.split_blocks(raw_img)
compressed = util.compress_img(util.add_grid(raw_img))