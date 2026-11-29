"""
@Date         : 2026-11-30
@LastEditTime : 2026-11-30
@Author       : Weidong Zhou
@Function     : 
"""
# custom_best_version_patch.py
import logging
import re

# 严格使用标准引用路径
from app.schemas.types import MediaType

logger = logging.getLogger(__name__)

BEST_VERSION_MAP = {
    "分集洗版": {"best_version": True, "best_version_type": "episode"},
    "全集洗版": {"best_version": True, "best_version_type": "season"},
    "关闭": {"best_version": False}
}

def apply_patch(plugin_instance):
    original_subscribe_notice = plugin_instance.subscribe_notice
    
    def patched_subscribe_notice(event=None):
        try:
            original_subscribe_notice(event)
        except Exception as e:
            logger.error(f"【洗版补丁】原插件执行出错: {e}")
            
        if not event or not event.event_data:
            return
            
        sid = event.event_data.get("subscribe_id")
        media_payload = event.event_data.get("mediainfo")
        if not sid or not media_payload:
            return
            
        category = media_payload.get("category")
        if not category:
            return
            
        raw_confs = str(getattr(plugin_instance, '_update_confs', '') or "")
        target_category = str(category).strip()
        
        best_version_mode = None
        tokens = re.split(r'[#\n]', raw_confs)
        
        current_cats = []
        for token in tokens:
            token = token.strip()
            if not token: continue
            kv = token.split(":", 1)
            if len(kv) < 2: continue
            
            k = kv[0].strip().lower()
            v = kv[1].strip()
            
            if k == "category":
                current_cats = [c.strip() for c in v.split(",")]
            elif k == "best_version":
                if target_category in current_cats:
                    best_version_mode = v
                    break 
        
        if not best_version_mode or best_version_mode not in BEST_VERSION_MAP:
            return
            
        update_dict = dict(BEST_VERSION_MAP[best_version_mode])
        
        # ==========================================
        # 严格使用 MediaType 枚举进行强类型判断
        # ==========================================
        raw_type = media_payload.get("type")
        if raw_type == MediaType.MOVIE:
            update_dict.pop("best_version_type", None)
            
        try:
            plugin_instance._subscribeoper.update(sid, update_dict)
            logger.info(f"【洗版补丁】订阅ID:{sid} 命中分类[{category}]，已设置洗版模式为: {best_version_mode}")
        except Exception as e:
            logger.error(f"【洗版补丁】更新订阅 {sid} 洗版配置失败: {e}")

    plugin_instance.subscribe_notice = patched_subscribe_notice
    logger.info("【洗版补丁】分集/全集洗版策略已成功注入，原代码未被修改")