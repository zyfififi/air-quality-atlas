/* 页面脚本冒烟测试：用桩替掉 DOM 与 ECharts，喂养真实接口数据，验证脚本不抛错、图表配置可用。
 * 用法：node smoke.js <页面名> <数据json 或 -（标准输入）> <页面脚本> [common.js] [page-report.js]
 */
const fs = require('fs');
const vm = require('vm');

const page = process.argv[2];
const dataPath = process.argv[3];
const pagePath = process.argv[4];
const commonPath = process.argv[5] || '';
const reportPath = process.argv[6] || '';
const API_DATA = JSON.parse(fs.readFileSync(dataPath === '-' ? 0 : dataPath, 'utf8'));

const options = [], elements = new Map(), charts = new Map();
const reportCharts = { index: ['monthlyChart'], episodes: ['episodeHoursChart', 'responseChart'],
  region: ['balanceChart'], city: [], clusters: [] };
const allReportCharts = Object.values(reportCharts).flat();
function makeChart(id) {
  const chart = {
    id, listeners: {}, raw: {}, opt: {}, lastAction: null,
    setOption(opt, replace) {
      const copy = JSON.parse(JSON.stringify(opt, (k, v) => (v === undefined ? null : v)));
      options.push({id, opt: copy});
      this.opt = replace === true ? copy : {...this.opt, ...copy};
      this.raw = replace === true ? opt : {...this.raw, ...opt};
    },
    on(event, query, fn) { this.listeners[event] = fn || query; },
    off(event) { delete this.listeners[event]; },
    getOption() { return this.opt; },
    getWidth() { return 940; }, getHeight() { return 650; },
    dispatchAction(action) {
      this.lastAction = action;
      if (action.type === 'dataZoom') {
        const z = this.opt.dataZoom[0];
        const {min, max} = this.opt.xAxis;
        z.start = action.start ?? (action.startValue - min) / (max - min) * 100;
        z.end = action.end ?? (action.endValue - min) / (max - min) * 100;
        z.startValue = action.startValue ?? Math.round(min + (max - min) * z.start / 100);
        z.endValue = action.endValue ?? Math.round(min + (max - min) * z.end / 100);
        this.listeners.datazoom?.(action);
      }
    },
    resize() {},
  };
  charts.set(id, chart);
  return chart;
}

function el(id) {
  return {
    id, innerHTML: '', textContent: '', value: '', hidden: false, disabled: false,
    clientWidth: 940, scrollWidth: 940, scrollLeft: 0, checked: false, selectedOptions: [], listeners: {},
    classList: { add() {}, remove() {}, toggle() {} },
    addEventListener(type, listener) { this.listeners[type] = listener; },
    insertAdjacentHTML() {}, appendChild() {}, setAttribute() {}, scrollIntoView() {},
    getBoundingClientRect: () => ({left: 25, top: 80}),
    querySelectorAll: () => [],
    querySelector: () => el('sub'),
    style: {setProperty() {}},
  };
}

global.document = {
  getElementById: (id) => {
    if (allReportCharts.includes(id) && !reportCharts[page].includes(id)) return null;
    if (id === 'responseStatus' && page !== 'episodes') return null;
    if (!elements.has(id)) elements.set(id, el(id));
    return elements.get(id);
  },
  querySelector: (id) => document.getElementById(id),
  createElement: (tag) => el(tag),
  querySelectorAll: () => [],
  addEventListener() {},
};
global.window = { addEventListener() {}, location: { search: '', href: '' },
  matchMedia: query => ({matches: !query.includes('reduced') && !query.startsWith('(max-width'), addEventListener() {}}) };
global.location = { search: '', href: '', replace() {} };
global.history = { replaceState() {} };
global.navigator = { userAgent: 'node' };
global.echarts = {
  init: (node) => makeChart(node && node.id ? node.id : 'chart'),
  registerMap() {},
};
global.fetch = () => Promise.resolve({ ok: true, json: () => Promise.resolve({}) });

if (commonPath) {
  try {
    vm.runInThisContext(fs.readFileSync(commonPath, 'utf8'), { filename: commonPath });
  } catch (e) {
    console.log('提示：common.js 在桩环境报错，可忽略：' + e.message);
  }
}

// common.js 里也有 getJSON，覆盖后要重新装回桩
global.getJSON = (url) => Promise.resolve(API_DATA[url] || API_DATA.default || {});

try {
  vm.runInThisContext(fs.readFileSync(pagePath, 'utf8'), { filename: pagePath });
  if (reportPath) vm.runInThisContext(fs.readFileSync(reportPath, 'utf8'), { filename: reportPath });
} catch (err) {
  console.log('FAIL 页面脚本执行抛错：' + err.message);
  process.exit(1);
}

