# Choices and trade-offs

## Agent framework: LangGraph for thinking, our own code for the population

The brief asked to compare three frameworks. What decided it is that agents here are created while the game runs, by other agents, at a price, under limits, and can later leave whoever created them.

| | What it offers | Why it does or does not fit |
|---|---|---|
| CrewAI | Crews of role-playing agents that work through tasks | A crew and its process are laid out before it starts. Agents that hire, split off or change sides mid-run would work against its design. |
| OpenAI Agents SDK | Handoffs, and agents used as tools | Good for passing a conversation along. It has no notion of a lasting population with energy, stores and rivalries, and it leans toward one provider. |
| LangGraph | Explicit state graphs with branches and loops | Fits one agent's reasoning well: weigh, ask a model, retry with the reason, fall back. **Used for that.** |

None of them handles the part this project is about, which is who may create whom, what it costs, and what happens to the group afterwards. That lives in `engine/lifecycle.py` and `engine/teams.py`, where it can be limited, undone and tested.

## Other choices

- **Two reasoners behind one interface.** The built-in one makes games free, offline, fast (about 35 ms a turn) and exactly repeatable, so tests can rely on it. A language model gives richer choices but costs money and never repeats exactly. Both see the same observation and pass the same checks.
- **Only some agents ask the model each turn.** Asking for all 36 every turn would mean up to 6,480 calls in a full game. The four with most at stake ask, and others get their turn as they wait.
- **Everyone decides at once.** It is fair, and lets model calls run in parallel. The price is that two agents may reach for the same thing, and the engine has to refuse one.
- **State in memory, saved as it goes.** One process owns a game, so turns need no locks in the database. The price is that a single game cannot be spread over several servers.
- **SQLite by default, PostgreSQL in Docker.** The same code and tests cover both.
- **One saved picture per turn, about 11 KB.** Replay can jump to any turn at once instead of recalculating, which would be impossible with a language model.
- **The online version is a recording.** The server has no sign-in and could spend a model budget, so it should not be public. A recording costs nothing to host and shows everything except the controls.
- **Warriors are sculpted in code.** There are no model files to license or download, and every tool and trait can show on the figure. The price is a painted-miniature look, not photographic people.
- **Alliances may win together.** Otherwise cooperation would never pay in the end. Alliances are limited to three organizations, so rivals remain.

## Not included

- Accounts and permissions
- Running one game over several servers
- Database migrations
- Search over long-term memory. Agents keep recent episodes, trust in others and lessons learned, within fixed sizes.
- Model-written plans over many turns. A model picks the next step, and an agent's intention and objectives carry over between turns.
- Deleting a game from the dashboard. The API can do it (`DELETE /api/games/{id}`).
- Hosting for the game server. Only the recording is online.

## Possible next steps

1. Build the Docker images, and do it in continuous integration too.
2. Play full games with Claude, then compare cost and behaviour with the built-in reasoner.
3. Add sign-in and spending limits per person before anyone else can reach the server.
4. Let agents write longer plans and search older memories.
5. More scenarios. Goals, founders and events are already data in `domain/rules.py` and `engine/environment.py`.
