(() => {
  const form = document.querySelector('[data-project-sources]');
  if (!form || form.dataset.ready !== 'true') return;
  const field = name => form.elements.namedItem(name);
  const statuses = Object.fromEntries(['github', 'ssh'].map(k => [k, form.querySelector(`[data-source-status="${k}"]`)]));
  const busy = {github: false, ssh: false};
  const valid = {github: false, ssh: false};
  let repositories = [];
  let githubLoaded = false;
  const createProject = form.querySelector('[data-create-project]');
  const updateSubmit = () => { createProject.disabled = busy.github || busy.ssh || !valid.github || !valid.ssh || !field('repository').value || !field('directory').value; };
  const option = (value, label) => new Option(label, value);
  function showRepositories(selected = field('repository').value) {
    const query = field('repo_query').value.trim().toLowerCase();
    const matches = repositories.filter(r => r.name.toLowerCase().includes(query));
    field('repository').replaceChildren(option('', matches.length ? 'Choose a repository' : 'No repositories match'));
    for (const repo of matches) field('repository').add(option(repo.name, `${repo.name} · ${repo.private ? 'Private' : 'Public'}`));
    field('repository').value = selected;
    statuses.github.textContent = `${matches.length} ${matches.length === 1 ? 'repository' : 'repositories'} available. ${selected && field('repository').value ? `Selected ${selected}.` : ''}`;
    updateSubmit();
  }
  function apply(job) {
    valid[job.kind] = true;
    const data = job.result.details || {};
    if (job.kind === 'github') {
      repositories = data.repositories || [];
      githubLoaded = true;
      if (job.action === 'create_repository') field('repo_query').value = '';
      showRepositories(job.action === 'create_repository' ? repositories[0]?.name : undefined);
      if (job.action === 'create_repository') statuses.github.textContent = job.result.message;
    } else {
      const previous = field('directory').value;
      field('directory').replaceChildren(option('', 'Choose a folder'));
      for (const path of data.selectable || []) field('directory').add(option(path, path));
      field('directory').value = (data.selectable || []).includes(previous) ? previous : '';
      form.querySelector('[data-current-path]').textContent = data.path || '';
      const parent = form.querySelector('[data-source-action="parent"]');
      parent.dataset.parent = data.parent || '';
      parent.hidden = !data.parent;
      statuses.ssh.textContent = data.truncated ? 'First 200 folders shown. Open a specific path for more.' : 'Folders loaded. Select the folder for this project.';
    }
  }
  async function responseJSON(response) {
    const value = await response.json();
    if (!response.ok) throw new Error(value.error?.message || 'Source request failed. Try again.');
    return value;
  }
  async function follow(job, kind) {
    const deadline = Date.now() + 130000;
    while (['queued', 'running'].includes(job.status)) {
      if (Date.now() > deadline) throw new Error('Source request timed out. Refresh sources to check its outcome.');
      await new Promise(resolve => setTimeout(resolve, 750));
      job = await responseJSON(await fetch(`/api/v1/project-sources/${job.id}`, {cache:'no-store'}));
    }
    if (job.status !== 'completed') throw new Error(job.result.message || 'Source request expired. Refresh and try again.');
    apply(job);
  }
  function setBusy(kind, value) {
    busy[kind] = value;
    form.querySelector(`[data-picker="${kind}"]`).setAttribute('aria-busy', String(value));
    form.querySelectorAll(`[data-picker="${kind}"] button`).forEach(b => { b.disabled = value; });
    updateSubmit();
  }
  async function request(action) {
    const kind = ['directories', 'parent', 'path'].includes(action) ? 'ssh' : 'github';
    if (busy[kind]) return;
    const body = {action: kind === 'ssh' ? 'directories' : action};
    if (kind === 'ssh') body.path = action === 'parent' ? form.querySelector('[data-source-action="parent"]').dataset.parent : action === 'path' ? field('browse_path').value : field('directory').value;
    if (action === 'create_repository') {
      body.name = field('repository_name').value;
      body.visibility = field('visibility').value;
    }
    valid[kind] = false;
    setBusy(kind, true);
    statuses[kind].textContent = action === 'create_repository' ? 'Creating repository…' : 'Loading…';
    try {
      const job = await responseJSON(await fetch('/api/v1/project-sources', {
        method:'POST', headers:{'Content-Type':'application/json', 'X-CSRF-Token':field('_csrf').value, 'Idempotency-Key':crypto.randomUUID()}, body:JSON.stringify(body)
      }));
      field(`${kind}_job_id`).value = job.id;
      await follow(job, kind);
    } catch (error) { statuses[kind].textContent = error.message || 'Connection interrupted. Refresh sources.'; }
    finally { setBusy(kind, false); }
  }
  form.querySelectorAll('[data-source-action]').forEach(button => button.addEventListener('click', event => { event.preventDefault(); request(button.dataset.sourceAction); }));
  field('repo_query').addEventListener('input', () => { if (githubLoaded) showRepositories(); });
  form.addEventListener('change', updateSubmit);
  form.addEventListener('submit', event => { if (busy.github || busy.ssh) event.preventDefault(); });
  async function initialize(kind) {
    const id = field(`${kind}_job_id`).value;
    if (!id) return request(kind === 'github' ? 'repositories' : 'directories');
    setBusy(kind, true);
    try { await follow(await responseJSON(await fetch(`/api/v1/project-sources/${id}`, {cache:'no-store'})), kind); }
    catch (error) { statuses[kind].textContent = error.message; }
    finally { setBusy(kind, false); }
  }
  initialize('github'); initialize('ssh'); updateSubmit();
})();
