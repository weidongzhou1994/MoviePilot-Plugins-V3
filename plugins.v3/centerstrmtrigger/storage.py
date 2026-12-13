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
        if not os.path.exists(target_dir):
            try:
                os.makedirs(target_dir, exist_ok=True)
            except Exception as e:
                logger.error(f"创建目录失败 {target_dir}: {e}")
                return None

        json_path = os.path.join(target_dir, "X-mediainfo.json")

        if not overwrite and os.path.exists(json_path):
            logger.info(f"{json_path} 已存在且未开启覆盖，跳过写入。")
            return json_path

        try:
            with open(json_path, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
            logger.info(f"成功生成元数据文件: {json_path}")
            return json_path
        except Exception as e:
            logger.error(f"写入 JSON 文件失败 {json_path}: {e}")
            return None
