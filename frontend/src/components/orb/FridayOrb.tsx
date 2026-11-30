// Friday's orb: a rotating particle shell around a soft glowing core. Colour follows the
// assistant state; size pulses with live audio (her voice while speaking, the mic while listening).
import { Canvas, useFrame } from "@react-three/fiber";
import { useMemo, useRef } from "react";
import { AdditiveBlending, BufferAttribute, BufferGeometry, CanvasTexture, Color, type Group,
  type PointsMaterial, type SpriteMaterial } from "three";
import { audioLevels } from "../../store/useFriday";
import type { AssistantState } from "../../ws/protocol";

export const STATE_COLORS: Record<AssistantState, string> = {
  idle: "#a78bfa",
  listening: "#34d399",
  thinking: "#fbbf24",
  speaking: "#f472b6",
};

function liveLevel(state: AssistantState): number {
  const now = performance.now();
  if (state === "speaking" && now - audioLevels.ttsAt < 250) return audioLevels.tts;
  if (state === "listening" && now - audioLevels.micAt < 250) return audioLevels.mic;
  return 0;
}

function shell(count: number): BufferGeometry {
  // Fibonacci sphere: evenly spread points.
  const pos = new Float32Array(count * 3);
  const golden = Math.PI * (3 - Math.sqrt(5));
  for (let i = 0; i < count; i++) {
    const y = 1 - (i / (count - 1)) * 2;
    const r = Math.sqrt(1 - y * y);
    pos.set([Math.cos(golden * i) * r, y, Math.sin(golden * i) * r], i * 3);
  }
  const g = new BufferGeometry();
  g.setAttribute("position", new BufferAttribute(pos, 3));
  return g;
}

function glowTexture(): CanvasTexture {
  const c = document.createElement("canvas");
  c.width = c.height = 128;
  const ctx = c.getContext("2d")!;
  const g = ctx.createRadialGradient(64, 64, 0, 64, 64, 64);
  g.addColorStop(0, "rgba(255,255,255,1)");
  g.addColorStop(0.35, "rgba(255,255,255,0.35)");
  g.addColorStop(1, "rgba(255,255,255,0)");
  ctx.fillStyle = g;
  ctx.fillRect(0, 0, 128, 128);
  return new CanvasTexture(c);
}

function ring(count: number): BufferGeometry {
  // A flat circle facing the camera: the "ear" that ripples while she listens and talks.
  const pos = new Float32Array(count * 3);
  for (let i = 0; i < count; i++) {
    const a = (i / count) * Math.PI * 2;
    pos.set([Math.cos(a), Math.sin(a), 0], i * 3);
  }
  const g = new BufferGeometry();
  g.setAttribute("position", new BufferAttribute(pos, 3));
  return g;
}

function Halo({ state, level }: { state: AssistantState; level: { current: number } }) {
  const r0 = useRef<Group>(null);
  const r1 = useRef<Group>(null);
  const m0 = useRef<PointsMaterial>(null);
  const m1 = useRef<PointsMaterial>(null);
  const geo = useMemo(() => ring(160), []);
  const target = useMemo(() => new Color(), []);

  useFrame(({ clock }) => {
    const t = clock.getElapsedTime();
    const live = state === "listening" || state === "speaking";
    target.set(STATE_COLORS[state]);
    [[r0, m0], [r1, m1]].forEach(([r, m], i) => {
      const g = (r as typeof r0).current;
      const mat = (m as typeof m0).current;
      if (!g || !mat) return;
      // Listening / speaking: rings ripple outward with the voice. Thinking: they tilt and orbit.
      const phase = (t * (state === "thinking" ? 0.9 : 0.6) + i * 0.5) % 1;
      g.scale.setScalar(live ? 1.12 + phase * 0.45 + level.current * 0.5 : 1.2 + i * 0.08);
      g.rotation.z = t * (state === "thinking" ? 1.4 : 0.2) * (i ? -1 : 1);
      g.rotation.x = state === "thinking" ? Math.sin(t * 1.3 + i) * 0.9 : 0;
      mat.color.lerp(target, 0.1);
      mat.opacity = live ? (1 - phase) * (0.35 + level.current * 0.9)
        : state === "thinking" ? 0.45 : 0.12;
    });
  });

  return (
    <>
      {[[r0, m0], [r1, m1]].map(([r, m], i) => (
        <group key={i} ref={r as typeof r0}>
          <points geometry={geo}>
            <pointsMaterial ref={m as typeof m0} size={0.03} color={STATE_COLORS.idle} transparent
              opacity={0.2} blending={AdditiveBlending} depthWrite={false} />
          </points>
        </group>
      ))}
    </>
  );
}

function Core({ state }: { state: AssistantState }) {
  const group = useRef<Group>(null);
  const pts = useRef<PointsMaterial>(null);
  const glow = useRef<SpriteMaterial>(null);
  const smooth = useRef(0);
  const geo = useMemo(() => shell(900), []);
  const tex = useMemo(() => glowTexture(), []);
  const target = useMemo(() => new Color(), []);

  useFrame(({ clock }, dt) => {
    const t = clock.getElapsedTime();
    const lvl = Math.min(1, liveLevel(state) * 6);
    smooth.current += (lvl - smooth.current) * (lvl > smooth.current ? 0.5 : 0.1);
    const busy = state !== "idle";
    if (group.current) {
      group.current.rotation.y += dt * (busy ? 0.6 : 0.15);
      group.current.rotation.x = Math.sin(t * 0.3) * 0.25;
      const breathe = Math.sin(t * (busy ? 2.4 : 0.9)) * (busy ? 0.035 : 0.02);
      group.current.scale.setScalar(1 + breathe + smooth.current * 0.25);
    }
    target.set(STATE_COLORS[state]);
    pts.current?.color.lerp(target, 0.08);
    glow.current?.color.lerp(target, 0.08);
    if (glow.current) glow.current.opacity = 0.55 + smooth.current * 0.4 + (busy ? 0.1 : 0);
  });

  return (
    <>
    <Halo state={state} level={smooth} />
    <group ref={group}>
      <points geometry={geo}>
        <pointsMaterial ref={pts} size={0.035} color={STATE_COLORS.idle} transparent opacity={0.9}
          blending={AdditiveBlending} depthWrite={false} />
      </points>
      <sprite scale={[1.9, 1.9, 1]}>
        <spriteMaterial ref={glow} map={tex} color={STATE_COLORS.idle} transparent
          blending={AdditiveBlending} depthWrite={false} />
      </sprite>
    </group>
    </>
  );
}

export function FridayOrb({ state }: { state: AssistantState }) {
  return (
    <Canvas camera={{ position: [0, 0, 3.4], fov: 50 }} dpr={[1, 1.5]} gl={{ alpha: true }}>
      <Core state={state} />
    </Canvas>
  );
}
