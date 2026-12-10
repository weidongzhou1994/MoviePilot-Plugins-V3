"""
@Date         : 2026-12-10
@LastEditTime : 2026-12-11
@Author       : Weidong Zhou
@Function     : 
"""
import os
import time
from typing import List, Tuple

from app.sdk.logging import logger


class StrmCalculator:
    def __init__(self, source_prefix: str, strm_root: str, wait_timeout: int = 300, wait_interval: int = 10):
        self._source_prefix = source_prefix
        self._strm_root = strm_root
        self._timeout = wait_timeout
        self._interval = wait_interval

    def calculate_path(self, source_path: str) -> str:
        """根据源文件路径，精准推导预期的 STRM 路径。"""
        base, _ = os.path.splitext(source_path)
        expected_strm = f"{base}.strm"

        if self._source_prefix and self._strm_root and expected_strm.startswith(self._source_prefix):
            expected_strm = expected_strm.replace(self._source_prefix, self._strm_root, 1)
            
        return expected_strm

    def wait_for_files(self, expected_paths: List[str]) -> Tuple[List[str], List[str]]:
        """等待一批文件出现且非空，返回 (已就绪, 超时未就绪)。"""
        if not expected_paths:
            return [], []

        logger.info(f"StrmCalculator: 开始等待 {len(expected_paths)} 个 STRM 文件生成 (超时 {self._timeout}s)...")
        ready = []
        pending = set(expected_paths)
        start = time.time()

        while time.time() - start < self._timeout and pending:
            for p in list(pending):
                if os.path.exists(p):
                    try:
                        if os.path.getsize(p) > 0:
                            ready.append(p)
                            pending.remove(p)
                    except OSError:
                        pass
            if pending:
                time.sleep(self._interval)

        if pending:
            logger.warning(f"StrmCalculator: {len(pending)} 个文件等待超时未生成")

        return ready, list(pending)