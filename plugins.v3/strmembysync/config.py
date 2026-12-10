from dataclasses import dataclass


@dataclass
class PluginConfig:
    enabled: bool = False
    notify: bool = True

    # CMS 触发
    cms_url: str = ""
    cms_token: str = ""
    cms_notify_type: str = "lift_sync"  # 新增：通知类型
    cms_timeout: int = 30

    # 路径推导与等待
    source_prefix: str = ""
    strm_root: str = ""
    path_to: str = ""
    wait_timeout: int = 300
    wait_interval: int = 10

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
            cms_notify_type=str(raw.get("cms_notify_type") or "lift_sync"),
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