import { Color, DoubleSide, MeshStandardMaterial } from "three";

export interface Skin {
  material: MeshStandardMaterial;
  /** The organization's colour. */
  team: { value: Color };
  /** 1 turns the figure to weathered stone, for agents that have ended. */
  stone: { value: number };
}

/**
 * One material for the whole figure. Each point says what it is made of, and the shader draws chain mail, cloth,
 * leather, wood grain or worn steel there, so nothing needs a picture file.
 */
export function makeSkin(): Skin {
  const team = { value: new Color("#888") };
  const stone = { value: 0 };
  const material = new MeshStandardMaterial({ vertexColors: true, side: DoubleSide, envMapIntensity: 0.9 });
  material.onBeforeCompile = (shader) => {
    shader.uniforms.uTeam = team;
    shader.uniforms.uStone = stone;
    shader.vertexShader = shader.vertexShader
      .replace("#include <common>", "#include <common>\nattribute vec4 surface;\nattribute vec3 rest;\nvarying vec4 vSurface;\nvarying vec3 vRest;")
      .replace("#include <begin_vertex>", "#include <begin_vertex>\nvSurface = surface;\nvRest = rest;");
    shader.fragmentShader = shader.fragmentShader
      .replace("#include <common>", `#include <common>
uniform vec3 uTeam;
uniform float uStone;
varying vec4 vSurface;
varying vec3 vRest;
float hash3(vec3 p) { p = fract(p * 0.3183099 + 0.1); p *= 17.0; return fract(p.x * p.y * p.z * (p.x + p.y + p.z)); }
float noise3(vec3 x) {
  vec3 i = floor(x), f = fract(x);
  f = f * f * (3.0 - 2.0 * f);
  return mix(mix(mix(hash3(i), hash3(i + vec3(1,0,0)), f.x), mix(hash3(i + vec3(0,1,0)), hash3(i + vec3(1,1,0)), f.x), f.y),
             mix(mix(hash3(i + vec3(0,0,1)), hash3(i + vec3(1,0,1)), f.x), mix(hash3(i + vec3(0,1,1)), hash3(i + vec3(1,1,1)), f.x), f.y), f.z);
}
/* Height of the pattern here, from 0 to 1. Each fades out before it gets finer than the screen can show. */
float grainAt(float kind, vec3 p) {
  float px = length(fwidth(p));
  if (kind < 0.5) return 0.5;
  if (kind < 1.5) {
    float show = smoothstep(0.006, 0.002, px);
    float row = p.y * 210.0;
    float along = (p.x + p.z * 0.8) * 190.0 + step(1.0, mod(row / 3.14159, 2.0)) * 1.5708;
    return mix(0.5, abs(sin(row)) * (0.4 + 0.6 * abs(sin(along))), show);
  }
  if (kind < 2.5) return mix(0.5, 0.5 + 0.25 * sin(p.x * 620.0 + p.z * 410.0) * sin(p.y * 620.0), smoothstep(0.0025, 0.0008, px)) + (noise3(p * 34.0) - 0.5) * 0.35;
  if (kind < 3.5) return noise3(p * 70.0) * 0.6 + noise3(p * 17.0) * 0.4;
  if (kind < 4.5) return noise3(vec3(p.x * 160.0, p.y * 9.0, p.z * 160.0));
  if (kind < 5.5) return noise3(p * 26.0) * 0.7 + noise3(p * 90.0) * 0.3;
  if (kind < 6.5) return noise3(vec3(p.x * 130.0, p.y * 26.0, p.z * 130.0));
  return 0.5 + (noise3(p * 150.0) - 0.5) * 0.4;
}`)
      .replace("#include <color_fragment>", `#include <color_fragment>
diffuseColor.rgb *= mix(vec3(1.0), uTeam, vSurface.z);
float kind = floor(vSurface.w + 0.5);
float grain = grainAt(kind, vRest);
float depth = kind < 0.5 ? 0.0 : kind < 1.5 ? 0.85 : kind < 2.5 ? 0.3 : kind < 3.5 ? 0.45 : kind < 4.5 ? 0.5 : kind < 5.5 ? 0.16 : kind < 6.5 ? 0.9 : 0.08;
diffuseColor.rgb *= 1.0 + (grain - 0.5) * depth;
float dust = noise3(vRest * 30.0) * 0.6 + noise3(vRest * 7.0) * 0.4;
diffuseColor.rgb = mix(diffuseColor.rgb, vec3(0.42, 0.44, 0.46) * (0.6 + 0.7 * dust) * (0.55 + 0.9 * dot(diffuseColor.rgb, vec3(0.3, 0.5, 0.2))), uStone);`)
      .replace("#include <roughnessmap_fragment>", `float roughnessFactor = vSurface.x;
if (kind > 4.5 && kind < 5.5) roughnessFactor = clamp(roughnessFactor + (grain - 0.5) * 0.34, 0.12, 1.0);
roughnessFactor = mix(roughnessFactor, 0.95, uStone);`)
      .replace("#include <metalnessmap_fragment>", "float metalnessFactor = vSurface.y * (1.0 - uStone);")
      .replace("#include <normal_fragment_maps>", `#include <normal_fragment_maps>
float relief = (kind > 0.5 && kind < 1.5) ? 0.0016 : (kind > 5.5 && kind < 6.5) ? 0.003 : (kind > 4.5 && kind < 5.5) ? 0.0009 : (kind > 6.5) ? 0.0003 : kind > 0.5 ? 0.0011 : 0.0;
relief = mix(relief, 0.004, uStone);
float height = mix(grain, dust, uStone) * relief;
vec3 sx = dFdx(-vViewPosition), sy = dFdy(-vViewPosition);
vec3 r1 = cross(sy, normal), r2 = cross(normal, sx);
float det = dot(sx, r1);
normal = normalize(abs(det) * normal - sign(det) * (dFdx(height) * r1 + dFdy(height) * r2));`);
  };
  // All warriors share one compiled program.
  material.customProgramCacheKey = () => "warrior";
  return { material, team, stone };
}
