from util import get_win_handel, window_title, shot_screen, \
    compress_img, img_to_url, client, load_conf, TOOLS, check_push, loop_interval, \
    NES_KEY_MAP, image_diff
from pathlib import Path
from openai import OpenAI
import time


memory_file = "memory.txt"
sys_pmpt = "system_prompt.txt"
cfg = load_conf()

# 记忆压缩阈值 (约32k字符)
MEMORY_MAX_CHARS = 32000

def compress_memory(memory_text: str) -> str:
    """
    当记忆超过32k时，调用AI压缩记忆为摘要。
    :param memory_text: 原始记忆字符串
    :return: 压缩后的摘要
    """
    print("[记忆] 记忆过长，正在压缩...")
    compress_messages = [
        {"role": "system", "content": "你是记忆压缩助手。将以下NES游戏操作记录压缩为简洁摘要，保留关键状态、成就和重要决策，删除重复内容。"},
        {"role": "user", "content": f"请压缩以下游戏记忆：\n\n{memory_text}"}
    ]
    response = client.chat.completions.create(
        model=cfg.get('MODEL'),
        messages=compress_messages,
        max_tokens=2048,
    )
    summary = response.choices[0].message.content
    print(f"[记忆] 压缩完成，从 {len(memory_text)} 字符压缩到 {len(summary)} 字符")
    return summary


def save_memory(memory):
  with open(memory_file, "w", encoding="utf-8") as f:
      f.write(memory)
      
      
def main():
    """
    NES游戏AI智能体主循环：
    1. 截取游戏屏幕，将系统提示词+历史记忆发送给AI
    2. 将AI应答的按键发送到窗口
    3. 将AI应答压入记忆，超过32k时压缩
    4. 循环
    """

    print(f"[启动] 正在寻找窗口: '{window_title}'")
    try:
        hwnd = get_win_handel(window_title)
    except RuntimeError as e:
        print(f"[错误] {e}")
        return
    print(f"[启动] 找到窗口句柄: {hwnd}")

    # 记忆字符串（纯文本，逐步追加AI的操作描述）
    memory = ""
    Path(memory_file).touch()
    with open(memory_file, "r", encoding="utf-8") as f:
      memory = f.read()

    step = 0
    last_pic = None
    last_act = None

    while True:
        step += 1
        print(f"\n{'='*50}")
        print(f"[步骤 {step}] 截图中...")

        # 1. 截屏 + 压缩
        raw_img = shot_screen(hwnd)
        compressed = compress_img(raw_img)

        # 2. 构建本轮消息（系统提示 + 记忆摘要 + 截图）
        current_messages = [] 
        with open(sys_pmpt, "r", encoding="utf-8") as f:
            current_messages.append({ "role": "system", "content": f.read() })

        # 3. 向AI发送截图并获取应答
        print(f"[步骤 {step}] 发送给AI...")
        vision_message = []
                
        vision_message.append({
                    "type": "image_url",
                    "image_url": {
                        "url": img_to_url(compressed),
                        "detail": "low"
                    }
                })
        vision_message.append({
                    "type": "text",
                    "text": "以上是当前游戏画面截图，请分析并决定下一步操作。"
                })
        current_messages.append({
          "role": "user",
          "content": vision_message
        })
        
        if memory:
            current_messages.append({
                "role": "user",
                "content": f"[历史记忆摘要]\n{memory}"
            })
            current_messages.append({
                "role": "user",
                "content": "最后一次执行的操作:{last_act}"
            })
            current_messages.append({
                "role": "user",
                "content": "[历史记忆结束]"
            })
            
        if last_pic:
          diff = image_diff(last_pic, raw_img) *100
          msg = f"最新状态: 对比上一次的画面变动率{diff:.0f}%"
          print(msg)
          current_messages.append({
                "role": "user",
                "content": msg,
            })

        last_pic = raw_img
        response = client.chat.completions.create(
            model=cfg.get('MODEL'),
            messages=current_messages,
            tools=TOOLS,
            tool_choice="auto",
            max_tokens=1024,
        )

        choice = response.choices[0]
        msg = choice.message

        # 打印AI文本应答
        if msg.content:
            print(f"[AI] {msg.content}")
        if msg.tool_calls:
            for tc in msg.tool_calls:
                last_act = f"[工具调用] push({tc.function.arguments})"

        # 4. 执行按键
        check_push(msg, hwnd)

        # 5. 更新记忆
        step_summary = f"步骤{step}: "
        if msg.content:
            step_summary += msg.content[:200]
        if msg.tool_calls:
            for tc in msg.tool_calls:
                step_summary += f" | push={tc.function.arguments}"
        memory += step_summary + "\n"

        # 6. 记忆超限则压缩
        if len(memory) > MEMORY_MAX_CHARS:
            memory = compress_memory(memory)
        
        save_memory(memory)
        # 7. 等待下一帧
        time.sleep(loop_interval)
    return memory
