/* Deterministic UI regression for station filters, export, city race, and local speech. */
const assert = require('node:assert/strict');
const {readFileSync} = require('node:fs');
const {join} = require('node:path');
const vm = require('node:vm');
const scripts = join(__dirname, '..', 'static', 'js');
const run = (ctx, file) => vm.runInContext(readFileSync(join(scripts, file), 'utf8'), ctx, {filename: file});

function harness(url, additional = {}) {
  const nodes = new Map(), charts = new Map(), stored = new Map();
  const address = new URL(url);
  const location = {get href() { return address.href; }, set href(value) { address.href = new URL(value, address).href; },
    get search() { return address.search; }, get searchParams() { return address.searchParams; },
    get pathname() { return address.pathname; }, get hash() { return address.hash; }, toString() { return address.href; }};
  class Element {
    constructor(tag) { this.tag = tag; this.children = []; this.value = ''; this.attrs = {}; this.style = {setProperty() {}}; }
    append(...items) { this.children.push(...items); }
    replaceChildren(...items) { this.children = items; }
    setAttribute(key, value) { this.attrs[key] = value; }
    removeAttribute(key) { delete this.attrs[key]; }
    querySelectorAll() { return []; }
    focus() {}
    scrollIntoView() {}
    click() { if (this.tag === 'a') downloaded = this.download; }
    remove() {}
  }
  let blob, downloaded;
  class BlobURL extends URL {
    static createObjectURL(data) { blob = data; return 'blob:fixture'; }
    static revokeObjectURL() {}
  }
  const element = id => {
    if (!nodes.has(id)) nodes.set(id, new Element(id));
    return nodes.get(id);
  };
  const localStorage = {getItem: key => stored.get(key), setItem: (key, value) => stored.set(key, value)};
  const window = {addEventListener() {}, matchMedia: () => ({matches: false}), ...additional};
  const context = vm.createContext({window, location, localStorage,
    URL: BlobURL, URLSearchParams, Blob, setTimeout: () => 0,
    history: {replaceState: (_, __, url) => { location.href = new URL(url, location).href; }},
    document: {body: new Element('body'), createElement: tag => new Element(tag), getElementById: element,
      querySelector: element, addEventListener() {}},
    echarts: {init: node => ({resize() {}, getWidth: () => 920, setOption(option) { charts.set(node.tag, option); }})}});
  run(context, 'common.js');
  return {element, context, charts, location, window, stored, download: () => ({blob, downloaded})};
}

async function stationFilters() {
  const h = harness('http://127.0.0.1:5001/city?code=110000#stations');
  const at = (t, pm25) => ({t, aqi: 30, pm25});
  const time = hour => `2026-11-28 ${hour}:00:00`;
  const rows = [
    {code: '1003A', name: '东四', series: [at('2026-11-27 23:00:00', 46), at(time('00'), 10), at(time('02'), null), at(time('03'), 30), at('2026-12-04 23:00:00', 20)]},
    {code: '1004A', name: '天坛', series: [at(time('00'), 14), at(time('02'), 5), at(time('03'), null), at('2026-12-04 23:00:00', 26)]},
  ];
  let calls = 0;
  h.context.getJSON = async () => {
    if (++calls === 1) throw Error('test disconnection');
    return {city_code: '110000', start: '2026-11-27 23:00:00', end: '2026-12-04 23:00:00', stations: rows};
  };
  run(h.context, 'station-explorer.js');
  const explorer = h.window.makeStationExplorer();
  explorer.setCity('110000');
  await explorer.open('1003A', 'pm25', false);
  assert.equal(h.element('stationRetry').hidden, false);
  await h.element('stationRetry').onclick();
  assert.equal(h.element('stationScope').value, '1003A');
  await explorer.open('both');
  h.element('stationRecent').onclick();
  assert.equal(h.location.searchParams.get('from'), '2026-11-28');
  assert.equal(h.location.searchParams.get('to'), '2026-12-04');
  assert.equal(h.location.searchParams.get('metric'), 'pm25');
  assert.match(h.element('stationStatus').textContent, /均有效 2 条/);
  assert.match(h.element('stationStats').children[0].children[1].textContent, /共同小时均值 15\.00/);
  assert.match(h.element('stationStats').children[1].children[1].textContent, /共同小时均值 20\.00/);
  const option = h.charts.get('stationChart');
  assert.equal(option.xAxis.data.length, 168);
  assert.equal(option.xAxis.data[1], time('01'));
  assert.equal(option.series[0].connectNulls, false);
  assert.deepEqual(Array.from(option.series[0].data.slice(0, 4)), [10, null, null, 30]);
  assert.deepEqual(Array.from(option.series[1].data.slice(0, 4)), [14, null, 5, null]);
  h.element('stationExport').onclick();
  const {blob, downloaded} = h.download();
  assert.match(downloaded, /110000_both_pm25_2026-11-28_2026-12-04\.csv/);
  const csv = await blob.text();
  assert.equal(csv.trim().split('\r\n').length, 9);
  assert.ok(!csv.includes(time('01')) && !csv.includes('2026-11-27'));
  assert.ok(csv.includes('"' + time('02') + '",,"µg/m³"'));
  h.element('stationFrom').value = '2026-12-03';
  h.element('stationFrom').onchange();
  h.element('stationTo').value = '2026-11-30';
  h.element('stationTo').onchange();
  assert.equal(h.element('stationExport').disabled, true);
  await explorer.open('unlisted', 'pm25', false, '2026-11-28', '2026-12-04');
  assert.match(h.element('stationStatus').textContent, /未收录所选站点/);
  assert.equal(h.element('stationScope').value, 'both');
}

