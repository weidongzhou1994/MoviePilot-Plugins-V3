from __future__ import annotations

import asyncio
import inspect
import time
from typing import Any, Optional

from app.sdk.logging import logger
from app.sdk.plugin import _PluginBase
from app.utils.message import TemplateHelper


class NoticeTemplateEnhancer(_PluginBase):
    """在通知模板渲染前注入媒体库资源质量等增强变量的 V3 插件。"""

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
    _original_render = None
    _patched: bool = False

    def init_plugin(self, config: dict | None = None) -> None:
        """读取配置、应用渲染前注入补丁，允许重复调用。"""
        config = config or {}
        self._enabled = bool(config.get("enabled"))
        self._cache_ttl = max(int(config.get("cache_ttl") or 600), 0)

        raw_types = config.get("only_types") or []
        if isinstance(raw_types, str):
            raw_types = [item.strip() for item in raw_types.split(",") if item.strip()]
        self._only_types = list(raw_types)

        self._quality_cache.clear()

        if self._enabled:
            self._apply_patch()
        else:
            self._remove_patch()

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
                        "props": {"model": "enabled", "label": "启用插件"},
                    },
                    {
                        "component": "VTextField",
                        "props": {
                            "model": "cache_ttl",
                            "label": "查询缓存(秒)",
                            "placeholder": "600",
                        },
                    },
                    {
                        "component": "VTextField",
                        "props": {
                            "model": "only_types",
                            "label": "仅处理通知类型",
                            "placeholder": "留空处理全部；多个用英文逗号分隔",
                        },
                    },
                ],
            }
        ], {
            "enabled": False,
            "cache_ttl": 600,
            "only_types": "",
        }

    def get_page(self) -> list[dict]:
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
        """恢复原始 TemplateHelper.render，清理状态。"""
        self._remove_patch()
        self._enabled = False
        self._only_types = []
        self._quality_cache.clear()

    # ---------- 渲染前注入补丁 ----------

    def _apply_patch(self) -> None:
        """包装 TemplateHelper.render，在调用原始 render 前注入 library_quality。"""
        if self._patched:
            return
        self._original_render = TemplateHelper.render

        def _patched_render(helper_self, template_content, template_type="literal", **kwargs):
            # 在原始 render 之前注入
            injected = self._build_library_quality(kwargs)
            if injected:
                kwargs["library_quality"] = injected
            return self._original_render(
                helper_self, template_content, template_type=template_type, **kwargs
            )

        TemplateHelper.render = _patched_render
        self._patched = True
        logger.info("NoticeTemplateEnhancer: TemplateHelper.render 注入补丁已应用")

    def _remove_patch(self) -> None:
        """恢复原始 render，避免停用或重载后残留。"""
        if self._patched and self._original_render is not None:
            TemplateHelper.render = self._original_render
            self._patched = False
            self._original_render = None
            logger.info("NoticeTemplateEnhancer: TemplateHelper.render 注入补丁已移除")

    def _build_library_quality(self, kwargs: dict[str, Any]) -> Optional[str]:
        """从 render 的 kwargs 中提取媒体身份，查询媒体库质量。"""
        mediainfo = kwargs.get("mediainfo") or kwargs.get("__mediainfo__")
        if not mediainfo:
            return None

        # 只在下载/整理等有媒体身份的模板渲染中注入
        tmdb_id = getattr(mediainfo, "tmdb_id", None) or getattr(mediainfo, "tmdbid", None)
        if not tmdb_id:
            return None

        season = getattr(mediainfo, "season", None)
        mtype = getattr(mediainfo, "type", None)
        media_source = getattr(mediainfo, "source", None) or "themoviedb"

        # 可选类型过滤
        if self._only_types:
            current_type = getattr(mtype, "value", str(mtype or ""))
            if current_type and current_type not in self._only_types:
                return None

        cache_key = f"{media_source}:{tmdb_id}:{season or 0}"
        cached = self._get_cached(cache_key)
        if cached is not None:
            return cached

        quality = self._query_quality_sync(
            media_source=str(media_source),
            media_id=str(tmdb_id),
            season=season,
            mtype=mtype,
        )
        self._set_cached(cache_key, quality)
        return quality

    # ---------- 媒体库质量查询（同步包装） ----------

    def _query_quality_sync(
        self,
        media_source: str,
        media_id: str,
        season: Optional[int],
        mtype: Any,
    ) -> Optional[str]:
        """
        同步查询媒体库质量。
        优先走 MediaServerChain；若方法不可用或返回 None，则优雅降级返回 None。
        """
        try:
            from app.chain.mediaserver import MediaServerChain

            chain = MediaServerChain()
            coro = self._query_quality_async(
                chain, media_source, media_id, season, mtype
            )
            if inspect.iscoroutine(coro):
                return self._run_coro(coro)
            return coro
        except Exception as exc:
            logger.debug(f"NoticeTemplateEnhancer: 查询媒体库质量失败: {exc}")
            return None

    async def _query_quality_async(
        self,
        chain: Any,
        media_source: str,
        media_id: str,
        season: Optional[int],
        mtype: Any,
    ) -> Optional[str]:
        """异步查询媒体库条目质量，兼容 sync/async 两种方法。"""
        # 第一步：尝试通过 exists 或类似方法获取 item_id
        item_id = None
        exists_method = getattr(chain, "exists", None)
        if callable(exists_method):
            result = await self._maybe_await(
                exists_method(
                    media_source=media_source,
                    media_id=media_id,
                    mtype=mtype,
                    season=season,
                )
            )
            item_id = self._extract_item_id(result)

        if not item_id:
            # 尝试直接通过 tmdb_id 搜索/解析
            item_id = await self._resolve_item_id(chain, media_source, media_id, mtype)

        if not item_id:
            return None

        # 第二步：获取条目详情
        info_method = getattr(chain, "iteminfo", None) or getattr(chain, "item_info", None)
        if not callable(info_method):
            return None

        item_info = await self._maybe_await(info_method(item_id=item_id))
        if not item_info:
            return None

        return self._format_quality(item_info)

    async def _resolve_item_id(
        self, chain: Any, media_source: str, media_id: str, mtype: Any
    ) -> Optional[str]:
        """兜底：尝试用 search / librarys 等公开方法解析 item_id。"""
        for method_name in ("search", "get_item_id", "resolve"):
            method = getattr(chain, method_name, None)
            if not callable(method):
                continue
            try:
                result = await self._maybe_await(
                    method(media_source=media_source, media_id=media_id, mtype=mtype)
                )
                item_id = self._extract_item_id(result)
                if item_id:
                    return item_id
            except Exception:
                continue
        return None

    @staticmethod
    async def _maybe_await(value: Any) -> Any:
        if inspect.isawaitable(value):
            return await value
        return value

    @staticmethod
    def _extract_item_id(payload: Any) -> Optional[str]:
        """从多种返回结构中提取 item_id。"""
        if isinstance(payload, dict):
            for key in ("item_id", "itemid", "series_id", "Id"):
                if payload.get(key):
                    return str(payload[key])
            for value in payload.values():
                item_id = NoticeTemplateEnhancer._extract_item_id(value)
                if item_id:
                    return item_id
        elif isinstance(payload, (list, tuple)):
            for item in payload:
                item_id = NoticeTemplateEnhancer._extract_item_id(item)
                if item_id:
                    return item_id
        return None

    @staticmethod
    def _run_coro(coro: Any) -> Any:
        """在同步上下文中安全运行协程。"""
        try:
            loop = asyncio.get_event_loop()
            if loop.is_running():
                # 已在事件循环中，使用新线程避免冲突
                import concurrent.futures

                with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
                    return pool.submit(asyncio.run, coro).result()
            return loop.run_until_complete(coro)
        except RuntimeError:
            return asyncio.run(coro)

    @staticmethod
    def _format_quality(item: Any) -> Optional[str]:
        """将 MediaServerItem 的质量字段拼接为摘要。"""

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
                parts.append(str(value).upper() if attr in ("resolution", "video_codec", "audio_codec") else str(value))
        return " / ".join(parts) if parts else None

    # ---------- 实例级缓存 ----------

    def _get_cached(self, key: str) -> Optional[str]:
        item = self._quality_cache.get(key)
        if not item:
            return None
        expire_at, value = item
        if expire_at <= time.monotonic():
            self._quality_cache.pop(key, None)
            return None
        return value

    def _set_cached(self, key: str, value: Optional[str]) -> None:
        if self._cache_ttl <= 0:
            return
        self._quality_cache[key] = (time.monotonic() + self._cache_ttl, value)