from pathlib import Path
from openai import OpenAI
import time
import re
import json
import yaml
from types import SimpleNamespace
from . import util
from . import classify
from . import gui
from . import talk
from . import server
from . import pixel
from .astart import AStarPathfinder
from . import graph_tracking as gt


memory_file = "memory.txt"
cfg = util.load_conf()
window_title = cfg.get('window_title')
MODEL = cfg.get('MODEL')
# 记忆压缩阈值 (约32k字符)
MEMORY_MAX_CHARS = 15000
TalkType = server.TalkType


def pic_agent(img, scene=None):
    gui.showPic(img)
    curr_msg = talk.Chat('pic')
    if scene:
        curr_msg.append(talk.create_image_msg(scene, "这是物体所在的环境"))
        gui.showPic(scene, 50)
    curr_msg.append(talk.create_image_msg(img, "这是你要分辨的物体"))
    r = util.chat(curr_msg)
    w = util.get_section(r, 'what')
    if 'unknow' in w:
        print('\t未知物体')
        return None
    print(f"\t识别到 {w}")
    return w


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

    _debug = False
    # 记忆字符串（纯文本，逐步追加AI的操作描述）
    memory = talk.Memory('decision')
    # perception_mem = talk.Memory("perception", 5000)
    tiles = classify.Classify('d.tiles', pic_agent, (16, 16))
    interest = classify.Classify('d.interest', pic_agent, (16, 16))
    maps = gt.DynGraphTracking(gt.Config(
        gray=True, dir="d.maps", scale=0.2
    ))
    
    def log(*args, **kwargs):
        if _debug:
            print(*args, **kwargs)
            
    def open_debug():
        nonlocal _debug
        _debug = True
    
    def send_image(curr_msg, img, msg):
        curr_msg.append(talk.create_image_msg(img, msg))

    def send_screen(curr_msg, pic_msg='以上是当前游戏画面', show=False, grid=True):
        raw_img = util.shot_screen(hwnd)
        img = raw_img.copy()
        if grid:
            img = pixel.add_grid(img)
        send_image(curr_msg, img, pic_msg)
        if show:
            gui.showPic(img)
        return raw_img

    def send_pic_diff(current_messages, a, b):
        diff = pixel.image_diff(a, b) *100
        msg = f"最新状态: 对比上一次的画面变动率{diff:.1f}%"
        log(msg)
        current_messages.append({
            "role": "user",
            "content": msg,
        })
        
    def send_target_pic_parse_targets(curr_msg, move_target):
        raw_img = util.shot_screen(hwnd)
        _, block_inf = tiles.report_blocks(pixel.split_blocks(raw_img))
        to = classify.TileOp(block_inf, tiles)
        ts = util.parse_target(move_target)
        for i, t in enumerate(ts):
            x, y, name = t
            _, tname = to.getName(x, y)
            img = to.getImg(x, y)
            send_image(curr_msg, img, f'你的目标[{tname}]图像')
            gui.showPic(img, i*40, 530, 4)
        return raw_img, ts, block_inf
    
    def send_mark_screen(curr_msg, last_raw_img, ts):
        new_raw_img = util.shot_screen(hwnd)
        vm_ext = classify.make_block_setter(new_raw_img, tiles)
        new_img = new_raw_img.copy()
        tiles.mark_block(new_img, vm_ext['block_inf'])
        changemsg = classify.move_draw_target(last_raw_img, new_raw_img, new_img, ts)
        pixel.add_grid(new_img)
        new_img = pixel.blackening(new_img, ts)
        gui.showPic(new_img)
        send_image(curr_msg, new_img, f'这是最新图像,{changemsg}')
        send_pic_diff(curr_msg, last_raw_img, new_raw_img)
        if changemsg:
            print(changemsg)
        return new_raw_img, new_img, vm_ext

    def report_block(raw_img, current_messages):
        blocksimg = pixel.split_blocks(raw_img)
        block_msg, block_inf = tiles.report_blocks(blocksimg)
        if block_msg:
            current_messages.append({
                "role": "user",
                "content": f"图像块信息(x,y):{block_msg}",
            })
            log('图像块信息:', block_msg)
        return blocksimg, block_inf

    def perception_agent():
        print("=== 感知周围环境 ===")
        raw_img = util.shot_screen(hwnd)
        map_id, map_name = maps.ask_expand(raw_img)
        map_note = maps.getNote(map_id)
        img = raw_img.copy()
        block_msg, block_inf = tiles.report_blocks(pixel.split_blocks(raw_img))
        tiles.mark_block(raw_img, block_inf)
        # pixel.draw_coordinate(img)
        img = pixel.add_grid(img)
        gui.showPic(img)
        
        curr_msg = talk.Chat("perception")
        send_image(curr_msg, img, "以上是当前游戏画面")
        curr_msg.send_map_info(map_id, map_name, map_note)
        if block_msg:
            log(block_msg)
            curr_msg.user_talk(f"图像块信息(x,y):{block_msg}")
        res, _ = curr_msg.chat_stream()
        map_status = util.make_obj_from_yaml(talk.MapState, res, 'yaml')
        map_status.map_id = map_id
        log(map_status)
        maps.save_change()
        return res #todo: 返回 map_status

    def decision_agent(perc_res):
        print("=== 制定决策 ===")
        curr_msg = talk.Chat("decision")
        memory.start_recalling(curr_msg)
        curr_msg.user_talk( f"你的周围最新情况:{perc_res}")
        res, _ = curr_msg.chat_stream()
        menu_target = util.get_section(res, "menu_target")
        move_target = util.get_section(res, "move_target")
        memory.remember_this('决策结果', res)
        curr_msg.assistant_talk(res)
        curr_msg.dump("decision_talk", False)
        return res, move_target, menu_target
    
    def make_complaints():
        curr_msg = talk.Chat("complaints")
        curr_msg.user_talk(memory.get())
        res = util.chat(curr_msg)
        log('吐槽', res)
        server.speaker(TalkType.SELF_TALK, res)

    def tile_agent(act_res, old_img):
        print("=== 标注目标 ===")
        curr_msg = talk.Chat("tile")
        send_image(curr_msg, old_img, "这是执行动作前的画面")
        new_img = send_screen(curr_msg, '这是执行动作后的画面')
        send_pic_diff(curr_msg, old_img, new_img)
        _, block_inf = report_block(new_img, curr_msg)
        curr_msg.assistant_talk(act_res)
        op = classify.TileOp(block_inf, tiles)
        vm_ext = {
            'set_tile': op.add,
        }
        res, rep = curr_msg.chat_stream(True, vm_ext)
        log(f'内嵌python执行:{rep}')

    def action_agent(perc_res, deci_res):
        print("=== 执行动作 ===")
        old_img = util.shot_screen(hwnd)
        curr_msg = talk.Chat("action")
        curr_msg.user_talk(f"你的周围情况:{perc_res}")
        curr_msg.user_talk(f"你的决策命令:{deci_res}")
        res, _ = curr_msg.chat_stream(True)
        tile_agent(res, old_img)
        return res

    def talk_agent():
        print("=== 收集对话 ===")
        curr_msg = talk.Chat("talk")
        try_count = 1
        his = ''
        while True:
            curr_msg.save_point()
            raw_img = send_screen(curr_msg, grid=False, show=True)
            res, _ = curr_msg.chat_stream(True)
            curr_msg.restore()
            curr_msg.assistant_talk(res)
            curr_msg.user_talk(f"操作了{try_count}次")
            his += res +'\n'
            if res.find('stop_talk') >= 0:
                break
            try_count += 1
        memory.remember_this('收集对话结果', his)

    def menu_agent(menu_target, note=None):
        print("=== 执行动作 ===")
        curr_msg = talk.Chat("menu")
        if note:
            curr_msg.user_talk(f"备注:{note}")
        mm = talk.MenuMap("menu_agent")
        mm.loadto(curr_msg)
        curr_msg.user_talk(f"你的目标是:{menu_target}")
        try_count = 1
        last_img = None
        while True:
            curr_msg.save_point()
            raw_img = send_screen(curr_msg, grid=False, show=True)
            res, _ = curr_msg.chat_stream(True)
            curr_msg.restore()
            curr_msg.assistant_talk(res)
            curr_msg.user_talk(f"操作了{try_count}次")
            mm.merge(util.get_section(res, 'menu_map'))
            if last_img:
                send_pic_diff(curr_msg, last_img, raw_img)
            if res.find("stop_menu") >= 0:
                break
            try_count += 1
            last_img = raw_img
            if try_count > 15:
                curr_msg.user_talk(f"立即终止任务!")
        mt = util.get_section(res, 'stop_menu')
        if mt.strip():
            memory.remember_this('动作执行结果', mt)
        curr_msg.dump("menu-agent", False)
    
    def move_agent(move_target):
        print("=== 执行移动 ===")
        curr_msg = talk.Chat("move")
        raw_img, ts, bi = send_target_pic_parse_targets(curr_msg, move_target)
        
        def shot_show():
            img = util.shot_screen(hwnd)
            gui.showPic(img)
            classify.move_draw_target(raw_img, img, img, ts)
            util.force_foreground(hwnd)
            return img
    
        astar = AStarPathfinder(*cfg['coor']['screen'], raw_img)
        astar.set_player(*cfg['coor']['player'])
        astar.set_target(*ts[0])
        astar.add_blocks(classify.TileOp(bi, tiles))
        if astar.go(util.vm_walk, shot_show):
            mt = f'完成目标: {move_target} 日志: {astar.get_log()}'
            memory.remember_this(f'移动结果:', mt)
            return mt
        else:
            mt = f'失败无法达到目标: {move_target}'
            memory.remember_this('移动结果', mt)
            return mt
        
    # 放弃用ai移动
    def _move_agent_real(move_target):
        curr_msg = talk.Chat("move")
        curr_msg.user_talk(f"你的目标(忽略坐标):{move_target}")
        raw_img, ts, bi = send_target_pic_parse_targets(curr_msg, move_target)
        curr_msg.user_talk(f"自动移动记录: {astar.get_log()}")
        try_count = 1
        his = ''
        last_raw_img = raw_img
        last_img = raw_img
        while True:
            curr_msg.send_distance(ts)
            curr_msg.save_point()
            new_raw_img, new_img, vm_ext = send_mark_screen(curr_msg, last_raw_img, ts)
            res, _ = util.chat_stream(True)
            curr_msg.restore()
            curr_msg.assistant_talk(res)
            curr_msg.user_talk(f"操作了{try_count}次")
            his += res
            if res.find("move_stop") >= 0:
                break
            try_count += 1
            last_raw_img = new_raw_img
            last_img = new_img
        mt = util.get_section(his, 'move_stop')
        memory.remember_this('移动结果', mt)
        return mt

    def battle_agent():
        print("=== 开始战斗 ===")
        curr_msg = talk.Chat("battle")
        last = ''
        try_count = 1
        while True:
            curr_msg.save_point()
            raw_img = send_screen(curr_msg, '这是最新的战斗画面', grid=False)
            res = curr_msg.chat_stream(True)
            curr_msg.restore()
            curr_msg.user_talk(f"第{try_count}次操作")
            curr_msg.assistant_talk(res)
            curr_msg.user_talk(f"继续任务")
            last = res
            if res.find('stop_battle') >= 0:
                break
            try_count += 1
            time.sleep(0.5)
        memory.remember_this('战斗报告', last)
        
    def work_assignment():
        print("=== 状态判断 ===")
        curr_msg = talk.Chat("work_assignment")
        raw_img = send_screen(curr_msg, grid=False)
        res, _ = curr_msg.chat_stream()
        work = json.loads(util.get_section(res, 'json'))
        if work['message']:
            log(work['message'])
        if work.get('error', None):
            log(f"出错了: {work['error']}")
            util.apply_push(hwnd, {'B': 1})
            return None

        match work['current_status']:
            case 'talk':
                talk_agent()
            case 'mainmenu':
                menu_agent('无目标') 
            case 'tankmenu':
                menu_agent('无目标')
            case 'map':
                return map_agent()
            case 'battle':
                battle_agent()
            case _:
                raise Exception(f"未知的状态: {work['current_status']}")
        return None

    def map_agent():
        perc_res = perception_agent()
        deci_res, wt, mt = decision_agent(perc_res)
        make_complaints()
        # ok, act_res = action_agent(...)
        # if not ok:
        #     log("执行失败, 重试")
        #     return
        return SimpleNamespace(move_target=wt, menu_target=mt)
    
    def main_loop():
        nd = None
        while True:
            memory.show_step()
            if nd:
                move_note = None
                if nd.move_target:
                    move_note = move_agent(nd.move_target)
                if nd.menu_target:
                    menu_agent(nd.menu_target, move_note)
            nd = work_assignment()
            
    return SimpleNamespace(**locals())
