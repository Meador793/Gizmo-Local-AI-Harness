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
  const d = document.createElement('div');
  d.className = 'msg ' + who;
  d.dataset.who = who === 'you' ? 'You' : 'Gizmo';
  d.textContent = text;
  $('chat').append(d);
  $('chat').scrollTop = $('chat').scrollHeight;
  return d;
}
// Answers can have headings, bullets, bold, code and tables; each section gets its own color, so parts stay apart.
// Built piece by piece as plain elements, never as HTML from the model.
const el = (tag, cls, ...kids) => { const e = document.createElement(tag); if (cls) e.className = cls; e.append(...kids); return e; };
const web = url => { const a = el('a', '', url); a.href = url; a.target = '_blank'; a.rel = 'noopener noreferrer'; return a; };  // noreferrer: Gizmo's key is in this window's address
const inline = text => text.split(/(\*\*[^*\n]+\*\*|`[^`\n]+`|(?<![*\w])\*[^*\s][^*\n]*\*(?![*\w])|https?:\/\/[^\s<>"'`*|]*[^\s<>"'`*|.,;:!?)\]])/)
  .map(t => /^\*\*.+\*\*$/.test(t) ? el('strong', '', t.slice(2, -2)) : /^https?:\/\/./.test(t) ? web(t) : /^\*[^*]+\*$/.test(t) ? el('em', '', t.slice(1, -1))
  : /^`.+`$/.test(t) ? el('code', '', t.slice(1, -1)) : t);
const MEANS = {green: /^(done|yes|ok|good|low|paid|complete[d]?|active|pass(ed)?|easy|open|approved|on track)$/i,
  orange: /^(medium|med|pending|in progress|maybe|waiting|due soon|warning|partial|at risk)$/i,
  red: /^(no|high|urgent|overdue|late|fail(ed)?|bad|blocked|critical|hard|closed|rejected|unpaid|not started)$/i};
function table(rows) {  // a column that repeats a few short words is a category: the same word gets the same color
  const [head, ...body] = rows, t = el('table'), tb = el('tbody');
  const plain = body.map(r => head.map((_, i) => (r[i] || '').trim()));
  const tags = head.map((_, i) => {
    const all = plain.map(r => r[i]).filter(Boolean), kinds = [...new Set(all.map(x => x.toLowerCase()))];
    if (i === 0 || all.length < 3 || kinds.length > 8 || kinds.length === all.length || all.some(x => x.length > 24 || /^[-+$€£]?[\d.,]+%?$/.test(x))) return null;
    const left = ['blue', 'purple', 'teal', 'pink', 'gray', 'orange', 'green', 'red'], map = {};
    for (const k of kinds) { const c = Object.keys(MEANS).find(c => MEANS[c].test(k)); if (c) map[k] = c; }
    for (const k of kinds) map[k] ||= left.find(c => !Object.values(map).includes(c)) || 'gray';
    return map;
  });
  t.append(el('thead', '', el('tr', '', ...head.map(h => el('th', '', ...inline(h.trim()))))), tb);
  for (const r of plain.slice(0, 500)) tb.append(el('tr', '', ...r.map((x, i) => {
    const td = el('td', /^[-+$€£]?[\d.,]+%?$/.test(x) ? 'num' : '');
    if (tags[i] && x) { const tag = el('span', 'tag', x); tag.style.background = COLORS[tags[i][x.toLowerCase()]][0]; td.append(tag); }
    else td.append(...inline(x));
    return td;
  })));
  return el('div', 'tablebox', t);
}
function rich(into, text) {
  const lines = text.split('\n'), out = [];
  let section = -1, plain = [];
  const hue = () => COLORS[HUES[Math.max(section, 0) % 7]][3];
  const flush = () => { const t = plain.join('\n').replace(/^\n+|\n+$/g, ''); plain = []; if (t) out.push(el('div', '', ...inline(t))); };
  const cells = l => l.trim().replace(/^\||\|$/g, '').split('|');
  for (let i = 0; i < lines.length; i++) {
    const l = lines[i], fence = l.match(/^\s*```(\w*)/), head = l.match(/^#{1,6}\s+(.+?)\s*#*$/), item = l.match(/^(\s*)([-*•]|\d+[.)])\s+(.+)$/);
    if (fence) {
      flush();
      const code = [];
      while (++i < lines.length && !/^\s*```/.test(lines[i])) code.push(lines[i]);
      const pre = el('pre', '', code.join('\n')), start = code.join('\n').trim().toLowerCase();
      // drawn under the answer, so its code is tucked away
      const drawn = fence[1].toLowerCase() === 'mermaid' || /^(<svg|<!doctype html|<html)/.test(start);
      out.push(drawn ? el('details', '', el('summary', '', 'Code'), pre) : pre);
    } else if (head) {
      flush(); section++;
      const h = el('h3', '', ...inline(head[1])); h.style.color = hue(); out.push(h);
    } else if (item) {
      flush();
      const mark = el('span', 'mark', /\d/.test(item[2]) ? item[2] : '•'), li = el('div', 'item', mark, el('span', '', ...inline(item[3])));
      mark.style.color = hue(); li.style.marginLeft = Math.min(item[1].length, 8) * 8 + 'px';
      out.push(li);
    } else if (l.includes('|') && /^[\s|:-]*-[\s|:-]*$/.test(lines[i + 1] || '') && lines[i + 1].includes('|')) {
      flush();
      const rows = [cells(l)];
      for (i += 2; i < lines.length && lines[i].includes('|'); i++) rows.push(cells(lines[i]));
      i--; out.push(table(rows));
    } else plain.push(l);
  }
  flush();
  into.replaceChildren(...out);
}
function csvRows(text) {
  const rows = [[]];
  let cell = '', quoted = false;
  const sep = (text.split('\n')[0].match(/;/g) || []).length > (text.split('\n')[0].match(/,/g) || []).length ? ';' : ',';
  const end = () => { rows[rows.length - 1].push(cell); cell = ''; };
  for (let i = 0; i < text.length; i++) {
    const c = text[i];
    if (quoted) { if (c !== '"') cell += c; else if (text[i + 1] === '"') { cell += c; i++; } else quoted = false; }
    else if (c === '"') quoted = true;
    else if (c === sep) end();
    else if (c === '\n') { end(); rows.push([]); }
    else if (c !== '\r') cell += c;
  }
  end();
  return rows.filter(r => r.some(x => x.trim()));
}
const cards = {};
const DOING = {web_search: 'Searching the web…', read_webpage: 'Reading a web page…', get_news: 'Checking the news…', get_weather: 'Checking the weather…',
  get_stocks: 'Checking stock prices…', get_games: 'Checking the games…', search_knowledge: 'Looking in your files…', read_file: 'Reading a file…',
  write_file: 'Writing a file…', edit_file: 'Editing a file…', run_command: 'Running a command…', make_file: 'Making a file…', edit_word: 'Changing the Word file…', edit_excel: 'Changing the Excel file…', make_dashboard: 'Making a dashboard…'};
