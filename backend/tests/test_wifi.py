import socket
import struct

from spectra_server.netutil import Interface, find_home_interface, sweep_targets
from spectra_server.oui import OuiTable, clean_org, is_private, normalize_mac
from spectra_server.wifi import Observation, arp, dhcp, mdns, ssdp


def dhcp_packet(mac: bytes, msg_type: int, options: dict[int, bytes]) -> bytes:
    pkt = bytearray(240)
    pkt[0], pkt[1], pkt[2] = 1, 1, 6
    pkt[28:34] = mac
    pkt[236:240] = b"\x63\x82\x53\x63"
    opts = bytearray([53, 1, msg_type])
    for code, value in options.items():
        opts += bytes([code, len(value)]) + value
    return bytes(pkt + opts + b"\xff")


def test_dhcp_parse():
    raw = dhcp_packet(bytes.fromhex("ae419c077715"), 3, {
        12: b"Galaxy-S24", 60: b"android-dhcp-14", 50: socket.inet_aton("192.168.1.77"), 55: bytes([1, 3, 6, 15])})
    info = dhcp.parse(raw)
    assert info == {"mac": "ae:41:9c:07:77:15", "type": "request", "ip": "192.168.1.77", "hostname": "Galaxy-S24",
                    "vendor_class": "android-dhcp-14", "prl": "1,3,6,15"}
    assert dhcp.category_for(info) == "phone"
    assert dhcp.parse(raw[:100]) is None
    assert dhcp.parse(b"\x02" + raw[1:]) is None  # a server reply, not a client


def test_proc_arp_and_frames():
    text = ("IP address       HW type     Flags       HW address            Mask     Device\n"
            "192.168.1.1      0x1         0x2         58:1d:d8:3e:10:01     *        eth0\n"
            "192.168.1.9      0x1         0x0         00:00:00:00:00:00     *        eth0\n")
    assert arp.parse_proc_arp(text) == [("192.168.1.1", "58:1d:d8:3e:10:01", "eth0")]
    src = bytes.fromhex("aabbccddeeff")
    req = arp.build_request(src, "192.168.1.5", "192.168.1.9")
    assert len(req) == 42 and req[:6] == b"\xff" * 6 and req[12:14] == b"\x08\x06"
    reply = (src + bytes.fromhex("112233445566") + b"\x08\x06" +
             struct.pack("!HHBBH6s4s6s4s", 1, 0x0800, 6, 4, 2, bytes.fromhex("112233445566"),
                         socket.inet_aton("192.168.1.9"), src, socket.inet_aton("192.168.1.5")))
    assert arp.parse_reply(reply) == ("192.168.1.9", "11:22:33:44:55:66")
    assert arp.parse_reply(req) is None  # a request is not a reply


def test_home_network_guard():
    import ipaddress

    eth = Interface("eth0", "192.168.1.5", ipaddress.ip_network("192.168.1.0/24"), "aa:bb:cc:dd:ee:ff")
    iface, why = find_home_interface(None, interfaces=[eth])
    assert iface is None and "SPECTRA_SUBNET" in why
    iface, _ = find_home_interface("192.168.1.0/24", interfaces=[eth])
    assert iface is eth
    iface, why = find_home_interface("10.0.0.0/24", interfaces=[eth])
    assert iface is None and "not on your home network" in why
    targets = sweep_targets(eth, "192.168.1.0/24")
    assert len(targets) == 253 and "192.168.1.5" not in targets
    try:
        sweep_targets(eth, "10.0.0.0/16")
        raise AssertionError("a /16 must be refused")
    except ValueError:
        pass


def test_ssdp_and_mdns_summaries():
    msg = ssdp.parse(b"NOTIFY * HTTP/1.1\r\nHOST: 239.255.255.250:1900\r\nNT: urn:schemas-upnp-org:device:ZonePlayer:1\r\n"
                     b"SERVER: Linux UPnP/1.0 Sonos/80.1 (ZPS27)\r\nUSN: uuid:RINCON_1234::urn:x\r\n\r\n")
    s = ssdp.summarize(msg["headers"])
    assert msg["kind"] == "notify" and s["category"] == "speaker" and s["uuid"] == "RINCON_1234"
    assert s["product"] == "Sonos/80.1 (ZPS27)"
    assert ssdp.parse(b"GET / HTTP/1.1\r\n\r\n") is None
    m = mdns.summarize("_googlecast._tcp.local.", "Chromecast-abc._googlecast._tcp.local.", "abc.local.",
                       {"fn": "Living Room TV", "md": "Chromecast"})
    assert (m["friendly"], m["model"], m["category"], m["host"]) == ("Living Room TV", "Chromecast", "tv", "abc")
    m = mdns.summarize("_raop._tcp.local.", "A1B2C3D4E5F6@Kitchen._raop._tcp.local.", None, {})
    assert m["friendly"] == "Kitchen"