async function cityRace() {
  const h = harness('http://127.0.0.1:5001/city?code=110000');
  const pool = new Map();
  const codes = ['110000', '410100', '610100'];
  const data = code => ({city: {province_name: code}, series: [{t: '2026-12-04 23:00:00', aqi: 20}]});
  h.context.getJSON = url => url === '/api/overview'
    ? Promise.resolve({cities: codes.map(code => ({code, name: code, province: code}))})
    : new Promise(resolve => pool.set(url.split('/').at(-1), resolve));
  run(h.context, 'page-city.js');
  await new Promise(resolve => setImmediate(resolve));
  pool.get(codes[0])(data(codes[0]));
  await new Promise(resolve => setImmediate(resolve));
  const select = h.element('citySelect');
  select.value = codes[1]; const slow = select.onchange();
  select.value = codes[2]; const fast = select.onchange();
  pool.get(codes[2])(data(codes[2])); await fast;
  pool.get(codes[1])(data(codes[1])); await slow;
  assert.equal(h.window.atlasCityContext().city_code, codes[2]);
  assert.equal(h.element('cityMeta').textContent, '');
  assert.equal(h.charts.get('weatherChart').dataZoom[1].id, 'weather-window');
  h.element('btnExport').onclick();
  assert.equal(h.location.pathname.split('/').at(-1), '610100.csv');
}

function localSpeech() {
  const native = {voiceURI: 'local', name: '普通话', lang: 'zh-CN', localService: true, default: true};
  const remote = {voiceURI: 'remote', name: '远程音色', lang: 'zh-CN', localService: false, default: false};
  let utterance, cancelCount = 0, active = false, feedback = '';
  const h = harness('http://127.0.0.1:5001/', {
    SpeechSynthesisUtterance: function (text) { this.text = text; },
    speechSynthesis: {getVoices: () => [remote, native], speak: item => { utterance = item; }, cancel: () => { cancelCount++; }},
  });
  run(h.context, 'guide-voice.js');
  const voice = h.window.atlasVoice, button = h.element('play');
  button.textContent = '试听';
  voice.configure('local', 'bright');
  voice.play('2026-11-12 08:05，AQI ≥ 100。PM₂.₅ 20 µg/m³，CO 1 mg/m³。隔日 23 时，共 24 小时，有效 80%。', button,
    {onSpeaking: value => { active = value; }, onFeedback: value => { feedback = value; }});
  assert.equal(utterance.voice.voiceURI, 'local');
  assert.equal(utterance.rate, 1.12);
  assert.match(utterance.text, /2026年11月12日上午8点5分.*空气质量指数达到或超过100.*细颗粒物 20 微克每立方米.*一氧化碳 1 毫克每立方米.*23点.*24 小时.*百分之80/);
  utterance.onstart(); assert.equal(active, true);
  assert.equal(button.textContent, '停止播报');
  assert.equal(JSON.parse(h.stored.get('aq-atlas-voice-v1')).pace, 'bright');
  voice.play('试听', button);
  assert.equal(active, false);
  assert.equal(button.textContent, '试听');
  assert.equal(cancelCount, 1);
  h.window.speechSynthesis.getVoices = () => [remote];
  voice.play('试听', button, {onFeedback: value => { feedback = value; }});
  assert.match(feedback, /没有可用的本地中文音色/);
}

