"""
订阅助手（增强版）自定义补丁

功能：
1. 无下载记录豁免洗版时限（全集洗版 + 分集洗版）
2. 洗版巡检排除指定二级分类

设计原则：
- 不复制业务逻辑，只做边界包装
- 幂等：重复 init_plugin 不会叠加包装
- 失败可降级：补丁失效只告警，不影响主流程
- 分类排除只影响洗版巡检入口，不影响其他订阅流程
"""
import functools
import logging
from typing import Optional

logger = logging.getLogger(__name__)

try:
    from app.modules.themoviedb import CategoryHelper
except ImportError:
    try:
        from app.chain.tmdb import CategoryHelper  # 兼容部分版本
    except ImportError:
        CategoryHelper = None

# 默认排除的二级分类；如后续 PluginConfig 增加 best_version_exclude_categories 字段会自动优先读取
DEFAULT_EXCLUDE_CATEGORIES = ["日番", "国漫", "欧美漫", "儿童"]


class CustomPatchManager:
    def __init__(self, plugin_instance):
        self.plugin = plugin_instance
        self.category_helper = CategoryHelper() if CategoryHelper else None
        # 同一轮洗版巡检内的分类判断缓存，避免对同一订阅重复识别
        self._category_cache = {}

    def apply_patches(self):
        applied = []
        if self._patch_timeout_exemption():
            applied.append("无下载记录豁免洗版时限")
        if self._patch_category_filter():
            applied.append("洗版排除指定二级分类")
        if applied:
            logger.info(f"【订阅助手补丁】已应用：{'、'.join(applied)}")
        else:
            logger.warning("【订阅助手补丁】没有补丁生效，请检查插件版本是否匹配")

    # ---------- 通用幂等包装 ----------
    @staticmethod
    def _wrap_method(owner, name, wrapper_factory) -> bool:
        current = getattr(owner, name, None)
        if current is None:
            logger.warning(f"【订阅助手补丁】未找到方法 {name}，跳过")
            return False
        # 已包装过则先恢复原始方法，避免重复 init 叠加包装
        if getattr(current, "_custom_patch_wrapped", False):
            original = getattr(current, "_custom_patch_original", None)
            if original is None:
                return False
            setattr(owner, name, original)
            current = original
        try:
            wrapped = wrapper_factory(current)
        except Exception as err:
            logger.warning(f"【订阅助手补丁】包装 {name} 失败：{err}")
            return False
        setattr(wrapped, "_custom_patch_wrapped", True)
        setattr(wrapped, "_custom_patch_original", current)
        setattr(owner, name, wrapped)
        return True

    # ---------- 1. 无下载记录豁免洗版时限 ----------
    def _patch_timeout_exemption(self) -> bool:
        manager = self

        def make_full_wrapper(original):
            @functools.wraps(original)
            def patched(subscribe):
                days = original(subscribe)
                if not days:
                    return days
                if manager._has_download_history(subscribe) is False:
                    logger.info(
                        f"【订阅助手补丁】{getattr(subscribe, 'name', '未知')} 无下载记录，豁免洗版时限"
                    )
                    return 0
                return days
            return patched

        def make_episode_wrapper(original):
            @functools.wraps(original)
            def patched(subscribe, mediainfo=None):
                if manager._has_download_history(subscribe) is False:
                    logger.info(
                        f"【订阅助手补丁】{getattr(subscribe, 'name', '未知')} 无下载记录，豁免分集洗版时限"
                    )
                    return False
                return original(subscribe, mediainfo)
            return patched

        ok_full = self._wrap_method(self.plugin, "_best_version_timeout_days", make_full_wrapper)
        ok_episode = self._wrap_method(self.plugin, "_episode_best_version_overdue", make_episode_wrapper)
        return ok_full or ok_episode

    def _has_download_history(self, subscribe) -> Optional[bool]:
        """True=有下载记录，False=确认无记录，None=不可判定（保守不豁免）。"""
        oper = getattr(self.plugin, "_downloadhistory_oper", None)
        if not oper or not subscribe:
            return None
        try:
            mtype = getattr(subscribe, "type", None)
            media_source = getattr(subscribe, "media_source", None)
            media_id = getattr(subscribe, "media_id", None)
            if mtype == "电影":
                histories = oper.get_last_by(
                    mtype=mtype,
                    title=getattr(subscribe, "name", None),
                    year=getattr(subscribe, "year", None),
                    media_source=media_source,
                    media_id=media_id,
                )
            else:
                season = getattr(subscribe, "season", None)
                histories = oper.get_last_by(
                    mtype=mtype,
                    title=getattr(subscribe, "name", None),
                    year=getattr(subscribe, "year", None),
                    season=f"S{int(season):02d}" if season is not None else None,
                    media_source=media_source,
                    media_id=media_id,
                )
        except Exception as err:
            logger.warning(
                f"【订阅助手补丁】查询下载历史失败 {getattr(subscribe, 'name', '')}: {err}"
            )
            return None
        return bool(histories)

    # ---------- 2. 洗版排除指定二级分类 ----------
    def _patch_category_filter(self) -> bool:
        manager = self

        def make_wrapper(original):
            @functools.wraps(original)
            def patched(*args, **kwargs):
                oper = getattr(manager.plugin, "_subscribe_oper", None)
                if not oper:
                    return original(*args, **kwargs)
                # 本轮巡检内复用分类判断结果
                manager._category_cache = {}
                original_list = oper.list
                list_is_instance_attr = "list" in oper.__dict__

                def filtered_list(*a, **kw):
                    subs = original_list(*a, **kw)
                    if not subs:
                        return subs
                    return [s for s in subs if not manager._should_skip_category(s)]

                try:
                    # 只在洗版巡检期间临时过滤订阅列表，循环内自然 continue
                    oper.list = filtered_list
                    return original(*args, **kwargs)
                finally:
                    if list_is_instance_attr:
                        oper.list = original_list
                    else:
                        try:
                            del oper.list
                        except AttributeError:
                            pass
                    manager._category_cache = {}
            return patched

        return self._wrap_method(self.plugin, "run_best_version_check", make_wrapper)

    def _exclude_categories(self) -> list:
        cfg = getattr(self.plugin, "_config", None)
        custom = getattr(cfg, "best_version_exclude_categories", None) if cfg else None
        if isinstance(custom, str) and custom.strip():
            return [
                c.strip()
                for c in custom.replace("，", ",").split(",")
                if c.strip()
            ]
        return list(DEFAULT_EXCLUDE_CATEGORIES)

    def _should_skip_category(self, subscribe) -> bool:
        categories = self._exclude_categories()
        if not categories or not subscribe:
            return False
        sid = getattr(subscribe, "id", None)
        if sid is not None and sid in self._category_cache:
            return self._category_cache[sid]
        try:
            result = self._evaluate_exclude_category(subscribe, categories)
        except Exception as err:
            logger.warning(
                f"【订阅助手补丁】分类判断失败 {getattr(subscribe, 'name', '')}: {err}"
            )
            result = False
        if sid is not None:
            self._category_cache[sid] = result
        return result

    def _evaluate_exclude_category(self, subscribe, categories) -> bool:
        mediainfo = None
        try:
            mediainfo = self.plugin._recognize_mediainfo(subscribe)
        except Exception:
            mediainfo = None
        names = self._collect_category_names(subscribe, mediainfo)
        if not names:
            return False
        hit = names & set(categories)
        if hit:
            logger.info(
                f"【订阅助手补丁】{getattr(subscribe, 'name', '')} 命中排除分类 {sorted(hit)}，跳过洗版"
            )
            return True
        return False

    def _collect_category_names(self, subscribe, mediainfo) -> set:
        names = set()
        if mediainfo:
            for attr in ("category", "categories", "genres"):
                self._collect_values(getattr(mediainfo, attr, None), names)
        # CategoryHelper 只作补充；API 不匹配或不可用时静默跳过，不阻塞主流程
        helper = self.category_helper
        if helper:
            tmdb_id = getattr(subscribe, "media_id", None) or getattr(subscribe, "tmdbid", None)
            mtype = getattr(mediainfo, "type", None) if mediainfo else getattr(subscribe, "type", None)
            if tmdb_id and mtype:
                for method_name in ("get_tmdb_category", "get_category", "get_media_category"):
                    method = getattr(helper, method_name, None)
                    if not callable(method):
                        continue
                    try:
                        result = method(tmdb_id, mtype)
                    except TypeError:
                        try:
                            result = method(tmdb_id=tmdb_id, mtype=mtype)
                        except Exception:
                            continue
                    except Exception:
                        continue
                    self._collect_values(result, names)
                    break
        return {n for n in names if n}

    @staticmethod
    def _collect_values(value, names: set):
        if value is None:
            return
        if isinstance(value, str):
            names.add(value)
            return
        if isinstance(value, dict):
            for v in value.values():
                CustomPatchManager._collect_values(v, names)
            return
        if isinstance(value, (list, tuple, set)):
            for v in value:
                CustomPatchManager._collect_values(v, names)
            return
        # 兼容 TMDB genre 对象等
        for attr in ("name", "title", "category"):
            nested = getattr(value, attr, None)
            if isinstance(nested, str):
                names.add(nested)


def apply_all_patches(plugin_instance):
    """对外暴露的统一入口，保持与插件 init_plugin 中的调用方式一致。"""
    CustomPatchManager(plugin_instance).apply_patches()