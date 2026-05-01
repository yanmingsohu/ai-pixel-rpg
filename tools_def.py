# 工具定义（OpenAI function calling 格式）
TOOLS = [
  
    {
        "type": "function",
        "function": {
            "name": "push",
            "description": "控制NES手柄按键。每个参数对应一个按键。",
            "parameters": {
                "type": "object",
                "properties": {
                    "up":     {"type": "integer", "description": "上: 1按一下,≥2按多下,-1按住,0松开,-2连按"},
                    "down":   {"type": "integer", "description": "下"},
                    "left":   {"type": "integer", "description": "左"},
                    "right":  {"type": "integer", "description": "右"},
                    "A":      {"type": "integer", "description": "A键"},
                    "B":      {"type": "integer", "description": "B键"},
                    "start":  {"type": "integer", "description": "Start键"},
                    "select": {"type": "integer", "description": "Select键"},
                },
                "required": []
            }
        }
    },

    {
        "type": "function",
        "function": {
            "name": "walk",
            "description": "控制人物向指定方向移动指定步数，或在菜单中移动光标",
            "parameters": {
                "type": "object",
                "properties": {
                    "direction": {
                        "type": "string",
                        "enum": ["up", "down", "left", "right"],
                        "description": "移动方向"
                    },
                    "steps": {
                        "type": "integer",
                        "minimum": 1,
                        "description": "移动步数(1表示1格)"
                    }
                },
                "required": ["direction", "steps"]
            }
        }
    }

]