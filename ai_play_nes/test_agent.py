from . import agent
import sys
import os

if len(sys.argv) < 2:
  print("need 1 param")
  quit()
  
a = agent.main()
a.open_debug()

match(sys.argv[1]):
  case '1':
    a.perception_agent()
    
print("success, quit")