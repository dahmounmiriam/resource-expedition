"""Crediting work. Progress on tasks and objectives is measured here, never self-reported.

A contribution flows from the worker's task up through the chain of delegation, so
an agent that splits its task among others still sees its own task advance.
"""

from __future__ import annotations

from ..domain.enums import OPEN_TASK_STATES, EventType, GoalKind, Resource, TaskStatus
from ..domain.models import Agent, Goal, Message, Objective, Pos, Task, distance
from .context import TurnContext, fmt, put


def matches(goal: Goal, kind: GoalKind, resource: Resource | None, target: str | None, pos: Pos | None) -> bool:
    if goal.kind != kind:
        return False
    if goal.resource and goal.resource != resource:
        return False
    if goal.target_id and target and goal.target_id != target:
        return False
    return not (goal.region and pos and kind == GoalKind.EXPLORE and distance(goal.region, pos) > 7)


def deliver(ctx: TurnContext, message: Message, recipients: list[str]) -> None:
    for agent_id in recipients:
        agent = ctx.state.agents.get(agent_id)
        if agent and agent.alive and agent_id != message.sender:
            agent.inbox.append(message)
    ctx.messages += 1


def notify(ctx: TurnContext, sender: str, to: str, kind: str, text: str) -> None:
    """A structured direct message produced by a rule, such as a completion notice."""
    message = Message(
        id=ctx.state.next_id("m"), turn=ctx.state.turn, sender=sender, channel="direct", to=to, kind=kind, text=text
    )
    deliver(ctx, message, [to])
    ctx.emit(EventType.MESSAGE, text, sender, to, channel="direct", kind=kind)


def _advance_objective(ctx: TurnContext, owner: Agent, objective: Objective, amount: float) -> None:
    if objective.status != "open":
        return
    objective.progress = round(min(objective.goal.amount, objective.progress + amount), 2)
    if objective.progress >= objective.goal.amount - 1e-6:
        objective.status = "done"
        ctx.score(owner, 5 + 5 * objective.priority)
        ctx.emit(EventType.OBJECTIVE, f"{owner.name} achieved its objective: {objective.title}", owner.id,
                 objective=objective.title)
        ctx.feel(owner.id, "objective_done", f"I achieved: {objective.title}", value=1)


def finish_task(ctx: TurnContext, task: Task) -> None:
    state = ctx.state
    task.status = TaskStatus.COMPLETED
    task.closed_turn = state.turn
    worker, issuer = state.agents[task.assignee], state.agents[task.issuer]
    put(worker.inventory, task.escrow)
    paid, task.escrow = task.escrow, {}
    worker.metrics.tasks_completed += 1
    ctx.score(worker, ctx.rules.scoring.task_completed)
    team = state.teams.get(task.team_id or "")
    if team and team.active:
        team.tasks_completed += 1
    ctx.emit(EventType.TASK, f"{worker.name} completed “{task.title}” for {issuer.name}", worker.id, issuer.id,
             team=task.team_id, task=task.id, status=task.status, paid=paid)
    if issuer.alive:
        notify(ctx, worker.id, issuer.id, "report", f"Done: {task.title}.")
        ctx.feel(issuer.id, "delegate_delivered", f"{worker.name} completed {task.title}", worker.id, 1)
        credit(ctx, issuer, GoalKind.LEAD, 1)
    ctx.feel(worker.id, "task_rewarded" if paid else "task_done",
             f"I completed {task.title} and received {fmt(paid)}", issuer.id, sum(paid.values()))


def close_task(ctx: TurnContext, task: Task, status: TaskStatus, why: str) -> None:
    """End a task without success. Escrow goes back to the issuer, or to the worker if it is gone."""
    state = ctx.state
    if task.status not in OPEN_TASK_STATES:
        return
    was_active = task.status == TaskStatus.ACTIVE
    task.status = status
    task.closed_turn = state.turn
    worker, issuer = state.agents[task.assignee], state.agents[task.issuer]
    if task.escrow:
        holder = issuer if issuer.alive else worker if worker.alive else None
        if holder:
            put(holder.inventory, task.escrow)
        task.escrow = {}
    if status == TaskStatus.FAILED and was_active:
        worker.metrics.tasks_failed += 1
        team = state.teams.get(task.team_id or "")
        if team and team.active:
            team.tasks_failed += 1
        if issuer.alive:
            ctx.feel(issuer.id, "delegate_failed", f"{worker.name} did not finish {task.title}", worker.id, -1)
    ctx.emit(EventType.TASK, f"“{task.title}” {status.value}: {why}", worker.id, issuer.id, team=task.team_id,
             task=task.id, status=status)
    # Sub-delegated work under a closed task no longer serves anyone.
    for child in list(state.tasks.values()):
        if child.parent_task == task.id and child.status in OPEN_TASK_STATES:
            close_task(ctx, child, TaskStatus.CANCELLED, "the task it served was closed")


def _advance_task(ctx: TurnContext, task: Task, amount: float, seen: set[str]) -> None:
    if task.id in seen or task.status != TaskStatus.ACTIVE:
        return
    seen.add(task.id)
    task.progress = round(min(task.goal.amount, task.progress + amount), 2)
    issuer = ctx.state.agents[task.issuer]
    for objective in issuer.objectives:
        if objective.id == task.objective_id and objective.goal.kind == task.goal.kind:
            _advance_objective(ctx, issuer, objective, amount)
    parent = ctx.state.tasks.get(task.parent_task or "")
    if parent and parent.goal.kind == task.goal.kind:
        _advance_task(ctx, parent, amount, seen)
    if task.progress >= task.goal.amount - 1e-6:
        finish_task(ctx, task)


def credit(
    ctx: TurnContext,
    agent: Agent,
    kind: GoalKind,
    amount: float,
    resource: Resource | None = None,
    target: str | None = None,
    pos: Pos | None = None,
) -> None:
    """Record a measured contribution by an agent."""
    if amount <= 0:
        return
    state = ctx.state
    seen: set[str] = set()
    own = [t for t in state.tasks.values() if t.assignee == agent.id and t.status == TaskStatus.ACTIVE]
    for task in sorted(own, key=lambda t: (t.deadline, t.id)):
        if matches(task.goal, kind, resource, target, pos):
            _advance_task(ctx, task, amount, seen)
            break
    for objective in agent.objectives:
        if matches(objective.goal, kind, resource, target, pos):
            _advance_objective(ctx, agent, objective, amount)
            break
    team = state.teams.get(agent.team_id or "")
    visited: set[str] = set()
    while team and team.active and team.id not in visited:
        visited.add(team.id)
        objective = team.objective
        if objective and objective.status == "open" and matches(objective.goal, kind, resource, target, pos):
            objective.progress = round(min(objective.goal.amount, objective.progress + amount), 2)
            if objective.progress >= objective.goal.amount - 1e-6:
                objective.status = "done"
                ctx.emit(EventType.OBJECTIVE, f"{team.name} met its shared objective: {objective.title}",
                         team.leader, team=team.id, objective=objective.title)
                for member_id in team.members:
                    member = state.agents[member_id]
                    ctx.score(member, 4)
                    ctx.feel(member_id, "team_success", f"{team.name} met its objective", team.leader, 1)
        team = state.teams.get(team.parent_team or "")
