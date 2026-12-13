import json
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
        
        mapping_data = config.get("path_mapping", "{}")
        if isinstance(mapping_data, str):
            try:
                self._path_mapping = json.loads(mapping_data) if mapping_data.strip() else {}
            except json.JSONDecodeError:
                logger.error("路径映射 JSON 格式错误，已重置为空")
                self._path_mapping = {}
        elif isinstance(mapping_data, dict):
            self._path_mapping = mapping_data

    def get_state(self) -> bool:
        return self._enabled

    @staticmethod
    def get_command() -> List[Dict[str, Any]]:
        return []

    def get_api(self) -> List[Dict[str, Any]]:
        return []

    def get_form(self) -> Tuple[List[dict], Dict[str, Any]]:
        mapping_str = json.dumps(self._path_mapping, indent=2, ensure_ascii=False) if self._path_mapping else '{\n  "/电影": "/mnt/115/电影"\n}'
        
        schema = [
            # 第一行：基础配置 (2列)
            {
                "component": "VRow",
                "content": [
                    {
                        "component": "VCol",
                        "props": {"cols": 12, "md": 6},
                        "content": [
                            {
                                "component": "VSwitch",
                                "props": {
                                    "model": "enabled",
                                    "label": "启用插件",
                                    "messages": "开启后监听115事件",
                                    "hide-details": False,
                                    "color": "primary"
                                }
                            }
                        ]
                    },
                    {
                        "component": "VCol",
                        "props": {"cols": 12, "md": 6},
                        "content": [
                            {
                                "component": "VSwitch",
                                "props": {
                                    "model": "overwrite",
                                    "label": "覆盖已有元数据",
                                    "messages": "存在JSON时是否覆盖",
                                    "hide-details": False,
                                    "color": "primary"
                                }
                            }
                        ]
                    }
                ]
            },
            # 第二行：License (全宽)
            {
                "component": "VRow",
                "content": [
                    {
                        "component": "VCol",
                        "props": {"cols": 12},
                        "content": [
                            {
                                "component": "VTextField",
                                "props": {
                                    "model": "license",
                                    "label": "115中心化服务 License",
                                    "placeholder": "请输入你的授权码",
                                    "type": "password",
                                    "hint": "填错会导致无法从中心服务器获取元数据",
                                    "persistent-hint": True
                                }
                            }
                        ]
                    }
                ]
            },
            # 第三行：CMS 地址 + Token (2列)
            {
                "component": "VRow",
                "content": [
                    {
                        "component": "VCol",
                        "props": {"cols": 12, "md": 6},
                        "content": [
                            {
                                "component": "VTextField",
                                "props": {
                                    "model": "cms_url",
                                    "label": "CMS 地址",
                                    "placeholder": "例如 http://192.168.1.100:9527"
                                }
                            }
                        ]
                    },
                    {
                        "component": "VCol",
                        "props": {"cols": 12, "md": 6},
                        "content": [
                            {
                                "component": "VTextField",
                                "props": {
                                    "model": "cms_token",
                                    "label": "CMS API Token",
                                    "placeholder": "cloud_media_sync"
                                }
                            }
                        ]
                    }
                ]
            },
            # 第四行：同步模式 (半宽，因为另一边开关上去了)
            {
                "component": "VRow",
                "content": [
                    {
                        "component": "VCol",
                        "props": {"cols": 12, "md": 6},
                        "content": [
                            {
                                "component": "VSelect",
                                "props": {
                                    "model": "cms_sync_type",
                                    "label": "CMS 同步模式",
                                    "items": [
                                        {"title": "增量同步 (lift_sync)", "value": "lift_sync"},
                                        {"title": "自动整理 (auto_organize)", "value": "auto_organize"}
                                    ]
                                }
                            }
                        ]
                    }
                ]
            },
            # 第五行：路径映射大文本框 (全宽)
            {
                "component": "VRow",
                "content": [
                    {
                        "component": "VCol",
                        "props": {"cols": 12},
                        "content": [
                            {
                                "component": "VTextarea",
                                "props": {
                                    "model": "path_mapping",
                                    "label": "路径映射 (JSON格式)",
                                    "placeholder": '{\n  "/电影": "/mnt/115/电影"\n}',
                                    "rows": 6,
                                    "auto-grow": True,
                                    "hint": "左边是云端路径，右边是本地真实挂载路径（给神医读的路径）",
                                    "persistent-hint": True
                                }
                            }
                        ]
                    }
                ]
            }
        ]

        default_data = {
            "enabled": self._enabled,
            "license": self._license,
            "cms_url": self._cms_url,
            "cms_token": self._cms_token,
            "cms_sync_type": self._cms_sync_type,
            "overwrite": self._overwrite,
            "path_mapping": mapping_str
        }

        return schema, default_data

    def get_page(self) -> List[dict]:
        return []

    def stop_service(self):
        pass

    @staticmethod
    def _field(value, key, default=None):
        if isinstance(value, Mapping):
            return value.get(key, default)
        return getattr(value, key, default)

    @eventmanager.register(EventType.TransferComplete)
    def monitor(self, event: Event):
        if not self._enabled or not self._license:
            return

        data = event.event_data
        if not data:
            return

        transfer = self._field(data, "transferinfo")
        if not self._field(transfer, "success", False):
            return

        item = self._field(transfer, "target_item")
        directory = self._field(transfer, "target_diritem")
        storage = self._field(directory, "storage") or self._field(item, "storage")

        if storage not in ("u115", "115网盘Plus", "CloudDrive储存"):
            logger.debug(f"非目标存储类型（当前: {storage}），忽略。")
            return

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

        mapped_path = self._map_path(dest_path)
        if not mapped_path:
            logger.error(f"路径映射失败，原路径: {dest_path}")
            return

        center = CenterClient(license=self._license)
        mediainfo = center.fetch_mediainfo_by_sha1(sha1)
        if not mediainfo:
            logger.warning(f"中心化服务未找到 SHA1 [{sha1}] 的元数据。")
            return

        storage_handler = MediainfoStorage()
        json_path = storage_handler.save_mediainfo(mapped_path, mediainfo, overwrite=self._overwrite)
        if not json_path:
            return

        cms = CmsClient(url=self._cms_url, token=self._cms_token)
        cms.trigger_sync(sync_type=self._cms_sync_type)

    def _map_path(self, original_path: str) -> str:
        if not self._path_mapping:
            return original_path
        for src, dst in self._path_mapping.items():
            if original_path.startswith(src):
                return original_path.replace(src, dst, 1)
        return original_path