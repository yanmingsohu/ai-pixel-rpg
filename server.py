import http.server
import socketserver
import threading
import os
import queue
import json
from types import SimpleNamespace
from typing import NamedTuple
from enum import Enum

# 配置参数
PORT = 3000
DIRECTORY = "./idol"  # 设置你的静态文件根目录
msg_queue = queue.Queue()

# 确保静态目录存在
if not os.path.exists(DIRECTORY):
    os.makedirs(DIRECTORY)
    with open(os.path.join(DIRECTORY, "index.html"), "w", encoding="utf-8") as f:
        f.write("<h1>这是静态主页</h1>")


class CombinedHandler(http.server.SimpleHTTPRequestHandler):
    """
    自定义处理器：结合静态文件服务和特定 API 接口
    """
    def __init__(self, *args, **kwargs):
        self.serv = {}
        self.init_server_map()
        # 指定静态文件根目录
        super().__init__(*args, directory=DIRECTORY, **kwargs)
        
    def init_server_map(self):
        self.reg('/getmessage', message_handle)
        
    def reg(self, name, func):
        self.serv[name] = func
        # print(f"API 接口: http://localhost:{PORT}{name}")

    def do_GET(self):
        # 拦截特定的 API 路径
        func = self.serv.get(self.path, None)
        if func:
            func(self)
        else:
            # 其他路径默认走静态文件服务
            super().do_GET()
    
    def log_message(self, format, *args):
        pass
    

def run_server():
    # 使用 ThreadingTCPServer 支持并发处理（可选）
    with socketserver.TCPServer(("", PORT), CombinedHandler) as httpd:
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
    SELF_TALk = 3
    
# 向偶像说话
def speaker(tt: TalkType, text=''):
    # 直接实例化 TalkMsg，并将 kwargs 里的 key-value 拆解进去
    msg = { "typeid": tt, "text": text }
    msg_queue.put(msg)
    
        
def message_handle(serv):
    data = None
    try:
        data = msg_queue.get_nowait()
    except queue.Empty:
        data = { "typeid": TalkType.Empty }
    response_json = json.dumps(data, ensure_ascii=False).encode("utf-8")
    serv.send_response(200)
    serv.send_header("Content-type", "application/json; charset=utf-8")
    serv.send_header("Content-Length", str(len(response_json)))
    serv.end_headers()
    serv.wfile.write(response_json)


def run_bilibili():
    pass
        
        
def start_server_thread():
    # 在单独的线程中启动服务器
    server_thread = threading.Thread(target=run_server, daemon=True)
    server_thread.start()

if __name__ == "__main__":  
    print("主线程正在运行...")
    run_server()
