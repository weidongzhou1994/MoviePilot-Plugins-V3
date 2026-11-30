"""
@Date         : 2026-11-30
@LastEditTime : 2026-12-01
@Author       : Weidong Zhou
@Function     : 
"""
"""
@Date         : 2026-12-01
@Author       : Weidong Zhou
@Function     : RSSHub / 神医 Webhook 全季订阅插件
"""

import asyncio
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

from app.chain.subscribe import SubscribeChain
from app.schemas.types import EventType, MediaSource, MediaType
from app.sdk.events import Event, eventmanager
from app.sdk.logging import logger
from app.sdk.plugin import _PluginBase
from app.utils.http import RequestUtils

# 引入我们之前写好的子模块（如果这里报错，说明子模块代码有问题）
try:
    from .parser import RssParser, EmbyWebhookParser
    from .resolver import DoubanResolver
    from .executor import SubscribeExecutor
except ImportError as e:
    logger.error(f"RssHubSub 子模块导入失败，请检查 parser/resolver/executor 文件: {e}")


class RssHubSub(_PluginBase):
    """RSSHub 及 Webhook 订阅插件。"""
    
    plugin_name = "RssHub 订阅"
    plugin_desc = "解析 RssHub RSS 榜单或 Webhook 订阅请求，自动识别 TMDB 并完成全季订阅。"
    plugin_icon = "https://raw.githubusercontent.com/jxxghp/MoviePilot-Plugins/main/icons/douban.png"
    plugin_version = "0.0.3"
    plugin_author = "Weidong Zhou"
    author_url = "https://github.com/weidongzhou1994"
    plugin_config_prefix = "rsshubsub_"
    plugin_order = 50
    auth_level = 1

    _enabled = False
    _webhook_enabled = False
    _cron = ""
    _rss_addrs = []
    _proxy = False
    _onlyonce = False
    _history: List[Dict[str, Any]] = []

    def init_plugin(self, config: Optional[Dict[str, Any]] = None) -> None:
        """读取配置并建立本次运行所需状态。"""
        self.stop_service()
        config = config or {}
        self._enabled = bool(config.get("enabled"))
        self._webhook_enabled = bool(config.get("webhook_enabled"))
        self._cron = config.get("cron", "0 8 * * *")
        self._proxy = bool(config.get("proxy", False))
        self._onlyonce = bool(config.get("onlyonce", False))
        
        raw_addrs = config.get("rss_addrs", "")
        self._rss_addrs = [line.strip() for line in raw_addrs.split("\n") if line.strip()]
        
        history = self.get_data("history")
        self._history = history if isinstance(history, list) else []
        
        if self._enabled and self._onlyonce:
            self._onlyonce = False
            self.update_config(self.__get_config())
            asyncio.create_task(self.__start_task())

    def get_state(self) -> bool:
        """返回插件当前是否启用。"""
        return self._enabled

    @staticmethod
    def get_command() -> List[Dict[str, Any]]:
        return []

    def get_api(self) -> List[Dict[str, Any]]:
        return []

    def get_form(self) -> Tuple[List[dict], Dict[str, Any]]:
        """返回配置页面和默认配置。"""
        webhook_path = "/api/v1/webhook"

        return [
            {
                "component": "VForm",
                "content": [
                    # 顶部开关
                    {
                        "component": "VRow",
                        "content": [
                            {"component": "VCol", "props": {"cols": 12, "md": 3}, "content": [{"component": "VSwitch", "props": {"model": "enabled", "label": "启用插件"}}]},
                            {"component": "VCol", "props": {"cols": 12, "md": 3}, "content": [{"component": "VSwitch", "props": {"model": "webhook_enabled", "label": "启用Webhook"}}]},
                            {"component": "VCol", "props": {"cols": 12, "md": 3}, "content": [{"component": "VSwitch", "props": {"model": "onlyonce", "label": "立即运行一次"}}]},
                            {"component": "VCol", "props": {"cols": 12, "md": 3}, "content": [{"component": "VSwitch", "props": {"model": "proxy", "label": "使用代理"}}]},
                        ],
                    },
                    # 定时周期
                    {
                        "component": "VRow",
                        "content": [
                            {"component": "VCol", "props": {"cols": 12}, "content": [
                                {"component": "VTextField", "props": {"model": "cron", "label": "执行周期 (Cron)", "placeholder": "0 8 * * *"}}
                            ]}
                        ],
                    },
                    # RSS 输入
                    {
                        "component": "VRow",
                        "content": [
                            {"component": "VCol", "props": {"cols": 12}, "content": [
                                {"component": "VTextarea", "props": {"model": "rss_addrs", "label": "RSS 地址 (每行一个)", "rows": 5, "placeholder": "https://rsshub.app/douban/list/movie_top250"}}
                            ]}
                        ],
                    },
                    # 底部提示
                    {
                        "component": "VRow",
                        "content": [
                            {"component": "VCol", "props": {"cols": 12}, "content": [
                                {"component": "VAlert", "props": {"type": "info", "variant": "tonal", "text": f"Webhook 配置：请在 Emby 中填写 MoviePilot 地址 + {webhook_path}，类型 multipart/form-data"}}
                            ]}
                        ],
                    }
                ],
            }
        ], {
            "enabled": False,
            "webhook_enabled": False,
            "onlyonce": False,
            "proxy": False,
            "cron": "0 8 * * *",
            "rss_addrs": "",
        }

    def get_page(self) -> List[dict]:
        """返回插件详情页。目前只显示一个简单的测试文本。"""
        return [
            {
                "component": "VAlert",
                "props": {
                    "type": "success",
                    "variant": "tonal",
                    "text": f"配置界面已加载！目前插件状态：{'已启用' if self._enabled else '未启用'}。等待下一步接入业务逻辑。",
                },
            }
        ]

    def stop_service(self) -> None:
        pass

    def get_service(self) -> List[Dict[str, Any]]:
        """注册定时任务。"""
        if self._enabled and self._cron:
            return [{"id": "RssHubSub", "name": "RssHub订阅", "trigger": self._cron, "func": self.__start_task, "kwargs": {}}]
        return []

    def __get_config(self):
        """保存配置。"""
        return {
            "enabled": self._enabled, 
            "webhook_enabled": self._webhook_enabled, 
            "cron": self._cron, 
            "onlyonce": self._onlyonce, 
            "proxy": self._proxy, 
            "rss_addrs": "\n".join(self._rss_addrs)
        }

    async def __start_task(self):
        """定时任务入口。"""
        if not self._rss_addrs: 
            return
        logger.info("RssHubSub 开始执行 RSS 订阅任务...")
        # 此处暂时留空，下一步接入