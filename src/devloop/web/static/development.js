(() => {
  const region = document.getElementById('development-progress');
  const connection = document.getElementById('development-connection');
  if (!region || !connection) return;
  const reducedMotion = matchMedia('(prefers-reduced-motion: reduce)');
  let cycleMode = new URL(location.href).searchParams.get('cycle') || '0';
  let selected = null;
  let shownCycle = null;
  let follow = true;
  let motion = !reducedMotion.matches;
  let controller;
  let requestId = 0;
  let busy = false;
  let drawing = false;
  const svgNS = 'http://www.w3.org/2000/svg';

  function signal(state, message) {
    region.dataset.connection = state;
    connection.dataset.state = state;
    if (connection.textContent !== message) connection.textContent = message;
  }

  // Keep the actual nodes: focus, disclosures, scroll positions and animations
  // survive a refresh. IDs also retain job identity as parallel work expands.
  function sync(current, incoming) {
    if (current.nodeType !== incoming.nodeType || current.nodeName !== incoming.nodeName ||
        (current.nodeType === 1 && current.id !== incoming.id)) {
      current.replaceWith(incoming.cloneNode(true));
      return;
    }
    if (current.nodeType !== 1) {
      if (current.nodeValue !== incoming.nodeValue) current.nodeValue = incoming.nodeValue;
      return;
    }
    if (current.id === 'development-wires') return;
    for (const attr of [...current.attributes]) {
      if (current.tagName === 'DETAILS' && attr.name === 'open') continue;
      if (!incoming.hasAttribute(attr.name)) current.removeAttribute(attr.name);
    }
    for (const attr of incoming.attributes) {
      if (current.tagName === 'DETAILS' && attr.name === 'open') continue;
      if (current.getAttribute(attr.name) !== attr.value) current.setAttribute(attr.name, attr.value);
    }
    const keyed = new Map([...current.children].filter(el => el.id).map(el => [el.id, el]));
    let cursor = current.firstChild;
    for (const child of incoming.childNodes) {
      const match = child.nodeType === 1 && child.id ? keyed.get(child.id) : cursor;
      if (match) {
        if (match !== cursor) current.insertBefore(match, cursor);
        const next = match.nextSibling;
        sync(match, child);
        cursor = next;
      } else {
        current.insertBefore(child.cloneNode(true), cursor);
      }
    }
    while (cursor) { const next = cursor.nextSibling; cursor.remove(); cursor = next; }
  }

  function enhance() {
    const snapshot = region.querySelector('[data-development-snapshot]');
    if (!snapshot) return;
    if (shownCycle !== snapshot.dataset.cycle) {
      shownCycle = snapshot.dataset.cycle;
      selected = null;
      follow = true;
    }
    const nodes = [...region.querySelectorAll('[data-node]')];
    if (follow || !nodes.some(node => node.dataset.node === selected)) {
      selected = snapshot.dataset.activeNode;
    }
    for (const node of nodes) {
      if (node.dataset.node === selected) node.setAttribute('aria-current', 'true');
      else node.removeAttribute('aria-current');
    }
    for (const panel of region.querySelectorAll('[data-detail]')) {
      // Do not hide an inspector while the operator is using its controls.
      if (panel.contains(document.activeElement) && panel.dataset.detail !== selected) {
        selected = panel.dataset.detail;
        follow = false;
        return enhance();
      }
      panel.hidden = panel.dataset.detail !== selected;
    }
    region.querySelector('[data-graph-tools]').hidden = false;
    region.querySelector('#development-follow').setAttribute('aria-pressed', String(follow));
    const motionControl = region.querySelector('#development-motion');
    motionControl.checked = motion && !reducedMotion.matches;
    motionControl.disabled = reducedMotion.matches;
    motionControl.title = reducedMotion.matches ? 'Your system requests reduced motion.' : '';
    region.dataset.motion = motionControl.checked ? 'on' : 'off';
    const picker = region.querySelector('#development-cycle');
    if (picker) picker.value = cycleMode;
    const submit = region.querySelector('[data-cycle-submit]');
    if (submit) submit.hidden = true;
    drawSoon();
  }

  function wirePath(from, to, canvas, vertical, lastDeveloper) {
    const a = from.getBoundingClientRect();
    const b = to.getBoundingClientRect();
    const left = canvas.left;
    const top = canvas.top;
    if (!vertical) {
      const x1 = a.right - left, y1 = a.top + a.height / 2 - top;
      const x2 = b.left - left, y2 = b.top + b.height / 2 - top;
      const middle = (x1 + x2) / 2;
      return `M${x1},${y1} C${middle},${y1} ${middle},${y2} ${x2},${y2}`;
    }
    const x1 = a.left + a.width / 2 - left, y1 = a.bottom - top;
    const x2 = b.left + b.width / 2 - left, y2 = b.top - top;
    if (to.dataset.phase === 'develop') {
      const rail = b.left - left - 9, entry = b.top + b.height / 2 - top;
      return `M${x1},${y1} V${y1 + 12} Q${x1},${y1 + 20} ${x1 - 8},${y1 + 20} H${rail + 8} Q${rail},${y1 + 20} ${rail},${y1 + 28} V${entry - 6} Q${rail},${entry} ${rail + 6},${entry} H${b.left - left}`;
    }
    if (from.dataset.phase === 'develop') {
      const rail = a.right - left + 9, exit = a.top + a.height / 2 - top;
      const bottom = lastDeveloper.bottom - top + 18;
      return `M${a.right - left},${exit} H${rail - 6} Q${rail},${exit} ${rail},${exit + 6} V${bottom - 6} Q${rail},${bottom} ${rail - 6},${bottom} H${x2 + 8} Q${x2},${bottom} ${x2},${bottom + 8} V${y2}`;
    }
    return `M${x1},${y1} C${x1},${(y1+y2)/2} ${x2},${(y1+y2)/2} ${x2},${y2}`;
  }

  function draw() {
    drawing = false;
    const canvas = region.querySelector('#development-canvas');
    const wires = region.querySelector('#development-wires');
    if (!canvas || !wires) return;
    const bounds = canvas.getBoundingClientRect();
    const columns = [...canvas.querySelectorAll('.development-column')];
    const vertical = getComputedStyle(canvas).gridTemplateColumns.split(' ').length === 1;
    const developerNodes = columns[2].querySelectorAll('[data-node]');
    const lastDeveloper = developerNodes[developerNodes.length - 1].getBoundingClientRect();
    const retained = new Set();
    for (let i = 0; i < columns.length - 1; i++) {
      for (const from of columns[i].querySelectorAll('[data-node]')) {
        for (const to of columns[i+1].querySelectorAll('[data-node]')) {
          const key = `${from.dataset.node}-${to.dataset.node}`;
          const state = to.dataset.state;
          const path = wirePath(from, to, bounds, vertical, lastDeveloper);
          for (const kind of ['base', 'signal']) {
            if (kind === 'signal' && state !== 'running') continue;
            const id = `wire-${kind}-${key}`;
            retained.add(id);
            let line = document.getElementById(id);
            if (!line) {
              line = document.createElementNS(svgNS, 'path');
              line.id = id;
              line.setAttribute('class', kind === 'base' ? 'development-wire' : 'development-wire-signal');
              wires.append(line);
            }
            line.setAttribute('d', path);
            line.dataset.state = state;
          }
        }
      }
    }
    for (const path of [...wires.children]) if (!retained.has(path.id)) path.remove();
  }
  function drawSoon() {
    if (!drawing) { drawing = true; requestAnimationFrame(draw); }
  }

  async function refresh(force = false) {
    if (document.hidden || (busy && !force)) return;
    controller?.abort();
    controller = new AbortController();
    const ownController = controller;
    const ownId = ++requestId;
    const url = new URL(region.dataset.progressUrl, location.href);
    if (cycleMode !== '0') url.searchParams.set('cycle', cycleMode);
    busy = true;
    const timeout = setTimeout(() => ownController.abort(), 10000);
    try {
      const response = await fetch(url, {credentials: 'same-origin', cache: 'no-store', signal: ownController.signal});
      if (!response.ok || !response.headers.get('content-type')?.includes('text/html')) throw new Error('Unavailable snapshot');
      const template = document.createElement('template');
      template.innerHTML = await response.text();
      const incoming = template.content.querySelector('[data-development-snapshot]');
      if (!incoming) throw new Error('Invalid snapshot');
      if (ownId !== requestId) return;
      const previousFocus = document.activeElement;
      sync(region.querySelector('[data-development-snapshot]'), incoming);
      enhance();
      if (previousFocus !== document.body && !previousFocus.isConnected) {
        region.querySelector(`[data-node="${selected}"]`)?.focus({preventScroll:true});
      }
      signal(document.hidden ? 'saved' : 'live', document.hidden ? 'Updates paused while away' : 'Live updates · every 3s');
    } catch (error) {
      if (ownId === requestId && !document.hidden) signal('stale', 'Connection lost · showing last update');
    } finally {
      clearTimeout(timeout);
      if (ownId === requestId) busy = false;
    }
  }

  region.addEventListener('click', event => {
    const node = event.target.closest('[data-node]');
    if (node) {
      event.preventDefault();
      selected = node.dataset.node;
      follow = false;
      enhance();
    }
    if (event.target.closest('#development-follow')) { follow = true; enhance(); }
    if (event.target.closest('#development-refresh')) { event.preventDefault(); refresh(true); }
  });
  region.addEventListener('keydown', event => {
    const node = event.target.closest('[data-node]');
    if (!node) return;
    if (event.key === ' ') { event.preventDefault(); node.click(); }
    if (!['ArrowRight', 'ArrowDown', 'ArrowLeft', 'ArrowUp', 'Home', 'End'].includes(event.key)) return;
    event.preventDefault();
    const nodes = [...region.querySelectorAll('[data-node]')];
    let index = nodes.indexOf(node) + (['ArrowLeft', 'ArrowUp'].includes(event.key) ? -1 : 1);
    if (event.key === 'Home') index = 0;
    if (event.key === 'End') index = nodes.length - 1;
    nodes[Math.max(0, Math.min(index, nodes.length - 1))].focus();
  });
  region.addEventListener('change', event => {
    if (event.target.id === 'development-motion') { motion = event.target.checked; enhance(); }
    if (event.target.id === 'development-cycle') {
      cycleMode = event.target.value;
      const url = new URL(location.href);
      if (cycleMode !== '0') url.searchParams.set('cycle', cycleMode);
      else url.searchParams.delete('cycle');
      history.replaceState(null, '', url);
      signal('saved', 'Loading cycle…');
      refresh(true);
    }
  });
  reducedMotion.addEventListener('change', enhance);
  document.addEventListener('visibilitychange', () => {
    if (document.hidden) signal('saved', 'Updates paused while away');
    else refresh(true);
  });
  window.addEventListener('offline', () => signal('stale', 'Connection lost · showing last update'));
  window.addEventListener('online', () => refresh(true));
  new ResizeObserver(drawSoon).observe(region);
  enhance();
  refresh();
  setInterval(refresh, 3000);
})();
