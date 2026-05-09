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
from . import dtypes as D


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
    decision_memory = talk.Memory('decision')
    tiles = classify.Classify('d.tiles', pic_agent, (16, 16))
    maps = gt.DynGraphTracking(gt.Config(
        gray=True, dir="d.maps", scale=0.2
    ))
    mr = classify.MapResource('d.maps')
    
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
        
    def send_target_pic_parse_targets(curr_msg, target):
        raw_img = util.shot_screen(hwnd)
        _, block_inf, _ = tiles.report_blocks(pixel.split_blocks(raw_img))
        to = classify.TileOp(block_inf, tiles)
        for i, t in enumerate(target):
            x, y, name = t
            _, tname = to.getName(x, y)
            img = to.getImg(x, y)
            send_image(curr_msg, img, f'你的目标[{tname}]图像')
            gui.showPic(img, i*40, 530, 4)
        return raw_img, block_inf
    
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
        block_msg, block_inf, _ = tiles.report_blocks(blocksimg)
        if block_msg:
            current_messages.append({
                "role": "user",
                "content": f"图像块信息(x,y):{block_msg}",
            })
            log('图像块信息:', block_msg)
        return blocksimg, block_inf
    
    def fix_error_agent(curr_msg, data, err, _class, section, tool=False):
        while err != None:
            log(err)
            curr_msg.user_talk(f"出错了, 根据错误内容修正输出, {err}")
            res, _ = curr_msg.chat_stream(tool)
            data, err = util.make_obj_from_yaml(_class, res, section)
        return data

    def perception_agent():
        print("=== 感知周围环境 ===")
        raw_img = util.shot_screen(hwnd)
        map_id, map_name = maps.ask_expand(raw_img)
        map_note = maps.getNote(map_id)
        img = raw_img.copy()
        block_msg, block_inf, block_coor = \
            tiles.report_blocks(pixel.split_blocks(raw_img))
        tiles.mark_block(raw_img, block_inf)
        # pixel.draw_coordinate(img)
        img = pixel.add_grid(img)
        tiles.mark_block(img, block_inf)
        gui.showPic(img)
        
        curr_msg = talk.Chat("perception")
        send_image(curr_msg, img, "以上是当前游戏画面")
        curr_msg.send_map_info(map_id, map_name, map_note)
        if block_msg:
            log(block_msg)
            curr_msg.user_talk(f"图像块信息(x,y):{block_msg}")
        res, _ = curr_msg.chat_stream()
        map_status, err = util.make_obj_from_yaml(D.MapState, res, 'yaml')
        map_status = fix_error_agent(
            curr_msg, map_status, err, D.MapState, 'yaml')
        map_status.map_id = map_id
        maps.save_change()
        map_status.filter_invaild(block_coor)
        return map_status

    def decision_agent(map_status):
        print("=== 制定决策 ===")
        curr_msg = talk.Chat("decision")
        decision_memory.start_recalling(curr_msg)
        curr_msg.send_section(
            "你周围的最新情况", 'yaml', util.obj_to_yaml(map_status))
        res, _ = curr_msg.chat_stream()
        deci_res, err = util.make_obj_from_yaml(D.DecisionResult, res, 'yaml')
        deci_res = fix_error_agent(
            curr_msg, deci_res, err, D.DecisionResult, 'yaml')
        #决策结果汇总到地图目标信息中
        #decision_memory.remember_this('决策', res)
        if _debug:
            curr_msg.dump("decision_talk", False)
        return deci_res
    
    def make_complaints(msg):
        curr_msg = talk.Chat("complaints")
        curr_msg.user_talk(msg)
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
        log(f'内嵌python执行:{rep}/{res}')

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
        decision_memory.remember_this('收集对话结果', his)

    def menu_agent(deci_res):
        print("=== 执行动作 ===")
        curr_msg = talk.Chat("menu")
        mm = talk.MenuMap("menu_agent")
        mm.loadto(curr_msg)
        curr_msg.send_section(
            "你的目标", 'yaml', util.obj_to_yaml(deci_res))
        try_count = 1
        last_img = None
        menu_d = D.MenuData(target=deci_res.target)
        
        while True:
            curr_msg.save_point()
            raw_img = send_screen(curr_msg, grid=False, show=True)
            util.force_foreground(hwnd)
            res, _ = curr_msg.chat_stream(True)
            curr_msg.restore()
            curr_msg.assistant_talk(res)
            curr_msg.user_talk(f"操作了{try_count}次")
            if last_img:
                send_pic_diff(curr_msg, last_img, raw_img)
            last_img = raw_img
            try_count += 1
            if try_count > 15:
                curr_msg.user_talk(f"立即终止任务!")
                break
            ms, err = util.make_obj_from_yaml(D.MenuData, res, 'yaml')
            ms = fix_error_agent(
                curr_msg, ms, err, D.MenuData, 'yaml')
            if ms and ms.stop:
                break
            
        menu_d.marge(ms)
        mm.merge(menu_d.menu_map)
        decision_memory.remember_this('动作记录', res)
        if _debug:
            curr_msg.dump("menu-agent", False)
        return menu_d
    
    def move_auto(deci_res):
        print("=== 执行移动 ===")
        curr_msg = talk.Chat("move")
        move_target = [(*deci_res.target.coor, deci_res.target.name)]
        raw_img, bi = send_target_pic_parse_targets(
            curr_msg, move_target)
        maps.ask_expand(raw_img)
        
        def shot_show():
            img = util.shot_screen(hwnd)
            maps.ask_expand(img)
            # classify.move_draw_target(raw_img, img, img, move_target)
            util.force_foreground(hwnd)
            _, block_inf, _ = tiles.report_blocks(pixel.split_blocks(img))
            tiles.mark_block(img, block_inf)
            gui.showPic(img)
            return img
        
        def report_b(x, y):
            img = util.shot_screen(hwnd)
            bs = classify.make_block_setter(img, tiles)
            bs['set_b'](x, y)
            log("report block", x, y)
    
        log('target xy:', move_target)
        astar = AStarPathfinder(*cfg['coor']['screen'], raw_img)
        astar.set_player(*cfg['coor']['player'])
        astar.set_target(*move_target[0])
        # 不报告障碍, 每次都重试
        # astar.add_blocks(classify.TileOp(bi, tiles))
        util.force_foreground(hwnd)
        ok = astar.go(util.vm_walk, shot_show, report_b)
        
        if astar.switch_screen:
            mt = f"完成: 移动到目标上方进入新场景"
        else:
            mt = f'{"成功" if ok else "失败"}: {astar.result}'
        deci_res.target.action_history.append(mt)
        deci_res.target.summary = mt
        maps.save_change()
        log(astar.get_log())
        return ok
        
    # 放弃用ai移动
    def _move_agent(move_target):
        curr_msg = talk.Chat("move")
        curr_msg.user_talk(f"你的目标(忽略坐标):{move_target}")
        raw_img, ts, bi = send_target_pic_parse_targets(curr_msg, move_target)
        # curr_msg.user_talk(f"自动移动记录: {astar.get_log()}")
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
        decision_memory.remember_this('移动结果', mt)
        return mt

    def battle_agent():
        print("=== 开始战斗 ===")
        curr_msg = talk.Chat("battle")
        last = ''
        try_count = 1
        while True:
            curr_msg.save_point()
            curr_msg.assistant_talk(last)
            raw_img = send_screen(curr_msg, '这是最新的战斗画面', grid=False)
            res, _ = curr_msg.chat_stream(True)
            curr_msg.restore()
            curr_msg.user_talk(f"第{try_count}次操作")
            curr_msg.user_talk(f"继续任务")
            last = res
            if res and 'stop_battle' in res:
                break
            try_count += 1
            make_complaints(res)
            time.sleep(0.2)
        decision_memory.remember_this('战斗报告', last)
        
    def save_resource(map_s, menu_d):
        pass
    
    def load_resource(map_s):
        pass
        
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
            return

        match work['current_status']:
            case 'talk':
                talk_agent()
            case 'mainmenu':
                util.force_foreground(hwnd)
                util.apply_push(hwnd, {'B':1})
            case 'tankmenu':
                util.force_foreground(hwnd)
                util.apply_push(hwnd, {'B':1})
            case 'map':
                map_agent()
            case 'battle':
                battle_agent()
            case _:
                raise Exception(f"未知的状态: {work['current_status']}")
        return

    def map_agent():
        map_status = perception_agent()
        img = util.shot_screen(hwnd)
        mr.load(img, map_status)
        deci_res = decision_agent(map_status)
        make_complaints(decision_memory.get())
        if move_auto(deci_res):
            menu_d = menu_agent(deci_res)
            mr.save(map_status, menu_d.target)
        else:
            #TODO: 地图改变后做出地图出入关系表
            mr.save(map_status, deci_res.target)
    
    def main_loop():
        nd = None
        while True:
            decision_memory.show_step()
            work_assignment()
            
    return SimpleNamespace(**locals())
