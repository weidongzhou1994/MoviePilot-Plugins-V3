"""
@Date         : 2026-12-10
@LastEditTime : 2026-12-11
@Author       : Weidong Zhou
@Function     : 
"""
from app.sdk.logging import logger
from app.sdk.network import RequestUtils


class CMSClient:
    def __init__(self, url: str, token: str, notify_type: str = "lift_sync", timeout: int = 30):
        self._url = (url or "").rstrip("/")
        self._token = token or ""
        self._notify_type = notify_type or "lift_sync"
        self._timeout = timeout

    def trigger(self) -> bool:
        """触发 CMS 增量同步。"""
        if not self._url or not self._token:
            logger.warning("CMSClient: 未配置 CMS 地址或 Token")
            return False

        url = f"{self._url}/api/sync/lift_by_token"
        
        # 完全对齐 cmsnotify 原版参数
        params = {
            "token": self._token,
            "type": self._notify_type
        }

        try:
            resp = RequestUtils(timeout=self._timeout).get_res(url=url, params=params)
            
            # 完全对齐原版判断逻辑：200-299
            if resp is not None and 200 <= resp.status_code < 300:
                logger.info("CMSClient: 通知 CMS 执行增量同步成功")
                return True
            elif resp is not None:
                logger.error(f"CMSClient: 通知 CMS 失败，状态码: {resp.status_code}, body: {resp.text}")
                return False
            else:
                logger.error("CMSClient: 通知 CMS 失败，未获取到返回信息")
                return False
                
        except Exception as e:
            logger.error(f"CMSClient: 通知 CMS 发生异常: {type(e).__name__}")
            return False