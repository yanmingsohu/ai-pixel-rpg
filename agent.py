from util import get_win_handel, shot_screen, \
    compress_img, img_to_url, client, load_conf, check_tools, \
    image_diff, chat_with_stream, split_blocks, add_grid, force_foreground, \
    no_latex_tool_call, run_python, remove_coordinate
import classify
from pathlib import Path
from openai import OpenAI
import time
import re


memory_file = "memory.txt"
cfg = load_conf()
window_title = cfg.get('window_title')
MODEL = cfg.get('MODEL')
# 记忆压缩阈值 (约32k字符)
MEMORY_MAX_CHARS = 15000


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
        model=MODEL,
        messages=compress_messages,
    )
    summary = response.choices[0].message.content
    print(f"[记忆] 压缩完成，从 {len(memory_text)} 字符压缩到 {len(summary)} 字符")
    return summary
    

def save_memory(memory):
    with open('prompt/'+ memory_file, "w", encoding="utf-8") as f:
        f.write(memory)


def load_memory():
    memory = ""
    Path('prompt/'+ memory_file).touch()
    with open('prompt/'+ memory_file, "r", encoding="utf-8") as f:
        memory = f.read()
    return memory

def parse_step(memory):
    matches = re.findall(r'^步骤:(\d+)', memory, re.MULTILINE)
    if not matches:
        return 0  # 或者返回 0，看你需求
    return max(map(int, matches))

def sys_prompt(file):
    current_messages = [] 
    with open('prompt/'+ file, "r", encoding="utf-8") as f:
        current_messages.append({ "role": "system", "content": f.read() })
    return current_messages


def main():
    """
    NES游戏AI智能体主循环：
    1. 截取游戏屏幕，将系统提示词+历史记忆发送给AI
    2. 将AI应答的按键发送到窗口
    3. 将AI应答压入记忆，超过32k时压缩
    4. 循环
    """

    print(f"[启动] 正在寻找窗口: '{window_title}'")
    hwnd = get_win_handel(window_title)
    print(f"[启动] 找到窗口句柄: {hwnd}")

    # 记忆字符串（纯文本，逐步追加AI的操作描述）
    memory = load_memory()
    step = parse_step(memory)
    last_pic = None
    last_act = None

    def show_step():
        nonlocal step
        step += 1
        print(f"\n{'='*50} [步骤 {step}]")

    def send_screen(curr_msg):
        raw_img = shot_screen(hwnd)
        compressed = compress_img(add_grid(raw_img))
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
        curr_msg.append({
            "role": "user",
            "content": vision_message
        })
        if last_pic:
          diff = image_diff(last_pic, raw_img) *100
          msg = f"最新状态: 对比上一次的画面变动率{diff:.0f}%"
          print(msg)
          current_messages.append({
              "role": "user",
              "content": msg,
          })
        return raw_img

    def send_memory(current_messages):
        if memory:
            current_messages.append({
                "role": "user",
                "content": f"[历史记忆摘要]\n{memory}"
            })
            current_messages.append({
                "role": "user",
                "content": "[历史记忆结束]"
            })
        if last_act:
            current_messages.append({
                "role": "user",
                "content": f"最后一次执行的操作:{last_act}"
            })

    def report_block(raw_img, current_messages):
        blocksimg = split_blocks(raw_img)
        block_msg = classify.report_block(blocksimg)
        if block_msg:
          current_messages.append({
              "role": "user",
              "content": f"图像块信息(x,y):{block_msg}",
          })
          #print('图像块信息:', block_msg)

    def get_tool_call(tool_calls, res):
        nonlocal last_act
        #force_foreground(hwnd)
        if tool_calls:
          last_act = '[检测到工具调用] '
          check_tools(tool_calls, hwnd)
        else:
          last_act = "[没有工具调用或调用失败] "
        if m := no_latex_tool_call(res):
          last_act += f'严重:工具调用错误{m} '
        if m := run_python(res):
          last_act += f'内嵌python执行:{m} '
        print(last_act)

    def update_memory(res_array):
        nonlocal memory
        memory += f"步骤:{step}\n"
        for res in res_array:
            memory += remove_coordinate(res) + "\n"
        print('记忆长度:', len(memory))
        if len(memory) > MEMORY_MAX_CHARS:
            memory = compress_memory(memory)
        save_memory(memory)

    def perception_agent():
        print("=== 感知周围环境 ===")
        curr_msg = sys_prompt("perception_agent.txt")
        raw_img = send_screen(curr_msg)
        report_block(raw_img, curr_msg)
        ok, rea, res, tool_calls = chat_with_stream(curr_msg, False)
        last_pic = raw_img
        return ok, res

    def decision_agent(perc_res):
        print("=== 制定决策 ===")
        curr_msg = sys_prompt("decision_agent.txt")
        curr_msg.append({
            "role": "user",
            "content": f"你的周围情况:{perc_res}",
        })
        send_memory(curr_msg)
        ok, rea, res, tool_calls = chat_with_stream(curr_msg, False)
        return ok, res

    def action_agent(perc_res, deci_res):
        print("=== 执行动作 ===")
        curr_msg = sys_prompt("action_agent.txt")
        curr_msg.append({
            "role": "user",
            "content": f"你的周围情况:{perc_res}",
        })
        curr_msg.append({
            "role": "user",
            "content": f"你的决策命令:{deci_res}",
        })
        ok, rea, res, tool_calls = chat_with_stream(curr_msg)
        if ok:
            get_tool_call(tool_calls, res)
        return ok, res

    while True:
        show_step()
        ok, perc_res = perception_agent()
        if not ok:
            print("执行失败, 重试")
            continue
        ok, deci_res = decision_agent(perc_res)
        if not ok:
            print("执行失败, 重试")
            continue
        ok, act_res = action_agent(perc_res, deci_res)
        if not ok:
            print("执行失败, 重试")
            continue
        update_memory((deci_res))
    return
