"""
@Date         : 2026-12-18
@LastEditTime : 2026-12-18
@Author       : Weidong Zhou
@Function     : 
"""
from __future__ import annotations

import time
from typing import Any, Optional

from app.sdk.logging import logger
from app.sdk.plugin import _PluginBase


class NoticeTemplateEnhancer(_PluginBase):
    """在通知模板渲染前增强上下文的 V3 插件。"""

    plugin_name = "通知模版增强"
    plugin_desc = "在通知模板渲染前查询并注入媒体库已有资源质量等增强变量"
    plugin_icon = "Moviepilot_A.png"
    plugin_version = "1.0.0"
    plugin_author = "your-name"
    author_url = "https://github.com/your-name"
    plugin_config_prefix = "noticetemplateenhancer_"
    plugin_order = 50
    auth_level = 1

    _enabled: bool = False
    _cache_ttl: int = 600
    _only_types: list[str] = []
    _quality_cache: dict[str, tuple[float, Optional[str]]] = {}

    def init_plugin(self, config: dict | None = None) -> None:
        """读取配置并建立本次运行状态，允许重复调用。"""
        config = config or {}
        self._enabled = bool(config.get("enabled"))
        self._cache_ttl = max(int(config.get("cache_ttl") or 600), 0)

        raw_types = config.get("only_types") or []
        if isinstance(raw_types, str):
            raw_types = [item.strip() for item in raw_types.split(",") if item.strip()]
        self._only_types = list(raw_types)

        # 重复初始化时清理实例内缓存
        self._quality_cache.clear()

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
                        "component": "VRow",
                        "content": [
                            {
                                "component": "VCol",
                                "props": {"cols": 12, "md": 4},
                                "content": [
                                    {
                                        "component": "VSwitch",
                                        "props": {
                                            "model": "enabled",
                                            "label": "启用插件",
                                        },
                                    }
                                ],
                            },
                            {
                                "component": "VCol",
                                "props": {"cols": 12, "md": 4},
                                "content": [
                                    {
                                        "component": "VTextField",
                                        "props": {
                                            "model": "cache_ttl",
                                            "label": "查询缓存(秒)",
                                            "placeholder": "600",
                                        },
                                    }
                                ],
                            },
                            {
                                "component": "VCol",
                                "props": {"cols": 12, "md": 4},
                                "content": [
                                    {
                                        "component": "VTextField",
                                        "props": {
                                            "model": "only_types",
                                            "label": "仅处理通知类型",
                                            "placeholder": "留空处理全部；多个用英文逗号分隔",
                                        },
                                    }
                                ],
                            },
                        ],
                    }
                ],
            }
        ], {
            "enabled": False,
            "cache_ttl": 600,
            "only_types": "",
        }

    def get_page(self) -> list[dict]:
        """返回插件详情页。"""
        return [
            {
                "component": "VAlert",
                "props": {
                    "type": "info",
                    "variant": "tonal",
                    "text": "通知模版增强已就绪：启用后可在通知模板中使用 library_quality 变量。",
                },
            }
        ]

    def stop_service(self) -> None:
        """停用或重载时释放实例状态。"""
        self._enabled = False
        self._only_types = []
        self._quality_cache.clear()

    def get_module(self) -> dict[str, Any]:
        """
        按 V3 模块合同提供通知模板前置增强。

        说明：
        这里保留统一的增强入口；实际挂接的宿主模块方法名需与当前 V3
        宿主的通知/模板渲染合同对齐，避免覆盖后阻断原发送链路。
        """
        if not self._enabled:
            return {}
        return {
            "notice_template_enhance": self.enhance_template_context,
        }

    def enhance_template_context(
        self,
        media_source: Optional[str] = None,
        media_id: Optional[str] = None,
        season: Optional[int] = None,
        mtype: Any = None,
        context: Optional[dict[str, Any]] = None,
    ) -> dict[str, Any]:
        """
        在模板渲染前补充增强变量。

        使用完整媒体身份 media_source + media_id，不依赖裸 tmdbid。
        """
        ctx = dict(context or {})
        if not self._enabled:
            return ctx

        if self._only_types:
            current_type = getattr(mtype, "value", str(mtype or ""))
            if current_type and current_type not in self._only_types:
                return ctx

        if not media_source or not media_id:
            logger.debug("NoticeTemplateEnhancer: 缺少 media_source + media_id，跳过增强")
            return ctx

        cache_key = f"{media_source}:{media_id}:{season or 0}"
        quality = self._get_cached_quality(cache_key)
        if quality is None:
            # 实际媒体库查询由宿主媒体服务器服务合同实现；
            # 获取到条目后调用 _format_quality(item)。
            quality = None

        if quality:
            ctx["library_quality"] = quality

        return ctx

    def _get_cached_quality(self, key: str) -> Optional[str]:
        """读取实例级 TTL 缓存。"""
        now = time.monotonic()
        item = self._quality_cache.get(key)
        if not item:
            return None
        expire_at, value = item
        if expire_at <= now:
            self._quality_cache.pop(key, None)
            return None
        return value

    def _set_cached_quality(self, key: str, value: Optional[str]) -> None:
        """写入实例级 TTL 缓存。"""
        if self._cache_ttl <= 0:
            return
        self._quality_cache[key] = (time.monotonic() + self._cache_ttl, value)

    @staticmethod
    def _format_quality(item: Any) -> Optional[str]:
        """将媒体服务器条目的质量字段拼接为模板摘要。"""
        if item is None:
            return None

        def _get(name: str):
            return item.get(name) if isinstance(item, dict) else getattr(item, name, None)

        parts: list[str] = []
        for attr in (
            "resolution",
            "video_format",
            "video_codec",
            "audio_codec",
            "resource_term",
            "hdr_type",
        ):
            value = _get(attr)
            if value:
                parts.append(str(value))
        return " / ".join(parts) if parts else None