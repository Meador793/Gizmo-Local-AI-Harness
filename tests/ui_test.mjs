// Clicks through Gizmo's window in a real browser. Started by run_tests.py, which sets up the app copy and stand-ins.
import { chromium } from 'playwright';
import fs from 'fs';
const A = process.env.GIZMO_TEST_APP, LOG = process.env.GIZMO_TEST_LOG;
const {port, token} = JSON.parse(fs.readFileSync(A + '/.server.json'));
const b = await chromium.launch(); const p = await b.newPage({viewport: {width: 1336, height: 860}});
const errors = []; p.on('pageerror', e => errors.push(e.message)); p.on('console', m => m.type() === 'error' && errors.push(m.text()));
await p.addInitScript(() => { localStorage.setItem('gizmo-side', 'open'); localStorage.setItem('gizmo-hist', 'open'); });
await p.goto(`http://127.0.0.1:${port}/?t=${token}`);
await p.waitForSelector('#model option[value="qwen3.5:4b"]', {state: 'attached'});
if (await p.inputValue('#model') !== 'qwen3.5:4b') throw Error('quick model by default');
try { await p.waitForFunction(() => document.querySelector('#status').textContent.startsWith('Ready'), null, {timeout: 30000}); } catch (e) { console.log('STATUS WAS:', await p.textContent('#status'), '| LOG:', (await p.textContent('#log')).slice(-600)); throw e; }
if (await p.inputValue('#scene') !== 'milky-way') throw Error('default background: ' + await p.inputValue('#scene'));
// typing and a streamed reply
await p.fill('#msg', 'hello'); await p.press('#msg', 'Enter');
await p.waitForSelector('.msg.you:has-text("hello")');
await p.waitForSelector('.msg.bot:has-text("Hi there!")');
const midway = await p.textContent('.msg.bot:last-of-type');
await p.waitForSelector(".msg.bot:has-text(\"I'm Gizmo.\")");
console.log('streamed:', JSON.stringify(midway), '->', await p.textContent('.msg.bot:last-of-type'));
// files: add, attach, chip
await p.setInputFiles('#kfile', {name: 'wifi notes.txt', mimeType: 'text/plain', buffer: Buffer.from('guest wifi BlueFalcon77')});
await p.waitForSelector('#klist li:has-text("wifi notes.txt")');
await p.click('#klist button[aria-label="Send wifi notes.txt with your next message"]');
await p.waitForSelector('#ctx .chip:has-text("wifi notes.txt")');
// the file goes with that one message, shows in its bubble, and leaves the box
await p.waitForFunction(() => !document.querySelector('#msg').disabled);
await p.fill('#msg', 'check my notes'); await p.press('#msg', 'Enter');
await p.waitForSelector('.msg.you:has-text("check my notes") .files .chip:has-text("wifi notes.txt")');
if (await p.$('#ctx .chip')) throw Error('file still waiting after it was sent');
await p.waitForSelector(".msg.bot:last-of-type:has-text(\"I'm Gizmo.\")");
// skills
await p.setInputFiles('#skillfile', {name: 'SKILL.md', mimeType: 'text/markdown', buffer: Buffer.from('---\nname: Pirate Talk\ndescription: talk like a pirate\n---\nSay arr.')});
await p.waitForSelector('#skilllist li:has-text("pirate-talk")');
// last time's conversation was saved when Gizmo opened, and the window starts empty
await p.waitForSelector('#savedlist .open:has-text("what did we say before")');
if (fs.existsSync(A + '/memory.json') && JSON.parse(fs.readFileSync(A + '/memory.json')).some(m => m.content === 'what did we say before')) throw Error('old memory kept');
// save, view, pin, unpin, delete
await p.click('#savec');
await p.waitForFunction(() => document.querySelectorAll('#savedlist .open').length === 2);
await p.click('#savedlist .open:has-text("hello")');
await p.waitForSelector('.note:has-text("Saved conversation")');
await p.click('#savedlist li:has-text("hello") button:has-text("Pin")');
await p.waitForSelector('#pinlist .open:has-text("hello")');
if (!JSON.parse(fs.readFileSync(A + '/settings.json')).pinned?.length) throw Error('pin not stored');
await p.click('#pinlist button:has-text("Unpin")');
await p.waitForSelector('#pinlist li.none');
await p.click('#savedlist li:has-text("hello") button:has-text("Pin")');
await p.waitForSelector('#pinlist .open:has-text("hello")');
await p.click('#pinlist button:has-text("Delete")');
await p.waitForSelector('#pinlist li.none');
if (JSON.parse(fs.readFileSync(A + '/settings.json')).pinned.length) throw Error('deleted pin kept');
// New conversation saves this one and clears the window
await p.fill('#msg', 'remember pizza'); await p.press('#msg', 'Enter');
await p.waitForSelector(".msg.bot:has-text(\"I'm Gizmo.\")");
await p.click('#fresh');
await p.waitForFunction(() => !document.querySelector('.msg'));
await p.waitForSelector('#savedlist .open:has-text("hello")');  // the chat began with hello
await p.waitForFunction(() => document.querySelector('#status').textContent.startsWith('Ready'), null, {timeout: 10000});
// a setting change restarts Gizmo and keeps the page working
await p.check('#speak');
for (let i = 0; i < 50 && !JSON.parse(fs.readFileSync(A + '/settings.json')).speak; i++) await p.waitForTimeout(100);
await p.waitForTimeout(500);
await p.waitForFunction(() => document.querySelector('#status').textContent.startsWith('Ready'), null, {timeout: 10000});
const s = JSON.parse(fs.readFileSync(A + '/settings.json'));
console.log('settings:', JSON.stringify(s));
if (!s.speak || s.model !== 'qwen3.5:4b') throw Error('settings');
if (!fs.existsSync(A + '/skills/pirate-talk/SKILL.md') || !fs.existsSync(A + '/knowledge/wifi notes.txt')) throw Error('files');
const log = await p.textContent('#log');
if (!log.includes('Timing:') || !log.includes('Files: ["wifi notes.txt"]')) throw Error('log: ' + log);
// every background loads, and the picker lists them all
const scenes = await p.$$eval('#scene option', o => o.map(x => x.value));
if (scenes.length !== 34 || scenes.includes('mountains')) throw Error('scenes: ' + scenes);
for (const n of scenes) { const r = await p.request.get(`http://127.0.0.1:${port}/bg/${n}.jpg`); if (r.status() !== 200) throw Error('bg ' + n + ' ' + r.status()); }
await p.selectOption('#scene', 'milky-way');
await p.setViewportSize({width: 1920, height: 1080});
await p.setViewportSize({width: 1336, height: 860});
// the bundled skill is listed
if (!(await p.$('#skilllist li:has-text("icm-architect")'))) throw Error('bundled skill missing');
const posts = () => { try { return fs.readFileSync(LOG, 'utf8'); } catch { return ''; } };
// switching models unloads the old one
await p.selectOption('#model', 'qwen3.5:9b');
for (let i = 0; i < 80 && !posts().includes('"model": "qwen3.5:4b", "keep_alive": 0'); i++) await p.waitForTimeout(100);
if (!posts().includes('"model": "qwen3.5:4b", "keep_alive": 0')) throw Error('old model not unloaded: ' + posts());
// tools: a card under the message, answered in the conversation
await p.waitForTimeout(1500);  // let the restart from the model switch finish
await p.waitForFunction(() => document.querySelector('#status').textContent.startsWith('Ready'), null, {timeout: 15000});
await p.fill('#msg', 'build me a page'); await p.press('#msg', 'Enter');
await p.waitForSelector('.tool:has-text("write_file") button:has-text("Allow once")');
if (await p.evaluate(() => document.activeElement.tagName === 'BUTTON')) throw Error('the question took the keys from the message box');
if (await p.$('.msg[data-pending]')) throw Error('"…" left above the tool card');
await p.click('.tool button:has-text("Always allow")');
await p.waitForSelector('.msg.bot:has-text("I built your page.")');
const order = await p.$$eval('#chat > *', els => els.map(e => e.className));
if (order.includes('tool')) throw Error('the tool box stayed after the answer: ' + order);
for (let i = 0; i < 30 && !(JSON.parse(fs.readFileSync(A + '/settings.json')).always_allow || []).includes('write_file'); i++) await p.waitForTimeout(100);
if (!JSON.parse(fs.readFileSync(A + '/settings.json')).always_allow.includes('write_file')) throw Error('always not saved');
// allowed before: no box at all, only the answer
await p.fill('#msg', 'quietly look it up'); await p.press('#msg', 'Enter');
await p.waitForFunction(() => document.querySelector('#status').textContent.startsWith('Searching the web'));
if (await p.$('.tool')) throw Error('a tool box shows for a tool that needs no permission');
await p.waitForSelector('.msg.bot:has-text("Looked it up.")');
await p.waitForFunction(() => document.querySelector('#status').textContent.startsWith('Ready'));
// MCP servers in Settings
await p.waitForSelector('#mcplist li:has-text("math")');
await p.fill('#mcp', '{"mcpServers": [1]}'); await p.click('#mcpsave');
await p.waitForFunction(() => document.querySelector('#status').textContent.includes("isn't valid"));
await p.fill('#mcp', '{"mcpServers": {"math": {"command": "python", "args": ["adder.py"]}}}'); await p.click('#mcpsave');
const mcpSaved = () => fs.existsSync(A + '/mcp.json') && fs.readFileSync(A + '/mcp.json', 'utf8').includes('adder.py');  // it exists, empty, a moment before
for (let i = 0; i < 30 && !mcpSaved(); i++) await p.waitForTimeout(100);
if (!mcpSaved()) throw Error('mcp.json not saved');
await p.waitForSelector('#forget:not([hidden])');
// the conversations panel folds away
await p.click('#histBtn');
if (await p.$eval('#history', e => getComputedStyle(e).display) !== 'none') throw Error('history still shown');
await p.click('#sideBtn');
const cols = await p.$eval('#main', e => getComputedStyle(e).gridTemplateColumns.split(' ').length);
if (cols !== 1) throw Error('conversation not alone: ' + cols);
await p.click('#histBtn'); await p.click('#sideBtn');
// the picture list is readable
const optColors = await p.$eval('#scene option', o => [getComputedStyle(o).color, getComputedStyle(o).backgroundColor]);
if (optColors[0] === optColors[1]) throw Error('picture list unreadable: ' + optColors);
// a .gguf file's header tells a vision add-on (mmproj) from a language model, whatever the file is called
const kinds = await p.evaluate(async () => {
  const gguf = (pairs) => {  // GGUF v3 header with string key/values only
    const enc = new TextEncoder(), parts = [enc.encode('GGUF'), new Uint8Array(new Uint32Array([3]).buffer),
      new Uint8Array(new BigUint64Array([0n, BigInt(pairs.length)]).buffer)];
    for (const [k, val] of pairs) {
      const kb = enc.encode(k), vb = enc.encode(val);
      parts.push(new Uint8Array(new BigUint64Array([BigInt(kb.length)]).buffer), kb, new Uint8Array(new Uint32Array([8]).buffer),
        new Uint8Array(new BigUint64Array([BigInt(vb.length)]).buffer), vb);
    }
    return new File(parts, 'x.gguf');
  };
  return [await ggufKind(gguf([['general.architecture', 'clip'], ['general.type', 'mmproj']])),
          await ggufKind(gguf([['general.architecture', 'llama'], ['general.type', 'model'], ['general.name', 'x']])),
          await ggufKind(new File(['not a model'], 'y.gguf'))];
});
if (kinds.join() !== 'eyes,model,') throw Error('gguf kinds: ' + kinds);
// copying a model shows a percentage bar, then hides it when done
await p.evaluate(() => {
  window.seen = [];
  new MutationObserver(() => seen.push(document.querySelector('#modelprog span').textContent))
    .observe(document.querySelector('#modelprog span'), {childList: true, characterData: true, subtree: true});
});
await p.setInputFiles('#pickfile', {name: 'tiny-q4_k_m.gguf', mimeType: 'application/octet-stream', buffer: Buffer.alloc(3e6)});
for (let i = 0; i < 100 && !(await p.evaluate(() => seen.some(s => s.startsWith('100%')))); i++) await p.waitForTimeout(100);
const seen = await p.evaluate(() => seen);
if (!seen.some(s => /^100% · 3 MB of 3 MB$/.test(s))) throw Error('no progress: ' + seen.join(' | '));
for (let i = 0; i < 100 && !(await p.evaluate(() => document.querySelector('#modelprog').hidden)); i++) await p.waitForTimeout(100);
if (!(await p.evaluate(() => document.querySelector('#modelprog').hidden))) throw Error('progress bar stayed up');
// the 3 MB file isn't a real model, so the import ends in a clear message: no Ollama here, or Ollama refusing it
const ended = s => /Couldn't find Ollama|Gizmo said no/.test(s);
for (let i = 0; i < 100 && !ended(await p.textContent('#status')); i++) await p.waitForTimeout(100);
if (!ended(await p.textContent('#status'))) throw Error('import did not finish: ' + await p.textContent('#status'));
// add a background by choosing a picture; it's used right away; Delete needs a second click
const wide = await (async () => {  // a real 320x180 PNG, drawn in the page
  const b64 = await p.evaluate(() => { const c = document.createElement('canvas'); c.width = 320; c.height = 180;
    c.getContext('2d').fillRect(0, 0, 320, 180); return c.toDataURL('image/png').split(',')[1]; });
  return Buffer.from(b64, 'base64');
})();
await p.setInputFiles('#bgfile', {name: 'My Lake Photo.png', mimeType: 'image/png', buffer: wide});
await p.waitForFunction(() => [...document.querySelectorAll('#scene option')].some(o => o.value === 'my-lake-photo'));
if (await p.inputValue('#scene') !== 'my-lake-photo') throw Error('new background not in use');
if (!fs.existsSync(A + '/web/bg/my-lake-photo.jpg')) throw Error('background not saved as a JPEG');
const del = p.locator('#bglist li', {hasText: 'My Lake Photo'}).locator('button', {hasText: 'Delete'});
await del.click();
if (!fs.existsSync(A + '/web/bg/my-lake-photo.jpg')) throw Error('one click deleted the picture');
await p.locator('#bglist button.sure').click();
await p.waitForFunction(() => ![...document.querySelectorAll('#scene option')].some(o => o.value === 'my-lake-photo'));
if (fs.existsSync(A + '/web/bg/my-lake-photo.jpg')) throw Error('picture not deleted');
// the status line goes back to Ready after a notice, and after a command (not only after a whole conversation)
const isReady = () => p.evaluate(() => document.querySelector('#status').textContent.startsWith('Ready'));
await p.evaluate(() => { document.querySelector('#status').textContent = ''; });
await p.fill('#msg', 'save this conversation'); await p.press('#msg', 'Enter');
await p.waitForSelector('.msg.bot:has-text("Conversation saved.")');
for (let i = 0; i < 50 && !(await isReady()); i++) await p.waitForTimeout(100);
if (!(await isReady())) throw Error('not Ready after a command: ' + await p.textContent('#status'));
if (await p.$('.msg[data-pending]')) throw Error('a waiting bubble was left behind');
// files Gizmo gives back: a drawn diagram, a drawing, a working page and a document, each with Save
await p.fill('#msg', 'give me files'); await p.press('#msg', 'Enter');
const given = n => p.locator('.given', {hasText: n});
await p.waitForFunction(() => [...document.querySelectorAll('.given')].find(c => c.textContent.includes('plan.mmd'))?.querySelector('img')?.naturalWidth > 200, null, {timeout: 60000});
await given('drawing.svg').locator('img').waitFor();
if (await given('drawing.svg').locator('img').evaluate(i => i.naturalWidth) !== 200) throw Error('drawing has the wrong size');
await given('notes.md').locator('.doc:has-text("Hello")').waitFor();
await given('bad.mmd').locator('button:has-text("Ask Gizmo to fix it")').waitFor();
const [png] = await Promise.all([p.waitForEvent('download'), given('plan.mmd').locator('button', {hasText: 'Save'}).click()]);
if (png.suggestedFilename() !== 'plan.png' || fs.readFileSync(await png.path()).subarray(1, 4).toString() !== 'PNG') throw Error('diagram not saved as a PNG');
// the card is see-through, so the background photo shows; Copy puts a picture or the text on the clipboard
if (await given('plan.mmd').evaluate(c => getComputedStyle(c).backgroundColor) !== 'rgba(0, 0, 0, 0)') throw Error('diagram card is not see-through');
const corner = await given('plan.mmd').locator('img').evaluate(i => { const c = document.createElement('canvas'); c.width = i.naturalWidth; c.height = i.naturalHeight;
  const g = c.getContext('2d'); g.drawImage(i, 0, 0); return g.getImageData(1, 1, 1, 1).data[3]; });
