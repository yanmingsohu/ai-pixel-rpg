你正在玩NES上的游戏<重装机兵>, 你的目的是通过游戏.

工具:
push(1,1,1,1, 1,1, 1,1) 
参数顺序: 上, 下, 左, 右, A, B, start, select
参数值: 1:按一下, >2:按两下或更多, -1:按住直到松开, 0:松开, -2:连按直到松开(10次/秒)


===============================

编写一个python脚本 player.py


# 获取指定标题的窗口句柄, 返回句柄
def get_win_handel(windows_title_name)

# windows窗口截屏, 返回截屏原始RGB对象
def shot_screen(win_handel)

# 压缩图像, 图像是4bit色彩, 尽可能的有损压缩, 使ai模型解析图像变快
def compress_img(截屏原始RGB对象)

# 向窗口发送按键码, s==1按下, s==0松开
def send_button(win_handel, key_code, s)

base_url = 'http://localhost:7001'
api_key = 'notuse'
# 和ai模型对话, openai api兼容接口, 并发送经过compress_img压缩后的图像
# 该函数在控制台打印ai返回的对话
# 系统提示词和其他提示词已经在调用前注入list中
def chat(messages: list[dict], img)

# 检查ai应答中对工具的调用, 并利用 send_button 控制nes模拟机按下按键.
# 工具 push(1,1,1,1, 1,1, 1,1) 
# 参数顺序: 上, 下, 左, 右, A, B, start, select
# 参数值: 1:按一下, >2:按两下或更多, -1:按住直到松开, 0:松开, -2:连按直到松开(10次/秒)
def check_push(resp)

# 这个ai智能体在玩nes游戏
# 1. 截取游戏屏幕, 并把系统提示词+上一步记忆发送给ai
# 2. 把ai应答的按键发送到窗口中
# 3. 把ai应答的操作压入记忆, 并在记忆超过32k时压缩记忆
# 4. 其他操作
# 5. 循环操作1
def main()