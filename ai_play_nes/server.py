from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler
import socketserver
import threading
import os
import queue
import json
import requests
from types import SimpleNamespace
from typing import NamedTuple
from enum import Enum
from urllib.parse import urlparse, parse_qs

# 配置参数
PORT = 3000
DIRECTORY = "./idol"  # 设置你的静态文件根目录
msg_queue = queue.Queue()
session = requests.Session()
tts_url = "http://127.0.0.1:9901/tts" # 不能用localhost, 解析dns慢


# 确保静态目录存在
if not os.path.exists(DIRECTORY):
    os.makedirs(DIRECTORY)
    with open(os.path.join(DIRECTORY, "index.html"), "w", encoding="utf-8") as f:
        f.write("<h1>这是静态主页</h1>")


def _call_tts(txt):
    if not txt:
        return
    response = session.post(tts_url, json={'text': txt})
    if response.status_code != 200:
        print(f"TTS Error: {response.text }")


class CombinedHandler(SimpleHTTPRequestHandler):
    """
    自定义处理器：结合静态文件服务和特定 API 接口
    """
    def __init__(self, *args, **kwargs):
        self.serv = {}
        self.init_server_map()
        # 指定静态文件根目录
        super().__init__(*args, directory=DIRECTORY, **kwargs)
        
    def init_server_map(self):
        self.reg('/getmessage', _message_handle)
        self.reg("/testtalk", _test_talk)
        
    def reg(self, name, func):
        self.serv[name] = func
        # print(f"API 接口: http://localhost:{PORT}{name}")

    def do_GET(self):
        parsed_path = urlparse(self.path).path
        # 拦截特定的 API 路径
        func = self.serv.get(parsed_path, None)
        if func:
            func(self)
        else:
            # 其他路径默认走静态文件服务
            super().do_GET()
    
    def log_message(self, format, *args):
        pass
    

def _run_server():
    # 使用 ThreadingTCPServer 支持并发处理（可选）
    with ThreadingHTTPServer(("", PORT), CombinedHandler) as httpd:
        print(f"服务已启动：http://localhost:{PORT}")
        print(f"静态目录: {os.path.abspath(DIRECTORY)}")
        try:
            httpd.serve_forever()
        except KeyboardInterrupt:
            print("\n正在关闭服务器...")
            httpd.server_close() # 释放端口
        
        
class TalkType(int, Enum):
    Empty = 0
    WELCOME = 1
    NORM_TALK = 2
    SELF_TALK = 3
    
# 向偶像说话
def speaker(tt: TalkType=0, text=''):
    # 直接实例化 TalkMsg，并将 kwargs 里的 key-value 拆解进去
    msg = { "typeid": int(tt), "text": text }
    msg_queue.put(msg)
    
        
def _message_handle(serv):
    data = None
    try:
        data = msg_queue.get(timeout=10)
        _call_tts(data['text']) # 由前端驱动tts
    except queue.Empty:
        data = { "typeid": TalkType.Empty }
    response_json = json.dumps(data, ensure_ascii=False).encode("utf-8")
    serv.send_response(200)
    serv.send_header("Content-type", "application/json; charset=utf-8")
    serv.send_header("Content-Length", str(len(response_json)))
    serv.end_headers()
    serv.wfile.write(response_json)
    
    
def _test_talk(serv):
    parsed = urlparse(serv.path)
    parm = parse_qs(parsed.query)
    ttype_raw = parm.get("i", [TalkType.Empty])[0]
    text_raw = parm.get("txt", [""])[0]
    serv.send_response(200)
    serv.send_header('Content-type', 'text/plain; charset=utf-8')
    serv.end_headers()
    speaker(ttype_raw, text_raw)
    serv.wfile.write('ok'.encode('utf-8'))
        
        
def start_server_thread():
    # 在单独的线程中启动服务器
    server_thread = threading.Thread(target=_run_server, daemon=True)
    server_thread.start()
    return server_thread


if __name__ == "__main__":  
    print("主线程正在运行...")
    _run_server()
