"""
@Date         : 2026-11-30
@LastEditTime : 2026-12-01
@Author       : Weidong Zhou
@Function     : 
"""
import asyncio
import threading
import json
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

from fastapi import Request
from apscheduler.triggers.cron import CronTrigger
from app import schemas
from app.sdk.network import RequestUtils
from app.schemas.types import EventType
from app.sdk.events import Event, eventmanager
from app.sdk.logging import logger
from app.sdk.plugin import _PluginBase

# 引入自定义业务模块
try:
    from .parser import RssParser, EmbyWebhookParser
    from .resolver import DoubanResolver
    from .executor import SubscribeExecutor
except ImportError as e:
    logger.error(f"DoubanRssSub 子模块导入失败: {e}")

class DoubanRssSub(_PluginBase):
    """豆瓣/神医全季订阅插件。"""
    
    plugin_name = "豆瓣/神医全季订阅"
    plugin_desc = "解析豆瓣 RSS 榜单或神医 Webhook 订阅请求，自动识别 TMDB 并完成全季订阅。"
    plugin_icon = "https://raw.githubusercontent.com/jxxghp/MoviePilot-Plugins/main/icons/douban.png"
    plugin_version = "0.0.6"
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
            threading.Thread(target=lambda: asyncio.run(self.__start_task())).start()

    def get_state(self) -> bool:
        return self._enabled

    @staticmethod
    def get_command() -> List[Dict[str, Any]]:
        return []

    # ==========================================
    # 注册专属 Webhook 路由
    # ==========================================
    def get_api(self) -> List[Dict[str, Any]]:
        return [
            {
                "path": "/webhook",
                "endpoint": self.api_receive_webhook,
                "methods": ["POST"],
                "summary": "专属 Webhook 接收端点"
            }
        ]

    async def api_receive_webhook(self, request: Request):
        """专属 Webhook 处理逻辑"""
        if not self._enabled or not self._webhook_enabled:
            return schemas.Response(success=False, message="未启用 Webhook")

        try:
            # 解析 multipart/form-data 里的 data 字段
            form = await request.form()
            data_str = form.get("data")
            if not data_str:
                return schemas.Response(success=False, message="缺少 data 字段")
            
            payload = json.loads(data_str)
        except Exception as e:
            logger.error(f"解析 Webhook 数据失败: {e}")
            return schemas.Response(success=False, message="数据解析失败")

        req = EmbyWebhookParser.parse(payload)
        if not req:
            return schemas.Response(success=True, message="已忽略非订阅事件")

        logger.info(f"收到专属Webhook订阅请求: {req.title} (用户: {req.username})")
        # 扔进后台异步执行
        asyncio.create_task(self._process_request_task(req, source="神医请求"))
        
        return schemas.Response(success=True, message="请求已接收")

    def get_form(self) -> Tuple[List[dict], Dict[str, Any]]:
        webhook_path = "/api/v1/plugin/doubanrsssub/webhook"

        return [
            {
                "component": "VForm",
                "content": [
                    {
                        "component": "VRow",
                        "content": [
                            {"component": "VCol", "props": {"cols": 12, "md": 3}, "content": [{"component": "VSwitch", "props": {"model": "enabled", "label": "启用插件"}}]},
                            {"component": "VCol", "props": {"cols": 12, "md": 3}, "content": [{"component": "VSwitch", "props": {"model": "webhook_enabled", "label": "启用专属Webhook"}}]},
                            {"component": "VCol", "props": {"cols": 12, "md": 3}, "content": [{"component": "VSwitch", "props": {"model": "onlyonce", "label": "立即运行一次"}}]},
                            {"component": "VCol", "props": {"cols": 12, "md": 3}, "content": [{"component": "VSwitch", "props": {"model": "proxy", "label": "使用代理"}}]},
                        ],
                    },
                    {
                        "component": "VRow",
                        "content": [
                            {"component": "VCol", "props": {"cols": 12}, "content": [
                                {"component": "VTextField", "props": {"model": "cron", "label": "执行周期 (Cron)", "placeholder": "0 8 * * *"}}
                            ]}
                        ],
                    },
                    {
                        "component": "VRow",
                        "content": [
                            {"component": "VCol", "props": {"cols": 12}, "content": [
                                {"component": "VTextarea", "props": {"model": "rss_addrs", "label": "RSS 地址 (每行一个)", "rows": 5, "placeholder": "https://rsshub.app/douban/list/movie_top250"}}
                            ]}
                        ],
                    },
                    {
                        "component": "VRow",
                        "content": [
                            {"component": "VCol", "props": {"cols": 12}, "content": [
                                {"component": "VAlert", "props": {"type": "info", "variant": "tonal", "title": "专属 Webhook 地址", "text": f"请在 Emby 中填写: http://你的MP地址:端口{webhook_path}"}}
                            ]}
                        ],
                    }
                ],
            }
        ], {
            "enabled": False, "webhook_enabled": False, "onlyonce": False, "proxy": False, "cron": "0 8 * * *", "rss_addrs": "",
        }

    def get_page(self) -> List[dict]:
        if not self._history:
            return [{"component": "VAlert", "props": {"type": "info", "variant": "tonal", "text": "暂无订阅历史记录"}}]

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

        return [{
            "component": "VCard",
            "props": {"variant": "tonal"},
            "content": [
                {"component": "VCardTitle", "text": "最近处理记录"},
                {"component": "VCardText", "content": [{
                    "component": "VTable",
                    "props": {"hover": True},
                    "content": [
                        {"component": "thead", "content": [{"component": "tr", "content": [
                            {"component": "th", "props": {"class": "text-start ps-4"}, "text": "时间"}, 
                            {"component": "th", "props": {"class": "text-start ps-4"}, "text": "标题"}, 
                            {"component": "th", "props": {"class": "text-start ps-4"}, "text": "来源"}, 
                            {"component": "th", "props": {"class": "text-start ps-4"}, "text": "用户"}, 
                            {"component": "th", "props": {"class": "text-start ps-4"}, "text": "结果"}
                        ]}]},
                        {"component": "tbody", "content": rows},
                    ],
                }]},
            ],
        }]

    def stop_service(self) -> None:
        pass

    def get_service(self) -> List[Dict[str, Any]]:
        if self._enabled and self._cron:
            return [{
                "id": "DoubanRssSub", 
                "name": "豆瓣全季订阅", 
                "trigger": CronTrigger.from_crontab(self._cron),
                "func": self.__start_task, 
                "kwargs": {}
            }]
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
        logger.info("DoubanRssSub 开始执行 RSS 订阅任务...")
        
        for addr in self._rss_addrs:
            try:
                proxies = None
                if self._proxy:
                    from app.sdk.config import settings
                    proxies = settings.PROXY
                
                res = RequestUtils(proxies=proxies).get_res(addr)
                if not res:
                    logger.warning(f"RSS 拉取失败或为空: {addr}")
                    continue
                
                requests = RssParser.parse(res.text)
                for req in requests:
                    await self._process_request_task(req, source="RSS榜单")
            except Exception as e:
                logger.error(f"处理 RSS 地址 {addr} 时发生异常: {e}")

    async def _process_request_task(self, req, source: str):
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