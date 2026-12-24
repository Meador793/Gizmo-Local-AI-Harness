{
const $ = id => document.getElementById(id);
const KEY = new URLSearchParams(location.search).get('t') || '';  // the server's key, given in this window's address
const EMPTY = $('empty');
let live = null, attached = [], busy = false, running = false;
let answering = false, settle;
const say = t => {  // a notice clears back to Ready a few seconds after Gizmo goes idle
  $('status').textContent = t;
  clearTimeout(settle);
  const later = () => { if (!running) return; if (answering || busy) settle = setTimeout(later, 1000); else ready(); };
  if (!/^Ready\./.test(t)) settle = setTimeout(later, 6000);
};
const log = t => { const l = $('log'); l.textContent = (l.textContent + t).slice(-30000); l.scrollTop = l.scrollHeight; };
const ready = () => say($('listen').checked ? 'Ready. Type, or say "Hey Gizmo…"' : 'Ready. Type a message.');

async function api(path, body, raw) {
  const r = await fetch('/api/' + path, {method: body === undefined ? 'GET' : 'POST', headers: {'X-Gizmo': KEY},
    body: body === undefined ? undefined : raw ? body : JSON.stringify(body)});
  const kind = r.headers.get('Content-Type') || '';
  const data = kind.includes('json') ? await r.json() : await r.text();
  if (!r.ok) throw new Error(data.error || `Gizmo said no (${r.status}).`);
  return data;
}

// ---------- the conversation ----------
function bubble(who, text) {
  EMPTY.hidden = true;
  const d = document.createElement('p');
  d.className = 'msg ' + who;
  d.dataset.who = who === 'you' ? 'You' : 'Gizmo';
  d.textContent = text;
  $('chat').append(d);
  $('chat').scrollTop = $('chat').scrollHeight;
  return d;
}
const cards = {};
function toolCard(ev) {  // a tool Gizmo is using, under the message that asked for it
  let c = cards[ev.id];
  if (!c) {
    if (live?.dataset.pending !== undefined) live.remove();  // "…" waiting for words that come after the tool
    live = null;  // the words after a tool go below it
    EMPTY.hidden = true;
    c = cards[ev.id] = document.createElement('div');
    c.className = 'tool'; c.dataset.name = ev.name;
    const title = document.createElement('b'), args = document.createElement('pre'), status = document.createElement('div');
    status.className = 'state';
    title.textContent = '🔨 ' + ev.name.replace('__', ' → ');
    args.textContent = Object.entries(ev.args || {}).map(([k, v]) => `${k}: ${typeof v === 'string' ? v : JSON.stringify(v)}`).join('\n');
    c.append(title, args, status);
    $('chat').append(c);
  }
  const status = c.querySelector('.state');
  c.querySelector('.row')?.remove();
  const words = {run: 'Working…', ask: 'Gizmo wants to do this. Allow it?', done: 'Done.', denied: 'Not allowed.', failed: 'It failed.'};
  status.textContent = words[ev.state] + (ev.text ? '\n' + ev.text : '');
  status.style.whiteSpace = 'pre-wrap';
  if (ev.state === 'ask') {
    const row = document.createElement('div'); row.className = 'row';
    for (const [label, choice] of [['Allow once', 'once'], ['Always allow', 'always'], ["Don't allow", 'deny']]) {
      const b = document.createElement('button');
      if (choice === 'deny') b.className = 'quiet';
      b.textContent = label;
      b.onclick = () => api('answer', {id: ev.id, choice, tool: c.dataset.name}).catch(() => say("Gizmo isn't running."));
      row.append(b);
    }
    c.append(row);
    row.firstChild.focus();
    say('Gizmo is waiting for your answer.');
  }
  $('chat').scrollTop = $('chat').scrollHeight;
}
// ---------- files Gizmo gives back, shown under its answer ----------
const TYPES = {png: 'image/png', jpg: 'image/jpeg', jpeg: 'image/jpeg', webp: 'image/webp', gif: 'image/gif', svg: 'image/svg+xml'};
// Pages here were written by an AI model, maybe from something it read online. They run in a sealed frame: no internet,
// no reading this window, no key, so a page can't approve Gizmo's tools or send anything out.
const SEAL = `<!doctype html><meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'unsafe-inline'; `
  + `style-src 'unsafe-inline'; img-src data: blob:; media-src data: blob:; font-src data:; form-action 'none'">`;
function sealed(html) {
  const f = document.createElement('iframe');
  f.setAttribute('sandbox', 'allow-scripts');
  f.referrerPolicy = 'no-referrer';
  const url = URL.createObjectURL(new Blob([SEAL + html], {type: 'text/html;charset=utf-8'}));
  f.onload = () => URL.revokeObjectURL(url);
  f.src = url;
  return f;
}
let artist, waiting = {}, drawings = 0;  // Mermaid, the diagram library, in a sealed frame of its own; loaded once, when needed
function drawDiagram(code) {
  artist ||= (async () => {
    const lib = await (await fetch('mermaid.min.js')).text();
    const f = sealed(`<body><script>${lib}</script><script>
      mermaid.initialize({startOnLoad: false, securityLevel: 'strict', theme: 'neutral'});
      onmessage = async ({data: {id, code}}) => {
        try { parent.postMessage({id, svg: (await mermaid.render('d' + id, code)).svg}, '*'); }
        catch (e) { parent.postMessage({id, error: String(e.message || e).slice(0, 500)}, '*'); }
      };
      parent.postMessage({id: 0}, '*');</script>`);
    f.className = 'artist'; f.setAttribute('aria-hidden', 'true'); f.tabIndex = -1;
    const up = new Promise((ok, no) => { waiting[0] = {ok, no}; setTimeout(() => no(new Error('The diagram tool did not start.')), 20000); });
    addEventListener('message', e => {
      if (e.source !== f.contentWindow || !waiting[e.data?.id]) return;
      const {ok, no} = waiting[e.data.id];
      delete waiting[e.data.id];
      e.data.error ? no(new Error(e.data.error)) : ok(e.data.svg);
    });
    document.body.append(f);
    await up;
    return f;
  })();
  return artist.then(f => new Promise((ok, no) => {
    const id = ++drawings;
    waiting[id] = {ok, no};
    f.contentWindow.postMessage({id, code}, '*');
  }));
}
function sized(svg) {  // an SVG with no size of its own shows tiny or stretched: take it from its viewBox
  const root = new DOMParser().parseFromString(svg, 'image/svg+xml').documentElement;
  if (root.nodeName !== 'svg') throw new Error("This drawing isn't valid SVG.");
  const [, , w, h] = (root.getAttribute('viewBox') || '').split(/[\s,]+/).map(Number);
  if (w && h && !(parseFloat(root.getAttribute('width')) && !/%/.test(root.getAttribute('width')))) {
    root.setAttribute('width', w); root.setAttribute('height', h);
  }
  return new Blob([new XMLSerializer().serializeToString(root)], {type: TYPES.svg});
}
async function toPng(img) {
  const c = document.createElement('canvas'), k = Math.min(3, 6000 / Math.max(img.naturalWidth, img.naturalHeight));
  c.width = img.naturalWidth * k; c.height = img.naturalHeight * k;
  const g = c.getContext('2d');
  g.fillStyle = '#fff'; g.fillRect(0, 0, c.width, c.height); g.drawImage(img, 0, 0, c.width, c.height);
  return new Promise(ok => c.toBlob(ok, 'image/png'));
}
function saveAs(blob, name) {
  const a = document.createElement('a');
  a.href = URL.createObjectURL(blob); a.download = name;
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 60000);
}
async function fileCard({path, size: bytes}) {
  const name = path.split('/').pop(), kind = name.split('.').pop().toLowerCase();
  const card = document.createElement('figure'), head = document.createElement('figcaption'), view = document.createElement('div');
  const title = document.createElement('b'), chat = $('chat');
  const button = (text, act) => { const b = document.createElement('button'); b.className = 'quiet'; b.textContent = text; b.onclick = act; head.append(b); };
  const down = () => { chat.scrollTop = chat.scrollHeight; };
  EMPTY.hidden = true;
  card.className = 'given'; view.className = 'view'; title.textContent = name; head.append(title); card.append(head, view);
  chat.append(card); down();
  const problem = text => { const p = document.createElement('p'); p.textContent = text; view.append(p); down(); };
  try {
    const r = await fetch('/api/file?path=' + encodeURIComponent(path), {headers: {'X-Gizmo': KEY}});
    if (!r.ok) throw new Error((await r.json()).error);
    const blob = await r.blob();
    const picture = b => new Promise((ok, no) => {
      const i = new Image();
      i.onload = () => { view.append(i); down(); ok(i); };
      i.onerror = () => no(new Error("This picture can't be shown."));
      i.alt = name; i.src = URL.createObjectURL(b);
    });
    const text = () => blob.text();
    button('Save', () => saveAs(blob, name));
    if (kind === 'mmd') {
      const code = await text();
      try {
        const img = await picture(sized(await drawDiagram(code)));
        head.lastChild.textContent = 'Save picture';
        head.lastChild.onclick = async () => saveAs(await toPng(img), name.replace(/\.mmd$/, '.png'));
      } catch (e) {  // small models get the diagram language wrong now and then
        problem("This diagram has a mistake in it, so it couldn't be drawn.");
        const pre = document.createElement('pre'); pre.textContent = code; view.append(pre);
        button('Ask Gizmo to fix it', () => {
          $('msg').value = `Fix the diagram ${path} and show it again with make_file. The error was: ${e.message}`;
          $('say').requestSubmit();
        });
        down();
      }
    } else if (kind === 'svg') await picture(sized(await text()));
    else if (TYPES[kind]) await picture(new Blob([blob], {type: TYPES[kind]}));
    else if (kind === 'html' || kind === 'htm') {
      const page = sealed(await text());
      page.title = name;
      button('Full screen', () => page.requestFullscreen());
      view.append(page); down();
    } else if (/^(md|txt|csv|json|ics|srt|py|js|css|ts|xml|yml|yaml|log|ps1|sh|bat|java|c|cpp|cs|go|rs|sql)$/.test(kind)) {
      const all = await text(), pre = document.createElement('pre');
      pre.textContent = all.length > 20000 ? all.slice(0, 20000) + '\n… Save the file to see the rest.' : all;
      view.append(pre); down();
    } else problem(`${bytes < 1e6 ? Math.ceil(bytes / 1e3) + ' KB' : size(bytes)}. Save it to open it.`);
  } catch (e) { problem(e.message); }
}
function mcpStatus(list) {
  $('mcplist').replaceChildren(...list.map(s => {
    const li = document.createElement('li');
    li.textContent = `${s.ok ? '✓' : '✗'} ${s.name}: ${s.text}`;
    return li;
  }));
}
function note(text) { EMPTY.hidden = true; const d = document.createElement('p'); d.className = 'note'; d.textContent = text; $('chat').append(d); }
function line(text) {  // one line Gizmo printed
  if (text === '@@replay') { $('chat').replaceChildren(EMPTY); EMPTY.hidden = false; live = null; return; }
  if (text === '@@starting') {  // a new conversation: the last one was saved
    $('chat').replaceChildren(EMPTY); EMPTY.hidden = false; running = true; live = null;
    say('Getting ready… you can type now.'); refresh().catch(() => {}); return;
  }
  if (text.startsWith('@@exit')) {
    running = false; live = null;
    say('Gizmo stopped. Open Details and errors in Settings, then press Restart.');
    $('log').parentElement.open = true;
    note('Gizmo stopped. The reason is in Settings, under Details and errors.');
    return;
  }
  if (text.startsWith('@@tool ')) { toolCard(JSON.parse(text.slice(7))); return; }
  if (text.startsWith('@@file ')) { live = null; fileCard(JSON.parse(text.slice(7))); return; }
  if (text.startsWith('@@mcp ')) { mcpStatus(JSON.parse(text.slice(6))); return; }
  if (text.startsWith('@@tok ')) {  // a streamed piece of the reply
    live = live || bubble('bot', '');
    if (live.dataset.pending !== undefined) { live.textContent = ''; delete live.dataset.pending; }
    live.textContent += JSON.parse(text.slice(6));
    $('chat').scrollTop = $('chat').scrollHeight;
  } else if (text === '@@end') {
    if (live?.dataset.pending !== undefined) live.remove();  // a command or a problem: nothing more is coming
    live = null; answering = false; ready();
  }
  else if (text.startsWith('Loading: ')) say('Loading ' + text.slice(9));
  else if (text.startsWith('Reading ')) say(text);  // a picture being read: it can take a moment
  else if (text.startsWith('You: ')) {  // show at once that Gizmo heard, before its first word
    const b = bubble('you', text.slice(5)), mine = sent.findIndex(m => m.text === text.slice(5));
    if (mine >= 0) { const [m] = sent.splice(mine, 1); if (m.files.length) filesIn(b, m.files); }
    if (live?.dataset.pending !== undefined) live.remove();
    live = bubble('bot', '…'); live.dataset.pending = '';
    answering = true; say('Gizmo is answering…');
  } else if (text.startsWith('Robot: ')) {
    if (live?.dataset.pending !== undefined) { live.textContent = text.slice(7); delete live.dataset.pending; live = null; }
    else bubble('bot', text.slice(7));
    if (text.startsWith('Robot: Ready.')) ready();
    if (/^Robot: (Conversation saved|Saved conversations deleted)/.test(text)) refresh();
  } else if (text.trim()) {
    log(text + '\n');
    if (live?.dataset.pending !== undefined && /error|Traceback|failed/i.test(text)) {  // a problem, not silence
      live.textContent = 'Something went wrong: ' + text; delete live.dataset.pending; live = null;
    }
  }
}
function listen() {
  const events = new EventSource('/api/events?t=' + encodeURIComponent(KEY));
  events.onmessage = e => line(e.data);
  events.onerror = () => say('Lost touch with Gizmo. Trying again…');  // EventSource reconnects by itself
}
$('say').onsubmit = async e => {
  e.preventDefault();
  const files = [...attached], text = $('msg').value.trim() || (files.length ? 'Take a look at this.' : '');
  if (!text) return;
  const mine = {text, files};
  sent.push(mine);  // before sending: Gizmo's echo of the message can arrive before the reply to this request
  try {
    await api('say', {text, files});
    $('msg').value = '';
    attached = []; chips(); refresh();
  }
  catch { sent.splice(sent.indexOf(mine), 1); say('Gizmo is still starting. Try again in a moment.'); }
};

