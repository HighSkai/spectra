"""MAC address helpers and vendor lookup from the IEEE registry (MA-L, MA-M and MA-S assignments).

The Docker image ships the Debian `ieee-data` package (/usr/share/ieee-data). For local development,
`spectra-server oui-update` downloads the same oui.csv into the data folder.
"""
from __future__ import annotations

import csv
import logging
import re
from pathlib import Path

log = logging.getLogger("spectra.oui")

SYSTEM_FILES = (
    Path("/usr/share/ieee-data/oui.csv"),
    Path("/usr/share/ieee-data/mam.csv"),
    Path("/usr/share/ieee-data/oui36.csv"),
)
IEEE_URL = "https://standards-oui.ieee.org/oui/oui.csv"

_HEX = re.compile(r"[^0-9a-f]")
_SUFFIX = re.compile(
    r"[,.]?\s+(inc|incorporated|corp|corporation|co|company|ltd|limited|llc|gmbh|ag|sa|s\.a|bv|b\.v|plc|"
    r"oy|ab|as|sas|s\.a\.s|srl|spa|pte|pty|kk|k\.k|bhd|sdn)\.?$", re.I)


def normalize_mac(value: str | None) -> str | None:
    """'AA-BB-CC-DD-EE-FF', 'aabb.ccdd.eeff' or 'aabbccddeeff' -> 'aa:bb:cc:dd:ee:ff'. None if not a MAC."""
    if not value:
        return None
    hexes = _HEX.sub("", value.lower())
    if len(hexes) != 12:
        return None
    return ":".join(hexes[i:i + 2] for i in range(0, 12, 2))


def is_unicast(mac: str) -> bool:
    return not int(mac[:2], 16) & 0x01 and mac not in ("00:00:00:00:00:00",)


def is_private(mac: str) -> bool:
    """Locally administered: a randomised 'private Wi-Fi address' on phones, or a virtual interface."""
    return bool(int(mac[:2], 16) & 0x02)


def clean_org(name: str) -> str:
    name = " ".join(name.replace(" ", " ").split())
    for _ in range(3):
        stripped = _SUFFIX.sub("", name).rstrip(" ,.")
        if stripped == name:
            break
        name = stripped
    return name


class OuiTable:
    def __init__(self) -> None:
        self.prefixes: dict[str, str] = {}

    def __len__(self) -> int:
        return len(self.prefixes)

    def load_csv(self, path: Path) -> int:
        added = 0
        with path.open(encoding="utf-8", errors="replace", newline="") as f:
            for row in csv.reader(f):
                if len(row) < 3 or row[0] == "Registry":
                    continue
                prefix = _HEX.sub("", row[1].lower())
                if len(prefix) in (6, 7, 9) and row[2].strip():
                    self.prefixes[prefix] = clean_org(row[2])
                    added += 1
        return added

    def lookup(self, mac: str | None) -> str | None:
        mac = normalize_mac(mac)
        if not mac:
            return None
        if is_private(mac):
            return None
        hexes = mac.replace(":", "")
        for n in (9, 7, 6):
            org = self.prefixes.get(hexes[:n])
            if org:
                return org
        return None

    def prefix_for(self, org_substring: str) -> str | None:
        """First MA-L prefix whose organisation contains the text (the simulator uses real prefixes)."""
        needle = org_substring.lower()
        exact = next((p for p, org in self.prefixes.items() if len(p) == 6 and org.lower() == needle), None)
        if exact:
            return exact
        return next((p for p, org in self.prefixes.items() if len(p) == 6 and needle in org.lower()), None)


def load_table(data_dir: Path, extra: Path | None = None) -> OuiTable:
    table = OuiTable()
    candidates = [p for p in (extra, *SYSTEM_FILES, data_dir / "oui.csv") if p]
    for path in candidates:
        if path.exists():
            try:
                table.load_csv(path)
            except OSError as exc:
                log.warning("could not read %s: %s", path, exc)
    if not table:
        log.warning("no OUI list found: vendors will show as unknown (run `spectra-server oui-update`)")
    else:
        log.info("vendor list: %d prefixes", len(table))
    return table


def download(data_dir: Path) -> Path:
    import httpx

    data_dir.mkdir(parents=True, exist_ok=True)
    target = data_dir / "oui.csv"
    tmp = target.with_suffix(".part")
    with httpx.stream("GET", IEEE_URL, timeout=60, follow_redirects=True,
                      headers={"User-Agent": "spectra-server (oui-update)"}) as r:
        r.raise_for_status()
        with tmp.open("wb") as f:
            for chunk in r.iter_bytes():
                f.write(chunk)
    tmp.replace(target)
    return target
