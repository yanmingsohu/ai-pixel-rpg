import util
import classify
from pathlib import Path
from openai import OpenAI
import time
import re
import json
import gui


memory_file = "memory.txt"
cfg = util.load_conf()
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
    curr_msg = sys_prompt("memory_agent.txt")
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
    

def save_memory(memory):
    with open(memory_file, "w", encoding="utf-8") as f:
        f.write(memory)


def load_memory():
    memory = ""
    Path(memory_file).touch()
    with open(memory_file, "r", encoding="utf-8") as f:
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


def pic_agent(img, scene=None):
    gui.showPic(img)
    curr_msg = sys_prompt("pic_agent.txt")
    if scene:
        curr_msg.append(create_image_msg(scene, "这是物体所在的环境"))
        gui.showPic(scene, 50)
    curr_msg.append(create_image_msg(img, "这是你要分辨的物体"))
    r = util.chat(curr_msg)
    w = util.get_section(r, 'what')
    if 'unknow' in w:
        print(r)
        return None
    print(f"\t识别到 {w}")
    return w


def create_image_msg(img, msg):
    return {
        "role": "user",
        "content": [
            {
                "type": "image_url",
                "image_url": {
                    "url": util.img_to_url(img),
                    "detail": "low"
                }
            },
            {
                "type": "text",
                "text": msg,
            }
        ]
    }


