
# 伪代码
# 所有函数不考虑并发,不考虑从外部修改文件
# 如有遗漏自行补充

# 一个地图字典数据库, 
# 每个id对应一个yaml文件
# 要有内存缓存, 缓存所有条目
class NoteDict:
  # 每个条目对应一个 id.yaml 文件
  def __init__(dir)
    touch(dir ) #保持目录存在
  # 返回id应用的list
  def getNote(id)
  # 将txt压入list中, 首先按照相似度参数similar(0~1)在list找不到则插入末尾
  # 修改后立即写入文件
  def addNote(id, txt, similar=0)
    list = ___find(id)
    把list中每一条和txt比对得到相似度, 相似度>=similar认为找到了
  # 名字是唯一的, 覆盖已有名字, 立即写入文件
  def setTitle(id, name)
  def getTitle(id)
  

# 配置, Config认为是不可变的, 在外面不会修改
# 用不同的配置调用XxxGraphTracking 会导致失效无视这个问题
class Config:
  scale   float 0~1 图形缩放
  similar float 0~1 图形相似度阈值>=similar认为是相同
  gray    bool 是否转为灰度
  dir     string 保存目录
  fwidth  int 固定图形的宽度
  fheight int 固定图形的高度
  

# 辅助函数 FixedGraphTracking/DynGraphTracking 重复的部分写这里
# 所有图形保存为 bmp 加载速度快, 保存的是optimize处理后的版本
class GraphHelper:
  # 读取id.txt 
  def __init__(Config):
  # 对图形进行优化处理策略来自Config, 在性能和可用性做折中
  # 之后方便我进行测试调整
  def optimize(img):
  def saveImg(file, img)
  # 返回一个新id, 
  # 把id存储到单独的 id.txt 中, 每次刷新立即写入变更
  def nextid()
  

# 固定图形追踪, 没有偏移, 大小相同
# 要有内存缓存, 全量缓存, 在有新图加入后更新缓存
# 用np库加速查找
# 所有修改立即写入文件
class FixedGraphTracking(NoteDict, GraphHelper):
  # 所有原始图形大小相同: width, height
  def __init__(Config)
    NoteDict(Config.dir/dict.yaml)
    GraphHelper(Config)
  
  # 查询这个图形的id
  # 如果图形不存在则保存分配一个id并返回
  # 这个函数比较的img不会有相对偏移
  def ask(img):
    img = optimize(img)
    return id, getTitle(id)
    

# 动态扩展图形追踪
# 用np库加速查找
# 要有内存缓存, 缓存最近使用的10张rawimg
class DynGraphTracking(NoteDict, GraphHelper):
  def __init__(Config)
    NoteDict(Config.dir/dict.yaml)
    GraphHelper(Config)

  # 查询这个图形所在rawimg的id
  # 如果图形不存在则保存分配一个id并返回
  # 如果找到相似图形:
  #   是不是和上一次ask_expand操作同一个rawimg, 不是则把上次的rawimg存盘(如果有修改)
  #   计算img是否可以扩展rawimg并更新rawimg(最终rawimg将扩展为全地图)
  #   同时更新缓存
  #   如果找到两个匹配的rawimg则抛异常(不应该发生)
  def ask_expand(img):
    img = optimize(img)
    rawimg, id = findimg(img)
    if 找不到:
      申请id,创建rawimg,更新缓存
    if lastid != id: # 尽可能保证程序终止时文件已经写入
      file = ....lastid
      saveImg(file, lastrawimg)
    __expand(rawimg, img) #扩展图形,更新缓存
    lastid = id
    lastrawimg = rawimg
    return id, getTitle(id)
  
  # 从缓存中找相似地图, 找不到就去文件中找
  # 
  def _findimg(img):
    return rawimg, id
    
  def save_change():
    对最后操作的rawimg进行保存操作