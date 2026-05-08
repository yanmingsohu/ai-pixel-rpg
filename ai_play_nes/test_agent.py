from . import agent
import sys
import os
import warnings
# from pydantic import PydanticSerializationUnexpectedValue

# 将特定的 Pydantic 序列化警告升级为 Error
warnings.filterwarnings("error", category=UserWarning, message=".*Pydantic serialization warnings.*")


if len(sys.argv) < 2:
  print("need 1 param")
  quit()
  
A = agent.main()
A.open_debug()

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
    dec_s = A.decision_agent(map_s)
    A.move_auto(dec_s)
  case '5':
    map_s = A.perception_agent()
    dec_s = A.decision_agent(map_s)
    A.move_auto(dec_s)
    menu_s = A.menu_agent(dec_s)
  case '6':
    A.map_agent()
    
print("success, quit")