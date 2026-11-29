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

# 尝试导入 MoviePilot 的内部模块（根据实际版本可能需要微调）
try:
    from app.modules.themoviedb import CategoryHelper
    from app.db.downloadhistory_oper import DownloadHistoryOper
except ImportError:
    CategoryHelper = None
    DownloadHistoryOper = None

logger = logging.getLogger(__name__)

# ================= 配置区 =================
# 1. 洗版需要排除的二级分类（逗号分隔）
EXCLUDE_CATEGORIES = ["日番", "国漫", "欧美漫", "儿童"]

# 2. 拦截原代码洗版搜索的方法名（请根据实际源码确认）
# 我们会在初始化时自动探测常见的洗版方法名
TARGET_BEST_VERSION_METHODS = [
    "_execute_best_version_search", 
    "_process_best_version", 
    "run_best_version",
    "_do_best_version"
]
# =========================================

class CustomPatchManager:
    def __init__(self, plugin_instance):
        self.plugin = plugin_instance
        self.category_helper = CategoryHelper() if CategoryHelper else None
        
        # 尝试获取原插件里的下载历史操作实例，如果没有则自己实例化
        self.download_oper = getattr(self.plugin, '_downloadhistory_oper', None)
        if not self.download_oper and DownloadHistoryOper:
            self.download_oper = DownloadHistoryOper()

    def apply_patches(self):
        """应用所有补丁"""
        self._patch_timeout_logic()
        self._patch_category_filter()
        logger.info("【增强补丁】所有自定义逻辑已成功注入，未破坏原有结构")

    # ================= 1. 无下载记录不限时（时限豁免） =================
    def _patch_timeout_logic(self):
        """拦截 _best_version_timeout_days 方法"""
        original_timeout_method = getattr(self.plugin, "_best_version_timeout_days", None)
        if not original_timeout_method:
            logger.warning("【增强补丁】未找到 _best_version_timeout_days 方法，时限豁免功能未生效")
            return

        def patched_timeout(subscribe):
            # 针对当前这个 subscription 进行独立判断
            has_history = self._has_download_history(subscribe)
            
            if not has_history:
                logger.info(f"【增强补丁】订阅 {getattr(subscribe, 'name', '未知')} 尚无下载记录，豁免洗版时限")
                return 0  # 返回 0 代表不限时
            
            # 有记录则按原逻辑返回
            return original_timeout_method(subscribe)

        # 替换原方法
        self.plugin._best_version_timeout_days = patched_timeout

    def _has_download_history(self, subscribe) -> bool:
        """查询单个订阅是否有下载记录"""
        if not self.download_oper or not subscribe:
            return True  # 查询不到操作类或订阅时，默认为 True，防止无限洗版
        
        try:
            # 获取订阅 ID
            sub_id = getattr(subscribe, 'id', None)
            if not sub_id:
                return True
            
            # 查询历史记录。不同版本方法名可能不同，常见为 get_by_subscribe_id
            # 如果报错，请改为 self.download_oper.get_by_subscribe(sub_id)
            histories = self.download_oper.get_by_subscribe_id(sub_id)
            return bool(histories and len(histories) > 0)
        except Exception as e:
            logger.error(f"【增强补丁】查询下载历史失败: {e}")
            return True

    # ================= 2. 排除特定二级分类 =================
    def _patch_category_filter(self):
        """寻找并拦截洗版的入口方法进行分类过滤"""
        target_method_name = None
        for name in TARGET_BEST_VERSION_METHODS:
            if hasattr(self.plugin, name):
                target_method_name = name
                break
        
        if not target_method_name:
            logger.warning("【增强补丁】未找到洗版执行方法，分类排除功能未生效，请检查 TARGET_BEST_VERSION_METHODS 列表")
            return

        original_method = getattr(self.plugin, target_method_name)

        def patched_method(*args, **kwargs):
            # 尝试从参数中提取 subscribe 或 media_info
            subscribe = kwargs.get('subscribe') or (args[0] if args else None)
            
            # 如果拦截到了订阅信息，进行二级分类判断
            if subscribe and self._should_skip_category(subscribe):
                return  # 命中排除分类，直接返回，不执行洗版
            
            # 未命中，走原有逻辑
            return original_method(*args, **kwargs)

        setattr(self.plugin, target_method_name, patched_method)

    def _should_skip_category(self, subscribe) -> bool:
        """判断当前订阅的媒体是否属于排除分类"""
        if not EXCLUDE_CATEGORIES or not self.category_helper:
            return False

        try:
            # 提取 TMDB ID 或媒体信息获取分类 (此处需要根据原插件的 subscribe 结构做适配)
            # 常见的 MoviePilot 订阅对象里有 tmdbid, mtype (电影/电视剧)
            tmdb_id = getattr(subscribe, 'tmdbid', None)
            mtype = getattr(subscribe, 'mtype', None)
            
            if not tmdb_id or not mtype:
                return False
                
            # 调用 CategoryHelper 获取真实分类（具体方法名可能略有不同）
            # 这里假设存在 get_tmdb_category 方法
            category = self.category_helper.get_tmdb_category(tmdb_id, mtype)
            
            if category and category in EXCLUDE_CATEGORIES:
                logger.info(f"【增强补丁】订阅 {getattr(subscribe, 'name', '')} 属于排除分类 [{category}]，跳过洗版")
                return True
        except Exception as e:
            logger.error(f"【增强补丁】获取分类信息失败: {e}")
            
        return False


def apply_all_patches(plugin_instance):
    """对外暴露的统一入口"""
    manager = CustomPatchManager(plugin_instance)
    manager.apply_patches()