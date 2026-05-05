# AI 玩NES上的游戏<重装机兵>

修改配置文件, config.yaml -> window_title 是模拟器标题名前缀,
模拟器窗口必须是游戏分辨率的整数倍

`call venv\Scripts\activate`
`python main.py`

智能体会把图块输出到tiles目录, 查看其中的图块在 tile_name_map.yaml 文件中做标注.
只标注: 
  1. 门楼梯, npc
  2. 障碍物


# 备注

如果智能体'看不到'最新的消息或行为怪异, 通常是消息顺序错误,
应该把历史先发送, 然后发送最新的消息.

https://hub.vroid.com/en/characters/8344044747381450392/models/3537368553269647455

https://www.fghrsh.net/
https://github.com/fghrsh/live2d_demo


# 待做列表

*. 利用模型说话
*. 游戏中吐槽
*. 对接B站