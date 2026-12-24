"""World generation, surveyed-map bitmasks and routes."""

from __future__ import annotations

import heapq
import random
from functools import lru_cache

from ..domain.enums import Capability, Resource, Terrain
from ..domain.models import GameState, Pos, ResourceNode, Settlement, Site, distance
from ..domain.rules import Rules

SITE_NAMES = ["Drowned Gate", "Glass Orchard", "Hollow Spire", "Sunken Archive", "Bell Quarry", "Ember Vault",
              "Tide Engine", "Pale Causeway"]


# --- masks ------------------------------------------------------------------


@lru_cache(maxsize=64)
def _edges(width: int, height: int) -> tuple[int, int, int]:
    row_left = 1
    row_right = 1 << (width - 1)
    left = right = 0
    for y in range(height):
        left |= row_left << (y * width)
        right |= row_right << (y * width)
    return left, right, (1 << (width * height)) - 1


def dilate(mask: int, width: int, height: int) -> int:
    left, right, everything = _edges(width, height)
    row = mask | ((mask & ~right) << 1) | ((mask & ~left) >> 1)
    return (row | (row << width) | (row >> width)) & everything


@lru_cache(maxsize=8192)
def disc(pos: Pos, radius: int, width: int, height: int) -> int:
    mask = 0
    for y in range(max(0, pos[1] - radius), min(height, pos[1] + radius + 1)):
        for x in range(max(0, pos[0] - radius), min(width, pos[0] + radius + 1)):
            mask |= 1 << (y * width + x)
    return mask


