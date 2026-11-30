"""
@Date         : 2026-11-30
@LastEditTime : 2026-11-30
@Author       : Weidong Zhou
@Function     : 
"""
import re
from typing import Optional
from app.sdk.logging import logger
from app.chain.media import MediaChain
from app.schemas import MediaType
from app.chain.tmdb import TmdbChain # 用于直接获取 TMDB 详情

class DoubanResolver:
    def __init__(self, mediachain: MediaChain = None, tmdbchain: TmdbChain = None):
        self.mediachain = mediachain or MediaChain()
        self.tmdbchain = tmdbchain or TmdbChain()

    def resolve(self, req) -> Optional[dict]:
        """
        接收统一的 MediaRequest 对象，返回带 TMDB ID 的字典。
        """
        # ==========================================
        # 策略 0：如果直接给了 TMDB ID（神医 Webhook 专属）
        # ==========================================
        if getattr(req, 'tmdbid', None):
            try:
                # 直接用 TMDB ID 查详情，最快、最准
                tmdbinfo = self.tmdbchain.detail(
                    tmdbid=str(req.tmdbid), 
                    mtype=req.media_type
                )
                if tmdbinfo:
                    logger.info(f"利用原生的 TMDB ID {req.tmdbid} 直接命中详情")
                    # 转换为统一格式返回
                    return {
                        "id": int(req.tmdbid),
                        "tmdb_id": int(req.tmdbid),
                        "media_type": req.media_type,
                        "title": req.title,
                        "year": req.year
                    }
            except Exception as e:
                logger.debug(f"通过 TMDB ID {req.tmdbid} 获取详情异常: {e}，降级到其他策略")

        # ==========================================
        # 策略 1 & 2：豆瓣 ID 精确转换 (RSS 最常用)
        # ==========================================
        if getattr(req, 'doubanid', None):
            try:
                tmdbinfo = self.mediachain.get_tmdbinfo_by_doubanid(
                    doubanid=str(req.doubanid), mtype=req.media_type
                )
                if tmdbinfo:
                    logger.info(f"利用 mp 通过豆瓣ID {req.doubanid} 获取到TMDB信息")
                    return self._format_dict(tmdbinfo)
            except Exception as e:
                logger.debug(f"get_tmdbinfo_by_doubanid 异常: {e}")

        # ==========================================
        # 策略 3：中文名搜索
        # ==========================================
        if getattr(req, 'title', None):
            tmdbinfo = self._search_by_name(req.title, req.year, req.media_type)
            if tmdbinfo:
                return tmdbinfo

        # ==========================================
        # 策略 4：外文原名兜底搜索
        # ==========================================
        if getattr(req, 'origintitle', None):
            logger.info(f"中文名未匹配到，尝试用外文原名 {req.origintitle} 匹配")
            tmdbinfo = self._search_by_name(req.origintitle, req.year, req.media_type)
            if tmdbinfo:
                return tmdbinfo

        return None

    def _search_by_name(self, title: str, year: str, mtype: MediaType) -> Optional[dict]:
        """封装的名称搜索逻辑（带年份过滤）"""
        _, tmdbinfos = self.mediachain.search(title)
        
        if not tmdbinfos:
            # 兜底 match_tmdbinfo
            clean_name = re.sub(r"\d+$", "", title).strip()
            if clean_name:
                tmdbinfo = self.mediachain.match_tmdbinfo(
                    name=clean_name, year=year, mtype=mtype, season=None
                )
                if tmdbinfo:
                    return self._format_dict(tmdbinfo)
            return None

        if len(tmdbinfos) == 1:
            logger.info(f"通过标题 {title} 唯一命中 TMDB")
            return self._format_obj(tmdbinfos[0])
        
        # 多候选，按年份过滤
        if year:
            matched = [info for info in tmdbinfos if str(info.year) == str(year)]
            if matched:
                logger.info(f"通过标题 {title} 和年份 {year} 过滤后命中")
                return self._format_obj(matched[0])
        
        logger.info(f"通过标题 {title} 多候选未匹配年份，默认取第一个")
        return self._format_obj(tmdbinfos[0])

    @staticmethod
    def _format_obj(mediainfo) -> dict:
        tmdbinfo = mediainfo.to_dict()
        tmdbinfo["id"] = tmdbinfo.get("tmdb_id")
        tmdbinfo["media_type"] = MediaType.TV if tmdbinfo.get("type") == "电视剧" else MediaType.MOVIE
        return tmdbinfo

    @staticmethod
    def _format_dict(tmdbinfo: dict) -> Optional[dict]:
        if not tmdbinfo:
            return None
        tmdbinfo["id"] = tmdbinfo.get("id") or tmdbinfo.get("tmdb_id")
        if "media_type" not in tmdbinfo:
            tmdbinfo["media_type"] = MediaType.TV if tmdbinfo.get("type") in ["电视剧", "tv"] else MediaType.MOVIE
        return tmdbinfo