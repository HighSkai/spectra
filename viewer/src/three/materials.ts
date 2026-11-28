/**
 * Shaders for the "blueprint come to life" mesh mode.
 *
 * Every material shares the same uniform objects, so the transition driver
 * updates the scan line and the dollhouse clip height once per frame:
 *   uScanY: world height of the scan line. Mesh is drawn above it, splat below.
 *           Parked at -1e4 in pure mesh mode and +1e4 in pure realistic mode.
 *   uClipY: dollhouse cutaway. Everything above it is hidden (ceiling, upper floors).
 */
import * as THREE from "three";

export const COLORS = {
  bg: "#0A0D12",
  cyan: "#38E8FF",
  violet: "#A98BFF",
};

export const shared = {
  uScanY: { value: -1e4 },
  uClipY: { value: 1e4 },
  uTime: { value: 0 },
  uFar: { value: 30 },
  uAccent: { value: new THREE.Color(COLORS.cyan) },
  uBg: { value: new THREE.Color(COLORS.bg) },
};

const worldVertex = /* glsl */ `
  varying vec3 vWorld;
  varying vec3 vNormalW;
  void main() {
    vec4 w = modelMatrix * vec4(position, 1.0);
    vWorld = w.xyz;
    #ifdef USE_NORMAL_ATTR
      vNormalW = normalize(mat3(modelMatrix) * normal);
    #else
      vNormalW = vec3(0.0, 1.0, 0.0);
    #endif
    gl_Position = projectionMatrix * viewMatrix * w;
  }
`;

const common = /* glsl */ `
  uniform float uScanY;
  uniform float uClipY;
  uniform float uTime;
  uniform float uFar;
  uniform vec3 uAccent;
  uniform vec3 uBg;
  varying vec3 vWorld;
  varying vec3 vNormalW;
  float scanBand(float width) { return exp(-abs(vWorld.y - uScanY) * width); }
`;

/** Dark surface that occludes what's behind it, with a faint lift so the shapes read. */
export function createFillMaterial(): THREE.ShaderMaterial {
  return new THREE.ShaderMaterial({
    defines: { USE_NORMAL_ATTR: "" },
    uniforms: { ...shared, uTint: { value: new THREE.Color("#9fb4c8") } },
    vertexShader: worldVertex,
    fragmentShader: /* glsl */ `
      ${common}
      uniform vec3 uTint;
      void main() {
        if (vWorld.y > uClipY || vWorld.y < uScanY) discard;
        vec3 V = normalize(cameraPosition - vWorld);
        vec3 N = normalize(vNormalW);
        float facing = abs(dot(V, N));
        float fres = pow(1.0 - facing, 2.0);
        float dist = length(cameraPosition - vWorld);
        float fade = 1.0 - smoothstep(uFar * 0.3, uFar * 1.1, dist);
        float horizontal = abs(N.y);
        vec3 col = uBg + uTint * (0.030 + 0.045 * fres + 0.018 * horizontal) * fade;
        col += uAccent * scanBand(38.0) * 1.8;                     // scan line glow on surfaces
        col += uAccent * exp(-abs(vWorld.y - uClipY) * 50.0) * 0.6; // cut edge of the dollhouse
        gl_FragColor = vec4(col, 1.0);
        #include <colorspace_fragment>
      }
    `,
    polygonOffset: true,
    polygonOffsetFactor: 1,
    polygonOffsetUnits: 1,
    side: THREE.DoubleSide,
  });
}

/** Thin glowing feature edges that fade with distance. */
export function createEdgeMaterial(): THREE.ShaderMaterial {
  return new THREE.ShaderMaterial({
    uniforms: { ...shared, uIntensity: { value: 1.0 }, uEdgeColor: { value: new THREE.Color("#cfe9f5") } },
    vertexShader: worldVertex,
    fragmentShader: /* glsl */ `
      ${common}
      uniform float uIntensity;
      uniform vec3 uEdgeColor;
      void main() {
        if (vWorld.y > uClipY + 0.002 || vWorld.y < uScanY) discard;
        float dist = length(cameraPosition - vWorld);
        float fade = 1.0 - smoothstep(uFar * 0.12, uFar, dist);
        vec3 base = mix(uEdgeColor, uAccent, 0.35);
        vec3 col = base * (0.25 + 1.05 * fade) * fade * uIntensity;
        col += uAccent * scanBand(22.0) * 3.0;
        gl_FragColor = vec4(col, 1.0);
        #include <colorspace_fragment>
      }
    `,
    transparent: true,
    depthWrite: false,
    blending: THREE.AdditiveBlending,
  });
}

/** Blueprint grid on each floor, with a slow wave of light rolling outward from the centre. */
export function createGridMaterial(min: THREE.Vector2, max: THREE.Vector2): THREE.ShaderMaterial {
  return new THREE.ShaderMaterial({
    uniforms: { ...shared, uMin: { value: min }, uMax: { value: max }, uOpacity: { value: 1 } },
    vertexShader: worldVertex,
    fragmentShader: /* glsl */ `
      ${common}
      uniform vec2 uMin;
      uniform vec2 uMax;
      uniform float uOpacity;
      float gridLine(vec2 p, float spacing) {
        vec2 q = p / spacing;
        vec2 g = abs(fract(q - 0.5) - 0.5) / fwidth(q);
        return 1.0 - min(min(g.x, g.y), 1.0);
      }
      void main() {
        if (vWorld.y < uScanY || vWorld.y > uClipY) discard;
        vec2 p = vWorld.xz;
        float minor = gridLine(p, 0.5) * 0.28;
        float major = gridLine(p, 2.0) * 0.75;
        vec2 c = (uMin + uMax) * 0.5;
        float r = length(p - c);
        float wave = 0.55 + 0.45 * smoothstep(0.65, 1.0, sin(r * 0.9 - uTime * 0.6));
        float dist = length(cameraPosition - vWorld);
        float fade = 1.0 - smoothstep(uFar * 0.25, uFar * 0.9, dist);
        vec2 inside = smoothstep(uMin - 0.4, uMin + 0.1, p) * (1.0 - smoothstep(uMax - 0.1, uMax + 0.4, p));
        float a = max(minor, major) * wave * fade * inside.x * inside.y * uOpacity;
        gl_FragColor = vec4(uAccent * a * 0.55, 1.0);
        #include <colorspace_fragment>
      }
    `,
    transparent: true,
    depthWrite: false,
    blending: THREE.AdditiveBlending,
  });
}

/** Faint glowing ring that marks the scan line where it crosses the house bounds. */
export function createScanPlaneMaterial(): THREE.ShaderMaterial {
  return new THREE.ShaderMaterial({
    uniforms: { ...shared, uStrength: { value: 0 } },
    vertexShader: worldVertex,
    fragmentShader: /* glsl */ `
      ${common}
      uniform float uStrength;
      void main() {
        gl_FragColor = vec4(uAccent * 0.03 * uStrength, 1.0);
        #include <colorspace_fragment>
      }
    `,
    transparent: true,
    depthWrite: false,
    blending: THREE.AdditiveBlending,
    side: THREE.DoubleSide,
  });
}
