/* Ping Network Creator Suite front end. Plain JavaScript, no build step. All text from YouTube, AI or people goes in as text, never as HTML. */
'use strict';
const PREVIEW = window.PREVIEW || null;            // set only in the shareable preview, which has no server
const STAGE = window.STAGE || null;                // set only inside the Streamlit version, which passes requests along
const ROOT = document.documentElement.dataset.root || '';
const main = document.getElementById('main');
let me = { user: null, tools: {}, usage: {} };
let viewAs = '';                                   // 'creator' while an admin looks at the creator's side
let poll = 0;                                      // changes on every page change, so old polling stops

/* ---------- small helpers ---------- */
function h(tag, props, ...kids) {
  const [name, ...cls] = tag.split('.');
  const el = document.createElement(name || 'div');
  if (cls.length) el.className = cls.join(' ');
  for (const [k, v] of Object.entries(props || {})) {
    if (v == null || v === false) continue;
    if (k.startsWith('on')) el.addEventListener(k.slice(2), v);
    else if (k === 'style') el.style.cssText = v;
    else if (k === 'value') el.value = v;
    else if (k === 'checked') el.checked = v;
    else el.setAttribute(k, v === true ? '' : v);
  }
  el.append(...kids.flat(9).filter(x => x != null && x !== false));
  return el;
}
const num = n => n == null ? 'hidden' : Number(n).toLocaleString('en-US');
const day = iso => { const [y, m, d] = String(iso).slice(0, 10).split('-').map(Number); return y ? new Date(y, m - 1, d).toLocaleDateString('en-IN', { day: 'numeric', month: 'short', year: 'numeric' }) : ''; };
const local = d => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
const ago = n => { const d = new Date(); d.setDate(d.getDate() - n); return local(d); };
const clock = s => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, '0')}`;
const safe = u => /^(https:\/\/|data:image\/|samples\/)/.test(u || '') ? (u.startsWith('samples/') ? (PREVIEW ? PREVIEW.images[u] : `${ROOT}/${u}`) : u) : '';
const out = (url, text) => h('a', { href: url, target: '_blank', rel: 'noopener' }, text);
const topResult = r => !r.top?.video_id ? r.top_result : [h('a.vid', { href: watch(r.top.video_id), target: '_blank', rel: 'noopener' }, thumb(r.top.video_id), h('span', null, r.top.title)), h('div.small', null, 'Channel: ', r.top.channel_id ? out(`https://www.youtube.com/channel/${encodeURIComponent(r.top.channel_id)}`, r.top.channel) : r.top.channel, r.top.views_text && `, ${r.top.views_text}`)];
const watch = id => `https://www.youtube.com/watch?v=${encodeURIComponent(id)}`;
const bullets = (a, cls = 'bul') => a && a.length ? h('ul.' + cls, null, a.map(x => h('li', null, x))) : null;
const block = (title, ...kids) => kids.flat(9).some(k => k != null && k !== false) ? h('section.stack', null, h('h2', null, title), kids) : null;
const notes = a => a && a.length ? h('div.note', null, h('b', null, 'Missing from this report'), bullets(a)) : null;
let toastT;
function toast(msg) { const t = document.getElementById('toast'); t.textContent = msg; t.className = 'on'; clearTimeout(toastT); toastT = setTimeout(() => t.className = '', 6000); }

