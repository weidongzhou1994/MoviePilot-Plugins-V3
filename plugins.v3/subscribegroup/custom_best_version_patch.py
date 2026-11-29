"""
@Date         : 2026-11-30
@LastEditTime : 2026-11-30
@Author       : Weidong Zhou
@Function     : 
"""
"""
@Date         : 2026-11-30
@LastEditTime : 2026-11-30
@Author       : Weidong Zhou
@Function     : 
"""
import logging
import re
from app.sdk.media import MediaType

logger = logging.getLogger(__name__)

# 洗版策略映射表
BEST_VERSION_MAP = {
    "分集洗版": {"best_version": True, "best_version_type": "episode"},
    "全集洗版": {"best_version": True, "best_version_type": "season"},
    "关闭": {"best_version": False}
}

def apply_patch(plugin_instance):
    """
    无侵入补丁：在插件原生的 subscribe_notice 执行完毕后，
    补充下发洗版策略。
    """
    original_subscribe_notice = plugin_instance.subscribe_notice
    
    def patched_subscribe_notice(event):
        # 1. 先让原代码执行它原本的过滤规则更新逻辑
        try:
            original_subscribe_notice(event)
        except Exception as e:
            logger.error(f"【洗版补丁】原插件执行出错: {e}")
            
        # 2. 开始我们自己的洗版策略注入逻辑
        if not event or not event.event_data:
            return
            
        sid = event.event_data.get("subscribe_id")
        media_payload = event.event_data.get("mediainfo")
        if not sid or not media_payload:
            return
            
        category = media_payload.get("category")
        if not category:
            return
            
        raw_confs = str(getattr(plugin_instance._config, 'subscribe_confs', '') or "")
        target_category = str(category).strip()
        
        # 3. 智能解析配置：兼容 # 分割 或 换行分割
        best_version_mode = None
        tokens = re.split(r'[#\n]', raw_confs)
        
        current_cats = []
        for token in tokens:
            token = token.strip()
            if not token: continue
            kv = token.split(":", 1) # 按第一个冒号分割
            if len(kv) < 2: continue
            
            k = kv[0].strip().lower()
            v = kv[1].strip()
            
            if k == "category":
                current_cats = [c.strip() for c in v.split(",")]
            elif k == "best_version":
                # 如果当前分类包含订阅的真实分类
                if target_category in current_cats:
                    best_version_mode = v
                    break # 找到了就跳出
        
        # 4. 如果匹配到了有效配置，执行更新
        if not best_version_mode or best_version_mode not in BEST_VERSION_MAP:
            return
            
        update_dict = dict(BEST_VERSION_MAP[best_version_mode])
        
        # 电影没有分集/全集概念，只需判断是否开启洗版
        if media_payload.get("type") == MediaType.MOVIE.value:
            update_dict.pop("best_version_type", None)
            
        try:
            # 重新调用 update，把洗版参数补进去
            plugin_instance._subscribeoper.update(sid, update_dict)
            logger.info(f"【洗版补丁】订阅ID:{sid} 命中分类[{category}]，已设置洗版模式为: {best_version_mode}")
        except Exception as e:
            logger.error(f"【洗版补丁】更新订阅 {sid} 洗版配置失败: {e}")

    # 替换方法
    plugin_instance.subscribe_notice = patched_subscribe_notice
    logger.info("【洗版补丁】分集/全集洗版策略已成功注入，原代码未被修改")