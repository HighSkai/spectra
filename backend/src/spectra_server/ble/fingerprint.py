"""What an ESPresense device id says about the device, and how much to trust it.

ESPresense already groups adverts into ids by their content, so a phone that rotates its Bluetooth
address keeps the same id as long as its advert looks the same. Some ids name one device
(an IRK-resolved iPhone, a beacon, a tracker keyed by MAC). Others only describe a kind of device
(`apple:1005:9-26`, `msft:cdp:…`, `md:…`). Several devices can share one of those, and a device can
move to another one. Spectra keeps those as "fingerprint" devices and labels them as unidentified,
rather than pretending they are one known thing.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

_MAC12 = re.compile(r"^[0-9a-f]{12}$")

# Apple Continuity message types (first byte of the manufacturer data after 0x004C).
APPLE_TYPES = {
    0x05: "AirDrop", 0x07: "AirPods or Beats", 0x09: "AirPlay target", 0x0C: "Handoff",
    0x0F: "Nearby action", 0x10: "iPhone, iPad, Mac or Watch", 0x12: "Find My accessory",
}
# Bluetooth SIG company identifiers that are common in a home.
COMPANIES = {
    0x004C: "Apple", 0x0006: "Microsoft", 0x0075: "Samsung", 0x00E0: "Google", 0x0087: "Garmin",
    0x0059: "Nordic Semiconductor", 0x0499: "Ruuvi", 0x02E5: "Espressif", 0x0157: "Huami",
}
SERVICES = {
    "180d": ("wearable", "heart-rate sensor"), "fe95": ("smart-home", "Xiaomi"),
    "fe2c": (None, "Google Fast Pair"), "feaa": ("beacon", "Eddystone"), "fd6f": ("phone", "exposure notification"),
}
TAGGED = {
    # ESPresense vendor tags whose id ends in the device's MAC.
    "tile": ("tracker", "Tile tracker"), "onekey": ("tracker", "OneKey tracker"), "itag": ("tracker", "iTag tracker"),
    "trackr": ("tracker", "TrackR tracker"), "tractive": ("tracker", "Tractive pet tracker"),
    "nut": ("tracker", "Nut tracker"), "itrack": ("tracker", "iTrack tracker"), "vanmoof": ("iot", "VanMoof bike"),
    "meater": ("iot", "Meater thermometer"), "flora": ("smart-home", "Mi Flora plant sensor"),
    "mitherm": ("smart-home", "Xiaomi thermometer"), "sonos": ("speaker", "Sonos speaker"),
    "garmin": ("wearable", "Garmin watch"), "mikrotik": ("iot", "MikroTik beacon"), "mifit": ("wearable", "Mi Band"),
    "samsung": ("phone", "Samsung device"), "dexa": ("iot", "Dexa sensor"),
}
NAME_HINTS = (
    (("watch", "band", "fitbit", "garmin", "whoop", "ring"), "wearable"),
    (("buds", "airpods", "headphone", "headset", "beats", "wh-", "wf-"), "wearable"),
    (("tv", "chromecast", "roku", "firestick", "bravia"), "tv"),
    (("speaker", "sonos", "echo", "homepod", "jbl", "bose"), "speaker"),
    (("phone", "iphone", "pixel", "galaxy"), "phone"),
    (("macbook", "laptop", "thinkpad", "surface"), "computer"),
    (("ipad", "tab"), "tablet"),
    (("tile", "tag", "tracker"), "tracker"),
    (("controller", "dualsense", "joy-con", "xbox"), "console"),
)


@dataclass(frozen=True)
class Fingerprint:
    id_type: str
    identity: str  # identified | fingerprint
    label: str
    category: str
    vendor: str | None
    hint: str  # one sentence for the details panel

    def public(self) -> dict:
        return {"type": self.id_type, "label": self.label, "hint": self.hint, "stable": self.identity == "identified"}


def classify(device_id: str, name: str | None = None) -> Fingerprint | None:
    """Fingerprint for an ESPresense id, or None for ids that aren't a device (node-to-node beacons)."""
    raw = device_id.strip()
    low = raw.lower()
    prefix, _, rest = low.partition(":")

    if prefix == "node":
        return None
    if prefix == "irk":
        return Fingerprint("irk", "identified", "Apple device (resolved with its IRK)", "phone", "Apple",
                           "One of your Apple devices, recognised through the identity key you gave ESPresense.")
    if prefix == "known":
        return Fingerprint("known", "identified", "Known device", "unknown", None,
                           "Listed in ESPresense's known_macs setting.")
    if prefix in ("ibeacon", "altbeacon"):
        parts = rest.split("-")
        major_minor = "/".join(parts[-2:]) if len(parts) >= 3 else ""
        kind = "iBeacon" if prefix == "ibeacon" else "AltBeacon"
        return Fingerprint(prefix, "identified", f"{kind} {major_minor}".strip(), "beacon", None,
                           f"A {kind} configuration. Every beacon set to the same UUID, major and minor shares this id.")
    if prefix == "eddy":
        return Fingerprint("eddystone", "identified", "Eddystone beacon", "beacon", None,
                           "An Eddystone UID beacon.")
    if prefix == "name":
        label = name or rest.replace("-", " ").strip().title() or "Named device"
        return Fingerprint("name", "identified", label, _category_from_name(label), None,
                           "Recognised by the name it broadcasts. Two devices with the same name would share it.")
    if prefix in TAGGED:
        category, label = TAGGED[prefix]
        return Fingerprint("tagged", "identified", label, category, None,
                           "Recognised from its advertisement format and address.")
    if _MAC12.match(low):
        return Fingerprint("mac", "identified", name or "Bluetooth device", _category_from_name(name), None,
                           "Uses a fixed Bluetooth address.")
    if prefix == "apple":
        if rest.startswith("findmy"):
            return Fingerprint("apple", "fingerprint", "Find My accessory", "tracker", "Apple",
                               "An AirTag or another Find My accessory. Its address rotates, so it can't be told apart "
                               "from others like it.")
        hint = "an Apple device"
        try:
            kind = APPLE_TYPES.get(int(rest[:2], 16))
            if kind:
                hint = f"Apple Continuity type 0x{int(rest[:2], 16):02X}: probably {kind}"
        except ValueError:
            pass
        return Fingerprint("apple", "fingerprint", "Unidentified Apple device", "phone", "Apple",
                           f"Grouped by advertisement fingerprint ({hint}). It can be more than one device, and the "
                           "same device can reappear under another id. Add its IRK to ESPresense to identify it.")
    if prefix == "msft":
        return Fingerprint("msft", "fingerprint", "Unidentified Windows device", "computer", "Microsoft",
                           "A Windows PC or phone link advert (Microsoft CDP), grouped by fingerprint.")
    if prefix == "md":
        company = _company(rest.split(":")[0])
        label = f"Unidentified {company} device" if company else "Unidentified device"
        return Fingerprint("md", "fingerprint", label, "unknown", company,
                           "Grouped by manufacturer data. It can be more than one device.")
    if prefix in ("sd", "ad"):
        category, what = _service(rest)
        label = f"Unidentified device ({what})" if what else "Unidentified device"
        return Fingerprint(prefix, "fingerprint", label, category or "unknown", None,
                           "Grouped by the services it advertises. It can be more than one device.")
    if prefix == "exp":
        return Fingerprint("exp", "fingerprint", "Phone (exposure notification)", "phone", None,
                           "A phone broadcasting rotating exposure-notification ids. It can't be identified.")
    if prefix == "smarttag":
        return Fingerprint("smarttag", "fingerprint", "Samsung SmartTag", "tracker", "Samsung",
                           "A SmartTag with a rotating address.")
    if ":" not in low:
        # An alias you set in ESPresense (a device config), e.g. "my-phone".
        return Fingerprint("alias", "identified", name or raw.replace("-", " ").replace("_", " ").strip().title(),
                           _category_from_name(raw), None, "Named by an ESPresense device alias.")
    return Fingerprint(prefix, "fingerprint", "Unidentified device", "unknown", None,
                       "Grouped by advertisement fingerprint. It can be more than one device.")


def _category_from_name(name: str | None) -> str:
    low = (name or "").lower()
    for words, category in NAME_HINTS:
        if any(w in low for w in words):
            return category
    return "unknown"


def _company(hexid: str) -> str | None:
    try:
        value = int(hexid[:4], 16)
    except ValueError:
        return None
    swapped = ((value & 0xFF) << 8) | (value >> 8)
    return COMPANIES.get(value) or COMPANIES.get(swapped)


def _service(rest: str) -> tuple[str | None, str | None]:
    for uuid, (category, what) in SERVICES.items():
        if uuid in rest:
            return category, what
    return None, None
