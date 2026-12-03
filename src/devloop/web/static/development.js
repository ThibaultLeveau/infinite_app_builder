(() => {
  const region = document.getElementById('development-progress');
  if (!region) return;
  let busy = false;
  async function refresh() {
    if (busy || document.hidden || region.contains(document.activeElement) ||
        region.querySelector('details[open]')) return;
    busy = true;
    try {
      const response = await fetch(region.dataset.progressUrl, {credentials: 'same-origin'});
      if (response.ok && response.headers.get('content-type')?.includes('text/html')) {
        const html = await response.text();
        if (!region.contains(document.activeElement) && !region.querySelector('details[open]')) {
          region.innerHTML = html;
        }
      }
    } finally { busy = false; }
  }
  setInterval(() => {refresh().catch(() => {});}, 3000);
})();
