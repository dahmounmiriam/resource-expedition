import { type Bone, type BufferGeometry, Color, Group, Mesh, SkinnedMesh } from "three";
import { moveOf, type Look, type Move } from "@/lib/persona";
import { banner } from "./arms";
import { sculptWarrior } from "./body";
import { makeSkin, type Skin } from "./material";
import { GOLD, WOOD } from "./paints";
import { apply, B, makeSkeleton, pose, sway } from "./rig";
import { place, Sculptor } from "./sculpt";

let standard: BufferGeometry | null = null;
/** The banner a leader wears on its back. The same for everyone, so it is made once. */
function standardShape(): BufferGeometry {
  if (standard) return standard;
  const s = new Sculptor();
  const w: [number, number][] = [[B.chest, 1]];
  s.solid(s.cylinder(0.0115, 0.014, 1.5, 10), place([0, 0.56, -0.2]), WOOD, w);
  s.solid(s.cylinder(0.008, 0.008, 0.5, 8), place([0, 1.22, -0.19], [0, 0, Math.PI / 2]), GOLD, w);
  s.solid(s.sphere(0.026, 14, 10), place([0, 1.33, -0.2]), GOLD, w);
  banner(s, (p) => [p[0], p[1], p[2] - 0.185], [0, 1.215, 0], 0.225, 0.56, w);
  standard = s.finish();
  return standard;
}

/** One agent's figure: a sculpted body on a skeleton, dressed in its organization's colour. */
export class Warrior {
  readonly root = new Group();
  readonly body: SkinnedMesh;
  private readonly bones: Bone[];
  private readonly skin: Skin;
  private readonly flag: Mesh;
  private move: Move = "idle";
  private clock: number;
  private posed = false;

  constructor(readonly look: Look, detail = 1) {
    const { skeleton, bones } = makeSkeleton();
    this.bones = bones;
    this.skin = makeSkin();
    this.body = new SkinnedMesh(sculptWarrior(look, detail), this.skin.material);
    this.body.add(bones[0]!);
    this.body.bind(skeleton);
    this.body.castShadow = true;
    this.body.receiveShadow = true;
    this.body.frustumCulled = false;
    this.flag = new Mesh(standardShape(), this.skin.material);
    this.flag.castShadow = true;
    this.flag.visible = false;
    bones[B.chest]!.add(this.flag);
    this.root.add(this.body);
    this.root.scale.setScalar(look.height);
    // Neighbours doing the same thing should not move in step.
    this.clock = (look.seed % 1000) / 37;
  }

  dress(color: string, leads: boolean): void {
    this.skin.team.value.copy(new Color(color));
    this.flag.visible = leads;
  }

  act(action: string, alive: boolean): void {
    this.move = moveOf(action, alive);
    this.skin.stone.value = alive ? 0 : 1;
  }

  /** `walking` overrides whatever it is doing while its place on the island moves. */
  update(seconds: number, energy: number, walking = false): void {
    const still = this.skin.stone.value > 0;
    if (!still) this.clock += seconds;
    const move = walking ? "march" : this.move;
    const share = this.posed && !still ? 1 - Math.exp(-seconds * 11) : 1;
    apply(this.bones, pose(move, this.clock, this.look, energy), share, this.look.bulk);
    sway(this.bones, move, this.clock);
    this.posed = true;
  }

  dispose(): void {
    this.root.removeFromParent();
    this.body.geometry.dispose();
    this.body.skeleton.dispose();
    this.skin.material.dispose();
  }
}
