/** What the Phase 3 backend sends (backend/src/spectra_server/models.py). World frame: Y-up, metres. */

export type DeviceKind = "wifi" | "ble";
export type Identity = "identified" | "fingerprint" | "private";
export type Owner = "mine" | "guest" | "unknown";
export type PositionMethod = "trilateration" | "room" | "near" | "pin" | "linked" | "node" | "hint";

export interface DevicePosition {
  x: number;
  y: number;
  z: number;
  floor: number | null;
  room: string | null;
  roomName: string | null;
  accuracy: number;
  method: PositionMethod;
  outside: boolean;
}

export interface Device {
  id: string;
  kind: DeviceKind;
  name: string;
  customName: string | null;
  names: Record<string, string>;
  mac: string | null;
  ip: string | null;
  vendor: string | null;
  model: string | null;
  category: string;
  identity: Identity;
  owner: Owner;
  hidden: boolean;
  blocked: boolean;
  linkId: string | null;
  pin: { x: number; y: number; z: number; floor: number | null } | null;
  roomHint: string | null;
  notes: string;
  firstSeen: number;
  lastSeen: number;
  online: boolean;
  sources: string[];
  services: string[];
  fingerprint: { type: string; label: string; hint: string; stable: boolean } | null;
  macs: string[];
  netpulse: { status: string; at: number; title: string } | null;
  position: DevicePosition | null;
  rssi: number | null;
  nodes: Record<string, number>;
  activity: number;
}

export interface NodeInfo {
  id: string;
  name: string;
  position: { x: number; y: number; z: number; floor: number | null } | null;
  online: boolean;
  lastSeen: number;
  rssiOffset: number;
  exponent: number | null;
  calibration: { offset: number; exponent: number; rmse_db: number; samples: number; fitted: string; devices: number } | null;
  ip: string | null;
  firmware: string | null;
  uptime: number | null;
}

export interface SourceStatus {
  state: "ok" | "off" | "error" | "waiting" | "paused" | "sim";
  detail: string;
  at: number;
}

export interface LiveEvent {
  id: number;
  ts: number;
  device: string | null;
  type: string;
  detail: Record<string, unknown> & { name?: string; kind?: DeviceKind };
}

export interface Features {
  sinkhole: boolean;
  sinkholeConfigured: boolean;
  netpulse: boolean;
  sim: boolean;
}

export type ServerMessage =
  | { t: "hello"; now: number; scene: string; devices: Device[]; nodes: NodeInfo[];
      status: Record<string, SourceStatus>; learning: boolean; features: Features }
  | { t: "devices"; devices: Device[] }
  | { t: "device-new"; device: Device }
  | { t: "device-removed"; id: string }
  | { t: "nodes"; nodes: NodeInfo[] }
  | { t: "status"; status: Record<string, SourceStatus> }
  | { t: "event"; event: LiveEvent }
  | { t: "ping" };

/** [ts, x, y, z, floor, room, accuracy, method] */
export type TrackPoint = [number, number, number, number, number | null, string | null, number, string];

export interface Timeline {
  since: number;
  now: number;
  tracks: Record<string, TrackPoint[]>;
  events: LiveEvent[];
}

export interface History {
  id: string;
  since: number;
  now: number;
  signal: Record<string, [number, number, number, number][]>; // node -> [ts, rssi, min, max]
  activity: [number, number, number][]; // [ts, score, count]
  positions: (number | string | null)[][];
  events: LiveEvent[];
}
