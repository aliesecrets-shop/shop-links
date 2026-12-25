'use strict';
/* Autopilot dashboard. Vanilla JS, no dependencies. All data is rendered with textContent / createElement. */
(() => {
  // ───────────────────────── constants ─────────────────────────
  const TABS = ['overview', 'feed', 'items', 'picks', 'trends', 'posts', 'channels', 'settings', 'logs'];
  const TAB_TITLES = { overview: 'Overview', feed: 'Feed', items: 'Items', picks: 'Picks', trends: 'Trends', posts: 'Posts', channels: 'Channels', settings: 'Settings', logs: 'Logs' };
  const REFRESH_MS = 20000;
  const PAGE_SIZE = 24;
  const MODE_LABEL = { live: 'LIVE', 'dry-run': 'DRY-RUN', paused: 'PAUSED' };
  const CHANNELS = [
    { key: 'telegram', label: 'Telegram', secrets: [['telegram_bot_token', 'Bot token', true], ['telegram_chat_id', 'Chat ID (e.g. @yourchannel)', false]],
      help: 'Create a bot with @BotFather, add it as an admin of your channel, and use the channel as chat id, like @yourchannel.' },
    { key: 'facebook_page', label: 'Facebook Page', secrets: [['facebook_page_id', 'Page ID', false], ['facebook_page_token', 'Page access token', true]],
      help: 'Needs the Page id and a long-lived Page access token with the pages_manage_posts permission.' },
    { key: 'instagram', label: 'Instagram', secrets: [['instagram_user_id', 'Business account ID', false], ['instagram_token', 'Access token', true]],
      help: 'Needs an Instagram business account id and an access token. Posts use a public JPEG image.' },
    { key: 'bluesky', label: 'Bluesky', secrets: [['bluesky_handle', 'Handle (e.g. name.bsky.social)', false], ['bluesky_app_password', 'App Password', true]],
      help: 'Use your handle and an App Password created under Settings > Privacy and security. Never use your main password.' },
    { key: 'mastodon', label: 'Mastodon', secrets: [['mastodon_base_url', 'Instance URL (https://...)', false], ['mastodon_token', 'Access token', true]],
      help: 'Instance URL starting with https:// and an access token with the write:statuses scope.' },
    { key: 'facebook_group', label: 'Facebook Group (browser)', secrets: [],
      help: 'Facebook has no API for groups. The autopilot opens Chrome with your saved Facebook login and posts for you. If that fails it appears under Posts as manual. To refresh the login run: python session_manager.py facebook' },
  ];
  const CH_LABEL = Object.fromEntries(CHANNELS.map((c) => [c.key, c.label]));
  const PICK_LABEL = { planned: 'Needs attention', approved: 'Approved', published: 'Published', skipped: 'Skipped' };
  const POST_STATUSES = ['queued', 'sent', 'dry', 'manual', 'blocked', 'failed', 'uncertain', 'expired', 'cancelled'];
  const UNCERTAIN_TIP = 'May have been delivered; check the channel before retrying.';
  const KIND_LABEL = { pick: 'Daily pick', spotlight: 'Item spotlight' };

  const $ = (sel, root = document) => root.querySelector(sel);
  const view = $('#view');
  const state = {
    ov: null,
    dirty: new Set(),            // ids of forms with unsaved edits
    open: new Set(),             // keys of <details> the user expanded
    uploading: false,
    uploadResults: [],
    refocus: null,
    items: { tier: 'feature', q: '', cat: '', sort: 'score', flagged: false, page: 1 },
    picks: { status: '' },
    posts: { channel: '', status: '' },
    logs: { level: '' },
  };
  let uid = 0;

  // ───────────────────────── helpers ─────────────────────────
  /** Create an element. attrs: class, text, on:{evt:fn}, value/checked/disabled (properties), others -> attributes. */
  function el(tag, attrs, ...kids) {
    const n = document.createElement(tag);
    let value;
    for (const [k, v] of Object.entries(attrs || {})) {
      if (v == null || v === false) continue;
      if (k === 'class') n.className = v;
      else if (k === 'text') n.textContent = v;
      else if (k === 'on') for (const [ev, fn] of Object.entries(v)) n.addEventListener(ev, fn);
      else if (k === 'value') value = v;
      else if (k === 'checked' || k === 'disabled') n[k] = true;
      else n.setAttribute(k, v === true ? '' : String(v));
    }
    const add = (c) => {
      if (c == null || c === false) return;
      if (Array.isArray(c)) c.forEach(add);
      else n.append(c instanceof Node ? c : document.createTextNode(String(c)));
    };
    kids.forEach(add);
    if (value !== undefined) n.value = value;
    return n;
  }

  async function api(path, opt = {}) {
    const method = opt.method || 'GET';
    const init = { method, headers: {} };
    if (method !== 'GET') {
      init.headers['X-Autopilot'] = '1';
      if (opt.raw) init.body = opt.raw;
      else { init.headers['Content-Type'] = 'application/json'; init.body = JSON.stringify(opt.body === undefined ? {} : opt.body); }
    }
    let res;
    try { res = await fetch(path, init); } catch (e) { throw new Error('Cannot reach the autopilot server. Is it running?'); }
    let data = null;
    try { data = await res.json(); } catch (e) { /* not JSON */ }
    if (!res.ok) {
      let msg = data && (data.detail || data.error);
      if (Array.isArray(msg)) msg = msg.map((m) => (m && m.msg) || String(m)).join('; ');
      throw new Error(msg || `Request failed (${res.status})`);
    }
    return data;
  }

  /** Run an async action; on failure show the error toast and return null. */
  async function attempt(fn, okMsg) {
    try {
      const r = await fn();
      if (okMsg) toast(typeof okMsg === 'function' ? okMsg(r) : okMsg, 'success');
      return r === undefined ? true : r;
    } catch (e) { toast(e.message, 'error'); return null; }
  }

  function toast(msg, kind = 'info') {
    const box = $('#toasts');
    const t = el('div', { class: `toast ${kind}`, role: kind === 'error' ? 'alert' : null, text: msg });
    box.append(t);
    while (box.children.length > 4) box.firstChild.remove();
    setTimeout(() => t.remove(), kind === 'error' ? 9000 : 4500);
  }

  const dlg = $('#confirm');
  function confirmDialog({ title, body, ok = 'Confirm', danger = false }) {
    return new Promise((resolve) => {
      $('#confirm-title').textContent = title;
      $('#confirm-body').replaceChildren(...[].concat(body).map((b) => (typeof b === 'string' ? el('p', { text: b }) : b)));
      const okBtn = $('#confirm-ok');
      okBtn.textContent = ok;
      okBtn.className = `btn ${danger ? 'btn-danger' : 'btn-primary'}`;
      dlg.returnValue = '';
      dlg.addEventListener('close', () => resolve(dlg.returnValue === 'ok'), { once: true });
      dlg.showModal();
    });
  }
  $('#confirm-ok').addEventListener('click', () => dlg.close('ok'));
  $('#confirm-cancel').addEventListener('click', () => dlg.close('cancel'));

  const nf = new Intl.NumberFormat();
  const dtf = new Intl.DateTimeFormat(undefined, { weekday: 'short', day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' });
  const dtfSec = new Intl.DateTimeFormat(undefined, { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit', second: '2-digit' });
  const dayf = new Intl.DateTimeFormat(undefined, { weekday: 'short', day: 'numeric', month: 'short', year: 'numeric' });
  const money = (n) => (n == null ? '-' : `$${Number(n).toFixed(2)}`);
  const num = (n) => nf.format(Number(n) || 0);
  function parseUtc(s) {
    if (!s) return null;
    const d = new Date(/(Z|[+-]\d\d:?\d\d)$/i.test(s) ? s : `${s}Z`);
    return Number.isNaN(d.getTime()) ? null : d;
  }
  const fmtDT = (s, f = dtf) => { const d = parseUtc(s); return d ? f.format(d) : '-'; };
  function fmtDay(day) {
    const m = /^(\d{4})-(\d\d)-(\d\d)/.exec(day || '');
    return m ? dayf.format(new Date(+m[1], +m[2] - 1, +m[3])) : day || '-';
  }
  function rel(s) {
    const d = parseUtc(s);
    if (!d) return '';
    const mins = Math.round((d.getTime() - Date.now()) / 60000);
    const a = Math.abs(mins);
    const txt = a < 1 ? 'now' : a < 60 ? `${a} min` : a < 48 * 60 ? `${Math.round(a / 60)} h` : `${Math.round(a / 1440)} d`;
    return a < 1 ? 'now' : mins > 0 ? `in ${txt}` : `${txt} ago`;
  }
  function safeUrl(u, httpsOnly = false) {
    try { const x = new URL(u); return x.protocol === 'https:' || (!httpsOnly && x.protocol === 'http:') ? x.href : null; } catch (e) { return null; }
  }
  const storageGet = (k) => { try { return localStorage.getItem(k); } catch (e) { return null; } };
  const storageSet = (k, v) => { try { localStorage.setItem(k, v); } catch (e) { /* ignore */ } };

  const badge = (text, cls, title) => el('span', { class: `badge ${cls || ''}`, title, text });
  const statusBadge = (s) => badge(PICK_LABEL[s] || s, `s-${s}`, s === 'uncertain' ? UNCERTAIN_TIP : null);
  const head = (title, ...actions) => el('div', { class: 'view-head' }, el('h2', { text: title }), el('div', { class: 'row' }, actions));
  const empty = (title, text, action) => el('div', { class: 'empty' }, el('strong', { text: title }), el('p', { text }), action);
  const linkBtn = (href, text, cls = 'btn') => el('a', { class: cls, href, text });
  function extLink(href, text, cls = 'btn btn-sm', rel = 'noopener') {
    return el('a', { class: cls, href, target: '_blank', rel, text });
  }
  function field(label, input, hint) {
    const id = `f${++uid}`;
    input.id = id;
    return el('div', { class: 'field' }, el('label', { for: id, text: label }), input, hint ? el('span', { class: 'hint', text: hint }) : null);
  }
  function toggle(label, checked, extra) {
    const input = el('input', { type: 'checkbox', role: 'switch', checked, ...extra });
    return { input, node: el('label', { class: 'switch' }, input, el('span', { text: label })) };
  }
  function select(options, value, attrs) {
    return el('select', { ...attrs, value }, options.map(([v, t]) => el('option', { value: v, text: t })));
  }
  function img(src, alt, w, h, cls) {
    const u = safeUrl(src, true);
    if (!u) return null;
    const i = el('img', { src: u, alt, width: w, height: h, loading: 'lazy', referrerpolicy: 'no-referrer', class: cls });
    i.addEventListener('error', () => i.remove(), { once: true });
    return i;
  }
  function details(key, summary, ...body) {
    return el('details', { 'data-key': key, open: state.open.has(key) }, el('summary', { text: summary }), ...body);
  }
  async function copyText(text) {
    try { await navigator.clipboard.writeText(text); toast('Copied to clipboard', 'success'); }
    catch (e) { toast('Could not copy. Select the text and copy it manually.', 'error'); }
  }
  /** Re-render this tab and remember which control had focus. */
  function change(focusId, fn) { return () => { fn(); state.refocus = focusId; render(); }; }

  // ───────────────────────── top bar ─────────────────────────
  function setOverview(ov) {
    state.ov = ov;
    const b = $('#mode-badge');
    b.textContent = MODE_LABEL[ov.mode] || ov.mode;
    b.dataset.mode = ov.mode;
    $('#local-time').textContent = ov.local_time ? `Shop time ${ov.local_time}` : '';
    $('#btn-pause').textContent = ov.paused ? 'Resume' : 'Pause';
  }
  async function refreshTop() {
    try { const ov = await api('/api/overview'); setOverview(ov); return ov; }
    catch (e) {
      const b = $('#mode-badge'); b.textContent = 'Offline'; b.dataset.mode = 'loading';
      return null;
    }
  }
  $('#btn-pause').addEventListener('click', async () => {
    if (state.ov && state.ov.paused) {
      if (await attempt(() => api('/api/pause/off', { method: 'POST' }), 'Autopilot resumed')) { await refreshTop(); render(); }
      return;
    }
    const ok = await confirmDialog({
      title: 'Pause the autopilot?',
      body: ['While paused nothing is planned, published or posted. Posts already due will wait until you resume.'],
      ok: 'Pause',
    });
    if (ok && await attempt(() => api('/api/pause/on', { method: 'POST' }), 'Autopilot paused')) { await refreshTop(); render(); }
  });
  $('#btn-run').addEventListener('click', async (e) => {
    const btn = e.currentTarget;
    btn.disabled = true;
    const ov = await refreshTop();
    if (!ov) { btn.disabled = false; toast('Cannot confirm the current mode. Try again when the dashboard is online.', 'error'); return; }
    if (!ov.dry_run && !ov.paused) {
      const ok = await confirmDialog({
        title: 'Run a LIVE cycle now?',
        body: ['This may publish approved pages to GitHub and send due posts to real channels.'],
        ok: 'Run live cycle',
      });
      if (!ok) { btn.disabled = false; return; }
    }
    const r = await attempt(() => api('/api/tick', { method: 'POST' }));
    btn.disabled = false;
    if (r) { toast(`Run finished. ${describeTick(r)}`, 'success'); await refreshTop(); render(); }
  });
  function describeTick(r) {
    if (r === true) return 'Done.';
    if (r.skipped) return `Skipped: ${r.skipped}.`;
    if (r.paused) return 'Paused, nothing was run.';
    const parts = Object.entries(r).map(([k, v]) => `${k}: ${Array.isArray(v) ? v.length : typeof v === 'object' && v ? JSON.stringify(v) : v}`);
    return parts.length ? parts.join(', ') : 'Nothing to do right now.';
  }

  // ───────────────────────── router ─────────────────────────
  const currentTab = () => { const h = location.hash.slice(1); return TABS.includes(h) ? h : 'overview'; };
  let renderToken = 0;
  async function render({ silent = false } = {}) {
    const tab = currentTab();
    const token = ++renderToken;
    document.title = `${TAB_TITLES[tab]} - Autopilot`;
    document.querySelectorAll('#tabs a').forEach((a) => {
      if (a.dataset.tab === tab) a.setAttribute('aria-current', 'page'); else a.removeAttribute('aria-current');
    });
    try {
      const node = await VIEWS[tab]();
      if (token !== renderToken) return;
      view.replaceChildren(node);
      if (state.refocus) {
        const t = view.querySelector(`[data-focus="${state.refocus}"]`);
        if (t) { t.focus(); if (t.setSelectionRange && t.type === 'search') t.setSelectionRange(t.value.length, t.value.length); }
        state.refocus = null;
      }
    } catch (e) {
      if (token !== renderToken || silent) return;
      view.replaceChildren(el('div', { class: 'card danger' }, el('h3', { text: 'Could not load this page' }), el('p', { text: e.message }),
        el('button', { type: 'button', class: 'btn', text: 'Try again', on: { click: () => render() } })));
    }
  }
  window.addEventListener('hashchange', () => {
    state.dirty.clear();
    view.replaceChildren(el('p', { class: 'muted', text: 'Loading...' }));
    window.scrollTo(0, 0);
    render();
  });
  view.addEventListener('toggle', (e) => {
    const d = e.target;
    if (d.matches && d.matches('details[data-key]')) { if (d.open) state.open.add(d.dataset.key); else state.open.delete(d.dataset.key); }
  }, true);
  view.addEventListener('input', (e) => {
    const f = e.target.closest && e.target.closest('form[data-track]');
    if (f) state.dirty.add(f.dataset.track);
  });
  setInterval(() => {
    if (document.hidden || dlg.open || state.uploading || state.dirty.size) return;
    const a = document.activeElement;
    if (a && view.contains(a) && /^(INPUT|TEXTAREA|SELECT)$/.test(a.tagName)) return;
    refreshTop();
    if (currentTab() !== 'overview') render({ silent: true }); else render({ silent: true });
  }, REFRESH_MS);

  // ───────────────────────── Overview ─────────────────────────
  async function viewOverview() {
    const ov = await api('/api/overview');
    setOverview(ov);
    const picks = ov.picks || {}, posts = ov.posts || {}, items = ov.items || {};
    const reviewed = storageGet('ap_reviewed') === '1' || (picks.published || 0) > 0;
    const steps = [
      { done: !!ov.last_feed, title: 'Upload your product feed', text: 'Drop the AliExpress export on the Feed tab.', href: '#feed', cta: 'Upload your feed' },
      { done: !!(ov.ready && ov.ready.telegram), title: 'Add your Telegram token', text: 'Channels tab: bot token and chat id.', href: '#channels', cta: 'Add Telegram token' },
      { done: reviewed, title: 'Review the first picks in dry-run', text: 'Open the Picks tab and look at the preview pages.', href: '#picks', cta: 'Review your picks' },
      { done: ov.mode === 'live' || (!ov.dry_run), title: 'Switch to LIVE', text: 'Settings tab. Nothing is sent until you do this.', href: '#settings', cta: 'Go to Settings' },
    ];
    const nextStep = steps.find((s) => !s.done);

    const statusText = {
      live: ['Autopilot is LIVE', 'The website is pushed to GitHub and posts are sent to your real channels.', 'ok'],
      'dry-run': ['Autopilot is in DRY-RUN', 'Nothing leaves this PC. Picks and posts are prepared and previewed here only.', ''],
      paused: ['Autopilot is PAUSED', 'Nothing is planned, published or posted until you resume.', 'danger'],
    }[ov.mode] || ['Autopilot', '', ''];
    const statusCard = el('section', { class: `card status-card ${statusText[2]}`, 'aria-labelledby': 'st-h' },
      badge(MODE_LABEL[ov.mode] || ov.mode, 'mode', null),
      el('div', { class: 'grow' }, el('h2', { id: 'st-h', text: statusText[0] }), el('p', { class: 'muted', text: statusText[1] }),
        el('p', { class: 'muted small', text: ov.last_tick ? `Last check ${rel(ov.last_tick)}` : 'The autopilot has not run yet.' })),
      ov.paused ? el('button', { type: 'button', class: 'btn btn-primary', text: 'Resume', on: { click: () => $('#btn-pause').click() } }) : null);
    statusCard.firstChild.className = 'badge mode';
    statusCard.firstChild.dataset.mode = ov.mode;

    const warnCard = ov.warnings && ov.warnings.length
      ? el('section', { class: 'card warn', role: 'region', 'aria-label': 'Warnings' }, el('h3', { text: 'Needs attention' }),
        el('ul', { class: 'warn-list' }, ov.warnings.map((w) => el('li', { text: w })))) : null;

    const tile = (n, label, sub) => el('div', { class: 'card tile' }, el('div', { class: 'num', text: num(n) }), el('div', { class: 'lbl', text: label }),
      sub ? el('div', { class: 'lbl small', text: sub }) : null);
    const tiles = el('div', { class: 'grid grid-4' },
      tile(items.feature, 'Featured items', `${num(items.catalog)} in catalog`),
      tile((picks.planned || 0) + (picks.approved || 0), 'Upcoming picks', picks.planned ? `${picks.planned} need attention` : null),
      tile(posts.queued, 'Posts queued', posts.manual ? `${posts.manual} manual to paste` : null),
      tile(posts.sent, 'Posts sent', posts.dry ? `${posts.dry} dry-run only` : null));

    const started = steps.every((s) => s.done) ? null : el('section', { class: 'card', 'aria-labelledby': 'gs-h' },
      el('h3', { id: 'gs-h', text: 'Get started' }),
      el('ol', { class: 'list steps' }, steps.map((s, i) => el('li', null,
        el('span', { class: `step-mark ${s.done ? 'done' : ''}`, text: s.done ? '\u2713' : String(i + 1), 'aria-hidden': 'true' }),
        el('div', { class: 'grow' }, el('strong', { text: s.title }), s.done ? el('span', { class: 'sr-only muted small', text: ' (done)' }) : null,
          el('div', { class: 'muted small', text: s.text }))))),
      nextStep ? el('p', null, linkBtn(nextStep.href, nextStep.cta, 'btn btn-primary btn-big')) : null);

    const nextPicks = el('section', { class: 'card', 'aria-labelledby': 'np-h' }, el('h3', { id: 'np-h', text: 'Next pick' }),
      ov.next_picks && ov.next_picks.length
        ? el('ul', { class: 'list' }, ov.next_picks.map((p) => el('li', null, el('strong', { text: fmtDay(p.day) }),
          el('span', { class: 'grow', dir: 'auto', text: p.title_en || p.slug }), statusBadge(p.status), el('a', { href: '#picks', text: 'Review' }))))
        : el('p', { class: 'muted', text: 'No upcoming picks yet. Upload a feed and the autopilot plans them for you.' }));

    const nextPosts = el('section', { class: 'card', 'aria-labelledby': 'nx-h' }, el('h3', { id: 'nx-h', text: 'Next posts' }),
      ov.next_posts && ov.next_posts.length
        ? el('ul', { class: 'list' }, ov.next_posts.map((p) => el('li', null, el('strong', { text: CH_LABEL[p.channel] || p.channel }),
          badge(KIND_LABEL[p.kind] || p.kind), el('span', { class: 'grow muted', text: `${fmtDT(p.scheduled_at)} (${rel(p.scheduled_at)})` }), statusBadge(p.status))))
        : el('p', { class: 'muted', text: 'No posts waiting. They are queued when a pick is published.' }));

    const channelsCard = el('section', { class: 'card', 'aria-labelledby': 'ch-h' }, el('h3', { id: 'ch-h', text: 'Channels' }),
      el('ul', { class: 'list' }, CHANNELS.map((c) => {
        const conf = (ov.channels || {})[c.key] || {};
        const manual = c.key === 'facebook_group';
        return el('li', null, el('strong', { class: 'grow', text: c.label }),
          badge(conf.enabled ? 'Enabled' : 'Off', conf.enabled ? 's-yes' : 's-cancelled'),
          manual ? badge('Browser', 's-manual') : badge((ov.ready || {})[c.key] ? 'Credentials set' : 'Not set', (ov.ready || {})[c.key] ? 's-yes' : 's-no'),
          el('a', { href: '#channels', text: 'Set up' }));
      })));

    return el('div', { class: 'stack' }, head('Overview'), statusCard, warnCard, tiles, started, el('div', { class: 'grid grid-2' }, nextPicks, nextPosts), channelsCard);
  }

  // ───────────────────────── Feed ─────────────────────────
  const parseSummary = (s) => { try { return JSON.parse(s) || {}; } catch (e) { return {}; } };

  function importResult(r) {
    if (r.error) return el('div', { class: 'card danger' }, el('h3', { class: 'mono', text: r.file || 'File' }), el('p', { class: 'post-err', text: `Import failed: ${r.error}` }));
    const stat = (label, v) => el('div', null, el('div', { class: 'num', style: 'font-family:var(--serif);font-size:1.5rem;font-weight:700', text: num(v) }), el('div', { class: 'muted small', text: label }));
    const reasons = Object.entries(r.reasons || {}).sort((a, b) => b[1] - a[1]);
    return el('div', { class: 'card ok' }, el('h3', { text: `Imported ${r.file || 'file'}` }),
      el('div', { class: 'grid grid-4' }, stat('Rows', r.rows), stat('New items', r.new), stat('Updated', r.updated), stat('Featured', r.featured), stat('Catalog', r.catalog), stat('Rejected', r.rejected)),
      reasons.length ? el('div', null, el('span', { class: 'sub', style: 'margin-top:12px', text: 'Why items were rejected' }),
        el('div', { class: 'row' }, reasons.map(([k, v]) => el('span', { class: 'chip', text: `${k}: ${num(v)}` })))) : null);
  }

  async function handleFiles(fileList) {
    const files = [...fileList];
    if (!files.length) return;
    const bad = files.find((f) => !/\.(xls|xlsx|csv)$/i.test(f.name));
    if (bad) { toast(`"${bad.name}" is not supported. Use .xls, .xlsx or .csv.`, 'error'); return; }
    state.uploading = true;
    $('.dropzone', view)?.setAttribute('aria-busy', 'true');
    state.uploadResults = [];
    for (const f of files) {
      const r = await attempt(() => api(`/api/feeds/upload?name=${encodeURIComponent(f.name)}`, { method: 'POST', raw: f }));
      if (r) {
        const list = r.imported || [];
        if (!list.length) toast(`No data was imported from ${f.name}.`, 'error');
        state.uploadResults.push(...list);
      }
    }
    state.uploading = false;
    if (state.uploadResults.length) toast('Feed import finished', 'success');
    await refreshTop();
    render();
  }

  function apiSearchCard(secrets, settings) {
    const credDefs = [['aliexpress_app_key', 'App Key', false], ['aliexpress_app_secret', 'App Secret', true], ['aliexpress_tracking_id', 'Tracking ID', false]];
    const credInputs = credDefs.map(([key, label, isPw]) => ({ key, label, node: el('input', { type: isPw ? 'password' : 'text', autocomplete: 'off', spellcheck: 'false', placeholder: 'Leave empty to keep' }) }));
    const credStatus = el('span', { class: 'muted small', role: 'status' });
    async function saveCreds() {
      const sec = {};
      credInputs.forEach((i) => { if (i.node.value.trim()) sec[i.key] = i.node.value.trim(); });
      if (!Object.keys(sec).length) { toast('Enter at least one value.', 'error'); return; }
      const ok = await attempt(() => api('/api/secrets', { method: 'POST', body: sec }), 'AliExpress credentials saved');
      if (!ok) return;
      credInputs.forEach((i) => { i.node.value = ''; });
      render();
    }
    const kw = el('input', { type: 'text', maxlength: '100', placeholder: 'e.g. kitchen gadgets' });
    const minP = el('input', { type: 'number', min: '0', step: '0.5', placeholder: '5' });
    const maxP = el('input', { type: 'number', min: '0', step: '0.5', placeholder: '60' });
    const sort = select([['LAST_VOLUME_DESC', 'Most orders'], ['SALE_PRICE_ASC', 'Lowest price'], ['SALE_PRICE_DESC', 'Highest price']], 'LAST_VOLUME_DESC');
    const hot = toggle('Hot products only', false);
    const weekly = toggle('Automatically import AliExpress best sellers every Sunday at 10:00 (configured timezone)',
      !!settings.weekly_api_discovery, { on: { change: (e) => attempt(() => api('/api/settings', {
        method: 'POST', body: { weekly_api_discovery: e.target.checked },
      }), 'Saved') } });
    const out = el('div', { class: 'stack', 'aria-live': 'polite' });
    const go = el('button', { type: 'submit', class: 'btn btn-primary', text: 'Search and import' });
    async function search() {
      if (!kw.value.trim()) { toast('Enter keywords first.', 'error'); return; }
      go.disabled = true;
      go.textContent = 'Searching...';
      const body = { keywords: kw.value.trim(), min_price: minP.value, max_price: maxP.value, sort: sort.value, hot: hot.input.checked, pages: 2 };
      const r = await attempt(() => api('/api/aliexpress/search', { method: 'POST', body }));
      go.disabled = false;
      go.textContent = 'Search and import';
      if (!r) return;
      const s = r.stats;
      out.replaceChildren(
        el('p', { text: `${num(s.rows)} products found: ${num(s.featured)} featurable, ${num(s.catalog)} catalog, ${num(s.rejected)} rejected (${num(s.new)} new).` }),
        r.top.length ? el('div', { class: 'table-wrap' }, el('table', null,
          el('thead', null, el('tr', null, ['Product', 'Price', 'Orders', 'Rating', 'Commission', 'Score', 'Tier'].map((h, i) => el('th', { class: i > 0 && i < 6 ? 'num' : null, text: h })))),
          el('tbody', null, r.top.map((t) => el('tr', null,
            el('td', { dir: 'auto', text: t.short_name || t.id }), el('td', { class: 'num', text: money(t.price) }), el('td', { class: 'num', text: num(t.orders) }),
            el('td', { class: 'num', text: t.rating == null ? '-' : `${t.rating}%` }), el('td', { class: 'num', text: t.commission_pct == null ? '-' : `${t.commission_pct}%` }),
            el('td', { class: 'num', text: t.score == null ? '-' : String(Math.round(t.score)) }), el('td', { text: t.tier === 'reject' ? `Rejected: ${t.reject_reason}` : t.tier })))))) : null);
      toast('Search imported', 'success');
      await refreshTop();
    }
    const credsDone = secrets.aliexpress_app_key && secrets.aliexpress_app_secret && secrets.aliexpress_tracking_id;
    const credsForm = el('form', { class: 'stack', novalidate: true, on: { submit: (e) => { e.preventDefault(); saveCreds(); } } },
      el('p', { class: 'muted small', text: 'Write-only. All three values are kept in Windows Credential Manager and never shown again.' }),
      el('div', { class: 'form-grid' }, credInputs.map((i) => el('div', { class: 'field' },
        el('div', { class: 'row', style: 'gap:8px' }, el('label', { for: `api-${i.key}`, text: i.label }), badge(secrets[i.key] ? 'set' : 'not set', secrets[i.key] ? 's-yes' : 's-no')),
        (i.node.id = `api-${i.key}`, i.node)))),
      el('div', { class: 'row' }, el('button', { type: 'submit', class: 'btn', text: 'Save credentials' }), credStatus));
    return el('section', { class: 'card', 'aria-labelledby': 'api-h' }, el('h3', { id: 'api-h', text: 'Search with the AliExpress API' }),
      el('p', { class: 'muted', text: 'Finds products by keyword, then vets them exactly like a feed file. Nothing is published from here; results appear under Items.' }),
      credsDone ? details('api-creds', 'API credentials (set)', credsForm)
        : el('div', { class: 'stack' }, el('strong', { text: 'Step 1: API credentials (required)' }), credsForm),
      weekly.node,
      el('p', { class: 'muted small', text: 'Search results are added to Items and pass the normal product-vetting rules; nothing is published automatically.' }),
      el('form', { class: 'stack', novalidate: true, on: { submit: (e) => { e.preventDefault(); search(); } } },
        el('div', { class: 'form-grid' }, field('Keywords', kw), field('Min price ($)', minP), field('Max price ($)', maxP), field('Sort by', sort)),
        hot.node, el('div', { class: 'row' }, go)),
      out);
  }

  async function viewFeed() {
    const [feeds, cfg] = await Promise.all([api('/api/feeds'), api('/api/settings')]);
    const fileInput = el('input', { type: 'file', accept: '.xls,.xlsx,.csv', multiple: true, hidden: true, 'aria-label': 'Feed file',
      on: { change: (e) => { handleFiles(e.target.files); e.target.value = ''; } } });
    const zone = el('div', { class: 'dropzone', tabindex: '0', role: 'button', 'aria-label': 'Drop a feed file here or press Enter to choose one',
      on: {
        click: () => fileInput.click(),
        keydown: (e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); fileInput.click(); } },
        dragover: (e) => { e.preventDefault(); zone.classList.add('over'); },
        dragleave: () => zone.classList.remove('over'),
        drop: (e) => { e.preventDefault(); zone.classList.remove('over'); handleFiles(e.dataTransfer.files); },
      } },
      el('span', { class: 'big', text: 'Drop your product feed here' }),
      el('p', { class: 'muted', text: '.xls, .xlsx or .csv' }),
      el('span', { class: 'btn btn-primary', text: 'Choose file' }));
    // Page-level drops outside the zone must not navigate away from the dashboard.
    const last = feeds[0];
    const ls = last ? parseSummary(last.summary) : {};
    const lastCard = last ? el('section', { class: 'card', 'aria-labelledby': 'lf-h' }, el('h3', { id: 'lf-h', text: 'Last import' }),
      el('p', null, el('strong', { class: 'mono', text: last.filename }), ` \u00b7 ${fmtDT(last.imported_at)} (${rel(last.imported_at)})`),
      el('p', { class: 'muted', text: `${num(last.rows)} rows, ${num(last.new_items)} new, ${num(last.updated)} updated, ${num(ls.featured)} featured, ${num(ls.catalog)} catalog, ${num(last.rejected)} rejected.` }),
      Object.keys(ls.reasons || {}).length ? el('div', { class: 'row' }, Object.entries(ls.reasons).sort((a, b) => b[1] - a[1]).map(([k, v]) => el('span', { class: 'chip', text: `${k}: ${num(v)}` }))) : null)
      : null;
    const history = feeds.length ? el('div', { class: 'table-wrap' }, el('table', null,
      el('thead', null, el('tr', null, ['Imported', 'File', 'Rows', 'New', 'Updated', 'Featured', 'Rejected'].map((h, i) => el('th', { class: i > 1 ? 'num' : null, text: h })))),
      el('tbody', null, feeds.map((f) => { const s = parseSummary(f.summary); return el('tr', null,
        el('td', { text: fmtDT(f.imported_at) }), el('td', { class: 'mono', text: f.filename }), el('td', { class: 'num', text: num(f.rows) }),
        el('td', { class: 'num', text: num(f.new_items) }), el('td', { class: 'num', text: num(f.updated) }),
        el('td', { class: 'num', text: s.featured == null ? '-' : num(s.featured) }), el('td', { class: 'num', text: num(f.rejected) })); }))))
      : empty('No feeds yet', 'Your imports will be listed here.');
    return el('div', { class: 'stack' }, head('Feed'),
      el('p', { class: 'notice', text: 'Export your product list from the AliExpress affiliate portal and drop the .xls here. Re-upload every 1-2 weeks; picks stop when the feed is older than max_feed_age_days.' }),
      zone, fileInput,
      apiSearchCard(cfg.secrets || {}, cfg.settings || {}),
      state.uploadResults.map(importResult), lastCard, el('h3', { text: 'Import history' }), history);
  }

  // ───────────────────────── Items ─────────────────────────
  async function itemAction(it, body, okMsg) {
    const r = await attempt(() => api(`/api/items/${encodeURIComponent(it.id)}`, { method: 'POST', body }), okMsg);
    if (r) render();
  }
  function itemCard(it) {
    const tierLabel = { feature: 'Featured', catalog: 'Catalog', reject: 'Rejected' }[it.tier] || it.tier;
    const href = safeUrl(it.tracking_url);
    const score = it.score == null ? null : Math.round(it.score * 10) / 10;
    return el('article', { class: `card item ${it.excluded ? 'excluded' : ''}` },
      img(it.image_url, it.short_name || 'Product image', 240, 240, 'thumb') || el('div', { class: 'thumb' }),
      el('div', { class: 'row' }, badge(tierLabel, `s-${it.tier}`), score != null ? badge(`Score ${score}`) : null,
        it.pinned ? badge('Pinned', 's-manual') : null, it.excluded ? badge('Excluded', 's-failed') : null),
      el('div', { class: 'name', dir: 'auto', title: it.title, text: it.short_name || it.title }),
      el('div', { class: 'muted small', text: it.category || '' }),
      el('div', { class: 'price' }, money(it.price), ' ', it.orig_price && it.orig_price > it.price ? el('s', { text: money(it.orig_price) }) : null,
        it.discount_pct ? el('span', { class: 'chip', style: 'margin-left:6px', text: `-${Math.round(it.discount_pct)}%` }) : null),
      el('div', { class: 'muted small', text: `${num(it.orders)} orders${it.commission_pct != null ? ` \u00b7 ${it.commission_pct}% commission` : ''}` }),
      it.tier === 'reject' && it.reject_reason ? el('div', { class: 'post-err small', text: `Rejected: ${it.reject_reason}` }) : null,
      it.flags && it.flags.length ? el('div', { class: 'row', style: 'gap:4px' }, it.flags.map((f) => el('span', { class: 'chip flag', text: f }))) : null,
      el('div', { class: 'actions' },
        it.excluded
          ? el('button', { type: 'button', class: 'btn btn-sm', text: 'Include', on: { click: () => itemAction(it, { excluded: false }, 'Item included again') } })
          : el('button', { type: 'button', class: 'btn btn-sm btn-danger', text: 'Exclude', on: { click: async () => {
            const ok = await confirmDialog({ title: 'Exclude this item?', body: [it.short_name || it.title, 'It will never be picked or posted, and upcoming picks that contain it are re-planned.'], ok: 'Exclude', danger: true });
            if (ok) itemAction(it, { excluded: true }, (r) => `Item excluded. ${r.replanned_picks || 0} upcoming pick(s) re-planned.`);
          } } }),
        el('button', { type: 'button', class: 'btn btn-sm', 'aria-pressed': String(!!it.pinned), text: it.pinned ? 'Unpin' : 'Pin',
          on: { click: () => itemAction(it, { pinned: !it.pinned }, it.pinned ? 'Item unpinned' : 'Item pinned') } }),
        href ? extLink(href, 'Open on AliExpress', 'btn btn-sm', 'sponsored nofollow noopener') : null));
  }

  async function viewItems() {
    const f = state.items;
    const qs = new URLSearchParams({ tier: f.tier, sort: f.sort, page: String(f.page), size: String(PAGE_SIZE) });
    if (f.q) qs.set('q', f.q);
    if (f.cat) qs.set('cat', f.cat);
    if (f.flagged) qs.set('flagged', '1');
    const [cats, data] = await Promise.all([api('/api/categories'), api(`/api/items?${qs}`)]);
    if (!data.rows.length && f.page > 1) { f.page = 1; return viewItems(); }
    const pages = Math.max(1, Math.ceil(data.total / data.size));
    let timer;
    const search = el('input', { type: 'search', value: f.q, placeholder: 'Search title or id', 'data-focus': 'items-q', 'aria-label': 'Search items',
      on: { input: (e) => { clearTimeout(timer); timer = setTimeout(change('items-q', () => { f.q = e.target.value.trim(); f.page = 1; }), 450); } } });
    const seg = el('div', { class: 'segmented', role: 'group', 'aria-label': 'Tier' }, [['feature', 'Featured'], ['catalog', 'Catalog'], ['reject', 'Rejected']].map(([v, t]) =>
      el('button', { type: 'button', 'aria-pressed': String(f.tier === v), 'data-focus': `tier-${v}`, text: t, on: { click: change(`tier-${v}`, () => { f.tier = v; f.page = 1; }) } })));
    const catSel = select([['', 'All categories'], ...cats.map((c) => [c.cat_slug, `${c.category} (${c.n})`])], f.cat,
      { 'aria-label': 'Category', 'data-focus': 'items-cat', on: { change: (e) => change('items-cat', () => { f.cat = e.target.value; f.page = 1; })() } });
    const sortSel = select([['score', 'Best score'], ['orders', 'Most orders'], ['price', 'Lowest price'], ['new', 'Newest']], f.sort,
      { 'aria-label': 'Sort', 'data-focus': 'items-sort', on: { change: (e) => change('items-sort', () => { f.sort = e.target.value; f.page = 1; })() } });
    const flagged = toggle('Flagged only', f.flagged, { 'data-focus': 'items-flag', on: { change: (e) => change('items-flag', () => { f.flagged = e.target.checked; f.page = 1; })() } });
    flagged.input.removeAttribute('role');
    const bar = el('div', { class: 'card row', role: 'search' }, seg, el('div', { class: 'grow', style: 'min-width:180px' }, search), catSel, sortSel, flagged.node);
    const pager = el('nav', { class: 'pager', 'aria-label': 'Pagination' },
      el('button', { type: 'button', class: 'btn', text: 'Previous', disabled: f.page <= 1, on: { click: change(null, () => { f.page -= 1; }) } }),
      el('span', { class: 'muted', text: `Page ${data.page} of ${pages} \u00b7 ${num(data.total)} items` }),
      el('button', { type: 'button', class: 'btn', text: 'Next', disabled: f.page >= pages, on: { click: change(null, () => { f.page += 1; }) } }));
    return el('div', { class: 'stack' }, head('Items'), bar,
      data.rows.length ? el('div', { class: 'cards' }, data.rows.map(itemCard)) : empty('No items match', 'Try another tier, clear the search, or upload a feed on the Feed tab.'),
      data.total > data.size ? pager : null);
  }

  // ───────────────────────── Picks ─────────────────────────
  async function pickPublish(p) {
    const dry = !state.ov || state.ov.dry_run;
    const ok = await confirmDialog({
      title: 'Publish this pick now?',
      body: [p.title_en || p.slug, dry ? 'Dry-run: the page is generated in the local preview only and posts are simulated.'
        : 'LIVE: the page is pushed to GitHub right away and posts are queued for your real channels.'],
      ok: 'Publish now',
    });
    if (!ok) return;
    const r = await attempt(() => api(`/api/picks/${p.id}/publish`, { method: 'POST' }),
      (x) => `Published${x.live ? '' : ' (dry-run)'}. ${x.posts || 0} post(s) queued.`);
    if (r) { await refreshTop(); render(); }
  }
  async function pickSimple(p, action, msg) {
    if (await attempt(() => api(`/api/picks/${p.id}/${action}`, { method: 'POST' }), msg)) { await refreshTop(); render(); }
  }
  function pickCard(p) {
    const dry = !state.ov || state.ov.dry_run;
    const slug = encodeURIComponent(p.slug);
    const actions = [];
    if (p.status === 'planned') actions.push(el('button', { type: 'button', class: 'btn btn-primary', text: 'Approve', on: { click: () => pickSimple(p, 'approve', 'Pick approved') } }));
    if (p.status === 'approved') actions.push(el('button', { type: 'button', class: 'btn btn-primary', text: 'Publish now', on: { click: () => pickPublish(p) } }));
    if (p.status === 'planned' || p.status === 'approved') actions.push(el('button', { type: 'button', class: 'btn', text: 'Skip', on: { click: () => pickSimple(p, 'skip', 'Pick skipped') } }));
    if (p.status === 'published') {
      if (dry) {
        actions.push(extLink(`/preview/picks/${slug}/`, 'Preview page', 'btn'));
        actions.push(extLink(`/preview/he/picks/${slug}/`, 'Preview (Hebrew)', 'btn'));
      } else {
        const en = safeUrl(p.url_en, true), he = safeUrl(p.url_he, true);
        if (en) actions.push(extLink(en, 'Open live page', 'btn'));
        if (he) actions.push(extLink(he, 'Open Hebrew page', 'btn'));
      }
    }
    return el('article', { class: 'card pick' },
      el('div', { class: 'pick-head' }, el('strong', { text: fmtDay(p.day) }), statusBadge(p.status), p.theme_key ? el('span', { class: 'muted small', text: p.theme_key }) : null),
      el('h3', { dir: 'auto', text: p.title_en || p.slug }),
      p.title_he ? el('div', { dir: 'auto', class: 'muted', text: p.title_he }) : null,
      el('div', { class: 'strip' }, (p.items || []).map((i) => el('figure', { class: i.excluded ? 'excl' : '', title: i.excluded ? 'Excluded item' : null },
        img(i.image_url, i.short_name || 'Product', 84, 84) || el('div', { style: 'width:84px;height:84px' }),
        el('figcaption', { dir: 'auto', text: i.short_name || i.id }), el('figcaption', { text: `${money(i.price)} \u00b7 ${num(i.orders)}` })))),
      p.gate && p.gate.length ? el('div', { class: 'gate', role: 'note' }, el('strong', { text: 'Needs your attention' }),
        el('ul', null, p.gate.map((g) => el('li', { text: g })))) : null,
      p.note ? el('div', { class: 'muted small', text: p.note }) : null,
      details(`pick-${p.id}`, 'Intro text', p.intro_en ? el('div', { class: 'body', dir: 'auto', text: p.intro_en }) : null,
        p.intro_he ? el('div', { class: 'body', dir: 'auto', text: p.intro_he }) : null),
      actions.length ? el('div', { class: 'row' }, actions) : null);
  }
  async function viewPicks() {
    const f = state.picks;
    const picks = await api(`/api/picks?limit=60${f.status ? `&status=${encodeURIComponent(f.status)}` : ''}`);
    if (picks.length) storageSet('ap_reviewed', '1');
    const filter = select([['', 'All statuses'], ...Object.entries(PICK_LABEL)], f.status,
      { 'aria-label': 'Filter by status', 'data-focus': 'picks-status', on: { change: (e) => change('picks-status', () => { f.status = e.target.value; })() } });
    return el('div', { class: 'stack' }, head('Picks', filter),
      picks.length ? el('div', { class: 'grid grid-2' }, picks.map(pickCard))
        : empty('No picks here yet', f.status ? 'No picks have this status.' : 'Upload a feed and the autopilot plans a daily pick for you.',
          f.status ? null : linkBtn('#feed', 'Go to Feed', 'btn btn-primary')));
  }

  // ───────────────────────── Trends ─────────────────────────
  const SOURCE_LABEL = { google_trends: 'Google Trends', google_suggest: 'Google searches', mastodon: 'Mastodon' };
  async function viewTrends() {
    const [t, s] = await Promise.all([api('/api/trends'), api('/api/settings')]);
    const daily = toggle('Research trends once a day and draft picks (you still approve each one)', !!s.settings.trend_research_daily,
      { on: { change: (e) => attempt(() => api('/api/settings', { method: 'POST', body: { trend_research_daily: e.target.checked } }), 'Saved') } });
    const runBtn = el('button', { type: 'button', class: 'btn btn-primary', text: 'Research trends now', on: { click: async (e) => {
      e.currentTarget.disabled = true;
      e.currentTarget.textContent = 'Researching...';
      const r = await attempt(() => api('/api/trends/research', { method: 'POST' }),
        (x) => `${x.signals} signals, ${x.drafted.length} draft(s) created${Object.keys(x.errors).length ? `, ${Object.keys(x.errors).length} source(s) failed` : ''}`);
      if (r) render();
      else { e.currentTarget.disabled = false; e.currentTarget.textContent = 'Research trends now'; }
    } } });
    const draft = (x) => async (e) => {
      e.currentTarget.disabled = true;
      if (await attempt(() => api('/api/trends/draft', { method: 'POST', body: { term: x.term, source: x.source } }), 'Draft created. Review it on the Picks tab')) render();
      else e.currentTarget.disabled = false;
    };
    const sug = t.suggestions.map((x) => el('article', { class: 'card stack', style: 'padding:14px' },
      el('div', { class: 'row' }, el('strong', { class: 'grow', dir: 'auto', text: x.term }), badge(SOURCE_LABEL[x.source] || x.source), badge(`score ${x.score}`)),
      el('div', { class: 'muted small', dir: 'auto', text: x.items.map((i) => i.short_name).join(' \u00b7 ') }),
      el('div', { class: 'row' }, el('button', { type: 'button', class: 'btn btn-sm btn-primary', text: 'Draft a pick', on: { click: draft(x) } }))));
    const matched = new Set(t.suggestions.map((x) => x.term));
    const rest = t.top.filter((x) => !matched.has(x.term)).slice(0, 20);
    return el('div', { class: 'stack' }, head('Trends', runBtn), daily.node,
      el('p', { class: 'muted', text: `Signals today: ${t.signals}. ${t.last_research ? `Last research ${rel(t.last_research)}.` : 'Not researched yet.'} A trend only becomes a draft when at least 3 eligible products really match its words.` }),
      el('h3', { text: 'Ready to draft' }),
      sug.length ? el('div', { class: 'grid grid-2' }, sug) : empty('Nothing matches yet', 'Run the research, or import more products so trends can be matched.'),
      rest.length ? details('trends-rest', `Other signals without matching products (${rest.length})`,
        el('ul', null, rest.map((x) => el('li', { dir: 'auto', text: `${x.term} - ${SOURCE_LABEL[x.source] || x.source}, score ${x.score}` })))) : null);
  }

  // ───────────────────────── Posts ─────────────────────────
  async function postAction(p, action, msg) {
    if (await attempt(() => api(`/api/posts/${p.id}/${action}`, { method: 'POST' }), msg)) { await refreshTop(); render(); }
  }
  function postCard(p) {
    const actions = [];
    if (p.status === 'manual') actions.push(el('button', { type: 'button', class: 'btn btn-sm btn-primary', text: 'I posted it', on: { click: () => postAction(p, 'done', 'Marked as posted') } }));
    if (p.status === 'failed' || p.status === 'expired') actions.push(el('button', { type: 'button', class: 'btn btn-sm', text: 'Retry', on: { click: () => postAction(p, 'retry', 'Post queued again') } }));
    if (['queued', 'blocked', 'manual'].includes(p.status)) actions.push(el('button', { type: 'button', class: 'btn btn-sm btn-danger', text: 'Cancel', on: { click: () => postAction(p, 'cancel', 'Post cancelled') } }));
    if (p.text) actions.push(el('button', { type: 'button', class: 'btn btn-sm', text: 'Copy text', on: { click: () => copyText(p.text) } }));
    const link = safeUrl(p.link);
    return el('article', { class: 'card stack', style: 'padding:14px' },
      el('div', { class: 'row' }, el('strong', { text: CH_LABEL[p.channel] || p.channel }), badge(KIND_LABEL[p.kind] || p.kind),
        badge((p.lang || '').toUpperCase()), statusBadge(p.status), el('span', { class: 'muted small grow', text: `${fmtDT(p.scheduled_at)} (${rel(p.scheduled_at)})` }),
        p.attempts ? el('span', { class: 'muted small', text: `${p.attempts} attempt(s)` }) : null),
      p.pick_title ? el('div', { class: 'muted small' }, 'Pick: ', el('a', { href: '#picks', dir: 'auto', text: p.pick_title })) : null,
      p.status === 'uncertain' ? el('div', { class: 'gate', text: UNCERTAIN_TIP }) : null,
      p.error ? el('div', { class: 'post-err', text: p.error }) : null,
      p.gate && p.gate.length ? el('div', { class: 'gate' }, el('strong', { text: 'Blocked by checks' }), el('ul', null, p.gate.map((g) => el('li', { text: g })))) : null,
      details(`post-${p.id}`, 'Show full text', el('pre', { class: 'post-text', dir: 'auto', text: p.text || '(no text)' }),
        img(p.image_url, 'Post image', 160, 160, 'post-img'),
        link ? el('p', { class: 'small' }, 'Link: ', el('a', { href: link, target: '_blank', rel: 'noopener', text: link })) : null),
      p.sent_at ? el('div', { class: 'muted small', text: `Sent ${fmtDT(p.sent_at)}` }) : null,
      actions.length ? el('div', { class: 'row' }, actions) : null);
  }
  async function viewPosts() {
    const f = state.posts;
    const all = await api(`/api/posts?limit=200${f.status ? `&status=${encodeURIComponent(f.status)}` : ''}`);
    const posts = f.channel ? all.filter((p) => p.channel === f.channel) : all;
    const chSel = select([['', 'All channels'], ...CHANNELS.map((c) => [c.key, c.label])], f.channel,
      { 'aria-label': 'Filter by channel', 'data-focus': 'posts-ch', on: { change: (e) => change('posts-ch', () => { f.channel = e.target.value; })() } });
    const stSel = select([['', 'All statuses'], ...POST_STATUSES.map((s) => [s, s])], f.status,
      { 'aria-label': 'Filter by status', 'data-focus': 'posts-st', on: { change: (e) => change('posts-st', () => { f.status = e.target.value; })() } });
    return el('div', { class: 'stack' }, head('Posts', chSel, stSel),
      posts.length ? el('div', { class: 'stack' }, posts.map(postCard)) : empty('No posts to show', 'Posts are created automatically when a pick is published.'));
  }

  // ───────────────────────── Channels ─────────────────────────
  function timesEditor(label, initial, onDirty) {
    let times = [...(initial || [])].sort();
    const box = el('div', { class: 'times' });
    const timeInput = el('input', { type: 'time', 'aria-label': `New ${label.toLowerCase()} time` });
    const draw = () => {
      box.replaceChildren(...times.map((t) => el('span', { class: 'chip' }, t,
        el('button', { type: 'button', class: 'chip-btn', 'aria-label': `Remove ${t}`, text: '\u00d7', on: { click: () => { times = times.filter((x) => x !== t); draw(); onDirty(); } } }))),
        timeInput, el('button', { type: 'button', class: 'btn btn-sm', text: 'Add time', on: { click: () => {
          if (!/^([01]\d|2[0-3]):[0-5]\d$/.test(timeInput.value)) { toast('Pick a time first.', 'error'); return; }
          if (!times.includes(timeInput.value)) times = [...times, timeInput.value].sort();
          timeInput.value = ''; draw(); onDirty();
        } } }));
      if (!times.length) box.prepend(el('span', { class: 'muted small', text: 'None' }));
    };
    draw();
    return { node: el('div', null, el('span', { class: 'sub', text: label }), box), get: () => times };
  }

  function channelCard(c, conf, secrets) {
    const form = el('form', { class: 'card chan', 'data-track': c.key, 'aria-label': c.label, novalidate: true,
      on: { submit: (e) => { e.preventDefault(); save(); } } });
    const enabled = toggle('Enabled', !!conf.enabled);
    const lang = select([['he', 'Hebrew (he)'], ['en', 'English (en)']], conf.lang || 'en');
    const markDirty = () => state.dirty.add(c.key);
    const daily = timesEditor('Daily pick posts', conf.slots, markDirty);
    const spot = timesEditor('Item spotlight posts', conf.spotlight_slots, markDirty);
    const inputs = c.secrets.map(([key, label, isPw]) => ({ key, label, node: el('input', { type: isPw ? 'password' : 'text', autocomplete: 'off', placeholder: 'Leave empty to keep', spellcheck: 'false' }) }));
    const credBlock = c.secrets.length ? el('div', { class: 'stack' }, el('span', { class: 'sub', text: 'Credentials (write-only, never shown again)' }),
      el('div', { class: 'form-grid' }, inputs.map((i) => el('div', { class: 'field' },
        el('div', { class: 'row', style: 'gap:8px' }, el('label', { for: `${c.key}-${i.key}`, text: i.label }), badge(secrets[i.key] ? 'set' : 'not set', secrets[i.key] ? 's-yes' : 's-no')),
        (i.node.id = `${c.key}-${i.key}`, i.node)))))
      : el('p', { class: 'muted small', text: 'No credentials needed.' });
    const status = el('span', { class: 'muted small', role: 'status' });
    async function save() {
      const body = { channels: { [c.key]: { enabled: enabled.input.checked, lang: lang.value, slots: daily.get(), spotlight_slots: spot.get() } } };
      const sec = {};
      inputs.forEach((i) => { if (i.node.value.trim()) sec[i.key] = i.node.value.trim(); });
      const ok = await attempt(async () => {
        await api('/api/settings', { method: 'POST', body });
        if (Object.keys(sec).length) await api('/api/secrets', { method: 'POST', body: sec });
        return true;
      }, `${c.label} saved`);
      if (!ok) return;
      inputs.forEach((i) => { i.node.value = ''; });
      state.dirty.delete(c.key);
      status.textContent = 'Saved';
      await refreshTop();
      if (!state.dirty.size) render();
    }
    form.append(
      el('div', { class: 'chan-head' }, el('h3', { text: c.label }), enabled.node),
      el('div', { class: 'help', text: c.help }),
      el('div', { class: 'field', style: 'max-width:260px' }, el('label', { text: 'Post language', for: `${c.key}-lang` }), (lang.id = `${c.key}-lang`, lang)),
      daily.node, spot.node, credBlock,
      el('div', { class: 'row' }, el('button', { type: 'submit', class: 'btn btn-primary', text: `Save ${c.label}` }), status));
    return form;
  }
  async function viewChannels() {
    const { settings, secrets } = await api('/api/settings');
    return el('div', { class: 'stack' }, head('Channels'),
      el('p', { class: 'muted', text: 'Each channel has its own times and credentials. Times are in the shop timezone. Credentials are stored on this PC only.' }),
      el('div', { class: 'grid grid-2' }, CHANNELS.map((c) => channelCard(c, (settings.channels || {})[c.key] || {}, secrets || {}))));
  }

  // ───────────────────────── Settings ─────────────────────────
  const SETTING_GROUPS = [
    { title: 'Site', fields: [
      ['site_base_url', 'Site URL', 'https', 'Public https address of your website'], ['brand', 'Brand name', 'text'],
      ['instagram_url', 'Instagram URL', 'url'], ['telegram_url', 'Telegram URL', 'url'], ['facebook_url', 'Facebook URL', 'url'], ['facebook_group_url', 'Facebook group URL', 'url'] ] },
    { title: 'Schedule', fields: [
      ['timezone', 'Timezone', 'tz', 'For example Asia/Jerusalem'], ['publish_hour', 'Publish hour (0-23)', 'int', null, 0, 23],
      ['plan_horizon_days', 'Plan ahead (days, 1-14)', 'int', null, 1, 14] ] },
    { title: 'Curation', fields: [
      ['pick_size', 'Items per pick (3-5)', 'int', null, 3, 5], ['min_orders_feature', 'Min orders to feature', 'int', null, 0],
      ['min_price', 'Min price ($)', 'num', null, 0], ['max_price_feature', 'Max price to feature ($)', 'num', null, 0],
      ['cooldown_days', 'Cooldown before re-featuring (days)', 'int', null, 0], ['max_feed_age_days', 'Max feed age (days)', 'int', 'Picks stop when the feed is older', 1] ] },
  ];
  function validTz(tz) { try { new Intl.DateTimeFormat(undefined, { timeZone: tz }); return true; } catch (e) { return false; } }

  async function viewSettings() {
    const { settings: s } = await api('/api/settings');
    const form = el('form', { class: 'stack', 'data-track': 'settings', novalidate: true, on: { submit: (e) => { e.preventDefault(); save(); } } });
    const inputs = {};

    // Mode: acts immediately (with confirmation), separate from the Save button.
    const dry = toggle('Dry-run mode: nothing is pushed or sent', !!s.dry_run);
    dry.input.addEventListener('change', async () => {
      const wantDry = dry.input.checked;
      if (!wantDry) {
        const ok = await confirmDialog({
          title: 'Switch to LIVE?',
          body: ['The website will be pushed to GitHub and posts will be sent to your real channels, from the next pick on.',
            'Make sure your credentials and the previews look right. You can switch back to dry-run at any time.'],
          ok: 'Go LIVE',
        });
        if (!ok) { dry.input.checked = true; return; }
      }
      dry.input.disabled = true;
      const r = await attempt(() => api('/api/settings', { method: 'POST', body: { dry_run: wantDry } }), wantDry ? 'Back in dry-run' : 'Autopilot is now LIVE');
      if (!r) dry.input.checked = !wantDry;
      await refreshTop();
      render();
    });
    const auto = toggle('Auto-approve picks that pass all checks', !!s.auto_approve);
    inputs.auto_approve = auto.input;
    form.append(el('section', { class: 'card' }, el('h3', { text: 'Mode' }), dry.node,
      el('p', { class: 'muted small', text: 'The dry-run switch applies immediately. Other settings below need Save.' }), auto.node));

    for (const g of SETTING_GROUPS) {
      const grid = el('div', { class: 'form-grid' });
      for (const [key, label, type, hint, min, max] of g.fields) {
        const numeric = type === 'int' || type === 'num';
        const input = el('input', { type: numeric ? 'number' : 'text', value: s[key] == null ? '' : String(s[key]), min, max, step: type === 'int' ? '1' : type === 'num' ? '0.01' : null, autocomplete: 'off', spellcheck: 'false' });
        inputs[key] = { input, label, type, min, max };
        grid.append(field(label, input, hint));
      }
      form.append(el('section', { class: 'card' }, el('h3', { text: g.title }), grid));
    }
    const errBox = el('div', { class: 'gate', role: 'alert', hidden: true });
    const status = el('span', { class: 'muted', role: 'status' });
    form.append(errBox, el('div', { class: 'row' }, el('button', { type: 'submit', class: 'btn btn-primary btn-big', text: 'Save settings' }), status));

    async function save() {
      const errors = [], patch = { auto_approve: auto.input.checked };
      let first = null;
      for (const [key, d] of Object.entries(inputs)) {
        if (key === 'auto_approve') continue;
        const raw = d.input.value.trim();
        d.input.removeAttribute('aria-invalid');
        let err = null, val = raw;
        if (d.type === 'int' || d.type === 'num') {
          const n = Number(raw);
          if (raw === '' || !Number.isFinite(n)) err = 'must be a number';
          else if (d.type === 'int' && !Number.isInteger(n)) err = 'must be a whole number';
          else if (d.min != null && n < d.min) err = `must be at least ${d.min}`;
          else if (d.max != null && n > d.max) err = `must be at most ${d.max}`;
          val = n;
        } else if (d.type === 'https') { if (!/^https:\/\/[\w.-]+(\/[\w./-]*)?$/.test(raw.replace(/\/$/, ''))) err = 'must be an https URL'; }
        else if (d.type === 'url') { if (raw && !safeUrl(raw)) err = 'must be empty or a full http(s) URL'; }
        else if (d.type === 'tz') { if (!raw || !validTz(raw)) err = 'is not a valid timezone'; }
        else if (key === 'brand' && !raw) err = 'is required';
        if (err) { errors.push(`${d.label} ${err}.`); d.input.setAttribute('aria-invalid', 'true'); first = first || d.input; } else patch[key] = val;
      }
      if (!errors.length && patch.max_price_feature < patch.min_price) { errors.push('Max price must not be lower than min price.'); first = inputs.max_price_feature.input; }
      errBox.hidden = !errors.length;
      errBox.replaceChildren(...(errors.length ? [el('strong', { text: 'Please fix:' }), el('ul', null, errors.map((e) => el('li', { text: e })))] : []));
      if (errors.length) { first.focus(); return; }
      status.textContent = '';
      const ok = await attempt(() => api('/api/settings', { method: 'POST', body: patch }), 'Settings saved');
      if (ok) { state.dirty.delete('settings'); status.textContent = 'Saved'; await refreshTop(); render(); }
    }
    return el('div', { class: 'stack' }, head('Settings'), form);
  }

  // ───────────────────────── Logs ─────────────────────────
  async function viewLogs() {
    const f = state.logs;
    const logs = await api('/api/logs?limit=300');
    const rows = f.level ? logs.filter((l) => (l.level === 'warning' ? 'warn' : l.level) === f.level) : logs;
    const sel = select([['', 'All levels'], ['info', 'Info'], ['warn', 'Warnings'], ['error', 'Errors']], f.level,
      { 'aria-label': 'Filter by level', 'data-focus': 'logs-level', on: { change: (e) => change('logs-level', () => { f.level = e.target.value; })() } });
    return el('div', { class: 'stack' }, head('Logs', sel),
      rows.length ? el('div', { class: 'log' }, rows.map((l) => {
        const lv = l.level === 'warning' ? 'warn' : l.level;
        return el('div', null, el('time', { datetime: l.ts, text: fmtDT(l.ts, dtfSec) }), badge(lv, `s-${lv}`), el('span', { text: l.msg }));
      })) : empty('No log entries', 'Events appear here as the autopilot works.'));
  }

  const VIEWS = { overview: viewOverview, feed: viewFeed, items: viewItems, picks: viewPicks, trends: viewTrends, posts: viewPosts, channels: viewChannels, settings: viewSettings, logs: viewLogs };

  // A file dropped outside the upload zone must not make the browser navigate away.
  ['dragover', 'drop'].forEach((ev) => window.addEventListener(ev, (e) => { if (!e.target.closest || !e.target.closest('.dropzone')) e.preventDefault(); }));

  (async () => { await refreshTop(); render(); })();
})();
