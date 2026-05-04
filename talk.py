import util
import classify
from pathlib import Path
from openai import OpenAI
import time
import re
import json
import gui

PLAYER_X = 9
PLAYER_Y = 8
# 记忆压缩阈值 (约32k字符)
MEMORY_MAX_CHARS = 15000
MEMORY_FILE = "memory.txt"


def create_image_msg(img, msg):
  return {
    "role": "user",
    "content": [
      {
        "type": "image_url",
        "image_url": {
          "url": util.img_to_url(img),
          "detail": "auto"
        }
      },
      {
        "type": "text",
        "text": msg,
      }
    ]
  }
    

class Memory:
  
  def __init__(self, memory_file = MEMORY_FILE):
    self._memory_file = memory_file
    self._memory = self._load_memory()
    self._step = self.parse_step(self._memory)
    
  def show_step(self):
    self._step += 1
    print(f"\n{'='*50} [步骤 {self._step}]")
      
  def remember_this(self, title, txt):
    self._memory += '\n'.join([
      f"# 步骤:{self._step}",
      f"[开始{title}]",
      util.remove_coordinate(txt),
      f"[{title}结束]",
    ])
    print('记忆长度:', len(self._memory))
    if len(self._memory) > MEMORY_MAX_CHARS:
      self._memory = compress_memory(self._memory)
    self._save_memory(self._memory)
    
  def start_recalling(self, chat):
    if not self._memory:
      return
    chat.user_talk('回忆之前做了什么')
    chat.assistant_talk(self._memory)
  
  def _save_memory(self, memory):
    with open(self._memory_file, "w", encoding="utf-8") as f:
      f.write(memory)

  def _load_memory(self):
    memory = ""
    Path(self._memory_file).touch()
    with open(self._memory_file, "r", encoding="utf-8") as f:
      memory = f.read()
    return memory
    
  def compress_memory(self, memory_text: str) -> str:
    """
    当记忆超过32k时，调用AI压缩记忆为摘要。
    :param memory_text: 原始记忆字符串
    :return: 压缩后的摘要
    """
    print("[记忆] 记忆过长，正在压缩...")
    curr_msg = talk.Chat("memory_agent.txt")
    curr_msg.append({
        "role": "user", 
        "content": f"请压缩以下游戏记忆：\n\n{memory_text}"
    })
    ok, rea, res, _ = util.chat_with_stream(curr_msg)
    if ok:
        print(f"[记忆] 压缩完成，从 {len(memory_text)} 字符压缩到 {len(res)} 字符")    
        return res
    print('[记忆压缩失败]')
    return memory_text
    
  def parse_step(self, memory):
    matches = re.findall(r'^步骤:(\d+)', memory, re.MULTILINE)
    if not matches:
        return 0 
    return max(map(int, matches))


class Chat(list):
  
  def __init__(self, sys_file):
    with open('prompt/'+ sys_file, "r", encoding="utf-8") as f:
      self.append({ "role": "system", "content": f.read() })
    self._save_stack = []
    self._dump_file = 'dump-talk.txt'
      
  def user_talk(self, txt):
    self.append({
        "role": "user",
        "content": txt,
    })
    
  def assistant_talk(self, txt):
    self.append({
        "role": "assistant",
        "content": txt,
    }) 
    
  def save_point(self):
    self._save_stack.append(self.copy())
    
  def restore(self):
    if self._save_stack:
      save = self._save_stack.pop()
      self[:] = save 
    
  def dump(self):
    """将当前对话的所有消息以 JSON 原文增量写入文件"""
    with open(self._dump_file, 'a', encoding='utf-8') as f:
      f.write(f"\n--- Dump at current state ({len(self)} messages) ---\n")
      json_content = json.dumps(list(self), ensure_ascii=False, indent=2)
      f.write(json_content + "\n")
      
  def send_distance(self, targets):
    for x, y, name in targets:
      d = util.calculate_distance(x, y, PLAYER_X, PLAYER_Y)
      self.user_talk(f"你距离目标`{name}`,的距离是:{d}")
      
    