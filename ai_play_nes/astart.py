#这是真实函数
from .classify import detect_offset_phase

# A start 算法, python伪代码:
class Astart:
  #w,h格棋盘, 所有x,y都是以左上角(1,1)右下角(w,h)
  def __init(w[WIDTH], h[HEIGHT], last_img)
  #设置玩家
  def setPlayer(x, y)
  #设置障碍
  def addBlock(x, y)
  #设置目标
  def setTarget(x,y)
  #开始移动到目标, 当发现移动不了了返回false,
  #当与目标重叠返回true
  #当与目标距离1格(正上方下方左右)确保朝向目标,返回true
  def _get_change(new_img):
    if self.last_img.size != new_img.size:
      raise Exception("图像尺寸不一致")
    #xy是像素坐标
    response, x, y = detect_offset_phase(self.last_img, new_img)
    #后面的都是参考,改成你需要的
    if response < 0.1:
        "画面剧烈变化,进入了新场景"
    if x==0 and y == 0:
        "画面没有变化,"
    w, h = self.last_img
    #转换为棋盘格
    x = int(x / (w // self.WIDTH))
    y = int(y / (h // self.HEIGHT))
      nx, ny = (self.targetx + x, self.targety + y)
      # print(name, nx, ny, '/', tx, ty, '/', x, y)
    return nx,ny
        
    
  def go(walk, getNewImg)
    while:      
      #调用这个方法移动或改变朝向 [up/down/left/right]
      #这个函数
      walk('up', 1)
      # 返回目标坐标, 检测真实目标是否相对移动,如果没移动说明移动不了
      # 这个方法会对屏幕截图并进行方向判定,func.getNewImg()返回最新屏幕截图
      x, y = _get_change(getNewImg())
    if 距离1:
      改变朝向
    