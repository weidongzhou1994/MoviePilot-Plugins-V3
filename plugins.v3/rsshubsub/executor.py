"""
@Date         : 2026-11-30
@LastEditTime : 2026-11-30
@Author       : Weidong Zhou
@Function     : 
"""
from typing import Optional, Tuple
from app.sdk.logging import logger
from app.chain.subscribe import SubscribeChain
from app.chain.media import MediaChain
from app.schemas.types import MediaType, MediaSource

class SubscribeExecutor:
    def __init__(self, subscribe_chain: SubscribeChain = None, media_chain: MediaChain = None):
        self.subscribe_chain = subscribe_chain or SubscribeChain()
        self.media_chain = media_chain or MediaChain()

    async def execute(self, tmdbinfo: Optional[dict], req) -> str:
        """
        执行订阅，返回状态字符串供主入口记录。
        """
        # 提取通用信息
        title = getattr(req, 'title', '未知标题')
        year = getattr(req, 'year', '')
        mtype = getattr(req, 'media_type', MediaType.UNKNOWN)
        
        # 提取后置参数
        save_path = getattr(req, 'save_path', None)
        username = getattr(req, 'username', '豆瓣订阅')

        # ==========================================
        # 场景一：识别成功，拿到了 TMDB 信息
        # ==========================================
        if tmdbinfo and tmdbinfo.get("id"):
            tmdb_id = str(tmdbinfo["id"])
            # 以识别结果为准，纠正原本的类型
            if tmdbinfo.get("media_type"):
                mtype = tmdbinfo["media_type"]
            
            if mtype == MediaType.MOVIE:
                sid, msg = await self._add_by_tmdb(title, year, mtype, None, tmdb_id, save_path, username)
                return "已订阅电影" if sid else f"跳过电影: {msg}"

            # 剧集：获取总季数并循环
            total_seasons = 1
            try:
                mediainfo = self.media_chain.recognize_media(
                    media_source=MediaSource.TMDB, media_id=tmdb_id, mtype=MediaType.TV
                )
                if mediainfo and getattr(mediainfo, "number_of_seasons", None):
                    total_seasons = mediainfo.number_of_seasons
            except Exception as e:
                logger.error(f"获取 {title} 总季数失败，默认按 1 季处理: {e}")

            logger.info(f"开始全季订阅: {title} ({year})，共 {total_seasons} 季")
            success_count = 0
            for season in range(1, total_seasons + 1):
                sid, _ = await self._add_by_tmdb(title, year, mtype, season, tmdb_id, save_path, username)
                if sid:
                    success_count += 1

            if success_count > 0:
                return f"已添加全季 ({success_count}/{total_seasons} 季)"
            return "全季均已存在或跳过"

        # ==========================================
        # 场景二：识别失败，但神医提供了豆瓣 ID，使用豆瓣身份兜底
        # ==========================================
        douban_id = getattr(req, 'doubanid', None)
        if douban_id:
            logger.info(f"TMDB 识别失败，降级直接使用豆瓣身份 {douban_id} 订阅")
            # 注意：直接用豆瓣身份订阅时，通常无法预知总季数，只能订阅整剧(season=1)或由底层处理
            sid, msg = await self._add_by_douban(title, year, mtype, douban_id, save_path, username)
            if sid:
                return "通过豆瓣身份兜底订阅成功"
            return f"豆瓣订阅跳过: {msg}"

        return "未识别且无兜底身份"

    async def _add_by_tmdb(self, title, year, mtype, season, tmdb_id, save_path, username) -> Tuple[Optional[int], str]:
        """通过 TMDB 身份添加订阅"""
        try:
            sid, msg = await self.subscribe_chain.async_add(
                title=title, year=str(year), mtype=mtype, season=season,
                media_source=MediaSource.TMDB, media_id=str(tmdb_id),
                username=username, save_path=save_path,
                message=False, exist_ok=True
            )
            return sid, msg
        except Exception as e:
            logger.error(f"添加 TMDB 订阅 {title} S{season} 失败: {e}")
            return None, str(e)

    async def _add_by_douban(self, title, year, mtype, douban_id, save_path, username) -> Tuple[Optional[int], str]:
        """通过豆瓣身份添加订阅 (MP v3 内部会自动尝试转换)"""
        try:
            # MP 的 async_add 支持传入 douban_id 来订阅，底层会尝试转换到 TMDB
            sid, msg = await self.subscribe_chain.async_add(
                title=title, year=str(year), mtype=mtype, season=1, # 豆瓣身份不用循环季，传1即可
                media_source=MediaSource.Douban, media_id=str(douban_id),
                username=username, save_path=save_path,
                message=False, exist_ok=True
            )
            return sid, msg
        except Exception as e:
            logger.error(f"添加豆瓣订阅 {title} 失败: {e}")
            return None, str(e)