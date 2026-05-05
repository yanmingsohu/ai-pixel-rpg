from ai_play_nes import util, agent, server, bilibili
import sys


def main(mode):
  match mode:
    case 'all':
      server.start_server_thread()
      bilibili.start_server_thread()
      agent.main()
    case 'agent':
       agent.main()
    case 'httpserver':
      server.start_server_thread().join()
    case 'bilibili':
      bilibili.start_server_thread().join()
      
  

if __name__ == '__main__':
  mode = 'all'
  if len(sys.argv) >= 2:
    if sys.argv[1] == '-s':
      mode = 'httpserver'
    if sys.argv[1] == '-b':
      mode = 'bilibili'
    if sys.argv[1] == '-a':
      model = 'agent'
      
  print(f"[启动] 开始游戏循环({mode})，按 Ctrl+C 退出\n")
  util.ctrl_c(lambda: main(mode))