function deskPet() {
  const store = new Map();
  const sessionStorage = {getItem: key => store.get(key), setItem: (key, value) => store.set(key, value), removeItem: key => store.delete(key)};
  function start(width, height) {
    const handlers = {}, space = {clientWidth: width, clientHeight: height};
    const style = {removeProperty(name) { delete this[name]; }};
    const classes = new Set(), windowEvents = {}, emitted = [];
    const pet = {style, offsetWidth: 100, offsetHeight: 110, setPointerCapture() {},
      get offsetLeft() { return style.inset ? parseFloat(style.inset.split(' ')[3]) : space.clientWidth - this.offsetWidth; },
      get offsetTop() { return style.inset ? parseFloat(style.inset) : space.clientHeight - this.offsetHeight; },
      classList: {add: key => classes.add(key), remove: key => classes.delete(key)},
      addEventListener: (type, fn) => { handlers[type] = fn; },
      dispatchEvent: event => emitted.push(event.type)};
    const context = vm.createContext({document: {getElementById: id => id === 'mascotLaunch' ? pet : space}, sessionStorage,
      Event, window: {addEventListener: (type, fn) => { windowEvents[type] = fn; }}});
    run(context, 'desk-pet.js');
    const send = (type, next = {}) => {
      const event = {isPrimary: true, button: 0, pointerId: 1, pointerType: 'mouse', detail: 1, clientX: 750, clientY: 555,
        preventDefault() { this.prevented = true; }, stopImmediatePropagation() { this.stopped = true; }, ...next};
      handlers[type](event);
      return event;
    };
    return {pet, send, classes, space, windowEvents, emitted};
  }
  const {pet, send, classes} = start(800, 600);
  assert.equal(pet.offsetLeft, 700);
  send('pointerdown');
  send('pointermove', {clientX: 747, clientY: 552});
  send('pointerup');
  assert.ok(!send('click').stopped && pet.offsetLeft === 700);
  send('pointerdown');
  send('pointermove', {clientX: 400, clientY: 400});
  assert.ok(classes.has('is-dragging'));
  send('pointerup');
  assert.ok(!classes.has('is-dragging') && send('click').stopped);
  assert.equal(pet.offsetLeft, 350);
  assert.equal(pet.offsetTop, 335);
  const narrow = start(370, 710);
  assert.equal(narrow.pet.offsetLeft, 135);
  narrow.send('pointerdown', {pointerType: 'touch'});
  narrow.send('pointermove', {pointerType: 'touch', clientX: 742});
  assert.ok(!narrow.classes.has('is-dragging'));
  narrow.send('pointermove', {pointerType: 'touch', clientX: -1500, clientY: 1500});
  narrow.send('pointercancel', {pointerType: 'touch'});
  assert.equal(narrow.pet.offsetLeft, 0);
  assert.equal(narrow.pet.offsetTop, 600);
  assert.ok(!narrow.send('click', {pointerType: '', detail: 0}).stopped);
  narrow.space.clientHeight = 420;
  narrow.windowEvents.resize();
  assert.equal(narrow.pet.offsetTop, 310);
  assert.ok(narrow.send('keydown', {key: 'ArrowRight'}).prevented);
  assert.equal(narrow.pet.offsetLeft, 24);
  narrow.send('keydown', {key: 'Home'});
  assert.equal(narrow.pet.offsetLeft, 270);
  assert.equal(narrow.emitted.filter(type => type === 'atlas:pet-position').length, 5);
  assert.equal(store.size, 0);
}

(async () => {
  await stationFilters(); console.log('PASS station filter, gaps, retry and CSV');
  await cityRace(); console.log('PASS latest city response owns the chart and export');
  localSpeech(); console.log('PASS local-only voice, phrasing, preferences and stop');
  deskPet(); console.log('PASS desk pet drag, click guard, keyboard, bounds and session position');
})().catch(err => { console.error(err); process.exitCode = 1; });
