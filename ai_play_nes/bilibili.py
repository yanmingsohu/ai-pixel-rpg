import threading
from websockets.exceptions import ConnectionClosed
import time
from . import bilibili_ws as bws
from . import util
from . import server
from . import talk

TalkType = server.TalkType


class _B_Handle:
  def __init__(self):
    pass
  
  # https://open-live.bilibili.com/document/657d8e34-f926-a133-16c0-300c1afc6e6b#h1--api
  def on_cmd(self, cmd, data, raw):
    match cmd:
      case 'LIVE_OPEN_PLATFORM_DM':
        self.on_damu(data)
      case 'LIVE_OPEN_PLATFORM_LIVE_ROOM_ENTER':
        self.on_new_audience(data)
      case 'LIVE_OPEN_PLATFORM_SEND_GIFT':
        self.on_gift(data)
      case 'LIVE_OPEN_PLATFORM_GUARD':
        self.on_guard(data)
      case 'LIVE_OPEN_PLATFORM_SUPER_CHAT':
        self.on_pay_chat(data)
        
  # 对弹幕响应
  def on_damu(self, data):
    curr_msg = talk.Chat("chat_agent.txt")
    curr_msg.user_talk(data.get('msg'))
    r = util.chat(curr_msg)
    server.speaker(TalkType.WELCOME, r)
  
  # 新观众
  def on_new_audience(self, data):
    uname = data['uname']
    server.speaker(TalkType.NORM_TALK, f"{uname} 来咯")
  
  # 新礼物
  def on_gift(self, data):
    uname = data['uname']
    gift_name = data['gift_name']
    server.speaker(TalkType.NORM_TALK, f"{uname} 送的 {gift_name} 真好吃")
  
  # 付费留言
  def on_pay_chat(self, data):
    uname = data['uname']
    message = data['message']
    rmb = data['rmb']
    curr_msg = talk.Chat("chat_agent.txt")
    curr_msg.assistant_talk("用户{uname}支付了{rmb}元")
    curr_msg.user_talk(data.get('message'))
    r = util.chat(curr_msg)
    server.speaker(TalkType.WELCOME, r)
  
  # 大航海
  def on_guard(self, data):
    user = data['user_info']
    uname = user.uname
    fans = data['fans_medal_name']
    server.speaker(TalkType.NORM_TALK, f" {fans} {uname} 来不及了快上传")


def __run_bili_client():
  cli = None
  retry = 0
  while retry < 3:
    try:
      cfg = util.load_conf().get("bilibili")
      cli = bws.BiliClient(
        idCode  = cfg.get("idCode"),  # 主播身份码
        appId   = cfg.get("appId"),   # 应用id
        key     = cfg.get("key"),     # access_key
        secret  = cfg.get("secret"),  # access_key_secret
        host    = cfg.get("host"),    # 开放平台 (线上环境)
        handler = _B_Handle()
      ) 
      with cli:
        cli.run()
    except ConnectionClosed:
      retry = 0
    except KeyboardInterrupt:
      return
    except Exception as e:
      print("Bilibili error:", e)
      retry += 1
      time.sleep(5)
  print("Stop bilibili client")
      
      
def start_server_thread():
  # 在单独的线程中启动服务器
  server_thread = threading.Thread(target=__run_bili_client, daemon=True)
  server_thread.start()
  return server_thread