// ---------- settings ----------
function fill(id, names, chosen, first) {
  const sel = $(id);
  sel.replaceChildren(...(first ? [new Option(first, '')] : []), ...names.map(n => new Option(n, n)));
  sel.value = names.includes(chosen) ? chosen : (first ? '' : names[0] || '');
}
async function refresh(again) {
  const st = await api('state' + (again ? '?refresh=1' : ''));
  const s = st.settings;
  fill('mic', st.devices.input, s.input, 'Computer default');
  fill('out', st.devices.output, s.output, 'Computer default');
  const names = st.models || [];
  let model = s.model;
  if (!names.includes(model)) model = names.find(n => /qwen.*:4b/.test(n)) || names.find(n => n.startsWith('qwen')) || names[0];
  fill('model', names, model);
  for (const o of $('model').options)  // 🔨 uses tools, 👁 sees pictures
    o.textContent = o.value + ((st.tools_models || []).includes(o.value) ? '  🔨' : '') + ((st.vision_models || []).includes(o.value) ? '  👁' : '');
  $('city').value = s.city || '';
  $('workspace').value = s.workspace || '';
  $('apify').value = s.apify_token || '';
  $('firecrawl').value = s.firecrawl_key || '';
  if (document.activeElement !== $('mcp')) $('mcp').value = st.mcp || '';
  if (document.activeElement !== $('lessons')) $('lessons').value = st.lessons || '';
  $('forget').hidden = !(s.always_allow || []).length;
  $('forget').title = (s.always_allow || []).join(', ');
  $('speed').value = s.speech_speed || 1;
  $('think').checked = !!s.think;
  $('agent').checked = !!s.agent;
  $('speak').checked = !!s.speak;
  $('listen').checked = s.listen !== false;
  $('nollama').hidden = st.models !== null;
  $('pick').hidden = $('history').hidden = $('kcard').hidden = $('tcard').hidden = $('lcard').hidden = false;
  lists(st);
  if (model && model !== s.model) saveSettings();  // the saved model isn't installed: use one that is
}
const SETTINGS = ['mic', 'out', 'model', 'speed', 'think', 'agent', 'speak', 'listen', 'city', 'workspace', 'apify', 'firecrawl'];
async function saveSettings() {
  await api('settings', {input: $('mic').value || null, output: $('out').value || null, model: $('model').value,
    speech_speed: +$('speed').value, think: $('think').checked, agent: $('agent').checked, speak: $('speak').checked, listen: $('listen').checked,
    city: $('city').value.trim(), workspace: $('workspace').value.trim(), apify_token: $('apify').value.trim(),
    firecrawl_key: $('firecrawl').value.trim()});
  say('Using your new settings…');
}
{
  let soon;  // restart with new settings a moment after the last change
  for (const id of SETTINGS) $(id).addEventListener('change', () => { clearTimeout(soon); soon = setTimeout(() => saveSettings().catch(e => say(e.message)), 700); });
}
$('go').onclick = () => api('restart', {}).then(() => say('Restarting…'));
$('refresh').onclick = () => refresh(true);
$('quit').onclick = async () => { await api('quit', {}).catch(() => {}); say('Gizmo has quit. You can close this window.'); };

