from collections.abc import Mapping
from typing import Any, Dict, List, Tuple

from app.plugins import _PluginBase
from app.sdk.events import Event, eventmanager
from app.schemas.types import EventType
from app.sdk.logging import logger

from .center_client import CenterClient
from .cms_client import CmsClient
from .storage import MediainfoStorage


class CenterStrmTrigger(_PluginBase):
    plugin_name = "中心化STRM触发器"
    plugin_desc = "仅针对115云盘文件，按SHA1补全X-mediainfo.json，并通知CMS生成STRM"
    plugin_icon = ""
    plugin_version = "0.0.1"
    plugin_author = "Weidong Zhou"
    author_url = ""
    plugin_config_prefix = "centerstrmtrigger_"
    plugin_order = 20
    auth_level = 1

    # 配置变量
    _enabled = False
    _license = ""
    _cms_url = ""
    _cms_token = "cloud_media_sync"
    _cms_sync_type = "lift_sync"
    _overwrite = True
    _path_mapping: Dict[str, str] = {}

    def init_plugin(self, config: Dict[str, Any] = None):
        config = config or {}
        self._enabled = bool(config.get("enabled", False))
        self._license = config.get("license", "")
        self._cms_url = (config.get("cms_url") or "").strip().rstrip("/")
        self._cms_token = config.get("cms_token", "cloud_media_sync")
        self._cms_sync_type = config.get("cms_sync_type", "lift_sync")
        self._overwrite = bool(config.get("overwrite", True))
        self._path_mapping = config.get("path_mapping", {})

    # ================= 必须实现的基础方法 =================
    def get_state(self) -> bool:
        return self._enabled

    @staticmethod
    def get_command() -> List[Dict[str, Any]]:
        return []

    def get_api(self) -> List[Dict[str, Any]]:
        return []

    def get_form(self) -> Tuple[List[dict], Dict[str, Any]]:
        return [], {
            "enabled": self._enabled,
            "license": self._license,
            "cms_url": self._cms_url,
            "cms_token": self._cms_token,
            "cms_sync_type": self._cms_sync_type,
            "overwrite": self._overwrite,
            "path_mapping": self._path_mapping
        }

    def get_page(self) -> List[dict]:
        return []

    def stop_service(self):
        pass
    # ======================================================

    @staticmethod
    def _field(value, key, default=None):
        """安全读取 V3 模型属性或字典字段"""
        if isinstance(value, Mapping):
            return value.get(key, default)
        return getattr(value, key, default)

    @eventmanager.register(EventType.TransferComplete)
    def monitor(self, event: Event):
        """监听整理完成事件，仅处理 115 存储。"""
        if not self._enabled or not self._license:
            return

        data = event.event_data
        if not data:
            return

        # 核心逻辑：严格对标 cmsnotify 的存储类型判断
        transfer = self._field(data, "transferinfo")
        if not self._field(transfer, "success", False):
            return

        item = self._field(transfer, "target_item")
        directory = self._field(transfer, "target_diritem")
        storage = self._field(directory, "storage") or self._field(item, "storage")

        if storage not in ("u115", "115网盘Plus", "CloudDrive储存"):
            logger.debug(f"非目标存储类型（当前: {storage}），忽略。")
            return

        # 提取 SHA1 与 目标路径
        sha1 = (
            self._field(item, "hash")
            or self._field(transfer, "hash")
            or self._field(data, "hash")
        )
        dest_path = (
            self._field(item, "path")
            or self._field(directory, "path")
            or self._field(transfer, "target_path")
        )

        if not sha1 or not dest_path:
            logger.debug("未提取到 SHA1 或目标路径，跳过。")
            return

        logger.info(f"【中心化触发器】捕获到 115 媒体: {self._field(item, 'name')}，SHA1: {sha1}")

        # 1. 路径映射（云端路径 -> 本地挂载/STRM 路径）
        mapped_path = self._map_path(dest_path)
        if not mapped_path:
            logger.error(f"路径映射失败，原路径: {dest_path}")
            return

        # 2. 查元数据
        center = CenterClient(license=self._license)
        mediainfo = center.fetch_mediainfo_by_sha1(sha1)
        if not mediainfo:
            logger.warning(f"中心化服务未找到 SHA1 [{sha1}] 的元数据。")
            return

        # 3. 落盘生成 X-mediainfo.json
        storage_handler = MediainfoStorage()
        json_path = storage_handler.save_mediainfo(mapped_path, mediainfo, overwrite=self._overwrite)
        if not json_path:
            return

        # 4. 触发 CMS
        cms = CmsClient(url=self._cms_url, token=self._cms_token)
        cms.trigger_sync(sync_type=self._cms_sync_type)

    def _map_path(self, original_path: str) -> str:
        """将云端路径转换为本地可写路径。"""
        if not self._path_mapping:
            return original_path
        for src, dst in self._path_mapping.items():
            if original_path.startswith(src):
                return original_path.replace(src, dst, 1)
        return original_path