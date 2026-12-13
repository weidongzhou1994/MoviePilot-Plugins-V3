import os
import time
import json
from collections.abc import Mapping
from threading import RLock
from typing import List, Tuple, Dict, Any

from apscheduler.triggers.cron import CronTrigger

from app.sdk.events import Event, eventmanager
from app.schemas.types import EventType
from app.sdk.network import RequestUtils
from app.sdk.plugin import _PluginBase
# 框架自带的 logger，会自动生成对应的日志文件
from app.sdk.logging import logger

from .center_client import CenterClient
from .storage import MediainfoStorage


class CenterStrmTrigger(_PluginBase):
    """利用静默调度，批量查询115元数据并通知CMS生成STRM。"""

    plugin_name = "中心化STRM触发器"
    plugin_desc = "监听115整理或刮削事件，静默防抖后批量补全元数据并通知CMS生成STRM"
    plugin_icon = "https://raw.githubusercontent.com/imaliang/MoviePilot-Plugins/main/icons/cms.png"
    plugin_version = "0.0.1"
    plugin_author = "Weidong Zhou"
    author_url = ""
    plugin_config_prefix = "centerstrmtrigger_"
    plugin_order = 1
    auth_level = 1

    def __init__(self):
        super().__init__()
        self._lock = RLock()
        self._enabled = False
        self._license = ""
        self._cms_notify_type = "lift_sync"
        self._cms_domain = ""
        self._cms_api_token = ""
        self._overwrite = True
        self._path_mapping: Dict[str, str] = {}
        
        # 批处理队列状态
        self._batch_queue: List[Tuple[str, str]] = []
        self._last_event_time = 0
        self._wait_notify_count = 0

    def init_plugin(self, config: dict = None):
        config = config or {}
        with self._lock:
            self._enabled = bool(config.get("enabled", False))
            self._license = config.get("license", "")
            self._cms_notify_type = config.get("cms_notify_type") or "lift_sync"
            self._cms_domain = (config.get("cms_domain") or "").strip().rstrip("/")
            self._cms_api_token = config.get("cms_api_token") or ""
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

            self._batch_queue.clear()
            self._last_event_time = 0
            self._wait_notify_count = 0
            
            # ================= 关键的一行 =================
            logger.info("中心化STRM触发器插件已启动，等待媒体事件...")
            # ==============================================

    def get_state(self) -> bool:
        return self._enabled

    def get_service(self) -> List[Dict[str, Any]]:
        """注册每分钟执行一次的静默检查任务"""
        if self._enabled:
            return [{
                "id": "CenterStrmTrigger",
                "name": "中心化STRM触发器静默检查",
                "trigger": CronTrigger.from_crontab("* * * * *"),
                "func": self._process_batch,
                "kwargs": {}
            }]
        return []

    @staticmethod
    def get_command() -> List[Dict[str, Any]]:
        return []

    def get_api(self) -> List[Dict[str, Any]]:
        return []

    def get_form(self) -> Tuple[List[dict], Dict[str, Any]]:
        mapping_str = json.dumps(self._path_mapping, indent=2, ensure_ascii=False) if self._path_mapping else '{\n  "/电影": "/mnt/115/电影"\n}'
        
        schema = [
            {
                "component": "VForm",
                "content": [
                    {
                        "component": "VRow",
                        "content": [
                            {"component": "VCol", "props": {"cols": 12, "md": 6}, "content": [{"component": "VSwitch", "props": {"model": "enabled", "label": "启用插件"}}]},
                            {"component": "VCol", "props": {"cols": 12, "md": 6}, "content": [{"component": "VSwitch", "props": {"model": "overwrite", "label": "覆盖已有元数据"}}]}
                        ]
                    },
                    {
                        "component": "VRow",
                        "content": [
                            {"component": "VCol", "props": {"cols": 12, "md": 12}, "content": [{"component": "VTextField", "props": {"model": "license", "label": "115中心化服务 License", "type": "password"}}]}
                        ]
                    },
                    {
                        "component": "VRow",
                        "content": [
                            {"component": "VCol", "props": {"cols": 12, "md": 6}, "content": [{"component": "VTextField", "props": {"model": "cms_domain", "label": "CMS地址"}}]},
                            {"component": "VCol", "props": {"cols": 12, "md": 6}, "content": [{"component": "VTextField", "props": {"model": "cms_api_token", "label": "CMS_API_TOKEN"}}]}
                        ]
                    },
                    {
                        "component": "VRow",
                        "content": [
                            {"component": "VCol", "props": {"cols": 12}, "content": [{"component": "VSelect", "props": {"model": "cms_notify_type", "label": "CMS 通知类型", "items": [{"title": "增量同步", "value": "lift_sync"}, {"title": "增量同步+自动整理", "value": "auto_organize"}]}}]}
                        ]
                    },
                    {
                        "component": "VRow",
                        "content": [
                            {"component": "VCol", "props": {"cols": 12}, "content": [{"component": "VTextarea", "props": {"model": "path_mapping", "label": "路径映射 (JSON格式)", "rows": 5, "auto-grow": True, "hint": "将云端路径映射为本地真实挂载路径", "persistent-hint": True}}]}
                        ]
                    },
                    {
                        "component": "VRow",
                        "content": [
                            {"component": "VCol", "props": {"cols": 12}, "content": [{"component": "VAlert", "props": {"type": "info", "variant": "tonal", "text": "收到云盘整理/刮削事件后，会有1分钟静默等待。静默后将批量查询中心化元数据并写入 JSON，最后通知 CMS 进行 STRM 生成。"}}]}
                        ]
                    }
                ]
            }
        ]

        return schema, {
            "enabled": self._enabled,
            "license": self._license,
            "overwrite": self._overwrite,
            "cms_notify_type": self._cms_notify_type,
            "cms_api_token": self._cms_api_token,
            "cms_domain": self._cms_domain,
            "path_mapping": mapping_str
        }

    def get_page(self) -> List[dict]:
        return []

    @staticmethod
    def _field(value, key, default=None):
        if isinstance(value, Mapping):
            return value.get(key, default)
        return getattr(value, key, default)

    @eventmanager.register([EventType.TransferComplete, EventType.MetadataScrape])
    def monitor(self, event: Event):
        if not event:
            return
        with self._lock:
            if not self._enabled or not self._license or not self._cms_domain:
                return
                
            data = event.event_data
            item = None
            
            if event.event_type == EventType.TransferComplete:
                transfer = self._field(data, "transferinfo")
                if not self._field(transfer, "success", False):
                    return
                item = self._field(transfer, "target_item")
                directory = self._field(transfer, "target_diritem")
                storage = self._field(directory, "storage") or self._field(item, "storage")
            elif event.event_type == EventType.MetadataScrape:
                item = self._field(data, "fileitem")
                storage = self._field(item, "storage")
            else:
                return
                
            if storage not in ("u115", "115网盘Plus", "CloudDrive储存"):
                return

            sha1 = self._field(item, "hash") or self._field(data, "hash")
            dest_path = self._field(item, "path") or self._field(data, "path")
            
            if not sha1 or not dest_path:
                return
                
            mapped_path = self._map_path(dest_path)
            if not mapped_path:
                return
                
            task = (sha1, mapped_path)
            if task not in self._batch_queue:
                self._batch_queue.append(task)
                self._wait_notify_count += 1
                logger.info(f"【队列收录】收到云盘媒体事件：{self._field(item, 'name') or '未知媒体'}")
            
            self._last_event_time = int(time.time())

    def _process_batch(self):
        """静默超过60秒或累计超过1000次事件后统一处理"""
        with self._lock:
            if not self._enabled or not self._batch_queue:
                return
            if self._wait_notify_count <= 1000 and int(time.time()) - self._last_event_time <= 60:
                return

            logger.info(f"【批次开始】静默检查通过，开始处理 {len(self._batch_queue)} 个文件的元数据...")
            
            # 1. 批量查中心化服务
            sha1_list = list(set([task[0] for task in self._batch_queue]))
            center = CenterClient(license=self._license)
            mediainfo_map = center.fetch_mediainfo_batch(sha1_list)
            
            # 2. 落盘
            if mediainfo_map:
                storage_handler = MediainfoStorage()
                success_count = 0
                for sha1, mapped_path in self._batch_queue:
                    mediainfo = mediainfo_map.get(sha1)
                    if mediainfo:
                        if storage_handler.save_mediainfo(mapped_path, mediainfo, overwrite=self._overwrite):
                            success_count += 1
                logger.info(f"元数据落盘完成，共成功写入 {success_count} 个 JSON 文件。")
            else:
                logger.warning("中心化服务未查到任何元数据，跳过落盘。")

            # 3. 无条件通知 CMS 生成 STRM
            if self._cms_domain and self._cms_api_token:
                try:
                    response = RequestUtils(timeout=30).get_res(
                        f"{self._cms_domain}/api/sync/lift_by_token",
                        params={"token": self._cms_api_token, "type": self._cms_notify_type},
                    )
                    if response is not None and 200 <= response.status_code < 300:
                        logger.info("【批次结束】通知 CMS 执行增量同步成功")
                    elif response is not None:
                        logger.error(f"通知 CMS 失败，状态码：{response.status_code}")
                    else:
                        logger.error("通知 CMS 失败，未获取到返回信息")
                except Exception as error:
                    logger.error(f"通知 CMS 发生异常：{type(error).__name__}")
            
            self._clear_queue()

    def _clear_queue(self):
        self._batch_queue.clear()
        self._wait_notify_count = 0
        self._last_event_time = 0

    def stop_service(self):
        with self._lock:
            self._enabled = False
            self._clear_queue()

    def _map_path(self, original_path: str) -> str:
        """将云端路径映射为本地 STRM 路径"""
        if not self._path_mapping:
            base, _ = os.path.splitext(original_path)
            return f"{base}.strm"
            
        for src, dst in self._path_mapping.items():
            if original_path.startswith(src):
                new_path = original_path.replace(src, dst, 1)
                base, _ = os.path.splitext(new_path)
                return f"{base}.strm"
                
        base, _ = os.path.splitext(original_path)
        return f"{base}.strm"