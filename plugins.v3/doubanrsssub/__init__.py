"""
@Date         : 2026-11-30
@LastEditTime : 2026-11-30
@Author       : Weidong Zhou
@Function     : 
"""
import asyncio
import json
from datetime import datetime
import pytz
from typing import Any, Dict, List, Optional, Tuple

from fastapi import Request
from app import schemas
from app.sdk.logging import logger
from app.sdk.plugin import _PluginBase
from app.sdk.config import settings
from app.utils.http import RequestUtils

from .parser import RssParser, EmbyWebhookParser
from .resolver import DoubanResolver
from .executor import SubscribeExecutor

class DoubanRssSub(_PluginBase):
    plugin_name = "豆瓣全季订阅"
    plugin_desc = "解析豆瓣 RSS 榜单或神医 Webhook 订阅请求，自动识别 TMDB 并完成全季订阅。"
    plugin_icon = "https://raw.githubusercontent.com/jxxghp/MoviePilot-Plugins/main/icons/douban.png"
    plugin_version = "1.0.0"
    plugin_author = "Weidong Zhou"
    author_url = "https://github.com/weidongzhou1994"
    plugin_config_prefix = "doubanrsssub_"
    plugin_order = 20
    auth_level = 1

    _enabled = False
    _webhook_enabled = False
    _cron = ""
    _rss_addrs = []
    _proxy = False
    _onlyonce = False
    _history = []

    def init_plugin(self, config: Dict[str, Any] = None):
        config = config or {}
        self._enabled = config.get("enabled", False)
        self._webhook_enabled = config.get("webhook_enabled", False)
        self._cron = config.get("cron", "0 8 * * *")
        self._proxy = config.get("proxy", False)
        self._onlyonce = config.get("onlyonce", False)
        
        raw_addrs = config.get("rss_addrs", "")
        self._rss_addrs = [line.strip() for line in raw_addrs.split("\n") if line.strip()]
        
        self._history = self.get_data("history") or []
        
        if self._enabled and self._onlyonce:
            self._onlyonce = False
            self.update_config(self.__get_config())
            asyncio.create_task(self.__start_task())

    def get_state(self) -> bool:
        return self._enabled

    # ==========================================
    # 专属 Webhook API 路由注册
    # ==========================================
    def get_api(self) -> List[Dict[str, Any]]:
        return [
            {
                "path": "/webhook",
                "endpoint": self.api_receive_webhook,
                "methods": ["POST"],
                "summary": "神医专属 Webhook 接收端点"
            }
        ]

    async def api_receive_webhook(self, request: Request):
        """专属 Webhook 接收处理"""
        if not self._enabled or not self._webhook_enabled:
            return schemas.Response(success=False, message="未启用 Webhook 功能")

        try:
            # 获取 multipart/form-data 中的 data 字段
            form = await request.form()
            data_str = form.get("data")
            if not data_str:
                return schemas.Response(success=False, message="请求体缺少 data 字段")
            
            payload = json.loads(data_str)
        except Exception as e:
            logger.error(f"解析神医 Webhook 数据失败: {e}")
            return schemas.Response(success=False, message="数据解析失败")

        req = EmbyWebhookParser.parse(payload)
        if not req:
            return schemas.Response(success=True, message="已忽略非订阅事件")

        logger.info(f"收到专属Webhook订阅请求: {req.title} (用户: {req.username})")
        
        # 异步处理，立刻返回 200 OK 给 Emby，避免超时
        asyncio.create_task(self._process_request_task(req, source="Webhook"))
        
        return schemas.Response(success=True, message="请求已接收")

    # ==========================================
    # 配置页面 UI (VForm)
    # ==========================================
    def get_form(self) -> Tuple[List[dict], Dict[str, Any]]:
        # 【修复 1】避免使用不稳定的 settings.API_URL，直接给用户相对路径提示
        webhook_path = "/api/v1/plugin/doubanrsssub/webhook"

        return [
            {
                "component": "VForm",
                "content": [
                    # 顶部开关区
                    {
                        "component": "VRow",
                        "content": [
                            {"component": "VCol", "props": {"cols": 12, "md": 4}, "content": [
                                {"component": "VSwitch", "props": {"model": "enabled", "label": "启用插件", "color": "primary"}}
                            ]},
                            {"component": "VCol", "props": {"cols": 12, "md": 4}, "content": [
                                {"component": "VSwitch", "props": {"model": "webhook_enabled", "label": "启用神医专属Webhook", "color": "primary", "hide-details": True}}
                            ]},
                            {"component": "VCol", "props": {"cols": 12, "md": 4}, "content": [
                                {"component": "VSwitch", "props": {"model": "onlyonce", "label": "立即运行一次RSS", "color": "success"}}
                            ]},
                        ]
                    },
                    # 参数设置区
                    {
                        "component": "VRow",
                        "content": [
                            {"component": "VCol", "props": {"cols": 12, "md": 6}, "content": [
                                {"component": "VTextField", "props": {
                                    "model": "cron", "label": "执行周期 (Cron)", "placeholder": "0 8 * * *",
                                    "prepend-inner-icon": "mdi-clock-outline"
                                }}
                            ]},
                            {"component": "VCol", "props": {"cols": 12, "md": 6}, "content": [
                                {"component": "VSwitch", "props": {"model": "proxy", "label": "拉取RSS使用代理", "color": "info", "hide-details": True, "class": "mt-4"}}
                            ]},
                        ]
                    },
                    # RSS 输入区
                    {
                        "component": "VRow",
                        "content": [
                            {"component": "VCol", "props": {"cols": 12}, "content": [
                                {"component": "VTextarea", "props": {
                                    "model": "rss_addrs", "label": "豆瓣 RSS 地址 (每行一个)", "rows": 6,
                                    "placeholder": "https://rsshub.app/douban/list/movie_top250",
                                    "prepend-inner-icon": "mdi-rss"
                                }}
                            ]}
                        ]
                    },
                    # 底部提示
                    {
                        "component": "VRow",
                        "content": [
                            {"component": "VCol", "props": {"cols": 12}, "content": [
                                {"component": "VAlert", "props": {
                                    # 【修复 2】将 type 改为合规的 info，用 color 属性来上色
                                    "type": "info", "color": "primary", "variant": "tonal", "border": "start", "class": "mb-2",
                                    "title": "🎯 专属神医 Webhook 地址",
                                    "text": f"请在 Emby 神医助手的 Webhook 配置中填写以下地址（类型选择 multipart/form-data）：\nhttp://你的MP地址:端口{webhook_path}"
                                }},
                                {"component": "VAlert", "props": {
                                    "type": "warning", "variant": "tonal", "border": "start",
                                    "text": "使用专属地址可避免与其他插件冲突，且不会收到无关的 Emby 通知，性能更好。"
                                }}
                            ]}
                        ]
                    }
                ]
            }
        ], {
            "enabled": False, "webhook_enabled": False, "onlyonce": False, "proxy": False, "cron": "0 8 * * *", "rss_addrs": ""
        }

    # ==========================================
    # 历史详情页 UI 
    # ==========================================
    def get_page(self) -> List[dict]:
        # 和之前一样，此处省略重复的 UI 代码，你直接保留之前的 get_page 和 __save_history 即可
        # 唯一区别：之前的 _process_request 改成了 _process_request_task
        
        if not self._history:
            return [{"component": "VAlert", "props": {"type": "info", "variant": "tonal", "text": "暂无订阅历史记录", "class": "mt-4"}}]

        total_count = len(self._history)
        success_count = sum(1 for h in self._history if any(kw in h.get("status", "") for kw in ["成功", "已订阅", "已添加"]))
        fail_count = total_count - success_count
        rate = round((success_count / total_count * 100), 1) if total_count else 0

        stat_cards = {
            "component": "VRow", "props": {"class": "mb-4"}, "content": [
                {"component": "VCol", "props": {"cols": 12, "md": 4}, "content": [
                    {"component": "VCard", "props": {"variant": "elevated", "elevation": 4, "class": "bg-primary text-white"}, "content": [
                        {"component": "VCardItem", "props": {"title": str(total_count), "subtitle": "总处理任务数"}, "content": [
                            {"component": "template", "props": {"v-slot:prepend"}, "content": [{"component": "VIcon", "props": {"size": "x-large"}, "text": "mdi-database-sync"}]}
                        ]}
                    ]}
                ]},
                {"component": "VCol", "props": {"cols": 12, "md": 4}, "content": [
                    {"component": "VCard", "props": {"variant": "elevated", "elevation": 4, "class": "bg-success text-white"}, "content": [
                        {"component": "VCardItem", "props": {"title": str(success_count), "subtitle": f"成功订阅 (成功率 {rate}%)"}, "content": [
                            {"component": "template", "props": {"v-slot:prepend"}, "content": [{"component": "VIcon", "props": {"size": "x-large"}, "text": "mdi-check-circle"}]}
                        ]}
                    ]}
                ]},
                {"component": "VCol", "props": {"cols": 12, "md": 4}, "content": [
                    {"component": "VCard", "props": {"variant": "elevated", "elevation": 4, "class": "bg-warning text-white"}, "content": [
                        {"component": "VCardItem", "props": {"title": str(fail_count), "subtitle": "未识别/跳过"}, "content": [
                            {"component": "template", "props": {"v-slot:prepend"}, "content": [{"component": "VIcon", "props": {"size": "x-large"}, "text": "mdi-alert-circle"}]}
                        ]}
                    ]}
                ]}
            ]
        }

        grouped_history = {}
        for h in self._history:
            date_key = h.get("date", h.get("time", "")[:5])
            grouped_history.setdefault(date_key, []).append(h)

        sorted_dates = sorted(grouped_history.keys(), reverse=True)
        panels = []
        
        for i, date_str in enumerate(sorted_dates):
            day_history = grouped_history[date_str]
            day_history.reverse() 
            
            day_success = sum(1 for h in day_history if any(kw in h.get("status", "") for kw in ["成功", "已订阅", "已添加"]))
            day_fail = len(day_history) - day_success

            list_items = []
            for h in day_history:
                status_text = h.get("status", "未知")
                if any(kw in status_text for kw in ["成功", "已订阅", "已添加"]):
                    chip_color, icon = "success", "mdi-check"
                elif any(kw in status_text for kw in ["跳过", "存在"]):
                    chip_color, icon = "info", "mdi-skip-next-circle-outline"
                else:
                    chip_color, icon = "error", "mdi-close"
                    
                is_webhook = h.get("source") == "Webhook"
                source_color = "purple" if is_webhook else "orange"
                source_text = "神医请求" if is_webhook else "RSS榜单"
                username = h.get("username", "系统" if not is_webhook else "未知用户")

                list_items.append({
                    "component": "VListItem", "props": {"class": "border-b-sm"}, "content": [
                        {"component": "VAvatar", "props": {"color": chip_color, "variant": "tonal", "class": "mr-3"}, "content": [{"component": "VIcon", "text": icon}]},
                        {"component": "VListItemTitle", "props": {"class": "font-weight-medium"}, "content": [{"component": "span", "text": h.get("title", "")}]},
                        {"component": "VListItemSubtitle", "props": {"class": "mt-2 d-flex align-center flex-wrap gap-2"}, "content": [
                            {"component": "VChip", "props": {"size": "x-small", "color": source_color, "variant": "flat"}, "text": source_text},
                            {"component": "VChip", "props": {"size": "x-small", "color": "grey-darken-1", "variant": "outlined", "prepend-icon": "mdi-account"}, "text": username},
                            {"component": "span", "props": {"class": "text-caption text-grey ml-2"}, "text": h.get("time", "")}
                        ]},
                        {"component": "VListItemAction", "content": [{"component": "VChip", "props": {"color": chip_color, "variant": "tonal"}, "text": status_text}]}
                    ]
                })

            panels.append({
                "component": "VExpansionPanel", "props": {"value": date_str}, "content": [
                    {"component": "VExpansionPanelTitle", "content": [
                        {"component": "div", "props": {"class": "d-flex align-center w-100"}, "content": [
                            {"component": "VIcon", "props": {"class": "mr-2"}, "text": "mdi-calendar"},
                            {"component": "span", "props": {"class": "text-subtitle-1 font-weight-bold"}, "text": f"{date_str} ({len(day_history)} 条)"},
                            {"component": "VSpacer"},
                            {"component": "VChip", "props": {"color": "success", "size": "small", "variant": "text", "class": "mr-2"}, "text": f"成功: {day_success}"},
                            {"component": "VChip", "props": {"color": "error", "size": "small", "variant": "text"}, "text": f"失败/跳过: {day_fail}"}
                        ]}
                    ]},
                    {"component": "VExpansionPanelText", "props": {"class": "pa-0"}, "content": [
                        {"component": "VList", "props": {"lines": "two"}, "content": list_items}
                    ]}
                ]
            })

        expanded_dates = [sorted_dates[0]] if sorted_dates else []
        expansion_panels = {
            "component": "VExpansionPanels", "props": {"model-value": expanded_dates, "variant": "accordion", "flat": True, "class": "mt-2"}, "content": panels
        }
        return [{"component": "div", "content": [stat_cards, expansion_panels]}]

    # ==========================================
    # 核心逻辑
    # ==========================================
    def get_service(self) -> List[Dict[str, Any]]:
        if self._enabled and self._cron:
            return [{"id": "DoubanRssSub", "name": "豆瓣RSS全季订阅", "trigger": self._cron, "func": self.__start_task, "kwargs": {}}]
        return []

    def stop_service(self):
        pass

    def __get_config(self):
        return {
            "enabled": self._enabled, "webhook_enabled": self._webhook_enabled, 
            "cron": self._cron, "onlyonce": self._onlyonce,
            "proxy": self._proxy, "rss_addrs": "\n".join(self._rss_addrs)
        }

    async def __start_task(self):
        if not self._rss_addrs: return
        logger.info("开始执行豆瓣 RSS 订阅任务")
        for addr in self._rss_addrs:
            try:
                res = RequestUtils(proxies=settings.PROXY if self._proxy else None).get_res(addr)
                if not res: continue
                
                requests = RssParser.parse(res.text)
                for req in requests:
                    await self._process_request_task(req, source="RSS")
            except Exception as e:
                logger.error(f"处理 RSS {addr} 出错: {e}")

    async def _process_request_task(self, req, source: str):
        """统一的处理流：识别 -> 执行 -> 记历史 (独立任务)"""
        resolver = DoubanResolver()
        executor = SubscribeExecutor()
        try:
            tmdbinfo = resolver.resolve(req)
            status = await executor.execute(tmdbinfo, req)
            self.__save_history(req, source, status)
            logger.info(f"[{source}] {req.title} 处理完成: {status}")
        except Exception as e:
            logger.error(f"处理 {req.title} 异常: {e}")
            self.__save_history(req, source, f"异常: {str(e)}")

    def __save_history(self, req, source, status):
        now = datetime.now(pytz.timezone(settings.TZ))
        self._history.append({
            "date": now.strftime("%Y-%m-%d"),
            "time": now.strftime("%m-%d %H:%M"),
            "title": getattr(req, 'title', '未知'),
            "source": source,
            "username": getattr(req, 'username', '未知用户'),
            "status": status
        })
        self._history = self._history[-500:]
        self.save_data("history", self._history)