def test_oui_helpers():
    assert normalize_mac("AA-BB-CC-DD-EE-FF") == "aa:bb:cc:dd:ee:ff"
    assert normalize_mac("aabb.ccdd.eeff") == "aa:bb:cc:dd:ee:ff"
    assert normalize_mac("nope") is None
    assert is_private("da:7e:11:4c:61:02") and not is_private("f0:ee:7a:00:00:01")
    assert clean_org("Apple, Inc.") == "Apple" and clean_org("Sagemcom Broadband SAS") == "Sagemcom Broadband"
    t = OuiTable()
    t.prefixes.update({"f0ee7a": "Apple", "70b3d5123": "Tiny Co"})
    assert t.lookup("F0-EE-7A-01-02-03") == "Apple"
    assert t.lookup("70:b3:d5:12:3f:ff") == "Tiny Co"  # MA-S: the longest prefix wins
    assert t.lookup("da:7e:11:4c:61:02") is None  # a private address has no vendor


def test_hub_merges_wifi(hub, clock):
    mac = "f0:ee:7a:00:00:01"
    hub.wifi_seen(Observation("mdns", ip="192.168.1.61", name="iPhone", name_key="mdns_fn", category="phone"))
    assert not hub.devices  # mDNS knows only the IP; it waits for ARP to name the MAC
    dev = hub.wifi_seen(Observation("arp", mac=mac, ip="192.168.1.61"))
    assert dev.vendor == "Apple" and dev.names["mdns_fn"] == "iPhone" and dev.category == "phone"
    hub.wifi_seen(Observation("dhcp", mac=mac, ip="192.168.1.61", name="Skai-iPhone"))
    assert dev.display_name() == "iPhone"  # an mDNS friendly name beats a DHCP hostname
    hub.wifi_seen(Observation("netpulse", mac=mac, name="Phone (NetPulse)", room_hint="Kitchen", presence=False))
    assert dev.display_name() == "Phone (NetPulse)"
    hub.update_device(dev.id, {"name": "My phone"})
    assert dev.display_name() == "My phone"
    # The router hands the IP to another device: the first one loses it.
    other = hub.wifi_seen(Observation("arp", mac="d4:8a:fc:00:00:02", ip="192.168.1.61"))
    assert other.ip == "192.168.1.61" and dev.ip is None
    # Offline after the timeout, with an event.
    clock.advance(hub.settings.wifi_offline_s + 1)
    hub.tick_presence()
    assert not dev.online
    assert any(m["t"] == "event" and m["event"]["type"] == "offline" for m in hub.published)


def test_room_hint_and_alert(hub, clock):
    hub.learning_until = clock() + 100
    quiet = hub.wifi_seen(Observation("arp", mac="d4:8a:fc:00:00:03", ip="192.168.1.70"))
    hub.wifi_seen(Observation("mdns", mac=quiet.mac, ip="192.168.1.70", name="Kitchen Plug", name_key="mdns_fn"))
    clock.advance(5)
    hub.flush_live()
    assert not [m for m in hub.published if m["t"] == "device-new"]  # learning period: no alert
    hub.tick_locate()
    assert hub.room_names[quiet.position.room] == "Kitchen" and quiet.position.method == "hint"
    clock.advance(200)
    hub.wifi_seen(Observation("dhcp", mac="ae:41:9c:07:77:15", ip="192.168.1.77", name="Galaxy-S24"))
    clock.advance(5)
    hub.flush_live()
    alerts = [m for m in hub.published if m["t"] == "device-new"]
    assert len(alerts) == 1 and alerts[0]["device"]["name"] == "Galaxy-S24"
    assert alerts[0]["device"]["identity"] == "private"


def test_subnet_filter(hub):
    hub.settings.subnet = "192.168.1.0/24"
    dev = hub.wifi_seen(Observation("arp", mac="d4:8a:fc:00:00:04", ip="10.9.9.9"))
    assert dev.ip is None  # an address outside your network is never recorded
    assert hub.wifi_seen(Observation("arp", mac="01:00:5e:00:00:fb", ip="192.168.1.9")) is None  # multicast


def test_gateway_change_pauses_discovery(hub):
    hub.check_gateway("192.168.1.1", "58:1d:d8:3e:10:01")
    assert hub.home_ok and hub.db.get_meta("gateway_mac") == "58:1d:d8:3e:10:01"
    hub.check_gateway("192.168.1.1", "00:11:22:33:44:55")
    assert not hub.home_ok and hub.status["network"]["state"] == "paused"
    hub.check_gateway("192.168.1.1", "58:1d:d8:3e:10:01")
    assert hub.home_ok
