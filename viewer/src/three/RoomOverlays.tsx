/** Room outlines on the active floor (orbit mode) and the polygon editor. Labels live in ui/RoomLabels. */
import { Line } from "@react-three/drei";
import type { ThreeEvent } from "@react-three/fiber";
import { useMemo, useState } from "react";
import * as THREE from "three";
import { newRoomId } from "../lib/rooms";
import { floorById, useStore } from "../state/store";
import type { Point2, Room } from "../types";

const CYAN = new THREE.Color("#38E8FF");
const HOT = CYAN.clone().multiplyScalar(3.2); // above the bloom threshold: glows on hover
const SNAP = 0.05;

function outline(poly: Point2[], y: number): [number, number, number][] {
  const pts = poly.map(([x, z]) => [x, y, z] as [number, number, number]);
  return pts.length ? [...pts, pts[0]] : pts;
}

/** Floor outline of a room; glows above the bloom threshold while its label or list row is hovered. */
function RoomShape({ room, y }: { room: Room; y: number }) {
  const hovered = useStore((s) => s.hoveredRoom === room.id);
  const current = useStore((s) => s.currentRoom?.id === room.id);
  const pts = useMemo(() => outline(room.polygon, y + 0.03), [room.polygon, y]);
  return (
    <Line points={pts} color={hovered ? HOT : CYAN} lineWidth={hovered ? 2.4 : 1.2}
          transparent opacity={hovered ? 1 : current ? 0.55 : 0.28} toneMapped={false} />
  );
}

function Drawing({ y }: { y: number }) {
  const points = useStore((s) => s.editor.points);
  const addPoint = useStore((s) => s.addPoint);
  const upsertRoom = useStore((s) => s.upsertRoom);
  const setEditor = useStore((s) => s.setEditor);
  const activeFloor = useStore((s) => s.activeFloor);
  const roomsCount = useStore((s) => s.manifest?.rooms.length ?? 0);
  const [cursor, setCursor] = useState<Point2 | null>(null);
  const bounds = useStore((s) => s.manifest?.bounds);

  const snap = (v: number) => Math.round(v / SNAP) * SNAP;
  const onMove = (e: ThreeEvent<PointerEvent>) => setCursor([snap(e.point.x), snap(e.point.z)]);
  const onClick = (e: ThreeEvent<MouseEvent>) => {
    if (e.delta > 4) return; // that was a camera drag
    e.stopPropagation();
    const p: Point2 = [snap(e.point.x), snap(e.point.z)];
    if (points.length >= 3 && Math.hypot(p[0] - points[0][0], p[1] - points[0][1]) < 0.35) {
      const room: Room = { id: newRoomId(), name: `Room ${roomsCount + 1}`, floor: activeFloor, polygon: points };
      upsertRoom(room);
      setEditor({ drawing: false, points: [], message: `Added "${room.name}" - rename it in the panel` });
      return;
    }
    addPoint(p);
  };

  const size = bounds ? Math.max(bounds.max[0] - bounds.min[0], bounds.max[2] - bounds.min[2]) + 6 : 60;
  const preview = cursor && points.length ? [...points, cursor] : points;
  return (
    <group>
      <mesh rotation-x={-Math.PI / 2} position={[0, y + 0.02, 0]} onPointerMove={onMove} onClick={onClick}
            onPointerLeave={() => setCursor(null)}>
        <planeGeometry args={[size * 2, size * 2]} />
        <meshBasicMaterial visible={false} />
      </mesh>
      {preview.length >= 2 && (
        <Line points={preview.map(([x, z]) => [x, y + 0.04, z] as [number, number, number])} color={HOT}
              lineWidth={2} dashed dashSize={0.15} gapSize={0.08} toneMapped={false} />
      )}
      {points.map(([x, z], i) => (
        <mesh key={i} position={[x, y + 0.04, z]}>
          <sphereGeometry args={[i === 0 ? 0.09 : 0.06, 12, 8]} />
          <meshBasicMaterial color={i === 0 ? HOT : CYAN} toneMapped={false} />
        </mesh>
      ))}
      {cursor && (
        <mesh position={[cursor[0], y + 0.04, cursor[1]]}>
          <ringGeometry args={[0.07, 0.1, 24]} />
          <meshBasicMaterial color={CYAN} toneMapped={false} side={THREE.DoubleSide} />
        </mesh>
      )}
    </group>
  );
}

export function RoomOverlays() {
  const manifest = useStore((s) => s.manifest);
  const activeFloor = useStore((s) => s.activeFloor);
  const navMode = useStore((s) => s.navMode);
  const drawing = useStore((s) => s.editor.drawing);
  const floor = floorById(manifest, activeFloor);
  if (!manifest || !floor) return null;
  const rooms = manifest.rooms.filter((r) => r.floor === floor.id);
  const orbit = navMode === "orbit";
  return (
    <group>
      {orbit && rooms.map((r) => <RoomShape key={r.id} room={r} y={floor.elevation} />)}
      {orbit && drawing && <Drawing y={floor.elevation} />}
    </group>
  );
}
