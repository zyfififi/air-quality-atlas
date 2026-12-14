/* One city's frozen station hours. The chart and CSV share exactly the same filter. */
window.makeStationExplorer = function () {
  const $ = id => document.getElementById(id);
  const panel = $('stationExplore'), title = $('stationViewTitle'), status = $('stationStatus');
  const controls = $('stationControls'), display = $('stationDisplay'), retry = $('stationRetry');
  const scope = $('stationScope'), metric = $('stationMetric'), from = $('stationFrom'), to = $('stationTo');
  const exportButton = $('stationExport');
  const colors = ['#117b70', '#b8622d'];
  let city = '', snapshot = null, pending = null, request = 0, chart = null, view = null;
  let wanted = {station: 'both', metric: 'aqi', first: '', last: ''};

  function option(value, text) {
    const el = document.createElement('option');
    el.value = value;
    el.textContent = text;
    return el;
  }

  metric.replaceChildren(...POLLUTANTS.map(p => option(p.key, p.label)));

  function showMessage(text, failed = false) {
    status.textContent = text;
    retry.hidden = !failed;
  }

  function setCity(code) {
    city = code;
    request++;
    pending = snapshot = view = null;
    wanted = {station: 'both', metric: 'aqi', first: '', last: ''};
    panel.hidden = controls.hidden = display.hidden = true;
    panel.removeAttribute('aria-busy');
    title.textContent = '站点曲线';
    exportButton.disabled = true;
  }

  function applySelection() {
    const valid = value => {
      if (!/^\d{4}-\d{2}-\d{2}$/.test(value) || value < from.min || value > to.max) return false;
      const day = new Date(value + 'T00:00:00Z');
      return Number.isFinite(day.getTime()) && day.toISOString().slice(0, 10) === value;
    };
    if (wanted.first || wanted.last || !from.value || !to.value) {
      const useRange = valid(wanted.first) && valid(wanted.last) && wanted.first <= wanted.last;
      from.value = useRange ? wanted.first : from.min;
      to.value = useRange ? wanted.last : to.max;
    }
    metric.value = wanted.metric;
    const known = wanted.station === 'both' || snapshot.stations.some(s => s.code === wanted.station);
    scope.value = known ? wanted.station : 'both';
    render();
    if (!known && view) status.textContent += ' · 未收录所选站点，已切换为同城对比';
  }

  async function open(station = 'both', selectedMetric = null, focus = true, first = '', last = '') {
    if (!city) return;
    panel.hidden = false;
    wanted = {station, first, last, metric: POLLUTANTS.some(p => p.key === selectedMetric) ? selectedMetric : snapshot ? metric.value || 'aqi' : 'aqi'};
    if (focus) title.focus();
    if (snapshot) {
      applySelection();
      return;
    }
    showMessage('正在读取站点小时明细…');
    panel.setAttribute('aria-busy', 'true');
    if (pending) return;
    const id = ++request;
    pending = getJSON('/api/city/' + encodeURIComponent(city) + '/stations');
    try {
      const data = await pending;
      if (id !== request) return;
      if (data.city_code !== city || !Array.isArray(data.stations) || !data.stations.length) throw new Error('station snapshot unavailable');
      snapshot = data;
      scope.replaceChildren(option('both', '对比两站'), ...snapshot.stations.map(s => option(s.code, s.name)));
      from.min = to.min = snapshot.start.slice(0, 10);
      from.max = to.max = snapshot.end.slice(0, 10);
      from.value = '';
      to.value = '';
      controls.hidden = false;
      applySelection();
    } catch (_) {
      if (id === request) showMessage('站点明细读取失败，可以重试。', true);
    } finally {
      if (id === request) {
        pending = null;
        panel.removeAttribute('aria-busy');
      }
    }
  }

  function utcDaysBefore(day, count) {
    const date = new Date(day + 'T00:00:00Z');
    date.setUTCDate(date.getUTCDate() - count);
    return date.toISOString().slice(0, 10);
  }

  function render() {
    if (!snapshot) return;
    view = null;
    exportButton.disabled = true;
    const first = from.value, last = to.value;
    if (!first || !last || first > last || first < from.min || last > to.max) {
      display.hidden = true;
      showMessage('请在站点覆盖期内选择起止日期，起始日期不能晚于结束日期。');
      return;
    }
    const meta = POLLUTANTS.find(p => p.key === metric.value) || POLLUTANTS[0];
    const selected = snapshot.stations.filter(s => scope.value === 'both' || s.code === scope.value);
    const stations = selected.map(s => ({...s, series: s.series.filter(p => p.t.slice(0, 10) >= first && p.t.slice(0, 10) <= last)}));
    if (!stations.length || !stations.some(s => s.series.length)) {
      display.hidden = true;
      showMessage('所选范围没有站点记录。');
      return;
    }
    const points = stations.map(s => new Map(s.series.map(p => [p.t, p[meta.key]])));
    // Enumerate the selected clock hours so an absent row also leaves a gap, not a shortened axis.
    const hour = 3600000;
    const dayStart = Date.parse(first + 'T00:00:00Z');
    const size = (Date.parse(last + 'T00:00:00Z') - dayStart) / hour + 24;
    const times = Array.from({length: size}, (_, n) => new Date(dayStart + n * hour).toISOString().slice(0, 19).replace('T', ' '));
    const common = stations.length === 2 ? times.filter(t => points.every(p => p.get(t) != null)) : null;
    view = {stations, meta, first, last};
    display.hidden = false;
    title.textContent = stations.length === 2 ? '同城两站 · 同小时对比' : stations[0].name + ' · 小时观测';
    showMessage(`${first} 至 ${last} · 缺测不连线${common === null ? '' : ` · 双站同小时均有效 ${fmt(common.length)} 条`}`);
    const stats = stations.map((s, index) => {
      const box = document.createElement('div');
      box.className = 'station-stat';
      box.style.setProperty('--station-color', colors[index]);
      const name = document.createElement('strong');
      name.textContent = s.name;
      const values = s.series.map(p => p[meta.key]).filter(v => v != null);
      const averageValues = common === null ? values : common.map(t => points[index].get(t));
      const description = document.createElement('span');
      description.textContent = `${meta.label} 有效 ${fmt(values.length)} / ${fmt(s.series.length)} 小时` + (averageValues.length
        ? ` · ${common === null ? '' : '共同小时'}均值 ${fmt(averageValues.reduce((a, b) => a + b, 0) / averageValues.length, 2)}${meta.unit ? ' ' + meta.unit : ''}`
        : common === null ? ' · 暂无有效值' : ' · 无共同有效小时，不能比较均值');
      box.append(name, description);
      return box;
    });
    $('stationStats').replaceChildren(...stats);
    chart ||= echarts.init($('stationChart'));
    chart.resize();
    const narrow = window.matchMedia('(max-width: 540px)').matches;
    chart.setOption({
      animation: !window.matchMedia('(prefers-reduced-motion: reduce)').matches,
      color: colors,
      tooltip: {trigger: 'axis', confine: true, valueFormatter: v => v == null ? '缺测' : fmt(v) + (meta.unit ? ' ' + meta.unit : '')},
      legend: {top: 0, right: narrow ? 4 : 14, data: stations.map(s => s.name)},
      grid: {left: narrow ? 46 : 64, right: narrow ? 12 : 28, top: 51, bottom: 65},
      xAxis: {type: 'category', data: times, axisLabel: {hideOverlap: true, formatter: v => v.slice(5, 16)}},
      yAxis: {type: 'value', name: meta.unit || meta.label},
      dataZoom: [{type: 'inside', zoomOnMouseWheel: 'ctrl', moveOnMouseMove: false}, {type: 'slider', height: 24, bottom: 7}],
      series: stations.map((s, i) => ({name: s.name, type: 'line', showSymbol: false, connectNulls: false,
        lineStyle: {width: 1.7, type: i === 0 ? 'solid' : 'dashed'}, data: times.map(t => points[i].get(t) ?? null)})),
    }, true);
    exportButton.disabled = false;
    const url = new URL(location.href);
    url.searchParams.set('station', scope.value);
    url.searchParams.set('from', first);
    url.searchParams.set('to', last);
    if (meta.key !== 'aqi') url.searchParams.set('metric', meta.key);
    else url.searchParams.delete('metric');
    history.replaceState(null, '', url);
  }

  function csvCell(value) {
    if (value == null) return '';
    if (typeof value === 'number') return String(value);
    // Text fields are labels/times, not spreadsheet formulas.
    const text = String(value).replace(/^[=+\-@\t\r]/, c => "'" + c);
    return '"' + text.replaceAll('"', '""') + '"';
  }

  exportButton.onclick = () => {
    if (!view) return;
    const {stations, meta, first, last} = view;
    const rows = [['城市编码', '站点编码', '站点名称', '观测时刻', meta.label, '单位']];
    for (const s of stations) for (const p of s.series) rows.push([city, s.code, s.name, p.t, p[meta.key], meta.unit]);
    const blob = new Blob(['\ufeff', rows.map(row => row.map(csvCell).join(',')).join('\r\n'), '\r\n'], {type: 'text/csv;charset=utf-8'});
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    link.download = `${city}_${scope.value}_${meta.key}_${first}_${last}.csv`;
    document.body.append(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  };
  [scope, metric, from, to].forEach(el => { el.onchange = render; });
  $('stationReset').onclick = () => { from.value = from.min; to.value = to.max; render(); };
  $('stationRecent').onclick = () => {
    const recent = utcDaysBefore(to.max, 6);
    from.value = recent < from.min ? from.min : recent;
    to.value = to.max;
    render();
  };
  retry.onclick = () => open(wanted.station, wanted.metric, false, wanted.first, wanted.last);
  window.addEventListener('resize', () => { if (!panel.hidden && !display.hidden) chart?.resize(); });
  return {setCity, open, context: () => view ? {station: scope.value, station_metric: view.meta.key,
    station_from: view.first, station_to: view.last} : {}};
};
