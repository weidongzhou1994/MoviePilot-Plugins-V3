"""
@Date         : 2026-12-10
@LastEditTime : 2026-12-10
@Author       : Weidong Zhou
@Function     : 
"""
import threading
import time
from collections import OrderedDict
from typing import Callable, List

from app.sdk.logging import logger


class BatchManager:
    def __init__(
        self,
        on_batch: Callable[[], bool],
        quiet_seconds: int = 60,
        max_size: int = 1000,
        retry_limit: int = 3,
    ):
        self._on_batch = on_batch
        self._quiet_seconds = quiet_seconds
        self._max_size = max_size
        self._retry_limit = retry_limit

        self._event_count = 0
        self._last_event_time = time.time()
        self._retry_pending = False
        self._retry_count = 0

        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread = None

    def start(self):
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, daemon=True, name="StrmEmbySyncBatch")
        self._thread.start()
        logger.info("BatchManager: 后台线程已启动")

    def stop(self):
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=5)
        logger.info("BatchManager: 后台线程已停止")

    def add(self):
        """记录一次 CMS 相关事件（不关心具体路径）。"""
        with self._lock:
            self._event_count += 1
            self._last_event_time = time.time()

    def _loop(self):
        while not self._stop.is_set():
            time.sleep(1)
            if self._should_flush():
                self._flush()

    def _should_flush(self) -> bool:
        with self._lock:
            if self._retry_pending:
                return True
            if self._event_count == 0:
                return False
            if self._event_count >= self._max_size:
                return True
            return (time.time() - self._last_event_time) >= self._quiet_seconds

    def _flush(self):
        with self._lock:
            self._event_count = 0
            self._retry_pending = False
        try:
            ok = self._on_batch()
        except Exception as e:
            logger.error(f"BatchManager: 批处理回调异常: {e}")
            ok = False

        if ok:
            self._retry_count = 0
            return

        self._retry_count += 1
        if self._retry_count > self._retry_limit:
            logger.error(f"BatchManager: 重试超过 {self._retry_limit} 次，放弃本批次")
            self._retry_count = 0
            return
        logger.warning(f"BatchManager: 第 {self._retry_count} 次重试 CMS 触发")
        with self._lock:
            self._retry_pending = True