setTimeout(async () => {
  let bad = 0;
  const check = (condition, message) => { if (!condition) { bad++; console.log('FAIL ' + message); } };
  const get = id => document.getElementById(id);
  const expected = {index: 2, city: 3, episodes: 2, clusters: 4, region: 4}[page] +
    (reportPath ? reportCharts[page].length : 0);
  if (new Set(options.map(o => o.id)).size !== expected) {
    console.log('FAIL 图表未全部生成：' + options.map(o => o.id));
    process.exit(1);
  }
  if (page === 'index') {
    const map = charts.get('mapChart'), rank = charts.get('rankChart');
    const series = rank.opt.series[0];
    const wheel = get('mapChart').listeners.wheel;
    const delta = (deltaY) => {
      let caught = false;
      wheel({deltaY, deltaX: 0, deltaMode: 0, clientX: 225, clientY: 380, preventDefault() { caught = true; }});
      return caught;
    };
    check(map.opt.series[0].type === 'effectScatter' && map.opt.series[0].showEffectOn === 'render', '气泡应在地图可见时展示持续波纹');
    check(map.raw.tooltip.formatter({data: map.opt.series[0].data[0]}).includes('AQI 159'), '地图提示应读取实际 AQI');
    check(!delta(120), '地图初始位置向下滚动应继续页面');
    check(delta(-120) && map.lastAction.zoom > 1 && map.lastAction.originX === 200 && !get('mapReset').disabled,
      '滚轮应以鼠标位置放大城市图并启用复位');
    get('mapReset').onclick();
    check(map.opt.geo.zoom === 1 && get('mapReset').disabled, '城市图应恢复初始缩放');
    check(series.type === 'custom' && series.data.length === 10 && series.data[0].value[0] === 159,
      '棒棒糖图应显示真实排序的前十城，最高 AQI 159');
    rank.listeners.click?.({data: series.data[0]});
    check(location.href === '/city?code=' + series.data[0].code, '排名图支持城市下钻');
    get('btnProv').onclick();
    check(delta(-120) && map.lastAction.componentType === 'series' && !get('mapReset').disabled, '省份图同样支持滚轮');
    get('mapReset').onclick();
    check(map.opt.series[0].zoom === 1 && get('mapReset').disabled, '省份图应恢复初始缩放');
    get('provinceSelect').value = '四川省';
    get('provinceSelect').onchange();
    check(rank.opt.series[0].data.length === 1 && rank.opt.series[0].data[0].code === '510100' && !get('backBar').hidden,
      '选中省份后排名图和明细只显示对应入选城市');
    get('btnBack').onclick();
    check(rank.opt.series[0].data.length === 10 && get('backBar').hidden, '返回后应恢复全部城市');
  }
  if (page === 'episodes') {
    const val = id => String(get(id).textContent);
    const source = API_DATA['/api/episodes?threshold=100&limit=2000&scope=city'].items;
    const timeline = charts.get('timelineChart');
    const peak = charts.get('peakChart');
    const {min, max} = timeline.opt.xAxis;
    const at = text => new Date(text).toISOString().slice(0, 19).replace('T', ' ');
    const checkRange = (from, to, label) => {
      const chosen = source.filter(e => e.start >= at(from) && e.start <= at(to));
      const top = Math.max(...chosen.map(e => e.peak));
      check(val('cSeg') === String(chosen.length) && val('cPeak') === String(top) &&
        peak.opt.series[0].data.at(-1)?.value === top &&
        get('#epiTable tbody').innerHTML.match(/<tr>/g)?.length === Math.min(chosen.length, 120), label);
    };
    check(val('cSeg') === '337', '城市 AQI >100 应有 337 段');
    check(timeline.opt.useUTC && timeline.opt.dataZoom[0].height >= 40 && timeline.opt.dataZoom[0].xAxisIndex === 0,
      '时间探索应使用清晰的横向滑块和固定的时间解释');
    timeline.dispatchAction({type: 'dataZoom', start: 20, end: 65});
    checkRange(Math.round(min + (max - min) * .20), Math.round(min + (max - min) * .65), '拖动时间滑块应联动统计、峰值和明细');
    get('timelineRecent').onclick();
    checkRange(max - 7 * 86400000, max, '末 7 天应按北京时间起始时刻筛选');
    get('timelineReset').onclick();
    check(val('cSeg') === '337' && get('timelineReset').disabled, '全部时段应恢复原有统计');
    document.getElementById('btn200').onclick();
    await Promise.resolve();
    check(val('cSeg') === '37', '城市 AQI >200 应有 37 段');
    const scope = document.getElementById('epiScope');
    scope.value = 'station';
    await scope.onchange();
    check(val('cSeg') === '77', '站点 AQI >200 应有 77 段');
    get('btn100').onclick();
    await Promise.resolve();
    check(val('cSeg') === '940', '站点 AQI >100 应有 940 段');
    if (reportPath) {
      const caseContent = document.getElementById('responseContent');
      const caseStatus = document.getElementById('responseStatus');
      const filter = document.getElementById('cityFilter');
      const changeCity = (code, name) => {
        filter.value = code;
        filter.selectedOptions = [{textContent: name}];
        filter.listeners.change();
      };
      check(!caseContent.hidden && caseStatus.hidden, '全部城市应保留已核验的预警案例');
      changeCity('410100', '郑州');
      check(caseContent.hidden && !caseStatus.hidden && caseStatus.textContent.includes('郑州'), '郑州不能显示北京案例');
      changeCity('110000', '北京');
      check(!caseContent.hidden && caseStatus.hidden, '切换到北京后应恢复案例');
      changeCity('', '全部城市');
      check(!caseContent.hidden && options.filter(o => o.id === 'responseChart').length === 1, '返回全部城市应复用案例图表');
    }
  }
  if (page === 'clusters') {
    const hourChart = charts.get('hourChart');
    const heatmap = hourChart.opt.series[0];
    check(heatmap.type === 'heatmap' && heatmap.data.length === 96 &&
      heatmap.data.reduce((sum, d) => sum + d[3], 0) === 47766, '热力图应保留全量 4×24 统计、47,766 条样本');
    check(Array.from({length: 24}, (_, hour) => heatmap.data.filter(d => d[0] === hour).reduce((sum, d) => sum + d[2], 0))
      .every(n => Math.abs(n - 100) <= .21), '热力图每小时占比之和应约为 100%');
    const labels = get('clusterShowValues'), scroll = get('hourScroll');
    check(!labels.disabled && !heatmap.label.show, '热力图可切换数值，默认不显示');
    labels.checked = true;
    scroll.scrollWidth = 1280;
    labels.listeners.change();
    const enabled = hourChart.raw.series[0];
    check(enabled.label.show && enabled.data.every(value => enabled.label.formatter({value}).endsWith(`|${value[2].toFixed(1)}%}`)),
      '热力图数值应逐格显示原占比，精确到一位小数');
    check(JSON.stringify(enabled.data) === JSON.stringify(heatmap.data), '标签切换不应改变统计结果');
    check(scroll.tabIndex === 0 && !get('hourScrollTip').hidden, '超出宽度时应支持局部滚动并提示');
    scroll.clientWidth = 315;
    scroll.scrollLeft = 200;
    const tip = hourChart.raw.tooltip.position([510, 130], null, null, null, {contentSize: [170, 48], viewSize: [1280, 306]});
    check(tip[0] >= 200 && tip[0] + 170 <= 515, '热力图悬浮提示应留在局部滚动的可见范围内');
    labels.checked = false;
    labels.listeners.change();
    check(!hourChart.opt.series[0].label.show && scroll.scrollLeft === 0 && get('hourScrollTip').hidden, '关闭数值恢复紧凑热力图');
  }
  if (page === 'city') {
    const weather = charts.get('weatherChart').opt;
    check(weather.series.length === 3 && weather.dataZoom.some(z => z.type === 'slider' && z.brushSelect && z.height >= 36),
      '同期气象应保留三条曲线和独立的宽幅时间滑块');
  }
  options.forEach((o) => {
    (o.opt.series || []).forEach((s) => {
      if (['scatter', 'effectScatter'].includes(s.type) && Array.isArray(s.data)) {
        const missing = s.data.filter((d) => typeof d.symbolSize !== 'number' || !isFinite(d.symbolSize));
        if (missing.length) {
          bad++;
          console.log('FAIL ' + o.id + ' 有 ' + missing.length + ' 个气泡的 symbolSize 不合法');
        }
      }
      if (s.type === 'bar' && Array.isArray(s.data)) {
        const nulls = s.data.filter((v) => v === null || (typeof v === 'object' && v && v.value === undefined));
        if (nulls.length) {
          bad++;
          console.log('FAIL ' + o.id + ' 柱状数据里有空值 ' + nulls.length + ' 个');
        }
      }
    });
  });
  const ids = [...new Set(options.map(o => o.id))];
  const scatter = options
    .flatMap((o) => (o.opt.series || []).filter((s) => s.type === 'scatter'))
    .map((s) => s.data.length);
  console.log(
    (bad ? 'FAIL' : 'PASS') + ' 页面=' + page + ' 图表=' + ids.length + '（' + ids.join(',') + '）' +
    (scatter.length ? ' 气泡数=' + scatter.join('/') : '')
  );
  process.exit(bad ? 1 : 0);
}, 400);
