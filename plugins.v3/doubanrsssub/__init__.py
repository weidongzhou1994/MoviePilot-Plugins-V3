"""
@Date         : 2026-11-30
@LastEditTime : 2026-11-30
@Author       : Weidong Zhou
@Function     : 
"""

from typing import Any, Dict, List, Optional, Tuple
from app.sdk.plugin import _PluginBase

class DoubanRssSub(_PluginBase):
    plugin_name = "豆瓣/神医全季订阅"
    plugin_desc = "第一步：测试插件能否正常加载"
    plugin_icon = "https://raw.githubusercontent.com/jxxghp/MoviePilot-Plugins/main/icons/douban.png"
    plugin_version = "1.0.0"
    plugin_author = "Weidong Zhou"
    author_url = "https://github.com/weidongzhou1994"
    plugin_config_prefix = "doubanrsssub_"
    plugin_order = 50
    auth_level = 1

    _enabled = False

    def init_plugin(self, config: Optional[Dict[str, Any]] = None) -> None:
        config = config or {}
        self._enabled = bool(config.get("enabled"))

    def get_state(self) -> bool:
        return self._enabled

    @staticmethod
    def get_command() -> List[Dict[str, Any]]:
        # 修复你刚才的报错：V3 必须实现这个方法
        return []

    def get_api(self) -> List[Dict[str, Any]]:
        # 修复你刚才的报错：V3 必须实现这个方法
        return []

    def get_form(self) -> Tuple[List[dict], Dict[str, Any]]:
        # 先给一个最简单的表单，只包含一个开关
        return [
            {
                "component": "VForm",
                "content": [
                    {
                        "component": "VRow",
                        "content": [
                            {
                                "component": "VCol",
                                "props": {"cols": 12},
                                "content": [
                                    {
                                        "component": "VSwitch",
                                        "props": {
                                            "model": "enabled",
                                            "label": "启用插件（第一步测试）",
                                            "color": "primary"
                                        }
                                    }
                                ]
                            }
                        ]
                    }
                ]
            }
        ], {"enabled": False}

    def get_page(self) -> List[dict]:
        return [{"component": "div", "text": "插件加载成功！"}]

    def stop_service(self) -> None:
        pass