// ---------- conversations, skills and knowledge ----------
function when(name) {
  const m = name.match(/^(\d{4})-(\d\d)-(\d\d)_(\d\d)-(\d\d)/);
  return m ? new Date(+m[1], m[2] - 1, +m[3], +m[4], +m[5]).toLocaleString([], {dateStyle: 'medium', timeStyle: 'short'}) : name;
}
function row(list, label, buttons, sub, open) {
  const li = document.createElement('li'), s = document.createElement(open ? 'button' : 'span');
  s.textContent = label;
  if (sub) { const m = document.createElement('small'); m.textContent = sub; s.append(m); }
  if (open) { s.className = 'open'; s.onclick = open; }
  li.append(s, ...buttons.map(([text, fn, aria, pressed]) => {
    const b = document.createElement('button');
    b.className = 'quiet'; b.textContent = text; b.setAttribute('aria-label', aria); b.onclick = fn;
    if (pressed !== undefined) b.setAttribute('aria-pressed', pressed);
    return b;
  }));
  $(list).append(li);
}
function none(list, text) { const li = document.createElement('li'); li.className = 'none'; li.textContent = text; $(list).append(li); }
async function remove(kind, name, what) {
  try { await api('delete', {kind, name}); say(`Moved ${what} to the ${navigator.platform.startsWith('Mac') ? 'Trash' : 'Recycle Bin'}.`); }
  catch (e) { say(`Couldn't delete ${what}.`); log(e.message + '\n'); }
  refresh();
}
function lists(st) {
  for (const id of ['pinlist', 'savedlist', 'skilllist', 'klist']) $(id).replaceChildren();
  for (const {name: n, first} of st.saved) {
    const pin = st.pinned.includes(n), title = first || 'Conversation';
    row(pin ? 'pinlist' : 'savedlist', title, [
      [pin ? 'Unpin' : 'Pin', () => setPin(n, !pin), `${pin ? 'Unpin' : 'Pin'} "${title}" from ${when(n)}`, pin],
      ['Delete', () => remove('saved', n, 'that conversation'), `Delete "${title}" from ${when(n)}`]], when(n), () => view(n));
  }
  if (!st.pinned.length) none('pinlist', 'Pin a conversation to keep it here.');
  if (st.saved.length === st.pinned.length) none('savedlist', 'No other saved conversations.');
  for (const n of st.skills) row('skilllist', n, [['Delete', () => remove('skills', n, `the ${n} skill`), `Delete skill ${n}`]]);
  if (!st.skills.length) none('skilllist', 'No skills yet.');
  for (const n of st.knowledge) {
    const on = attached.includes(n);
    row('klist', n, [[on ? 'Attached' : 'Attach', () => setAttached(on ? attached.filter(a => a !== n) : [...attached, n]),
      on ? `Don't send ${n}` : `Send ${n} with your next message`, on],
    ['Delete', () => remove('knowledge', n, n), `Delete ${n}`]]);
  }
  if (!st.knowledge.length) none('klist', 'No files or pictures yet.');
  chips();
}
async function setPin(name, pinned) {
  try { await api('pin', {name, pinned}); say(pinned ? 'Pinned.' : 'Unpinned.'); }
  catch (e) { say("Couldn't change that pin."); log(e.message + '\n'); }
  refresh();
}
const MAX_FILES = 15;  // files and pictures sent with one message
const sent = [], thumbs = {};  // messages on their way, and pictures of files added in this window
function setAttached(names) {  // waiting above the box, to go out with the next message
  names = [...new Set(names)];
  if (names.length > MAX_FILES) say(`Up to ${MAX_FILES} files go with one message; the first ${MAX_FILES} will be sent.`);
  attached = names.slice(0, MAX_FILES);
  chips(); refresh();
}
function filesIn(bubbleEl, names) {  // the files a message was sent with, shown in its bubble
  const box = document.createElement('div');
  box.className = 'files';
  for (const n of names) {
    if (thumbs[n]) { const i = new Image(); i.src = thumbs[n]; i.alt = n; i.title = n; box.append(i); }
    else { const c = document.createElement('span'); c.className = 'chip'; c.textContent = n; box.append(c); }
  }
  bubbleEl.append(box);
}
function chips() {
  $('ctx').replaceChildren(...attached.map(n => {
    const c = document.createElement('span'), x = document.createElement('button');
    c.className = 'chip'; c.append(n);
    x.type = 'button'; x.textContent = '×'; x.setAttribute('aria-label', `Don't send ${n}`);
    x.onclick = () => setAttached(attached.filter(a => a !== n));
    c.append(x); return c;
  }));
}
async function view(n) {
  let text;
  try { text = await api('saved/' + encodeURIComponent(n)); } catch { say("Couldn't open that conversation."); return; }
  $('chat').replaceChildren();
  note(`Saved conversation from ${when(n)}`);
  let who = null, said = '';
  const flush = () => { if (who) bubble(who, said); };
  for (const l of text.split(/\r?\n/)) {
    const m = l.match(/^(You|Robot): (.*)$/);
    if (m) { flush(); who = m[1] === 'You' ? 'you' : 'bot'; said = m[2]; } else if (who) said += '\n' + l;
  }
  flush();
  say(`Showing the conversation from ${when(n)}. Type to carry on with Gizmo.`);
}
$('savec').onclick = () => api('save', {}).then(() => { say('Conversation saved.'); refresh(); }, e => say(e.message));
$('fresh').onclick = () => api('fresh', {}).then(() => say('Conversation saved. Starting a new one…'), e => say(e.message));

