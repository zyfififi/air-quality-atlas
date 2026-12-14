/* 公共工具：取数、等级配色、状态栏 */
const LEVEL_COLOR = { 1: '#2eb872', 2: '#a8d04a', 3: '#f2c14e', 4: '#ef8f3e', 5: '#d64545', 6: '#8c2f39' };
const LEVEL_TEXT = { 1: '优', 2: '良', 3: '轻度污染', 4: '中度污染', 5: '重度污染', 6: '严重污染' };
const POLLUTANTS = [
  { key: 'aqi', label: 'AQI', unit: '' },
  { key: 'pm25', label: 'PM2.5', unit: 'µg/m³' },
  { key: 'pm10', label: 'PM10', unit: 'µg/m³' },
  { key: 'so2', label: 'SO₂', unit: 'µg/m³' },
  { key: 'no2', label: 'NO₂', unit: 'µg/m³' },
  { key: 'o3', label: 'O₃', unit: 'µg/m³' },
  { key: 'co', label: 'CO', unit: 'mg/m³' }
];

function atlasRoot() { return document.body?.dataset?.atlasRoot || ''; }

function atlasPath(route) {
  if (!atlasRoot() || !route.startsWith('/') || route.startsWith('//')) return route;
  const url = new URL(route, 'https://atlas.invalid');
  const page = url.pathname.slice(1);
  return atlasRoot() + (page ? page + '/' : '') + url.search + url.hash;
}

function snapshotPath(route) {
  const url = new URL(route, 'https://atlas.invalid');
  const resource = url.pathname.slice(5);
  if (/^city\/\d{6}(?:\/stations)?$/.test(resource) ||
      ['meta', 'overview', 'provinces', 'clusters', 'regions', 'report'].includes(resource)) return resource;
  const threshold = url.searchParams.get('threshold') ?? '100';
  const scope = url.searchParams.get('scope') ?? 'city';
  if (resource === 'episodes' && ['100', '200'].includes(threshold) && ['city', 'station'].includes(scope)) {
    return `episodes/${scope}-${threshold}`;
  }
  throw new Error('Unknown public snapshot: ' + resource);
}

async function getJSON(url, signal) {
  const root = atlasRoot();
  const resource = root ? root + 'snapshot/' + snapshotPath(url) + '.json' : url;
  const resp = await fetch(resource, { cache: root ? 'default' : 'no-store', signal });
  if (!resp.ok) throw new Error(url + ' -> ' + resp.status);
  return resp.json();
}

function levelColor(level) { return LEVEL_COLOR[level] || '#9aa5b1'; }
function levelText(level) { return LEVEL_TEXT[level] || '无数据'; }

function fmt(v, digits) {
  if (v === null || v === undefined || v === '') return '—';
  const n = Number(v);
  if (!isFinite(n)) return v;
  return digits === undefined ? n.toLocaleString() : n.toFixed(digits);
}

function fmtTime(t) {
  if (!t) return '—';
  return String(t).replace('T', ' ').slice(0, 16);
}

function tagFor(level) {
  const cls = level >= 5 ? 'bad' : (level === 4 ? 'warn' : (level === 3 ? 'warn' : 'ok'));
  return '<span class="tag ' + cls + '">' + levelText(level) + '</span>';
}

function setStatus(text, ok) {
  const dot = document.querySelector('#statusBox .dot');
  const label = document.getElementById('statusText');
  if (dot) dot.className = 'dot ' + (ok ? 'ok' : 'bad');
  if (label) label.textContent = text;
}

async function bootMeta() {
  try {
    const m = await getJSON('/api/meta');
    const source = atlasRoot() || m.source === 'mysql' ? '数据已加载' : '本地快照';
    setStatus(source, true);
    const foot = document.getElementById('footMeta');
    if (foot) {
      foot.textContent = '批次 ' + (m.batch_id || '—') +
        ' · 城市 ' + m.cities + ' · 站点 ' + m.stations +
        ' · 城市小时 ' + fmt(m.recent.rows) + ' 行（' + fmtTime(m.recent.start) + ' — ' + fmtTime(m.recent.end) + '）' +
        ' · 历史快照 ' + fmt(m.history.rows) + ' 行';
    }
    const cityStat = document.getElementById('pathCityStat');
    const clusterStat = document.getElementById('pathClusterStat');
    if (cityStat) cityStat.textContent = fmt(m.recent.rows);
    if (clusterStat) clusterStat.textContent = fmt(m.model?.n_model_rows);
    return m;
  } catch (err) {
    setStatus('元信息读取失败', false);
    console.error(err);
    return null;
  }
}

document.addEventListener('DOMContentLoaded', bootMeta);

function openDataMethod() {
  if (location.hash === '#data-method') {
    const details = document.getElementById('data-method');
    if (details) details.open = true;
  }
}
document.addEventListener('DOMContentLoaded', openDataMethod);
window.addEventListener('hashchange', openDataMethod);
