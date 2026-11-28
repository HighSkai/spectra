/**
 * Per-frame values shared between the 3D loop and the HUD without React re-renders.
 * The render loop writes them; HUD widgets read them in their own animation frame.
 */
export const telemetry = {
  heading: 0, // degrees, 0 = north
  x: 0, // player feet (walk) or orbit target (orbit), world meters
  y: 0,
  z: 0,
  fps: 0,
  transition: 0, // 0 = mesh, 1 = realistic
};

/** The active camera and canvas size, so HTML overlays can project 3D points without React re-renders. */
export const view: { camera: import("three").Camera | null; width: number; height: number } = {
  camera: null,
  width: 1,
  height: 1,
};

/** Touch controls write here; walk mode reads it. */
export const touchInput = {
  moveX: 0, // -1..1 strafe
  moveY: 0, // -1..1 forward
  lookDX: 0, // accumulated pixels since last frame
  lookDY: 0,
};

/** Where each device marker is drawn this frame (animated), for the HTML labels. */
export const markerPositions = new Map<string, { x: number; y: number; z: number }>();
