from ai_play_nes import util, agent, server, bilibili
import sys


def main(mode):
  wait = []
  if 'b' in mode:
    t = bilibili.start_server_thread()
    wait.append(t)
  if 's' in mode:
    t = server.start_server_thread()
    wait.append(t)
  if 'a' in mode:
    a = agent.main()
    a.main_loop()
  for t in wait:
    t.join()
  
      
  

if __name__ == '__main__':
  mode = ''
  if len(sys.argv) >= 2:
    mode = sys.argv[1]
  else:
    mode = 'bsa'
      
  print(f"[启动] 开始游戏循环({mode})，按 Ctrl+C 退出\n")
  util.ctrl_c(lambda: main(mode))