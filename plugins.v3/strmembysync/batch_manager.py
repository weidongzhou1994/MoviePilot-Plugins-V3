"""
@Date         : 2026-12-10
@LastEditTime : 2026-12-11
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
        on_batch: Callable[[List[str]], List[str]],
        quiet_seconds: int = 60,
        max_size: int = 1000,
        retry_limit: int = 3,
    ):
        self._on_batch = on_batch
        self._quiet_seconds = quiet_seconds
        self._max_size = max_size
        self._retry_limit = retry_limit

        self._pending: "OrderedDict[str, None]" = OrderedDict()
        self._last_event_time = time.time()
        self._retry_items: List[str] = []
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

    def add(self, source_path: str):
        """记录一次整理事件。"""
        if not source_path:
            return
        with self._lock:
            self._pending[source_path] = None
            self._last_event_time = time.time()

    def _loop(self):
        while not self._stop.is_set():
            time.sleep(1)
            if self._should_flush():
                self._flush()

    def _should_flush(self) -> bool:
        with self._lock:
            if self._retry_items:
                return True
            if not self._pending:
                return False
            if len(self._pending) >= self._max_size:
                return True
            return (time.time() - self._last_event_time) >= self._quiet_seconds

    def _take_batch(self) -> List[str]:
        with self._lock:
            if self._retry_items:
                batch = self._retry_items
                self._retry_items = []
                return batch
            batch = list(self._pending.keys())
            self._pending.clear()
            return batch

    def _flush(self):
        batch = self._take_batch()
        if not batch:
            return
        logger.info(f"BatchManager: 触发批处理，共 {len(batch)} 项")
        try:
            failed = self._on_batch(batch) or []
        except Exception as e:
            logger.error(f"BatchManager: 批处理回调异常: {e}")
            failed = batch

        if not failed:
            self._retry_count = 0
            logger.info("BatchManager: 批处理全部成功")
            return

        self._retry_count += 1
        if self._retry_count > self._retry_limit:
            logger.error(f"BatchManager: 重试超过 {self._retry_limit} 次，丢弃 {len(failed)} 项")
            self._retry_count = 0
            return

        logger.warning(f"BatchManager: {len(failed)} 项失败，第 {self._retry_count} 次重试")
        self._retry_items = failed