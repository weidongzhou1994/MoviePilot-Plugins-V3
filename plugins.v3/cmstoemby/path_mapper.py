"""
@Date         : 2026-12-10
@LastEditTime : 2026-12-10
@Author       : Weidong Zhou
@Function     : 
"""
class PathMapper:
    def __init__(self, from_prefix: str, to_prefix: str):
        self._from = (from_prefix or "").rstrip("/")
        self._to = (to_prefix or "").rstrip("/")

    def map(self, mp_strm_path: str) -> str:
        """将 STRM 路径从 MoviePilot 视角映射为 Emby 视角。"""
        if self._from and self._to and mp_strm_path.startswith(self._from):
            return mp_strm_path.replace(self._from, self._to, 1)
        return mp_strm_path