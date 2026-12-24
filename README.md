# The Resource Expedition

[![Small islands of 3D warriors, each island an organization, joined by magenta arcs where one agent created another](frontend/public/preview.jpg)](https://dahmounmiriam.github.io/resource-expedition/)

**[Watch a game in your browser](https://dahmounmiriam.github.io/resource-expedition/)**. It is a recording of a real one, so there is nothing to install. To start your own games, change rules and cause events, [run it](#run-it) on your computer.

A simulation in which agents create other agents, who can create agents of their own. Three founders land on unmapped ground. Nobody tells them what to do: they explore, gather, build, trade, raid, form teams, leave teams, and decide for themselves when the work is more than they can handle and who should be created to help. A live dashboard shows all of it as it happens.

The common goal has three stages, from a first foothold to lighting a beacon. How far they get, who leads and who wins depends on the seed, on what the agents choose, and on what you do to them. In 24 games with the default rules, 15 ended in victory (10 shared by three organizations, 4 by two, 1 by one) and 9 ran out of time.

## Run it

You need Python 3.12 or newer and Node 20.9 or newer. No API key, database or Docker is required. Without them, agents use a built-in reasoner, games are saved to a SQLite file, and everything works offline.

**API server**, in one terminal:

```powershell
cd backend
python -m venv .venv
.venv\Scripts\python -m pip install -c constraints.txt -e ".[dev]"
.venv\Scripts\python -m expedition
```

**Dashboard**, in another:

```powershell
cd frontend
npm install
npm run dev
```

Then open http://localhost:3200 and press **Start an expedition**. On macOS and Linux, use `.venv/bin/python`.

**With Docker** instead, which adds PostgreSQL and Redis:

```powershell
docker compose up --build
```

## Watch it

- **Agents** shows each organization as an island and each agent as a 3D warrior. A magenta arrow means one agent created another, a thin line means an agent answers to a leader, and a row of buoys is an alliance. The number is the agent's generation, and the ring on the ground is its energy. Drag to turn the view, right-drag to move it, scroll to zoom. Click a warrior for its portrait, memory, options it weighed and family. **Flat** switches to a plain chart with circles.
- **Map** shows what has been surveyed, the settlements, and the warriors where they stand.
- **Analytics** shows population, creation, complexity, resources and performance.
- The strip at the bottom is the whole game so far. Drag it to look back at any turn, or press **Replay**.
- **Change rules** and **Cause an event** act on the running game. **Reset** starts over with the same seed and keeps the old run.

### Reading a warrior

Nothing on a warrior is decoration only, apart from its face, build and small chance details.

| What you see | What it means |
| --- | --- |
| Knight, ranger, wildlander, mason, captain or herald | Best skill: combat, scouting, gathering, building, strategy or diplomacy |
| Weapon in hand and on the back, satchel, compass, seal | Tools the agent carries. Without a tool that works as a weapon, it holds its calling's own |
| No shield, round shield, tall shield | Caution |
| Closed helmet | Keeps to itself |
| Gilded armour, tall plume or horns | Ambition |
| More of the organization's colour | Loyalty |
| Marching, chopping, hammering, guarding, striking, kneeling, raising its weapon | The last action the engine recorded |
| Slumped, with a red ring | Nearly out of energy |
| Banner on its back | Leads a team |
| Grey statue | Ended |

In the feed, italics are an agent's own words. Upright text is what the engine recorded.

## Record a game for the web

```powershell
cd backend; .venv\Scripts\python -m expedition.record --seed 10 --out ../frontend/public/recording.json
```

This plays one game with the built-in reasoner and saves all of it. Built with `NEXT_PUBLIC_RECORDING=1`, the dashboard becomes a set of plain files that play the recording back without a server. Every push to `main` runs the tests and publishes that version with [GitHub Actions](.github/workflows/online.yml). Change the seed to publish another game.

## Use a language model

Copy `.env.example` to `.env`, set a key, restart the API server, and choose the provider under **New**. Keys stay on the server.

| Provider | Setup |
|---|---|
| Claude | `ant auth login   # or set ANTHROPIC_API_KEY, ant CLI: https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart` |
| OpenAI | set `OPENAI_API_KEY` |
| Ollama | have it running locally, no key |

The default Claude model, `claude-opus-5-6`, requires 30-day data retention on your account. You can type another model name in the dialog.

A game may make at most 300 calls and use about 600,000 tokens, and only the four agents with most at stake ask the model each turn. The others use the built-in reasoner, and so does any agent whose call fails or times out. You can change these limits per game.

## Test it

```powershell
cd backend; .venv\Scripts\python -m pytest
```

```powershell
cd frontend; npm run typecheck; npm test
```

The backend tests use SQLite and in-memory events. Set `TEST_DATABASE_URL` and `TEST_REDIS_URL` to also run them against PostgreSQL and Redis.

## What to know before relying on it

- **No sign-in.** Anyone who can reach the server can control games and spend your model budget. Both servers listen only on your own computer by default.
- **The built-in reasoner is not a language model.** It scores concrete options from what an agent knows, needs and is like. Its decisions are not scripted, but they are rules. Choose a provider for model-driven agents.
- **Checked live with Ollama only.** The Claude and OpenAI connections are covered by tests with stand-in clients, but have not been run against the real services.
- **The Docker images have not been built yet.** The computer this was written on has no Docker. Their steps were checked separately: a clean install from the pinned versions, and the dashboard's standalone server.
- **One server process.** It owns the running games. Redis passes live updates to viewers but does not spread games over several servers.
- **No database migrations.** Tables are created at first start. A later change to them needs a new database or a manual change.

More detail: [how it works](docs/architecture.md), [choices and trade-offs](docs/decisions.md).
