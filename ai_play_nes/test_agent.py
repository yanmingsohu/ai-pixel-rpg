from . import agent
from . import util
import sys
import os
import warnings
import yaml
from termcolor import colored


if len(sys.argv) < 2:
  print("need 1 param")
  quit()
  
A = agent.main()
A.open_debug()


def pobj(o):
  y = yaml.dump(o, allow_unicode=True, sort_keys=False)
  type_str = colored(str(type(o)), 'cyan')
  content_str = colored(y, 'green')
  print(f"{type_str} : {content_str}")


match(sys.argv[1]):
  case '1':
    A.perception_agent()
    
  case '2':
    map_status = A.perception_agent()
    A.decision_agent(map_status)
    
  case '3':
    A.decision_memory.show_step()
    pass
  
  case '4':
    map_s = A.perception_agent()
    img = util.shot_screen(A.hwnd)
    A.mr.load(img, map_s)
    dec_s = A.decision_agent(map_s)
    A.move_auto(dec_s)
    
  case '5':
    map_s = A.perception_agent()
    dec_s = A.decision_agent(map_s)
    A.move_auto(dec_s)
    menu_s = A.menu_agent(dec_s)
    
  case '6':
    A.map_agent()
    
  case '7':
    map_s = A.perception_agent()
    img = util.shot_screen(A.hwnd)
    A.mr.load(img, map_s)
    pobj(map_s)
    deci_res = A.decision_agent(map_s)
    
  case '8':
    A.main_loop()
    
print("success, quit")