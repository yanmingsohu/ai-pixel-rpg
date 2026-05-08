from pydantic import BaseModel, Field
from typing import List, Optional, Any, Dict
from abc import ABC, abstractmethod
from . import util


class CoorGetter(ABC):
  @abstractmethod
  def get_coor(self) -> tuple[int, int]:
      pass
      

class Target(BaseModel, CoorGetter):
  id: str
  coor: List[int] = [0, 0] # [x, y]
  name: Optional[str] = None
  desc: List[str] = []
  action_history: List[str] = []
  mission: List[str] = []
  summary: str = ''
  
  def get_coor(self) -> tuple[int, int]:
    return (self.coor[0], self.coor[1])


class OtherPoint(BaseModel):
  coor: List[int] = [0, 0] # [x, y]
  note: str
  
  def get_coor(self) -> tuple[int, int]:
    return (self.coor[0], self.coor[1])


# 结构修改要与 map_state.yaml 同步
class MapState(BaseModel):
  map_id: int
  map_name: str
  map_desc: List[str]
  status: str
  target: List[Target] = []
  other: List[OtherPoint] = [] # 可以有推断坐标
  
  def filter_invaild(self, coors):
    self.target = util.filter_inplace_by_positions(self.target, coors)
      
  
class DeciSummary(BaseModel):
  long_goals: List[str]
  shot_goals: List[str]


class DecisionResult(BaseModel):
  summary: DeciSummary
  target: Target
  
  
class MenuData(BaseModel):
  success: bool = False
  stop: bool = False
  summary: str = ''
  menu_map: Any = {}
  target: Target = None
  
  def marge(self, other: 'MenuData'):
    if not other:
      return
    self.success = other.success
    self.stop = other.stop
    if isinstance(other.menu_map, dict):
      self.menu_map |= other.menu_map
    if other.summary:
      self.summary = other.summary  
    if other.target:
      t = other.target
      if t.action_history:
        self.target.action_history += t.action_history
      if t.mission:
        self.target.mission += t.mission
      if t.summary:
        self.target.summary = t.summary
      
    
      
    