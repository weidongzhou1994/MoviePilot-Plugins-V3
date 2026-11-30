"""
@Date         : 2026-11-30
@LastEditTime : 2026-11-30
@Author       : Weidong Zhou
@Function     : 
"""

from typing import Any

from app.sdk.plugin import _PluginBase


class DoubanRssSub(_PluginBase):
    """演示 V3 插件的最小生命周期和页面接口。"""

    plugin_name = "豆瓣/神医全季订阅"
    plugin_desc = "解析豆瓣 RSS 榜单或神医 Webhook 订阅请求，自动识别 TMDB 并完成全季订阅。"
    plugin_icon = "Moviepilot_A.png"
    plugin_version = "0.0.4"
    plugin_author = "your-name"
    author_url = "https://github.com/your-name"
    plugin_config_prefix = "doubanrsssub_"
    plugin_order = 50
    auth_level = 1

    _enabled = False
    _message = "Hello MoviePilot"

    def init_plugin(self, config: dict | None = None) -> None:
        """读取配置并建立本次运行所需状态。"""
        config = config or {}
        self._enabled = bool(config.get("enabled"))
        self._message = str(config.get("message") or "Hello MoviePilot")

    def get_state(self) -> bool:
        """返回插件当前是否启用。"""
        return self._enabled

    @staticmethod
    def get_command() -> list[dict[str, Any]]:
        """当前插件不注册远程命令。"""
        return []

    def get_api(self) -> list[dict[str, Any]]:
        """当前插件不注册后端 API。"""
        return []

    def get_form(self) -> tuple[list[dict], dict[str, Any]]:
        """返回配置页面和默认配置。"""
        return [
            {
                "component": "VForm",
                "content": [
                    {
                        "component": "VSwitch",
                        "props": {
                            "model": "enabled",
                            "label": "启用插件",
                        },
                    },
                    {
                        "component": "VTextField",
                        "props": {
                            "model": "message",
                            "label": "展示文本",
                        },
                    },
                ],
            }
        ], {
            "enabled": False,
            "message": "Hello MoviePilot",
        }

    def get_page(self) -> list[dict]:
        """返回插件详情页。"""
        return [
            {
                "component": "VAlert",
                "props": {
                    "type": "info",
                    "variant": "tonal",
                    "text": self._message,
                },
            }
        ]

    def stop_service(self) -> None:
        """释放插件创建的后台资源。"""
        self._enabled = False