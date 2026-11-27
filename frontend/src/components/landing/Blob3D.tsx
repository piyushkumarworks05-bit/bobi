"use client";

/**
 * Hero shape: a frosted chrome blob that slowly morphs. Lazy chunk (three + R3F + drei), loaded by
 * HeroScene only on capable desktops. Monochrome by design: colour is reserved for data.
 */
import { useEffect, useMemo, useRef, useState } from "react";
import { Canvas, useFrame } from "@react-three/fiber";
import { PerformanceMonitor } from "@react-three/drei";
import * as THREE from "three";

const noise = /* glsl */ `
// Simplex 3D noise, Ashima Arts / Stefan Gustavson (MIT).
vec4 permute(vec4 x){ return mod(((x*34.0)+1.0)*x, 289.0); }
vec4 taylorInvSqrt(vec4 r){ return 1.79284291400159 - 0.85373472095314 * r; }
float snoise(vec3 v){
  const vec2 C = vec2(1.0/6.0, 1.0/3.0);
  const vec4 D = vec4(0.0, 0.5, 1.0, 2.0);
  vec3 i  = floor(v + dot(v, C.yyy));
  vec3 x0 = v - i + dot(i, C.xxx);
  vec3 g = step(x0.yzx, x0.xyz);
  vec3 l = 1.0 - g;
  vec3 i1 = min(g.xyz, l.zxy);
  vec3 i2 = max(g.xyz, l.zxy);
  vec3 x1 = x0 - i1 + C.xxx;
  vec3 x2 = x0 - i2 + 2.0 * C.xxx;
  vec3 x3 = x0 - 1.0 + 3.0 * C.xxx;
  i = mod(i, 289.0);
  vec4 p = permute(permute(permute(
            i.z + vec4(0.0, i1.z, i2.z, 1.0))
          + i.y + vec4(0.0, i1.y, i2.y, 1.0))
          + i.x + vec4(0.0, i1.x, i2.x, 1.0));
  float n_ = 1.0/7.0;
  vec3 ns = n_ * D.wyz - D.xzx;
  vec4 j = p - 49.0 * floor(p * ns.z * ns.z);
  vec4 x_ = floor(j * ns.z);
  vec4 y_ = floor(j - 7.0 * x_);
  vec4 x = x_ * ns.x + ns.yyyy;
  vec4 y = y_ * ns.x + ns.yyyy;
  vec4 h = 1.0 - abs(x) - abs(y);
  vec4 b0 = vec4(x.xy, y.xy);
  vec4 b1 = vec4(x.zw, y.zw);
  vec4 s0 = floor(b0) * 2.0 + 1.0;
  vec4 s1 = floor(b1) * 2.0 + 1.0;
  vec4 sh = -step(h, vec4(0.0));
  vec4 a0 = b0.xzyw + s0.xzyw * sh.xxyy;
  vec4 a1 = b1.xzyw + s1.xzyw * sh.zzww;
  vec3 p0 = vec3(a0.xy, h.x);
  vec3 p1 = vec3(a0.zw, h.y);
  vec3 p2 = vec3(a1.xy, h.z);
  vec3 p3 = vec3(a1.zw, h.w);
  vec4 norm = taylorInvSqrt(vec4(dot(p0,p0), dot(p1,p1), dot(p2,p2), dot(p3,p3)));
  p0 *= norm.x; p1 *= norm.y; p2 *= norm.z; p3 *= norm.w;
  vec4 m = max(0.6 - vec4(dot(x0,x0), dot(x1,x1), dot(x2,x2), dot(x3,x3)), 0.0);
  m = m * m;
  return 42.0 * dot(m*m, vec4(dot(p0,x0), dot(p1,x1), dot(p2,x2), dot(p3,x3)));
}
`;

const vertexShader = /* glsl */ `
uniform float uTime;
varying vec3 vNormal;
varying vec3 vView;
${noise}

vec3 displace(vec3 p) {
  float n = snoise(p * 0.75 + vec3(0.0, uTime * 0.12, uTime * 0.07));
  float n2 = snoise(p * 1.6 - vec3(uTime * 0.05));
  return p + normalize(p) * (n * 0.17 + n2 * 0.025);
}

void main() {
  vec3 p = displace(position);
  // Rebuild the normal from two nearby points on the displaced surface.
  vec3 t = normalize(cross(normal, abs(normal.y) < 0.99 ? vec3(0.0, 1.0, 0.0) : vec3(1.0, 0.0, 0.0)));
  vec3 b = normalize(cross(normal, t));
  float e = 0.01;
  vec3 pt = displace(normalize(position + t * e) * length(position));
  vec3 pb = displace(normalize(position + b * e) * length(position));
  vec3 n = normalize(cross(pt - p, pb - p));
  if (dot(n, normal) < 0.0) n = -n;

  vec4 mv = modelViewMatrix * vec4(p, 1.0);
  vNormal = normalize(normalMatrix * n);
  vView = normalize(-mv.xyz);
  gl_Position = projectionMatrix * mv;
}
`;