if (corner !== 0) throw Error('diagram has a solid background');
await p.context().grantPermissions(['clipboard-read', 'clipboard-write']);
const clip = () => p.evaluate(async () => (await navigator.clipboard.read())[0].types.join());
await given('plan.mmd').locator('button', {hasText: 'Copy'}).click();
await p.waitForFunction(() => document.querySelector('#status').textContent.startsWith('Copied plan.mmd'));
if (await clip() !== 'image/png') throw Error('diagram not copied as a picture: ' + await clip());
await given('notes.md').locator('button', {hasText: 'Copy'}).click();
await p.waitForFunction(() => document.querySelector('#status').textContent.startsWith('Copied notes.md'));
// color sorts things: each section of an answer, categories in a table, and decisions in a diagram
const answer = p.locator('.msg.bot', {hasText: 'Here they are.'});
const hues = await answer.locator('h3').evaluateAll(h => h.map(x => getComputedStyle(x).color));
if (hues.length !== 3 || hues[0] === hues[1]) throw Error('sections not colored apart: ' + hues);
if (await answer.locator('strong').textContent() !== 'Bike' || await answer.locator('td').count() !== 2) throw Error('answer not formatted');
// a reference: the title in italics, and a link that opens in the browser without passing on Gizmo's key
const link = await answer.locator('a').evaluate(a => [a.href, a.target, a.rel].join(' '));
if (link !== 'https://example.com/a_b _blank noopener noreferrer' || await answer.locator('em').textContent() !== 'Bikes') throw Error('reference: ' + link);
if (await answer.locator('img').count()) throw Error('HTML from the model was run');
const tag = await given('tasks.csv').locator('.tag').evaluateAll(t => t.map(x => x.textContent + ' ' + x.style.background));
if (new Set(tag).size !== 4 || tag.length !== 6) throw Error('categories not colored: ' + tag);
if (!(await given('tasks.csv').locator('td').first().textContent()).startsWith('Paint, wall')) throw Error('csv quotes');
if (await p.evaluate(() => navigator.clipboard.readText()) !== '# Notes\nHello') throw Error('text not copied');
// Word and Excel files show what's in them, and save as the real file
await given('Letter.docx').locator('td:has-text("$900")').waitFor();
if ((await given('Budget.xlsx').locator('h3').allTextContents()).join() !== 'Costs,Notes') throw Error('excel sheets');
if (!/open the file in Excel/.test(await given('Budget.xlsx').textContent())) throw Error('formula note');
const [office] = await Promise.all([p.waitForEvent('download'), given('Budget.xlsx').locator('button', {hasText: 'Save'}).click()]);
await office.saveAs(A + '/Budget.xlsx');
if (office.suggestedFilename() !== 'Budget.xlsx' || fs.readFileSync(A + '/Budget.xlsx').subarray(0, 2).toString() !== 'PK') throw Error('excel file saved wrong');
if (process.env.GIZMO_TEST_SHOT) { await given('Letter.docx').scrollIntoViewIfNeeded(); await p.screenshot({path: process.env.GIZMO_TEST_SHOT + 'office.png'}); }
// the page works, but it's sealed off from Gizmo, this window, its key and the internet
const box = await (await given('page.html').locator('iframe').elementHandle()).contentFrame();
await box.click('button');
if (await box.textContent('#n') !== '1') throw Error("the page's own button doesn't work");
await box.waitForFunction(() => window.got.net);
const got = await box.evaluate(() => window.got), key = new URL(p.url()).searchParams.get('t');
if (got.net !== 'blocked' || got.parent !== 'blocked' || got.store !== 'blocked' || got.origin !== 'null') throw Error('page not sealed: ' + JSON.stringify(got));
if (!key || JSON.stringify(got).includes(key)) throw Error("the page can see Gizmo's key: " + JSON.stringify(got));
if (process.env.GIZMO_TEST_SHOT) { await given('plan.mmd').scrollIntoViewIfNeeded(); await p.screenshot({path: process.env.GIZMO_TEST_SHOT + '1.png'}); await answer.scrollIntoViewIfNeeded(); await p.screenshot({path: process.env.GIZMO_TEST_SHOT + '4.png'}); await png.saveAs(process.env.GIZMO_TEST_SHOT + '3.png'); await given('page.html').scrollIntoViewIfNeeded(); await p.waitForTimeout(1500); await p.screenshot({path: process.env.GIZMO_TEST_SHOT + '2.png'}); }
// a live dashboard: right totals, filters, a chart of your own, and it follows its data file by itself
const csv = A + '/workspace/made/sales.csv', dashCard = p.locator('.given.wide');
const board = await (await dashCard.locator('iframe').elementHandle()).contentFrame();
await board.waitForSelector('.tiles .card');
const money = rows => rows.reduce((a, r) => a + +r.replace(/^.*?\$/, '').replace(/[",]/g, ''), 0);
const all = fs.readFileSync(csv, 'utf8').trim().split('\n').slice(1), tile = i => board.locator('.tiles b').nth(i).textContent();
if (await tile(0) !== String(all.length)) throw Error('dashboard rows: ' + await tile(0));
if (Math.abs(+(await tile(2)).replace(/[$,]/g, '') - money(all)) > 1) throw Error('dashboard total: ' + await tile(2) + ' not ' + money(all));
if (await board.locator('.charts section').count() !== 4) throw Error('dashboard charts');
if (process.env.GIZMO_TEST_SHOT) { await dashCard.scrollIntoViewIfNeeded(); await p.waitForTimeout(1200); await p.screenshot({path: process.env.GIZMO_TEST_SHOT + '6.png'}); }
await board.selectOption('.filters select >> nth=0', 'East');
const east = all.filter(r => r.includes(',East,'));
if (Math.abs(+(await tile(2)).replace(/[$,]/g, '') - money(east)) > 1) throw Error('filter total: ' + await tile(2));
await board.click('.maker button');
if (await board.locator('.charts section').count() !== 5) throw Error('own chart not added');
fs.appendFileSync(csv, '2026-09-30,East,Tea,1,$1000.00\n');
await board.waitForFunction(n => document.querySelector('.tiles b').textContent === String(n), east.length + 1, {timeout: 15000});
if (await board.locator('.charts section').count() !== 5) throw Error('an update lost the chart the user added');
const [page] = await Promise.all([p.waitForEvent('download'), dashCard.locator('button', {hasText: 'Save'}).click()]);
if (page.suggestedFilename() !== 'Sales.html') throw Error('dashboard saved as ' + page.suggestedFilename());
await page.saveAs(A + '/Sales.html');
const alone = await p.context().browser().newPage();  // the saved copy opens by itself, with its data inside
await alone.goto('file://' + A + '/Sales.html');
if (await alone.locator('.tiles b').first().textContent() !== String(all.length + 1)) throw Error('saved dashboard has no data');
const scale = await alone.locator('.charts svg[height]').evaluateAll(s => s.map(x => x.getBoundingClientRect().width / x.viewBox.baseVal.width));
if (scale.some(x => Math.abs(x - 1) > .05)) throw Error('charts drawn at the wrong size: ' + scale);
if (process.env.GIZMO_TEST_SHOT) await alone.screenshot({path: process.env.GIZMO_TEST_SHOT + '7.png', fullPage: true});
await alone.close();
// questions typed faster than Gizmo answers wait in line, in order
for (const q of ['first quick question', 'second quick question', 'third quick question']) { await p.fill('#msg', q); await p.press('#msg', 'Enter'); }
await p.waitForSelector('.msg.waiting:has-text("third quick question")');
if (!/more waiting/.test(await p.textContent('#status'))) throw Error('status hides the waiting questions');
await p.waitForFunction(() => !document.querySelector('.msg.waiting') && document.querySelector('#status').textContent.startsWith('Ready'), null, {timeout: 15000});
const lineUp = (await p.locator('.msg').allTextContents()).slice(-6).map(t => t.trim());
if (lineUp.filter((_, i) => i % 2 === 0).join() !== 'first quick question,second quick question,third quick question'
    || lineUp.some((t, i) => i % 2 && !t.startsWith('Hi there!'))) throw Error('questions out of order: ' + JSON.stringify(lineUp));
// Ctrl+V a screenshot into the message box: it's saved and attached to the conversation
await p.evaluate(() => {
  const png = Uint8Array.from(atob('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNkYAAAAAYAAjCB0C8AAAAASUVORK5CYII='), c => c.charCodeAt(0));
  const dt = new DataTransfer();
  dt.items.add(new File([png], 'image.png', {type: 'image/png'}));
  document.querySelector('#msg').dispatchEvent(new ClipboardEvent('paste', {clipboardData: dt, bubbles: true}));
});
const shot = () => (fs.existsSync(A + '/knowledge') ? fs.readdirSync(A + '/knowledge') : []).find(n => /^screenshot-\d{8}-\d{6}\.png$/.test(n));
for (let i = 0; i < 50 && !shot(); i++) await p.waitForTimeout(100);
if (!shot()) throw Error('pasted screenshot not saved');
await p.waitForSelector(`#ctx .chip:has-text("${shot()}")`);  // waiting to go with the next message
// the notice about it clears back to Ready by itself
for (let i = 0; i < 100 && !(await isReady()); i++) await p.waitForTimeout(100);
if (!(await isReady())) throw Error('notice never cleared: ' + await p.textContent('#status'));
// what Gizmo learned, edited in Settings, by topic
await p.fill('#lessons', '## weather\n- Give temperatures in Fahrenheit\n\n## Permanent rules\n- Call me Ben');
await p.click('#lsave');
const rules = () => { try { return fs.readFileSync(A + '/lessons/RULES.md', 'utf8'); } catch { return ''; } };
for (let i = 0; i < 50 && !rules().startsWith('- Call me Ben'); i++) await p.waitForTimeout(100);
if (!fs.readFileSync(A + '/lessons/weather.md', 'utf8').startsWith('- Give temperatures in Fahrenheit <!-- seen 1')) throw Error('lessons not saved');
if (!fs.readFileSync(A + '/lessons/RULES.md', 'utf8').startsWith('- Call me Ben')) throw Error('rules not saved');
await p.click('#ltidy');
await p.waitForFunction(() => document.querySelector('#status').textContent.startsWith('Merged'));
// offline Wikipedia: offered, then ready once a copy is there; Delete needs a second click
await p.waitForSelector('#wgo:has-text("Download")');
if (!/GB free there/.test(await p.textContent('#wsay'))) throw Error('free space not shown: ' + await p.textContent('#wsay'));
fs.mkdirSync(A + '/../wiki', {recursive: true});
const copy = A + '/../wiki/wikipedia_en_simple_all_nopic_2026-06.zim';
fs.copyFileSync(A + '/../wikipedia_en_simple_all_nopic_2026-06.zim', copy);
const second = await b.newPage(); await second.goto(p.url());
await second.waitForFunction(() => /^Ready: .*June 2026/.test(document.querySelector('#wabout').textContent));
if (await second.isVisible('#wget')) throw Error('download still offered beside a copy');
if (process.env.GIZMO_TEST_SHOT) await second.locator('#wcard').screenshot({path: process.env.GIZMO_TEST_SHOT + 'wiki.png'}).catch(() => {});
await second.evaluate(() => document.querySelector('#wdel').click());
await second.waitForTimeout(300);
if (!fs.existsSync(copy)) throw Error('one click deleted Wikipedia');
await second.evaluate(() => document.querySelector('#wdel').click());
for (let i = 0; i < 50 && fs.existsSync(copy); i++) await p.waitForTimeout(100);
if (fs.existsSync(copy)) throw Error('Wikipedia not deleted');
await second.close();
// quit
await p.click('#quit');
await p.waitForFunction(() => document.querySelector('#status').textContent.includes('quit'));
for (let i = 0; i < 50 && !posts().includes('"model": "qwen3.5:9b", "keep_alive": 0'); i++) await p.waitForTimeout(100);
if (!posts().includes('"model": "qwen3.5:9b", "keep_alive": 0')) throw Error('model not unloaded on quit: ' + posts());
if (errors.filter(e => !/EventSource|ERR_CONNECTION|Failed to load resource|Content Security Policy|document is sandboxed/.test(e)).length) throw Error('page errors: ' + errors);
console.log('SCREEN TEST PASSED'); await b.close();
