/* Check the local guide without loading ECharts, a browser voice, or Flask. */
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const {join} = require('node:path');

const web = join(__dirname, '..');
const script = fs.readFileSync(join(web, 'static', 'js', 'chart-guide.js'), 'utf8');
const chartIds = ['index', 'city', 'episodes', 'clusters', 'region'].flatMap(page => {
  const template = fs.readFileSync(join(web, 'templates', page + '.html'), 'utf8');
  const charts = Array.from(template.matchAll(/id="(\w+)" class="chart\b/g), m => m[1]);
  const buttons = Array.from(template.matchAll(/chart_guide\('([^']+)'/g), m => m[1]);
  assert.deepEqual(buttons.toSorted(), charts.toSorted(), `One guide button for each chart on ${page}`);
  return charts;
});

const nodes = new Map(), buttons = [], tasks = new Map(), observers = [];
const calls = [];
let current = null, nextTask = 0, now = 0, voiceError = '';
function node(id, parent = null) {
  const events = {}, attributes = new Map(), classes = new Set();
  const result = {id, parent, hidden: false, open: false, textContent: '', style: {}, isConnected: true,
    classList: {add: (...keys) => keys.forEach(k => classes.add(k)), remove: (...keys) => keys.forEach(k => classes.delete(k)),
      toggle: (key, on) => on ? classes.add(key) : classes.delete(key), contains: key => classes.has(key)},
    addEventListener(type, fn) { (events[type] ||= []).push(fn); },
    emit(type, fields = {}) {
      const e = {key: '', target: this, pointerType: 'mouse', buttons: 0, defaultPrevented: false,
        preventDefault() { this.defaultPrevented = true; }, ...fields};
      (events[type] || []).forEach(fn => fn(e));
      return e;
    },
    matches: selector => selector === '[hidden]' && result.hidden,
    closest(selector) { return this.matches(selector) ? this : this.parent?.closest(selector); },
    contains(other) { return other === this || !!other?.parent && this.contains(other.parent); },
    focus() { document.activeElement = this; (this.parent || this).emit('focusin', {target: this}); },
    querySelector: () => null,
    getAttribute: k => attributes.get(k), setAttribute: (k, v) => attributes.set(k, v),
  };
  nodes.set(id, result);
  return result;
}
const document = Object.assign(node('document'), {activeElement: null,
  getElementById: id => nodes.get(id) || null, querySelectorAll: () => buttons});
const window = Object.assign(node('window'), {atlasVoice: {
  stop() {
    if (!current) return;
    const {button, options} = current;
    current = null;
    button.setAttribute('aria-pressed', 'false');
    options.onSpeaking(false);
    calls.push('stop');
  },
  play(text, button, options) {
    if (current?.button === button) { this.stop(); return; }
    if (voiceError) { options.onFeedback(voiceError); return; }
    this.stop();
    options.onFeedback('');
    current = {button, options};
    button.setAttribute('aria-pressed', 'true');
    options.onSpeaking(true);
    calls.push(text);
  },
}});
const space = Object.assign(node('mascotSpace'), {clientWidth: 360, clientHeight: 650});
const pet = Object.assign(node('mascotLaunch', space), {offsetLeft: 286, offsetTop: 555, offsetWidth: 74, offsetHeight: 95});
const bubble = Object.assign(node('mascotChartGuide', space), {hidden: true, scrollHeight: 180, offsetHeight: 182, offsetWidth: 310});
const title = node('mascotChartTitle', bubble), text = node('mascotChartText', bubble);
const play = node('mascotChartPlay', bubble), close = node('mascotChartClose', bubble);
const feedback = node('mascotChartFeedback', bubble);
const assistant = node('mascotDialog'), journal = node('fieldJournal');
const caseContent = node('responseContent'), stationContent = node('stationDisplay');
const click = el => el.emit('click');
const select = (id, val) => { const el = document.getElementById(id) || node(id); el.selectedOptions = [{textContent: val}]; };
node('btnProv').setAttribute('aria-pressed', 'false');
node('btn200').setAttribute('aria-pressed', 'true');
node('epiScope').value = 'station';
node('backBar').hidden = true;
node('rankTitle'); node('rankVisuals'); node('cityContent'); node('stationExplore'); node('stationViewTitle');
node('metricButtons').querySelector = () => ({textContent: 'O₃'});
node('responseTitle').textContent = '北京橙色预警';
for (const id of chartIds) {
  node(id, id === 'responseChart' ? caseContent : id === 'stationChart' ? stationContent : null);
  const button = node('button-' + id);
  button.hidden = true;
  button.dataset = {chartGuide: id};
  button.setAttribute('aria-expanded', 'false');
  buttons.push(button);
}
const chart = id => nodes.get(id);
const button = id => nodes.get('button-' + id);
const enter = (id, fields) => chart(id).emit('pointerenter', fields);
const leave = id => chart(id).emit('pointerleave');
function schedule(fn, delay = 0) { tasks.set(++nextTask, {at: now + delay, fn}); return nextTask; }
function advance(ms) {
  const end = now + ms;
  for (let task; (task = [...tasks].filter(([, v]) => v.at <= end).sort((a, b) => a[1].at - b[1].at)[0]); ) {
    now = task[1].at;
    tasks.delete(task[0]);
    task[1].fn();
  }
  now = end;
}
const change = () => document.emit('change');
const mutate = () => observers.forEach(fn => fn());

caseContent.hidden = stationContent.hidden = true;
vm.runInNewContext(script, {document, window, setTimeout: schedule, clearTimeout: id => tasks.delete(id),
  requestAnimationFrame: fn => schedule(fn, 16), MutationObserver: class { constructor(fn) { observers.push(fn); } observe() {} },
  fetch: () => { throw new Error('Chart help must not make a network request'); }}, {filename: 'chart-guide.js'});

// Browser simulation: touch, drag, map wheel and fleeting hover never start a guide or consume the event.
assert.equal(chartIds.length, 20);
assert.equal(button('responseChart').hidden, true);
assert.equal(button('stationChart').hidden, true);
assert.equal(button('mapChart').hidden, false);
enter('mapChart', {pointerType: 'touch'}); advance(1400);
enter('mapChart', {buttons: 1}); advance(1400);
enter('mapChart'); advance(240); leave('mapChart'); advance(700);
assert.equal(bubble.hidden, true);
enter('mapChart'); assert.equal(chart('mapChart').emit('wheel').defaultPrevented, false); advance(700);
assert.equal(bubble.hidden, true);
enter('mapChart'); advance(650);
assert.equal(bubble.hidden, false);
assert.match(title.textContent, /城市气泡/);
assert.match(text.textContent, /最后一条有效观测/);
assert.equal(calls.length, 0);
leave('mapChart'); advance(400); bubble.emit('pointerenter'); advance(1300);
assert.equal(bubble.hidden, false);
bubble.emit('pointerleave'); advance(1260);
assert.equal(bubble.hidden, true);

// Explicit entry keeps the explanation visible and tracks changes without making any requests.
click(button('mapChart'));
assert.equal(document.activeElement, bubble);
assert.equal(button('mapChart').getAttribute('aria-expanded'), 'true');
chart('btnProv').setAttribute('aria-pressed', 'true'); mutate();
assert.match(title.textContent, /省份着色/);
assert.match(text.textContent, /不是全省平均/);
enter('rankChart'); advance(800);
assert.match(title.textContent, /省份着色/);
click(play);
assert.equal(pet.classList.contains('is-narrating'), true);
assert.match(calls.at(-1), /全省平均/);
click(button('hourChart'));
assert.equal(calls.at(-1), 'stop');
assert.equal(button('mapChart').getAttribute('aria-expanded'), 'false');
assert.match(text.textContent, /当小时已聚类样本/);
assert.match(text.textContent, /显示数值/);
assert.equal(document.emit('keydown', {key: 'Escape'}).defaultPrevented, true);
assert.equal(bubble.hidden, true);
assert.equal(document.activeElement, button('hourChart'));

select('citySelect', '郑州（河南省）');
click(button('seriesChart'));
assert.match(text.textContent, /郑州的O₃小时变化/);
click(button('timelineChart'));
assert.match(text.textContent, /站点小时中 AQI > 200/);
select('balanceDim', '南北'); select('balanceMetric', 'PM₂.₅');
click(button('balanceChart'));
assert.match(text.textContent, /按南北分组对比PM₂.₅/);
assert.equal(parseFloat(bubble.style.left) + bubble.offsetWidth, space.clientWidth);
pet.offsetLeft = 0; pet.offsetTop = 0; pet.emit('atlas:pet-position'); advance(16);
assert.equal(bubble.style.left, '0px');
assert.equal(bubble.style.top, `${pet.offsetHeight + 8}px`);

select('balanceDim', '城市群'); change();
assert.match(text.textContent, /按城市群分组/);
voiceError = '本机暂无中文音色'; click(play);
assert.equal(feedback.hidden, false);
assert.match(feedback.textContent, /中文音色/);
assert.equal(bubble.hidden, false);
voiceError = '';
click(close);
assert.equal(document.activeElement, button('balanceChart'));

caseContent.hidden = stationContent.hidden = false;
mutate();
assert.equal(button('responseChart').hidden, false);
click(button('responseChart')); click(play);
assert.equal(title.textContent, '北京橙色预警');
caseContent.hidden = true; mutate();
assert.equal(bubble.hidden, true);
assert.equal(current, null);
assert.equal(document.activeElement, pet);

for (const id of chartIds) {
  if (id === 'responseChart') continue;
  click(button(id));
  assert.equal(bubble.hidden, false, id);
  assert.ok(title.textContent.length > 0 && text.textContent.length > 20, id);
}
click(play); assistant.open = true; mutate();
assert.equal(bubble.hidden, true);
assert.equal(current, null);
enter('mapChart'); advance(900); assert.equal(bubble.hidden, true);
assistant.open = false; journal.open = true; mutate();
click(button('mapChart')); assert.equal(bubble.hidden, true);
journal.open = false; click(button('mapChart')); click(play);
document.hidden = true; document.emit('visibilitychange');
assert.equal(current, null);
assert.equal(bubble.hidden, true);
console.log('PASS 20 chart guides, pointer/touch, context updates, local voice, layout and dialog isolation');
