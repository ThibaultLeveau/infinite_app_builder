/* Server state only; polling never starts work. Preserve keyboard focus. */
(() => {
  const host = document.querySelector('[data-progress-url]');
  if (!host) return;
  const form = document.querySelector('[data-loop-switch]');
  const priority = document.querySelector('[data-loop-priority]');
  let savedPriority = priority.dataset.savedPriority;
  let busy = false;
  async function refresh() {
    if (busy || document.hidden) return;
    busy = true;
    try {
      const response = await fetch(host.dataset.progressUrl, {credentials: 'same-origin', signal: AbortSignal.timeout(10000)});
      if (!response.ok) throw new Error('unavailable');
      const documentCopy = new DOMParser().parseFromString(await response.text(), 'text/html');
      const next = documentCopy.querySelector('.goal-progress');
      if (!next) throw new Error('missing progress');
      if (!host.contains(document.activeElement)) host.replaceChildren(next);
      // Refresh pristine forms only. A draft keeps its version so a concurrent
      // save or consumption is reported as a conflict, never silently overwritten.
      if (priority.elements.priority.value === savedPriority) {
        savedPriority = next.querySelector('[data-pending-priority]').textContent;
        priority.elements.priority.value = savedPriority;
        priority.elements.version.value = next.dataset.version;
      }
      const enabled = next.dataset.enabled === 'true';
      form.elements.version.value = next.dataset.version;
      form.elements.enabled.value = String(!enabled);
      form.querySelector('button').textContent = enabled ? 'Arrêt' : 'Marche';
      host.removeAttribute('data-stale');
    } catch {
      host.dataset.stale = 'true';
    } finally { busy = false; }
  }
  setInterval(refresh, 2000);
  document.addEventListener('visibilitychange', refresh);
})();
