"""Rough device categories from names and vendor strings. Only used while nothing better is known."""
from __future__ import annotations

_HINTS: tuple[tuple[tuple[str, ...], str], ...] = (
    (("iphone", "android", "galaxy", "pixel", "oneplus", "xiaomi-", "redmi", "huawei-", "phone"), "phone"),
    (("ipad", "tablet", "kindle", "fire-tab"), "tablet"),
    (("watch", "fitbit", "garmin"), "wearable"),
    (("macbook", "imac", "desktop", "laptop", "thinkpad", "-pc", "pc-", "rog-", "elitebook", "surface", "workstation"),
     "computer"),
    (("tv", "chromecast", "roku", "firetv", "fire-tv", "appletv", "apple-tv", "shield", "bravia", "webos", "tizen"), "tv"),
    (("sonos", "echo", "homepod", "speaker", "nest-audio", "nest-mini", "google-home"), "speaker"),
    (("printer", "officejet", "laserjet", "deskjet", "envy", "brother", "epson", "canon"), "printer"),
    (("nas", "synology", "diskstation", "qnap", "truenas", "unraid"), "storage"),
    (("camera", "cam-", "-cam", "doorbell", "ring-", "arlo", "wyze", "reolink", "eufy"), "camera"),
    (("playstation", "ps4", "ps5", "xbox", "nintendo", "switch", "steamdeck"), "console"),
    (("hue", "plug", "bulb", "tasmota", "shelly", "esphome", "tuya", "thermostat", "nest-", "ecobee", "homeassistant",
      "home-assistant", "zigbee"), "smart-home"),
    (("router", "gateway", "fritz", "livebox", "bbox", "hub", "openwrt", "unifi", "eero", "deco", "orbi"), "router"),
    (("esp32", "esp-", "espressif"), "iot"),
)

_VENDORS: tuple[tuple[tuple[str, ...], str], ...] = (
    (("sonos",), "speaker"),
    (("synology", "qnap"), "storage"),
    (("espressif", "tuya", "shelly", "signify", "philips lighting"), "smart-home"),
    (("nintendo", "sony interactive"), "console"),
    (("hp inc", "hewlett", "brother", "seiko epson", "canon"), "printer"),
    (("sagemcom", "technicolor", "arris", "zte", "huawei technologies", "avm", "tp-link", "netgear", "ubiquiti"),
     "router"),
    (("raspberry",), "computer"),
)


def from_name(name: str | None) -> str | None:
    low = (name or "").lower().replace(" ", "-").replace("_", "-")
    if not low:
        return None
    for words, category in _HINTS:
        if any(w in low for w in words):
            return category
    return None


def from_vendor(vendor: str | None) -> str | None:
    low = (vendor or "").lower()
    if not low:
        return None
    for words, category in _VENDORS:
        if any(w in low for w in words):
            return category
    return None


# How sure each source is about the category it suggests (higher wins).
CONFIDENCE = {"user": 100, "netpulse": 90, "node": 85, "mdns": 70, "sinkhole": 60, "dhcp": 50, "ssdp": 45,
              "espresense": 40, "name": 30, "vendor": 20}
