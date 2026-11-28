"""Settings, read from SPECTRA_* environment variables (docker compose passes them from .env).

Every secret can also come from a file: SPECTRA_MQTT_PASSWORD_FILE=/run/secrets/mqtt reads that file.
"""
from __future__ import annotations

import ipaddress
import os
from dataclasses import dataclass, field
from pathlib import Path

REPO_DIR = Path(__file__).resolve().parents[3]

ALL_SOURCES = ("arp", "dhcp", "mdns", "ssdp", "mqtt", "netpulse", "sinkhole")

# Who may open Spectra: private ranges, loopback, link-local and the 100.64/10 range that
# Tailscale and some WireGuard setups use. A request from anywhere else is refused, so a port
# forwarded by mistake still doesn't expose the house.
DEFAULT_ALLOW = (
    "127.0.0.0/8", "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "100.64.0.0/10", "169.254.0.0/16",
    "::1/128", "fc00::/7", "fe80::/10",
)


def _env(name: str, default: str | None = None) -> str | None:
    path = os.environ.get(f"SPECTRA_{name}_FILE")
    if path:
        return Path(path).read_text(encoding="utf-8").strip()
    value = os.environ.get(f"SPECTRA_{name}")
    return value if value not in (None, "") else default


def _bool(name: str, default: bool) -> bool:
    value = _env(name)
    if value is None:
        return default
    return value.strip().lower() not in ("0", "false", "no", "off")


def _int(name: str, default: int) -> int:
    value = _env(name)
    return int(value) if value is not None else default


def _float(name: str, default: float) -> float:
    value = _env(name)
    return float(value) if value is not None else default


def _list(name: str, default: tuple[str, ...]) -> tuple[str, ...]:
    value = _env(name)
    if value is None:
        return default
    return tuple(v.strip() for v in value.replace(";", ",").split(",") if v.strip())


@dataclass
class Settings:
    data_dir: Path = Path("data")
    scenes_dir: Path = REPO_DIR / "scenes"
    scene: str = "demo"
    viewer_dist: Path | None = None
    host: str = "0.0.0.0"
    port: int = 8420

    # Access
    auth: bool = True
    key: str | None = None
    allow_cidrs: tuple[str, ...] = DEFAULT_ALLOW
    allow_hosts: tuple[str, ...] = ()

    # Your network. Scanning sources stay off until `subnet` names it.
    sources: tuple[str, ...] = ALL_SOURCES
    subnet: str | None = None
    interface: str | None = None
    gateway_mac: str | None = None
    arp_read_s: float = 20.0
    arp_sweep_s: float = 300.0
    ssdp_search_s: float = 600.0
    wifi_offline_s: float = 900.0
    learning_s: float = 600.0

    # ESPresense over MQTT
    mqtt_host: str = "localhost"
    mqtt_port: int = 1883
    mqtt_user: str | None = None
    mqtt_password: str | None = None
    mqtt_prefix: str = "espresense"
    ble_offline_s: float = 120.0

    # NetPulse
    netpulse_url: str | None = None
    netpulse_user: str | None = None
    netpulse_password: str | None = None
    netpulse_ca: str | None = None
    netpulse_every_s: float = 300.0
    netpulse_webhook_secret: str | None = None

    # Sinkhole
    sinkhole_url: str | None = None
    sinkhole_profile: str = "home"

    # History
    keep_unclaimed_h: float = 24.0
    keep_mine_days: float = 7.0

    # Development
    sim: bool = False
    oui_file: Path | None = None
    log_level: str = "info"

    extra: dict = field(default_factory=dict)

    @classmethod
    def from_env(cls) -> Settings:
        s = cls()
        s.data_dir = Path(_env("DATA", str(s.data_dir)))
        s.scenes_dir = Path(_env("SCENES", str(s.scenes_dir)))
        s.scene = _env("SCENE", s.scene)
        dist = _env("VIEWER_DIST")
        if dist is None and (REPO_DIR / "viewer" / "dist" / "index.html").exists():
            dist = str(REPO_DIR / "viewer" / "dist")
        s.viewer_dist = Path(dist) if dist else None
        s.host = _env("HOST", s.host)
        s.port = _int("PORT", s.port)
        s.auth = _bool("AUTH", s.auth)
        s.key = _env("KEY")
        s.allow_cidrs = _list("ALLOW", s.allow_cidrs)
        s.allow_hosts = _list("HOSTS", s.allow_hosts)
        s.sources = tuple(x.lower() for x in _list("SOURCES", s.sources))
        s.subnet = _env("SUBNET")
        s.interface = _env("INTERFACE")
        s.gateway_mac = _env("GATEWAY_MAC")
        s.arp_read_s = _float("ARP_READ_S", s.arp_read_s)
        s.arp_sweep_s = _float("ARP_SWEEP_S", s.arp_sweep_s)
        s.ssdp_search_s = _float("SSDP_SEARCH_S", s.ssdp_search_s)
        s.wifi_offline_s = _float("WIFI_OFFLINE_S", s.wifi_offline_s)
        s.learning_s = _float("LEARNING_S", s.learning_s)
        s.mqtt_host = _env("MQTT_HOST", s.mqtt_host)
        s.mqtt_port = _int("MQTT_PORT", s.mqtt_port)
        s.mqtt_user = _env("MQTT_USER")
        s.mqtt_password = _env("MQTT_PASSWORD")
        s.mqtt_prefix = _env("MQTT_PREFIX", s.mqtt_prefix)
        s.ble_offline_s = _float("BLE_OFFLINE_S", s.ble_offline_s)
        s.netpulse_url = _env("NETPULSE_URL")
        s.netpulse_user = _env("NETPULSE_USER")
        s.netpulse_password = _env("NETPULSE_PASSWORD")
        s.netpulse_ca = _env("NETPULSE_CA")
        s.netpulse_every_s = _float("NETPULSE_EVERY_S", s.netpulse_every_s)
        s.netpulse_webhook_secret = _env("NETPULSE_WEBHOOK_SECRET")
        s.sinkhole_url = _env("SINKHOLE_URL")
        s.sinkhole_profile = _env("SINKHOLE_PROFILE", s.sinkhole_profile)
        s.keep_unclaimed_h = _float("KEEP_UNCLAIMED_H", s.keep_unclaimed_h)
        s.keep_mine_days = _float("KEEP_MINE_DAYS", s.keep_mine_days)
        s.sim = _bool("SIM", s.sim)
        oui = _env("OUI_FILE")
        s.oui_file = Path(oui) if oui else None
        s.log_level = _env("LOG_LEVEL", s.log_level)
        s.validate()
        return s

    def validate(self) -> None:
        unknown = set(self.sources) - set(ALL_SOURCES)
        if unknown:
            raise ValueError(f"SPECTRA_SOURCES: unknown source(s) {', '.join(sorted(unknown))}")
        for cidr in self.allow_cidrs:
            ipaddress.ip_network(cidr, strict=False)
        if self.subnet:
            net = ipaddress.ip_network(self.subnet, strict=False)
            if net.version != 4 or not net.is_private:
                raise ValueError("SPECTRA_SUBNET must be a private IPv4 network such as 192.168.1.0/24")
        if not 1 <= self.port <= 65535:
            raise ValueError("SPECTRA_PORT must be 1-65535")

    def enabled(self, source: str) -> bool:
        return source in self.sources
