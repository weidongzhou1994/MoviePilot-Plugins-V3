"""
@Date         : 2026-11-30
@LastEditTime : 2026-11-30
@Author       : Weidong Zhou
@Function     : 
"""

from typing import Any, Dict, List, Optional, Tuple
from app.sdk.plugin import _PluginBase
from app.sdk.logging import logger

class DoubanRssSub(_PluginBase):
    # ========== 插件元数据（必须） ==========
    plugin_name = "豆瓣/神医全季订阅"
    plugin_desc = "第二步：验证符合V3规范的最小骨架"
    plugin_icon = "https://raw.githubusercontent.com/jxxghp/MoviePilot-Plugins/main/icons/douban.png"
    plugin_version = "0.0.2"
    plugin_author = "Weidong Zhou"
    author_url = "https://github.com/weidongzhou1994"
    plugin_config_prefix = "doubanrsssub_"
    plugin_order = 50
    auth_level = 1

    _enabled = False

    def init_plugin(self, config: Optional[Dict[str, Any]] = None) -> None:
        """读取配置并初始化插件状态。"""
        config = config or {}
        self._enabled = bool(config.get("enabled"))
        logger.info(f"DoubanRssSub 初始化，启用状态: {self._enabled}")

    def get_state(self) -> bool:
        """返回插件是否启用。"""
        return self._enabled

    # ========== 以下两个方法是V3强制要求实现的 ==========
    def get_api(self) -> List[Dict[str, Any]]:
        """返回动态 API 声明；没有则返回空列表。"""
        return []

    @staticmethod
    def get_command() -> List[Dict[str, Any]]:
        """返回远程命令声明；没有则返回空列表。"""
        return []

    def get_form(self) -> Tuple[List[dict], Dict[str, Any]]:
        """返回配置页面 JSON 和默认配置模型。"""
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
                                            "label": "启用插件（第二步测试）",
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
        """返回详情页面 JSON。"""
        return [
            {"component": "div", "props": {"class": "text-center pa-4"}, "text": "插件详情页加载成功！"}
        ]

    def stop_service(self) -> None:
        """停止插件后台服务。"""
        pass