const tools = {};
function toolCard(ev) {  // tools work quietly: the status line says what's going on, and a box appears only to ask for permission
  const t = tools[ev.id] = {...tools[ev.id], ...ev};
  let c = cards[ev.id];
  if (ev.state === 'run') {
    log(`Tool: ${t.name} ${JSON.stringify(t.args || {}).slice(0, 300)}\n`);
    if (live && live.dataset.pending === undefined) live = null;  // the words after a tool start a new message
    say(DOING[t.name] || 'Working on it…');
    return;
  }
  if (ev.state !== 'ask') {
    c?.remove(); delete cards[ev.id]; delete tools[ev.id];
    if (ev.state === 'failed') log(`Tool: ${t.name} failed: ${ev.text}\n`);
    busyNow();
    return;
  }
  if (!c) {
    if (live?.dataset.pending !== undefined) live.remove();  // "…" waiting for words that come after the tool
    live = null;
    EMPTY.hidden = true;
    c = cards[ev.id] = document.createElement('div');
    c.className = 'tool'; c.dataset.name = t.name;
    const title = document.createElement('b'), args = document.createElement('pre'), status = document.createElement('div');
    status.className = 'state';
    title.textContent = t.name.replace('__', ' → ');
    args.textContent = Object.entries(t.args || {}).map(([k, v]) => `${k}: ${typeof v === 'string' ? v : JSON.stringify(v)}`).join('\n');
    c.append(title, args, status);
    $('chat').append(c);
  }
  const status = c.querySelector('.state');
  c.querySelector('.row')?.remove();
  status.textContent = 'Gizmo wants to do this. Allow it?';
  const row = document.createElement('div'); row.className = 'row';
  for (const [label, choice] of [['Allow once', 'once'], ['Always allow', 'always'], ["Don't allow", 'deny']]) {
    const b = document.createElement('button');
    if (choice === 'deny') b.className = 'quiet';
    b.textContent = label;
    b.onclick = () => api('answer', {id: ev.id, choice, tool: c.dataset.name}).catch(() => say("Gizmo isn't running."));
    row.append(b);
  }
  c.append(row);
  if (document.activeElement !== $('msg')) row.firstChild.focus();  // never take the keys from someone typing: Enter would allow it
  say('Gizmo is waiting for your answer.');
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
  f.setAttribute('sandbox', 'allow-scripts allow-forms');  // forms work inside the page; form-action 'none' stops them sending
  f.referrerPolicy = 'no-referrer';
  const url = URL.createObjectURL(new Blob([SEAL + html], {type: 'text/html;charset=utf-8'}));
  f.onload = () => URL.revokeObjectURL(url);
  f.src = url;
  return f;
}
let artist, waiting = {}, drawings = 0;  // Mermaid, the diagram library, in a sealed frame of its own; loaded once, when needed
// on screen: light lines and see-through boxes, so the background photo shows; copied or saved: dark on white, for documents
// name: [see-through fill for white words, pale fill for dark words, strong line, light words on a photo]
const COLORS = {
  blue: ['#1d4ed8dd', '#dbeafe', '#1d4ed8', '#bfdbfe'], green: ['#15803ddd', '#dcfce7', '#15803d', '#bbf7d0'],
  orange: ['#b45309dd', '#ffedd5', '#c2410c', '#fed7aa'], purple: ['#7e22cedd', '#f3e8ff', '#7e22ce', '#e9d5ff'],
  red: ['#b91c1cdd', '#fee2e2', '#b91c1c', '#fecaca'], teal: ['#0f766edd', '#ccfbf1', '#0f766e', '#99f6e4'],
  pink: ['#be185ddd', '#fce7f3', '#be185d', '#fbcfe8'], gray: ['#475569dd', '#e2e8f0', '#475569', '#e2e8f0'],
};
const HUES = Object.keys(COLORS);
function look(glass) {
  const fill = HUES.map(h => COLORS[h][glass ? 0 : 1]), line = glass ? '#ffffff' : '#334155', ink = glass ? '#ffffff' : '#0f172a';
  const v = {darkMode: glass, background: glass ? 'transparent' : '#ffffff', primaryColor: fill[0], secondaryColor: fill[1],
    tertiaryColor: glass ? '#33415566' : '#f8fafc', primaryTextColor: ink, secondaryTextColor: ink, tertiaryTextColor: ink, textColor: ink,
    titleColor: ink, primaryBorderColor: line, secondaryBorderColor: line, tertiaryBorderColor: line, lineColor: line,
    edgeLabelBackground: glass ? '#1f2937dd' : '#ffffff', pieTitleTextColor: ink, pieSectionTextColor: ink, pieLegendTextColor: ink,
    pieStrokeColor: line, pieOuterStrokeColor: line, pieOpacity: 1,
    noteBkgColor: fill[2], noteTextColor: ink, noteBorderColor: line,
    // bars and lines need the strong colors: a pale bar on white paper can't be seen
    xyChart: {backgroundColor: 'transparent', titleColor: ink, xAxisLabelColor: ink, yAxisLabelColor: ink, xAxisTitleColor: ink,
      yAxisTitleColor: ink, xAxisLineColor: line, yAxisLineColor: line, xAxisTickColor: line, yAxisTickColor: line,
      plotColorPalette: glass ? '#3b82f6, #fdba74, #4ade80, #d8b4fe, #f87171, #5eead4' : '#1d4ed8, #f97316, #16a34a, #9333ea, #dc2626, #0d9488'}};
  for (let i = 0; i < 12; i++) { v['cScale' + i] = v['pie' + (i + 1)] = fill[i % fill.length]; v['cScaleLabel' + i] = ink; }
  return {theme: 'base', themeVariables: v, gantt: {useWidth: 720}};
}
function colored(code, glass) {  // the named colors a diagram uses, and colors for one that has none
  const ink = glass ? '#fff' : '#0f172a';
  // a color the model picked itself, without saying what color the words are: choose one that can be read on it
  code = code.replace(/^(\s*(?:style|classDef)\s.*?\bfill:\s*(#?\w+)(?!.*[ ,]color:).*?);?\s*$/gm, (all, rest, fill) => {
    const c = document.createElement('canvas').getContext('2d');
    c.fillStyle = fill; c.fillRect(0, 0, 1, 1);
    const [r, g, b] = c.getImageData(0, 0, 1, 1).data;
    return `${rest},color:${r * .299 + g * .587 + b * .114 > 140 ? '#000' : '#fff'}`;
  });
  if (!/^\s*(flowchart|graph|stateDiagram|classDiagram)/m.test(code)) return code;
  if (/^\s*(flowchart|graph)/m.test(code) && !/:::|^\s*(class|classDef|style)\s/m.test(code)) {
    const ids = shape => [...new Set([...code.matchAll(shape)].map(m => m[1]))].join(',');
    const ask = ids(/\b(\w+)\{+[^{}]/g), ends = ids(/\b(\w+)(?:\(\[|\(\(+)/g);
    if (ask) code += `\nclass ${ask} orange`;    // decisions
    if (ends) code += `\nclass ${ends} green`;   // starts and ends
  }
  for (const h of HUES)
    if (new RegExp(`(:::|\\bclass\\s.*\\s)${h}\\b`).test(code) && !new RegExp(`classDef\\s+${h}\\b`).test(code))
      code += `\nclassDef ${h} fill:${COLORS[h][glass ? 0 : 1]},stroke:${glass ? '#fff' : COLORS[h][2]},color:${ink}`;
  return code;
}
function drawDiagram(code, glass) {
  artist ||= (async () => {
    const lib = await (await fetch('mermaid.min.js')).text();
    const f = sealed(`<body><script>${lib}</script><script>
      mermaid.initialize({startOnLoad: false, securityLevel: 'strict'});
      onmessage = async ({data: {id, code, config}}) => {
        try { parent.postMessage({id, svg: (await mermaid.render('d' + id, code, {config})).svg}, '*'); }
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
    f.contentWindow.postMessage({id, code: colored(code, glass), config: look(glass)}, '*');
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
const loaded = blob => new Promise((ok, no) => {
  const i = new Image();
  i.onload = () => ok(i); i.onerror = () => no(new Error("This picture can't be shown."));
  i.src = URL.createObjectURL(blob);
});
async function toPng(img) {
  const c = document.createElement('canvas'), vector = img.dataset.vector !== undefined, k = Math.min(vector ? 3 : 1, 6000 / Math.max(img.naturalWidth, img.naturalHeight));
  c.width = img.naturalWidth * k; c.height = img.naturalHeight * k;
  const g = c.getContext('2d');
  if (vector) { g.fillStyle = '#fff'; g.fillRect(0, 0, c.width, c.height); }
  g.drawImage(img, 0, 0, c.width, c.height);
  return new Promise(ok => c.toBlob(ok, 'image/png'));
}
function saveAs(blob, name) {
  const a = document.createElement('a');
  a.href = URL.createObjectURL(blob); a.download = name;
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 60000);
}
let sheet;  // the dashboard's drawing part, fetched once
async function dashboard(path, card, view, button, down) {  // kept up to date for as long as its card is on the page
  const ask = async since => {
    const r = await fetch(`/api/dashboard?path=${encodeURIComponent(path)}&since=${encodeURIComponent(since)}`, {headers: {'X-Gizmo': KEY}});
    const data = await r.json();
    if (!r.ok) throw new Error(data.error);
    return data;
  };
  sheet ||= await (await fetch('dashboard.html')).text();
  let now = await ask('');
  now.at = Date.now();
  const page = sealed(sheet), hand = () => page.contentWindow.postMessage(now, '*');
  page.title = now.title; page.className = 'clear';
  page.addEventListener('load', hand);
  card.querySelector('b').textContent = now.title; card.classList.add('wide');
  view.append(page); down();
  const alive = async () => {
    if (!card.isConnected) return;  // the conversation was cleared
    if (!document.hidden) try {
      const next = await ask(now.stamp);
      if (!next.same) { now = {...next, at: Date.now()}; hand(); }
      card.classList.remove('stale');
    } catch { card.classList.add('stale'); }
    setTimeout(alive, now.every * 1000);
  };
  setTimeout(alive, now.every * 1000);
  button('Copy data', () => navigator.clipboard.writeText([now.columns, ...now.rows].map(r => r.join('\t')).join('\n'))
    .then(() => say('Copied the data. Paste it into a spreadsheet.'), () => say("Couldn't copy that. Use Save instead.")));
  button('Full screen', () => page.requestFullscreen());
  button('Save', () => saveAs(new Blob(['<!doctype html><script>window.DATA=' + JSON.stringify(now).replace(/</g, '\\u003c') + '</' + 'script>' + sheet],
    {type: 'text/html'}), path.split('/').pop().replace(/\.dash$/, '.html')));  // one page that opens anywhere, as of now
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
    if (kind === 'dash') { await dashboard(path, card, view, button, down); return; }
    const r = await fetch('/api/file?path=' + encodeURIComponent(path), {headers: {'X-Gizmo': KEY}});
    if (!r.ok) throw new Error((await r.json()).error);
    const blob = await r.blob();
    const show = i => { i.alt = name; view.append(i); down(); return i; };
    const text = () => blob.text();
    // the clipboard takes a promise, so the picture can still be on its way when the click happens
    const copy = make => button('Copy', () => navigator.clipboard.write([new ClipboardItem(make())])
      .then(() => say(`Copied ${name}. Paste it anywhere.`), () => say("Couldn't copy that. Use Save instead.")));
    const copyPicture = img => copy(() => ({'image/png': Promise.resolve(img()).then(toPng)}));
    const copyText = () => copy(() => ({'text/plain': text().then(t => new Blob([t], {type: 'text/plain'}))}));
    if (kind === 'mmd') {
      const code = await text();
      try {
        show(await loaded(sized(await drawDiagram(code, true)))).className = 'glass';
        let paper;
        const onPaper = () => paper ||= drawDiagram(code, false).then(svg => loaded(sized(svg))).then(i => { i.dataset.vector = ''; return i; });
        copyPicture(onPaper);
        button('Save', async () => saveAs(await toPng(await onPaper()), name.replace(/\.mmd$/, '.png')));
      } catch (e) {  // small models get the diagram language wrong now and then
        problem("This diagram has a mistake in it, so it couldn't be drawn.");
        const pre = document.createElement('pre'); pre.textContent = code; view.append(pre);
        copyText();
        button('Ask Gizmo to fix it', () => {
          $('msg').value = `Fix the diagram ${path} and show it again with make_file. The error was: ${e.message}`;
          $('say').requestSubmit();
        });
        down();
      }
      return;
    }
    if (kind === 'svg' || TYPES[kind]) {
      const img = show(await loaded(kind === 'svg' ? sized(await text()) : new Blob([blob], {type: TYPES[kind]})));
      if (kind === 'svg') { img.dataset.vector = ''; card.classList.add('drawn'); }
      copyPicture(() => img);
    }
    else if (kind === 'html' || kind === 'htm') {
      const page = sealed(await text());
      page.title = name;
      copyText();
      button('Full screen', () => page.requestFullscreen());
      view.append(page); down();
    } else if (kind === 'csv' || kind === 'md') {
      const box = el('div', 'doc'), all = await text();
      if (kind === 'md') rich(box, all); else box.append(table(csvRows(all)));
      view.append(box); down();
      copyText();
    } else if (kind === 'docx' || kind === 'xlsx' || kind === 'xlsm') {
      button('Save', () => saveAs(blob, name));  // first, so a file that can't be shown can still be saved
      const got = await fetch('/api/file?text=1&path=' + encodeURIComponent(path), {headers: {'X-Gizmo': KEY}});
      if (!got.ok) throw new Error((await got.json()).error);
      const box = el('div', 'doc'), all = await got.text();
      if (kind === 'docx') rich(box, all);
      else for (const part of all.split(/^(?=## Sheet: )/m)) {
        const cut = part.indexOf('\n'), rows = cut < 0 ? [] : csvRows(part.slice(cut + 1));
        box.append(el('h3', '', part.slice(10, cut < 0 ? undefined : cut)), ...(rows.length ? [table(rows.slice(0, 301))] : []));
        if (rows.length > 301) box.append(el('p', '', `${rows.length - 301} more rows are in the file.`));
      }
      view.append(box); down();
      if (/(^|,|")=/m.test(all) && kind !== 'docx') problem('Formulas show their results when you open the file in Excel.');
      return;
    } else if (/^(txt|json|ics|srt|py|js|css|ts|xml|yml|yaml|log|ps1|sh|bat|java|c|cpp|cs|go|rs|sql)$/.test(kind)) {
      const all = await text(), pre = document.createElement('pre');
      pre.textContent = all.length > 20000 ? all.slice(0, 20000) + '\n… Save the file to see the rest.' : all;
      view.append(pre); down();
      copyText();
    } else problem(`${bytes < 1e6 ? Math.ceil(bytes / 1e3) + ' KB' : size(bytes)}. Save it to open it.`);
    button('Save', () => saveAs(blob, name));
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
    $('chat').replaceChildren(EMPTY); EMPTY.hidden = false; running = true; live = null; sent.length = 0; answering = false;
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
  if (text.startsWith('@@brain')) {  // Ollama went away: Gizmo waits for it and then goes on with the same question
    const why = text.slice(8);
    if (why) {
      log('Waiting for Ollama: ' + why + '\n');
      say('Waiting for my brain (Ollama)…');
      if (live?.dataset.pending !== undefined) live.textContent = 'My brain (Ollama) is updating or restarting. This can take a few minutes. Your questions are safe, and I’ll answer them when it’s back.';
    } else {
      if (live?.dataset.pending !== undefined) live.textContent = '…';
      answering ? busyNow() : say('Getting ready… you can type now.');
    }
    return;
  }
  if (text.startsWith('@@mcp ')) { mcpStatus(JSON.parse(text.slice(6))); return; }
  if (text.startsWith('@@tok ')) {  // a streamed piece of the reply
    live = live || bubble('bot', '');
    delete live.dataset.pending;
    const more = JSON.parse(text.slice(6));
    live.raw = (live.raw || '') + more;
    if (!live.drawing) {  // at most once per screen refresh, however fast the words come
      const b = live;
      b.drawing = requestAnimationFrame(() => { b.drawing = 0; rich(b, b.raw); $('chat').scrollTop = $('chat').scrollHeight; });
    }
  } else if (text === '@@end') {
    if (live?.dataset.pending !== undefined) live.remove();  // a command or a problem: nothing more is coming
    live = null; answering = sent.length > 0; answering ? busyNow() : ready();
  }
  else if (text.startsWith('Loading: ')) say('Loading ' + text.slice(9));
  else if (text.startsWith('Reading ')) say(text);  // a picture being read: it can take a moment
  else if (text.startsWith('You: ')) {  // show at once that Gizmo heard, before its first word
    const b = bubble('you', text.slice(5)), mine = sent.findIndex(m => m.text === text.slice(5));
    if (mine >= 0) { const [m] = sent.splice(mine, 1); m.waiting?.remove(); if (m.files.length) filesIn(b, m.files); }
    if (live?.dataset.pending !== undefined) live.remove();
    live = bubble('bot', '…'); live.dataset.pending = '';
    answering = true; busyNow();
  } else if (text.startsWith('Robot: ')) {
    if (live?.dataset.pending !== undefined) { live.textContent = text.slice(7); delete live.dataset.pending; live = null; }
    else bubble('bot', text.slice(7));
    if (text.startsWith('Robot: Ready.')) ready();
    if (/^Robot: (Conversation saved|Saved conversations deleted)/.test(text)) refresh();
  } else if (text.trim()) {
    log(text + '\n');
    if (live?.dataset.pending !== undefined && /^(Traceback|\[WinError|\w*(Error|Exception)\b)/.test(text)) {  // a problem, not silence
      live.textContent = 'Something went wrong: ' + text; delete live.dataset.pending; live = null;
    }
  }
}
function busyNow() { say('Gizmo is answering…' + (sent.length ? ` ${sent.length} more waiting.` : '')); }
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
    $('msg').value = '';  // cleared first, so the next question can be typed at once
    attached = []; chips();
    if (answering) {  // Gizmo is busy: show that this one is in line
      mine.waiting = bubble('you', text);
      mine.waiting.classList.add('waiting');
      mine.waiting.dataset.who = 'You (waiting)';
      busyNow();
    }
    await api('say', {text, files});
    refresh();
  }
  catch {
    if (sent.includes(mine)) sent.splice(sent.indexOf(mine), 1);
    mine.waiting?.remove();
    if (!$('msg').value) $('msg').value = text;
    attached = [...new Set([...files, ...attached])]; chips();
    say('Gizmo is still starting. Try again in a moment.'); }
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
  $('tavily').value = s.tavily_key || '';
  if (document.activeElement !== $('mcp')) $('mcp').value = st.mcp || '';
  if (document.activeElement !== $('lessons')) $('lessons').value = st.lessons || '';
  $('forget').hidden = !(s.always_allow || []).length;
  $('forget').title = (s.always_allow || []).join(', ');
  $('speed').value = s.speech_speed || 1;
  $('think').checked = !!s.think;
  $('agent').checked = !!s.agent;
  $('references').checked = s.references !== false;
  $('speak').checked = !!s.speak;
  $('listen').checked = s.listen !== false;
  $('nollama').hidden = st.models !== null;
  $('pick').hidden = $('history').hidden = $('kcard').hidden = $('tcard').hidden = $('lcard').hidden = false;
  lists(st);
  if (model && model !== s.model) saveSettings();  // the saved model isn't installed: use one that is
}
const SETTINGS = ['mic', 'out', 'model', 'speed', 'think', 'agent', 'references', 'speak', 'listen', 'city', 'workspace', 'apify', 'firecrawl', 'tavily'];
async function saveSettings() {
  await api('settings', {input: $('mic').value || null, output: $('out').value || null, model: $('model').value,
    speech_speed: +$('speed').value, think: $('think').checked, agent: $('agent').checked, references: $('references').checked, speak: $('speak').checked, listen: $('listen').checked,
    city: $('city').value.trim(), workspace: $('workspace').value.trim(), apify_token: $('apify').value.trim(),
    firecrawl_key: $('firecrawl').value.trim(), tavily_key: $('tavily').value.trim()});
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
    if (thumbs[n]) {
      const i = new Image(), find = el('button', 'find', 'Find online');
      i.src = thumbs[n]; i.alt = n; i.title = n;
      find.type = 'button'; find.title = 'Copies this picture and opens Google Images, where you paste it to find where it comes from';
      find.onclick = () => {  // nothing is sent until the person pastes it there
        navigator.clipboard.write([new ClipboardItem({'image/png': toPng(i)})])
          .then(() => { say('Picture copied. In Google Images, click the camera and press Ctrl+V (Cmd+V on a Mac).'); open('https://images.google.com/', '_blank', 'noopener,noreferrer'); },
            () => say("Couldn't copy that picture."));
      };
      box.append(el('span', 'shot', i, find));
    }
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
const KINDS = /\.(txt|md|[ct]sv|json|pdf|png|jpe?g|webp|gif|bmp|tiff?|svg|doc|doc[xm]|odt|rtf|pages|xls[xm]?|ods|numbers|ppt[xm]?|odp|key)$/i;
const addKnowledge = (files, attach) => work('those files', async () => {
  let ok = files.filter(f => KINDS.test(f.rel) && f.file.size < 200e6);
  if (!ok.length) { say('Gizmo reads text, PDF, Word, Excel, PowerPoint, Pages, Numbers, Keynote and picture files.'); return; }
  if (attach && ok.length > MAX_FILES) { ok = ok.slice(0, MAX_FILES); say(`Adding the first ${MAX_FILES}: that's the most for one message.`); }
  const names = [];
  for (const [i, f] of ok.entries()) {
    say(`Adding ${i + 1} of ${ok.length}…`);
    names.push((await upload('knowledge', f.rel.split('/').pop(), f.file)).name);
  }
  ok.forEach((f, i) => { if (/^image\/(?!tiff)/.test(f.file.type)) thumbs[names[i]] = URL.createObjectURL(f.file); });
  if (attach) setAttached([...attached, ...names]); else refresh();
  say(attach ? `Added ${names.length} file${names.length > 1 ? 's' : ''} to your next message.`
    : `Added ${names.length} item${names.length > 1 ? 's' : ''}. Gizmo reads documents when it restarts.`);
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
// ---------- offline Wikipedia ----------
{
  const gb = n => n >= 1e9 ? `${(n / 1e9).toFixed(1)} GB` : `${Math.ceil(n / 1e6)} MB`;
  let timer, last, sure;
  function wiki(w) {
    last = w;
    const busy = !!w.stage;
    if (w.part) $('wwhich').value = w.part;  // carry on with the same copy
    $('wcard').hidden = false;
    $('wget').hidden = busy || !!w.file;
    $('wgo').hidden = !!w.file; $('wgo').textContent = busy ? 'Pause' : w.part ? 'Continue download' : 'Download';
    $('wgo').disabled = !w.reader && !busy;
    $('wdel').hidden = busy || !(w.file || w.part);
    if (document.activeElement !== $('wfolder')) $('wfolder').value = w.folder;
    $('wabout').textContent = w.file ? `Ready: ${w.file} (${gb(w.bytes)}${w.date ? ', from ' + w.date : ''}). Any AI model can use it. Gizmo looks here when the internet is off or a search finds nothing, or when you say "Wikipedia" in your question.`
      : 'Download Wikipedia once, and Gizmo can answer from it without the internet, with any AI model.';
    $('wbar').hidden = w.stage !== 'downloading' || !w.size;
    $('wbar').value = w.size ? w.got / w.size : 0;
    $('wsay').textContent = !w.reader ? 'This needs one more part: run the Gizmo installer again, then come back here.'
      : w.stage === 'checking' ? 'Checking that the file arrived whole. This can take a few minutes…'
      : busy ? (w.size ? `${gb(w.got)} of ${gb(w.size)} (${Math.floor(100 * w.got / w.size)}%). Keep Gizmo open; you can go on chatting.` : 'Asking Kiwix for the newest copy…')
      : w.error || (w.file ? '' : `${gb(w.free)} free there. Copies come from Kiwix, a nonprofit. If you close Gizmo, the download carries on from where it was.`);
    clearTimeout(timer);
    if (busy) timer = setTimeout(look, 1000);
  }
  const look = () => api('wiki').then(wiki).catch(() => {});
  const ask = (body) => api('wiki', body).then(wiki).catch(e => { $('wsay').textContent = e.message; });
  $('wgo').onclick = () => last && last.stage ? ask({do: 'stop'}) : ask({do: 'download', which: $('wwhich').value, folder: $('wfolder').value.trim()});
  $('wdel').onclick = () => {
    if (!$('wdel').classList.contains('sure')) {  // the first click only asks
      $('wdel').classList.add('sure'); $('wdel').textContent = 'Click to delete for good';
      sure = setTimeout(() => { $('wdel').classList.remove('sure'); $('wdel').textContent = 'Delete'; }, 4000);
      return;
    }
    clearTimeout(sure); $('wdel').classList.remove('sure'); $('wdel').textContent = 'Delete';
    ask({do: 'delete'});
  };
  look();
}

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
