"""
@Date         : 2026-12-10
@LastEditTime : 2026-12-11
@Author       : Weidong Zhou
@Function     : CMS 增量同步 & Emby 精准刷新
"""
import os
from collections.abc import Mapping
from typing import Any, Dict, List, Optional, Tuple

from app.sdk.events import Event, eventmanager
from app.sdk.logging import logger
from app.sdk.plugin import _PluginBase
from app.sdk.services import MediaServerHelper
from app.schemas.types import EventType

from .batch_manager import BatchManager
from .cms_client import CMSClient
from .config import PluginConfig
from .emby_client import EmbyClient
from .path_mapper import PathMapper
from .strm_calculator import StrmCalculator


class StrmEmbySync(_PluginBase):
    plugin_name = "CMS 增量同步 & Emby 精准刷新"
    plugin_desc = "触发 CMS 增量同步，精准计算 STRM 路径并打包批量刷新 Emby。"
    plugin_icon = "https://raw.githubusercontent.com/imaliang/MoviePilot-Plugins/main/icons/cms.png"
    plugin_version = "0.0.2"
    plugin_author = "Weidong Zhou"
    author_url = "https://github.com/weidongzhou1994"
    plugin_config_prefix = "strmembysync_"
    plugin_order = 50
    auth_level = 1

    def __init__(self):
        super().__init__()
        self._config = PluginConfig()
        self._batch: Optional[BatchManager] = None
        self._cms: Optional[CMSClient] = None
        self._calc: Optional[StrmCalculator] = None
        self._mapper: Optional[PathMapper] = None
        self._emby: Optional[EmbyClient] = None

    def init_plugin(self, config: dict = None):
        cfg = PluginConfig.from_dict(config or {})
        self._config = cfg

        self._cms = CMSClient(cfg.cms_url, cfg.cms_token, cfg.cms_notify_type, cfg.cms_timeout)
        self._calc = StrmCalculator(
            source_prefix=cfg.source_prefix,
            strm_root=cfg.strm_root,
            wait_timeout=cfg.wait_timeout,
            wait_interval=cfg.wait_interval
        )
        self._mapper = PathMapper(cfg.strm_root, cfg.path_to)
        self._emby = EmbyClient(cfg.emby_name)

        if self._batch:
            self._batch.stop()
            self._batch = None

        if not cfg.enabled:
            return

        self._batch = BatchManager(
            on_batch=self._process_batch,
            quiet_seconds=cfg.batch_quiet_seconds,
            max_size=cfg.batch_max_size,
            retry_limit=cfg.batch_retry_limit,
        )
        self._batch.start()

    def stop_service(self):
        if self._batch:
            self._batch.stop()
            self._batch = None

    # ============================================================
    # 事件入口：完全对齐 cmsnotify 原版
    # ============================================================
    @staticmethod
    def _field(value, key, default=None):
        """只读访问 V3 模型或序列化字典。"""
        if isinstance(value, Mapping):
            return value.get(key, default)
        return getattr(value, key, default)

    @eventmanager.register([EventType.TransferComplete, EventType.MetadataScrape])
    def on_file_event(self, event: Event):
        if not self._config.enabled or not self._batch:
            return

        data = event.event_data
        if not data:
            return

        source_path = None
        
        # 处理整理完成事件
        if event.event_type == EventType.TransferComplete:
            transfer = self._field(data, "transferinfo")
            if not self._field(transfer, "success", False):
                return
            item = self._field(transfer, "target_item")
            directory = self._field(transfer, "target_diritem")
            storage = self._field(directory, "storage") or self._field(item, "storage")
            if storage in ("u115", "115网盘Plus", "CloudDrive储存"):
                source_path = self._field(item, "path")

        # 处理刮削完成事件
        elif event.event_type == EventType.MetadataScrape:
            item = self._field(data, "fileitem")
            storage = self._field(item, "storage")
            if storage in ("u115", "115网盘Plus", "CloudDrive储存"):
                source_path = self._field(item, "path")

        if source_path:
            logger.info(f"StrmEmbySync: 收到 115 媒体事件，源路径: {source_path}")
            self._batch.add(source_path)

    # ============================================================
    # 批处理核心逻辑
    # ============================================================
    def _process_batch(self, source_paths: List[str]) -> List[str]:
        if self._config.notify:
            if not self._cms.trigger():
                logger.error("StrmEmbySync: 触发 CMS 失败，整批回退重试")
                return source_paths

        expected_strm_paths = [self._calc.calculate_path(p) for p in source_paths]
        ready_strm, failed_strm = self._calc.wait_for_files(expected_strm_paths)

        if ready_strm:
            emby_paths = [self._mapper.map(p) for p in ready_strm]
            unique_dirs = list({os.path.dirname(p) for p in emby_paths})
            
            logger.info(f"StrmEmbySync: 准备向 Emby 提交 {len(unique_dirs)} 个父目录的刷新")
            self._emby.refresh_batch(unique_dirs)

        failed_sources = []
        for src, strm in zip(source_paths, expected_strm_paths):
            if strm in failed_strm:
                failed_sources.append(src)
                
        if failed_sources:
            logger.warning(f"StrmEmbySync: {len(failed_sources)} 个任务等待超时，将进入重试队列")
            
        return failed_sources

    # ============================================================
    # UI 配置
    # ============================================================
    def get_api(self) -> List[Dict[str, Any]]:
        return []

    def get_form(self) -> Tuple[List[dict], Dict[str, Any]]:
        helper = MediaServerHelper()
        media_servers = [
            {"title": config.name, "value": config.name}
            for config in helper.get_configs().values()
            if config.type == "emby"
        ]

        return [
            {
                "component": "VForm",
                "content": [
                    {
                        "component": "VRow",
                        "content": [
                            {"component": "VCol", "props": {"cols": 12, "md": 4}, "content": [{"component": "VSwitch", "props": {"model": "enabled", "label": "启用插件"}}]},
                            {"component": "VCol", "props": {"cols": 12, "md": 4}, "content": [{"component": "VSwitch", "props": {"model": "notify", "label": "触发 CMS 同步"}}]},
                            {"component": "VCol", "props": {"cols": 12, "md": 4}, "content": [{"component": "VTextField", "props": {"model": "cms_url", "label": "CMS 地址", "placeholder": "http://cms:3000"}}]},
                            {"component": "VCol", "props": {"cols": 12, "md": 4}, "content": [{"component": "VTextField", "props": {"model": "cms_token", "label": "CMS Token"}}]},
                            {
                                "component": "VCol",
                                "props": {"cols": 12, "md": 4},
                                "content": [
                                    {
                                        "component": "VSelect",
                                        "props": {
                                            "model": "cms_notify_type",
                                            "label": "CMS 通知类型",
                                            "items": [
                                                {"title": "增量同步", "value": "lift_sync"},
                                                {"title": "增量同步+自动整理", "value": "auto_organize"}
                                            ]
                                        }
                                    }
                                ]
                            },
                            {"component": "VCol", "props": {"cols": 12, "md": 4}, "content": [{"component": "VTextField", "props": {"model": "cms_timeout", "label": "CMS 请求超时(秒)", "type": "number"}}]},
                            {
                                "component": "VCol",
                                "props": {"cols": 12, "md": 4},
                                "content": [
                                    {
                                        "component": "VSelect",
                                        "props": {
                                            "model": "emby_name",
                                            "label": "Emby 服务",
                                            "placeholder": "请选择 Emby 服务器",
                                            "items": media_servers,
                                            "clearable": True,
                                        },
                                    }
                                ],
                            },
                            {"component": "VCol", "props": {"cols": 12, "md": 4}, "content": [{"component": "VTextField", "props": {"model": "source_prefix", "label": "115 源目录前缀 (MP 视角)", "placeholder": "/mnt/u115"}}]},
                            {"component": "VCol", "props": {"cols": 12, "md": 4}, "content": [{"component": "VTextField", "props": {"model": "strm_root", "label": "STRM 生成目录 (MP 视角)", "placeholder": "/media/strm"}}]},
                            {"component": "VCol", "props": {"cols": 12, "md": 4}, "content": [{"component": "VTextField", "props": {"model": "path_to", "label": "STRM 生成目录 (Emby 视角)", "placeholder": "/data/strm"}}]},
                            {"component": "VCol", "props": {"cols": 12, "md": 4}, "content": [{"component": "VTextField", "props": {"model": "wait_timeout", "label": "STRM 等待超时(秒)", "type": "number"}}]},
                            {"component": "VCol", "props": {"cols": 12, "md": 4}, "content": [{"component": "VTextField", "props": {"model": "wait_interval", "label": "STRM 轮询间隔(秒)", "type": "number"}}]},
                            {"component": "VCol", "props": {"cols": 12, "md": 4}, "content": [{"component": "VTextField", "props": {"model": "batch_quiet_seconds", "label": "批处理静默窗口(秒)", "type": "number"}}]},
                            {"component": "VCol", "props": {"cols": 12, "md": 4}, "content": [{"component": "VTextField", "props": {"model": "batch_max_size", "label": "批处理累计上限", "type": "number"}}]},
                            {"component": "VCol", "props": {"cols": 12, "md": 4}, "content": [{"component": "VTextField", "props": {"model": "batch_retry_limit", "label": "失败重试上限", "type": "number"}}]},
                        ],
                    },
                    {
                        "component": "VRow",
                        "content": [
                            {
                                "component": "VCol",
                                "props": {"cols": 12},
                                "content": [
                                    {
                                        "component": "VAlert",
                                        "props": {
                                            "type": "info",
                                            "variant": "tonal",
                                            "text": "提示：基于 MP 整理或刮削事件推导出 STRM 绝对路径，轮询等待生成后，按父目录去重并批量发给 Emby 刷新。",
                                        },
                                    }
                                ],
                            }
                        ],
                    },
                ],
            }
        ], {
            "enabled": False,
            "notify": True,
            "cms_url": "",
            "cms_token": "",
            "cms_notify_type": "lift_sync",
            "cms_timeout": 30,
            "emby_name": "",
            "source_prefix": "",
            "strm_root": "",
            "path_to": "",
            "wait_timeout": 300,
            "wait_interval": 10,
            "batch_quiet_seconds": 60,
            "batch_max_size": 1000,
            "batch_retry_limit": 3,
        }

    def get_state(self) -> bool:
        return self._config.enabled

    def get_page(self) -> List[dict]:
        return []