from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler
import socketserver
import threading
import os
import queue
import json
import requests
import yaml
import base64
import jinja2 as jj
from types import SimpleNamespace
from typing import NamedTuple
from enum import Enum
from urllib.parse import urlparse, parse_qs
from pathlib import Path

# 配置参数
PORT = 3000
DIRECTORY = "./idol"  # 设置你的静态文件根目录
msg_queue = queue.Queue()
session = requests.Session()
tts_url = "http://127.0.0.1:9901/tts" # 不能用localhost, 解析dns慢
page_env = jj.Environment(loader=jj.FileSystemLoader(DIRECTORY))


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
        self.reg('/getmessage'      , _message_handle)
        self.reg("/testtalk"        , _test_talk)
        self.reg("/list_block"      , _list_block)
        self.reg("/update_block"    , _update_block)
        
    def reg(self, name, func):
        self.serv[name] = func
        # print(f"API 接口: http://localhost:{PORT}{name}")

    def do_GET(self):
        parsed = urlparse(self.path)
        # 拦截特定的 API 路径
        func = self.serv.get(parsed.path, None)
        if func:
            try:
                parm = parse_qs(parsed.query)
                func(self, parm)
            except Exception as e:
                msg = f"GET {parsed.path} / Error {e}"
                print(msg)
                self.send_error(500, f"Internal Server Error {msg}")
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
    
        
def _message_handle(serv, parm):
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
    

def _list_block(serv, parm):
    template = page_env.get_template('list_block.html')
    i = int(parm.get("i", 0)[0])
    base_dir = Path(['./d.tiles', './d.maps'][i])
    blocks_data = []
    # 2. 遍历目录下的 .bmp 文件
    for bmp_path in base_dir.glob('*.bmp'):
        yaml_path = Path(str(bmp_path) +'.yaml')
        # --- 处理 Base64 图片 ---
        img_f = open(bmp_path, 'rb')
        img_bytes = img_f.read()
        img_f.close()
        base64_str = base64.b64encode(img_bytes).decode('utf-8')
        img_src = f"data:image/bmp;base64,{base64_str}"
        # --- 处理 YAML 数据 ---
        metadata = {}
        if yaml_path.exists():
            yaml_f = open(yaml_path, 'r', encoding='utf-8')
            metadata = yaml.safe_load(yaml_f) or {}
            yaml_f.close()
        # 组装数据项
        blocks_data.append({
            "image_src": img_src,
            "file": bmp_path.name,
            "name": bmp_path.stem,
            "metadata": metadata
        })
    page = template.render(blocks=blocks_data, i=i)
    page_bytes = page.encode('utf-8')
    serv.send_response(200)
    serv.send_header("Content-type", "text/html; charset=utf-8")
    serv.send_header("Content-Length", str(len(page_bytes)))
    serv.end_headers()
    serv.wfile.write(page_bytes)
    
    
def _update_block(serv, parm):
    i = int(parm.get("i")[0])
    title = parm.get("title")[0] 
    base_dir = Path(['./d.tiles', './d.maps'][i])
    name = parm.get("name")[0]
    file = f"{base_dir}/{name}.yaml"
    with open(file, 'r', encoding="utf-8") as f:
        y = f.read()
    d = yaml.safe_load(y)
    d['title'] = title
    y = yaml.dump(d, allow_unicode=True, sort_keys=False)
    with open(file, 'w', encoding="utf-8") as f:
        f.write(y)
    page_bytes = "ok".encode('utf-8')
    serv.send_response(200)
    serv.send_header("Content-type", "text/html; charset=utf-8")
    serv.send_header("Content-Length", str(len(page_bytes)))
    serv.end_headers()
    serv.wfile.write(page_bytes)

    
def _test_talk(serv, parm):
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