def cells(mask: int, width: int) -> list[Pos]:
    found: list[Pos] = []
    while mask:
        low = mask & -mask
        index = low.bit_length() - 1
        found.append((index % width, index // width))
        mask ^= low
    return found


def frontier(mask: int, width: int, height: int) -> list[Pos]:
    """Unsurveyed tiles that touch surveyed ground."""
    return cells(dilate(mask, width, height) & ~mask, width)


# --- routes -----------------------------------------------------------------

_COST = {Terrain.PLAINS: 1, Terrain.FOREST: 1, Terrain.MOUNTAIN: 2}


def step_cost(tile: str) -> int | None:
    return _COST.get(Terrain(tile))


@lru_cache(maxsize=2048)
def _field(terrain: tuple[str, ...], target: Pos) -> dict[Pos, int]:
    """Travel cost from every reachable tile to the target."""
    height, width = len(terrain), len(terrain[0])
    dist: dict[Pos, int] = {target: 0}
    queue: list[tuple[int, Pos]] = [(0, target)]
    while queue:
        cost, (x, y) = heapq.heappop(queue)
        if cost > dist[(x, y)]:
            continue
        here = step_cost(terrain[y][x]) or 1
        for dy in (-1, 0, 1):
            for dx in (-1, 0, 1):
                nx, ny = x + dx, y + dy
                if (dx or dy) and 0 <= nx < width and 0 <= ny < height and step_cost(terrain[ny][nx]):
                    new = cost + here
                    if new < dist.get((nx, ny), 1 << 30):
                        dist[(nx, ny)] = new
                        heapq.heappush(queue, (new, (nx, ny)))
    return dist


def route(state: GameState, start: Pos, target: Pos, steps: int) -> tuple[Pos, int]:
    """Walk up to `steps` movement points towards the target. Returns (position, tiles walked)."""
    field = _field(tuple(state.terrain), target)
    pos, walked = start, 0
    if start not in field:
        return start, 0
    while steps > 0 and pos != target:
        x, y = pos
        options = [
            (field[(nx, ny)], abs(nx - target[0]) + abs(ny - target[1]), (nx, ny))
            for nx in (x - 1, x, x + 1)
            for ny in (y - 1, y, y + 1)
            if (nx, ny) != pos and (nx, ny) in field and step_cost(state.terrain_at((nx, ny)))
        ]
        if not options:
            break
        _, _, best = min(options)
        cost = step_cost(state.terrain_at(best)) or 1
        if cost > steps and walked:
            break
        if field[best] >= field[pos] and best != target:
            break
        pos = best
        walked += 1
        steps -= cost
    return pos, walked


def reachable(state: GameState, start: Pos, target: Pos) -> bool:
    return start in _field(tuple(state.terrain), target)


# --- generation -------------------------------------------------------------


def _blob(rng: random.Random, grid: list[list[str]], tile: str, size: int) -> None:
    height, width = len(grid), len(grid[0])
    x, y = rng.randrange(width), rng.randrange(height)
    for _ in range(size):
        grid[y][x] = tile
        x = min(width - 1, max(0, x + rng.choice((-1, 0, 1))))
        y = min(height - 1, max(0, y + rng.choice((-1, 0, 1))))


def make_node(
    state: GameState, rng: random.Random, kind: Resource, pos: Pos, richness: float | None = None
) -> ResourceNode:
    base = {Resource.FOOD: 34, Resource.WOOD: 48, Resource.ORE: 58, Resource.CRYSTAL: 24}[kind]
    regen = {Resource.FOOD: 1.6, Resource.WOOD: 0.7, Resource.ORE: 0.0, Resource.CRYSTAL: 0.0}[kind]
    amount = round(base * rng.uniform(0.75, 1.3))
    node = ResourceNode(
        id=state.next_id("n"),
        kind=kind,
        pos=pos,
        amount=amount,
        capacity=amount,
        regen=regen,
        richness=round(richness or rng.uniform(0.85, 1.25), 2),
    )
    state.nodes[node.id] = node
    return node


def generate(state: GameState, rng: random.Random) -> Pos:
    """Fill the state with a world and return the landing position."""
    rules: Rules = state.rules
    width, height = rules.world.width, rules.world.height
    landing: Pos = (width // 2 + rng.randint(-3, 3), height // 2 + rng.randint(-2, 2))

    for _ in range(40):
        grid = [[Terrain.PLAINS.value] * width for _ in range(height)]
        area = width * height
        for _ in range(area // 60):
            _blob(rng, grid, Terrain.FOREST.value, 16)
        for _ in range(area // 90):
            _blob(rng, grid, Terrain.MOUNTAIN.value, 13)
        for _ in range(area // 170):
            _blob(rng, grid, Terrain.WATER.value, 12)
        for y in range(landing[1] - 1, landing[1] + 2):
            for x in range(landing[0] - 1, landing[0] + 2):
                grid[y][x] = Terrain.PLAINS.value
        state.terrain = ["".join(row) for row in grid]
        land = [(x, y) for y in range(height) for x in range(width) if grid[y][x] != Terrain.WATER.value]
        open_land = [p for p in land if reachable(state, p, landing)]
        if len(open_land) > area * 0.7:
            break

    def place(kind: Resource, count: int, near: int, far: int, terrain: tuple[str, ...]) -> None:
        for index in range(count):
            # The first of each common kind lies close to the landing, so every seed is playable.
            low, high = (2, 5) if index == 0 and kind in (Resource.FOOD, Resource.WOOD) else (near, far)
            used = {n.pos for n in state.nodes.values()}
            spots = [p for p in open_land if low <= distance(p, landing) <= high and p not in used and p != landing]
            preferred = [p for p in spots if state.terrain_at(p) in terrain] or spots
            if preferred:
                make_node(state, rng, kind, rng.choice(preferred))

    size = max(width, height)
    place(Resource.FOOD, rules.world.food_nodes, 2, size, (Terrain.PLAINS, Terrain.FOREST))
    place(Resource.WOOD, rules.world.wood_nodes, 2, size, (Terrain.FOREST,))
    place(Resource.ORE, rules.world.ore_nodes, 4, size, (Terrain.MOUNTAIN,))
    place(Resource.CRYSTAL, rules.world.crystal_nodes, 7, size, (Terrain.MOUNTAIN,))

    used = {n.pos for n in state.nodes.values()}
    spots = [p for p in open_land if distance(p, landing) >= 5 and p not in used]
    names = rng.sample(SITE_NAMES, len(SITE_NAMES))
    for index in range(min(rules.world.sites, len(spots))):
        pos = spots.pop(rng.randrange(len(spots)))
        site_id = state.next_id("site")
        reward_kind = rng.choice((Resource.CRYSTAL, Resource.CRYSTAL, Resource.ORE, Resource.FOOD))
        amount = {Resource.CRYSTAL: 12, Resource.ORE: 26, Resource.FOOD: 34}[reward_kind]
        state.sites[site_id] = Site(
            id=site_id,
            name=names[index % len(names)] + (f" {index // len(names) + 1}" if index >= len(names) else ""),
            pos=pos,
            capability=rng.choice((Capability.STRATEGY, Capability.BUILDING, Capability.SCOUTING)),
            effort=float(rng.randint(14, 26)),
            crew=rng.choice((2, 2, 3)),
            reward={reward_kind: float(amount)},
        )
    return landing


def open_tile(state: GameState, rng: random.Random, near: Pos | None, low: int, high: int) -> Pos | None:
    """A random free land tile within a distance band."""
    used = {n.pos for n in state.nodes.values()} | {s.pos for s in state.settlements.values()}
    used |= {s.pos for s in state.sites.values()}
    spots = [
        (x, y)
        for y in range(state.rules.world.height)
        for x in range(state.rules.world.width)
        if step_cost(state.terrain_at((x, y)))
        and (x, y) not in used
        and (near is None or (low <= distance((x, y), near) <= high and reachable(state, (x, y), near)))
    ]
    return rng.choice(spots) if spots else None


def nearest_settlement(settlements: list[Settlement], pos: Pos) -> Settlement | None:
    return min(settlements, key=lambda s: (distance(s.pos, pos), s.id), default=None)