// ---------- files dropped in ----------
async function gather(entry, path = '') {
  if (entry.isFile) return [{file: await new Promise((ok, no) => entry.file(ok, no)), rel: path + entry.name}];
  const reader = entry.createReader();
  let all = [], batch;
  do { batch = await new Promise((ok, no) => reader.readEntries(ok, no)); all = all.concat(batch); } while (batch.length);
  return (await Promise.all(all.map(e => gather(e, path + entry.name + '/')))).flat();
}
const slug = s => s.toLowerCase().replace(/\.[^.]+$/, '').replace(/[^a-z0-9._-]+/g, '-').replace(/^[-.]+|[-.]+$/g, '').slice(0, 60) || 'my-model';
const upload = (kind, path, file) => api(`upload?kind=${kind}&path=${encodeURIComponent(path)}`, file, true);
// the same upload, reporting how many bytes have gone so far (fetch can't, XMLHttpRequest can)
const sendFile = (kind, path, file, progress) => new Promise((ok, no) => {
  const x = new XMLHttpRequest();
  x.open('POST', `/api/upload?kind=${kind}&path=${encodeURIComponent(path)}`);
  x.setRequestHeader('X-Gizmo', KEY);
  x.upload.onprogress = e => progress(e.loaded);
  x.onload = () => x.status < 300 ? ok() : no(new Error(`Gizmo said no (${x.status}).`));
  x.onerror = () => no(new Error('The copy stopped. Try again.'));
  x.send(file);
});
const size = n => n < 1e9 ? `${Math.round(n / 1e6)} MB` : `${(n / 1e9).toFixed(n < 1e10 ? 2 : 1)} GB`;
function bar(part, of, text) {  // part/of: a percentage bar; part null: Ollama is working, no percentage to show
  const box = $('modelprog');
  box.hidden = of === undefined;
  if (box.hidden) return;
  const pct = part === null ? null : Math.floor(part / of * 100);
  box.querySelector('progress').value = pct ?? '';
  if (pct === null) box.querySelector('progress').removeAttribute('value');
  box.querySelector('span').textContent = pct === null ? text : `${pct}% · ${size(part)} of ${size(of)}`;
}
async function work(what, fn) {  // one import at a time
  if (busy) { say('Wait for the last item to finish.'); return; }
  busy = true;
  try { await fn(); } catch (e) { say(e.message || `Couldn't add ${what}.`); log((e.message || e) + '\n'); }
  finally { busy = false; }
}
const KINDS = /\.(txt|md|csv|json|pdf|png|jpe?g|webp)$/i;
const addKnowledge = (files, attach) => work('those files', async () => {
  let ok = files.filter(f => KINDS.test(f.rel) && f.file.size < 200e6);
  if (!ok.length) { say('Gizmo reads text, Markdown, CSV, JSON, PDF, PNG, JPG and WebP files.'); return; }
  if (attach && ok.length > MAX_FILES) { ok = ok.slice(0, MAX_FILES); say(`Adding the first ${MAX_FILES}: that's the most for one message.`); }
  const names = [];
  for (const [i, f] of ok.entries()) {
    say(`Adding ${i + 1} of ${ok.length}…`);
    names.push((await upload('knowledge', f.rel.split('/').pop(), f.file)).name);
  }
  ok.forEach((f, i) => { if (/^image\//.test(f.file.type)) thumbs[names[i]] = URL.createObjectURL(f.file); });
  if (attach) setAttached([...attached, ...names]); else refresh();
  say(attach ? `Added ${names.length} file${names.length > 1 ? 's' : ''} to your next message.`
    : `Added ${names.length} item${names.length > 1 ? 's' : ''}. Gizmo reads pictures and PDFs when it restarts.`);
});
const addSkills = files => work('that skill', async () => {
  const roots = files.filter(f => /(^|\/)SKILL\.md$/i.test(f.rel)).map(f => f.rel.slice(0, -'SKILL.md'.length));
  if (!roots.length) { say('No SKILL.md found. A skill is a folder with a SKILL.md file inside.'); return; }
  for (const root of roots) {
    const md = files.find(f => f.rel.toLowerCase() === (root + 'skill.md').toLowerCase());
    const named = (await md.file.text()).match(/^name:\s*["']?([^"'\r\n]+)/m)?.[1];
    // a skill's own name first: a folder downloaded from GitHub is often called name-main
    const name = slug(named || root.split('/').filter(Boolean).pop() || 'skill');
    for (const f of files.filter(f => f.rel.startsWith(root) && f.file.size < 20e6
                                 && !f.rel.slice(root.length).split('/').some(x => x.startsWith('.') || x === '__pycache__')))
      await upload('skills', `${name}/${f === md ? 'SKILL.md' : f.rel.slice(root.length)}`, f.file);
  }
  refresh();
  say(`Added ${roots.length} skill${roots.length > 1 ? 's' : ''}. Gizmo can use ${roots.length > 1 ? 'them' : 'it'} after it restarts.`);
});
// A .gguf file's header says what it is: a vision add-on (mmproj, "projector", "clip") or a language model.
async function ggufKind(file) {
  try {
    const v = new DataView(await file.slice(0, 1 << 20).arrayBuffer()), text = new TextDecoder();
    if (text.decode(new Uint8Array(v.buffer, 0, 4)) !== 'GGUF') return '';
    let at = 24, found = {};
    const num = () => { const n = Number(v.getBigUint64(at, true)); at += 8; return n; };
    const str = () => { const n = num(), s = text.decode(new Uint8Array(v.buffer, at, n)); at += n; return s; };
    const SIZE = {0: 1, 1: 1, 2: 2, 3: 2, 4: 4, 5: 4, 6: 4, 7: 1, 10: 8, 11: 8, 12: 8};
    const skip = type => { if (type === 8) str(); else if (type === 9) { const t = v.getUint32(at, true); at += 4; const n = num(); for (let i = 0; i < n; i++) skip(t); } else at += SIZE[type]; };
    for (let i = 0, kv = Number(v.getBigUint64(16, true)); i < kv; i++) {
      const key = str(), type = v.getUint32(at, true); at += 4;
      if (type === 8 && (key === 'general.type' || key === 'general.architecture')) found[key] = str(); else skip(type);
      if (found['general.type'] && found['general.architecture']) break;
    }
    return ['projector', 'mmproj'].includes(found['general.type']) || found['general.architecture'] === 'clip' ? 'eyes' : 'model';
  } catch { return ''; }  // header past the first 1 MB, or not a GGUF: go by the name below
}
window.ggufKind = ggufKind;  // for the screen test
const addModels = files => work('that model', async () => {
  const SPLIT = /^(.*)-(\d{5})-of-(\d{5})\.gguf$/i;  // a model split into pieces: name-00001-of-00003.gguf
  const ggufs = files.filter(f => /\.gguf$/i.test(f.rel));
  const singles = ggufs.filter(f => !SPLIT.test(f.rel));
  const kinds = await Promise.all(singles.map(f => ggufKind(f.file)));
  const isEyes = (f, i) => kinds[i] === 'eyes' || (!kinds[i] && /mmproj|projector/i.test(f.rel));
  const eyes = singles.filter(isEyes);
  // each model is one file, or all the pieces of a split one; pieces keep their numbers so Ollama joins them in order
  const units = singles.filter((f, i) => !isEyes(f, i)).map(f => ({rel: f.rel, size: f.file.size, parts: [[f.file, 'model.gguf']]}));
  const groups = {};
  for (const f of ggufs.filter(f => SPLIT.test(f.rel))) (groups[f.rel.match(SPLIT)[1] + '|' + f.rel.match(SPLIT)[3]] ||= []).push(f);
  for (const pieces of Object.values(groups)) {
    const [, base, , total] = pieces[0].rel.match(SPLIT);
    if (new Set(pieces.map(f => f.rel.match(SPLIT)[2])).size !== +total) {
      say(`${base.split('/').pop()} is split into ${+total} pieces, but only ${pieces.length} are here. Add them all.`);
      continue;
    }
    pieces.sort((x, y) => x.rel.localeCompare(y.rel));
    units.push({rel: pieces[0].rel, size: pieces.reduce((n, f) => n + f.file.size, 0),
                parts: pieces.map(f => [f.file, `model-${f.rel.match(SPLIT)[2]}-of-${total}.gguf`])});
  }
  const dir = rel => rel.slice(0, rel.lastIndexOf('/') + 1);
  // one model per folder: a download often holds several sizes, and copying them all would take many GB
  const quant = u => /q4_k_m/i.test(u.rel) ? 0 : /q4/i.test(u.rel) ? 1 : 2;
  const picks = [...new Set(units.map(u => dir(u.rel)))].map(d => units.filter(u => dir(u.rel) === d)
    .sort((x, y) => quant(x) - quant(y) || x.size - y.size)[0]);
  const eyesFor = m => eyes.filter(e => dir(e.rel) === dir(m.rel)).sort((x, y) => x.file.size - y.file.size)[0]
    || (eyes.length && picks.length === 1 ? eyes.sort((x, y) => x.file.size - y.file.size)[0] : null);
  for (const d of new Set(units.map(u => dir(u.rel)))) {
    const n = units.filter(u => dir(u.rel) === d).length, p = picks.find(u => dir(u.rel) === d);
    if (n > 1) say(`That folder has ${n} versions of the model; adding ${p.rel.split('/').pop().replace(SPLIT, '$1')}. Drop a single version to pick another.`);
  }
  const name = u => slug(u.rel.split('/').pop().replace(SPLIT, '$1'));
  // a safetensors folder: its weights and settings files, not the pictures and docs that come with downloads
  const weights = files.filter(f => f.rel.includes('/') && !/\.(png|jpe?g|gif|webp|svg|md|pdf|gguf)$/i.test(f.rel) && !/(^|\/)\./.test(f.rel));
  const jobs = picks.length ? picks.map(u => { const e = eyesFor(u);
      return [name(u), e ? [...u.parts, [e.file, 'mmproj.gguf']] : u.parts, 'gguf', !!e]; })
    : files.some(f => /\.safetensors$/i.test(f.rel)) && files.every(f => f.rel.includes('/'))
      ? [[slug(files[0].rel.split('/')[0]), weights.map(f => [f.file, f.rel.slice(f.rel.indexOf('/') + 1)]), 'FROM .', false]] : [];
  if (!jobs.length) { if (!Object.keys(groups).length) say('No model found. Drop a .gguf file, or a folder holding .gguf or .safetensors files.'); return; }
  for (const [name, parts, from, sees] of jobs) {
    say(`Copying ${name}… big models take a few minutes.`);
    const total = parts.reduce((n, [file]) => n + file.size, 0) || 1;
    let done = 0;
    try {
      bar(0, total);
      for (const [file, rel] of parts) {
        await sendFile('models', `${name}/${rel}`, file, sent => bar(Math.min(done + sent, total), total));
        done += file.size;
      }
      bar(total, total);
      say(`Adding ${name} to Ollama…`);
      bar(null, total, 'Adding to Ollama… this can take a minute');
      await api('import-model', {name, from});
    } finally { bar(); }
    await refresh();
    $('model').value = name;
    await saveSettings();
    say(`Added ${name}${sees ? ', with its vision file, so it can see pictures' : ''}. It's now the brain.`);
  }
});
function dropZone(zone, input, handle) {
  zone.addEventListener('dragover', () => zone.classList.add('over'));
  zone.addEventListener('dragleave', e => { if (!zone.contains(e.relatedTarget)) zone.classList.remove('over'); });
  zone.addEventListener('drop', async e => {
    zone.classList.remove('over');
    const entries = [...e.dataTransfer.items].map(i => i.webkitGetAsEntry?.()).filter(Boolean);
    handle((await Promise.all(entries.map(x => gather(x)))).flat());
  });
  if (input) $(input).onchange = () => { handle([...$(input).files].map(file => ({file, rel: file.name}))); $(input).value = ''; };
}
addEventListener('dragover', e => e.preventDefault());
addEventListener('drop', e => e.preventDefault());
dropZone($('modeldrop'), 'pickfile', addModels);
$('pickfolder').onchange = () => {  // a whole model folder, chosen with the button instead of dragged in
  addModels([...$('pickfolder').files].map(file => ({file, rel: file.webkitRelativePath || file.name})));
  $('pickfolder').value = '';
};
dropZone($('kdrop'), 'kfile', files => addKnowledge(files, false));
dropZone($('skilldrop'), 'skillfile', addSkills);
dropZone($('talk'), 'clipfile', files => addKnowledge(files, true));
// ---------- background pictures: add by dropping or choosing them, delete with a second click ----------
let backgrounds = [];
function bgList(names) {
  backgrounds = names;
  $('bglist').replaceChildren(...names.map(n => {
    const li = document.createElement('li'), img = new Image(), row = document.createElement('div');
    const use = document.createElement('button'), del = document.createElement('button');
    img.src = `bg/${n}.jpg`; img.loading = 'lazy'; img.alt = '';
    row.className = 'row';
    use.className = 'quiet'; use.textContent = window.gizmoScenes.label(n);
    use.title = 'Use this background'; use.onclick = () => window.gizmoScenes.use(n);
    del.className = 'quiet'; del.textContent = 'Delete'; del.setAttribute('aria-label', `Delete ${window.gizmoScenes.label(n)}`);
    let timer;
    del.onclick = async () => {
      if (!del.classList.contains('sure')) {  // the first click only asks
        del.classList.add('sure'); del.textContent = 'Click to delete';
        timer = setTimeout(() => { del.classList.remove('sure'); del.textContent = 'Delete'; }, 4000);
        return;
      }
      clearTimeout(timer);
      try {
        const {names: left} = await api('delete-background', {name: n});
        bgList(left); window.gizmoScenes(left);
        say(`Moved ${window.gizmoScenes.label(n)} to the ${navigator.platform.startsWith('Mac') ? 'Trash' : 'Recycle Bin'}.`);
      } catch (e) { say(e.message); del.classList.remove('sure'); del.textContent = 'Delete'; }
    };
    row.append(use, del);
    li.append(img, row);
    return li;
  }));
}
const photoName = (file, taken) => {
  const base = file.name.toLowerCase().replace(/\.[^.]+$/, '').replace(/[^a-z0-9]+/g, '-').replace(/^-+|-+$/g, '').slice(0, 40) || 'picture';
  let name = base;
  for (let i = 2; taken.includes(name); i++) name = `${base}-${i}`;
  return name;
};
const addBackgrounds = files => work('those pictures', async () => {
  const pics = files.filter(f => /\.(jpe?g|png|webp)$/i.test(f.rel));
  if (!pics.length) { say('Backgrounds can be JPG, PNG or WebP pictures.'); return; }
  const added = [], tall = [];
  for (const [i, f] of pics.entries()) {
    say(`Adding picture ${i + 1} of ${pics.length}…`);
    let image;
    try { image = await createImageBitmap(f.file); } catch { say(`Couldn't open ${f.rel.split('/').pop()}.`); continue; }
    // saved as a JPEG up to 3840 pixels wide (4K): sharp on big screens without slowing the window down
    const scale = Math.min(1, 3840 / image.width), canvas = document.createElement('canvas');
    canvas.width = Math.round(image.width * scale); canvas.height = Math.round(image.height * scale);
    canvas.getContext('2d').drawImage(image, 0, 0, canvas.width, canvas.height);
    if (image.width / image.height < 1.3) tall.push(f.rel.split('/').pop());
    const jpeg = await new Promise(ok => canvas.toBlob(ok, 'image/jpeg', 0.9));
    const name = photoName({name: f.rel.split('/').pop()}, [...backgrounds, ...added]);
    await upload('bg', `${name}.jpg`, jpeg);
    added.push(name);
  }
  if (!added.length) return;
  const {names} = await (await fetch('bg/list.json', {cache: 'no-store'})).json();
  bgList(names); window.gizmoScenes(names); window.gizmoScenes.use(added[added.length - 1]);
  say(`Added ${added.length} background${added.length > 1 ? 's' : ''}.` + (tall.length
    ? ` ${tall.join(', ')} ${tall.length > 1 ? 'are' : 'is'} not wide, so ${tall.length > 1 ? 'they fill' : 'it fills'} the conversation box instead of the window.` : ''));
});
dropZone($('bgdrop'), 'bgfile', addBackgrounds);
fetch('bg/list.json', {cache: 'no-store'}).then(r => r.json()).then(({names}) => bgList(names)).catch(() => {});
// Ctrl+V a screenshot (or a copied picture file) anywhere outside a settings box: it's attached to the conversation
document.addEventListener('paste', e => {
  if (e.target.closest?.('textarea, #side input')) return;
  const pics = [...(e.clipboardData?.files || [])].filter(f => /^image\/(png|jpeg|webp)$/.test(f.type));
  if (!pics.length) return;
  e.preventDefault();
  const stamp = new Date().toISOString().slice(0, 19).replace(/[-:]/g, '').replace('T', '-');
  addKnowledge(pics.map((f, i) => {
    const ext = f.type.split('/')[1].replace('jpeg', 'jpg');
    const name = /^image\.(png|jpe?g|webp)$/i.test(f.name) || !f.name ? `screenshot-${stamp}${i ? '-' + i : ''}.${ext}` : f.name;
    return {file: f, rel: name};
  }), true);
});
$('clip').onclick = () => $('clipfile').click();

// ---------- start ----------
$('msg').disabled = $('send').disabled = $('go').disabled = false;
$('msg').placeholder = 'Type to Gizmo';
listen();
refresh().catch(e => { say("Couldn't reach Gizmo. Close this window and open Gizmo again."); log(e.message + '\n'); });

$('mcpsave').onclick = async () => {
  try { await api('mcp', {text: $('mcp').value.trim()}); $('mcplist').replaceChildren(); say('Connecting to your MCP servers…'); }
  catch (e) { say(e.message); }
};
$('forget').onclick = async () => { await api('forget-tools', {}); say('Gizmo will ask before every tool again.'); refresh(); };
$('ltidy').onclick = async () => {
  try { const r = await api('consolidate', {}); say(r.note); refresh(); } catch (e) { say(e.message); }
};
$('lsave').onclick = async () => {
  try { await api('lessons', {text: $('lessons').value}); say('Lessons saved. Gizmo follows them from the next message.'); }
  catch (e) { say(e.message); }
};
}
