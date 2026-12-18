from typing import Any

from app.sdk.plugin import _PluginBase


class NoticeTemplateEnhancer(_PluginBase):
    """通知模版增强插件，最小可加载版本。"""

    plugin_name = "通知模版增强"
    plugin_desc = "通知模板增强插件"
    plugin_icon = "Moviepilot_A.png"
    plugin_version = "1.0.0"
    plugin_author = "your-name"
    author_url = "https://github.com/your-name"
    plugin_config_prefix = "noticetemplateenhancer_"
    plugin_order = 50
    auth_level = 1

    _enabled = False

    def init_plugin(self, config: dict | None = None) -> None:
        config = config or {}
        self._enabled = bool(config.get("enabled"))

    def get_state(self) -> bool:
        return self._enabled

    @staticmethod
    def get_command() -> list[dict[str, Any]]:
        return []

    def get_api(self) -> list[dict[str, Any]]:
        return []

    def get_form(self) -> tuple[list[dict], dict[str, Any]]:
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
                    }
                ],
            }
        ], {"enabled": False}

    def get_page(self) -> list[dict]:
        return [
            {
                "component": "VAlert",
                "props": {
                    "type": "info",
                    "variant": "tonal",
                    "text": "通知模版增强已加载。",
                },
            }
        ]

    def stop_service(self) -> None:
        self._enabled = False