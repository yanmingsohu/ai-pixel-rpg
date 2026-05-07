from . import util
from . import pixel

hwnd = util.get_win_handel('FCEUX')
raw_img = util.shot_screen(hwnd)
blocksimg = pixel.split_blocks(raw_img)
compressed = pixel.compress_img(pixel.add_grid(raw_img))
compressed.save('test-screen.png')