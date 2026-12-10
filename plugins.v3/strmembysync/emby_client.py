"""
@Date         : 2026-12-10
@LastEditTime : 2026-12-10
@Author       : Weidong Zhou
@Function     : 
"""
from typing import Optional, Tuple

from app.sdk.logging import logger
from app.sdk.network import RequestUtils
from app.helper.mediaserver import MediaServerHelper


class EmbyClient:
    def __init__(self, emby_name: str):
        self._emby_name = emby_name or ""

    def _get_info(self) -> Tuple[Optional[str], Optional[str]]:
        if not self._emby_name:
            logger.warning("EmbyClient: 未配置 Emby 服务名称")
            return None, None
        try:
            helper = MediaServerHelper()
            server = helper.get_service(name=self._emby_name, type_filter="emby")
            if not server:
                logger.warning(f"EmbyClient: 未找到 Emby 服务 '{self._emby_name}'")
                return None, None
            host = server.config.config.get("host")
            apikey = server.config.config.get("apikey")
            if not host or not apikey:
                return None, None
            if not host.startswith("http"):
                host = "http://" + host
            if not host.endswith("/"):
                host += "/"
            return host, apikey
        except Exception as e:
            logger.error(f"EmbyClient: 读取 Emby 配置异常: {e}")
            return None, None

    def refresh(self, emby_path: str) -> bool:
        host, apikey = self._get_info()
        if not host or not apikey:
            return False

        payload = {"Updates": [{"Path": emby_path, "UpdateType": "Created"}]}
        try:
            resp = RequestUtils(timeout=15).post_res(
                url=f"{host}emby/Library/Media/Updated",
                params={"api_key": apikey},
                json=payload,
            )
            if resp and resp.status_code in (200, 202, 204):
                logger.info(f"EmbyClient: 路径刷新已提交: {emby_path}")
                return True
            status = resp.status_code if resp else "N/A"
            logger.warning(f"EmbyClient: 刷新未成功, 状态码: {status}")
            return False
        except Exception as e:
            logger.error(f"EmbyClient: 刷新异常: {e}")
            return False