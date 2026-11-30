"""
@Date         : 2026-11-30
@LastEditTime : 2026-11-30
@Author       : Weidong Zhou
@Function     : 
"""

from typing import Any, Dict, List, Optional, Tuple
from app.sdk.plugin import _PluginBase

class DoubanRssSub(_PluginBase):
    plugin_name = "豆瓣/神医全季订阅"
    plugin_desc = "测试加载"
    plugin_icon = "https://raw.githubusercontent.com/jxxghp/MoviePilot-Plugins/main/icons/douban.png"
    plugin_version = "1.0.2"
    plugin_author = "Weidong Zhou"
    author_url = "https://github.com/weidongzhou1994"
    plugin_config_prefix = "doubanrsssub_"
    plugin_order = 50
    auth_level = 1

    def init_plugin(self, config: Optional[Dict[str, Any]] = None) -> None:
        pass

    def get_state(self) -> bool:
        return False

    def get_form(self) -> Tuple[List[dict], Dict[str, Any]]:
        return [{"component": "div", "text": "插件加载成功！问题出在其他三个文件里。"}], {}

    def get_page(self) -> List[dict]:
        return []

    def stop_service(self) -> None:
        pass