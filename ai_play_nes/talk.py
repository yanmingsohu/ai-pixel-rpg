from pathlib import Path
from openai import OpenAI
from pydantic import BaseModel, Field
from typing import List, Optional, Any, Dict
import jinja2 as jj
import time
import re
import json
import yaml
from . import gui
from . import util
from . import classify
from . import pixel

PLAYER_X = 9
PLAYER_Y = 8
# 记忆压缩阈值 (约32k字符)
MEMORY_MAX_CHARS = 15000
MEMORY_FILE = "memory.txt"
prompt_env = jj.Environment(loader=jj.FileSystemLoader('prompt'))


def create_image_msg(img, msg):
  return {
    "role": "user",
    "content": [
      {
        "type": "image_url",
        "image_url": {
          "url": pixel.img_to_url(img),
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
  
  def __init__(self, memory_file, max_len=MEMORY_MAX_CHARS):
    self._memory_file = f"memory[{memory_file}].md"
    self._memory = self._load_memory()
    self._step = self.parse_step(self._memory)
    self._max = max_len
    
  def show_step(self):
    print(f"\n{'='*50} [步骤 {self._step}]")
      
  def remember_this(self, title, txt):
    self._step += 1
    self._memory = '\n'.join([
      self._memory,
      f"# 步骤:{self._step}",
      f"[{title}-开始]",
      util.remove_coordinate(txt),
      f"[{title}-结束]\n",
    ])
    print('记忆长度:', len(self._memory))
    if len(self._memory) > self._max:
      self._memory = self.compress_memory(self._memory)
    self._save_memory(self._memory)
    
  def start_recalling(self, chat, msg='历史记录'):
    if not self._memory:
      return
    chat.user_talk(f"{msg}:{self._memory}")
    
  def get(self):
    return self._memory
  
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
    curr_msg = Chat("zmemory")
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
  
  def __init__(self, sys_type):
    Agent = util.load_conf(True)['agent']
    sys_file = Agent[sys_type]
    template = prompt_env.get_template(sys_file)
    sys_p = template.render()
    # with open('prompt/'+ sys_file, "r", encoding="utf-8") as f:
    #   self.append({ "role": "system", "content": f.read() })
    self.append({ "role": "system", "content": sys_p })
    self._save_stack = []
      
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
    
  def dump(self, name, replace=True):
    """将当前对话的所有消息以 JSON 原文增量写入文件"""
    mode = 'w' if replace else 'a'
    with open(f"dump[{name}].md", mode, encoding='utf-8') as f:
      f.write(f"\n--- Dump at current state ({len(self)} messages) {name} ---\n")
      yaml_content = yaml.dump(
          list(self),
          allow_unicode=True,   # 支持中文
          sort_keys=False       # 保持原顺序（很重要）
      )
      f.write(yaml_content + "\n")
      
  def send_distance(self, targets):
    for x, y, name in targets:
      di = util.calculate_distance(x, y, PLAYER_X, PLAYER_Y)
      dc = self._get_direction(x, y)
      msg = f"你和目标`{name}`,的L2距离是:{di}，目标在你的{dc}"
      self.user_talk(msg)
      # print(msg)
      
  def _get_direction(self, target_x, target_y):
    dx = target_x - PLAYER_X
    dy = target_y - PLAYER_Y  # 根据你的坐标系调整符号
    # 计算行列偏移（四舍五入到整数格）
    col_diff = round(dx)  # 正=右，负=左
    row_diff = round(dy)  # 正=下，负=上（如果Y轴向下为正）
    parts = []
    if row_diff < 0:
        parts.append(f"上方{abs(row_diff)}格")
    elif row_diff > 0:
        parts.append(f"下方{row_diff}格")
    if col_diff < 0:
        parts.append(f"左方{abs(col_diff)}格")
    elif col_diff > 0:
        parts.append(f"右方{col_diff}格")
    if not parts:
        return "同一格"
    return "、".join(parts)
  
  def send_map_info(self, id, name, note):
    msg = f'当前地图ID: {id}\n'
    if name:
      msg += f'地图名字: {name}\n'
    if note:
      for i, n in enumerate(note):
        msg += f'说明{i}: {n}'
    self.user_talk(msg)
  
  def chat_stream(self, useTool=False, vm_ext={}):
    while True:
      ok, rea, res, tool = util.chat_with_stream(self, useTool)
      if ok:
        break
      print(" - 模型调用错误, 重试")
    report = []
    if useTool:
      if tool:
        report += util.check_tools(tool, None, vm_ext)
      if m := util.run_python(res, vm_ext):
        report += [f'内嵌python执行:{m}']
      if m := util.no_latex_tool_call(res):
        report += [f'无效工具调用{m}']
    return res, report


class MenuMap:
  def __init__(self, name):
    self._file = f"menumap[{name}].yaml"
    Path(self._file).touch()
    self._map = {}
    self._load()
    
  def loadto(self, chat, title='菜单地图'):
    if self._map:
      yaml_content = yaml.dump(
          self._map,
          allow_unicode=True,   # 支持中文
          sort_keys=False       # 保持原顺序（很重要）
      )
      chat.user_talk(f"```yaml\n# {title}\n{yaml_content}```")
    return self._map
    
  def _load(self):
    with open(self._file, "r", encoding="utf-8") as f:
      m = yaml.safe_load(f)
      if m:
        self._map = m
    
  def _save(self):
    with open(self._file, 'w', encoding='utf-8') as f:
      yaml_content = yaml.dump(
          self._map,
          allow_unicode=True,   # 支持中文
          sort_keys=False       # 保持原顺序（很重要）
      )
      f.write(yaml_content + "\n")
      
  def merge(self, yaml_txt):
    try:
      data = yaml.safe_load(yaml_txt)
      if data:
        self._map = self._map | data
        self._save()
    except yaml.YAMLError as e:
      print(f"Menu map {self._file} merge() got error: {e}")
      

class Target(BaseModel):
    coor: List[int]                    # [x, y]
    id: Optional[Any] = None           # 可能是数字或字符串
    name: Optional[str] = None
    desc: List[str] = Field(default_factory=list)
    action_history: List[Dict] = Field(default_factory=list)  # 操作历史

class OtherPoint(BaseModel):
    coor: List[int]                    # [x, y]
    note: str

# 结构修改要与 map_state.yaml 同步
class MapState(BaseModel):
    map_id: int
    map_name: str
    map_desc: List[str]
    status: str
    target: List[Target] = Field(default_factory=list)
    other: List[OtherPoint] = Field(default_factory=list)
