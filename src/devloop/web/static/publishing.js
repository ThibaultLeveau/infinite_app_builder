(() => {
  const view = document.querySelector('[data-publication]');
  if (!view || view.dataset.publicationPending !== 'true') return;
  const status = view.querySelector('[data-publication-status]');
  async function poll() {
    try {
      const response = await fetch(`/api/v1/github/publications/${view.dataset.publication}`, {cache:'no-store'});
      if (!response.ok) throw new Error('unavailable');
      const value = await response.json();
      if (String(value.version) !== view.dataset.publicationVersion) { location.reload(); return; }
      status.textContent = '';
    } catch (_) { status.textContent = 'Updates disconnected. Retrying automatically…'; }
    setTimeout(poll, 2000);
  }
  setTimeout(poll, 2000);
})();
