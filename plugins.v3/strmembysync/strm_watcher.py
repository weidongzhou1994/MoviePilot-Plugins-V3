"""
@Date         : 2026-12-10
@LastEditTime : 2026-12-10
@Author       : Weidong Zhou
@Function     : 
"""
import os
import time
from typing import List, Set

from app.sdk.logging import logger


class StrmWatcher:
    def __init__(
        self,
        strm_root: str,
        settle_seconds: int = 30,
    ):
        self._strm_root = (strm_root or "").rstrip("/")
        self._settle_seconds = settle_seconds
        self._seen: Set[str] = set()

    def bootstrap(self):
        """首次启动时记录现有文件，避免把存量文件当成新文件刷新。"""
        if not self._strm_root or not os.path.isdir(self._strm_root):
            return
        for path in self._iter_strm_files():
            self._seen.add(path)
        logger.info(f"StrmWatcher: 基线建立完成，已记录 {len(self._seen)} 个已有 STRM 文件")

    def scan_new(self) -> List[str]:
        """扫描目录，返回新出现或修改过的 STRM 文件路径列表（MoviePilot 视角）。"""
        if not self._strm_root or not os.path.isdir(self._strm_root):
            logger.warning(f"StrmWatcher: STRM 目录不存在: {self._strm_root}")
            return []

        current: Set[str] = set()
        for path in self._iter_strm_files():
            current.add(path)

        new_paths = current - self._seen
        self._seen = current

        if not new_paths:
            return []

        logger.info(f"StrmWatcher: 发现 {len(new_paths)} 个新增/变更 STRM 文件")
        if self._settle_seconds > 0:
            logger.info(f"StrmWatcher: 等待 {self._settle_seconds}s 让 CMS 完成文件写入")
            time.sleep(self._settle_seconds)

        return list(new_paths)

    def _iter_strm_files(self):
        """递归遍历 strm_root，产出所有 .strm 文件的绝对路径。"""
        for root, _, files in os.walk(self._strm_root):
            for name in files:
                if name.lower().endswith(".strm"):
                    yield os.path.join(root, name)