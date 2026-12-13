import json
import threading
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
    plugin_desc = "全链路批处理：收集115文件，批量查元数据，批量落盘，最后触发CMS"
    plugin_icon = ""
    plugin_version = "0.0.3"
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
    _debounce_seconds = 10
    _path_mapping: Dict[str, str] = {}
    
    # [新增] 批处理队列，存放元组 (sha1, mapped_path)
    _batch_queue: List[Tuple[str, str]] = []
    _cms_timer: threading.Timer = None

    def init_plugin(self, config: Dict[str, Any] = None):
        config = config or {}
        self._enabled = bool(config.get("enabled", False))
        self._license = config.get("license", "")
        self._cms_url = (config.get("cms_url") or "").strip().rstrip("/")
        self._cms_token = config.get("cms_token", "cloud_media_sync")
        self._cms_sync_type = config.get("cms_sync_type", "lift_sync")
        self._overwrite = bool(config.get("overwrite", True))
        self._debounce_seconds = int(config.get("debounce_seconds", 10))
        
        mapping_data = config.get("path_mapping", "{}")
        if isinstance(mapping_data, str):
            try:
                self._path_mapping = json.loads(mapping_data) if mapping_data.strip() else {}
            except json.JSONDecodeError:
                logger.error("路径映射 JSON 格式错误，已重置为空")
                self._path_mapping = {}
        elif isinstance(mapping_data, dict):
            self._path_mapping = mapping_data
            
        # 初始化时清空队列
        self._batch_queue = []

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
            {
                "component": "VRow",
                "content": [
                    {
                        "component": "VCol", "props": {"cols": 12, "md": 6},
                        "content": [{"component": "VSwitch", "props": {"model": "enabled", "label": "启用插件", "messages": "开启后监听115事件", "hide-details": False, "color": "primary"}}]
                    },
                    {
                        "component": "VCol", "props": {"cols": 12, "md": 6},
                        "content": [{"component": "VSwitch", "props": {"model": "overwrite", "label": "覆盖已有元数据", "messages": "存在JSON时是否覆盖", "hide-details": False, "color": "primary"}}]
                    }
                ]
            },
            {
                "component": "VRow",
                "content": [
                    {
                        "component": "VCol", "props": {"cols": 12},
                        "content": [{"component": "VTextField", "props": {"model": "license", "label": "115中心化服务 License", "placeholder": "请输入你的授权码", "type": "password", "hint": "填错会导致无法从中心服务器获取元数据", "persistent-hint": True}}]
                    }
                ]
            },
            {
                "component": "VRow",
                "content": [
                    {
                        "component": "VCol", "props": {"cols": 12, "md": 6},
                        "content": [{"component": "VTextField", "props": {"model": "cms_url", "label": "CMS 地址", "placeholder": "例如 http://192.168.1.100:9527"}}]
                    },
                    {
                        "component": "VCol", "props": {"cols": 12, "md": 6},
                        "content": [{"component": "VTextField", "props": {"model": "cms_token", "label": "CMS API Token", "placeholder": "cloud_media_sync"}}]
                    }
                ]
            },
            {
                "component": "VRow",
                "content": [
                    {
                        "component": "VCol", "props": {"cols": 12, "md": 6},
                        "content": [{"component": "VSelect", "props": {"model": "cms_sync_type", "label": "CMS 同步模式", "items": [{"title": "增量同步 (lift_sync)", "value": "lift_sync"}, {"title": "自动整理 (auto_organize)", "value": "auto_organize"}]}}]
                    },
                    {
                        "component": "VCol", "props": {"cols": 12, "md": 6},
                        "content": [{"component": "VTextField", "props": {"model": "debounce_seconds", "label": "批处理延迟 (秒)", "type": "number", "hint": "收集多久后开始统一处理并通知 CMS", "persistent-hint": True}}]
                    }
                ]
            },
            {
                "component": "VRow",
                "content": [
                    {
                        "component": "VCol", "props": {"cols": 12},
                        "content": [{"component": "VTextarea", "props": {"model": "path_mapping", "label": "路径映射 (JSON格式)", "placeholder": '{\n  "/电影": "/mnt/115/电影"\n}', "rows": 6, "auto-grow": True, "hint": "左边是云端路径，右边是本地真实挂载路径（给神医读的路径）", "persistent-hint": True}}]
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
            "debounce_seconds": self._debounce_seconds,
            "path_mapping": mapping_str
        }

        return schema, default_data

    def get_page(self) -> List[dict]:
        return []

    def stop_service(self):
        if self._cms_timer and self._cms_timer.is_alive():
            self._cms_timer.cancel()
            self._cms_timer = None
        self._batch_queue.clear()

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
            return

        mapped_path = self._map_path(dest_path)
        if not mapped_path:
            return

        logger.info(f"【队列捕获】收录 115 媒体: {self._field(item, 'name')}，SHA1: {sha1}")
        
        # [核心改动] 入队
        self._batch_queue.append((sha1, mapped_path))
        
        # 触发防抖计时
        self._debounce_process()

    def _debounce_process(self):
        """防抖重置计时器"""
        if self._cms_timer and self._cms_timer.is_alive():
            self._cms_timer.cancel()
        
        self._cms_timer = threading.Timer(self._debounce_seconds, self._execute_batch)
        self._cms_timer.daemon = True
        self._cms_timer.start()
        logger.debug(f"队列更新，共 {len(self._batch_queue)} 个文件，等待 {self._debounce_seconds} 秒后处理...")

    def _execute_batch(self):
        """[核心改动] 统一批处理执行"""
        if not self._batch_queue:
            return
            
        logger.info(f"【批次开始】开始处理 {len(self._batch_queue)} 个文件的元数据...")
        
        # 1. 提取所有 SHA1 去重
        sha1_list = list(set([task[0] for task in self._batch_queue]))
        
        # 2. 一次性向中心服务器批量查询
        center = CenterClient(license=self._license)
        mediainfo_map = center.fetch_mediainfo_batch(sha1_list)
        
        if not mediainfo_map:
            logger.warning("该批次所有文件均未查找到元数据，清理队列。")
            self._batch_queue.clear()
            return

        # 3. 逐个落盘
        storage_handler = MediainfoStorage()
        success_count = 0
        
        for sha1, mapped_path in self._batch_queue:
            mediainfo = mediainfo_map.get(sha1)
            if not mediainfo:
                continue
                
            json_path = storage_handler.save_mediainfo(mapped_path, mediainfo, overwrite=self._overwrite)
            if json_path:
                success_count += 1

        # 4. 触发 CMS (如果至少有一个成功写入)
        if success_count > 0 and self._cms_url:
            logger.info("【批次结束】元数据落盘完毕，正在通知 CMS 进行同步...")
            cms = CmsClient(url=self._cms_url, token=self._cms_token)
            cms.trigger_sync(sync_type=self._cms_sync_type)
        
        # 5. 清理队列
        self._batch_queue.clear()
        logger.info("批处理任务完成，队列已清空。")

    def _map_path(self, original_path: str) -> str:
        if not self._path_mapping:
            return original_path
        for src, dst in self._path_mapping.items():
            if original_path.startswith(src):
                return original_path.replace(src, dst, 1)
        return original_path