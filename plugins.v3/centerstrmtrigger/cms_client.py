import logging
import requests

logger = logging.getLogger(__name__)

class CmsClient:
    def __init__(self, url: str, token: str):
        self.url = url.rstrip("/")
        self.token = token

    def trigger_sync(self, sync_type: str = "lift_sync"):
        if not self.url:
            return
            
        endpoint = f"{self.url}/api/sync/lift_by_token"
        params = {
            "type": sync_type,
            "token": self.token
        }

        try:
            logger.info(f"正在触发 CMS 同步接口: {endpoint}")
            resp = requests.get(endpoint, params=params, timeout=15)
            resp.raise_for_status()
            
            data = resp.json()
            if data.get("code") == 200:
                logger.info(f"CMS 触发成功: {data.get('msg')}")
            else:
                logger.warning(f"CMS 触发失败，返回异常: {data}")
        except requests.exceptions.RequestException as e:
            logger.error(f"请求 CMS 接口发生网络错误: {e}")
