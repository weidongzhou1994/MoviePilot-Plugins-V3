from dataclasses import dataclass


@dataclass
class PluginConfig:
    enabled: bool = False
    notify: bool = True

    # CMS 触发
    cms_url: str = ""
    cms_token: str = ""
    cms_timeout: int = 30

    # 路径推导与等待
    source_prefix: str = ""            # 115 源目录在 MP 里的前缀 (如 /mnt/u115)
    strm_root: str = ""                # STRM 生成目录在 MP 里的前缀 (如 /media/strm)
    path_to: str = ""                  # STRM 生成目录在 Emby 里的前缀 (如 /data/strm)
    wait_timeout: int = 300            # 等待文件生成的最长秒数
    wait_interval: int = 10            # 轮询间隔秒数

    # Emby
    emby_name: str = ""

    # 批处理
    batch_quiet_seconds: int = 60
    batch_max_size: int = 1000
    batch_retry_limit: int = 3

    @classmethod
    def from_dict(cls, raw: dict) -> "PluginConfig":
        raw = raw or {}
        return cls(
            enabled=bool(raw.get("enabled", False)),
            notify=bool(raw.get("notify", True)),
            cms_url=str(raw.get("cms_url") or "").rstrip("/"),
            cms_token=str(raw.get("cms_token") or ""),
            cms_timeout=int(raw.get("cms_timeout") or 30),
            source_prefix=str(raw.get("source_prefix") or "").rstrip("/"),
            strm_root=str(raw.get("strm_root") or "").rstrip("/"),
            path_to=str(raw.get("path_to") or "").rstrip("/"),
            wait_timeout=int(raw.get("wait_timeout") or 300),
            wait_interval=int(raw.get("wait_interval") or 10),
            emby_name=str(raw.get("emby_name") or ""),
            batch_quiet_seconds=int(raw.get("batch_quiet_seconds") or 60),
            batch_max_size=int(raw.get("batch_max_size") or 1000),
            batch_retry_limit=int(raw.get("batch_retry_limit") or 3),
        )