"""
@Date         : 2026-12-10
@LastEditTime : 2026-12-10
@Author       : Weidong Zhou
@Function     : 
"""
from app.sdk.logging import logger
from app.sdk.network import RequestUtils


class CMSClient:
    def __init__(self, url: str, token: str, timeout: int = 30):
        self._url = (url or "").rstrip("/")
        self._token = token or ""
        self._timeout = timeout

    def trigger(self) -> bool:
        """触发 CMS 增量同步。CMS 会自行查询 115 生活事件，无需传入路径。"""
        if not self._url or not self._token:
            logger.warning("CMSClient: 未配置 CMS 地址或 Token")
            return False

        url = f"{self._url}/api/sync/lift_by_token"
        headers = {"Authorization": self._token}

        try:
            resp = RequestUtils(timeout=self._timeout).get_res(url=url, headers=headers)
            if not resp:
                logger.warning("CMSClient: CMS 无响应")
                return False
            body = resp.json() if resp.text else {}
            code = body.get("code")
            if code in (0, 200):
                logger.info("CMSClient: 触发 CMS 增量同步成功")
                return True
            logger.warning(f"CMSClient: CMS 返回非成功状态 code={code}, body={body}")
            return False
        except Exception as e:
            logger.error(f"CMSClient: 触发异常: {e}")
            return False