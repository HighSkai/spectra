# Sinkhole: per-device blocking (protocol extension proposed by Spectra)

Sinkhole's backend contract (Sinkhole README, "Wiring a real DNS backend") has no way to block one device. Spectra's
**Block in Sinkhole** button needs one, so Spectra sends two new commands over the same WebSocket. A Sinkhole backend
that implements them (and the optional event below) works with Spectra without further changes.

## Commands, client to server, on `WS {base}/stream`

```jsonc
{ "op": "client-block",   "client": { "ip": "192.168.1.77", "mac": "ae:41:9c:07:77:15", "name": "Galaxy-S24", "id": "galaxy" } }
{ "op": "client-unblock", "client": { "ip": "192.168.1.77", "mac": "ae:41:9c:07:77:15", "name": "Galaxy-S24", "id": "galaxy" } }
```

| Field | Meaning |
| --- | --- |
| `ip` | The address the device's DNS queries come from. This is the one to act on, since a DNS server sees IPs. |
| `mac` | The device's MAC, so the block can follow the device to a new IP if the backend can see DHCP leases. May be `null`. |
| `name` | For the backend's own log or UI. |
| `id` | The Sinkhole `ClientInfo.id` that has this IP, when Spectra knows it. Otherwise `null`. |

Suggested behaviour: answer every query from that client with the current blocking mode (Null IP, NXDOMAIN, …),
exactly as for a blocklisted domain. Show those queries as `status: "blocked"` with `list: "client-block"`, so they
fall into the sinkhole in the dashboard. Keep blocking while blocking is paused globally; a paused sinkhole shouldn't
let a device you blocked back in.

## Event, server to client (optional)

```jsonc
{ "t": "client-blocks", "clients": [ { "ip": "192.168.1.77", "mac": "ae:41:9c:07:77:15", "id": "galaxy" } ] }
```

This is the full list of blocked clients. Send it after each change and once when a stream connects. Spectra uses it
to keep its "blocked" badges true, including blocks made from the Sinkhole dashboard itself. Without this event,
Spectra shows what it last asked for.

## What else Spectra reads from Sinkhole

* `GET {base}/snapshot?profile=home`, for `clients` (`id`, `name`, `ip`, `kind`): device names and types.
* `{"t": "query", "q": {...}}` events: the number of DNS queries per client and minute. This is the device's
  "traffic" in Spectra, and it sets how fast its marker pulses. No domains are stored.