async function api(path, method = 'GET', body) {
  if (STAGE) return STAGE.call(path, method, body, viewAs);
  if (PREVIEW) throw new Error('This is a preview with sample data. This step works on the real site.');
  const form = body instanceof FormData;
  let r;
  try {
    r = await fetch(`${ROOT}/api/${path}`, { method, headers: { 'x-ping-intel': '1', ...(viewAs ? { 'x-view-as': viewAs } : {}), ...(body && !form ? { 'content-type': 'application/json' } : {}) }, body: form ? body : body && JSON.stringify(body) });
  } catch { throw new Error('No connection. Check your internet and try again.'); }
  const d = await r.json().catch(() => ({}));
  if (!r.ok) {
    if (r.status === 401 && me.user) { me.user = null; route(); }
    throw new Error(typeof d.detail === 'string' ? d.detail : 'Something in the form isn\'t right. Check it and try again.');
  }
  return d;
}
/** A button that shows it is working and reports its own errors. */
function act(label, fn, cls = 'btn') {
  const b = h('button.' + cls, { type: 'button', onclick: async () => { b.disabled = true; try { await fn(b); } catch (e) { toast(e.message); } finally { b.disabled = false; } } }, label);
  return b;
}
/** Two presses for anything that can't be undone. */
function sure(label, again, fn) {
  let armed = false;
  const b = act(label, async () => { if (!armed) { armed = true; b.textContent = again; setTimeout(() => { armed = false; b.textContent = label; }, 5000); } else await fn(); }, 'link');
  return b;
}
function field(label, input, hint) { return h('label', null, label, input, hint && h('small', null, hint)); }
function select(name, options, value) { return h('select', { name }, options.map(o => { const [v, t] = Array.isArray(o) ? o : [o, o]; return h('option', { value: v, selected: v === value }, t); })); }
/** Runs left this month, or null for someone without a limit. */
const left = q => { const u = me.user && me.usage[q]; return !u || u.limit == null ? null : Math.max(0, u.limit - u.used) + (me.paid?.[q] || 0); };
const leftText = (q, what = '') => me.paid?.[q] ? `${left(q)}${left(q) === 1 ? what.replace(/s$/, '') : what} left` : left(q) ? `${left(q)} of ${me.usage[q].limit}${what} left` : what ? `No${me.prices?.[q] ? ' free' : ''}${what} left` : `Used up, resets on ${me.resets}`;
const SUPPORT = 'partner.support@pingnetwork.in';
const talk = (what, cls = 'btn.small') => h('a.' + cls, { href: `mailto:${SUPPORT}?subject=${encodeURIComponent('I need more runs on Creator Suite')}&body=${encodeURIComponent(`Hi Ping team,\n\nI've used all my ${what} runs for ${me.month} and would like to do more. Please contact me.\n\nMy channel: \nMy phone number: \n`)}` }, 'Talk to Ping');
/* What a creator can buy. `free` says what the free allowance was, `line` says what one payment gives. */
const BUY = {
  audience: { free: n => n === 1 ? 'video' : n + ' videos', line: 'Read one more video\'s comments' },
  audience_channel: { line: 'Read the comments on your latest 20 videos in one report' },
  diagnosis: { free: n => n === 1 ? 'audit' : n + ' audits', line: 'Run one more audit' },
  pitch: { free: n => n === 1 ? 'brand pitch' : n + ' brand pitches', line: 'Make one more brand pitch' },
  pitch_white: { line: 'Make one report without Ping\'s name or logo' },
  fit: { free: n => n === 1 ? 'fit check' : n + ' fit checks', line: 'Check one more brand' },
  matcher: { free: n => n === 1 ? 'comparison' : n + ' comparisons', line: 'Compare one more video' },
  reupload: { free: n => n === 1 ? 'scan' : n + ' scans', line: 'Run one more scan' },
};
const rupees = n => '₹' + n.toLocaleString('en-IN');
/** Buys one extra run on Razorpay's own page, then waits for the server to hear from Razorpay that it was paid. */
function buy(q) {
  const box = h('div.stack', { 'aria-live': 'polite' }), price = rupees(me.prices[q]);
  const test = me.pay_test && h('p', null, h('span.tag.mid', null, 'Test mode, no real money'));
  const arrived = async r => { if (!r.paid.includes(q)) return false; await load(); toast('Payment received. You can start now.'); route(); return true; };
  function waiting(url) {
    const mine = poll, until = Date.now() + 10 * 60e3;
    box.replaceChildren(...[test, h('p', null, h('b', null, 'Waiting for your payment')), h('p', null, `Pay ${price} on the Razorpay page, then come back here. Your run opens by itself.`),
      h('div.row', null, h('a.btn.go', { href: url, target: '_blank', rel: 'noopener' }, 'Open the payment page'), act('I have paid', async () => { if (!await arrived(await api('pay/check', 'POST'))) toast('Razorpay hasn\'t confirmed it yet. Give it a minute and try again.'); }, 'btn'))].filter(Boolean));
    const again = () => setTimeout(async () => { if (mine !== poll || Date.now() > until) return; try { if (await arrived(await api('pay/check', 'POST'))) return; } catch { } again(); }, 6000);
    again();
  }
  if (me.waiting?.[q]) { waiting(me.waiting[q]); return box; }
  box.append(...[test, h('p', null, `${BUY[q].line} for ${price}. It doesn't expire, and if the run fails you can use it again.`), h('div', null, act(`Pay ${price}`, async () => {
    const r = await api('pay', 'POST', { tool: q });
    if (r.paid) return void await arrived(r);
    waiting(r.url);
  }, 'btn.go')), h('p.small.soft', null, 'You pay on Razorpay\'s page. Your card and UPI details never reach Ping.')].filter(Boolean));
  return box;
}
function usedUp(q) {
  if (me.prices?.[q]) return h('div.note.stack', null, me.usage[q].limit ? h('p', null, h('b', null, `You've used your free ${BUY[q].free(me.usage[q].limit)} for ${me.month}.`), ` You get more on ${me.resets}, or you can continue now.`) : null, buy(q));
  const what = q === 'ranks' ? 'rank check' : q === 'fit' ? 'fit check' : tool(q).name;
  return h('div.note', null, h('b', null, `You've used all your ${what}${q === 'ranks' || q === 'fit' ? 's' : ' runs'} for ${me.month}`), h('p', null, `They reset on ${me.resets}. Your earlier reports still open.`), isCreator() ? [h('p', { style: 'margin:10px 0' }, 'Need more before then?'), talk(what), h('p.small', { style: 'margin-top:10px' }, `Or write to ${SUPPORT}.`)] : h('p', null, 'Ask an admin if you need more.'));
}
/** Form that sends its fields as JSON and opens the running report. */
function toolForm(path, button, fields, shape, q) {
  const quota = path === 'fit' ? 'fit' : path === 'matcher/ranks' ? 'ranks' : q || (path === 'report' ? location.hash.slice(1) : path === 'audience/channel' && me.prices?.audience_channel ? 'audience_channel' : path.split('/')[0]);
  if (left(quota) === 0) return usedUp(quota);
  const b = h('button.btn.go', { type: 'submit' }, button);
  return h('form.stack', { onsubmit: async e => {
    e.preventDefault(); b.disabled = true;
    try {
      const d = Object.fromEntries(new FormData(e.target));
      const r = await api(path, 'POST', shape ? shape(d) : d);
      location.hash = 'job-' + r.job;
    } catch (x) { toast(x.message); } finally { b.disabled = false; }
  } }, fields, h('div', null, b));
}

/* ---------- the five tools ---------- */
const NS = 'http://www.w3.org/2000/svg';
function svg(cls, box, inner) { const s = document.createElementNS(NS, 'svg'); s.setAttribute('class', cls); s.setAttribute('viewBox', box); s.setAttribute('aria-hidden', 'true'); s.innerHTML = inner; return s; }   // inner is only ever a constant from this file
const ICON = {
  pitch: '<path d="M6 8h28v19H6zM20 27v7M13 34h14"/><path d="M12 21l5-5 4 3 7-7"/><circle class="dot" cx="28" cy="12" r="3"/>',
  diagnosis: '<path d="M4 21h8l4-11 7 21 4-10h9"/><circle class="dot" cx="36" cy="21" r="3"/>',
  audience: '<path d="M6 8h28v19H18l-8 7v-7H6z"/><path d="M13 15h14M13 20h8"/><circle class="dot" cx="26" cy="20" r="2.4"/>',
  matcher: '<path d="M5 10h15v20H5zM10 16l5 4-5 4z"/><path d="M25 14h10M25 20h10M25 26h6"/><circle class="dot" cx="35" cy="26" r="2.6"/>',
  reupload: '<path d="M13 13h21v18H13z"/><path d="M8 26H6V8h21v2"/><path d="M20 18l7 4-7 4z"/><circle class="dot" cx="34" cy="13" r="3.4"/>',
};
const TEAM_TOOLS = [
  { id: 'pitch', name: 'Brand Pitch Kit', short: 'Brand Pitch Kit', line: 'Show a brand why this channel fits', intro: 'A brand-ready report from the channel\'s own YouTube Analytics, with an honest fit check for the brand you name.',
    give: 'A connected channel and the brand\'s name', get: 'A PDF media kit with audience, best content and a clear fit verdict' },
  { id: 'diagnosis', name: 'Channel Audit', short: 'Channel Audit', line: 'See what works and what to fix', intro: 'A full audit of one channel: what works, what needs fixing, and what to do first.',
    give: 'A connected channel and a date range', get: 'A PDF with the summary, action points, trends and who is watching' },
  { id: 'audience', name: 'Comment Analyzer', short: 'Comment Analyzer', line: 'Hear what viewers really say', intro: 'Reads the comments and tells you what viewers ask for, love and complain about.',
    give: 'Any public video link, or a connected channel', get: 'Mood, main topics, questions, requests and next video ideas, with a PDF' },
  { id: 'matcher', name: 'Suggested Video Optimizer', short: 'Video Optimizer', line: 'Get suggested next to big videos', intro: 'Compares your video with one you want to appear next to, and says what to change.',
    give: 'Your video and the target video', get: 'Titles, tags, description and thumbnail changes, plus search rank checks' },
  { id: 'reupload', name: 'Reupload Finder', short: 'Reupload Finder', line: 'Find copies and act on them', intro: 'Finds likely copies of a video by words, thumbnail and details. You review each one and send the real copies to Ping Shield.',
    give: 'The original video link', get: 'A ranked list of likely copies, the copied minutes, and a case for Ping Shield' },
];
/* What a creator, or someone not signed in, sees. `said` is the question they come with, `know` is what the report answers.
   The first asks the least of a creator: one video link, no access to the channel. */
const MINE = {
  audience: { said: 'What should I post next?', line: 'We read the comments you have no time for', intro: 'We read the comments and tell you what your viewers ask for, love and complain about.',
    know: ['What viewers ask for again and again', 'What confused them or went wrong', 'Video ideas, with the comments behind them'], give: 'Any public video link, or your connected channel' },
  diagnosis: { said: 'Why am I not growing?', line: 'See what works, and what to do first', intro: 'YouTube Studio shows you graphs. We read them for you and say what to do.',
    know: ['What\'s working, so you can repeat it', 'Where you lose viewers, and what to change', 'What to do first, in order'], give: 'Your connected channel and a date range' },
  pitch: { said: 'How do I get brand deals?', line: 'Send them proof, not just a message', intro: 'A brand-ready report about your channel, with your own YouTube numbers. Name a brand and check the fit first.',
    know: ['Who watches you, and where they live', 'If you really fit the brand you want', 'Which of your videos to show that brand'], give: 'Your connected channel, and a brand if you have one in mind', get: 'A PDF to send to brands, with your audience, best content and a clear fit verdict' },
  reupload: { said: 'Is someone copying me?', line: 'Find the copies and send them to Ping Shield', intro: 'Finds likely copies of your video. You watch each one and send the real copies to Ping Shield.',
    know: ['Which videos look like copies of yours', 'Which part of your video they used', 'Which ones to send for removal'], more: true },
  matcher: { said: 'Why am I not getting suggested?', line: 'Compare your video with the one you want to sit next to', intro: 'Compares your video with a bigger one, and says what to change. YouTube decides what it suggests.',
    know: ['If you already show up next to it', 'What it covers that your video misses', 'Titles, tags and a description to try'], more: true },
};
/* What each tool is for, in a few lines right under its name. The first line starts with the question from the home page. Only what the tool really does:
   tools/engine/comments.py leaves out spam and gives a heart a mood but no topic, and only in the report on one video. */
const USES = {
  audience: ['See what viewers keep asking for', 'Find what put them off, like loud music or a missing step', 'Spot the question to answer once, in a pinned comment'],
  diagnosis: ['See what works, and where viewers leave', 'Get a short list of what to do first', 'We can only view the channel, never change it'],
  pitch: ['Send brands a PDF with real channel numbers', 'See who watches, and where they live', 'Check how well a brand fits before writing to them'],
  reupload: ['Find videos that look like copies', 'See which part matches, then watch it and decide', 'Send the real copies to Ping Shield'],
  matcher: ['Compare the video with a bigger one', 'See what the bigger video covers that this one doesn\'t', 'Get titles and tags to try. YouTube decides what it suggests'],
};
/* What each tool does and doesn't do: [we do, we don't, where it applies]. A promise here must be true in the code. */
const RULES = {
  audience: [['Read comments in Hindi, English and other languages', 'Group comments that ask for the same thing', 'Show the real comments behind each point'],
    ['Count spam or ads', 'Count the same message twice from one person', 'Turn a heart or \u201cnice video\u201d into an idea'], 'The \u201cdon\'t\u201d list is for one-video reports. A whole-channel report doesn\'t remove spam yet.'],
  diagnosis: [['Read the channel\'s own YouTube Analytics', 'Show the numbers behind the advice'], ['Change anything on the channel', 'Promise growth']],
  pitch: [['Use the channel\'s own YouTube numbers', 'Say so when the brand isn\'t a good fit'], ['Show revenue, unless you tick the box', 'Promise a deal']],
  reupload: [['Compare words, pictures and details', 'Skip the other channels you name'], ['Decide for you that it\'s a copy', 'Report a video without you']],
  matcher: [['Compare topics, titles and tags', 'Say where the two videos differ'], ['Change your video', 'Promise that YouTube will suggest it']],
};
function rules(id) {
  const [yes, no, note] = RULES[id], list = (c, title, rows) => h('div.' + c, null, h('h3', null, title), h('ul', null, rows.map(x => h('li', null, x))));
  return h('section.rules', null, list('yes', 'We do', yes), list('no', 'We don\'t', no), note ? h('p.small.soft', null, note) : '');
}
const isCreator = () => me.user?.role === 'creator';
const tools = () => isCreator() || !me.user ? Object.keys(MINE).map(id => ({ ...TEAM_TOOLS.find(t => t.id === id), ...MINE[id] })) : TEAM_TOOLS;
const tool = id => tools().find(t => t.id === id);
async function look(as) { viewAs = as; await load(); location.hash = 'home'; route(); }

/* ---------- page frame ---------- */
function show(...kids) { main.replaceChildren(...kids.flat().filter(Boolean)); }
function frame(current) {
  document.getElementById('viewbar')?.remove();
  document.body.classList.remove('front'); document.getElementById('access')?.remove(); document.getElementById('nav').replaceChildren(); document.querySelector('body>dialog')?.remove();
  if (me.user?.viewing) document.querySelector('.top').after(h('div.viewbar', { id: 'viewbar' }, h('div.wrap', null, h('b', null, 'Creator view. This is what a creator sees, with a creator\'s limits.'), act('Back to admin', () => look(''), 'btn.small'))));
  document.getElementById('who').replaceChildren(me.user
    ? h('div.row', { style: 'flex-wrap:nowrap' }, me.user.role === 'admin' && current !== 'admin' && h('a.btn.small', { href: '#admin' }, me.brands ? `Admin (${me.brands})` : 'Admin'), me.user.role === 'admin' && act('Creator view', () => look('creator'), 'btn.small.wide'), act('Sign out', async () => { await api('logout', 'POST'); me.user = null; viewAs = ''; location.hash = 'home'; route(); }, 'btn.small')) : signIn('btn.small'));
}
function signIn(cls = 'btn.go', side = '') {
  if (PREVIEW) return h('span.tag', null, 'Preview');
  if (STAGE) return h('a.' + cls, { href: '#signin' }, 'Sign in');
  if (me.dev && !me.google) return act('Developer sign-in', async () => { lift.set(side); await api('dev-login', 'POST'); await load(); route(); }, cls);
  return me.google ? h('a.' + cls, { href: `${ROOT}/oauth/login`, onclick: () => lift.set(side) }, cls.includes('small') ? 'Sign in' : 'Sign in with Google') : h('span.tag.mid', null, 'Sign-in not set up yet');
}
const back = t => h('a.btn.back', { href: t ? '#' + t.id : '#home' }, t ? `Back to ${t.short}` : me.user ? 'Back to your tools' : 'Back to the home page');
function head(t, extra) {
  const u = me.user && me.usage[t.id], r = t.id === 'matcher' && me.user && me.usage.ranks, f = t.id === 'pitch' && me.user && me.usage.fit;
  return h('div.head', null, h('div.wrap', null, back(location.hash.startsWith('#job-') ? t : null), h('h1', null, t.name), location.hash === '#' + t.id ? h('ul.uses', null, USES[t.id].map((x, i) => h('li', null, !i && h('b', null, MINE[t.id].said + ' '), x))) : h('p', null, t.intro),
    u && h('span.use', null, u.limit == null ? `${u.used} runs this month` : `${leftText(t.id, r ? ' comparisons' : t.id === 'pitch' ? ' reports' : ' runs')} this month`), r && h('span.use', { style: 'margin-left:8px' }, r.limit == null ? `${r.used} rank checks` : leftText('ranks', ' rank checks')),
    f && h('span.use', { style: 'margin-left:8px' }, f.limit == null ? `${f.used} fit checks` : leftText('fit', ' fit checks')), extra));
}

/* ---------- home ----------
   Signed out: the page that says what this is for. After the first sign-in on a device the launch film plays, then the tools open. */
const calm = matchMedia('(prefers-reduced-motion:reduce)').matches, narrow = matchMedia('(max-width:800px)'), narrow900 = matchMedia('(max-width:900px)');
const greeting = () => { const n = new Date().getHours(); return n >= 4 && n < 12 ? 'Good Morning' : n >= 12 && n < 17 ? 'Good Afternoon' : 'Good Evening'; };
const daylight = () => ({ 'Good Morning': '-morning', 'Good Afternoon': '', 'Good Evening': '-evening' })[greeting()];
/** Remembers, through Google's sign-in page and back, that the launch should play. */
const lift = { set(side) { try { sessionStorage.setItem('ping-lift', JSON.stringify({ side, at: Date.now() })); } catch { } }, take() { try { const v = JSON.parse(sessionStorage.getItem('ping-lift')); sessionStorage.removeItem('ping-lift'); return v && Date.now() - v.at < 15 * 60e3 ? v : null; } catch { return null; } } };
const films = {};                                  // each film is fetched once and played from memory: iPhones refuse a video that the server can't send in parts
function filmInto(el, name, poster) {
  if (PREVIEW) return Promise.resolve();
  const src = `${ROOT}/launch/${name}`; el.poster = `${ROOT}/launch/${poster}`;
  films[src] ??= fetch(src).then(r => { if (!r.ok) throw 0; return r.blob(); }).then(b => URL.createObjectURL(b)).catch(() => src);
  return films[src].then(u => { el.src = u; });
}
const firstName = () => { const n = (me.user.name || '').trim(); return !n ? 'Captain' : n === 'Ping team' ? n : n.split(/\s+/)[0]; };
/** The launch is for the first sign-in on this device. After that people go straight to their tools. */
const flown = { get() { try { return localStorage.getItem('ping-flown') === '1'; } catch { return false; } }, set() { try { localStorage.setItem('ping-flown', '1'); } catch { } } };
function launchPad(done) {
  const video = cls => { const v = h('video' + cls, { playsinline: true, muted: true, preload: 'auto', 'aria-hidden': 'true', tabindex: '-1' }); v.muted = true; return v; };
  const film = video(''), title = h('h1'), line = h('p'), row = h('div.row');
  let step = '', wait = 0;
  const shot = h('div.shot', null, film, act('Skip', () => board(), 'over.leap'), h('small', null, 'Launch film made with AI'));
  const hero = h('div.hero', null, shot, h('div.deck', null, h('div.wrap', null, h('div.say', { 'aria-live': 'polite' }, title, line), row)));
  const fresh = el => { el.classList.remove('new'); void el.offsetWidth; el.classList.add('new'); };
  const say = (a, b) => { title.textContent = a; line.textContent = b; fresh(title.parentElement); };
  const to = (name, ...buttons) => { step = hero.dataset.step = name; row.replaceChildren(...buttons.filter(Boolean)); if (buttons.length) fresh(row); };
  let ready;
  const load = () => { const v = narrow.matches ? 'tall' : 'wide', d = daylight(); hero.dataset.sky = d; ready = filmInto(film, `film-${v}${d}.mp4`, `start-${v}${d}.jpg`); return ready; };
  function launch() {
    clearTimeout(wait); to('fly'); say(`Welcome on board, ${firstName()}!`, 'Engines are burning.');
    if (calm) return board(); load().then(() => { if (step !== 'fly') return; film.currentTime = 0; return film.play(); }).catch(() => board());
    wait = setTimeout(board, 14000);               // never leave someone waiting on a slow film
  }
  /** The film is over, or was skipped: the tools open. */
  function board() {
    if (step === 'board') return;
    step = 'board'; clearTimeout(wait); film.pause(); flown.set();
    done();
  }
  film.addEventListener('timeupdate', () => {
    if (step !== 'fly') return; const n = film.currentTime, now = n < 1.8 ? 'Engines are burning.' : n < 3.3 ? 'We have lift-off!' : 'Leaving Earth behind.'; if (line.textContent !== now) line.textContent = now;
    if (film.duration && n > film.duration - .3) board();
  });
  film.addEventListener('ended', board);
  return { hero, start: launch };
}
const RINGS = '<g fill="none" stroke="#0296ff" stroke-width="16"><circle cx="150" cy="150" r="44"/><circle cx="150" cy="150" r="86" opacity=".3"/><circle cx="150" cy="150" r="128" opacity=".13"/></g><circle cx="150" cy="150" r="17" fill="#ff5c41"/>';
const rings = () => svg('rings', '0 0 300 300', RINGS);
const hello = () => greeting().replace(/ (.)/, x => x.toLowerCase());
/** What each tool asks first, on the home page. */
const ASK = {
  pitch: () => isCreator() ? 'Which brand do you want to win?' : 'Which channel, for which brand?', diagnosis: () => isCreator() ? 'How healthy is your channel?' : 'Which channel needs an audit?',
  audience: () => 'What should we listen to?', matcher: () => 'Which video do you want to sit next to?', reupload: () => 'Which video might be copied?' };
const leftShort = id => left(id) == null ? '' : left(id) ? `${left(id)} left` : me.prices?.[id] ? rupees(me.prices[id]) : 'Used up';
const when = x => `${new Date(x.created * 1000).toLocaleString('en-IN', { day: 'numeric', month: 'short', hour: 'numeric', minute: '2-digit' })}${x.status === 'done' ? '' : x.status === 'failed' ? ', didn\'t finish' : ', running'}`;
let picked = '', quick = false;                    // the tool open on the home page, and whether a form is being shown there
const callButton = () => h('a.btn', { href: `mailto:${SUPPORT}?subject=${encodeURIComponent('I want to talk about my channel')}&body=${encodeURIComponent('Hi Ping team,\n\nI would like a one-to-one call about my channel. Please tell me the price and the times you have.\n\nMy channel: \nWhat I need help with: \nMy phone number: \n')}` }, 'Ask for a call');
/** The signed-in home: the five tools first. On a wide screen the chosen tool's own form opens beside them. */
function desk() {
  const all = tools(), own = isCreator(), box = h('section.start', { 'aria-live': 'polite' }), list = h('div.pick', { role: 'group', 'aria-label': 'Tools' }), recent = h('section.recent'), chans = own ? h('section.chans', { 'aria-label': 'Your channels' }) : null;
  let conn = null, asked; const channels = () => asked ??= api('channels');
  /** A creator's own channels, by name. Google's sign-in gives a name and an email only, so a channel shows up after its owner connects it. */
  function myChannels(c) {
    const on = c.channels.filter(x => x.status === 'connected'), go = (label, kind) => c.ready ? act(label, async () => toGoogle((await api('channels/connect', 'POST')).url), kind) : null;
    chans.replaceChildren(...(on.length ? [h('ul', null, on.map(x => h('li', null, x.thumbnail ? h('img', { src: x.thumbnail, alt: '', width: 56, height: 56, referrerpolicy: 'no-referrer', onerror: e => e.target.replaceWith(h('i', { 'aria-hidden': 'true' }, (x.channel_title || '?')[0])) }) : h('i', { 'aria-hidden': 'true' }, (x.channel_title || '?')[0]),
        h('div', null, h('b', null, x.channel_title || x.channel_id), h('div.row', null, h('a', { href: '#diagnosis', onclick: () => { wanted = x.channel_id; } }, 'Audit this channel'), h('a', { href: '#pitch', onclick: () => { wanted = x.channel_id; } }, 'Make a brand pitch')))))), go('Connect another channel', 'link')]
      : [h('div', null, h('b', null, 'Bring in your YouTube channel'), h('p', null, 'Connect it once and it will show here by name. We can only view it. We can\'t post, edit or delete.')), go('Connect my channel', 'btn') || h('p.small.soft', null, 'Channel connections aren\'t set up on this server yet.')]).filter(Boolean));
    chans.classList.toggle('none', !on.length);
  }
  const mark = () => list.querySelectorAll('button').forEach(b => b.setAttribute('aria-pressed', String(b.dataset.id === picked)));
  async function open(id) {
    picked = id; mark(); box.dataset.at = all.findIndex(t => t.id === id);
    const t = tool(id), mine = poll;
    const draw = (...kids) => box.replaceChildren(rings(), h('h2', null, own ? t.name : ASK[id]()), own ? h('ul.know', null, t.know.map(x => h('li', null, x))) : '', ...kids.flat(9).filter(Boolean));
    if (!conn) { draw(h('p.soft', null, 'Loading...')); conn = await channels(); if (mine !== poll || picked !== id) return; }
    quick = true;
    let part; try { part = FORMS[id](conn).flat(9).filter(Boolean); } finally { quick = false; }
    const heads = part.map((x, i) => x.tagName === 'H2' ? i : -1).filter(i => i >= 0), first = heads.length ? part.slice(heads[0] + 1, heads[1]) : part;
    const noChannel = (id === 'pitch' || id === 'diagnosis') && !conn.channels.some(c => c.status === 'connected');
    draw(h('div.stack', null, first.filter(x => x.tagName !== 'SECTION' || noChannel)), !own && h('p.get', null, h('b', null, 'You get: '), t.get.charAt(0).toLowerCase() === t.get.charAt(0) || /^[A-Z]{2}/.test(t.get) ? t.get : t.get.charAt(0).toLowerCase() + t.get.slice(1), '.'),
      h('div.row.more', null, left(id) != null && h('span', null, leftText(id, ' runs') + ' this month'), h('a', { href: '#' + id }, 'More options and your reports'), h('a', { href: '#sample-' + id }, 'See a sample')));
  }
  const door = t => h('button', { type: 'button', 'data-id': t.id, 'aria-pressed': 'false', onclick: () => { if (narrow900.matches) location.hash = t.id; else open(t.id).catch(e => toast(e.message)); } },
    svg('ic', '0 0 40 40', ICON[t.id]), h('span', null, h('b', null, own ? t.said : t.name), h('span', null, t.line)), h('em', null, leftShort(t.id)));
  if (own) list.append(...all.filter(t => !t.more).map(door), h('p.small.soft', null, 'More help'), ...all.filter(t => t.more).map(door)); else list.append(...all.map(door));
  show(h('div.wrap.desk' + (own ? '.mine' : ''), null,
    own ? h('div', null, h('p.hey', null, 'Your creator page'), h('h1', null, `${hello()}, ${firstName()}`), chans, h('h2.ask', null, 'What do you want to know?')) : h('h1', null, `${hello()}, Captain. `, h('span', null, 'What\'s first today?')),
    h('div.bench', null, list, box),
    own && h('div.human', null, h('div', null, h('b', null, 'Want a person to help?'), h('p', null, 'Ping\'s team can go through your report with you, one to one. This is a paid call.')), callButton()),
    left('diagnosis') != null && h('p.soft.runs', null, `Your runs reset on ${me.resets}.`, own && all.some(t => left(t.id) === 0) && [' Need more? ', talk('Creator Suite', 'talk')]),
    recent, h('p.small.again', null, h('button.link', { type: 'button', onclick: () => { const c = launchPad(desk); show(c.hero); c.start(); } }, 'Watch the launch again'))));
  const mine = poll;
  if (own) channels().then(c => { if (mine === poll) myChannels(c); }).catch(() => { });
  if (!narrow900.matches) open(picked && tool(picked) ? picked : all[0].id).catch(e => toast(e.message));
  api('jobs').then(j => { if (mine !== poll || !j.jobs.length) return; recent.replaceChildren(h('h2', null, 'Your recent reports'), h('ul', null, j.jobs.slice(0, 6).map(x => h('li', null, h('a', { href: '#job-' + x.id }, x.title || 'Report'), h('div.small.soft', null, `${tool(x.tool)?.name || ''}, ${when(x)}`))))); }).catch(() => { });
}
/** What someone typed on the public home page, kept through Google's sign-in so the right tool opens with it filled in. It never starts a run by itself. */
const wish = { set(id, text) { try { sessionStorage.setItem('ping-wish', JSON.stringify({ id, text, at: Date.now() })); } catch { } },
  get() { try { const v = JSON.parse(sessionStorage.getItem('ping-wish')); return v && Date.now() - v.at < 30 * 60e3 && tool(v.id) ? v : null; } catch { return null; } }, clear() { try { sessionStorage.removeItem('ping-wish'); } catch { } } };
function fillWish(id) {
  const w = wish.get(), box = w?.id === id && main.querySelector(`input[name="${{ audience: 'url', reupload: 'url', matcher: 'ours', pitch: 'brand' }[id]}"]`);
  if (w && w.id !== id) wish.clear();
  if (box) { box.value = w.text; wish.clear(); }
}
async function enter() {
  lift.set('');
  if (PREVIEW) return toast('This is only a preview, so there is no sign-in.');
  if (STAGE) return ways.google ? api('stage-google', 'POST') : void (location.hash = 'signin');
  if (me.google) return void (location.href = `${ROOT}/oauth/login`);
  if (me.dev) { await api('dev-login', 'POST'); await load(); return route(); }
  toast('Sign-in isn\'t set up yet.');
}
/* The public home page, drawn by ChatGPT and chosen by Dhaval. The examples are invented and the page says so: a headline's numbers must match its rows. */
const FRONT = {
  audience: { category: 'Content ideas', outcome: 'Find what your viewers are asking for.', unit: ['video', 'videos'], run: ['video analysis', 'video analyses'], needs: 'No channel access needed', cta: 'Analyze my comments',
    headline: '4 of 9 comments asked for a no-oven version.', stat: ['4/9', 'comments requesting an oven-free version'], quotes: ['Oven nahi hai, kadhai mein banega?', 'Can I make this without an oven?', 'Hostel mein oven kahan se laaun?', 'No oven version please!'],
    next: 'Make the same cake, without an oven.', explain: 'Turn repeated audience requests into a specific video idea, backed by the comments themselves.' },
  diagnosis: { category: 'Channel growth', outcome: 'Find what\'s working and what to improve.', unit: ['audit', 'audits'], run: ['channel audit', 'channel audits'], needs: 'Channel connection needed', cta: 'Audit my channel',
    headline: 'One video had a much higher average percentage viewed.', bars: [['Dal makhani, slow cooked', 52, 1], ['Paneer in 10 minutes', 24], ['My kitchen tour', 17], ['Your questions answered', 16]],
    next: 'Test another slow-cooked recipe.', explain: 'Review retention and other channel signals to spot formats worth testing and performance gaps worth investigating.' },
  pitch: { category: 'Sponsorships', outcome: 'Create a pitch backed by channel data.', unit: ['brand', 'brands'], run: ['brand kit', 'brand kits'], needs: 'Channel connection needed', cta: 'Build my brand pitch',
    headline: 'Find the strongest points for a masala brand pitch.', rows: [['Audience in India', '81%', 1], ['Recent recipe content', '9 of 10 videos', 1], ['Subscriber share', '19%']],
    next: 'Lead with your Indian audience and recipes.', explain: 'Build a brand-specific media kit showing why your channel may be a relevant partner.' },
  reupload: { category: 'Content protection', outcome: 'Find possible reuploads of your videos.', unit: ['scan', 'scans'], run: ['scan', 'scans'], needs: 'No channel access needed', cta: 'Find possible reuploads',
    headline: '4 possible matches, with 2 strong candidates.', rows: [['Similar footage, different title', '8-min match', 1], ['Possible clip in a Short', '40-sec match', 1], ['Same recipe, different footage', 'Review / low match'], ['Similar title, different dish', 'Low match']],
    next: 'Review the two strongest matches first.', explain: 'Check the matching evidence before deciding whether to report a possible infringement or seek support.' },
  matcher: { category: 'Video discovery', outcome: 'Compare your video with a relevant reference.', unit: ['comparison', 'comparisons'], run: ['comparison', 'comparisons'], needs: 'Video links needed', cta: 'Compare my video',
    headline: 'A reference video covers two topics yours does not.', rows: [['How to store it for a week', 'Reference only', 1], ['What to do if it splits', 'Reference only', 1], ['Ingredient list', 'Both videos'], ['Step-by-step cooking', 'Both videos']],
    next: 'Add storage and troubleshooting tips.', explain: 'Use content comparison to find gaps and ideas for future videos. YouTube decides which videos it recommends.' },
};
/** What is free and what it costs comes from the server, never from this file. Every button goes through Google's sign-in, then opens that tool. */
function landing() {
  const all = tools(), o = me.offer, count = (n, [one, many]) => `${n} ${n === 1 ? one : many}`, arrow = () => h('span', { 'aria-hidden': 'true' }, '→');
  const grid = h('div.problem-grid', { role: 'group', 'aria-label': 'Choose your creator challenge' }), evidence = h('div.preview-evidence', { 'aria-live': 'polite' }), action = h('div.preview-action');
  const preview = h('section.preview', { id: 'preview', 'aria-label': 'Example tool output' }, evidence, action), still = matchMedia('(prefers-reduced-motion: reduce)'), stacked = matchMedia('(max-width: 850px)');
  const problems = h('div.ask-heading', null, h('h2', null, 'What\'s holding your channel back?'), h('p', null, 'Choose your challenge. Discover your solution.'));
  const go = el => el.scrollIntoView({ behavior: still.matches ? 'auto' : 'smooth', block: 'start' });
  function open(id, tapped) {
    const t = tool(id), x = FRONT[id], n = o?.free[id];
    grid.querySelectorAll('button').forEach(b => b.setAttribute('aria-pressed', String(b.dataset.id === id)));
    evidence.replaceChildren(h('div.preview-meta', null, h('span.preview-tool', null, `${t.name} · Example result`), h('span.example-tag', null, 'Illustrative data')), h('h3', null, x.headline), h('div.evidence', null,
      x.stat && h('div.comment-stat', null, h('span.big-stat', null, x.stat[0]), h('span.stat-text', null, x.stat[1])), x.quotes && h('div.quote-list', null, x.quotes.map(q => h('div.quote', null, `“${q}”`))),
      x.bars?.map(([a, v, hot]) => h('div.bar-row', null, h('div.bar-label', null, h('span', null, a), h('b', null, v + '%')), h('div.bar-track', null, h('div.bar-fill' + (hot ? '.hot' : ''), { style: `width:${v}%` })))),
      x.rows?.map(([a, v, hot]) => h('div.evidence-row' + (hot ? '.hot' : ''), null, h('span', null, a), h('b', null, v)))));
    action.replaceChildren(h('div.action-kicker', null, 'Your next move'), h('h3.recommendation', null, x.next), h('p.explain', null, x.explain),
      h('div.action-buttons', null, h('button.btn.btn-coral', { type: 'button', onclick: async e => { const b = e.currentTarget; b.disabled = true; wish.set(id, ''); try { await enter(); } catch (err) { toast(err.message); } finally { b.disabled = false; } } }, x.cta, ' ', arrow()),
        h('button.switch-link', { type: 'button', onclick: () => go(problems) }, 'Choose another problem')),
      h('p.preview-note', null, ['Sign in with Google', n && `${count(n, x.run)} free each month`, x.needs].filter(Boolean).join(' · ')),
      o && !o.open ? h('p.preview-note', null, `Creator Suite is open to invited creators for now. Want to join? Write to ${SUPPORT}.`) : '');
    if (tapped && stacked.matches) go(preview);
  }
  grid.append(...all.map(t => h('button.problem', { type: 'button', 'data-id': t.id, 'aria-controls': 'preview', onclick: () => open(t.id, true) }, h('span.category', null, FRONT[t.id].category), h('span.question', null, t.said), h('span.outcome', null, FRONT[t.id].outcome), h('span.tool-label', null, h('span', null, t.name), h('span.arrow', { 'aria-hidden': 'true' }, '→')))));
  const pricing = h('section.pricing', null, h('div.wrap.pricing-inner', null, h('div', null, h('h2', null, 'Start free, every month.'), h('p.intro', null, 'Try the tools that matter to your channel before deciding whether you need more.')),
    h('div', null, all.map(t => h('div.price-line', null, h('strong', null, t.name), h('span', null, [o?.free[t.id] && `${count(o.free[t.id], FRONT[t.id].unit)} free`, o?.prices[t.id] && `then ${rupees(o.prices[t.id])} each`].filter(Boolean).join(', ')))))));
  document.body.classList.add('front');
  document.getElementById('nav').replaceChildren(h('button', { type: 'button', onclick: () => go(second) }, 'Explore tools'), h('button', { type: 'button', onclick: () => go(pricing) }, 'Free usage'));
  document.querySelector('footer .wrap').append(h('button', { type: 'button', id: 'access', onclick: accessNote }, 'How channel access works'));
  const second = h('section.hero-front', null, h('div.wrap', null, problems, grid, preview));
  show(h('section.meet', null, h('div.wrap', null, h('div', null, h('p.name', null, 'PING Creator Suite'), h('h1', null, 'You create.', h('br'), 'We help you go further.')),
      h('div.words', null, h('p', null, 'Every creator faces challenges beyond creating great content\u00a0— understanding what their audience wants, figuring out why their channel isn\'t growing, finding the right brand opportunities and protecting their original work.'),
        h('p', null, 'PING Creator Suite brings these solutions together in one platform, helping you make informed decisions, take meaningful action and build a stronger, more sustainable creator business.'), h('button.btn.btn-coral', { type: 'button', onclick: () => go(second) }, 'Choose your challenge ', h('span', { 'aria-hidden': 'true' }, '↓'))))),
    second,
    h('section.wrap.trust', { 'aria-label': 'How Creator Suite works' }, [['Evidence, not just advice', 'See the comments or data behind the suggested next step.'], ['Your channel stays yours', 'Designed for read-only access when channel data is needed.'], ['Know the limits of the evidence', 'Review the available evidence before acting on a recommendation.']].map(([a, b]) => h('div', null, h('strong', null, a), h('p', null, b)))), pricing);
  open(all[0].id);
}
function accessNote() {
  const box = h('dialog', { 'aria-labelledby': 'access-title', onclose: () => box.remove(), onclick: e => { if (e.target === box) box.close(); } }, h('div.modal-content', null, h('button.close', { type: 'button', 'aria-label': 'Close', onclick: () => box.close() }, '×'),
    h('h2', { id: 'access-title' }, 'How channel access works'), h('p', null, 'Comment Analyzer, Reupload Finder and Suggested Video Optimizer work from video links. Channel Audit and Brand Pitch Kit need your channel\'s own numbers, so you connect it with Google first.'),
    h('p', null, 'Ping can only read a connected channel\'s analytics. It can\'t upload, edit or delete anything, and you can remove access at any time.'), h('p', null, 'Saved reports are deleted after a set time, 30 days unless an admin changes it. When you download a report, Ping Network gets a copy too. A run that fails isn\'t counted.'),
    h('button.btn', { type: 'button', onclick: () => box.close() }, 'Close')));
  document.body.append(box); box.showModal();
}
function home() {
  if (!me.user) return landing();
  // Right after signing in: a tool's own button opens that tool, an admin lands on Admin, and creators and the team land on their own tools page.
  const fresh = lift.take(), on = () => { const w = wish.get(); if (w) location.hash = w.id; else if (fresh && me.user.role === 'admin') location.hash = 'admin'; else desk(); };
  if (!fresh || flown.get()) return on();
  const c = launchPad(on);
  show(c.hero); c.start();
}

/* ---------- tool pages ---------- */
const LANGS = ['English', 'Hindi', 'Marathi', 'Tamil', 'Telugu', 'Bengali', 'Vietnamese', 'Spanish'];
const REGIONS = [['IN', 'India'], ['AE', 'UAE'], ['US', 'United States'], ['GB', 'United Kingdom']];
const link = (name, label, hint) => field(label, h('input', { name, type: 'url', required: true, maxlength: 300, placeholder: 'https://www.youtube.com/watch?v=...' }), hint);

let wanted = '';                                   // the channel someone pressed on their own page: it comes first in the next form
function connectedPicker(list) { return select('channel_id', list.filter(c => c.status === 'connected').sort((a, b) => (b.channel_id === wanted) - (a.channel_id === wanted)).map(c => [c.channel_id, c.channel_title])); }

const FORMS = {
  audience: ({ channels }) => {
    const ok = channels.some(c => c.status === 'connected');
    const one = h('div.stack', null, toolForm('audience/video', 'Read the comments', [link('url', 'Video link'),
        h('div.two', null, field('Comments to read', select('max_comments', [['200', 'Up to 200'], ['500', 'Up to 500'], ['1000', 'Up to 1,000'], ['2000', 'Up to 2,000']], '500')), field('Report language', select('language', LANGS)))],
        d => ({ ...d, max_comments: +d.max_comments })));
    const whole = h('div.stack', { hidden: true }, ok ? toolForm('audience/channel', 'Read the latest 20 videos', [h('div.two', null, field('Channel', connectedPicker(channels)), field('Report language', select('language', LANGS)))])
        : h('p', null, 'No channel is connected yet. ', h('a', { href: isCreator() ? '#diagnosis' : '#pitch' }, isCreator() ? 'Connect your channel' : 'Connect one on the Pitch page'), '.'));
    const pick = h('div.tabs', { role: 'group', 'aria-label': 'What to read' }, [['One video', one], [isCreator() ? 'My whole channel' : 'A whole channel', whole]].map(([t, el], i) => h('button', { type: 'button', 'aria-pressed': String(!i), onclick: e => {
      one.hidden = el !== one; whole.hidden = el !== whole; pick.querySelectorAll('button').forEach(b => b.setAttribute('aria-pressed', String(b === e.currentTarget)));
    } }, t)));
    return [h('h2', null, 'What should we listen to?'), pick, one, whole];
  },
  reupload: () => [h('h2', null, 'Scan for copies'), toolForm('reupload/scan', 'Scan for copies', [link('url', 'Original video link'),
    h('div.two', null, field('Where was it published first?', select('first_platform', ['YouTube', 'Instagram', 'Facebook', 'TikTok', 'My website', 'Other'])), field('First published on', h('input', { name: 'first_date', type: 'date', max: local(new Date()) }), 'Optional')),
    field('Your other channels to skip', h('input', { name: 'skip', maxlength: 500, placeholder: 'e.g. Demo Clips, Demo Shorts' }), 'Optional. Names as shown on YouTube, separated by commas.'),
    h('details', null, h('summary', null, 'More options'), h('div.stack', null, field('Also search in', h('input', { name: 'languages', value: 'Hindi and English', maxlength: 80 })),
      field('Paste the transcript', h('textarea', { name: 'transcript', placeholder: 'Paste the words, or the text of an .srt file from YouTube Studio' }), 'Optional. Use this if YouTube blocks the server from reading captions.')))],
    d => ({ ...d, first_date: d.first_date || null }))],
  matcher: () => {
    const kw = h('textarea', { name: 'keywords', required: true, placeholder: 'butter chicken recipe\nrestaurant style butter chicken' });
    const seed = h('input', { placeholder: 'e.g. butter chicken', 'aria-label': 'Word to get ideas from' });
    const region = field('Country', select('region', REGIONS));
    return [h('h2', null, 'Compare with a target video'), toolForm('matcher/analyse', 'Compare the videos', [link('ours', 'Your video'), link('target', 'Target video', 'The video you want yours to be suggested next to.'),
      h('div.two', null, field('Topic of your channel', h('input', { name: 'niche', maxlength: 120, placeholder: 'e.g. Indian recipes' }), 'Optional, helps the AI'), field('Country', select('region', REGIONS)))]),
      h('h2', { style: 'margin-top:26px' }, 'Check search rank'), toolForm('matcher/ranks', 'Check rank', [h('div.two', null, field('Channel', h('input', { name: 'channel', required: true, placeholder: '@indiafoodnetwork' })), region),
        field('Keywords', kw, 'One per line, up to 30.'),
        h('div', null, h('p.lab', null, 'Need ideas? Type a word and add what people search for.'), h('div.row', { style: 'margin-top:8px' }, h('div', { style: 'flex:1 1 220px' }, seed), act('Add ideas', async () => {
          const r = await api(`matcher/ideas?seed=${encodeURIComponent(seed.value)}&region=${region.querySelector('select').value}`);
          if (!r.ideas.length) return toast('No ideas came back for that word.');
          kw.value = [...new Set([...kw.value.split('\n'), ...r.ideas.map(i => i.keyword)].map(s => s.trim()).filter(Boolean))].slice(0, 30).join('\n');
        }, 'btn.small')))], d => ({ channel: d.channel, region: d.region, keywords: d.keywords.split('\n').filter(s => s.trim()) })),
      experiments()];
  },
  pitch: s => reportForm('pitch', s),
  diagnosis: s => reportForm('diagnosis', s),
};

/** One tap for the usual periods. The dates below stay editable. */
function periods() {
  const all = [[28, '28 days'], [90, '3 months'], [365, '12 months']];
  const row = h('div.seg', { role: 'group', 'aria-label': 'Period' }, all.map(([n, t], i) => h('button.btn.small', { type: 'button', 'aria-pressed': String(!i), onclick: e => {
    const f = e.target.closest('form'); f.start.value = ago(n + 2); f.end.value = ago(3);
    row.querySelectorAll('button').forEach(b => b.setAttribute('aria-pressed', String(b === e.target)));
  } }, t)));
  return row;
}
function reportForm(mode, { channels, ready }) {
  if (ready === false) return [h('p.note', null, 'Channel connections aren\'t set up on this server yet. An admin can see what\'s missing on the Admin page.')];
  const ok = channels.filter(c => c.status === 'connected');
  const pitch = mode === 'pitch', white = pitch && me.prices?.pitch_white;
  const form = (label, clean) => toolForm('report', label, [
      field('Channel', connectedPicker(channels)),
      periods(),
      h('div.two', null, field('From', h('input', { name: 'start', type: 'date', required: true, value: ago(30), max: local(new Date()) })), field('To', h('input', { name: 'end', type: 'date', required: true, value: ago(3), max: local(new Date()) }), 'YouTube data is 2 to 3 days behind.')),
      pitch && [h('div.two', null, field('Contact email on the last page', h('input', { name: 'contact', type: 'email', value: me.user.email })), field('Booking link', h('input', { name: 'booking', maxlength: 200 }), 'Optional')),
        h('label.tick', null, h('input', { type: 'checkbox', name: 'revenue' }), h('span', null, 'Include estimated revenue. Usually left out of reports for brands.')),
        !isCreator() && h('label.tick', null, h('input', { type: 'checkbox', name: 'white' }), h('span', null, 'White label: leave out Ping\'s name and logo'))],
    ], d => ({ ...d, mode, revenue: !!d.revenue, white: clean || !!d.white }), clean && 'pitch_white');
  if (pitch && ok.length) return [h('h2', null, 'Is this brand a fit?'), h('p', null, 'Start here. We measure the fit from YouTube\'s own numbers. If the answer is yes, the pitch opens from the result.'), fitForm(ok), brandRequests(),
    h('details', { style: 'margin-top:26px' }, h('summary', null, 'Make a general kit, without a brand'), h('div.stack', null, form(isCreator() ? 'Make my kit' : 'Make the kit', false),
      white && [h('h3', null, 'White-label kit'), h('p', null, 'The same report, without Ping\'s name or logo anywhere in it.'), form('Make it without branding', true)])), channelManager(channels)];
  return [
    h('h2', null, pitch ? (isCreator() ? 'Make my pitch kit' : 'Make a brand pitch kit') : isCreator() ? 'Audit my channel' : 'Audit a channel'),
    ok.length ? form('Run the diagnosis', false) : h('p', null, isCreator() ? 'Connect your channel first. You approve once, and can remove access at any time.' : 'Connect a channel first. The owner approves once, then you can run reports any time.'),
    channelManager(channels)];
}

const SELLS = [['IN', 'India'], ['AE', 'UAE'], ['IN,AE', 'India and the UAE'], ['AE,SA,QA,KW,OM,BH', 'Gulf countries'], ['US', 'United States'], ['US,CA', 'United States and Canada'], ['GB', 'United Kingdom'], ['VN', 'Vietnam'], ['', 'Everywhere']];
const AGES = ['13-17', '18-24', '25-34', '35-44', '45-54', '55-64', '65-'];
/** The brand box with suggestions. Picking one fills in what it sells and the search words; everything stays editable. */
function brandPicker() {
  let shown = [], on = -1, asked = 0, timer, filled = null;
  const box = h('ul.options', { role: 'listbox', id: 'brand-options', 'aria-label': 'Brands', hidden: true });
  const none = h('small', { hidden: true, role: 'status' }, me.ask_brands ? 'We don\'t have this brand yet. ' : 'We don\'t have this brand yet. Fill in what it sells yourself.', me.ask_brands && h('button.link', { type: 'button', style: 'padding:4px 0', onclick: () => askBrand(input.value.trim()) }, 'Ask us to add it'));
  const input = h('input', { name: 'brand', id: 'brand', required: true, minlength: 2, maxlength: 80, placeholder: 'Start typing, e.g. Tata', autocomplete: 'off', role: 'combobox', 'aria-expanded': 'false', 'aria-controls': 'brand-options', 'aria-autocomplete': 'list', oninput: typed, onkeydown: key, onblur: close, onfocus: () => { if (input.value && filled?.name !== input.value) typed(); } });
  function close() { box.hidden = true; on = -1; input.setAttribute('aria-expanded', 'false'); input.removeAttribute('aria-activedescendant'); }
  function mark(i) {
    on = i; [...box.querySelectorAll('[role=option]')].forEach((o, n) => { o.setAttribute('aria-selected', String(n === i)); if (n === i) o.scrollIntoView({ block: 'nearest' }); });
    if (i < 0) input.removeAttribute('aria-activedescendant'); else input.setAttribute('aria-activedescendant', 'brand-' + i);
  }
  function show(list) {
    shown = list; on = -1; input.removeAttribute('aria-activedescendant'); none.hidden = true;
    if (!list.length) return close();
    // mousedown keeps the cursor in the box, so the list doesn't close before the click counts
    box.replaceChildren(...list.map((b, i) => h('li', { role: 'option', id: 'brand-' + i, 'aria-selected': 'false', onmousedown: e => e.preventDefault(), onclick: () => pick(b) }, h('b', null, b.name), h('span', null, b.sells))));
    box.hidden = false; box.scrollTop = 0; input.setAttribute('aria-expanded', 'true');
  }
  /** Takes back what an earlier pick filled in, unless the person changed it. */
  function undo() {
    if (!filled) return;
    for (const [k, v] of Object.entries(filled.put)) { const x = input.form.elements[k]; if (x.value === v) x.value = ''; }
    filled = null;
  }
  function pick(b) {
    undo();
    const put = { about: b.sells, ...(b.words || b.lists ? { topics: b.words || BRANDS.topics(b.lists) } : {}), ...(b.adults ? { restricted: b.adults } : {}) };
    filled = { name: b.name, put: {} }; input.value = b.name;
    for (const [k, v] of Object.entries(put)) { const x = input.form.elements[k]; if (!x.value) { x.value = v; filled.put[k] = v; } }
    if (b.adults) input.form.elements.restricted.closest('details').open = true;
    asked++; clearTimeout(timer); close();
  }
  function typed() {
    if (filled && input.value !== filled.name) undo();
    const q = input.value.trim(), mine = ++asked, own = BRANDS.find(q);
    show(own); clearTimeout(timer);
    if (own.length < 3 && q.length > 2 && !PREVIEW) timer = setTimeout(async () => {
      const more = await api('brands?q=' + encodeURIComponent(q)).catch(() => null);
      if (mine !== asked || document.activeElement !== input) return;
      if (!own.length && !more?.brands.length) { none.hidden = false; return; }
      if (!more) return;
      const have = own.map(b => b.name.toLowerCase());
      const keep = on; show([...own, ...more.brands.filter(b => !have.includes(b.name.toLowerCase()))]); if (keep >= 0) mark(keep);
    }, 450);
  }
  function key(e) {
    if (box.hidden) { if (e.key === 'ArrowDown') { e.preventDefault(); typed(); } return; }
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') { e.preventDefault(); const n = shown.length; mark(e.key === 'ArrowDown' ? (on + 1) % n : (on <= 0 ? n : on) - 1); }
    else if (e.key === 'Enter' && on >= 0) { e.preventDefault(); pick(shown[on]); }
    else if (e.key === 'Escape') { e.preventDefault(); close(); }
  }
  return h('div.combo', null, h('label', { for: 'brand' }, 'Brand'), input, box, none, h('small', null, 'Pick a suggestion, or type any brand and fill in the rest yourself.'));
}
/** "Not in the list?" A name and a website go to Ping's Admin page; an approved brand joins the suggestions for everyone. */
function brandRequests() {
  const list = h('div'), said = { new: ['mid', 'Being checked'], added: ['good', 'Added, you can pick it now'], declined: ['bad', 'Not added'] };
  const load = async () => {
    const d = await api('brands/added').catch(() => null);
    if (!d) return;
    BRANDS.add(d.added);
    list.replaceChildren(...(d.mine.length ? [h('h3', null, 'Brands you asked for'), h('ul.list', null, d.mine.map(r => h('li', null, h('b', null, r.name), ' ', h('span.tag.' + said[r.status][0], null, said[r.status][1]), r.status === 'declined' && r.note && h('div.small.soft', null, r.note))))] : []));
  };
  const b = h('button.btn', { type: 'submit' }, 'Send the request');
  const form = h('form.stack', { onsubmit: async e => {
    e.preventDefault(); const f = e.target.elements;
    if (BRANDS.has(f.asked.value)) return toast(`${f.asked.value.trim()} is already in the suggestions. Type its name in the Brand box.`);
    b.disabled = true;
    try { await api('brands/request', 'POST', { name: f.asked.value, website: f.website.value }); e.target.reset(); toast('Sent. We\'ll check the brand, and you\'ll see the answer here.'); await load(); } catch (x) { toast(x.message); } finally { b.disabled = false; }
  } }, h('div.two', null, field('Brand name', h('input', { name: 'asked', id: 'asked', required: true, minlength: 2, maxlength: 80 })), field('Its website', h('input', { name: 'website', required: true, minlength: 4, maxlength: 200, inputmode: 'url', autocapitalize: 'none', placeholder: 'www.brand.com' }))),
    h('p.small.soft', null, 'The Ping team checks every request. After that the brand shows up in the suggestions, with what it sells.'), h('div', null, b));
  if (!PREVIEW) load();                              // creators get the added brands even while asking is closed
  return me.ask_brands && [h('details', { id: 'ask-brand', style: 'margin-top:14px' }, h('summary', null, 'Can\'t find the brand? Ask us to add it'), h('div.stack', null, form)), list];
}
function askBrand(name) {
  const d = document.getElementById('ask-brand'), i = document.getElementById('asked');
  d.open = true; i.value = name; i.form.elements.website.focus(); d.scrollIntoView({ block: 'center' });
}
/** One request on the Admin page: look at the website, fill in what it sells, add it or say no. */
function brandRow(r, done) {
  const v = (x, o) => h('input', { value: x, ...o }), name = v(r.name, { maxlength: 80 }), sells = v(r.sells, { maxlength: 200, placeholder: 'e.g. steel bottles and lunch boxes' }), topics = v(r.topics, { maxlength: 600, placeholder: 'bottle, tiffin, lunch box, kitchen' }), note = v(r.note, { maxlength: 200, placeholder: 'e.g. We couldn\'t find this company' });
  const kind = select('', [['', 'Choose a kind to fill in the words'], ...Object.entries(BRANDS.words).map(([k, w]) => [k, w.split(', ').slice(0, 5).join(', ')])], '');
  kind.onchange = () => { if (kind.value) topics.value = BRANDS.topics([kind.value]); };
  const adults = select('', [['', 'No'], ['alcohol', 'Alcohol'], ['tobacco', 'Tobacco or vaping'], ['gambling', 'Betting or gambling'], ['adult', 'Something else for 18+']], r.adults);
  const send = async status => { await api('admin/brands/' + r.id, 'POST', { status, name: name.value, sells: sells.value, topics: topics.value, adults: adults.value, note: note.value }); toast(status === 'added' ? `${name.value} is in the suggestions now.` : 'Saved. The creator sees the answer.'); done(); };
  return h('li.stack', null, h('div', null, h('b', null, r.name), ' ', out(r.website, r.website.replace('https://', '')), ' ', h('span.tag.' + { new: 'mid', added: 'good', declined: 'bad' }[r.status], null, { new: 'Waiting', added: 'Added', declined: 'Not added' }[r.status]), h('div.small.soft', null, `Asked by ${r.email} on ${new Date(r.at * 1000).toLocaleDateString('en-IN', { day: 'numeric', month: 'short' })}`)),
    h('details', { open: r.status === 'new' }, h('summary', null, r.status === 'new' ? 'Check and answer' : 'Change'), h('div.stack', null, h('div.two', null, field('Name', name), field('What it sells', sells)), field('Kind of product', kind), field('Words viewers use for it', topics, 'Separated by commas. Add Hindi words too.'), h('div.two', null, field('For adults only?', adults), field('Reason, if not added', note, 'The creator sees this.')),
      h('div.row', null, act('Add to the suggestions', () => send('added'), 'btn.go'), act('Don\'t add', () => send('declined'))))));
}
/** What the brand sells and to whom. Everything else in the check is measured. */
function fitForm(ok) {
  return toolForm('fit', 'Check the fit', [
    field('Channel', connectedPicker(ok)),
    h('div.two', null, brandPicker(), field('What does the brand sell?', h('input', { name: 'about', required: true, minlength: 3, maxlength: 300, placeholder: 'e.g. packaged spices for home cooks' }), 'Filled in when you pick a brand. Check it, and change it if this campaign is for one product.')),
    field('Words viewers use for it', h('input', { name: 'topics', required: true, minlength: 2, maxlength: 600, placeholder: 'recipe, cooking, masala, spices, मसाला' }), 'Separated by commas. We look for these in video titles and comments, so add words in your viewers\' languages too.'),
    h('div.two', null, field('Where does it sell?', select('countries', SELLS, 'IN')), field('For whom?', select('gender', [['any', 'Everyone'], ['female', 'Mostly women'], ['male', 'Mostly men']], 'any'))),
    h('div.two', null, field('Customer age, from', select('age_from', AGES.map(a => [a, a.split('-')[0]]), '18-24')), field('Up to', select('age_to', AGES.map(a => [a, a.split('-')[1] || '65 and over']), '45-54'))),
    h('details', null, h('summary', null, 'More about the brand'), h('div.stack', null,
      field('Is it for adults only?', select('restricted', [['', 'No'], ['alcohol', 'Yes, alcohol'], ['tobacco', 'Yes, tobacco or vaping'], ['gambling', 'Yes, betting or gambling'], ['adult', 'Yes, something else for 18+']], '')),
      field('Its competitors', h('input', { name: 'competitors', maxlength: 300, placeholder: 'e.g. Everest, MDH' }), 'We check if one of them sponsored a video in the last 90 days.'),
      h('div.two', null, field('Price range', h('input', { name: 'price', maxlength: 80, placeholder: 'e.g. ₹50 to ₹300' })), field('Goal of the campaign', h('input', { name: 'goal', maxlength: 200, placeholder: 'e.g. launch of a new masala' }))))),
    h('label.tick', null, h('input', { type: 'checkbox', name: 'trouble' }), h('span', null, 'The channel has a strike, a legal dispute or bad press right now')),
    h('p.small.soft', null, isCreator() && me.prices?.fit ? `A check counts whatever the answer is. After the free ones it costs ${rupees(me.prices.fit)}.` : 'A check counts whatever the answer is.'),
  ], d => ({ ...d, trouble: !!d.trouble }));
}
/** The result of a check. Only a yes opens the pitch. */
function fitReport(d, job) {
  const yes = d.verdict === 'Strong fit' || d.verdict === 'Possible fit', tag = { 'Strong fit': 'good', 'Not recommended': 'bad' }[d.verdict] || 'mid';
  const pitch = (label, white, q) => toolForm('report', label, [periods(), h('div.two', null, field('From', h('input', { name: 'start', type: 'date', required: true, value: ago(30), max: local(new Date()) })), field('To', h('input', { name: 'end', type: 'date', required: true, value: ago(3), max: local(new Date()) }))),
    h('div.two', null, field('Contact email on the last page', h('input', { name: 'contact', type: 'email', value: me.user.email })), field('Booking link', h('input', { name: 'booking', maxlength: 200 }), 'Optional')),
    !white && !isCreator() && h('label.tick', null, h('input', { type: 'checkbox', name: 'white' }), h('span', null, 'White label: leave out Ping\'s name and logo'))],
    x => ({ ...x, channel_id: d.channel.id, mode: 'pitch', fit: job.id, white: white || !!x.white }), q);
  return [
    h('div.row', null, h('span.tag.' + tag, { style: 'font-size:1.05rem;padding:6px 18px' }, d.verdict), d.score != null && h('b', { style: 'font-size:1.4rem' }, `${d.score} of 100`)),
    h('p.lead', null, d.why),
    d.blocks.length > 1 && block('Also against it', bullets(d.blocks.slice(1))),
    block('How the score is made', h('div.scroll', null, h('table', null, h('thead', null, h('tr', null, ['Part', 'Points', 'What we measured', 'Source'].map(x => h('th', null, x)))), h('tbody', null, d.parts.map(p => h('tr', null, h('td', null, h('b', null, p.name)), h('td', { style: 'white-space:nowrap' }, p.known ? `${p.points} of ${p.max}` : 'Not available'), h('td', null, p.finding), h('td.small.soft', null, p.source)))))),
      d.score != null && d.parts.some(p => !p.known) && h('p.small.soft', null, `The score rests on ${d.parts.filter(p => p.known).length} of 5 parts. The others could not be measured, so the rest was scaled to 100.`)),
    d.cautions.length ? block('Keep in mind', bullets(d.cautions)) : null,
    d.suggestions.length ? block('Kinds of brands that suit this channel better', h('ul.list', null, d.suggestions.map(s => h('li', null, h('b', null, s.category), h('div.small.soft', null, s.why))))) : null,
    yes ? h('section.stack', { style: 'border-top:2px solid var(--navy);padding-top:24px' }, h('h2', null, `Make the pitch for ${d.brand}`), h('p', null, 'The full report for the brand: this result with its proof, what viewers wrote, two video ideas and the channel\'s numbers.'), pitch('Make the pitch', false, 'pitch'),
      isCreator() && me.prices?.pitch_white && h('details', null, h('summary', null, 'Make it without Ping\'s name or logo'), h('div.stack', null, pitch('Make it without branding', true, 'pitch_white'))))
      : h('p', null, 'No pitch is made for this brand, so there is nothing to pay for one.'),
    h('div', null, h('a.btn', { href: '#pitch' }, 'Check another brand'))];
}

function channelManager(list) {
  const staff = me.user.role !== 'creator';
  const STATUS = { connected: ['good', 'Connected'], pending: ['mid', 'Waiting for the owner'], revoked: ['bad', 'Access removed'] };
  const out = h('div');
  const form = staff && h('form.stack', { onsubmit: async e => {
    e.preventDefault();
    try {
      const d = Object.fromEntries(new FormData(e.target));
      const r = await api('channels/invite', 'POST', { ...d, revenue: !!d.revenue });
      const text = `Hello,\n\nPing Network would like view-only access to your YouTube channel's statistics so we can review its performance with you.\n\nPlease open this link, sign in with the Google account that owns the channel, and click Allow:\n${r.link}\n\nWe can only view analytics. We can't upload, edit or delete anything. You can remove access any time at https://myaccount.google.com/permissions\n\nThe link works once and is valid for 7 days.\n\nPing Network`;
      out.replaceChildren(h('div.note.stack', null, h('b', null, `Send this link to the owner of ${r.channel}`), h('div.copy', { style: 'background:#fff' }, r.link), h('div.row', null, copyBtn('Copy link', r.link), copyBtn('Copy full message', text),
        h('a.btn.small', { href: `mailto:${encodeURIComponent(d.owner_email)}?subject=${encodeURIComponent('Please connect your YouTube channel to Ping Network')}&body=${encodeURIComponent(text)}` }, 'Open in email'))));
      e.target.reset();
    } catch (x) { toast(x.message); }
  } }, h('div.two', null, field('Channel', h('input', { name: 'channel_id', required: true, placeholder: '@indiafoodnetwork', maxlength: 200 }), 'Its @handle, link or ID.'), field('Owner\'s email', h('input', { name: 'owner_email', type: 'email', required: true }))),
    field('Note', h('input', { name: 'note', maxlength: 200, placeholder: 'e.g. for the Diwali campaign' }), 'Optional'),
    h('label.tick', null, h('input', { type: 'checkbox', name: 'revenue' }), h('span', null, 'Also ask for revenue data')), h('div', null, h('button.btn', { type: 'submit' }, 'Create invite link')));
  return h('section.stack', { style: 'margin-top:26px' }, h('h2', null, staff ? 'Channels' : 'My channel'),
    list.length ? h('ul.list', null, list.map(c => { const [cls, t] = STATUS[c.status] || ['', c.status]; return h('li.row', { style: 'justify-content:space-between' }, h('div', null, h('b', null, c.channel_title || c.channel_id), h('div.small.soft', null, [c.owner_email, c.note].filter(Boolean).join(', '))),
      h('div.row', null, h('span.tag.' + (cls || 'x'), null, t), sure('Remove', 'Press again to remove', async () => { await api('channels/' + encodeURIComponent(c.channel_id), 'DELETE'); route(); }))); })) : null,
    staff ? h('details', { open: !list.length }, h('summary', null, 'Invite a channel owner'), form, out)
      : h('div', null, act('Connect my channel', async () => toGoogle((await api('channels/connect', 'POST')).url)), h('p.small.soft', { style: 'margin-top:8px' }, 'You approve view-only access with Google. The Ping team can see this data too, so they can help you.')));
}
function copyBtn(label, text) { return act(label, async b => { try { await navigator.clipboard.writeText(text); b.textContent = 'Copied'; setTimeout(() => b.textContent = label, 2000); } catch { throw new Error('Couldn\'t copy. Select the text and copy it by hand.'); } }, 'btn.small'); }

function experiments() {
  if (quick) return null;
  const box = h('section.stack', { style: 'margin-top:26px' }, h('h2', null, 'Experiments'));
  api('matcher/experiments').then(({ experiments: a }) => box.append(...(a.length ? a.map(x => {
    const r = x.result, up = l => { const i = h('input', { type: 'file', accept: '.csv', onchange: async () => { try { const f = new FormData(); f.append('label', l); f.append('file', i.files[0]); const d = await api(`matcher/experiments/${x.id}/csv`, 'POST', f); toast(`Saved ${d.rows} rows (${l}).`); route(); } catch (e) { toast(e.message); } } }); return field(l === 'before' ? 'CSV for the 14 days before' : 'CSV for the 14 days after', i); };
    return h('details.list', null, h('summary', null, `${x.our_title} (changed ${day(x.change_date)})`), h('div.stack', null, h('p', null, x.change_summary), h('p.small.soft', null, `Target: ${x.target_title}`),
      r.has_before && r.has_after ? h('div.figs', null, fig(num(r.after_total_suggested_views), `views from suggested videos, before: ${num(r.before_total_suggested_views)}`), fig(num(r.after_target_views), `views from the target video, before: ${num(r.before_target_views)}`)) : h('p.small', null, 'Export both files from YouTube Studio: Analytics, Advanced mode, your video, Traffic source, Suggested videos, Export as CSV.'),
      h('div.two', null, up('before'), up('after')))); }) : [h('p.soft', null, 'After a comparison, save what you changed there. Then check here if it brought more suggested views.')]))).catch(() => box.remove());
  return box;
}

async function toolPage(t) {
  if (!me.user) return samplePage(t);
  show(head(t), h('div.wrap.body', null, h('p.soft', null, 'Loading...')));
  const mine = ++poll;
  const [c, j] = await Promise.all([api('channels'), api('jobs?tool=' + t.id)]);
  if (mine !== poll) return;
  show(head(t), h('div.wrap.body', null, h('div.split', null, h('div.stack', null, FORMS[t.id](c)),
    h('aside.stack', null, h('h2', null, 'Your reports'), j.jobs.length ? h('ul.list', null, j.jobs.map(x => h('li', null, h('a', { href: '#job-' + x.id }, x.title || 'Report'), h('div.small.soft', null, when(x))))) : h('p.soft', null, 'Nothing yet. Your first report will show here.'),
      h('p.small.soft', null, `Reports are deleted after ${j.days} days. Download the ones you want to keep.`), h('a.btn.sample', { href: '#sample-' + t.id }, 'See a sample report'), rules(t.id))))); 
  fillWish(t.id);
}

/* ---------- reports ---------- */
async function samplePage(t) {
  const mine = ++poll;
  const d = PREVIEW ? PREVIEW.samples[t.id] : await fetch(`${ROOT}/samples/${t.id}.json`).then(r => r.json());
  if (mine !== poll) return;
  const pdf = t.id !== 'matcher' && t.id !== 'reupload';
  show(head(t), h('div.sample', null, h('div.wrap', null, h('b', null, 'This is a sample report. The channel, people and numbers are invented.'), me.user ? h('a.btn.small', { href: '#' + t.id }, 'Make a real one') : !PREVIEW && signIn('btn.small'))),
    h('div.wrap.body', null, title(d, pdf && !PREVIEW && h('a.btn', { href: `${ROOT}/samples/${t.id}.pdf`, download: `Sample-${t.id}.pdf` }, 'Download sample PDF')), RENDER[t.id](d, { id: null, review: null })));
  jump();
}
function title(d, ...buttons) {
  const pic = safe(d.channel?.thumbnail), text = brief(d);
  return h('div.row', { style: 'justify-content:space-between' }, h('div.row', { style: 'flex:1 1 320px;flex-wrap:nowrap' }, pic && h('img.face', { src: pic, alt: '', width: 64, height: 64 }), h('h2', { style: 'font-size:2rem;max-width:26ch' }, d.title)),
    h('div.row.acts', null, buttons, text && copyBtn('Copy short summary', text)));
}
/** A few lines to paste into WhatsApp or an email. Only what the report itself says. */
function brief(d) {
  const L = [], add = (t, a) => a && a.length && L.push('', `*${t}*`, ...a.slice(0, 3).map(x => '• ' + String(x.text || x).split('\n').slice(0, 2).join('. ')));
  if (d.kind === 'video') { L.push(`*${d.video.title}*`, d.report.headline, d.receipt && d.receipt.read < 20 ? `From ${num(d.receipt.read)} comments` : `Mood: ${d.report.sentiment.positive_pct}% positive, from ${num(d.receipt ? d.receipt.read : d.comments_read)} comments`); add('Do next', d.report.action_items); }
  else if (d.kind === 'diagnosis' || d.kind === 'pitch') {
    L.push(`*${d.channel.title}*, ${day(d.start)} to ${day(d.end)}`);
    if (d.brandfit) L.push(`${d.brand}: ${d.brandfit.verdict}. ${d.brandfit.headline}`);
    for (const [l, v] of d.tiles.slice(0, 4)) L.push(`${l}: ${v}${d.changes?.[l] ? ` (${d.changes[l].text})` : ''}`);
    add('Working', d.takeaways?.working); add('Needs fixing', d.takeaways?.fixing); add('Do first', d.takeaways?.next_actions); add('Why it fits', d.brandfit?.reasons_for);
  } else return '';
  return [...L, '', d.sample ? 'Ping Network Creator Suite, sample data' : 'Ping Network Creator Suite'].join('\n');
}
/** Links to each part of a long report. */
function jump() {
  const body = main.querySelector('.body'), heads = [...body.querySelectorAll('h2')].slice(1);
  if (heads.length < 5) return;
  body.children[0].after(h('nav.jump', { 'aria-label': 'Parts of this report' }, heads.map(x => h('button', { type: 'button', onclick: () => x.scrollIntoView({ behavior: matchMedia('(prefers-reduced-motion:reduce)').matches ? 'auto' : 'smooth' }) }, x.textContent.replace('What viewers say: ', 'Viewers: ')))));
}

/** Creators read this before they download. The link's told=1 is what lets the server keep Ping's copy. */
const TOLD = {
  audience: 'When you download this report, Ping Network gets a copy too, so our team can help you.',
  pitch: 'When you download this pitch kit, Ping Network gets a copy too, so we can help you find brands.',
  diagnosis: 'When you download this report, Ping Network gets a copy too, including your channel\'s private analytics, so our team can help you.',
  reupload: 'When you download this list, Ping Network gets a copy too, so we can help you with the reuploads.',
};
const told = id => isCreator() && h('p.told', null, TOLD[id], ` Want Ping\'s copy removed? Write to ${SUPPORT}.`);
const file = (job, kind) => `${ROOT}/api/jobs/${job}/${kind}${isCreator() ? '?told=1' : ''}`;

async function jobPage(id) {
  const mine = ++poll;
  let j;
  const tick = async () => {
    try { j = await api('jobs/' + encodeURIComponent(id)); } catch (e) { if (mine === poll) show(h('div.wrap.body', null, h('p.note.err', null, e.message))); return; }
    if (mine !== poll) return;
    const t = tool(j.tool);
    frame(t.id);
    if (j.status === 'done') {
      await load();
      if (mine !== poll) return;
      show(head(t), h('div.wrap.body', null, title(j.result, j.has_pdf && told(t.id), j.has_pdf && h('a.btn.go', { href: file(j.id, 'pdf') }, 'Download PDF'), sure('Delete', 'Press again to delete', async () => { await api('jobs/' + j.id, 'DELETE'); location.hash = t.id; })), engineNote(j.result.engine), notes(j.result.notes), RENDER[t.id](j.result, j), j.result.checked && t.id !== 'pitch' && t.id !== 'diagnosis' && h('p.soft.small', null, j.result.checked)));
      return jump();
    }
    if (j.status === 'failed') { await load(); return show(head(t), h('div.wrap.body', null, h('p.note.err', null, j.error), h('p', null, 'This run wasn\'t counted.'), h('div', null, h('a.btn', { href: '#' + t.id }, 'Try again')))); }
    show(head(t), h('div.wrap', null, h('div.busy', null, h('div.dial', { role: 'progressbar', 'aria-valuenow': Math.round(j.progress * 100), 'aria-valuemin': 0, 'aria-valuemax': 100, 'aria-label': 'Progress' }, donut([[Math.max(1, j.progress * 100), '#0296ff']]), h('b', null, `${Math.round(j.progress * 100)}%`)), h('h2', { 'aria-live': 'polite' }, `${j.step}`), h('p.soft', null, 'You can leave this page. The report will be waiting in your list.'))));
    setTimeout(() => mine === poll && tick(), 2000);
  };
  await tick();
}

const cellNum = v => v == null ? '-' : typeof v === 'number' ? num(v) : String(v);
const fig = (v, l, c) => h('div', null, h('b', null, v), h('span', null, l), c && h('em.' + (c.up ? 'up' : c.down ? 'down' : 'flat'), null, c.text));
const thumb = id => h('img.th', { src: `https://i.ytimg.com/vi/${encodeURIComponent(id)}/mqdefault.jpg`, alt: '', loading: 'lazy', width: 96, height: 54 });
/** A ring from shares of 100. Each part is drawn to scale. */
function donut(parts) {
  let at = 0;
  const gap = parts.length > 1 ? .8 : 0, one = ([n, c]) => { const x = n > 0 ? `<circle cx="60" cy="60" r="50" pathLength="100" stroke="${c}" stroke-dasharray="${Math.max(n - gap, .4)} 100" stroke-dashoffset="${-at}"/>` : ''; at += n; return x; };
  return svg('donut', '0 0 120 120', `<g fill="none" stroke-width="13" transform="rotate(-90 60 60)"><circle cx="60" cy="60" r="50" stroke="#e3effc"/>${parts.map(([n, c]) => one([Number(n) || 0, c])).join('')}</g>`);
}
function mood(s) {
  const p = [[s.positive_pct ?? s.positive, '#0296ff', 'Positive'], [s.neutral_pct ?? s.neutral, '#9dcfff', 'Neutral'], [s.negative_pct ?? s.negative, '#ff5c41', 'Negative']];
  return h('div.mood', { role: 'img', 'aria-label': p.map(x => `${x[2]} ${x[0]}%`).join(', ') }, h('div.dial', null, donut(p), h('b', null, `${p[0][0]}%`)), h('ul', null, p.map(([n, c, t]) => h('li', null, h('i', { style: `background:${c}` }), h('b', null, `${n}%`), t))));
}
const quote = (ids, q, n = 1) => (ids || []).map(i => q[i]).filter(Boolean).slice(0, n).map(c => h('blockquote', null, c.text, h('div.small.soft', null, `${num(c.likes)} like${c.likes === 1 ? '' : 's'}`, c.link && [' ', h('a', { href: c.link, target: '_blank', rel: 'noopener' }, 'Open on YouTube')])));
const topics = (a, q) => a.map(x => h('div.theme', null, h('div.pc', null, x.comments ? `${num(x.comments)}` : x.share_pct + '%', x.comments && h('div.small.soft', { style: 'font-size:.7rem;font-weight:400' }, x.comments === 1 ? 'comment' : 'comments')), h('div', null, h('h3', null, x.name), x.summary && h('p', null, x.moods?.length ? `Intent: ${x.summary}` : x.summary), x.moods?.length === 4 && h('p.soft.small', null, `Mood of these comments: ${num(x.moods[0])} positive, ${num(x.moods[1])} neutral or mixed, ${num(x.moods[2])} negative.`), x.count && h('p.soft.small', null, x.count), quote(x.example_ids, q))));
const asks = (t, a, q) => a.length ? h('section', null, h('h3', { style: 'margin-bottom:6px' }, t), h('ul.bul', null, a.map(x => h('li', null, x.text, h('span.soft.small', null, said(x)), x.status && h('div.small.soft', null, x.status), quote(x.example_ids, q, x.show || 1))))) : null;

/** A counted suggestion: title, how to do it, and its count in small print. */
const tip = t => { const [a, ...b] = t.split('\n'); return b.length ? h('div', null, h('b', null, a), b.map((x, i) => i === b.length - 1 ? h('div.small.soft', null, x) : h('div', null, x))) : t; };
const said = x => x.count ? ` (${x.count})` : ` (about ${x.mentions})`;
const engineNote = e => e?.limits?.length ? h('div.note', null, h('b', null, 'Before you rely on this report'), h('ul.bul', null, e.limits.map(x => h('li', null, x)))) : null;
const RENDER = {
  audience(d) {
    const q = d.quotes;
    if (d.kind === 'channel') {
      const p = d.profile, v = d.voice || {};
      const habit = x => h('div.stack', null, h('h3', null, x.title), h('div.small.soft', null, x.count, x.detail && ` ${x.detail}`), h('div.small.soft', null, x.where), x.text && h('p', null, x.text), quote(x.example_ids, q, 2));
      return [h('p.lead', null, v.lead || p.headline), h('div.cols', null, h('div.stack', null, v.lead && h('p', null, h('b', null, p.headline)), h('p', null, p.summary), h('p', null, p.audience_snapshot)), h('div.stack', null, h('h3', null, `Mood across ${d.videos_read} videos and ${num(d.comments_read)} comments`), mood(p.sentiment), h('p', null, p.sentiment.mood))),
        v.why?.length && block('Why viewers come back to your channel', h('p.soft.small', null, 'What your videos mean to the people who wrote. A reason counts only when the comment itself says it.'), v.why.map(habit)),
        v.asks?.length && block('What they ask for again and again', h('p.soft.small', null, 'The same question, wish or problem on more than one of your videos.'), v.asks.map(habit)),
        block('What the audience cares about', topics(p.interests, q)),
        block('Brands that could suit your channel', h('div.scroll', null, h('table', null, h('thead', null, h('tr', null, ['Category', 'Fit', 'Why'].map(x => h('th', null, x)))), h('tbody', null, p.brand_fit.map(b => h('tr', null, h('td', null, h('b', null, b.category)), h('td', null, b.fit), h('td', null, b.why))))))),
        h('p.soft.small', null, 'The PDF has the full guide, with video moods, past sponsors and your next steps.'),
        h('div.note', null, h('b', null, 'Want Ping to pitch you to brands?'), h('p', null, 'Join Kaaching, Ping\'s place for creators and brand deals.'), h('a.btn.go', { href: 'https://kaaching.pingnetwork.in/', target: '_blank', rel: 'noopener' }, 'Join Kaaching'))];
    }
    const r = d.report;
    const n = r.numbers, tile = (v, t, more) => h('div', null, fig(num(v), t), h('div.small.soft', null, more)), of = (k, w) => `${num(n[k])} ${w}${n[k] === 1 ? '' : 's'}`;
    const opp = o => h('div.theme', { style: 'display:block' }, h('div', null, h('span.tag.' + (o.strength === 'Strong' ? 'good' : 'mid'), null, o.strength === 'Early sign' ? o.strength : `${o.strength} demand`)), h('div', null, h('h3', { style: 'margin-top:6px' }, o.title || `A video about: ${o.topic}`), h('p.soft.small', null, `${o.format}. ${o.topic}`),
      o.hook && h('p', null, `Opening line: “${o.hook}”`), h('p.soft.small', null, `${o.evidence} ${o.share_of_top}% of the comments behind this video's biggest need.`), quote(o.example_ids, q, 2)));
    return [n?.comments && h('div.figs', null, tile(n.comments, 'different comments', 'each counted once'), tile(n.points, 'classified points', `across ${of('topics', 'topic')}`), tile(n.asking, 'ask a question', `in ${of('question_topics', 'topic')}`), tile(n.requesting, 'request something', `in ${of('request_topics', 'topic')}`)),
      h('p.lead', null, r.headline),
      h('div.cols', null, h('div.stack', null, r.summary.split('\n').map(x => h('p', null, x))), h('div.stack', null, h('h3', null, `Mood in ${num(d.receipt ? d.receipt.read - d.receipt.no_mood : d.comments_read)} comments`), d.receipt && (d.receipt.read < 20 || !(r.sentiment.positive_pct + r.sentiment.neutral_pct + r.sentiment.negative_pct)) ? h('p.soft', null, 'Too few clear comments to give percentages.') : mood(r.sentiment), h('p', null, r.sentiment.mood))),
      r.why?.length && block('Why viewers come back', h('p.soft.small', null, 'What this video means to the people who wrote, beside what they ask for. A reason counts only when the comment itself says it.'), r.why.map(x => h('div.stack', null, h('h3', null, x.title), h('div.small.soft', null, x.count, x.detail && ` ${x.detail}`), x.text && h('p', null, x.text), quote(x.example_ids, q, 2)))),
      r.opportunities?.length && block('Audience-driven content opportunities', h('p.soft.small', null, 'Video ideas that come from these comments. Demand compares the needs within this video only. It says nothing about how a new video will do.'), r.opportunities.map(opp)),
      h('div.cols', null, block('Do next', bullets(r.action_items.map(tip), 'num')), block('Video ideas from viewers', bullets(r.video_ideas.map(tip)))),
      block('What they talk about', topics(r.themes, q)),
      block('In their words', h('div.cols', null, asks('Questions', r.questions, q), asks('Requests', r.requests, q), asks('Complaints', r.complaints, q), asks('Praise', r.praise, q))),
      r.reading?.length && block('How to read the numbers', bullets(r.reading)),
      r.check?.some(x => x[1]) && block("How the second AI's check ended", h('table', null, h('tbody', null, r.check.filter(x => x[1]).map(([t, v]) => h('tr', null, h('td', null, t), h('td', { style: 'text-align:right' }, h('b', null, num(v))))))))];
  },

  reupload(d, job) {
    const o = d.original, st = d.stats, dec = { ...(job.review?.decisions || {}) }, opened = new Set(job.review?.opened || []);
    const TYPE = { full_reupload: 'Full reupload', translated_or_dubbed: 'Translated or dubbed', clip: 'Clip', compilation: 'Compilation', reaction_or_commentary: 'Reaction or commentary', same_topic_not_copy: 'Same topic, not a copy', unclear: 'Unclear' };
    const foot = h('div');
    const save = () => job.id ? api(`jobs/${job.id}/review`, 'PUT', { decisions: dec, opened: [...opened] }) : Promise.resolve();
    const shield = h('section.shield'), list = h('div', null);
    const ask = h('a.btn', { href: `mailto:${SUPPORT}?subject=${encodeURIComponent('Ping Shield: copies of my video')}&body=${encodeURIComponent(`Hi Ping Shield team,\n\nI think my video is being reuploaded. Please contact me.\n\nMy video: ${o.title || ''}\n${o.id ? watch(o.id) : ''}\nMy phone number: \n`)}` }, 'Talk to the Ping Shield team');
    const redraw = () => { const n = Object.values(dec).filter(v => v === 'yes').length; shield.replaceChildren(h('h2', null, 'Want the copies taken down?'), h('p', null, !d.matches.length ? 'Seen a copy that this scan missed? Tell the Ping Shield team.' : n ? `You marked ${n} ${n === 1 ? 'copy' : 'copies'}. Ping Shield checks the rights and files the removal requests.` : 'Watch a match and mark it as a copy. Ping Shield then checks the rights and files the removal requests.'),
      h('div.row', null, d.matches.length ? h('button.btn.go', { type: 'button', onclick: () => { if (!n) toast('First mark at least one match as a copy.'); (n ? foot : list).scrollIntoView({ behavior: 'smooth', block: 'start' }); } }, n ? `Send ${n} to Ping Shield` : 'Send to Ping Shield') : null, ask)); foot.replaceChildren(n ? caseForm(n, d, job) : h('p.soft', null, 'Open a match, watch it, then mark it. Matches you mark as copies can be sent to Ping Shield.')); };
    const card = m => {
      const v = m.video, w = h('div'), said = Math.max(m.transcript ?? -1, m.transcript_ai ?? -1);
      const draw = () => w.replaceChildren(opened.has(m.id) ? h('div.stack', null,
        job.id ? h('iframe', { src: `https://www.youtube-nocookie.com/embed/${encodeURIComponent(m.id)}?start=${Math.floor(Math.min(...m.overlaps.map(x => x.cand_start), 1e9) % 1e9)}`, title: v.title, allowfullscreen: true, loading: 'lazy', referrerpolicy: 'strict-origin-when-cross-origin' }) : h('p.note', null, 'In a real scan the video plays here, from the copied part.'),
        h('div.seg', null, [['yes', 'It\'s a copy'], ['no', 'Not a copy']].map(([k, t]) => h('button.btn.small', { type: 'button', 'aria-pressed': String(dec[m.id] === k), onclick: () => { if (dec[m.id] === k) delete dec[m.id]; else dec[m.id] = k; draw(); redraw(); save().catch(e => toast(e.message)); } }, t)), h('a.btn.small', { href: job.id ? watch(m.id) : '#sample-reupload', target: job.id && '_blank', rel: 'noopener' }, 'Open on YouTube')))
        : h('button.btn.small', { type: 'button', onclick: () => { opened.add(m.id); draw(); save().catch(() => {}); } }, 'Watch and decide'));
      draw();
      return h('article.match', null, h('div.shot.stack', null, h('img', { src: safe(v.thumbnail), alt: '', loading: 'lazy' }), h('div', null, h('span.score', null, m.combined + '%'), h('div.small.soft', null, 'match score'))),
        h('div.stack', { style: 'gap:9px' }, h('h3', null, v.title), h('p.small.soft', null, `${v.channel}, ${num(v.views)} views, uploaded ${day(v.published_at)}`), h('div.row', { style: 'gap:8px' }, h('span.tag.' + ({ strong: 'bad', possible: 'mid' }[m.band] || 'x'), null, { strong: 'Strong match', possible: 'Possible match', weak: 'Weak match' }[m.band]), m.copy_type && h('span.tag', null, TYPE[m.copy_type])),
          m.explanation && h('p', null, m.explanation),
          m.unproven && h('p.note.small', null, 'It looks very close, but our check did not find enough of the same words in both videos. Watch it before you decide.'),
          h('p.small.soft', null, [said >= 0 && `Words ${said}%`, m.thumbnail != null && `Thumbnail ${m.thumbnail}%`, m.metadata != null && `Details ${m.metadata}%`].filter(Boolean).join(', ')),
          m.overlaps.length && o.duration_s ? h('div', null, h('div.lane', { role: 'img', 'aria-label': 'Copied part of your video' }, m.overlaps.map(x => h('i', { style: `left:${100 * x.orig_start / o.duration_s}%;width:${100 * (x.orig_end - x.orig_start) / o.duration_s}%` }))), h('div.small', null, `Copied from your video: ${m.overlaps.map(x => `${clock(x.orig_start)} to ${clock(x.orig_end)}`).join(', ')}`)) : null, w));
    };
    redraw();
    return [h('p.lead', null, d.matches.length ? `${d.matches.filter(m => m.band === 'strong').length} strong and ${d.matches.filter(m => m.band === 'possible').length} possible matches in ${st.candidates_found} videos checked` : `No likely copies in the ${st.candidates_found} videos checked`),
      h('p.soft', null, `Original: ${o.channel}, on YouTube ${day(o.published_at)}. First published on ${d.first_platform}${d.first_date ? ', ' + day(d.first_date) : ''}. A score is a signal, not proof: reactions, fair use and licensed reposts are possible.`),
      shield, (list.append(...d.matches.map(card)), list), d.matches.length ? foot : null, job.id && d.matches.length ? h('div', null, told('reupload'), h('a', { href: file(job.id, 'csv') }, 'Download all matches (CSV)')) : null];
  },

  matcher(d, job) {
    if (d.kind === 'ranks') {
      const found = d.rows.filter(r => r.our_best_position).length;
      return [h('p.lead', null, `${d.channel.title} shows up for ${found} of ${d.rows.length} keywords, ${d.rows.filter(r => r.our_best_position && r.our_best_position <= 10).length} of them in the top 10`), h('div.scroll', null, h('table', null, h('thead', null, h('tr', null, ['Keyword', 'Your position', 'Your video', 'Top result'].map(x => h('th', null, x)))), h('tbody', null, d.rows.map(r => h('tr', null, h('td', null, h('b', null, r.keyword)), h('td', null, r.error ? 'Not checked' : r.our_best_position ? h('b.rank', null, `#${r.our_best_position}`) : r.results_checked >= 100 ? 'Below 100' : `Not in the ${r.results_checked} results we could read`), h('td', null, r.our_video_id ? out(watch(r.our_video_id), r.our_video) : ''), h('td', null, topResult(r)))))))];
    }
    const p = d.presence, o = d.observed;
    const verdict = !o.runs_ok ? 'We couldn\'t see YouTube\'s suggestions this time' : p.exact.length ? `Yes, your video already shows up next to the target, best at number ${p.exact[0].best_position}` : p.same_channel.length ? 'Other videos from your channel show up next to the target, but not this one' : 'Your video doesn\'t show up next to the target yet';
    return [h('p.lead', null, verdict), h('p.soft', null, `Target: ${d.target.title}, ${d.target.channel}. ${o.runs_ok ? `Checked ${o.runs_ok} times without signing in, so real viewers may see other videos.` : ''}`),
      Object.entries(d.recs).map(([name, r]) => r.error ? h('p.note.err', null, `${name}: ${r.error}`) : h('div.stack', { style: 'gap:36px' },
        Object.keys(d.recs).length > 1 && h('h2', null, `${name}'s suggestions`),
        r.flagged.length ? h('p.note.err', null, `Don't use these as they are: they mention another creator (${r.flagged.join(', ')}). YouTube treats that as misleading.`) : null,
        h('div.cols', null, block('Do these first', bullets(r.rec.priority, 'num')), r.rec.diagnosis && block('Why it isn\'t matched today', h('p', null, r.rec.diagnosis))),
        block('Title options', r.rec.titles?.length ? h('ul.list', null, r.rec.titles.map(t => h('li', null, h('b', null, t.title), h('p', null, t.why)))) : h('p.soft', null, 'No title passed the check this time. Run the comparison again for new ones.')),
        h('div.cols', null, r.rec.description_first_lines && block('First lines of the description', h('div.copy', null, r.rec.description_first_lines), h('div', null, copyBtn('Copy', r.rec.description_first_lines))), r.rec.tags?.length > 0 && block('Tags', h('div.copy', null, (r.rec.tags || []).join(', ')), h('div', null, copyBtn('Copy', (r.rec.tags || []).join(', '))))),
        h('div.cols', null, block('Thumbnail', bullets(r.rec.thumbnail)), r.rec.chapters?.length ? block('Chapters', h('div.copy', null, r.rec.chapters.join('\n'))) : null))),
      h('div.cols', null, block('Side by side', h('table', null, h('thead', null, h('tr', null, ['', 'Yours', 'Target'].map(x => h('th', null, x)))), h('tbody', null, d.compare.map(r => h('tr', null, h('td', null, r.Check), h('td', null, cellNum(r.Ours)), h('td', null, cellNum(r.Target))))))),
        block('Topics your video doesn\'t mention', h('div.row', { style: 'gap:8px' }, d.gaps.slice(0, 18).map(g => h('span.tag', null, g.term))), h('p.small.soft', null, 'Used by the target or the videos around it. Only add what your video really covers.'))),
      d.said.target?.questions.length ? block('What the target\'s viewers ask', bullets(d.said.target.questions)) : null,
      o.videos.length ? block('What YouTube suggests next to the target', h('ul.list', null, o.videos.slice(0, 12).map(v => h('li', null, h('b', null, v.title), h('div.small.soft', null, `${v.channel}, ${v.views_text}, seen in ${v.seen} of ${o.runs_ok} checks`))))) : null,
      job.id && block('Save this as an experiment', h('form.stack', { onsubmit: async e => { e.preventDefault(); try { await api('matcher/experiments', 'POST', { job: job.id, ...Object.fromEntries(new FormData(e.target)) }); toast('Saved. Add the before and after files on the Video Optimizer page.'); e.target.reset(); } catch (x) { toast(x.message); } } },
        h('div.two', null, field('What did you change?', h('input', { name: 'summary', required: true, minlength: 3, placeholder: 'New title, chapters, new thumbnail' })), field('When did it go live?', h('input', { name: 'change_date', type: 'date', required: true, value: local(new Date()) }))), h('div', null, h('button.btn', { type: 'submit' }, 'Save experiment'))))];
  },
  pitch: (d, job) => d.kind === 'fit' ? fitReport(d, job) : channelReport(d),
  diagnosis: d => channelReport(d),
};

function caseForm(n, d, job) {
  const go = h('button.btn.go', { type: 'submit' }, 'Send to Ping Shield');
  const box = h('section.stack', { style: 'border-top:2px solid var(--navy);padding-top:24px' }, h('h2', null, `Send ${n} ${n === 1 ? 'copy' : 'copies'} to Ping Shield`), h('p', null, 'The team checks the rights and files the removal requests.'),
    h('form.stack', { onsubmit: async e => {
      e.preventDefault(); go.disabled = true;
      try {
        const f = Object.fromEntries(new FormData(e.target));
        if (!job.id) throw new Error('This is a sample, so nothing is sent.');
        const r = await api(`jobs/${job.id}/case`, 'POST', { ...f, owns_rights: !!f.owns_rights });
        box.replaceChildren(h('h2', null, `Case ${r.id} is saved`), h('p', null, r.emailed ? 'The Ping Shield team has it by email.' : 'Case email isn\'t set up yet, so it was not emailed. Admins can download it on the Admin page.'), h('div.copy', null, r.summary), h('div', null, copyBtn('Copy case', r.summary)));
      } catch (x) { toast(x.message); } finally { go.disabled = false; }
    } }, h('div.two', null, field('Your name', h('input', { name: 'name', required: true, minlength: 2, value: me.user?.name || '' })), field('Email', h('input', { name: 'email', type: 'email', required: true, value: me.user?.email || '' })), field('Channel', h('input', { name: 'channel', value: d.original.channel })), field('Phone', h('input', { name: 'phone', type: 'tel' }), 'Optional')),
      field('Anything the team should know?', h('textarea', { name: 'note', maxlength: 2000 }), 'Optional'), h('label.tick', null, h('input', { type: 'checkbox', name: 'owns_rights', required: true }), h('span', null, 'I own the rights to this video, or I may act for the owner.')), h('div', null, go)));
  return box;
}

const sub = (t, a) => a && a.length ? h('div', null, h('h3', null, t), bullets(a)) : null;
const vids = (t, a, real) => a.length ? h('div', null, h('h3', { style: 'margin-bottom:6px' }, t), h('table', null, h('tbody', null, a.map(v => h('tr', null, h('td', null, real && v.video ? h('a.vid', { href: watch(v.video), target: '_blank', rel: 'noopener' }, thumb(v.video), h('span', null, v.title)) : v.title), h('td', { style: 'text-align:right;white-space:nowrap' }, num(v.views_without_ads ?? v.views), v.ad_views >= .3 * v.views && v.views && h('div.small.soft', null, `${num(v.views)} with ads`))))))) : null;
function channelReport(d) {
  const top = Math.max(...d.daily.map(x => x[1]), 1), k = d.takeaways, b = d.brandfit, peak = d.daily.find(x => x[1] === top);
  const V = { 'strong fit': 'good', 'partial fit': 'mid', 'possible fit': 'mid', 'not a fit': 'bad' };
  return [
    h('p.soft', null, `${day(d.start)} to ${day(d.end)}. ${num(d.channel.subscribers)} subscribers, ${num(d.channel.views)} lifetime views.`),
    b && h('section.stack', null, h('h2', null, `Is this channel right for ${d.brand}?`), h('div', null, h('span.tag.' + (V[b.verdict.toLowerCase()] || 'mid'), { style: 'font-size:1.05rem;padding:6px 18px' }, b.verdict), d.fit && h('b', { style: 'margin-left:12px' }, `${d.fit.score} of 100`)), h('p.lead', null, b.headline),
      d.fit && h('p', null, d.fit.measured),
      d.fit && h('div.scroll', null, h('table', null, h('thead', null, h('tr', null, ['Why', 'What was measured', 'Source'].map(x => h('th', null, x)))), h('tbody', null, d.fit.reasons.map(r => h('tr', null, h('td', null, h('b', null, r.name)), h('td', null, r.finding), h('td.small.soft', null, r.source)))))),
      h('table', null, h('thead', null, h('tr', null, h('th', null, 'What the data shows'), h('th', null, 'What it means'))), h('tbody', null, b.decoded.map(x => h('tr', null, h('td', null, h('b', null, x.metric)), h('td', null, x.means))))),
      h('div.cols', null, block('Why it fits', bullets(b.reasons_for)), block('Watch out for', bullets(b.reasons_against))),
      b.ideas?.length ? block('Video ideas, each built on a video that already worked', h('ul.bul', null, b.ideas.map(x => h('li', null, x.text, h('div.small.soft', null, `Built on '${x.title}' (${num(x.views)} views without ads)`))))) : null,
      b.quotes?.length ? block('What viewers wrote, word for word', h('ul.bul', null, b.quotes.map(c => h('li', null, `“${c.text}”`, h('div.small.soft', null, `On '${c.title}'`))))) : null,
      d.fit && [block('What to know before you decide', h('p', null, d.fit.limitation)), block('Next step', h('p', null, `Contact ${d.fit.contact} to plan the campaign for ${d.brand}.`))]),
    d.summary && h('div.stack', null, d.summary.map((p, i) => h(i ? 'p' : 'p.lead', null, p))),
    k && [block('Do these first', h('ul.num', null, k.next_actions.map(a => h('li', null, a.text)))), h('div.cols', null, block('What\'s working', bullets(k.working)), block('What needs fixing', bullets(k.fixing)))],
    d.tiles.length ? h('div.figs', null, d.tiles.map(([l, v]) => fig(v, l, d.changes?.[l]))) : null,
    d.daily.length ? h('section', null, h('h2', { style: 'margin-bottom:6px' }, 'Daily views'), h('p.soft', { style: 'margin-bottom:18px' }, `Highest: ${num(top)} on ${day(peak[0])}`), h('div.chart', { role: 'img', 'aria-label': `Daily views, highest ${num(top)} on ${day(peak[0])}` }, d.daily.map(x => h('i.' + (x[1] === top ? 'top' : 'x'), { style: `height:${100 * x[1] / top}%`, title: `${day(x[0])}: ${num(x[1])} views` }))), h('div.ends', null, h('span', null, day(d.daily[0][0])), h('span', null, day(d.daily.at(-1)[0])))) : null,
    d.points.length ? block('The channel in short', h('table', null, h('tbody', null, d.points.map(([a, t]) => h('tr', null, h('td', { style: 'width:30%' }, h('b', null, a)), h('td', null, t)))))) : null,
    Object.entries(d.lists || {}).map(([f, l]) => (l.top.length || l.latest.length) && h('section.stack', null, h('h2', null, f),
      (d.advice?.[f]?.analysis) && h('p', null, d.advice[f].analysis),
      h('div.cols', null, vids(l.top.some(v => 'ad_views' in v) ? 'Best in this period, without ads' : 'Most viewed in this period', l.top, !d.sample), vids('Latest uploads', l.latest, !d.sample)),
      l.ads?.length ? h('div.note', null, h('b', null, 'Big numbers because of ads'), h('p', null, 'Not used for the advice below.'), h('ul.bul', null, l.ads.map(v => h('li', null, `${v.title}: ${num(v.views)} views ${v.counted === 'this period' ? 'in this period' : 'of all time'}, ${Math.round(100 * v.ad_views / v.views)}% from ads`)))) : null,
      d.advice?.[f]?.actions?.length ? h('div', null, h('h3', null, 'What to do'), bullets(d.advice[f].actions)) : null)),
    d.traffic?.length ? block('Where viewers come from', h('div', null, d.traffic.map(([n, p]) => h('div.bar', null, h('span', null, n), h('div.meter', null, h('i', { style: `width:${Math.max(1, p)}%` })), h('b', null, p + '%'))))) : null,
    Object.entries(d.voices || {}).map(([f, v]) => h('section.stack', null, h('h2', null, `What viewers say: ${f}`), h('p', null, v.summary),
      h('div.cols', null, h('div.stack', null, h('h3', null, v.stats ? `Mood in ${num(v.stats.comments_read)} comments` : 'Mood'), mood(v.sentiment), v.stats && h('p', null, `The channel replied to ${v.stats.reply_rate}% of them.`)),
        h('div', null, (v.themes || []).slice(0, 4).map(t => h('div.theme', null, h('div.pc', null, t.share_pct + '%'), h('div', null, h('h3', null, t.theme), h('p', null, t.summary)))))),
      h('div.cols', null, sub('Questions they ask', v.questions), sub('Videos they want', v.content_requests), sub('Complaints', v.complaints), sub('Products they mention', v.brand_signals)))),
    h('p.soft.small', null, d.checked && `${d.checked} `, 'The PDF has every table and chart. Source: YouTube Analytics; its numbers are estimates and can change for 2 to 3 days.')];
}

/* ---------- admin ---------- */
/** The design switch: the same checked reports in another template. */
function designBlock(d) {
  const pick = (o, v, label) => h('select', { 'aria-label': label }, Object.entries(o).map(([k, t]) => h('option', { value: k, selected: k === v }, t)));
  const on = h('input', { type: 'checkbox', checked: d.on }), which = pick({ ...Object.fromEntries(Object.entries(d.ready).map(([k, t]) => [k, t.name])), own: d.has_own ? `${d.own.name} (yours)` : 'Your own template' }, d.template, 'Template');
  const o = d.own, name = h('input', { value: d.has_own ? o.name : '', maxlength: 40, placeholder: 'Board template' }), col = v => h('input', { type: 'color', value: v.toLowerCase(), style: 'padding:4px;min-height:48px' });
  const cover = col(o.cover), main_ = col(o.main), accent = col(o.accent), heading = pick(d.headings, o.heading, 'Headings'), style = pick(d.covers, o.cover_style, 'Cover'), square = h('input', { type: 'checkbox', checked: o.square });
  const logo = h('input', { type: 'file', accept: 'image/png,image/jpeg' }), drop = h('input', { type: 'checkbox' });
  const wish = h('input', { maxlength: 300, placeholder: 'Premium, dark green, for finance brands' }), ideas = h('div.stack');
  const take = t => { name.value = t.name; cover.value = t.cover.toLowerCase(); main_.value = t.main.toLowerCase(); accent.value = t.accent.toLowerCase(); heading.value = t.heading; style.value = t.cover_style; square.checked = t.square; paint(); toast('Filled in below. Change what you like, then save.'); };
  const dot = c => h('i', { style: `display:block;width:28px;height:28px;border-radius:50%;background:${c}` });
  const ask = async () => { const r = await api('admin/design/suggest', 'POST', { text: wish.value }); ideas.replaceChildren(h('p.small.soft', null, `Ideas from ${r.by}. It was given your words only.`), ...r.looks.map(t => h('div.row', null, dot(t.cover), dot(t.main), dot(t.accent), h('b', null, t.name), act('Use this', async () => take(t), 'btn.small')))); };
  const dots = h('div.row', { 'aria-hidden': 'true' }), mine = h('div.stack', null, field('Let AI suggest a look', wish, 'Optional. Say in a few words how it should look. No report and no creator data is sent.'), h('div', null, act('Suggest looks', ask, 'btn.small')), ideas, field('Name', name), h('div.cols', null, field('Cover colour', cover), field('Main colour', main_, 'Titles, numbers and bars'), field('Highlight colour', accent)),
    h('div.cols', null, field('Headings', heading), field('Cover', style)), h('label.tick', null, square, h('span', null, 'Square corners')), field('Logo', logo, d.has_logo ? 'You have uploaded one. Choose a file only to change it.' : 'PNG or JPG under 600 KB. Without one, the Ping logo stays.'), d.has_logo && h('label.tick', null, drop, h('span', null, 'Take my logo away and use the Ping logo')));
  const paint = () => { const own = which.value === 'own', t = own ? { cover: cover.value, main: main_.value, accent: accent.value } : d.ready[which.value]; mine.hidden = !own; dots.replaceChildren(...['cover', 'main', 'accent'].map(k => h('i', { style: `display:block;width:34px;height:34px;border-radius:50%;background:${t[k]}` }))); };
  for (const x of [which, cover, main_, accent]) x.addEventListener('input', paint);
  paint();
  const read = f => new Promise((ok, no) => { const r = new FileReader(); r.onload = () => ok(r.result); r.onerror = () => no(new Error('That file could not be read.')); r.readAsDataURL(f); });
  const save = async () => {
    const f = logo.files[0]; if (f && f.size > 600000) throw new Error('The logo is too big. Use a PNG or JPG under 600 KB.');
    const own = which.value === 'own' ? { name: name.value, cover: cover.value, main: main_.value, accent: accent.value, heading: heading.value, cover_style: style.value, square: square.checked, logo: f ? await read(f) : drop.checked ? '' : null } : null;
    const now = await api('admin/design', 'PUT', { on: on.checked, template: which.value, own }); toast(now.on ? 'Saved. New reports now use this template.' : 'Saved. New reports use the standard design.'); box.replaceWith(designBlock(now));
  };
  const l = d.log, box = block('Report design', h('p', null, h('span.tag.' + (d.on ? 'good' : 'mid'), null, d.on ? 'On' : 'Off'), d.on ? ' New reports come out in the template below.' : ' New reports come out in the standard design.'),
    h('p.small.soft', null, 'The Engine checks every report first. The template only changes how it looks. If one word or number would differ, the standard PDF goes out instead.'),
    h('label.tick', null, on, h('span', null, 'Use a design template for new reports')), field('Template', which), dots, mine, h('div', null, act('Save the design', save, 'btn.go')),
    h('p', null, 'Samples in the saved template: ', [['audience', 'Comment Analyzer'], ['diagnosis', 'Channel Audit'], ['pitch', 'Brand Pitch Kit']].flatMap(([k, t], i) => [i ? ', ' : '', h('a', { href: `${ROOT}/api/admin/design/sample/${k}.pdf` }, t)])),
    l && h('p.small.soft', null, `Template used for ${num(l.used)} ${l.used === 1 ? 'report' : 'reports'}. Standard PDF kept for ${num(l.kept)}.`, l.last && ` Last time because ${l.last.why}.`),
    STAGE && h('p.small.soft', null, 'This version forgets the switch and your template when Streamlit restarts, and goes back to the standard design.'));
  return box;
}
/** Runs a month for single people. An empty box means the normal limit. */
function emailLimits(people, normal) {
  const Q = ['audience', 'diagnosis', 'pitch', 'matcher', 'reupload', 'ranks', 'fit'], NAME = { audience: 'Comment Analyzer', diagnosis: 'Channel Audit', pitch: 'Brand Pitch Kit', matcher: 'Video Optimizer', reupload: 'Reupload Finder', ranks: 'Rank checks', fit: 'Fit checks' };
  const box = h('div.stack'), rows = [], list = h('div.people'), none = h('p.soft', null, 'Nobody has limits of their own yet.');
  const add = p => {
    const role = p.role === 'team' ? 'team' : 'creator', mail = h('input', { type: 'email', required: true, value: p.email || '', placeholder: 'creator@gmail.com', 'aria-label': 'Email' }), n = {};
    const row = { mail, n };
    row.el = h('div.person', null, h('div.row', null, mail, p.email && h('span.tag' + (p.role ? '' : '.bad'), null, { admin: 'Admin, never limited', team: 'Ping team', creator: 'Creator' }[p.role] || 'Can\'t sign in yet'), h('button.link', { type: 'button', onclick: () => { row.el.remove(); rows.splice(rows.indexOf(row), 1); none.hidden = rows.length > 0; } }, 'Remove')),
      h('div.runs', null, Q.map(t => h('label', null, h('span', null, NAME[t]), n[t] = h('input', { type: 'number', min: 0, max: 100000, step: 1, value: p.limits?.[t] ?? '', placeholder: String(normal[role][t]) }), p.used && h('small', null, `${p.used[t] || 0} used`)))));
    rows.push(row); list.append(row.el); none.hidden = true; return row;
  };
  people.forEach(add);
  const line = `EMAIL_LIMITS = "${people.map(p => `${p.email}:${Object.entries(p.limits).map(([t, n]) => `${t}=${n}`).join(',')}`).join(';')}"`;
  box.append(h('p.small.soft', null, 'Runs a month for one person. Leave a box empty for the normal limit, shown in grey. 0 means no free runs. Runs a creator has paid for come on top.'), none, list,
    h('div.row', null, h('button.btn', { type: 'button', onclick: () => add({}).mail.focus() }, 'Add a person'), act('Save email limits', async () => {
      const out = {};
      for (const r of rows) {
        if (![r.mail, ...Object.values(r.n)].every(i => i.reportValidity())) return;
        const e = r.mail.value.trim().toLowerCase(); if (out[e]) throw new Error(`${e} is in the list twice.`);
        out[e] = Object.fromEntries(Q.filter(t => r.n[t].value !== '').map(t => [t, +r.n[t].value]));
      }
      const d = await api('admin/email-limits', 'PUT', { people: out }), shut = d.people.filter(p => !p.role).map(p => p.email);
      box.replaceWith(emailLimits(d.people, normal)); toast(shut.length ? `Saved. These can't sign in yet: ${shut.join(', ')}. Add them under Who can sign in.` : 'Saved.');
    }, 'btn.go')),
    STAGE && people.length ? h('div.note.stack', null, h('p', null, h('b', null, 'To keep this list after a reboot, '), 'copy this line into Streamlit Secrets, above [auth].'), h('div.copy', { style: 'background:#fff;overflow-wrap:anywhere' }, line), h('div', null, copyBtn('Copy the line', line))) : '');
  return box;
}
async function adminPage() {
  const mine = ++poll, d = await api('admin');
  if (mine !== poll) return;
  const state = {};
  const limits = {}, cell = (r, t) => { const i = h('input', { type: 'number', min: 0, max: 100000, required: true, value: d.limits[r][t], 'aria-label': `${r} limit for ${me.tools[t]}` }); (limits[r] ??= {})[t] = i; return h('td', null, i); };
  const mode = h('select', null, [['team', 'Ping team, and the people listed below'], ['open', 'Anyone with a Google account, as a creator']].map(([v, t]) => h('option', { value: v, selected: v === d.access.mode }, t)));
  const invited = h('textarea', { placeholder: 'creator@gmail.com' }, d.access.invited.join('\n'));
  const waiting = d.brands.filter(r => r.status === 'new'), old = d.brands.filter(r => r.status !== 'new'), added = d.brands.filter(r => r.status === 'added'), lines = added.map(r => [r.name, r.sells, r.topics, r.adults, r.website].join(' | ')).join('\n');
  show(h('div.head', null, h('div.wrap', null, back(), h('h1', null, 'Admin'), h('p', null, 'Keys, limits, access and usage.'), h('div', { style: 'margin-top:16px' }, act('See the creator view', () => look('creator'), 'btn.small')))), h('div.wrap.body', null,
    block(waiting.length ? `Brand requests: ${waiting.length} waiting` : 'Brand requests', waiting.length ? h('ul.list', null, waiting.map(r => brandRow(r, adminPage))) : h('p.soft', null, 'Nothing is waiting.'),
      old.length ? h('details', null, h('summary', null, `Answered (${old.length})`), h('ul.list', null, old.map(r => brandRow(r, adminPage)))) : null,
      added.length ? h('details', null, h('summary', null, 'Copy the added brands'), h('div.stack', null, h('textarea', { readonly: true, 'aria-label': 'Added brands' }, lines), h('div', null, copyBtn('Copy', lines)))) : null,
      STAGE && h('p.small.soft', null, 'This version forgets requests and added brands when Streamlit restarts. Copy the added ones before a reboot, so they can go into the permanent list.')),
    designBlock(d.design),
    block('Setup check', h('table', null, h('tbody', null, d.keys.map(k => h('tr', null, h('td', null, h('b', null, k.name), h('div.small.soft', null, k.for)), state[k.id] = h('td', null, h('span.tag.' + (k.ok ? 'good' : k.needed ? 'bad' : 'mid'), null, k.ok ? 'Set' : k.needed ? 'Missing' : 'Optional, not set'), !k.ok && h('div.small.soft', { style: 'overflow-wrap:anywhere' }, k.vars)))))),
      h('div', null, act('Test the keys', async () => { const r = await api('admin/test-keys', 'POST'); for (const [k, v] of Object.entries(r)) state[k].replaceChildren(h('span.tag.' + (v === 'Working' ? 'good' : 'bad'), null, v)); if (!Object.keys(r).length) toast('No keys to test yet.'); }), ' ',
        act('Test comment reading', async () => { const r = await api('admin/test-reading', 'POST'); state.reading.replaceChildren(bullets(r.lines), h('p.small.soft', null, '64 made-up comments in English, Hindi, Marathi and Roman Hindi. This is a small, hard set, not an accuracy figure for real comments.')); }, 'btn.small')),
      state.reading = h('div'),
      h('p.small.soft', { style: 'overflow-wrap:anywhere' }, `Redirect address to add in Google Cloud: ${d.redirect}`)),
    block('Monthly runs per person', h('div.scroll', null, h('table', null, h('thead', null, h('tr', null, h('th', null, 'Tool'), h('th', null, 'Ping team'), h('th', null, 'Creators'))), h('tbody', null, Object.entries(me.tools).map(([t, n]) => h('tr', null, h('td', null, n), cell('team', t), cell('creator', t)))))), h('p.small.soft', null, 'Admins have no limit. Limits reset on the 1st, India time.')),
    block('Email limits', emailLimits(d.email_limits, d.limits)),
    block('Who can sign in', field('Access', mode), field('Invited creators', invited, 'One email per line.'), h('div', null, act('Save limits and access', async () => { const L = {}; for (const r in limits) { L[r] = {}; for (const t in limits[r]) { if (!limits[r][t].reportValidity()) return; L[r][t] = +limits[r][t].value; } } await api('admin', 'PUT', { limits: L, mode: mode.value, invited: invited.value.split('\n') }); toast('Saved.'); }, 'btn.go'))),
    block('Who used what this month', h('div.scroll', null, h('table', null, h('thead', null, h('tr', null, ['Person', 'Role', ...TEAM_TOOLS.map(t => t.short), 'Rank checks', 'Fit checks'].map(x => h('th', null, x)))), h('tbody', null, d.people.map(p => h('tr', null, h('td', null, p.email), h('td', null, p.role || 'no access'), [...TEAM_TOOLS.map(t => t.id), 'ranks', 'fit'].map(id => h('td', null, String(p.used[id]))))))))),
    block('Payments', d.payments.length ? h('div.scroll', null, h('table', null, h('thead', null, h('tr', null, ['Creator', 'Tool', 'Amount', 'Paid on', 'Run', 'Razorpay ID'].map(x => h('th', null, x)))), h('tbody', null, d.payments.map(p => h('tr', null, h('td', null, p.email), h('td', null, { fit: 'Fit check', pitch_white: 'Pitch, white label', audience_channel: 'Audience, whole channel' }[p.tool] || TEAM_TOOLS.find(t => t.id === p.tool)?.short), h('td', { style: 'white-space:nowrap' }, rupees(p.amount / 100), p.test ? ' (test)' : ''), h('td', { style: 'white-space:nowrap' }, new Date(p.paid * 1000).toLocaleString('en-IN', { day: 'numeric', month: 'short', hour: 'numeric', minute: '2-digit' })), h('td', null, p.used ? 'Used' : 'Not used yet'), h('td', null, p.payment_id)))))) : h('p.soft', null, 'No payments yet.')),
    block('What Brand Pitch Kit spends on AI', d.costs?.length ? h('div.scroll', null, h('table', null, h('thead', null, h('tr', null, ['Kind', 'Runs', 'Average', 'Highest', 'Total', 'AI calls per run', 'Failed runs'].map(x => h('th', null, x)))), h('tbody', null, d.costs.map(c => h('tr', null, h('td', null, { fit: 'Fit check', pitch: 'Pitch', pitch_white: 'Pitch, white label' }[c.quota] || c.quota), h('td', null, c.runs), h('td', null, `$${c.average.toFixed(3)}`), h('td', null, `$${c.highest.toFixed(3)}`), h('td', null, `$${c.total.toFixed(2)}`), h('td', null, Math.round(c.calls)), h('td', null, c.failed)))))) : h('p.soft', null, 'No runs yet.'),
      h('p.small.soft', null, 'Claude\'s list prices in US dollars, for the last 12 months.', d.costs?.some(c => c.unpriced) && ` Gemini is not in the dollar figure: ${num(d.costs.reduce((n, c) => n + c.unpriced, 0))} tokens.`)),
    block('Ping Engine: last reports checked', d.decisions?.length ? h('div.scroll', null, h('table', null, h('thead', null, h('tr', null, ['When', 'Tool', 'Decision', 'Facts compared', 'Corrected', 'Taken out', 'Tries'].map(x => h('th', null, x)))), h('tbody', null, d.decisions.map(e => h('tr', null, h('td', { style: 'white-space:nowrap' }, new Date(e.at * 1000).toLocaleString('en-IN', { day: 'numeric', month: 'short', hour: 'numeric', minute: '2-digit' })), h('td', null, TEAM_TOOLS.find(t => t.id === e.tool)?.short || e.tool), h('td', null, e.status === 'published' ? 'Published' : `Held back: ${e.why}`), h('td', null, num(e.facts)), h('td', null, e.corrected), h('td', null, e.removed), h('td', null, e.attempts)))))) : h('p.soft', null, 'No reports yet.')),
    block('Creator reports', h('p.small.soft', null, `A copy of every report a creator downloads. Only admins see this list. Copies are deleted ${d.days} days after the report was made, or when the channel is removed.`),
      d.drive ? h('p', null, 'Each copy also goes to Google Drive. ', d.folder && out(d.folder, 'Open the Drive folder')) : h('p.note', null, 'Google Drive isn\'t connected, so these copies are only on this server. The Setup check above shows what to add.'),
      d.copies.length ? h('div.scroll', null, h('table', null, h('thead', null, h('tr', null, ['Creator', 'Report', 'Tool', 'Downloaded', d.drive && 'Drive', ''].filter(x => x !== false).map(x => h('th', null, x)))), h('tbody', null, d.copies.map(c => { const row = h('tr', null, h('td', null, c.email), h('td', null, h('a', { href: `${ROOT}/api/admin/copies/${c.job}` }, c.title || c.name)), h('td', null, TEAM_TOOLS.find(t => t.id === c.tool)?.short), h('td', { style: 'white-space:nowrap' }, new Date(c.at * 1000).toLocaleString('en-IN', { day: 'numeric', month: 'short', hour: 'numeric', minute: '2-digit' })), d.drive && h('td', null, c.url ? out(c.url, 'Open') : act(c.drive === 'failed' ? 'Send again' : 'Send to Drive', async () => { await api(`admin/copies/${c.job}/drive`, 'POST'); toast('Sending. Open this page again in a minute.'); }, 'link')), h('td', null, sure('Remove', 'Press again to remove', async () => { await api('admin/copies/' + c.job, 'DELETE'); row.remove(); }))); return row; })))) : h('p.soft', null, 'Nothing yet. A creator\'s report appears here when they download it.')),
    block('Ping Shield cases', d.cases.length ? h('ul.list', null, d.cases.map(c => h('li', null, h('a', { href: `${ROOT}/api/admin/cases/${encodeURIComponent(c.id)}.csv` }, c.id), ` ${c.title}`, h('div.small.soft', null, `${c.copies} copies, from ${c.email}, ${c.emailed ? 'emailed to the team' : 'not emailed'}`)))) : h('p.soft', null, 'No cases yet.'))));
}

/* ---------- channel owner's invite page ---------- */
async function invitePage(token) {
  document.getElementById('nav').replaceChildren(); document.getElementById('who').replaceChildren();
  let d;
  try { d = await api('invite/' + encodeURIComponent(token)); } catch (e) { return show(h('div.wrap.body', null, h('p.note.err', null, e.message))); }
  show(h('div.head', null, h('div.wrap', null, h('h1', null, 'Connect your YouTube channel to Ping Network'), h('p', null, 'View-only access, which you can remove at any time.'))), h('div.wrap.body', null, h('div.cols', null,
    h('div.stack', null, h('p', null, 'Channel: ', h('b', { style: 'overflow-wrap:anywhere' }, d.channel_id)), h('ol.num', null, ['Continue with the Google account that owns this channel.', 'If Google asks, pick this channel.', 'Tick all the boxes and press Allow.'].map(x => h('li', null, x))), h('div', null, act('Continue with Google', async () => toGoogle((await api('invite/' + encodeURIComponent(token), 'POST')).url), 'btn.go'))),
    h('div.stack', null, h('h3', null, 'Ping will see'), h('p', null, `Views, watch time, subscribers, top videos, where viewers come from, their countries, age and gender${d.revenue ? ', and estimated revenue' : ''}.`), h('h3', null, 'Ping can\'t'), h('p', null, 'Upload, edit, delete, comment or change any setting.'), h('p', null, 'Remove access any time at ', h('a', { href: 'https://myaccount.google.com/permissions' }, 'myaccount.google.com/permissions'), '.')))));
}

/** Google's page can't open inside a frame, so the Streamlit version offers it as a link. */
function toGoogle(url) {
  if (!STAGE) { location.href = url; return; }
  show(h('div.wrap.body', null, h('h2', null, 'One more step'), h('p', null, 'Google opens in a new tab. Finish there, and you can close this one.'), h('div', null, h('a.btn.go', { href: url, target: '_blank', rel: 'noopener' }, 'Open Google'))));
}
/** Sign-in page of the Streamlit version: Google, a team password, or both, depending on its Secrets. */
let ways = {};
function stageSignIn() {
  const b = h('button.btn' + (ways.google ? '' : '.go'), { type: 'submit' }, 'Sign in');
  const form = h('form.stack', { onsubmit: async e => { e.preventDefault(); b.disabled = true; try { await api('stage-login', 'POST', { password: e.target.password.value }); const was = lift.take(); lift.set(was?.side || ''); await load(); location.hash = 'home'; } catch (x) { toast(x.message); } finally { b.disabled = false; } } },
    field('Team password', h('input', { name: 'password', type: 'password', required: true, autocomplete: 'current-password' })), h('div', null, b));
  show(h('div.head', null, h('div.wrap', null, back(), h('h1', null, 'Sign in'), h('p', null, 'Your reports and monthly limits are kept for your own account.'))),
    h('div.wrap.body', null, h('div.stack', { style: 'max-width:440px' },
      ways.google && [h('div', null, act('Sign in with Google', () => { const was = lift.take(); lift.set(was?.side || ''); return api('stage-google', 'POST'); }, 'btn.go')), h('p.small.soft', null, 'We get only your name, email and photo. Access to a YouTube channel is asked separately.')],
      ways.password && (ways.google ? h('details', null, h('summary', null, 'Use the team password'), form) : form),
      !ways.google && !ways.password && h('p.note', null, 'Sign-in isn\'t set up in this app\'s Secrets yet.'))));
}

/* ---------- routing ---------- */
const MESSAGES = {
  'signin-expired': 'That sign-in took too long or was opened in another browser. Please start again.', 'signin-cancelled': 'Google sign-in was cancelled. You can try again.', 'signin-failed': 'Google sign-in didn\'t finish. Please try again.',
  'no-access': 'This Google account doesn\'t have access. Use your Ping Network account, or ask an admin to invite you.', 'invite-used': 'This link has expired or was already used. Ask your Ping Network contact for a new one.', connected: 'Your channel is connected to Ping Network. You can close this page.' };
async function load() { if (PREVIEW) me = { user: null, tools: {}, usage: {} }; else me = await api('me'); }
async function route() {
  const id = location.hash.slice(1) || 'home';
  if (id === 'main') return;
  poll++;
  const t = tool(id), s = id.startsWith('sample-') && tool(id.slice(7));
  frame(t?.id || s?.id || id);
  document.title = `${(t || s)?.name || (id === 'admin' ? 'Admin' : 'YouTube channel audit, comment analyzer and brand pitch kit')} | Ping Network Creator Suite`;
  scrollTo(0, 0);
  document.body.scrollTop = 0;                     // the Streamlit version scrolls the body
  try {
    if (STAGE && id === 'signin') stageSignIn();
    else if (MESSAGES[id]) show(h('div.wrap.body', null, h('p.lead', null, MESSAGES[id]), id !== 'connected' && id !== 'invite-used' ? h('div', null, signIn()) : null));
    else if (t) await toolPage(t);
    else if (s) await samplePage(s);
    else if (id.startsWith('job-') && me.user) await jobPage(id.slice(4));
    else if (id === 'admin' && me.user?.role === 'admin') await adminPage();
    else home();
  } catch (e) { show(h('div.wrap.body', null, h('p.note.err', null, e.message))); }
}
(async () => {
  const start = STAGE && await STAGE.ready;
  if (start) ways = start.ways;
  const notice = start ? start.notice : document.documentElement.dataset.notice, invite = start ? start.invite && [0, start.invite] : location.pathname.match(/\/connect\/([\w-]+)$/);
  if (start?.hash) location.hash = start.hash;
  try { await load(); } catch (e) { return show(h('div.wrap.body', null, h('p.note.err', null, e.message))); }
  if (invite) return invitePage(invite[1]);
  addEventListener('hashchange', route);
  if (notice && !notice.startsWith('{{')) { frame(''); return show(h('div.wrap.body', null, h('p.note.err', null, notice), h('p', null, 'Open your invite link again, or sign in again, to retry.'))); }
  route();
})();
