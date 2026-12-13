import logging
from typing import Optional, Any, List, Dict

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
            logger.error("未安装 p115center-sdk。")

    def fetch_mediainfo_batch(self, sha1_list: List[str]) -> Dict[str, Any]:
        """
        批量向中心化服务器请求元数据
        返回格式: {sha1: mediainfo_data}
        """
        if not self.client or not sha1_list:
            return {}
        try:
            # SDK 底层支持传入列表，实现批量查询
            result = self.client.download_emby_mediainfo_data(sha1_list)
            
            # 过滤掉 None 的数据，只保留查到的
            valid_result = {k: v for k, v in result.items() if v is not None}
            logger.info(f"批量查询完成: 请求 {len(sha1_list)} 个，命中 {len(valid_result)} 个")
            return valid_result
        except Exception as e:
            logger.error(f"批量请求中心化服务失败: {e}")
            return {}