def main():
    """
    NES游戏AI智能体主循环：
    1. 截取游戏屏幕，将系统提示词+历史记忆发送给AI
    2. 将AI应答的按键发送到窗口
    3. 将AI应答压入记忆，超过32k时压缩
    4. 循环
    """

    print(f"[启动] 正在寻找窗口: '{window_title}'")
    hwnd = util.get_win_handel(window_title)
    print(f"[启动] 找到窗口句柄: {hwnd}")

    # 记忆字符串（纯文本，逐步追加AI的操作描述）
    memory = load_memory()
    step = parse_step(memory)
    last_pic = None
    last_act = None
    menu_target = None
    move_target = None

    def show_step():
        nonlocal step
        step += 1
        print(f"\n{'='*50} [步骤 {step}]")
    
    def send_image(curr_msg, img, msg):
        curr_msg.append(create_image_msg(img, msg))

    def send_screen(curr_msg, pic_msg='以上是当前游戏画面', show=False):
        raw_img = util.shot_screen(hwnd)
        compressed = util.add_grid(raw_img)
        send_image(curr_msg, compressed, pic_msg)
        if show:
            gui.showPic(compressed)
        return raw_img

    def send_pic_diff(current_messages, a, b):
        diff = util.image_diff(a, b) *100
        msg = f"最新状态: 对比上一次的画面变动率{diff:.0f}%"
        print(msg)
        current_messages.append({
            "role": "user",
            "content": msg,
        })

    def send_memory(current_messages):
        if memory:
            current_messages.append({
                "role": "user",
                "content": f"[历史记忆开始]\n{memory}"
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
        blocksimg = util.split_blocks(raw_img)
        block_msg, block_inf = classify.report_block(blocksimg, report_block)
        if block_msg:
            current_messages.append({
                "role": "user",
                "content": f"图像块信息(x,y):{block_msg}",
            })
            # print('图像块信息:', block_msg)
        return blocksimg, block_inf

    def get_tool_call(tool_calls, res, vm_ext={}):
        nonlocal last_act
        #util.force_foreground(hwnd)
        if tool_calls:
          last_act = '[检测到工具调用] '
          util.check_tools(tool_calls, hwnd)
        else:
          last_act = "[没有工具调用] "
        if m := util.no_latex_tool_call(res):
          last_act += f'严重:工具调用错误{m} '
        if m := util.run_python(res, vm_ext):
          last_act += f'内嵌python执行:{m} '
        print(last_act)

    def update_memory(*res_array):
        nonlocal memory
        memory += f"步骤:{step}\n"
        for res in res_array:
            memory += util.remove_coordinate(res) + "\n"
        print('记忆长度:', len(memory))
        if len(memory) > MEMORY_MAX_CHARS:
            memory = compress_memory(memory)
        save_memory(memory)

    def perception_agent():
        nonlocal last_pic
        print("=== 感知周围环境 ===")
        raw_img = util.shot_screen(hwnd)
        img = raw_img.copy()
        block_msg, block_inf = classify.report_block(util.split_blocks(raw_img), pic_agent)
        classify.mark_block(raw_img, block_inf)
        # util.draw_coordinate(img)
        img = util.add_grid(img)
        gui.showPic(img)
        
        curr_msg = sys_prompt("perception_agent.txt")
        if last_pic:
            send_pic_diff(curr_msg, last_pic, raw_img)
        send_image(curr_msg, img, "以上是当前游戏画面")
        if block_msg:
            print(block_msg)
            curr_msg.append({
                "role": "user",
                "content": f"图像块信息(x,y):{block_msg}",
            })
        ok, rea, res, _ = util.chat_with_stream(curr_msg, False)
        last_pic = raw_img
        return ok, res

    def decision_agent(perc_res):
        nonlocal move_target, menu_target
        print("=== 制定决策 ===")
        curr_msg = sys_prompt("decision_agent.txt")
        send_memory(curr_msg)
        curr_msg.append({
            "role": "user",
            "content": f"你的周围最新情况:{perc_res}",
        })
        ok, rea, res, _ = util.chat_with_stream(curr_msg, False)
        menu_target = util.get_section(res, "menu_target")
        move_target = util.get_section(res, "move_target")
        return ok, res

    def tile_agent(act_res, old_img):
        print("=== 标注目标 ===")
        curr_msg = sys_prompt("tile_agent.txt")
        send_image(curr_msg, old_img, "这是执行动作前的画面")
        new_img = send_screen(curr_msg, '这是执行动作后的画面')
        send_pic_diff(curr_msg, old_img, new_img)
        _, block_inf = report_block(new_img, curr_msg)
        curr_msg.append({
            "role": "user",
            "content": f"这是操作轨迹,只是备注无需操作:{act_res}",
        })
        ok, rea, res, tool_calls = util.chat_with_stream(curr_msg)
        if ok:
            vm_ext = {
                'set_tile': classify.make_tile_setter(block_inf)
            }
            m = util.run_python(res, vm_ext)
            print(f'内嵌python执行:{m}')

    def action_agent(perc_res, deci_res):
        print("=== 执行动作 ===")
        old_img = util.shot_screen(hwnd)
        curr_msg = sys_prompt("action_agent.txt")
        curr_msg.append({
            "role": "user",
            "content": f"你的周围情况:{perc_res}",
        })
        curr_msg.append({
            "role": "user",
            "content": f"你的决策命令:{deci_res}",
        })
        ok, rea, res, tool_calls = util.chat_with_stream(curr_msg)
        if ok:
            get_tool_call(tool_calls, res)
            tile_agent(res, old_img)
        return ok, res

    def map_agent():
        ok, perc_res = perception_agent()
        if not ok:
            print("执行失败, 重试")
            return
        ok, deci_res = decision_agent(perc_res)
        if not ok:
            print("执行失败, 重试")
            return
        # ok, act_res = action_agent(perc_res, deci_res)
        # if not ok:
        #     print("执行失败, 重试")
        #     return
        update_memory(deci_res)

    def talk_agent():
        print("=== 收集对话 ===")
        talk = []
        while True:
            curr_msg = sys_prompt("talk_agent.txt")
            raw_img = send_screen(curr_msg)
            ok, rea, res, tool_calls = util.chat_with_stream(curr_msg, True)
            if not ok:
                continue
            get_tool_call(tool_calls, res)
            talk.append(res)
            if res.find('stop_talk') >= 0:
                break
        update_memory('[以下是对话内容]', *talk, '[对话结束]')
        return '\n'.join(talk)

    def menu_agent():
        nonlocal menu_target
        curr_msg = sys_prompt("menu_agent.txt")
        curr_msg.append({
            "role": "user",
            "content": f"你的目标是:{menu_target}",
        })
        his = ''
        try_count = 1
        while True:
            raw_img = send_screen(curr_msg)
            ok, rea, res, tool_calls = util.chat_with_stream(curr_msg, True)
            if not ok:
                continue
            get_tool_call(tool_calls, res)
            his += res
            if res.find("stop_menu") >= 0:
                break
            curr_msg.append({
                "role": "user",
                "content": f"之前执行的命令:{his},操作了{try_count}次",
            })
            try_count += 1
        mt = util.get_section(his, 'stop_menu')
        update_memory('[以下是操作菜单记录]', mt, '[菜单记录结束]')
        menu_target = None
    
    def move_agent():
        nonlocal move_target
        print("=== 执行移动 ===")
        base_msg = sys_prompt("move_agent.txt")
        base_msg.append({
            "role": "user",
            "content": f"你的目标(忽略坐标):{move_target}",
        })
        raw_img = util.shot_screen(hwnd)
        _, block_inf = classify.report_block(util.split_blocks(raw_img), pic_agent)
        gt = classify.make_tile_getter(block_inf)
        ts = util.parse_target(move_target)
        for i, t in enumerate(ts):
            x, y, name = t
            index, tname = gt(x, y)
            img = classify.get_tile_img(index)
            send_image(base_msg, img, f'你的目标[{name}/{tname}]图像')
            gui.showPic(img, i*40, 530, 4)

        try_count = 1
        his = ''
        last_raw_img = raw_img
        last_img = raw_img
        while True:
            curr_msg = base_msg.copy()
            # if try_count>1:
            #     send_image(curr_msg, last_img, f'这是第{try_count-1}次操作前的图像')
            curr_msg.append({
                "role": "user",
                "content": f"历史操作记录:{his}, 操作了{try_count}次",
            })
            new_raw_img = util.shot_screen(hwnd)
            vm_ext = classify.make_block_setter(new_raw_img)
            new_img = new_raw_img.copy()
            changemsg = classify.move_draw_target(last_raw_img, new_img, ts)
            classify.mark_block(new_img, vm_ext['block_inf'])
            util.add_grid(new_img)
            new_img = util.blackening(new_img, ts)
            gui.showPic(new_img)
            send_image(curr_msg, new_img, f'这是最新图像,{changemsg}')
            send_pic_diff(curr_msg, last_raw_img, new_raw_img)
            if changemsg:
                print(changemsg)

            ok, rea, res, tool_calls = util.chat_with_stream(curr_msg, True)
            if not ok:
                print('失败,重试')
                continue

            get_tool_call(tool_calls, res, vm_ext)
            his += res
            if res.find("move_stop") >= 0:
                break
            try_count += 1
            last_raw_img = new_raw_img
            last_img = new_img
        mt = util.get_section(his, 'move_stop')
        update_memory('[以下是移动记录]', mt, '[移动记录结束]')
        move_target = None
        return his

    def battle_agent():
        print("=== 开始战斗 ===")
        his = ''
        last = ''
        try_count = 1
        while True:
            curr_msg = sys_prompt("battle_agent.txt")
            if his:
                curr_msg.append({
                    "role": "user",
                    "content": f"战斗记录:{his}, 第{try_count}次操作",
                })
            raw_img = send_screen(curr_msg, '这是最新的战斗画面')
            ok, rea, res, tool_calls = util.chat_with_stream(curr_msg, True)
            his += res
            last = res
            if not ok:
                continue
            get_tool_call(tool_calls, res)
            if res.find('stop_battle') >= 0:
                break
            try_count += 1
            time.sleep(0.5)
        update_memory('[以下是战斗报告]', last, '[战斗报告结束]')
        return his

    def work_assignment():
        nonlocal menu_target
        print("=== 状态判断 ===")
        curr_msg = sys_prompt("work_assignment.txt")
        raw_img = send_screen(curr_msg)
        ok, rea, res, tool_calls = util.chat_with_stream(curr_msg, False)
        if not ok:
            print("执行失败, 重试")
            return
        work = json.loads(util.get_section(res, 'json'))
        if work['message']:
            print(work['message'])
        if work.get('error', None):
            print(f"出错了: {work['error']}")
            util.apply_push(hwnd, {'B': 1})
            return

        match work['current_status']:
            case 'talk':
                talk_agent()
            case 'mainmenu':
                menu_agent() 
            case 'tankmenu':
                menu_agent()
            case 'map':
                map_agent()
            case 'battle':
                battle_agent()
            case _:
                raise Exception(f"未知的状态: {work['current_status']}")

    while True:
        show_step()
        if move_target:
            move_agent()
            continue
        if menu_target:
            menu_agent()
            continue
        work_assignment()
    return
