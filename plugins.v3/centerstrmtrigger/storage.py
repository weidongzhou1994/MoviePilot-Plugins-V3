import os
import json
import logging
from typing import Any, Optional

logger = logging.getLogger(__name__)

class MediainfoStorage:
    @staticmethod
    def save_mediainfo(dest_path: str, data: Any, overwrite: bool = True) -> Optional[str]:
        if not dest_path:
            return None

        target_dir = os.path.dirname(dest_path)
        
        # 拦截：如果本地没有真实目录，拒绝写入
        if not os.path.exists(target_dir):
            logger.error(f"本地目录不存在: {target_dir}。请确保已挂载网盘并配置正确的路径映射。")
            return None

        # 提取文件名（去除 .strm 后缀），拼装神医标准的 JSON 文件名
        # 例如：/media/strm/流浪地球.strm -> 流浪地球-mediainfo.json
        base_name = os.path.basename(dest_path)
        file_name_without_ext = os.path.splitext(base_name)[0]
        json_name = f"{file_name_without_ext}-mediainfo.json"
        
        json_path = os.path.join(target_dir, json_name)

        if not overwrite and os.path.exists(json_path):
            logger.info(f"{json_path} 已存在，跳过。")
            return json_path

        try:
            with open(json_path, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
            
            # 强制赋予 644 权限
            os.chmod(json_path, 0o644)
            
            logger.info(f"成功生成元数据文件: {json_path}")
            return json_path
        except Exception as e:
            logger.error(f"写入 JSON 失败 {json_path}: {e}")
            return None