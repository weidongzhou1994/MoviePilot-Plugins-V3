"""
@Date         : 2026-12-10
@LastEditTime : 2026-12-11
@Author       : Weidong Zhou
@Function     : 
"""
class PathMapper:
    def __init__(self, from_prefix: str, to_prefix: str):
        self._from = (from_prefix or "").rstrip("/")
        self._to = (to_prefix or "").rstrip("/")

    def map(self, mp_path: str) -> str:
        """将 MP 视角的 STRM 路径映射为 Emby 视角。"""
        if self._from and self._to and mp_path.startswith(self._from):
            return mp_path.replace(self._from, self._to, 1)
        return mp_path