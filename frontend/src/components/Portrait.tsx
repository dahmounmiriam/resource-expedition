"use client";

import { useEffect, useRef, useState } from "react";
import { MathUtils, PerspectiveCamera, Scene } from "three";
import type { Look } from "@/lib/persona";
import { light, makeRenderer } from "@/lib/warrior/light";
import { LAND, Sea } from "@/lib/warrior/sea";
import { Warrior } from "@/lib/warrior/warrior";

interface Props {
  look: Look;
  name: string;
  color: string;
  leads: boolean;
  alive: boolean;
  action: string;
  energy: number;
}

const HEIGHT = 300;

/** One warrior up close, in full detail. Drag to turn it. */
export default function Portrait({ look, name, color, leads, alive, action, energy }: Props) {
  const canvas = useRef<HTMLCanvasElement>(null);
  const [failed, setFailed] = useState(false);
  const facts = useRef({ color, leads, alive, action, energy });
  facts.current = { color, leads, alive, action, energy };
  const yaw = useRef(-0.35);
  const draw = useRef<() => void>(() => {});

  useEffect(() => {
    const surface = canvas.current!;
    let renderer: ReturnType<typeof makeRenderer>;
    try {
      renderer = makeRenderer(surface);
    } catch {
      setFailed(true);
      return;
    }
    const still = matchMedia("(prefers-reduced-motion: reduce)").matches;
    const scene = new Scene();
    const sun = light(scene, renderer);
    const c = sun.shadow.camera;
    [c.left, c.right, c.top, c.bottom] = [-2.6, 2.6, 2.8, -2.6];
    const ground = new Sea();
    ground.draw({ shore: [{ x: 0, z: 0 }], bridges: [], inner: [], innerBridges: [], sandbars: [], rocks: [], alliances: [] });
    scene.add(ground.root);
    const warrior = new Warrior(look, 1);
    warrior.root.position.y = LAND;
    scene.add(warrior.root);
    const camera = new PerspectiveCamera(25, 1, 0.1, 60);

    const resize = () => {
      const width = surface.clientWidth || 360;
      renderer.setPixelRatio(Math.min(2, devicePixelRatio || 1));
      renderer.setSize(width, HEIGHT, false);
      camera.aspect = width / HEIGHT;
      camera.updateProjectionMatrix();
    };
    const show = (seconds: number) => {
      const f = facts.current;
      warrior.dress(f.color, f.leads);
      // A leader's banner stands well above its head.
      camera.position.set(0, f.leads ? 2.4 : 2.15, f.leads ? 7.3 : 5.9);
      camera.lookAt(0, f.leads ? 1.52 : 1.22, 0);
      warrior.act(f.action, f.alive);
      warrior.update(seconds, f.energy);
      const gap = MathUtils.euclideanModulo(yaw.current - warrior.root.rotation.y + Math.PI, Math.PI * 2) - Math.PI;
      warrior.root.rotation.y += gap * (seconds ? 1 - Math.exp(-seconds * 14) : 1);
      renderer.render(scene, camera);
    };
    resize();
    show(0);
    draw.current = () => show(0);
    const watcher = new ResizeObserver(() => {
      resize();
      show(0);
    });
    watcher.observe(surface);

    let handle = 0;
    let last = performance.now();
    const step = (now: number) => {
      show(Math.min(0.1, Math.max(0, (now - last) / 1000)));
      last = now;
      handle = requestAnimationFrame(step);
    };
    if (!still) handle = requestAnimationFrame(step);
    return () => {
      cancelAnimationFrame(handle);
      watcher.disconnect();
      draw.current = () => {};
      warrior.dispose();
      ground.dispose();
      scene.environment?.dispose();
      sun.dispose();
      renderer.dispose();
    };
  }, [look]);

  // With motion turned off, nothing else would redraw it.
  useEffect(() => draw.current(), [color, leads, alive, action, energy]);

  if (failed) return null;
  const turn = (by: number) => {
    yaw.current += by;
    draw.current();
  };
  return (
    <canvas
      ref={canvas} role="img" tabIndex={0} aria-label={`${name} as a warrior. Use the left and right arrow keys to turn it.`} title="Drag to turn"
      className="block w-full cursor-grab touch-pan-y active:cursor-grabbing" style={{ height: HEIGHT }}
      onPointerDown={(e) => e.currentTarget.setPointerCapture(e.pointerId)}
      onPointerMove={(e) => { if (e.buttons) turn(e.movementX * 0.012); }}
      onKeyDown={(e) => {
        if (e.key !== "ArrowLeft" && e.key !== "ArrowRight") return;
        e.preventDefault();
        turn(e.key === "ArrowLeft" ? -0.3 : 0.3);
      }}
    />
  );
}
