/**
 * Walk-mode physics against the collision mesh (three-mesh-bvh).
 *
 * The body is a capsule that starts `stepHeight` above the feet, so steps and
 * stair treads lower than that never block it sideways. Height is handled by a
 * separate ground probe: the feet glide to the surface found below (eye-height
 * locking), and the body falls under gravity when there is nothing within a
 * step's reach (walking off the stair opening, for example).
 */
import * as THREE from "three";
import { MeshBVH } from "three-mesh-bvh";

export interface WalkConfig {
  eyeHeight: number;
  radius: number;
  stepHeight: number;
  walkSpeed: number;
  runSpeed: number;
  accel: number; // 1/s, how quickly velocity reaches the input
  gravity: number;
  heightLock: number; // 1/s, how quickly the feet settle onto the ground
}

export const DEFAULT_WALK: WalkConfig = {
  eyeHeight: 1.6,
  radius: 0.25,
  stepHeight: 0.4,
  walkSpeed: 1.6,
  runSpeed: 3.4,
  accel: 9,
  gravity: 9.81,
  heightLock: 16,
};

const _box = new THREE.Box3();
const _seg = new THREE.Line3();
const _tri = new THREE.Vector3();
const _cap = new THREE.Vector3();
const _dir = new THREE.Vector3();
const _ray = new THREE.Ray();
const DOWN = new THREE.Vector3(0, -1, 0);

export class Collider {
  readonly bvh: MeshBVH;

  /** `geometry` must already be in world coordinates. */
  constructor(readonly geometry: THREE.BufferGeometry) {
    this.bvh = new MeshBVH(geometry);
  }

  /** Height of the first surface straight below (x, fromY, z), or null within maxDist. */
  groundBelow(x: number, fromY: number, z: number, maxDist: number): number | null {
    _ray.origin.set(x, fromY, z);
    _ray.direction.copy(DOWN);
    const hit = this.bvh.raycastFirst(_ray, THREE.DoubleSide, 0, maxDist);
    return hit ? hit.point.y : null;
  }

  raycast(origin: THREE.Vector3, dir: THREE.Vector3, far: number): THREE.Intersection | null {
    _ray.origin.copy(origin);
    _ray.direction.copy(dir).normalize();
    return this.bvh.raycastFirst(_ray, THREE.DoubleSide, 0, far) ?? null;
  }

  /** Push a capsule out of every triangle it touches; returns the horizontal correction. */
  resolveCapsule(start: THREE.Vector3, end: THREE.Vector3, radius: number, out: THREE.Vector3): THREE.Vector3 {
    _seg.start.copy(start);
    _seg.end.copy(end);
    _box.makeEmpty();
    _box.expandByPoint(_seg.start);
    _box.expandByPoint(_seg.end);
    _box.min.addScalar(-radius);
    _box.max.addScalar(radius);
    this.bvh.shapecast({
      intersectsBounds: (box) => box.intersectsBox(_box),
      intersectsTriangle: (tri) => {
        const d = tri.closestPointToSegment(_seg, _tri, _cap);
        if (d < radius) {
          const depth = radius - d;
          _dir.subVectors(_cap, _tri);
          _dir.y = 0; // vertical contact (floors/ceilings) is the ground probe's job
          const len = _dir.length();
          if (len > 1e-6) {
            _dir.multiplyScalar(depth / len);
            _seg.start.add(_dir);
            _seg.end.add(_dir);
          }
        }
        return false;
      },
    });
    out.subVectors(_seg.start, start);
    out.y = 0;
    return out;
  }

  /** True if a standing body fits at these feet coordinates. */
  fits(feet: THREE.Vector3, cfg: WalkConfig = DEFAULT_WALK): boolean {
    const start = new THREE.Vector3(feet.x, feet.y + cfg.stepHeight + cfg.radius, feet.z);
    const end = new THREE.Vector3(feet.x, feet.y + cfg.eyeHeight - cfg.radius * 0.5, feet.z);
    return this.resolveCapsule(start, end, cfg.radius * 0.9, new THREE.Vector3()).lengthSq() < 1e-8;
  }
}

export class WalkBody {
  readonly feet = new THREE.Vector3();
  readonly velocity = new THREE.Vector3();
  grounded = false;
  private readonly start = new THREE.Vector3();
  private readonly end = new THREE.Vector3();
  private readonly push = new THREE.Vector3();

  constructor(readonly collider: Collider, readonly cfg: WalkConfig = DEFAULT_WALK) {}

  place(x: number, y: number, z: number) {
    this.feet.set(x, y, z);
    this.velocity.set(0, 0, 0);
    this.grounded = false;
  }

  /** Advance by dt seconds toward a desired horizontal velocity (wishX, wishZ in m/s). */
  step(dt: number, wishX: number, wishZ: number) {
    const cfg = this.cfg;
    const k = 1 - Math.exp(-cfg.accel * dt);
    this.velocity.x += (wishX - this.velocity.x) * k;
    this.velocity.z += (wishZ - this.velocity.z) * k;

    // Horizontal motion in sub-steps no longer than ~40% of the radius (no tunnelling through thin walls).
    const dist = Math.hypot(this.velocity.x, this.velocity.z) * dt;
    const n = Math.max(1, Math.ceil(dist / (cfg.radius * 0.4)));
    for (let i = 0; i < n; i++) {
      this.feet.x += (this.velocity.x * dt) / n;
      this.feet.z += (this.velocity.z * dt) / n;
      for (let iter = 0; iter < 2; iter++) {
        this.start.set(this.feet.x, this.feet.y + cfg.stepHeight + cfg.radius, this.feet.z);
        this.end.set(this.feet.x, this.feet.y + cfg.eyeHeight - cfg.radius * 0.5, this.feet.z);
        this.collider.resolveCapsule(this.start, this.end, cfg.radius, this.push);
        if (this.push.lengthSq() < 1e-10) break;
        this.feet.add(this.push);
      }
    }

    // Vertical: glide onto ground within a step, otherwise fall.
    const probeTop = this.feet.y + cfg.stepHeight;
    const ground = this.collider.groundBelow(this.feet.x, probeTop, this.feet.z, cfg.stepHeight + 6);
    const reachable = ground !== null && ground >= this.feet.y - cfg.stepHeight - 0.02;
    if (reachable && this.velocity.y <= 0.01) {
      this.feet.y += (ground! - this.feet.y) * (1 - Math.exp(-cfg.heightLock * dt));
      if (Math.abs(ground! - this.feet.y) < 1e-3) this.feet.y = ground!;
      this.velocity.y = 0;
      this.grounded = true;
    } else {
      this.velocity.y -= cfg.gravity * dt;
      this.feet.y += this.velocity.y * dt;
      if (ground !== null && this.feet.y <= ground) {
        this.feet.y = ground;
        this.velocity.y = 0;
        this.grounded = true;
      } else {
        this.grounded = false;
      }
    }
  }
}
