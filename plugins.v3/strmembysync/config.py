from dataclasses import dataclass


@dataclass
class PluginConfig:
    enabled: bool = False
    notify: bool = True

    cms_url: str = ""
    cms_token: str = ""
    cms_timeout: int = 30

    strm_root: str = ""
    scan_interval: int = 60
    scan_settle_seconds: int = 30

    emby_name: str = ""
    path_to: str = ""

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
            strm_root=str(raw.get("strm_root") or "").rstrip("/"),
            scan_interval=int(raw.get("scan_interval") or 60),
            scan_settle_seconds=int(raw.get("scan_settle_seconds") or 30),
            emby_name=str(raw.get("emby_name") or ""),
            path_to=str(raw.get("path_to") or "").rstrip("/"),
            batch_quiet_seconds=int(raw.get("batch_quiet_seconds") or 60),
            batch_max_size=int(raw.get("batch_max_size") or 1000),
            batch_retry_limit=int(raw.get("batch_retry_limit") or 3),
        )