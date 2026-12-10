from typing import Optional, Tuple, List

from app.sdk.logging import logger
from app.sdk.network import RequestUtils
from app.sdk.services import MediaServerHelper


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

    def refresh_batch(self, emby_paths: List[str]) -> bool:
        """批量刷新 Emby 路径。将多个目录打包进一个请求发送。"""
        if not emby_paths:
            return True

        host, apikey = self._get_info()
        if not host or not apikey:
            return False

        updates = [{"Path": path, "UpdateType": "Created"} for path in emby_paths]
        payload = {"Updates": updates}

        try:
            resp = RequestUtils(timeout=30).post_res(
                url=f"{host}emby/Library/Media/Updated",
                params={"api_key": apikey},
                json=payload,
            )
            if resp and resp.status_code in (200, 202, 204):
                logger.info(f"EmbyClient: ✅ 成功打包刷新 {len(emby_paths)} 个路径")
                return True
            
            status = resp.status_code if resp else "N/A"
            logger.warning(f"EmbyClient: ❌ 批量刷新未成功, 状态码: {status}")
            return False
        except Exception as e:
            logger.error(f"EmbyClient: 批量刷新异常: {e}")
            return False