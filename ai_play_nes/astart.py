import heapq
from .classify import detect_offset_phase, TileOp


class AStarPathfinder:
    """
    A* 寻路算法
    棋盘坐标系: 左上角 (1,1), 右下角 (WIDTH, HEIGHT)
    """

    DIRECTIONS = {
        'up':    (0, -1),
        'down':  (0,  1),
        'left':  (-1, 0),
        'right': (1,  0),
    }

    def __init__(self, width: int, height: int, last_img):
        self.WIDTH = width
        self.HEIGHT = height
        self.last_img = last_img

        self.player_x = None
        self.player_y = None
        self.target_x = None
        self.target_y = None
        self.blocks: set[tuple[int, int]] = set()
        self._log = []
        self.result = '正在准备移动'
        self.switch_screen = False
    
    def log(self, msg):
        self._log.append(msg)
        
    def get_log(self):
        return '\n'.join(self._log)

    # ──────────────────────────────────────────────
    # 设置方法
    # ──────────────────────────────────────────────

    def set_player(self, x: int, y: int):
        self.player_x = x
        self.player_y = y

    def add_block(self, x: int, y: int):
        self.blocks.add((x, y))

    def set_target(self, x: int, y: int, name):
        self.target_x = x
        self.target_y = y
        
    def add_blocks(self, t_op):
        # top = TileOp(bi)
        for i in range(self.WIDTH * self.HEIGHT):
            x, y = t_op.getCoor(i)
            if t_op.isBlock(x, y):
                self.add_block(x, y)
                # print("a* block", i, x, y)
          

    # ──────────────────────────────────────────────
    # 内部工具
    # ──────────────────────────────────────────────

    def _is_valid(self, x: int, y: int) -> bool:
        return (1 <= x <= self.WIDTH and
                1 <= y <= self.HEIGHT and
                (x, y) not in self.blocks)

    def _heuristic(self, x: int, y: int) -> int:
        """曼哈顿距离"""
        return abs(x - self.target_x) + abs(y - self.target_y)

    def _distance(self, x: int, y: int) -> int:
        """与目标的曼哈顿距离"""
        return abs(x - self.target_x) + abs(y - self.target_y)

    def _direction_to(self, fx: int, fy: int, tx: int, ty: int) -> str:
        """计算从 (fx,fy) 朝向 (tx,ty) 需要面向的方向"""
        dx = tx - fx
        dy = ty - fy
        if abs(dx) >= abs(dy):
            return 'right' if dx > 0 else 'left'
        else:
            return 'down' if dy > 0 else 'up'

    # ──────────────────────────────────────────────
    # A* 路径规划
    # ──────────────────────────────────────────────

    def _find_path(self) -> list[tuple[int, int]] | None:
        """
        返回从玩家当前位置到目标的路径（含起点，不含终点）。
        如果目标相邻则路径只需走到相邻格。
        无路可走返回 None。
        """
        start = (self.player_x, self.player_y)
        goal  = (self.target_x, self.target_y)

        # 目标本身可能是障碍/不可走格，只需走到相邻格即可
        def is_goal_adjacent(x, y):
            return self._distance(x, y) == 1

        # 如果已经相邻，无需移动
        if is_goal_adjacent(*start):
            return [start]

        # (f, g, x, y)
        open_heap: list[tuple[int, int, int, int]] = []
        heapq.heappush(open_heap, (self._heuristic(*start), 0, *start))

        came_from: dict[tuple, tuple | None] = {start: None}
        g_score: dict[tuple, int] = {start: 0}

        while open_heap:
            _, g, cx, cy = heapq.heappop(open_heap)

            if is_goal_adjacent(cx, cy):
                # 回溯路径
                path = []
                node = (cx, cy)
                while node is not None:
                    path.append(node)
                    node = came_from[node]
                path.reverse()
                return path

            if g > g_score.get((cx, cy), float('inf')):
                continue  # 过时节点

            for dx, dy in self.DIRECTIONS.values():
                nx, ny = cx + dx, cy + dy
                if not self._is_valid(nx, ny):
                    continue
                ng = g + 1
                if ng < g_score.get((nx, ny), float('inf')):
                    g_score[(nx, ny)] = ng
                    came_from[(nx, ny)] = (cx, cy)
                    f = ng + self._heuristic(nx, ny)
                    heapq.heappush(open_heap, (f, ng, nx, ny))

        return None  # 无路可走

    # ──────────────────────────────────────────────
    # 屏幕变化检测
    # ──────────────────────────────────────────────

    def _get_change(self, new_img) -> tuple[int, int] | None:
        """
        对比前后截图，返回玩家在棋盘上的新坐标。
        如果画面剧烈变化（进入新场景）返回 None。
        """
        if self.last_img.size != new_img.size:
            raise ValueError("图像尺寸不一致")

        response, px_x, px_y = detect_offset_phase(self.last_img, new_img)

        if response < 0.1:
            # 画面剧烈变化，进入了新场景
            self.log("检测到场景切换")
            self.last_img = new_img
            return None

        if px_x == 0 and px_y == 0:
            # 画面没有变化
            self.last_img = new_img
            return self.player_x, self.player_y

        w, h = self.last_img.size
        cell_w = w / self.WIDTH
        cell_h = h / self.HEIGHT

        # 像素偏移 → 棋盘格偏移
        grid_dx = -int(round(px_x / cell_w))
        grid_dy = -int(round(px_y / cell_h))

        new_x = self.player_x + grid_dx
        new_y = self.player_y + grid_dy

        self.last_img = new_img
        return new_x, new_y

    # ──────────────────────────────────────────────
    # 主控循环
    # ──────────────────────────────────────────────

    def go(self, walk, get_new_img, report_block) -> bool:
        """
        walk(direction, steps): 向某方向移动/转向
        get_new_img():          返回最新截图
        返回 True  → 到达目标（或相邻且朝向正确）
        返回 False → 无路可走
        """
        if self.player_x is None or self.target_x is None:
            raise RuntimeError("请先调用 set_player() 和 set_target()")

        while True:
            dist = self._distance(self.player_x, self.player_y)

            # ── 已经与目标重叠 ──
            if dist == 0:
                self.log("已到达目标")
                self.result = "已到达目标地点"
                return True

            # ── 已与目标相邻 ──
            if dist == 1:
                facing = self._direction_to(
                    self.player_x, self.player_y,
                    self.target_x, self.target_y
                )
                self.log(f"相邻目标，转向 {facing}")
                walk(facing, 1)  
                self.result = "在目标旁边，面向目标"
                return True

            # ── 规划路径 ──
            path = self._find_path()
            if path is None or len(path) < 2:
                self.log("无路可走")
                self.result = "无路可走"
                return False

            # 取下一步
            next_x, next_y = path[1]
            dx = next_x - self.player_x
            dy = next_y - self.player_y

            direction = None
            for name, (ddx, ddy) in self.DIRECTIONS.items():
                if ddx == dx and ddy == dy:
                    direction = name
                    break

            self.log(f"移动 {direction}  "
                  f"({self.player_x},{self.player_y}) → ({next_x},{next_y})")

            walk(direction, 1)

            # ── 截图验证是否真的移动了 ──
            result = self._get_change(get_new_img())
            if result is None:
                # 场景切换，终止
                self.log("场景切换，停止寻路")
                self.result = "检测到场景切换，移动终止"
                self.switch_screen = True
                return False

            real_x, real_y = result
            if (real_x, real_y) == (next_x, next_y):
                # 更新玩家位置
                self.player_x = real_x
                self.player_y = real_y
            else:
                # 位置未变，说明这个方向被阻挡
                self.log(f"({next_x},{next_y}) 无法进入，标记为障碍")
                self.add_block(next_x, next_y)
                report_block(next_x, next_y)
                # 重新规划（下次循环）
                