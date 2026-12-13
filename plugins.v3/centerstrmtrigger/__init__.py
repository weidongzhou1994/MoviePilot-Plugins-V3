import os
import json
import time
import logging
from collections.abc import Mapping
from threading import RLock
from typing import List, Tuple, Dict, Any

from apscheduler.triggers.cron import CronTrigger

from app.plugins import _PluginBase
from app.sdk.events import Event, eventmanager
from app.schemas.types import EventType

from .center_client import CenterClient
from .cms_client import CmsClient
from .storage import MediainfoStorage

# ================= [新增] 独立日志配置 =================
logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)

# 确保日志目录存在
log_dir = "/config/plugins"
os.makedirs(log_dir, exist_ok=True)
log_file = os.path.join(log_dir, "centerstrmtrigger.log")

# 避免热重载时重复添加 Handler 导致日志重复
if not any(isinstance(h, logging.FileHandler) and h.baseFilename == log_file for h in logger.handlers):
    file_handler = logging.FileHandler(log_file, encoding="utf-8")
    formatter = logging.Formatter('%(asctime)s [%(levelname)s] %(message)s')
    file_handler.setFormatter(formatter)
    logger.addHandler(file_handler)
# ======================================================


class CenterStrmTrigger(_PluginBase):
    plugin_name = "中心化STRM触发器"
    plugin_desc = "利用调度器实现静默防抖，批量查元数据并生成STRM"
    plugin_icon = ""
    plugin_version = "0.0.1"
    plugin_author = "Weidong Zhou"
    author_url = ""
    plugin_config_prefix = "centerstrmtrigger_"
    plugin_order = 20
    auth_level = 1

    def __init__(self):
        super().__init__()
        self._lock = RLock()
        self._enabled = False
        self._license = ""
        self._cms_url = ""
        self._cms_token = "cloud_media_sync"
        self._cms_sync_type = "lift_sync"
        self._overwrite = True
        self._path_mapping: Dict[str, str] = {}
        
        # 核心队列状态
        self._batch_queue: List[Tuple[str, str]] = []
        self._last_event_time = 0
        self._wait_notify_count = 0

    def init_plugin(self, config: dict = None):
        config = config or {}
        with self._lock:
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
                except Exception as e:
                    logger.error(f"路径映射 JSON 格式错误: {e}")
                    self._path_mapping = {}
            elif isinstance(mapping_data, dict):
                self._path_mapping = mapping_data
            
            # 重置批次
            self._batch_queue.clear()
            self._last_event_time = 0
            self._wait_notify_count = 0
            
            logger.info("中心化STRM触发器插件初始化完成。")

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
                "component": "VRow", "content": [
                    {"component": "VCol", "props": {"cols": 12, "md": 6}, "content": [{"component": "VSwitch", "props": {"model": "enabled", "label": "启用插件", "messages": "开启后监听115事件", "hide-details": False, "color": "primary"}}]},
                    {"component": "VCol", "props": {"cols": 12, "md": 6}, "content": [{"component": "VSwitch", "props": {"model": "overwrite", "label": "覆盖已有元数据", "messages": "存在JSON时是否覆盖", "hide-details": False, "color": "primary"}}]}
                ]
            },
            {
                "component": "VRow", "content": [
                    {"component": "VCol", "props": {"cols": 12}, "content": [{"component": "VTextField", "props": {"model": "license", "label": "115中心化服务 License", "placeholder": "请输入你的授权码", "type": "password", "hint": "填错会导致无法从中心服务器获取元数据", "persistent-hint": True}}]}
                ]
            },
            {
                "component": "VRow", "content": [
                    {"component": "VCol", "props": {"cols": 12, "md": 6}, "content": [{"component": "VTextField", "props": {"model": "cms_url", "label": "CMS 地址", "placeholder": "例如 http://192.168.1.100:9527"}}]},
                    {"component": "VCol", "props": {"cols": 12, "md": 6}, "content": [{"component": "VTextField", "props": {"model": "cms_token", "label": "CMS API Token", "placeholder": "cloud_media_sync"}}]}
                ]
            },
            {
                "component": "VRow", "content": [
                    {"component": "VCol", "props": {"cols": 12}, "content": [{"component": "VSelect", "props": {"model": "cms_sync_type", "label": "CMS 同步模式", "items": [{"title": "增量同步 (lift_sync)", "value": "lift_sync"}, {"title": "自动整理 (auto_organize)", "value": "auto_organize"}]}}]}
                ]
            },
            {
                "component": "VRow", "content": [
                    {"component": "VCol", "props": {"cols": 12}, "content": [{"component": "VTextarea", "props": {"model": "path_mapping", "label": "路径映射 (JSON格式)", "placeholder": '{\n  "/电影": "/mnt/115/电影"\n}', "rows": 6, "auto-grow": True, "hint": "左边是云端路径，右边是本地真实挂载路径（给神医读的路径）", "persistent-hint": True}}]}
                ]
            }
        ]
        default_data = {
            "enabled": self._enabled, "license": self._license, "cms_url": self._cms_url,
            "cms_token": self._cms_token, "cms_sync_type": self._cms_sync_type,
            "overwrite": self._overwrite, "path_mapping": mapping_str
        }
        return schema, default_data

    def get_page(self) -> List[dict]:
        return []

    @staticmethod
    def _field(value, key, default=None):
        if isinstance(value, Mapping):
            return value.get(key, default)
        return getattr(value, key, default)

    @eventmanager.register([EventType.TransferComplete, EventType.MetadataScrape])
    def monitor(self, event: Event):
        """从 V3 FileItem/TransferInfo 读取目标存储，合并相关云盘事件。"""
        if not event:
            return
        with self._lock:
            if not self._enabled or not self._license:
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
                
            # 去重后加入队列
            task = (sha1, mapped_path)
            if task not in self._batch_queue:
                self._batch_queue.append(task)
                logger.info(f"【队列收录】{self._field(item, 'name') or '未知媒体'}")
                
            self._wait_notify_count += 1
            self._last_event_time = int(time.time())

    def _process_batch(self):
        """静默超过60秒或累计超过1000次事件后统一处理"""
        with self._lock:
            if not self._enabled:
                return
            if not self._batch_queue:
                return
            # 如果静默期未到，且数量没爆仓，直接返回
            if self._wait_notify_count <= 1000 and int(time.time()) - self._last_event_time <= 60:
                return
                
            logger.info(f"【批次开始】静默检查通过，开始处理 {len(self._batch_queue)} 个文件的元数据...")
            
            # 1. 批量查
            sha1_list = list(set([task[0] for task in self._batch_queue]))
            center = CenterClient(license=self._license)
            mediainfo_map = center.fetch_mediainfo_batch(sha1_list)
            
            if not mediainfo_map:
                logger.warning("该批次文件未查到元数据。")
                self._clear_queue()
                return
                
            # 2. 逐个落盘
            storage_handler = MediainfoStorage()
            success_count = 0
            for sha1, mapped_path in self._batch_queue:
                mediainfo = mediainfo_map.get(sha1)
                if mediainfo:
                    if storage_handler.save_mediainfo(mapped_path, mediainfo, overwrite=self._overwrite):
                        success_count += 1
                        
            # 3. 通知 CMS
            if success_count > 0 and self._cms_url:
                logger.info("【批次结束】正在通知 CMS...")
                cms = CmsClient(url=self._cms_url, token=self._cms_token)
                cms.trigger_sync(sync_type=self._cms_sync_type)
                
            self._clear_queue()

    def _clear_queue(self):
        self._batch_queue.clear()
        self._wait_notify_count = 0
        self._last_event_time = 0

    def stop_service(self):
        """禁用后清理队列"""
        with self._lock:
            self._enabled = False
            self._clear_queue()
            logger.info("中心化STRM触发器插件已停止。")

    def _map_path(self, original_path: str) -> str:
        if not self._path_mapping:
            return original_path
        for src, dst in self._path_mapping.items():
            if original_path.startswith(src):
                return original_path.replace(src, dst, 1)
        return original_path