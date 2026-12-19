from __future__ import annotations

import contextvars
import inspect
import time
from typing import Any, Optional

from app.sdk.logging import logger
from app.sdk.plugin import _PluginBase

# 防止接管发送时递归触发 post_message
_IN_POST_MESSAGE = contextvars.ContextVar("notice_template_enhancer_in_post", default=False)


class NoticeTemplateEnhancer(_PluginBase):
    """通知模版增强：在通知模板渲染前注入媒体库已有资源质量。"""

    plugin_name = "通知模版增强"
    plugin_desc = "在通知模板渲染前注入 library_quality，显示当前媒体库资源质量"
    plugin_icon = "Moviepilot_A.png"
    plugin_version = "1.1.0"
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
        self._quality_cache.clear()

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
        return [
            {
                "component": "VAlert",
                "props": {
                    "type": "info",
                    "variant": "tonal",
                    "text": "启用后，通知模板可使用 {{ library_quality }} 显示当前媒体库资源质量。",
                },
            }
        ]

    def stop_service(self) -> None:
        self._enabled = False
        self._only_types = []
        self._quality_cache.clear()

    def get_module(self) -> dict[str, Any]:
        """按 V3 模块合同提供 post_message 扩展。"""
        if not self._enabled:
            return {}
        return {
            "post_message": self.post_message,
        }

    # -------------------- 通知拦截入口 --------------------

    def post_message(self, *args, **kwargs):
        """
        拦截系统通知发送：
        - 解析 mediainfo / meta，查询媒体库已有资源质量；
        - 把 library_quality 加入 kwargs 后交给通知服务发送；
        - 若未命中或发送失败，返回 None 让系统默认链路继续，避免阻断通知。
        """
        if not self._enabled:
            return None

        # 防止递归调用
        if _IN_POST_MESSAGE.get():
            return None

        mtype = kwargs.get("mtype") or (args[0] if len(args) > 0 else None)
        if not self._check_notification_type(mtype):
            return None

        mediainfo = kwargs.get("mediainfo") or kwargs.get("__mediainfo__")
        meta = kwargs.get("meta") or kwargs.get("__meta__")
        if not mediainfo and not meta:
            return None

        # 只在能提取到媒体身份时尝试
        identity = self._extract_media_identity(mediainfo, meta)
        if not identity:
            return None

        media_source, media_id, season, mtype_value = identity

        quality = self._get_library_quality_cached(
            media_source=media_source,
            media_id=media_id,
            season=season,
            mtype=mtype_value,
            mediainfo=mediainfo,
        )
        if not quality:
            logger.debug(
                f"NoticeTemplateEnhancer: 未获取到媒体库质量，media_source={media_source}, "
                f"media_id={media_id}, season={season}"
            )
            return None

        # 注入模板上下文变量
        new_kwargs = dict(kwargs)
        new_kwargs["library_quality"] = quality

        token = _IN_POST_MESSAGE.set(True)
        try:
            sent = self._send_with_injected_kwargs(*args, **new_kwargs)
            if sent:
                logger.info(
                    f"NoticeTemplateEnhancer: 已注入 library_quality={quality} 并接管发送"
                )
                return True
            return None
        except Exception as exc:
            logger.warning(f"NoticeTemplateEnhancer: 注入发送失败，回退系统默认: {exc}")
            return None
        finally:
            _IN_POST_MESSAGE.reset(token)

    def _check_notification_type(self, mtype: Any) -> bool:
        if not self._only_types:
            return True
        current = getattr(mtype, "value", str(mtype or ""))
        return current in self._only_types

    # -------------------- 媒体身份提取 --------------------

    @staticmethod
    def _extract_media_identity(
        mediainfo: Any, meta: Any
    ) -> Optional[tuple[str, str, Optional[int], Any]]:
        """
        提取完整媒体身份 media_source + media_id，以及季号和媒体类型。
        """
        if mediainfo:
            media_source = getattr(mediainfo, "source", None) or getattr(
                mediainfo, "media_source", None
            )
            media_id = getattr(mediainfo, "media_id", None)

            id_map = [
                ("themoviedb", getattr(mediainfo, "tmdb_id", None) or getattr(mediainfo, "tmdbid", None)),
                ("douban", getattr(mediainfo, "douban_id", None) or getattr(mediainfo, "doubanid", None)),
                ("bangumi", getattr(mediainfo, "bangumi_id", None) or getattr(mediainfo, "bangumiid", None)),
                ("anilist", getattr(mediainfo, "anilist_id", None) or getattr(mediainfo, "anilistid", None)),
            ]

            if not media_id:
                for src, mid in id_map:
                    if mid is not None:
                        media_source = media_source or src
                        media_id = mid
                        break
            elif not media_source:
                for src, mid in id_map:
                    if mid is not None and str(mid) == str(media_id):
                        media_source = src
                        break

            season = getattr(mediainfo, "season", None)
            mtype = getattr(mediainfo, "type", None)
            mtype_value = getattr(mtype, "value", mtype)
        else:
            media_source = None
            media_id = None
            season = None
            mtype_value = None

        if meta:
            if season is None:
                season = getattr(meta, "season_seq", None)
                if season is None:
                    raw_season = getattr(meta, "season", None)
                    season = NoticeTemplateEnhancer._parse_season(raw_season)
            if not mtype_value:
                mtype_value = getattr(meta, "type", None)
                mtype_value = getattr(mtype_value, "value", mtype_value)

        if not media_source or media_id is None:
            return None

        return str(media_source), str(media_id), season, mtype_value

    @staticmethod
    def _parse_season(value: Any) -> Optional[int]:
        if value is None:
            return None
        if isinstance(value, int):
            return value
        s = str(value).upper().replace("S", "")
        try:
            return int(s)
        except ValueError:
            return None

    # -------------------- 媒体库质量查询 --------------------

    def _get_library_quality_cached(
        self,
        media_source: str,
        media_id: str,
        season: Optional[int],
        mtype: Any,
        mediainfo: Any = None,
    ) -> Optional[str]:
        cache_key = f"{media_source}:{media_id}:{season or 0}"
        now = time.monotonic()
        cached = self._quality_cache.get(cache_key)
        if cached:
            expire_at, value = cached
            if expire_at > now:
                return value
            self._quality_cache.pop(cache_key, None)

        quality = self._query_library_quality(
            media_source=media_source,
            media_id=media_id,
            season=season,
            mtype=mtype,
            mediainfo=mediainfo,
        )
        if self._cache_ttl > 0:
            self._quality_cache[cache_key] = (now + self._cache_ttl, quality)
        return quality

    def _query_library_quality(
        self,
        media_source: str,
        media_id: str,
        season: Optional[int],
        mtype: Any,
        mediainfo: Any = None,
    ) -> Optional[str]:
        """
        通过 MediaServerChain 查询媒体库已有条目，并提取质量摘要。
        """
        try:
            from app.chain.mediaserver import MediaServerChain
        except Exception as exc:
            logger.debug(f"NoticeTemplateEnhancer: MediaServerChain 不可用: {exc}")
            return None

        try:
            chain = MediaServerChain()
        except Exception as exc:
            logger.debug(f"NoticeTemplateEnhancer: MediaServerChain 初始化失败: {exc}")
            return None

        item_ids = self._find_existing_item_ids(
            chain=chain,
            media_source=media_source,
            media_id=media_id,
            season=season,
            mtype=mtype,
            mediainfo=mediainfo,
        )
        if not item_ids:
            return None

        for item_id in item_ids:
            item = self._call_chain_method(
                chain,
                ("iteminfo", "item_info", "get_iteminfo"),
                item_id=item_id,
            )
            quality = self._extract_quality_from_item(item)
            if quality:
                return quality

            # 如果是剧集系列 item，继续查季集
            if season is not None:
                episodes = self._call_chain_method(
                    chain,
                    ("episodes", "get_episodes"),
                    item_id=item_id,
                    season=season,
                )
                ep_quality = self._extract_quality_from_episodes(chain, episodes, season)
                if ep_quality:
                    return ep_quality

        return None

    def _find_existing_item_ids(
        self,
        chain: Any,
        media_source: str,
        media_id: str,
        season: Optional[int],
        mtype: Any,
        mediainfo: Any = None,
    ) -> list[str]:
        """尝试多种方式拿到媒体库中的 item_id。"""
        result_ids: list[str] = []

        # 1. 优先 exists
        exists_result = self._call_chain_method(
            chain,
            ("exists", "mediaserver_exists"),
            media_source=media_source,
            media_id=media_id,
            media=mediainfo,
            mtype=mtype,
            season=season,
        )
        self._collect_item_ids(exists_result, result_ids)

        if result_ids:
            return result_ids

        # 2. 兼容某些版本需要 media_source + media_id 直接查
        for method_name in ("get_item_id", "resolve_item_id"):
            result = self._call_chain_method(
                chain,
                (method_name,),
                media_source=media_source,
                media_id=media_id,
                mtype=mtype,
                season=season,
            )
            self._collect_item_ids(result, result_ids)
            if result_ids:
                return result_ids

        return result_ids

    def _call_chain_method(
        self, chain: Any, method_names: tuple[str, ...], **kwargs
    ) -> Any:
        """
        安全调用 Chain 方法：
        - 兼容同步/异步；
        - 按签名过滤参数，避免 TypeError。
        """
        for name in method_names:
            func = getattr(chain, name, None)
            if not callable(func):
                continue

            filtered = self._filter_kwargs_for_callable(func, kwargs)
            try:
                result = func(**filtered)
            except TypeError:
                # 再尝试按位置参数 media 调用一次 exists
                try:
                    if "media" in kwargs and kwargs["media"] is not None:
                        result = func(kwargs["media"])
                    else:
                        continue
                except Exception as exc:
                    logger.debug(f"NoticeTemplateEnhancer: {name} 调用失败: {exc}")
                    continue
            except Exception as exc:
                logger.debug(f"NoticeTemplateEnhancer: {name} 调用异常: {exc}")
                continue

            # 如果返回协程，说明是异步方法
            if inspect.isawaitable(result):
                result = self._await_coroutine_safely(result)
                if result is None:
                    continue
            return result
        return None

    @staticmethod
    def _filter_kwargs_for_callable(func: Any, kwargs: dict[str, Any]) -> dict[str, Any]:
        """只保留目标函数签名接受的参数。"""
        try:
            sig = inspect.signature(func)
        except (TypeError, ValueError):
            return {k: v for k, v in kwargs.items() if v is not None}

        params = sig.parameters
        has_var_kw = any(
            p.kind == inspect.Parameter.VAR_KEYWORD for p in params.values()
        )
        if has_var_kw:
            return {k: v for k, v in kwargs.items() if v is not None}

        allowed = set(params.keys())
        return {
            k: v
            for k, v in kwargs.items()
            if k in allowed and v is not None
        }

    @staticmethod
    def _await_coroutine_safely(coro: Any) -> Any:
        """
        安全运行异步方法：
        - 如果当前线程没有运行中的事件循环，直接 asyncio.run；
        - 如果正在事件循环中，避免死锁，返回 None 走降级。
        """
        import asyncio

        try:
            asyncio.get_running_loop()
            # 当前线程已在事件循环里，同步等待会死锁；放弃本次增强，让默认通知继续
            if inspect.iscoroutine(coro):
                coro.close()
            return None
        except RuntimeError:
            pass

        try:
            return asyncio.run(coro)
        except Exception as exc:
            logger.debug(f"NoticeTemplateEnhancer: 异步查询失败: {exc}")
            return None

    @classmethod
    def _collect_item_ids(cls, payload: Any, output: list[str]) -> None:
        if payload is None or isinstance(payload, bool):
            return

        if isinstance(payload, (list, tuple, set)):
            for item in payload:
                cls._collect_item_ids(item, output)
            return

        if isinstance(payload, dict):
            for key in ("item_id", "itemid", "Id", "id"):
                val = payload.get(key)
                if val is not None and str(val) not in output:
                    output.append(str(val))
                    return
            for val in payload.values():
                cls._collect_item_ids(val, output)
            return

        for attr in ("item_id", "itemid", "id"):
            val = getattr(payload, attr, None)
            if val is not None and str(val) not in output:
                output.append(str(val))
                return

    # -------------------- 从条目提取质量 --------------------

    @classmethod
    def _extract_quality_from_item(cls, item: Any) -> Optional[str]:
        if item is None:
            return None

        parts = []
        for attr in (
            "resource_pix",
            "resolution",
            "video_format",
            "resource_term",
            "quality",
            "video_encode",
            "video_codec",
            "audio_encode",
            "audio_codec",
            "resource_effect",
            "hdr_type",
            "web_source",
        ):
            val = cls._get_value(item, attr)
            if val and str(val) not in parts:
                parts.append(str(val).strip())

        if parts:
            return " / ".join(parts)

        # 从文件路径解析质量
        path = None
        for attr in ("path", "file_path", "filepath"):
            val = cls._get_value(item, attr)
            if val:
                path = str(val)
                break
        if path:
            return cls._parse_quality_from_path(path)

        return None

    @classmethod
    def _extract_quality_from_episodes(
        cls, chain: Any, episodes: Any, season: Optional[int]
    ) -> Optional[str]:
        if not episodes:
            return None

        ep_items = episodes
        if isinstance(episodes, dict):
            # 可能是 {season: [episodes]} 或 {"1": {...}}
            if season is not None:
                ep_items = episodes.get(str(season)) or episodes.get(season) or episodes
            else:
                ep_items = episodes

        # 如果只有 episode id，继续 iteminfo
        if isinstance(ep_items, dict):
            ep_items = list(ep_items.values())

        if not isinstance(ep_items, (list, tuple)):
            ep_items = [ep_items]

        # 取最后一集作为当前季资源质量代表
        for ep in reversed(list(ep_items)):
            quality = cls._extract_quality_from_item(ep)
            if quality:
                return quality

            ep_id = cls._get_value(ep, "item_id") or cls._get_value(ep, "itemid") or cls._get_value(ep, "id")
            if ep_id:
                info = NoticeTemplateEnhancer._call_chain_method_static(
                    chain, ("iteminfo", "item_info", "get_iteminfo"), item_id=str(ep_id)
                )
                quality = cls._extract_quality_from_item(info)
                if quality:
                    return quality
        return None

    @staticmethod
    def _call_chain_method_static(chain: Any, method_names: tuple[str, ...], **kwargs) -> Any:
        # 复用实例方法逻辑
        temp = object.__new__(NoticeTemplateEnhancer)
        return NoticeTemplateEnhancer._call_chain_method(temp, chain, method_names, **kwargs)

    @staticmethod
    def _get_value(obj: Any, key: str) -> Any:
        if obj is None:
            return None
        if isinstance(obj, dict):
            return obj.get(key)
        return getattr(obj, key, None)

    @classmethod
    def _parse_quality_from_path(cls, path: str) -> Optional[str]:
        """从媒体文件路径解析资源质量标签。"""
        try:
            meta_cls = None
            for module_path, class_name in (
                ("app.sdk.media", "MetaInfo"),
                ("app.core.meta", "MetaInfo"),
            ):
                try:
                    mod = __import__(module_path, fromlist=[class_name])
                    meta_cls = getattr(mod, class_name, None)
                    if meta_cls:
                        break
                except Exception:
                    continue

            if not meta_cls:
                return cls._parse_quality_with_regex(path)

            meta = meta_cls(path)
            parts = []
            for attr in (
                "resource_pix",
                "resource_term",
                "video_encode",
                "audio_encode",
                "resource_effect",
                "web_source",
            ):
                val = getattr(meta, attr, None)
                if val and str(val) not in parts:
                    parts.append(str(val))
            if parts:
                return " / ".join(parts)
        except Exception as exc:
            logger.debug(f"NoticeTemplateEnhancer: MetaInfo 解析路径失败: {exc}")

        return cls._parse_quality_with_regex(path)

    @staticmethod
    def _parse_quality_with_regex(path: str) -> Optional[str]:
        parts = []
        patterns = [
            (r"(2160p|1080p|720p|480p)", lambda m: m.group(1).upper()),
            (r"(WEB-DL|WEBRip|BluRay|BDRip|HDTV|REMUX)", lambda m: m.group(1)),
            (r"(H\.?265|H\.?264|x265|x264|AV1)", lambda m: m.group(1).upper()),
            (r"(DDP\s?\d\.\d|Atmos|TrueHD|DTS-HD|AAC|FLAC)", lambda m: m.group(1)),
            (r"(DV|DoVi|HDR10\+?|HDR)", lambda m: m.group(1)),
        ]
        import re

        for pattern, formatter in patterns:
            match = re.search(pattern, path, re.IGNORECASE)
            if match:
                parts.append(formatter(match))
        return " / ".join(parts) if parts else None

    # -------------------- 发送接管 --------------------

    def _send_with_injected_kwargs(self, *args, **kwargs) -> bool:
        """
        调用 V3 官方通知服务/基类方法发送已注入 library_quality 的通知。
        成功返回 True；失败返回 False，由上层回退到默认通知。
        """
        # 1. 优先 app.sdk.services.NotificationHelper
        helper = self._get_notification_helper()
        if helper is not None:
            for method_name in ("post_message", "send", "send_message", "notify"):
                func = getattr(helper, method_name, None)
                if not callable(func):
                    continue
                filtered_args, filtered_kwargs = self._prepare_send_call(func, args, kwargs)
                try:
                    res = func(*filtered_args, **filtered_kwargs)
                    if inspect.isawaitable(res):
                        res = self._await_coroutine_safely(res)
                        if res is None:
                            continue
                    return True
                except Exception as exc:
                    logger.debug(
                        f"NoticeTemplateEnhancer: NotificationHelper.{method_name} 失败: {exc}"
                    )
                    continue

        # 2. 回退基类 _PluginBase.post_message（显式调用，避免命中自身覆盖）
        base_post = getattr(_PluginBase, "post_message", None)
        if callable(base_post) and base_post is not self.post_message:
            func = base_post.__get__(self, self.__class__)
            filtered_args, filtered_kwargs = self._prepare_send_call(func, args, kwargs)
            try:
                res = func(*filtered_args, **filtered_kwargs)
                if inspect.isawaitable(res):
                    res = self._await_coroutine_safely(res)
                    if res is None:
                        return False
                return True
            except Exception as exc:
                logger.debug(f"NoticeTemplateEnhancer: 基类 post_message 失败: {exc}")

        return False

    @staticmethod
    def _get_notification_helper() -> Any:
        try:
            import app.sdk.services as services_sdk

            helper_cls = getattr(services_sdk, "NotificationHelper", None)
            if helper_cls is None:
                return None
            if inspect.isclass(helper_cls):
                try:
                    return helper_cls()
                except Exception:
                    return None
            return helper_cls
        except Exception:
            return None

    @staticmethod
    def _prepare_send_call(func: Any, args: tuple, kwargs: dict[str, Any]) -> tuple[tuple, dict[str, Any]]:
        """
        根据目标发送方法签名准备参数，确保 library_quality 能透传。
        """
        try:
            sig = inspect.signature(func)
        except (TypeError, ValueError):
            return args, kwargs

        params = sig.parameters
        has_var_kw = any(p.kind == inspect.Parameter.VAR_KEYWORD for p in params.values())
        if has_var_kw:
            return args, kwargs

        allowed = set(params.keys())
        filtered_kwargs = {k: v for k, v in kwargs.items() if k in allowed}
        # 如果签名不支持 **kwargs，不强塞 library_quality，避免调用报错
        filtered_kwargs.pop("library_quality", None)
        return args, filtered_kwargs