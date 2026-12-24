import { DirectionalLight, HemisphereLight, NeutralToneMapping, PCFShadowMap, PMREMGenerator, type Scene, SRGBColorSpace, WebGLRenderer } from "three";
import { RoomEnvironment } from "three/examples/jsm/environments/RoomEnvironment.js";

/** A renderer set up for painted figures in daylight. Throws when the browser has no 3D graphics. */
export function makeRenderer(canvas: HTMLCanvasElement, shadows = true): WebGLRenderer {
  const renderer = new WebGLRenderer({ canvas, antialias: true, alpha: true, powerPreference: "high-performance" });
  renderer.outputColorSpace = SRGBColorSpace;
  renderer.toneMapping = NeutralToneMapping;
  renderer.toneMappingExposure = 0.92;
  renderer.shadowMap.enabled = shadows;
  renderer.shadowMap.type = PCFShadowMap;
  return renderer;
}

/** Sun from the front left, sky from above, and a room for the armour to reflect. */
export function light(scene: Scene, renderer: WebGLRenderer): DirectionalLight {
  const room = new PMREMGenerator(renderer);
  scene.environment = room.fromScene(new RoomEnvironment(), 0.03).texture;
  scene.environmentIntensity = 0.62;
  room.dispose();
  scene.add(new HemisphereLight("#eaf4fa", "#c9b98f", 0.75));
  const sun = new DirectionalLight("#fff1dc", 2.7);
  sun.position.set(-5, 9, 7);
  sun.castShadow = true;
  sun.shadow.mapSize.set(2048, 2048);
  sun.shadow.normalBias = 0.02;
  sun.shadow.bias = -0.0004;
  scene.add(sun, sun.target);
  return sun;
}
