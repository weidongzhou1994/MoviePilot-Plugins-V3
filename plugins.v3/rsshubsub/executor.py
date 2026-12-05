"""
@Date         : 2026-12-01
@Author       : Weidong Zhou
@Function     : 订阅执行器（含媒体库与订阅存在性检查）
"""
from typing import Optional, Tuple
from app.sdk.logging import logger
from app.sdk.media import MetaInfo
from app.chain.subscribe import SubscribeChain
from app.chain.media import MediaChain
from app.chain.download import DownloadChain
from app.schemas.types import MediaType, MediaSource

class SubscribeExecutor:
    def __init__(self, subscribe_chain: SubscribeChain = None, media_chain: MediaChain = None, download_chain: DownloadChain = None):
        self.subscribe_chain = subscribe_chain or SubscribeChain()
        self.media_chain = media_chain or MediaChain()
        self.download_chain = download_chain or DownloadChain()

    async def execute(self, tmdbinfo: Optional[dict], req, send_message: bool = True) -> str:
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

            # 获取 TMDB 详情（用于检查媒体库及查季数）
            mediainfo = None
            if mtype == MediaType.MOVIE or mtype == MediaType.TV:
                try:
                    mediainfo = self.media_chain.recognize_media(
                        media_source=MediaSource.TMDB, media_id=tmdb_id, mtype=mtype
                    )
                except Exception as e:
                    logger.error(f"获取 {title} TMDB详情失败: {e}")

            # 电影
            if mtype == MediaType.MOVIE:
                meta = MetaInfo(title)
                meta.year = year
                meta.type = mtype
                
                # 1. 检查媒体库
                if mediainfo:
                    try:
                        exist_flag, _ = self.download_chain.get_no_exists_info(meta=meta, mediainfo=mediainfo)
                        if exist_flag:
                            logger.info(f"{title} 媒体库中已存在，跳过订阅")
                            return "电影媒体库已存在，跳过"
                    except Exception as e:
                        logger.warning(f"检查电影媒体库超时/失败，默认继续: {e}")

                # 2. 检查订阅列表
                try:
                    if self.subscribe_chain.exists(meta=meta, mediainfo=mediainfo):
                        logger.info(f"{title} 订阅列表中已存在，跳过")
                        return "电影订阅已存在，跳过"
                except Exception as e:
                    logger.warning(f"检查电影订阅存在性失败: {e}")

                sid, msg = await self._add_by_tmdb(title, year, mtype, None, tmdb_id, save_path, username, send_message)
                return "已订阅电影" if sid else f"跳过电影: {msg}"

            # 剧集：获取总季数并循环
            total_seasons = 1
            if mediainfo and getattr(mediainfo, "number_of_seasons", None):
                total_seasons = mediainfo.number_of_seasons

            logger.info(f"开始全季订阅: {title} ({year})，共 {total_seasons} 季")
            success_count = 0
            skip_count = 0
            
            for season in range(1, total_seasons + 1):
                meta = MetaInfo(title)
                meta.year = year
                meta.type = mtype
                meta.begin_season = season

                # 1. 强制检查该季是否在媒体库
                if mediainfo:
                    try:
                        totals = {}
                        if hasattr(mediainfo, "seasons") and mediainfo.seasons:
                            totals = {season: max(mediainfo.seasons.get(season, [1]))}
                        
                        exist_flag, _ = self.download_chain.get_no_exists_info(meta=meta, mediainfo=mediainfo, totals=totals)
                        if exist_flag:
                            logger.info(f"{title} S{season:02d} 媒体库中已存在，跳过")
                            skip_count += 1
                            continue
                    except Exception as e:
                        logger.warning(f"检查剧集 S{season:02d} 媒体库超时/失败，默认继续: {e}")

                # 2. 检查该季是否已在订阅列表
                try:
                    if self.subscribe_chain.exists(meta=meta, mediainfo=mediainfo):
                        logger.info(f"{title} S{season:02d} 订阅列表中已存在，跳过")
                        skip_count += 1
                        continue
                except Exception as e:
                    logger.warning(f"检查剧集 S{season:02d} 订阅存在性失败: {e}")

                sid, _ = await self._add_by_tmdb(title, year, mtype, season, tmdb_id, save_path, username, send_message)
                if sid:
                    success_count += 1

            if success_count > 0:
                return f"已添加全季 ({success_count}/{total_seasons} 季)"
            elif skip_count == total_seasons:
                return "全季均已在媒体库或订阅中，跳过"
            return "全季均已存在或跳过"

        # ==========================================
        # 场景二：识别失败，但神医提供了豆瓣 ID，使用豆瓣身份兜底
        # ==========================================
        douban_id = getattr(req, 'doubanid', None)
        if douban_id:
            logger.info(f"TMDB 识别失败，降级直接使用豆瓣身份 {douban_id} 订阅")
            sid, msg = await self._add_by_douban(title, year, mtype, douban_id, save_path, username, send_message)
            if sid:
                return "通过豆瓣身份兜底订阅成功"
            return f"豆瓣订阅跳过: {msg}"

        return "未识别且无兜底身份"

    async def _add_by_tmdb(self, title, year, mtype, season, tmdb_id, save_path, username, send_message) -> Tuple[Optional[int], str]:
        try:
            sid, msg = await self.subscribe_chain.async_add(
                title=title, year=str(year), mtype=mtype, season=season,
                media_source=MediaSource.TMDB, media_id=str(tmdb_id),
                username=username, save_path=save_path,
                message=send_message, exist_ok=True
            )
            return sid, msg
        except Exception as e:
            logger.error(f"添加 TMDB 订阅 {title} S{season} 失败: {e}")
            return None, str(e)

    async def _add_by_douban(self, title, year, mtype, douban_id, save_path, username, send_message) -> Tuple[Optional[int], str]:
        try:
            sid, msg = await self.subscribe_chain.async_add(
                title=title, year=str(year), mtype=mtype, season=1,
                media_source=MediaSource.Douban, media_id=str(douban_id),
                username=username, save_path=save_path,
                message=send_message, exist_ok=True
            )
            return sid, msg
        except Exception as e:
            logger.error(f"添加豆瓣订阅 {title} 失败: {e}")
            return None, str(e)