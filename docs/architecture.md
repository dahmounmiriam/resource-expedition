# How it works

```
backend/expedition
  domain/   rules, game state, actions, and what an agent may perceive. Plain typed data.
  engine/   the turn loop, action checks and effects, lifecycle, teams, world events, measurements
  agents/   the reasoning loop, the built-in reasoner, and the prompt for language models
  llm/      one interface, three providers, and the spending limits
  infra/    storage, live updates, settings, logs
  api/      HTTP and WebSocket
  record.py one whole game in one file, for the online version
frontend/src
  lib/        live state, replay, graph layout, colours, API client
  lib/warrior/ the 3D figures and their world, in three.js
  components/ the dashboard
```

`engine` knows nothing about `agents` or `llm`. It asks an object with four methods (`begin_turn`, `decide`, `reflect`, `end_turn`) what each agent wants.

## A turn

1. **Perceive.** The engine builds an `Observation` for each agent: itself, what it can see, what its team shares, the offers it received, and what creating an agent would cost right now. It is a copy, so an agent cannot reach the real state.
2. **Decide.** All agents decide at the same time, about the same moment. Each returns one main action and up to five small ones, such as a message, an offer or an answer. An agent that fails or takes too long only loses its own turn.
3. **Resolve.** The engine takes the decisions in an order drawn from the seed. Each of the 32 kinds of action has a check and an effect. Only effects change state, and they run only after the check passes. A refused action becomes an event with the reason.
4. **Reflect.** Agents update memory, trust and lessons from what actually happened.
5. **Settle.** Upkeep, starvation, threats, world events, scoring, and the goal.

Everything an interaction changes is recorded as an event with a turn, a type, an actor, a target and data. The feed, the analytics and the replay are all built from these events and one saved picture per turn.

## From agent to warrior

`lib/persona.ts` turns skills, tools and character into a `Look`, and the last recorded action into a movement. It draws nothing, so it is easy to test. In `lib/warrior/`:

- `sculpt.ts` builds one mesh from curves and simple shapes. `head.ts`, `body.ts` and `arms.ts` use it to make a figure from a `Look`, finely for a portrait and with about a quarter of the points for a crowd.
- `rig.ts` holds the skeleton and the movements, and `material.ts` draws mail, cloth, leather, wood, steel and fur. The organization's colour is a setting of the material, so changing sides needs no new figure.
- `world.ts` with `sea.ts` and `marks.ts` is the Agents view, `field.ts` the layer over the map, and `components/Portrait.tsx` the profile.

Looks never change, so the browser asks for them once and again only when it meets an unknown agent. Frames stay small, and old games and replays work too. When the computer falls behind, the view lowers its sharpness and then drops shadows. With reduced motion set, figures stand still. Without 3D graphics, the flat chart and the dots on the map take over.

## Creating agents

An agent weighs its options each turn, and creating agents competes with everything else:

1. **What is missing?** It compares the work it and its team have taken on with what they can do per turn, by skill, and checks for tools nobody around it carries.
2. **Is it worth it?** It weighs the benefit over the turns that remain against the price in food, wood and energy, the food the new agents will eat, its patience, and how earlier creations worked out.
3. **Who?** It designs each one: role, skills, tools, personality, objective and first task.
4. **How should they stand to me?** They can join its team, form a crew of their own below it, or start out independent.

With a language model, the model picks from the options and writes the roles, tools, traits and jobs itself.

Later it reviews them, and keeps, reassigns or releases them. The created agent runs the same code and makes the same kind of choice. No role is special and no hierarchy is written down anywhere. Children can refuse tasks, leave, take a crew with them, or join a rival.

### Why it cannot run away

`engine/lifecycle.py` is the only place agents are created or ended. A creation either happens completely or not at all: if any step fails, the state is put back and nothing is paid. It is refused when any limit is reached.

| Limit | Default |
|---|---|
| Deepest generation | 5 |
| Agents alive | 36 |
| Agents over the whole game | 110 |
| Living children per agent | 4 |
| Members per team | 6 |
| Creations per turn, all agents | 4 |
| Turns between creations, per agent | 4 |
| Price | 6 food, 4 wood and 15 energy, rising 12% per generation and 2% per living agent |

Every agent must also eat, so a population that outgrows its food shrinks.

### Lifecycle

`created → active → planning → executing → evaluating → active`, ending in `completed` (its work was done), `terminated` (dismissed, or idle for too long) or `failed` (it ran out of energy, from hunger or a fight). A released agent goes its own way unless the rules say that release ends it. Any other change raises an error.

## Teams

A team has a leader, members, a shared objective, and possibly a parent team. An *organization* is a top-level team with everything nested below it. Organizations own settlements, trade, raid, and form alliances of up to three. An alliance pools its stores when a goal is judged.

Leading a team gives the right to offer work, not to command it. Members weigh each offer by loyalty, trust, reward and what they were doing. Delegated work counts for the person who asked as well.

## Thinking

Each agent runs one LangGraph graph per turn:

```
appraise → staff → weigh ─┬→ consult ─┬→ done
                          │     ↑ └───┤ retry with the reason
                          └→ instinct ←┘ out of attempts, budget or time
```

`consult` asks a language model for a structured answer, which is checked before use. `instinct` is the built-in reasoner. The same game with the built-in reasoner, the same seed and the same rules always plays out identically.

`Budget` is checked before every call: calls per game, tokens per game, and a pause of five turns after four failures in a row. Calls already under way when the token limit is reached still finish, so use can end slightly above it.

## Storage and live updates

SQLAlchemy tables `games`, `frames` and `events`, on SQLite or PostgreSQL. The full state is saved every five turns and whenever a game stops. After a crash, a game resumes from its last full save as paused.

Viewers connect to `/ws/games/{id}`, get the current picture, then one message per turn. Messages travel through memory, or through Redis when `REDIS_URL` is set.

Logs are one JSON object per line. `/metrics` reports running games, turns, turn times and model use.

## API

| Method and path | Purpose |
|---|---|
| `GET /health`, `GET /metrics` | Status |
| `GET /api/rules` | Defaults, allowed ranges, and which rules can change mid-game |
| `GET /api/providers`, `GET /api/world-events` | What can be chosen |
| `GET /api/games`, `POST /api/games` | List, create `{name, seed, rules}` |
| `GET /api/games/{id}`, `DELETE /api/games/{id}` | Current picture, delete |
| `POST /api/games/{id}/start`, `/pause`, `/resume`, `/step`, `/reset` | Control |
| `POST /api/games/{id}/speed`, `/inject` | `{speed}` in turns per second, `{event}` |
| `PATCH /api/games/{id}/rules` | Change rules of a running game |
| `GET /api/games/{id}/agents/{agent}` | Full profile |
| `GET /api/games/{id}/personas` | Skills, tools and character of every agent, which never change |
| `GET /api/games/{id}/events`, `/frames/{turn}`, `/history` | Replay and analysis |
| `WS /ws/games/{id}` | Live updates |

Interactive documentation is at http://localhost:8200/docs.
