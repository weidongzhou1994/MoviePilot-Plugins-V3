"""
@Date         : 2026-11-30
@LastEditTime : 2026-11-30
@Author       : Weidong Zhou
@Function     : 
"""
import re
import xml.dom.minidom
from dataclasses import dataclass
from typing import List, Optional, Dict, Any

from app.schemas.types import MediaType
from app.sdk.logging import logger

@dataclass
class MediaRequest:
    """统一后的媒体请求数据结构（兼容 RSS 和 Emby Webhook）"""
    title: str
    origintitle: Optional[str]
    media_type: MediaType
    year: Optional[str]
    doubanid: Optional[str]
    tmdbid: Optional[str] = None
    link: Optional[str] = None
    save_path: Optional[str] = None
    username: str = "豆瓣订阅"


class RssParser:
    """专门解析豆瓣 RSS 的解析器"""
    
    @staticmethod
    def parse(xml_text: str) -> List[MediaRequest]:
        if not xml_text:
            return []

        items = []
        try:
            dom = xml.dom.minidom.parseString(xml_text)
            root = dom.documentElement
            item_nodes = root.getElementsByTagName("item")
            
            for item_node in item_nodes:
                def get_text(tag_name: str) -> Optional[str]:
                    nodes = item_node.getElementsByTagName(tag_name)
                    if nodes and nodes[0].firstChild:
                        return nodes[0].firstChild.nodeValue.strip()
                    return None

                title = get_text("title")
                origintitle = get_text("origintitle")
                link = get_text("link")
                mtype_str = get_text("mtype")
                year = get_text("year")
                doubanid = get_text("doubanid")

                if not title and not origintitle:
                    continue

                # 类型转换
                media_type = MediaType.UNKNOWN
                if mtype_str == "movie":
                    media_type = MediaType.MOVIE
                elif mtype_str == "tv":
                    media_type = MediaType.TV

                # 容错提取 doubanid
                if not doubanid and link:
                    match = re.search(r"/subject/(\d+)", link)
                    if match:
                        doubanid = match.group(1)

                items.append(MediaRequest(
                    title=title or origintitle,
                    origintitle=origintitle if origintitle != title else None,
                    media_type=media_type,
                    year=year,
                    doubanid=doubanid,
                    link=link
                ))
        except Exception as e:
            logger.error(f"RSS XML 解析异常: {str(e)}")
            
        return items


class EmbyWebhookParser:
    """专门解析神医 Emby Webhook 的解析器"""

    @staticmethod
    def parse(payload: Dict[str, Any]) -> Optional[MediaRequest]:
        # 1. 基础事件校验
        if payload.get("Event") != "library.subscribe":
            return None

        item = payload.get("Item", {})
        provider_ids = item.get("ProviderIds", {})
        
        # 2. 获取标识符 (注意键名的大小写，虽然 Emby 通常用首字母大写，但这里做个兼容)
        douban_id = provider_ids.get("Douban") or provider_ids.get("douban")
        tmdb_id = provider_ids.get("Tmdb") or provider_ids.get("tmdb")
        discover_type = provider_ids.get("DiscoverItemType") or provider_ids.get("discoveritemtype")

        if not douban_id and not tmdb_id:
            logger.warning(f"Webhook 事件缺少 TMDB/豆瓣标识，已忽略: {item.get('Name')}")
            return None

        # 3. 解析基础信息
        title = str(item.get("Name") or "").strip()
        year = str(item.get("ProductionYear") or "").strip()
        user_name = payload.get("User", {}).get("Name", "EmbyUser")

        # 4. 判断媒体类型（极其重要：千万别用 Item.Type，因为可能是 Trailer）
        media_type = MediaType.UNKNOWN
        if discover_type:
            if str(discover_type).lower() == "tv":
                media_type = MediaType.TV
            elif str(discover_type).lower() == "movie":
                media_type = MediaType.MOVIE
        
        # 如果没给 DiscoverItemType，尝试从 Emby 的 Type 猜（虽然可能不准）
        if media_type == MediaType.UNKNOWN and item.get("Type") in ["Movie", "Series"]:
            media_type = MediaType.MOVIE if item.get("Type") == "Movie" else MediaType.TV

        return MediaRequest(
            title=title,
            origintitle=None, # Webhook 里没 OriginalTitle
            media_type=media_type,
            year=year,
            doubanid=str(douban_id) if douban_id else None,
            tmdbid=str(tmdb_id) if tmdb_id else None,
            username=user_name
        )