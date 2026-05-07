from pydantic import BaseModel, Field
from typing import List, Optional, Any, Dict


class Target(BaseModel):
  coor: List[int] # [x, y]
  id: str
  name: Optional[str] = None
  desc: List[str] = Field(default_factory=list)
  action_history: List[Dict] = Field(default_factory=list)
  mission: List[str] = Field(default_factory=list)


class OtherPoint(BaseModel):
  coor: List[int] # [x, y]
  note: str


# 结构修改要与 map_state.yaml 同步
class MapState(BaseModel):
  map_id: int
  map_name: str
  map_desc: List[str]
  status: str
  target: List[Target] = Field(default_factory=list)
  other: List[OtherPoint] = Field(default_factory=list)
  
  
class DeciSummary(BaseModel):
  long_goals: str
  shot_goals: str


class DecisionResult(BaseModel):