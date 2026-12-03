(() => {
  const root = document.querySelector('[data-connection-kind]');
  document.querySelectorAll('[data-copy]').forEach(button => {
    button.addEventListener('click', async () => {
      const text = document.getElementById(button.dataset.copy)?.textContent;
      try {
        await navigator.clipboard.writeText(text);
        button.textContent = 'Copied';
      } catch (_) {
        button.textContent = 'Select and copy the text above';
      }
    });
  });
  if (!root || root.dataset.connectionPending !== 'true') return;
  const status = root.querySelector('[data-poll-status]');
  async function poll() {
    try {
      const response = await fetch('/api/v1/connections', {cache: 'no-store'});
      if (!response.ok) throw new Error('unavailable');
      const snapshot = await response.json();
      const current = snapshot.connections.find(item => item.kind === root.dataset.connectionKind);
      if (current.version !== Number(root.dataset.connectionVersion)) {
        location.reload(); return;
      }
      if (root.dataset.hasChallenge !== 'true') {
        const challenge = await fetch(`/api/v1/connections/${root.dataset.connectionKind}/challenge`, {cache: 'no-store'});
        if (challenge.ok && Object.keys((await challenge.json()).data).length) {
          location.reload(); return;
        }
      }
      status.textContent = snapshot.service_available ? '' : 'Connection service unavailable. Waiting to reconnect…';
    } catch (_) {
      status.textContent = 'Updates disconnected. Retrying automatically…';
    }
    setTimeout(poll, 2000);
  }
  setTimeout(poll, 1500);
})();
