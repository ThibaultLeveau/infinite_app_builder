"""Read-only presentation of persisted development jobs; never schedules work."""

from devloop.workflow.development_contracts import DevelopmentSnapshot

STAGES = {
    "snapshot": "Read repository",
    "plan": "Plan the change",
    "analyse": "Analyse the objective",
    "issue": "Create issue",
    "branch": "Create branch",
    "partition": "Assign work",
    "develop": "Build the change",
    "verify": "Run isolated checks",
    "review": "Review the candidate",
    "publish": "Open pull request",
    "merge": "Merge after checks",
    "deploy": "Deploy and verify",
}
PHASES = (
    ("plan", "Plan & scope", "search", ("snapshot", "plan", "analyse")),
    ("prepare", "Prepare", "workflow", ("issue", "branch", "partition")),
    ("develop", "Develop", "codex", ("develop",)),
    ("verify", "Verify & review", "check", ("verify", "review")),
    ("release", "Release", "project", ("publish", "merge", "deploy")),
)
LABELS = {
    "pending": "Not started",
    "queued": "Queued",
    "running": "Running",
    "reaping": "Finishing cleanup",
    "succeeded": "Complete",
    "attention": "Needs attention",
    "failed": "Changes needed",
    "cancelled": "Cancelled",
    "paused": "Paused",
    "unreached": "Not reached",
    "skipped": "Not required",
}


def combined_state(states):
    for state in ("attention", "failed", "reaping", "running", "paused", "queued", "cancelled"):
        if state in states:
            return state
    if all(state in ("succeeded", "skipped") for state in states):
        return "succeeded"
    return "unreached" if "unreached" in states else "pending"


def development_graph(snapshot: DevelopmentSnapshot, cycle_number: int | None = None):
    cycle = next((c for c in snapshot.cycles if c.number == cycle_number), None)
    cycle = cycle or next(iter(snapshot.cycles), None)
    current = bool(cycle and snapshot.cycles and cycle.id == snapshot.cycles[0].id)
    paused = bool(current and snapshot.loop and snapshot.loop.state == "paused")
    stages = {}
    for name, title in STAGES.items():
        jobs = [job for job in cycle.jobs if job.stage == name] if cycle else []
        # A new revision invalidates downstream passes. Earlier scope/branch work
        # remains valid; all old jobs stay inspectable in the history below.
        latest = jobs
        if name in ("partition", "develop", "verify", "review", "publish", "merge", "deploy"):
            latest = [job for job in jobs if job.batch == cycle.iteration] if cycle else []
        if name != "develop":
            latest = latest[-1:]
        state = combined_state([job.state for job in latest]) if latest else "pending"
        if name == "partition" and cycle and not jobs:
            if cycle.context.get("parallel_developers", 1) == 1:
                state = "skipped"
        if state == "succeeded" and name in ("verify", "review"):
            if cycle.context.get(name, {}).get("passed") is False:
                state = "failed"
        if cycle and cycle.state == "attention" and cycle.stage == name:
            state = "attention" if state != "failed" else state
        if state == "queued" and paused:
            state = "paused"
        if state == "pending" and cycle and cycle.state != "running":
            state = "unreached"
        stages[name] = dict(key=name, title=title, state=state, label=LABELS[state], jobs=latest)

    columns = []
    nodes = []
    for key, title, icon, names in PHASES:
        steps = [stages[name] for name in names]
        jobs = [job for job in cycle.jobs if job.stage in names] if cycle else []
        state = combined_state([step["state"] for step in steps])
        subtitle = next(
            (s["title"] for s in steps if s["state"] not in ("succeeded", "skipped")),
            "All stages complete",
        )
        phase_nodes = [
            dict(
                key=key,
                title=title,
                icon=icon,
                state=state,
                subtitle=subtitle,
                steps=steps,
                jobs=jobs,
            )
        ]
        if key == "develop" and stages["develop"]["jobs"]:
            phase_nodes = []
            for index, job in enumerate(stages["develop"]["jobs"], 1):
                job_state = "paused" if paused and job.state == "queued" else job.state
                phase_nodes.append(
                    dict(
                        key=f"develop-{job.id}",
                        title=job.task.get("title") or "Build the change",
                        icon=icon,
                        state=job_state,
                        subtitle=f"Developer {index}"
                        if len(stages["develop"]["jobs"]) > 1
                        else "Developer",
                        steps=[dict(stages["develop"], state=job_state, label=LABELS[job_state])],
                        jobs=[job],
                        task=job.task,
                    )
                )
        for node in phase_nodes:
            node["phase"] = key
            node["label"] = LABELS[node["state"]]
        nodes.extend(phase_nodes)
        columns.append(dict(key=key, title=title, nodes=phase_nodes, state=state))

    active = next(
        (
            n
            for state in ("running", "attention", "failed", "reaping", "queued", "paused")
            for n in nodes
            if n["state"] == state
        ),
        next(
            (
                n
                for n in nodes
                if cycle and cycle.stage in next(p[3] for p in PHASES if p[0] == n["phase"])
            ),
            nodes[0],
        ),
    )
    running = sum(job.state == "running" for job in cycle.jobs) if cycle else 0
    animate = bool(
        cycle
        and current
        and cycle.state == "running"
        and snapshot.loop
        and snapshot.loop.state == "running"
        and running
    )
    completed = sum(s["state"] == "succeeded" for s in stages.values())
    total = sum(s["state"] != "skipped" for s in stages.values())
    correction = cycle.context.get("correction") if cycle else None
    if cycle and not correction:
        review = cycle.context.get("review", {})
        verify = cycle.context.get("verify", {})
        if review.get("passed") is False:
            correction = {
                "summary": "Review has unresolved blockers.",
                "findings": review.get("findings", []),
            }
        elif verify.get("passed") is False:
            correction = {
                "summary": "Candidate checks failed.",
                "findings": [
                    f"{check.get('name', 'Check')}: {check.get('output', '')}"[:2000]
                    for check in verify.get("checks", [])
                    if check.get("exit_code") != 0
                ][:20],
            }
    delivery = "Release in preparation"
    if cycle:
        if cycle.state == "succeeded":
            delivery = "Release deployed"
        elif cycle.state == "idle":
            delivery = "No change selected"
        elif cycle.state == "cancelled":
            delivery = "Cycle stopped without a release"
        elif cycle.state == "attention":
            delivery = "Release needs attention"
        elif correction:
            delivery = "Correcting this release"
        elif cycle.stage in ("publish", "merge", "deploy"):
            delivery = "Release in progress"
    return dict(
        delivery=delivery,
        correction=correction,
        cycle=cycle,
        columns=columns,
        nodes=nodes,
        active=active["key"],
        completed=completed,
        total=total,
        animate=animate,
        running=running,
        latest=cycle_number is None,
        labels=LABELS,
    )
