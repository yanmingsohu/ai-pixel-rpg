import sys
from PIL import Image
from classify import pixel_match
import argparse
from pathlib import Path
from . import util
from . import talk

sysp = "criticism.txt"
dirp = './prompt'

def scan_files(root_dir: str, recursive: bool = True) -> list[Path]:
    """遍历目录，返回所有 .txt 和 .md 文件列表"""
    root = Path(root_dir)
    if not root.exists():
        print(f"❌ 目录不存在: {root_dir}")
        sys.exit(1)
 
    patterns = ["*.txt", "*.md"]
    found = []
 
    for pattern in patterns:
        if recursive:
            found.extend(root.rglob(pattern))
        else:
            found.extend(root.glob(pattern))
    return found
  
  
def check_anent(txt):
  curr_msg = talk.Chat("criticism.txt")
  curr_msg.user_talk(txt)
  print("="*80)
  print(txt)
  ok, rea, res, _ = util.chat_with_stream(curr_msg, False)
  return ok, res
  


files = scan_files(dirp, False)
for file in files:
  print("#", file)
  with file.open(encoding="utf-8") as f:
    check_anent(f.read())