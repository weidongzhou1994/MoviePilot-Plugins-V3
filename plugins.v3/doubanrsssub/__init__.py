"""
@Date         : 2026-11-30
@LastEditTime : 2026-11-30
@Author       : Weidong Zhou
@Function     : 
"""

import re
import time
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

from app.schemas.types import EventType, MediaSource, MediaType
from app.sdk.events import Event, eventmanager
from app.sdk.logging import logger
from app.sdk.plugin import _PluginBase
from app.utils.http import RequestUtils
from app.sdk.config import settings

# 引入我们自己的模块
from .parser import RssParser, EmbyWebhookParser
from .resolver import DoubanResolver
from .executor import SubscribeExecutor

__all__ = ["DoubanRssSub"]

class DoubanRssSub(_PluginBase):
    """解析豆瓣RSS或神医Webhook，自动识别TMDB并全季订阅。"""

    plugin_name = "豆瓣/神医全季订阅"
    plugin_desc = "接收神医Webhook订阅请求或解析豆瓣RSS，自动识别TMDB并完成全季订阅。"
    plugin_icon = "https://raw.githubusercontent.com/jxxghp/MoviePilot-Plugins/main/icons/douban.png"
    plugin_version = "1.0.0"
    plugin_author = "Weidong Zhou"
    author_url = "https://github.com/weidongzhou1994"
    plugin_config_prefix = "doubanrsssub_"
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
            import asyncio
            asyncio.create_task(self.__start_task())

    def get_state(self) -> bool:
        return self._enabled

    @staticmethod
    def get_command() -> List[Dict[str, Any]]:
        return []

    def get_api(self) -> List[Dict[str, Any]]:
        return []

    # ==========================================
    # 极度稳定的配置表单 (没有任何花哨组件)
    # ==========================================
    def get_form(self) -> Tuple[List[dict], Dict[str, Any]]:
        return [
            {
                "component": "VForm",
                "content": [
                    {
                        "component": "VRow",
                        "content": [
                            {
                                "component": "VCol",
                                "props": {"cols": 12, "md": 3},
                                "content": [
                                    {"component": "VSwitch", "props": {"model": "enabled", "label": "启用插件", "color": "primary"}}
                                ],
                            },
                            {
                                "component": "VCol",
                                "props": {"cols": 12, "md": 3},
                                "content": [
                                    {"component": "VSwitch", "props": {"model": "webhook_enabled", "label": "启用Webhook", "color": "primary"}}
                                ],
                            },
                            {
                                "component": "VCol",
                                "props": {"cols": 12, "md": 3},
                                "content": [
                                    {"component": "VSwitch", "props": {"model": "onlyonce", "label": "立即运行一次RSS", "color": "success"}}
                                ],
                            },
                            {
                                "component": "VCol",
                                "props": {"cols": 12, "md": 3},
                                "content": [
                                    {"component": "VSwitch", "props": {"model": "proxy", "label": "使用代理拉取", "color": "info"}}
                                ],
                            },
                        ],
                    },
                    {
                        "component": "VRow",
                        "content": [
                            {
                                "component": "VCol",
                                "props": {"cols": 12, "md": 12},
                                "content": [
                                    {
                                        "component": "VTextField",
                                        "props": {"model": "cron", "label": "RSS 定时执行周期 (Cron)", "placeholder": "0 8 * * *"},
                                    }
                                ],
                            }
                        ],
                    },
                    {
                        "component": "VRow",
                        "content": [
                            {
                                "component": "VCol",
                                "props": {"cols": 12},
                                "content": [
                                    {
                                        "component": "VTextarea",
                                        "props": {"model": "rss_addrs", "label": "豆瓣 RSS 地址 (每行一个)", "rows": 5, "placeholder": "https://rsshub.app/douban/list/movie_top250"},
                                    }
                                ],
                            }
                        ],
                    },
                    {
                        "component": "VRow",
                        "content": [
                            {
                                "component": "VCol",
                                "props": {"cols": 12},
                                "content": [
                                    {
                                        "component": "VAlert",
                                        "props": {
                                            "type": "info",
                                            "variant": "tonal",
                                            "text": "在 Emby 神医助手中配置 Webhook，请求内容类型设为 multipart/form-data，地址填 MoviePilot 的 /api/v1/webhook。",
                                        },
                                    }
                                ],
                            }
                        ],
                    },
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

    # ==========================================
    # 极度稳定的历史页面 (纯 VTable)
    # ==========================================
    def get_page(self) -> List[dict]:
        if not self._history:
            return [
                {
                    "component": "VAlert",
                    "props": {"type": "info", "variant": "tonal", "text": "暂无事件记录。"},
                }
            ]

        rows = []
        for entry in reversed(self._history):
            rows.append({
                "component": "tr",
                "content": [
                    {"component": "td", "props": {"class": "text-start ps-4"}, "text": str(entry.get("time") or "")},
                    {"component": "td", "props": {"class": "text-start ps-4"}, "text": str(entry.get("title") or "")},
                    {"component": "td", "props": {"class": "text-start ps-4"}, "text": str(entry.get("source") or "")},
                    {"component": "td", "props": {"class": "text-start ps-4"}, "text": str(entry.get("username") or "")},
                    {"component": "td", "props": {"class": "text-start ps-4"}, "text": str(entry.get("status") or "")},
                ],
            })

        return [
            {
                "component": "VCard",
                "props": {"variant": "tonal"},
                "content": [
                    {"component": "VCardTitle", "text": "最近处理记录"},
                    {
                        "component": "VCardText",
                        "content": [
                            {
                                "component": "VTable",
                                "props": {"hover": True},
                                "content": [
                                    {
                                        "component": "thead",
                                        "content": [
                                            {
                                                "component": "tr",
                                                "content": [
                                                    {"component": "th", "props": {"class": "text-start ps-4"}, "text": "时间"},
                                                    {"component": "th", "props": {"class": "text-start ps-4"}, "text": "标题"},
                                                    {"component": "th", "props": {"class": "text-start ps-4"}, "text": "来源"},
                                                    {"component": "th", "props": {"class": "text-start ps-4"}, "text": "用户"},
                                                    {"component": "th", "props": {"class": "text-start ps-4"}, "text": "结果"},
                                                ],
                                            }
                                        ],
                                    },
                                    {"component": "tbody", "content": rows},
                                ],
                            }
                        ],
                    },
                ],
            }
        ]

    def stop_service(self) -> None:
        pass

    # ==========================================
    # 核心逻辑
    # ==========================================
    def get_service(self) -> List[Dict[str, Any]]:
        if self._enabled and self._cron:
            return [{"id": "DoubanRssSub", "name": "豆瓣RSS全季订阅", "trigger": self._cron, "func": self.__start_task, "kwargs": {}}]
        return []

    def __get_config(self):
        return {
            "enabled": self._enabled, 
            "webhook_enabled": self._webhook_enabled, 
            "cron": self._cron, 
            "onlyonce": self._onlyonce,
            "proxy": self._proxy, 
            "rss_addrs": "\n".join(self._rss_addrs)
        }

    async def __start_task(self):
        if not self._rss_addrs: 
            return
        logger.info("开始执行豆瓣 RSS 订阅任务")
        
        for addr in self._rss_addrs:
            try:
                res = RequestUtils(proxies=settings.PROXY if self._proxy else None).get_res(addr)
                if not res: 
                    continue
                
                requests = RssParser.parse(res.text)
                for req in requests:
                    await self._process_request_task(req, source="RSS榜单")
            except Exception as e:
                logger.error(f"处理 RSS 地址 {addr} 时发生异常: {e}")

    @eventmanager.register(EventType.WebhookMessage)
    async def on_webhook(self, event: Event) -> None:
        """处理媒体服务器 Webhook 并筛选 library.subscribe 事件。"""
        if not self._enabled or not self._webhook_enabled:
            return

        info = getattr(event, "event_data", None)
        raw = getattr(info, "json_object", None) or {}
        if not isinstance(raw, dict):
            return
        
        # 利用我们写好的 EmbyWebhookParser 解析
        req = EmbyWebhookParser.parse(raw)
        if not req:
            return

        logger.info(f"收到专属Webhook订阅请求: {req.title} (用户: {req.username})")
        import asyncio
        asyncio.create_task(self._process_request_task(req, source="神医请求"))

    async def _process_request_task(self, req, source: str):
        """统一的处理流：识别 -> 执行 -> 记历史"""
        resolver = DoubanResolver()
        executor = SubscribeExecutor()
        try:
            tmdbinfo = resolver.resolve(req)
            status = await executor.execute(tmdbinfo, req)
            self._record_event(req, source, status)
            logger.info(f"[{source}] {req.title} 处理完成: {status}")
        except Exception as e:
            logger.error(f"处理 {req.title} 异常: {e}")
            self._record_event(req, source, f"异常: {str(e)}")

    def _record_event(self, req, source: str, status: str) -> None:
        """记录历史"""
        entry = {
            "time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "title": getattr(req, 'title', '未知'),
            "source": source,
            "username": getattr(req, 'username', '未知用户'),
            "status": status,
        }
        self._history.append(entry)
        self._history = self._history[-100:]
        try:
            self.save_data("history", self._history)
        except Exception as error:
            logger.error(f"保存历史记录失败：{error}")