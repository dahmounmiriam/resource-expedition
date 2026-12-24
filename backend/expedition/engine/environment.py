"""The world acting on its own: regrowth, threats and unexpected events."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from ..domain.enums import Capability, EventType, Resource, Tool
from ..domain.models import Agent, Effect, NodeBelief, Pos, Threat, distance
from ..domain.rules import FounderSpec
from . import geography, lifecycle
from .context import TurnContext, floor1, fmt, take
from .physical import strength

THREAT_NAMES = ["Ridge Stalkers", "Mire Hounds", "Dune Raiders", "Ash Prowlers", "Gale Wolves", "Hollow Pack"]


@dataclass(frozen=True)
class WorldEvent:
    key: str
    name: str
    description: str
    weight: float
    run: Callable[[TurnContext], str | None]


CATALOG: dict[str, WorldEvent] = {}


def world_event(key: str, name: str, description: str, weight: float):
    def register(fn: Callable[[TurnContext], str | None]):
        CATALOG[key] = WorldEvent(key, name, description, weight, fn)
        return fn

    return register


def _condition(ctx: TurnContext, kind: str, name: str, turns: int, magnitude: float = 1) -> None:
    ctx.state.effects = [e for e in ctx.state.effects if e.kind != kind]
    ctx.state.effects.append(
        Effect(id=ctx.state.next_id("e"), kind=kind, name=name, until=ctx.state.turn + turns, magnitude=magnitude)
    )


@world_event("storm", "Storm", "Slows travel, shortens sight and cuts yields for 5 turns.", 1.2)
def _storm(ctx: TurnContext) -> str:
    _condition(ctx, "storm", "Storm", 5)
    return "A storm closes in. Travel, sight and yields suffer for 5 turns."


@world_event("drought", "Drought", "Food stops regrowing for 12 turns.", 1.0)
def _drought(ctx: TurnContext) -> str:
    _condition(ctx, "drought", "Drought", 12)
    return "Drought. Food will not regrow for 12 turns."


@world_event("bloom", "Bloom", "Every food source refills by 60%.", 1.0)
def _bloom(ctx: TurnContext) -> str:
    for node in ctx.state.nodes.values():
        if node.kind == Resource.FOOD:
            node.amount = round(min(node.capacity * 1.3, node.amount + node.capacity * 0.6), 1)
    return "An early bloom refills every food source."


@world_event("vein", "Rich vein", "A new crystal deposit appears, and one agent hears a rumour of it.", 1.1)
def _vein(ctx: TurnContext) -> str | None:
    rng = ctx.rng("vein")
    pos = geography.open_tile(ctx.state, rng, None, 0, 0)
    if not pos:
        return None
    node = geography.make_node(ctx.state, rng, Resource.CRYSTAL, pos, 1.3)
    listeners = sorted(ctx.state.living(), key=lambda a: (distance(a.pos, pos), a.id))
    if not listeners:
        return "A landslide exposes a rich crystal vein somewhere."
    listener = listeners[0]
    listener.memory.nodes[node.id] = NodeBelief(id=node.id, kind=node.kind, pos=pos, amount=node.amount,
                                                seen_turn=ctx.state.turn, source="rumour")
    return f"A landslide exposes a rich crystal vein. Only {listener.name} hears where."


@world_event("blight", "Blight", "Every settlement loses 30% of its food.", 0.8)
def _blight(ctx: TurnContext) -> str | None:
    lost = 0.0
    for settlement in ctx.state.settlements.values():
        share = floor1(settlement.stock.get(Resource.FOOD, 0) * 0.3)
        if share > 0:
            take(settlement.stock, {Resource.FOOD: share})
            lost += share
    return f"Blight ruins {lost:g} food in the stores." if lost else None


@world_event("quake", "Earthquake", "Unfinished construction is damaged and new ore is exposed.", 0.7)
def _quake(ctx: TurnContext) -> str:
    for settlement in ctx.state.settlements.values():
        settlement.work = round(settlement.work * 0.5, 1)
    rng = ctx.rng("quake")
    pos = geography.open_tile(ctx.state, rng, None, 0, 0)
    if pos:
        geography.make_node(ctx.state, rng, Resource.ORE, pos, 1.2)
    return "An earthquake wrecks unfinished work and exposes new ore."


@world_event("winter", "Harsh winter", "Agents burn more energy for 10 turns and the food goal rises by 25%.", 0.8)
def _winter(ctx: TurnContext) -> str:
    _condition(ctx, "winter", "Harsh winter", 10, 1.5)
    ctx.state.demand[Resource.FOOD] = min(2.0, ctx.state.demand.get(Resource.FOOD, 1) * 1.25)
    needed = ctx.state.current_stage().stock.get(Resource.FOOD)
    if needed:
        return f"A harsh winter. The expedition now needs {needed:g} food in store."
    return "A harsh winter. Everyone burns more energy for 10 turns."


@world_event("migration", "Hostile pack", "A dangerous pack enters the region.", 0.9)
def _migration(ctx: TurnContext) -> str | None:
    threat = spawn_threat(ctx, 1.15)
    return f"The {threat.name} enter the region." if threat else None


@world_event("landing", "Rival landing", "Two newcomers with their own ambitions arrive.", 0.5)
def _landing(ctx: TurnContext) -> str | None:
    state = ctx.state
    if len(state.living()) + 2 > ctx.rules.spawning.max_agents:
        return None
    if len(state.agents) + 2 > ctx.rules.spawning.max_total_created:
        return None
    rng = ctx.rng("landing")
    anchor = next(iter(state.settlements.values()), None)
    pos = geography.open_tile(state, rng, anchor.pos if anchor else None, 6, 14)
    if not pos:
        return None
    C, T = Capability, Tool
    specs = [
        FounderSpec(name=lifecycle.new_name(state, rng), role="Rival captain",
                    skills={C.STRATEGY: 0.7, C.BUILDING: 0.5, C.DIPLOMACY: 0.5, C.GATHERING: 0.4},
                    tools=[T.TOOLKIT, T.AXE], leaning={"ambition": 0.8, "loyalty": 0.35}),
        FounderSpec(name=lifecycle.new_name(state, rng), role="Rival prospector",
                    skills={C.GATHERING: 0.7, C.COMBAT: 0.6, C.SCOUTING: 0.5},
                    tools=[T.PICKAXE, T.SPEAR], leaning={"ambition": 0.6, "caution": 0.3}),
    ]
    landed = [lifecycle.land_founder(ctx, spec, pos, rng, "came ashore with a rival party") for spec in specs]
    for one, other in (landed, landed[::-1]):
        one.memory.trust[other.id] = 0.4
    return f"{landed[0].name} and {landed[1].name} land with plans of their own."


@world_event("aurora", "Aurora", "Every agent regains 20 energy.", 0.8)
def _aurora(ctx: TurnContext) -> str:
    for agent in ctx.state.living():
        agent.energy = min(ctx.rules.economy.max_energy, agent.energy + 20)
    return "An aurora lifts spirits. Everyone recovers some energy."


def trigger(ctx: TurnContext, key: str, source: str = "nature") -> bool:
    event = CATALOG[key]
    text = event.run(ctx)
    if text is None:
        return False
    ctx.emit(EventType.WORLD_EVENT, text, event=key, name=event.name, source=source)
    return True


# --- threats -----------------------------------------------------------------


def spawn_threat(ctx: TurnContext, scale: float = 1) -> Threat | None:
    state = ctx.state
    if len(state.threats) >= ctx.rules.events.max_threats:
        return None
    rng = ctx.rng(f"threat/{state.counters.get('threat', 0)}")
    people = state.living()
    if not people:
        return None
    anchor: Pos = rng.choice(list(state.settlements.values())).pos if state.settlements else rng.choice(people).pos
    pos = geography.open_tile(state, rng, anchor, 6, 11)
    if not pos:
        return None
    power = scale * (1 + ctx.rules.events.threat_growth * state.stage)
    threat = Threat(id=state.next_id("threat"), name=rng.choice(THREAT_NAMES), pos=pos,
                    hp=round(rng.uniform(16, 26) * power, 1), strength=round(rng.uniform(7, 11) * power, 1),
                    spawned_turn=state.turn)
    state.threats[threat.id] = threat
    return threat


def _move_threats(ctx: TurnContext) -> None:
    state = ctx.state
    for threat in list(state.threats.values()):
        if state.turn - threat.spawned_turn > 35:
            del state.threats[threat.id]
            ctx.emit(EventType.THREAT, f"The {threat.name} moved on", threat=threat.id, change="left")
            continue
        targets = [a.pos for a in state.living()] + [s.pos for s in state.settlements.values()]
        near = [p for p in targets if distance(p, threat.pos) <= 8]
        if near:
            goal = min(near, key=lambda p: (distance(p, threat.pos), p))
            if distance(goal, threat.pos) > 1:
                threat.pos, _ = geography.route(state, threat.pos, goal, 2)


def strike(ctx: TurnContext) -> None:
    """Threats attack after agents have acted, so defending in time matters."""
    state = ctx.state
    for threat in list(state.threats.values()):
        people: list[Agent] = [a for a in state.living() if distance(a.pos, threat.pos) <= 1]
        if people:
            victim = max(people, key=lambda a: (strength(a), a.id))  # fighters shield the others
            harm = round(threat.strength * (1 - 0.55 * victim.skill(Capability.COMBAT)), 1)
            victim.energy = max(0, victim.energy - harm)
            ctx.emit(EventType.THREAT, f"The {threat.name} hurt {victim.name} ({harm:g} energy)", victim.id,
                     threat=threat.id, change="attack")
            ctx.feel(victim.id, "hurt", f"the {threat.name} hurt me", value=-1)
        for settlement in state.settlements.values():
            if distance(settlement.pos, threat.pos) > 1 or not settlement.stock:
                continue
            guards = [state.agents[g] for g in ctx.guards[settlement.id] if state.agents[g].alive]
            defence = 3 * settlement.level + sum(strength(g) for g in guards)
            if defence >= threat.strength:
                continue
            kind = max(settlement.stock, key=lambda k: (settlement.stock[k], k))
            loss = {kind: floor1(min(settlement.stock[kind], (threat.strength - defence) / 2))}
            if loss[kind] > 0:
                take(settlement.stock, loss)
                ctx.emit(EventType.THREAT, f"The {threat.name} plundered {fmt(loss)} from {settlement.name}",
                         team=settlement.team_id, threat=threat.id, change="plunder")


# --- turn --------------------------------------------------------------------


def begin_turn(ctx: TurnContext) -> None:
    state, rules = ctx.state, ctx.rules
    for effect in [e for e in state.effects if e.until < state.turn]:
        state.effects.remove(effect)
        ctx.emit(EventType.WORLD_EVENT, f"{effect.name} is over.", event=effect.kind, name=effect.name, source="nature")
    dry = any(e.kind == "drought" for e in state.effects)
    for node in state.nodes.values():
        if node.regen and node.amount < node.capacity and not (dry and node.kind == Resource.FOOD):
            node.amount = round(min(node.capacity, node.amount + node.regen), 2)

    rng = ctx.rng("world")
    if state.turn > rules.events.grace_turns:
        if rng.random() < rules.events.event_chance:
            keys = sorted(CATALOG)
            for key in rng.choices(keys, [CATALOG[k].weight for k in keys], k=3):
                if trigger(ctx, key):
                    break
        if rng.random() < rules.events.threat_chance:
            threat = spawn_threat(ctx)
            if threat:
                ctx.emit(EventType.THREAT, f"The {threat.name} were sighted near {threat.pos}", threat=threat.id,
                         change="spawned")
    _move_threats(ctx)


__all__ = ["CATALOG", "begin_turn", "spawn_threat", "strike", "trigger"]
