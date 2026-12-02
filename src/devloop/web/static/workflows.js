/* Transient graph presentation only. PostgreSQL owns all workflow state. */
(() => {
  const source = document.querySelector("#workflow-snapshot");
  if (!source) return;
  let snapshot = JSON.parse(source.textContent);
  let cursor = snapshot.cursor,
    selected = null,
    scale = 1,
    graphWidth = 0,
    graphHeight = 0;
  let detailSignature = "",
    graphSignature = "",
    follow = true,
    lastActive = null;
  const buttons = new Map(),
    events = new Map(snapshot.events.map((event) => [event.sequence, event]));
  const viewport = document.querySelector("#graph-viewport");
  const canvas = document.querySelector("#graph-canvas");
  const size = document.querySelector("#graph-size");
  const lines = document.querySelector("#graph-lines");
  const nodes = document.querySelector("#graph-nodes");
  const detail = document.querySelector("#node-detail");
  const controls = document.querySelector("[data-graph-tools]");
  const states = {
    pending: "Queued",
    running: "Running",
    succeeded: "Passed",
    failed: "Failed",
    skipped: "Superseded",
    cancelled: "Cancelled",
  };
  const roles = {
    planner: "Planner",
    developer: "Developer",
    verify: "Verification",
    reviewer: "Reviewer",
    integrate: "Integration",
    user: "User agent",
    publish: "Publisher",
  };
  const utc = (value) => new Date(value).toISOString().slice(11, 19);
  function element(tag, text, className) {
    const node = document.createElement(tag);
    if (text !== undefined) node.textContent = text;
    if (className) node.className = className;
    return node;
  }
  function svg(tag, attributes) {
    const node = document.createElementNS("http://www.w3.org/2000/svg", tag);
    Object.entries(attributes).forEach(([key, value]) =>
      node.setAttribute(key, value),
    );
    return node;
  }
  function setZoom(value) {
    scale = Math.max(0.03, Math.min(1.6, value));
    canvas.style.transform = `scale(${scale})`;
    size.style.width = `${graphWidth * scale}px`;
    size.style.height = `${graphHeight * scale}px`;
    document.querySelector("#graph-zoom").textContent =
      `${Math.round(scale * 100)}%`;
  }
  function focusNode(key, move = true) {
    selected = key;
    for (const [identity, button] of buttons)
      button.setAttribute("aria-pressed", String(identity === selected));
    renderDetail();
    if (move) {
      const button = buttons.get(key);
      if (button)
        viewport.scrollTo({
          left:
            parseFloat(button.style.left) * scale -
            viewport.clientWidth / 2 +
            95 * scale,
          top:
            parseFloat(button.style.top) * scale -
            viewport.clientHeight / 2 +
            56 * scale,
          behavior: "auto",
        });
    }
  }
  const followLabel = element("label", undefined, "graph-follow");
  const followInput = element("input");
  followInput.type = "checkbox";
  followInput.checked = true;
  followInput.addEventListener("change", () => {
    follow = followInput.checked;
    lastActive = null;
    render();
  });
  followLabel.append(followInput, document.createTextNode("Follow activity"));
  controls.prepend(followLabel);
  detail.addEventListener("focusin", () => {
    follow = false;
    followInput.checked = false;
  });
  controls.hidden = false;
  viewport.hidden = false;
  document
    .querySelector('[data-zoom="in"]')
    .addEventListener("click", () => setZoom(scale + 0.1));
  document
    .querySelector('[data-zoom="out"]')
    .addEventListener("click", () => setZoom(scale - 0.1));
  document.querySelector("[data-fit]").addEventListener("click", () => {
    setZoom(
      Math.min(
        viewport.clientWidth / graphWidth,
        viewport.clientHeight / graphHeight,
      ),
    );
    viewport.scrollTo(0, 0);
    follow = false;
    followInput.checked = false;
  });
  document.querySelector("[data-reset]").addEventListener("click", () => {
    setZoom(1);
    focusNode(selected);
  });
  let drag = null;
  viewport.addEventListener("pointerdown", (event) => {
    if (event.target.closest("button") || event.pointerType === "touch") return;
    follow = false;
    followInput.checked = false;
    drag = {
      x: event.clientX,
      y: event.clientY,
      left: viewport.scrollLeft,
      top: viewport.scrollTop,
    };
    viewport.setPointerCapture(event.pointerId);
  });
  viewport.addEventListener("pointermove", (event) => {
    if (drag) {
      viewport.scrollLeft = drag.left + drag.x - event.clientX;
      viewport.scrollTop = drag.top + drag.y - event.clientY;
    }
  });
  viewport.addEventListener("pointerup", () => {
    drag = null;
  });
  viewport.addEventListener("pointercancel", () => {
    drag = null;
  });

  function renderGraph() {
    const signature = JSON.stringify([
      snapshot.nodes.map((n) => [n.key, n.state, n.iteration, n.attempt_count]),
      snapshot.edges,
    ]);
    if (signature === graphSignature) return;
    graphSignature = signature;
    const levels = new Map(snapshot.nodes.map((n) => [n.key, 0]));
    for (let pass = 0; pass < snapshot.nodes.length; pass++) {
      let changed = false;
      for (const edge of snapshot.edges) {
        const depth = (levels.get(edge.source) || 0) + 1;
        if (depth > (levels.get(edge.target) || 0)) {
          levels.set(edge.target, depth);
          changed = true;
        }
      }
      if (!changed) break;
    }
    const iterations = Math.max(1, ...snapshot.nodes.map((n) => n.iteration));
    const lanes = Math.max(1, ...snapshot.nodes.map((n) => n.lane + 1));
    graphWidth = Math.max(460, (Math.max(...levels.values()) + 1) * 236 + 48);
    graphHeight = Math.max(340, lanes * iterations * 160 + 90);
    canvas.style.width = `${graphWidth}px`;
    canvas.style.height = `${graphHeight}px`;
    lines.setAttribute("width", graphWidth);
    lines.setAttribute("height", graphHeight);
    lines.replaceChildren();
    // A restrained local SVG grid makes panning legible without external assets.
    const defs = svg("defs", {}),
      pattern = svg("pattern", {
        id: "workflow-grid",
        width: 24,
        height: 24,
        patternUnits: "userSpaceOnUse",
      });
    pattern.append(svg("circle", { cx: 1, cy: 1, r: 0.7, fill: "#e5e7eb" }));
    defs.append(pattern);
    lines.append(
      defs,
      svg("rect", {
        width: "100%",
        height: "100%",
        fill: "url(#workflow-grid)",
      }),
    );
    const positions = new Map();
    for (const node of snapshot.nodes) {
      const x = 24 + (levels.get(node.key) || 0) * 236;
      const y = node.task_key
        ? 44 + (node.lane * iterations + node.iteration - 1) * 160
        : graphHeight / 2 - 56;
      positions.set(node.key, { x, y });
      let button = buttons.get(node.key);
      if (!button) {
        button = element("button");
        button.type = "button";
        button.append(
          element("span", undefined, "node-top"),
          element("span", undefined, "node-title"),
          element("span", undefined, "node-bottom"),
        );
        button.children[0].append(
          element("span", undefined, "node-role"),
          element("span"),
        );
        button.addEventListener("click", () => {
          follow = false;
          followInput.checked = false;
          focusNode(node.key, false);
        });
        button.addEventListener("keydown", (event) => {
          if (!["ArrowLeft", "ArrowRight"].includes(event.key)) return;
          event.preventDefault();
          const all = [...buttons.keys()],
            index = all.indexOf(node.key);
          buttons
            .get(
              all[
                Math.max(
                  0,
                  Math.min(
                    all.length - 1,
                    index + (event.key === "ArrowRight" ? 1 : -1),
                  ),
                )
              ],
            )
            ?.focus();
        });
        buttons.set(node.key, button);
        nodes.append(button);
      }
      button.className = `graph-node state-${node.state}`;
      button.style.left = `${x}px`;
      button.style.top = `${y}px`;
      button.children[0].children[0].textContent =
        roles[node.role] || node.role;
      button.children[0].children[1].textContent = node.task_key
        ? `I${node.iteration}`
        : "";
      button.children[1].textContent = node.title;
      button.children[2].textContent = `${states[node.state] || node.state}${node.attempt_count ? ` · attempt ${node.attempt_count}` : ""}`;
      button.setAttribute(
        "aria-label",
        `${node.title}, ${roles[node.role]}, iteration ${node.iteration}, ${states[node.state] || node.state}`,
      );
      button.setAttribute("aria-pressed", String(node.key === selected));
    }
    const byKey = new Map(snapshot.nodes.map((n) => [n.key, n]));
    for (const edge of snapshot.edges) {
      const a = positions.get(edge.source),
        b = positions.get(edge.target);
      if (!a || !b) continue;
      const x1 = a.x + 190,
        y1 = a.y + 56,
        x2 = b.x,
        y2 = b.y + 56;
      const target = byKey.get(edge.target),
        sourceNode = byKey.get(edge.source);
      const state =
        edge.kind === "revision"
          ? "revision"
          : target.state === "running"
            ? "active"
            : sourceNode.state === "succeeded"
              ? "passed"
              : "";
      lines.append(
        svg("path", {
          d: `M${x1} ${y1} C${x1 + 32} ${y1},${x2 - 32} ${y2},${x2} ${y2}`,
          class: `flow-edge ${state}`,
        }),
      );
      if (edge.kind === "revision") {
        const label = svg("text", {
          x: x1 + 5,
          y: (y1 + y2) / 2 - 8,
          class: "edge-label",
        });
        label.textContent = "revise";
        lines.append(label);
      }
    }
    setZoom(scale);
    document.querySelector("#iteration-summary").textContent =
      `${iterations} iteration${iterations === 1 ? "" : "s"} · ${snapshot.nodes.length} steps`;
    const list = document.querySelector("#step-list");
    const focusedKey = list.contains(document.activeElement)
      ? document.activeElement.dataset.key
      : null;
    list.replaceChildren();
    const ordered = [...snapshot.nodes].sort(
      (a, b) =>
        levels.get(a.key) - levels.get(b.key) ||
        a.lane - b.lane ||
        a.key.localeCompare(b.key),
    );
    for (const node of ordered) {
      const button = element("button", undefined, "step-select");
      button.type = "button";
      button.dataset.key = node.key;
      button.append(
        element("span", `${node.title} · iteration ${node.iteration}`),
        element("span", states[node.state] || node.state),
      );
      button.addEventListener("click", () => {
        follow = false;
        followInput.checked = false;
        focusNode(node.key);
        document
          .querySelector("#inspector-heading")
          .scrollIntoView({ block: "start" });
      });
      list.append(button);
      if (focusedKey === node.key) button.focus({ preventScroll: true });
    }
  }
  function evidence(title, output, failed = false, open = false) {
    const box = element(
      "details",
      undefined,
      `evidence-check${failed ? " failed" : ""}`,
    );
    box.open = open;
    box.append(element("summary", title), element("pre", output));
    detail.append(box);
  }
  function renderDetail() {
    const node = snapshot.nodes.find((n) => n.key === selected);
    if (!node) return;
    const attempts = snapshot.attempts.filter((a) => a.node_key === selected);
    const signature = JSON.stringify([
      node,
      attempts.map((a) => [a.id, a.state, a.finished_at]),
    ]);
    if (signature === detailSignature) return;
    detailSignature = signature;
    document.querySelector("#inspector-role").textContent = roles[node.role];
    detail.replaceChildren(
      element("h3", node.title),
      element(
        "p",
        `Iteration ${node.iteration} · ${states[node.state] || node.state}`,
        "muted",
      ),
    );
    if (attempts.length) {
      const list = element("ol", undefined, "attempt-history");
      for (const a of attempts)
        list.append(
          element(
            "li",
            `Attempt ${a.generation} · ${a.state} · started ${utc(a.created_at)} UTC${a.reason ? ` · ${a.reason}` : ""}`,
          ),
        );
      detail.append(list);
    }
    const output = node.output;
    if (!output) {
      detail.append(
        element(
          "p",
          node.state === "pending"
            ? "Waiting for dependencies and an available execution slot."
            : node.state === "running"
              ? "The isolated job is running. Evidence appears when the result is committed."
              : "No accepted output for this step.",
          "muted",
        ),
      );
      return;
    }
    detail.append(element("p", output.summary));
    if (output.agent?.summary)
      detail.append(element("p", output.agent.summary));
    for (const finding of output.agent?.findings || [])
      detail.append(
        element(
          "p",
          `${finding.title}: ${finding.evidence} ${finding.requested_change}`,
        ),
      );
    for (const check of output.checks || [])
      evidence(
        `${check.exit_code === 0 ? "PASS" : "FAIL"} · ${check.name}`,
        check.output,
        check.exit_code !== 0,
        check.exit_code !== 0,
      );
    for (const check of output.baseline_checks || [])
      evidence(
        `Baseline · exit ${check.exit_code} · ${check.name}`,
        check.output,
      );
    if (output.diff) evidence("Inspect the real Git diff", output.diff);
    if (output.commit_sha)
      detail.append(
        element("p", `Git commit ${output.commit_sha}`, "field-hint"),
      );
    if (node.role === "publish" && snapshot.publication)
      detail.append(
        element(
          "p",
          `Simulated branch publication: ${snapshot.publication.branch}. No GitHub URL exists for this fixture.`,
          "field-hint",
        ),
      );
  }
  function renderEvents() {
    for (const event of snapshot.events) events.set(event.sequence, event);
    const sorted = [...events.values()]
      .sort((a, b) => b.sequence - a.sequence)
      .slice(0, 200);
    const list = document.querySelector("#event-list");
    list.replaceChildren();
    for (const event of sorted) {
      const item = element("li");
      item.dataset.sequence = event.sequence;
      const stamp = element("time", utc(event.created_at));
      stamp.dateTime = event.created_at;
      item.append(stamp, element("span", event.message));
      list.append(item);
    }
    events.clear();
    sorted.forEach((event) => events.set(event.sequence, event));
    document.querySelector("#event-count").textContent =
      `${snapshot.run.sequence} events`;
  }
  function render() {
    const run = snapshot.run;
    const badge = document.querySelector("#run-state");
    badge.textContent = run.state[0].toUpperCase() + run.state.slice(1);
    badge.className = `state-badge state-${run.state}`;
    document.querySelector("#runner-state").textContent = snapshot.capacity
      .runner_online
      ? "Runner online"
      : "Runner unavailable";
    document.querySelector("#metric-capacity").textContent =
      `${snapshot.capacity.occupied} / ${snapshot.capacity.maximum}`;
    document.querySelector("#metric-steps").textContent =
      `${snapshot.nodes.filter((n) => n.state === "succeeded").length} / ${snapshot.nodes.length}`;
    document.querySelector("#metric-budget").textContent =
      `${snapshot.attempts.length} / ${run.max_invocations}`;
    const reason = document.querySelector("#run-reason");
    reason.textContent = run.reason;
    reason.hidden = !run.reason;
    document.querySelectorAll("[data-control]").forEach((form) => {
      const action = form.dataset.control;
      form.hidden =
        action === "pause"
          ? !["queued", "running"].includes(run.state)
          : action === "resume"
            ? run.state !== "paused"
            : !["queued", "running", "paused"].includes(run.state);
      form.querySelector('[name="version"]').value = run.version;
    });
    renderGraph();
    renderEvents();
    const active = snapshot.nodes.find((n) => n.state === "running");
    if (follow && active && active.key !== lastActive) {
      lastActive = active.key;
      focusNode(active.key);
    } else if (!selected) focusNode(snapshot.nodes[0]?.key);
    else renderDetail();
  }
  render();
  let polling = false,
    timer;
  async function poll() {
    if (polling || document.hidden) return;
    polling = true;
    try {
      const response = await fetch(
        `/api/v1/runs/${snapshot.run.id}?after=${cursor}`,
        {
          headers: { Accept: "application/json" },
          cache: "no-store",
          signal: AbortSignal.timeout(10000),
        },
      );
      if (!response.ok) throw new Error("Unavailable");
      snapshot = await response.json();
      cursor = snapshot.cursor;
      document.body.classList.remove("disconnected");
      document.querySelector("#connection-state").textContent =
        `Live · updated ${utc(snapshot.server_time)} UTC`;
      render();
    } catch (_) {
      document.body.classList.add("disconnected");
      document.querySelector("#connection-state").textContent =
        "Disconnected · showing last saved state";
    } finally {
      polling = false;
      timer = setTimeout(poll, 1500);
    }
  }
  document.addEventListener("visibilitychange", () => {
    clearTimeout(timer);
    if (!document.hidden) poll();
  });
  window.addEventListener("pagehide", () => clearTimeout(timer));
  poll();
})();