const fragmentShader = /* glsl */ `
uniform float uDark;
varying vec3 vNormal;
varying vec3 vView;

// A monochrome photo studio: bright sky, a dark horizon band, soft floor, two softboxes.
vec3 studio(vec3 r) {
  float y = r.y;
  float sky = smoothstep(-0.05, 0.75, y);
  float horizon = 1.0 - smoothstep(0.0, 0.16, abs(y + 0.02));
  float floorL = smoothstep(-1.0, -0.2, y) * 0.35;
  float box1 = smoothstep(0.88, 0.99, dot(r, normalize(vec3(-0.55, 0.62, 0.55))));
  float box2 = smoothstep(0.93, 0.995, dot(r, normalize(vec3(0.7, 0.15, 0.7))));
  float l = mix(floorL, 0.92, sky) - horizon * 0.55 + box1 * 0.9 + box2 * 0.45;
  return vec3(clamp(l, 0.0, 1.2));
}

void main() {
  vec3 n = normalize(vNormal);
  vec3 v = normalize(vView);
  vec3 r = reflect(-v, n);
  vec3 col = studio(r);
  float fres = pow(1.0 - max(dot(n, v), 0.0), 2.5);
  // Frost: lift the shadows and soften towards a cool grey.
  col = mix(col, vec3(0.78, 0.79, 0.81), 0.22);
  col += fres * 0.35;
  // Dark theme: lower the key so the shape sits inside the canvas instead of glowing.
  // (Linear space: the sRGB encode below lifts these, so the factors are small.)
  col = mix(col, col * vec3(0.16, 0.165, 0.18) + fres * 0.1, uDark);
  gl_FragColor = vec4(col, 1.0);
  #include <colorspace_fragment>
}
`;

function useDarkTheme() {
  const [dark, setDark] = useState(() => document.documentElement.dataset.theme === "dark");
  useEffect(() => {
    const mo = new MutationObserver(() => setDark(document.documentElement.dataset.theme === "dark"));
    mo.observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme"] });
    return () => mo.disconnect();
  }, []);
  return dark;
}

function Blob({ dark }: { dark: boolean }) {
  const mesh = useRef<THREE.Mesh>(null);
  const uniforms = useMemo(() => ({ uTime: { value: 0 }, uDark: { value: dark ? 1 : 0 } }), []); // eslint-disable-line react-hooks/exhaustive-deps

  useFrame((_, delta) => {
    uniforms.uTime.value += Math.min(delta, 0.05);
    const target = dark ? 1 : 0;
    uniforms.uDark.value += (target - uniforms.uDark.value) * 0.08;
    if (mesh.current) {
      mesh.current.rotation.y += Math.min(delta, 0.05) * 0.06;
      mesh.current.rotation.x = Math.sin(uniforms.uTime.value * 0.15) * 0.12;
    }
  });

  return (
    <mesh ref={mesh} scale={1.12}>
      <icosahedronGeometry args={[1, 64]} />
      <shaderMaterial vertexShader={vertexShader} fragmentShader={fragmentShader} uniforms={uniforms} />
    </mesh>
  );
}

export default function Blob3D({ active, onReady }: { active: boolean; onReady: () => void }) {
  const dark = useDarkTheme();
  const [dpr, setDpr] = useState(1.5);
  return (
    <Canvas
      frameloop={active ? "always" : "never"}
      dpr={dpr}
      gl={{ antialias: true, alpha: true, powerPreference: "high-performance" }}
      camera={{ position: [0, 0, 5], fov: 35 }}
      onCreated={() => requestAnimationFrame(() => onReady())}
      style={{ width: "100%", height: "100%" }}
    >
      <PerformanceMonitor onDecline={() => setDpr(1)} onIncline={() => setDpr(1.5)} />
      <Blob dark={dark} />
    </Canvas>
  );
}
