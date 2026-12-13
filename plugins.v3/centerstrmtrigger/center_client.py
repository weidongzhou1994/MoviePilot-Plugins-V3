import logging
from typing import Optional, Any

try:
    from p115center import P115Center
except ImportError:
    P115Center = None

logger = logging.getLogger(__name__)

class CenterClient:
    def __init__(self, license: str):
        self.license = license
        self.client = None
        if P115Center and self.license:
            self.client = P115Center(license=self.license, file_path="")
        elif not P115Center:
            logger.error("未安装 p115center-sdk，请等待依赖自动安装或重启容器。")

    def fetch_mediainfo_by_sha1(self, sha1: str) -> Optional[Any]:
        if not self.client:
            return None
        try:
            result = self.client.download_emby_mediainfo_data([sha1])
            data = result.get(sha1.upper())
            if data:
                logger.info(f"中心化服务成功命中 SHA1: {sha1}")
                return data
            else:
                logger.debug(f"中心化服务未收录 SHA1: {sha1}")
                return None
        except Exception as e:
            logger.error(f"请求中心化服务失败: {e}")
            return None
