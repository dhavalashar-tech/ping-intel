/* Carries the website's requests to Streamlit and back. One at a time, because Streamlit keeps only the latest value. */
'use strict';
window.STAGE = (() => {
  const post = (type, data) => parent.postMessage({ isStreamlitMessage: true, type: 'streamlit:' + type, ...data }, '*');
  const run = Math.random().toString(36).slice(2);          // tells this page load apart from an earlier one
  let n = 0, waiting = null, queue = Promise.resolve(), begin;
  const ready = new Promise(r => { begin = r; });
  addEventListener('message', e => {
    if (e.source !== parent || e.data?.type !== 'streamlit:render') return;
    const a = e.data.args;
    begin(a.start);
    if (waiting && a.reply?.id === waiting.id) { const w = waiting; waiting = null; w.done(a.reply); }
  });
  const send = req => queue = queue.catch(() => {}).then(() => new Promise(done => {
    waiting = { id: `${run}-${++n}`, done };
    post('setComponentValue', { value: { ...req, id: waiting.id }, dataType: 'json' });
  }));
  async function call(path, method, body, view) {
    if (body instanceof FormData) {
      const f = body.get('file');
      body = { __file: { label: body.get('label'), name: f.name, text: await f.text() } };
    }
    const r = await send({ path, method, body: body ?? null, view: view || '' });
    const d = r.json ?? {};
    if (r.status >= 400) throw new Error(typeof d.detail === 'string' ? d.detail : 'Something in the form isn\'t right. Check it and try again.');
    return d;
  }
  addEventListener('click', async e => {                    // PDF and CSV links
    const a = e.target.closest?.('a[href*="/api/"]');
    if (!a) return;
    e.preventDefault();
    const r = await send({ path: a.getAttribute('href').split('/api/')[1], method: 'GET', body: null, file: true });
    if (r.status >= 400) return;
    const url = URL.createObjectURL(new Blob([Uint8Array.from(atob(r.file), c => c.charCodeAt(0))], { type: r.type }));
    const l = Object.assign(document.createElement('a'), { href: url, download: r.name });
    l.click();
    setTimeout(() => URL.revokeObjectURL(url), 5000);
  }, true);
  post('componentReady', { apiVersion: 1 });
  return { ready, call };
})();
