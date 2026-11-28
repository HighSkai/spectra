/**
 * Device marker shaders.
 *  orb     camera-facing quad: an HDR core (so the bloom pass makes it glow), ripples that travel
 *          outward at the device's pulse rate and reach further with stronger signal, and a
 *          one-off shockwave when the device is new.
 *  footprint  a soft ring on the floor showing how sure the position is (radius = accuracy).
 *  occluder   the house drawn into the depth buffer only, so walls hide markers in realistic mode.
 */
import * as THREE from "three";
import { shared } from "./materials";

export interface OrbUniforms {
  [key: string]: THREE.IUniform;
  uColor: { value: THREE.Color };
  uTime: { value: number };
  uPulse: { value: number };
  uStrength: { value: number };
  uAlpha: { value: number };
  uHot: { value: number };
  uBirth: { value: number };
  uSize: { value: number };
}

const ORB_VERT = /* glsl */ `
  uniform float uSize;
  varying vec2 vUv;
  void main() {
    vUv = position.xy * 2.0;
    vec4 mv = modelViewMatrix * vec4(0.0, 0.0, 0.0, 1.0);
    mv.xy += position.xy * 2.0 * uSize;
    gl_Position = projectionMatrix * mv;
  }
`;

const ORB_FRAG = /* glsl */ `
  uniform vec3 uColor;
  uniform float uTime, uPulse, uStrength, uAlpha, uHot, uBirth;
  varying vec2 vUv;
  void main() {
    float r = length(vUv);
    if (r > 1.0) discard;
    const float core = 0.16;
    float orb = smoothstep(core, core * 0.6, r);
    float halo = exp(-r * r / (core * core * 3.0)) * 0.55;
    float reach = mix(0.42, 0.96, uStrength);
    float rings = 0.0;
    if (uPulse > 0.0) {
      for (int i = 0; i < 3; i++) {
        float ph = fract(uTime * uPulse * 0.5 + float(i) / 3.0);
        float rr = mix(core, reach, ph);
        float w = 0.018 + 0.03 * ph;
        rings += smoothstep(w, 0.0, abs(r - rr)) * (1.0 - ph) * (1.0 - ph) * 0.75;
      }
    }
    float edge = smoothstep(0.012, 0.0, abs(r - reach)) * 0.22 * (0.4 + uStrength);
    float birth = 0.0;
    if (uBirth >= 0.0 && uBirth < 1.0) {
      birth = smoothstep(0.06, 0.0, abs(r - uBirth * 0.98)) * (1.0 - uBirth) * 1.6;
    }
    float a = (orb + halo + rings + edge + birth) * uAlpha;
    vec3 col = uColor * ((orb * 2.4 + 0.75) * (1.0 + uHot * 1.6));
    gl_FragColor = vec4(col * a, a);
  }
`;

export function createOrbMaterial(color: THREE.ColorRepresentation, xray = false): THREE.ShaderMaterial {
  const uniforms: OrbUniforms = {
    uColor: { value: new THREE.Color(color) },
    uTime: { value: 0 },
    uPulse: { value: 0.5 },
    uStrength: { value: 0.5 },
    uAlpha: { value: 1 },
    uHot: { value: 0 },
    uBirth: { value: -1 },
    uSize: { value: 0.9 },
  };
  return new THREE.ShaderMaterial({
    uniforms,
    vertexShader: ORB_VERT,
    fragmentShader: ORB_FRAG,
    transparent: true,
    depthWrite: false,
    depthTest: !xray,
    blending: THREE.CustomBlending,
    blendSrc: THREE.OneFactor,
    blendDst: THREE.OneMinusSrcAlphaFactor,
    toneMapped: false,
  });
}

const FOOT_FRAG = /* glsl */ `
  uniform vec3 uColor;
  uniform float uAlpha;
  varying vec2 vUv;
  void main() {
    float r = length(vUv);
    if (r > 1.0) discard;
    float ring = smoothstep(0.035, 0.0, abs(r - 0.97));
    float fill = 0.12 * (1.0 - r * r);
    float a = (ring * 0.55 + fill) * uAlpha;
    gl_FragColor = vec4(uColor * a, a);
  }
`;

export function createFootprintMaterial(color: THREE.ColorRepresentation): THREE.ShaderMaterial {
  return new THREE.ShaderMaterial({
    uniforms: { uColor: { value: new THREE.Color(color) }, uAlpha: { value: 0.6 } },
    vertexShader: /* glsl */ `varying vec2 vUv; void main() { vUv = uv * 2.0 - 1.0;
      gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0); }`,
    fragmentShader: FOOT_FRAG,
    transparent: true,
    depthWrite: false,
    blending: THREE.CustomBlending,
    blendSrc: THREE.OneFactor,
    blendDst: THREE.OneMinusSrcAlphaFactor,
    toneMapped: false,
  });
}

/** Depth only, clipped like the dollhouse, drawn after the splats and before the markers. */
export function createOccluderMaterial(): THREE.ShaderMaterial {
  return new THREE.ShaderMaterial({
    uniforms: { uClipY: shared.uClipY },
    vertexShader: /* glsl */ `varying float vY; void main() { vec4 w = modelMatrix * vec4(position, 1.0); vY = w.y;
      gl_Position = projectionMatrix * viewMatrix * w; }`,
    fragmentShader: /* glsl */ `uniform float uClipY; varying float vY; void main() {
      if (vY > uClipY) discard; gl_FragColor = vec4(0.0); }`,
    colorWrite: false,
    depthWrite: true,
    transparent: true,
    side: THREE.DoubleSide,
    polygonOffset: true,
    polygonOffsetFactor: 1,
    polygonOffsetUnits: 1,
  });
}
