"""
@Date         : 2026-12-10
@LastEditTime : 2026-12-10
@Author       : Weidong Zhou
@Function     : CMS 增量同步 & Emby 精准刷新
"""
import os
from typing import Any, Dict, List, Optional, Tuple

from apscheduler.triggers.interval import IntervalTrigger

from app.sdk.events import Event, eventmanager
from app.sdk.logging import logger
from app.sdk.plugin import _PluginBase
from app.schemas.types import EventType

from .batch_manager import BatchManager
from .cms_client import CMSClient
from .config import PluginConfig
from .emby_client import EmbyClient
from .path_mapper import PathMapper
from .strm_watcher import StrmWatcher


class StrmEmbySync(_PluginBase):
    plugin_name = "CMS 增量同步 & Emby 精准刷新"
    plugin_desc = "触发 CMS 增量同步，扫描新生成的 STRM 文件并精准刷新 Emby 对应路径。"
    plugin_icon = "https://raw.githubusercontent.com/imaliang/MoviePilot-Plugins/main/icons/cms.png"
    plugin_version = "0.0.1"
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
        self._watcher: Optional[StrmWatcher] = None
        self._mapper: Optional[PathMapper] = None
        self._emby: Optional[EmbyClient] = None

    # ============================================================
    # 生命周期
    # ============================================================
    def init_plugin(self, config: dict = None):
        cfg = PluginConfig.from_dict(config or {})
        self._config = cfg

        self._cms = CMSClient(cfg.cms_url, cfg.cms_token, cfg.cms_timeout)
        self._watcher = StrmWatcher(cfg.strm_root, cfg.scan_settle_seconds)
        self._mapper = PathMapper(cfg.path_from, cfg.path_to)
        self._emby = EmbyClient(cfg.emby_name)

        if self._batch:
            self._batch.stop()
            self._batch = None

        if not cfg.enabled:
            return

        self._watcher.bootstrap()

        self._batch = BatchManager(
            on_batch=self._trigger_cms,
            quiet_seconds=cfg.batch_quiet_seconds,
            max_size=cfg.batch_max_size,
            retry_limit=cfg.batch_retry_limit,
        )
        self._batch.start()

    def get_service(self) -> List[Dict[str, Any]]:
        """注册 STRM 目录扫描定时任务。"""
        if not self._config.enabled:
            return []
        return [
            {
                "id": "StrmEmbySyncScan",
                "name": "STRM 目录扫描",
                "trigger": IntervalTrigger(seconds=self._config.scan_interval),
                "func": self._scan_and_refresh,
                "kwargs": {},
            }
        ]

    def stop_service(self):
        if self._batch:
            self._batch.stop()
            self._batch = None

    # ============================================================
    # 事件入口：只关心存储为 115 的整理完成事件
    # ============================================================
    @eventmanager.register(EventType.TransferComplete)
    def on_transfer_complete(self, event: Event):
        if not self._config.enabled or not self._batch:
            return
        if not self._is_115_transfer(event):
            return
        logger.info("StrmEmbySync: 收到 115 整理完成事件，入队批处理")
        self._batch.add()

    @staticmethod
    def _is_115_transfer(event: Event) -> bool:
        data = event.event_data or {}
        transfer = data.get("transferinfo")
        if not transfer:
            return False
        item = getattr(transfer, "target_item", None)
        directory = getattr(transfer, "target_diritem", None)
        storage = (
            getattr(directory, "storage", None)
            or getattr(item, "storage", None)
        )
        return storage in ("u115", "115网盘Plus", "CloudDrive储存")

    # ============================================================
    # 批处理回调：触发 CMS（不传路径）
    # ============================================================
    def _trigger_cms(self) -> bool:
        if not self._config.notify:
            return True
        return self._cms.trigger()

    # ============================================================
    # 定时扫描 STRM 目录 → 刷新 Emby
    # ============================================================
    def _scan_and_refresh(self):
        new_paths = self._watcher.scan_new()
        if not new_paths:
            return

        # 按父目录归并：同一目录下的多个文件只刷新一次
        dir_map: Dict[str, List[str]] = {}
        for mp_path in new_paths:
            parent = os.path.dirname(mp_path)
            dir_map.setdefault(parent, []).append(mp_path)

        success = 0
        for parent_mp_dir, files in dir_map.items():
            representative = files[0]
            emby_path = self._mapper.map(representative)
            try:
                if self._emby.refresh(emby_path):
                    success += 1
            except Exception as e:
                logger.error(f"StrmEmbySync: 刷新异常 {parent_mp_dir}: {e}")

        logger.info(
            f"StrmEmbySync: 本轮发现 {len(new_paths)} 个新文件，"
            f"归并为 {len(dir_map)} 个目录，成功刷新 {success} 个"
        )

    # ============================================================
    # V3 插件 API 与配置表单
    # ============================================================
    def get_api(self) -> List[Dict[str, Any]]:
        """本插件不注册额外的后端 API。"""
        return []

    def get_form(self) -> Tuple[List[dict], Dict[str, Any]]:
        """返回配置页面的 Vuetify schema 和默认配置。"""
        return [
            {
                "component": "VForm",
                "content": [
                    {
                        "component": "VRow",
                        "content": [
                            # ---------- 基础开关 ----------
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
                                        "component": "VSwitch",
                                        "props": {
                                            "model": "notify",
                                            "label": "触发 CMS 同步",
                                        },
                                    }
                                ],
                            },
                            # ---------- CMS ----------
                            {
                                "component": "VCol",
                                "props": {"cols": 12, "md": 4},
                                "content": [
                                    {
                                        "component": "VTextField",
                                        "props": {
                                            "model": "cms_url",
                                            "label": "CMS 地址",
                                            "placeholder": "http://cms:3000",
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
                                            "model": "cms_token",
                                            "label": "CMS Token",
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
                                            "model": "cms_timeout",
                                            "label": "CMS 请求超时(秒)",
                                            "type": "number",
                                        },
                                    }
                                ],
                            },
                            # ---------- Emby ----------
                            {
                                "component": "VCol",
                                "props": {"cols": 12, "md": 4},
                                "content": [
                                    {
                                        "component": "VTextField",
                                        "props": {
                                            "model": "emby_name",
                                            "label": "Emby 服务名称",
                                            "placeholder": "媒体服务器中配置的 Emby 名称",
                                        },
                                    }
                                ],
                            },
                            # ---------- STRM 扫描 ----------
                            {
                                "component": "VCol",
                                "props": {"cols": 12, "md": 4},
                                "content": [
                                    {
                                        "component": "VTextField",
                                        "props": {
                                            "model": "strm_root",
                                            "label": "STRM 目录 (MoviePilot 视角)",
                                            "placeholder": "/media/strm",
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
                                            "model": "scan_interval",
                                            "label": "STRM 扫描间隔(秒)",
                                            "type": "number",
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
                                            "model": "scan_settle_seconds",
                                            "label": "STRM 写入缓冲(秒)",
                                            "type": "number",
                                        },
                                    }
                                ],
                            },
                            # ---------- 路径映射 ----------
                            {
                                "component": "VCol",
                                "props": {"cols": 12, "md": 4},
                                "content": [
                                    {
                                        "component": "VTextField",
                                        "props": {
                                            "model": "path_from",
                                            "label": "STRM 路径前缀 (MP 视角)",
                                            "placeholder": "/media/strm",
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
                                            "model": "path_to",
                                            "label": "STRM 路径前缀 (Emby 视角)",
                                            "placeholder": "/data/strm",
                                        },
                                    }
                                ],
                            },
                            # ---------- 批处理 ----------
                            {
                                "component": "VCol",
                                "props": {"cols": 12, "md": 4},
                                "content": [
                                    {
                                        "component": "VTextField",
                                        "props": {
                                            "model": "batch_quiet_seconds",
                                            "label": "批处理静默窗口(秒)",
                                            "type": "number",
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
                                            "model": "batch_max_size",
                                            "label": "批处理累计上限",
                                            "type": "number",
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
                                            "model": "batch_retry_limit",
                                            "label": "失败重试上限",
                                            "type": "number",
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
            "notify": True,
            "cms_url": "",
            "cms_token": "",
            "cms_timeout": 30,
            "emby_name": "",
            "strm_root": "",
            "scan_interval": 60,
            "scan_settle_seconds": 30,
            "path_from": "",
            "path_to": "",
            "batch_quiet_seconds": 60,
            "batch_max_size": 1000,
            "batch_retry_limit": 3,
        }

    def get_state(self) -> bool:
        return self._config.enabled

    def get_page(self) -> List[dict]:
        if not self._config.enabled:
            return []
        return [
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
                                    "text": (
                                        "115 整理完成 → 批处理触发 CMS 增量同步 → "
                                        "扫描 STRM 目录发现新文件 → 映射路径 → 刷新 Emby。"
                                    ),
                                },
                            }
                        ],
                    }
                ],
            }
        ]