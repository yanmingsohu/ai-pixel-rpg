
# 伪代码
class GrapTracking:
  # dir 文件(数据库)的保存目录
  # 所有img文件要以连续编号保存为.bmp文件, 文件名作为id
  # 有一个 record.yaml 保存kv记录
  # 要有内存缓存
  # 用np库加速查找
  def __init__(dir, scale=0.2)
  
  # 查询这个图形的id
  # 如果图形不存在则保存分配一个id并返回
  # 这个函数比较的img不会有相对偏移
  # 把图片缩放为scale[转灰度?]
  def ask(img):
    pass
  
  # 保存kv记录
  def save(imgid, txt)
  # 读取kv记录
  def load(imgid)
  
  # 查询这个图形的id 和ask功能相同
  # 但是img会有偏移, 并且对找到的rawimg进行填补
  def fill(img):