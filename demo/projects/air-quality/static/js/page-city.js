/* 城市详情页 */
(function () {
  const seriesChart = echarts.init(document.getElementById('seriesChart'));
  const levelChart = echarts.init(document.getElementById('levelChart'));
  const weatherChart = echarts.init(document.getElementById('weatherChart'));
  const select = document.getElementById('citySelect');
  const metricBox = document.getElementById('metricButtons');
  const content = document.getElementById('cityContent');
  const cityMeta = document.getElementById('cityMeta');
  const retry = document.getElementById('btnCityRetry');
  const exportButton = document.getElementById('btnExport');
  const compareButton = document.getElementById('btnCompareStations');
  const stationExplorer = window.makeStationExplorer?.();

  const params = new URLSearchParams(location.search);
  let currentCode = params.get('code') || '110000';
  let currentMetric = 'aqi';
  let cityData = null;
  let requestNo = 0;
  let loadedCode = '';
  let lastLoad = [];
  window.atlasCityContext = () => ({city_code: loadedCode, ...stationExplorer?.context()});

  function renderCards(d) {
    const s = d.series;
    const valid = s.filter(x => x.aqi != null).map(x => x.aqi);
    const stats = d.aqi_summary ?? {valid: valid.length, mean: valid.length ? valid.reduce((a, b) => a + b, 0) / valid.length : null,
      max: valid.length ? Math.max(...valid) : null, over100: valid.filter(aqi => aqi > 100).length};
    document.getElementById('cRows').textContent = stats.valid;
    document.getElementById('cAvg').textContent = fmt(stats.mean, 1);
    document.getElementById('cMax').textContent = fmt(stats.max, 0);
    document.getElementById('cBad').textContent = stats.over100;
    cityMeta.textContent = '';
  }

  function renderSeries() {
    const meta = POLLUTANTS.find(p => p.key === currentMetric) || POLLUTANTS[0];
    const xs = cityData.series.map(x => x.t);
    const ys = cityData.series.map(x => x[currentMetric]);
    seriesChart.setOption({
      tooltip: { trigger: 'axis', confine: true },
      grid: { left: 56, right: 24, top: 30, bottom: 70 },
      xAxis: { type: 'category', data: xs, axisLabel: { hideOverlap: true, formatter: v => v.slice(5, 16) } },
      yAxis: { type: 'value', name: meta.label + (meta.unit ? ' (' + meta.unit + ')' : '') },
      dataZoom: [{ type: 'inside', zoomOnMouseWheel: 'ctrl', moveOnMouseMove: false }, { type: 'slider', height: 22, bottom: 12 }],
      series: [{
        type: 'line', showSymbol: false, smooth: false, connectNulls: false,
        data: ys, lineStyle: { width: 1.6 }, itemStyle: { color: '#2f6fed' },
        areaStyle: { opacity: 0.08, color: '#2f6fed' }
      }]
    }, true);
  }

  function renderLevels() {
    const rows = cityData.levels || [];
    levelChart.setOption({
      tooltip: { trigger: 'item', confine: true, formatter: p => p.name + '：' + p.value + ' 小时（' + p.percent + '%）' },
      legend: { bottom: 0, icon: 'circle', textStyle: { fontSize: 11 } },
      series: [{
        type: 'pie', radius: ['39%', '61%'], center: ['50%', '45%'],
        data: rows.map(r => ({
          name: r.text || levelText(r.level), value: r.count,
          itemStyle: { color: levelColor(r.level) }
        })),
        labelLine: { length: 10, length2: 8 },
        label: { formatter: p => p.name + '\n' + fmt(p.percent, 1) + '%', alignTo: 'edge', edgeDistance: 5, fontSize: 11 }
      }]
    }, true);
  }

  function renderWeather() {
    const xs = cityData.series.map(x => x.t);
    const narrow = weatherChart.getWidth() < 540;
    const left = narrow ? 40 : 58;
    const right = narrow ? 37 : 56;
    weatherChart.setOption({
      animation: !window.matchMedia('(prefers-reduced-motion: reduce)').matches,
      color: ['#b75c25', '#127b6d', '#4265aa'],
      tooltip: { trigger: 'axis', confine: true },
      legend: { top: 2, textStyle: { fontSize: 12 } },
      grid: { left, right, top: 54, bottom: 86 },
      xAxis: { type: 'category', data: xs, axisLabel: { hideOverlap: true, formatter: v => v.slice(5, 16) } },
      yAxis: [
        { type: 'value', name: '气温/湿度', position: 'left' },
        { type: 'value', name: '风速', position: 'right', splitLine: { show: false } }
      ],
      dataZoom: [
        { type: 'inside', zoomOnMouseWheel: 'ctrl', moveOnMouseMove: false },
        { id: 'weather-window', type: 'slider', left, right, height: 38, bottom: 12,
          realtime: false, brushSelect: true, showDataShadow: false,
          labelFormatter: (_, time) => time.slice(5, 16),
          backgroundColor: '#f2f8f6', borderColor: '#bad7d0', fillerColor: 'rgba(48, 140, 124, .21)',
          handleSize: '94%', handleStyle: {color: '#12685b', borderColor: '#fff', borderWidth: 1.5},
          moveHandleSize: 10, moveHandleStyle: {color: '#468d81'} }
      ],
      series: [
        { name: '气温 ℃', type: 'line', showSymbol: false, data: cityData.series.map(x => x.temp) },
        { name: '湿度 %', type: 'line', showSymbol: false, data: cityData.series.map(x => x.rh) },
        { name: '风速 m/s', type: 'line', yAxisIndex: 1, showSymbol: false, data: cityData.series.map(x => x.ws) }
      ]
    }, true);
  }

  function renderStations() {
    const tbody = document.querySelector('#stationTable tbody');
    const rows = cityData.stations || [];
    compareButton.disabled = rows.length < 2;
    if (stationExplorer) {
      tbody.replaceChildren();
      if (!rows.length) {
        const tr = document.createElement('tr'), td = document.createElement('td');
        td.colSpan = 4; td.textContent = '该城市暂无站点数据';
        tr.append(td); tbody.append(tr);
      }
      for (const row of rows) {
        const tr = document.createElement('tr');
        const code = document.createElement('td'); code.textContent = row.code;
        const name = document.createElement('td');
        const button = document.createElement('button');
        button.type = 'button'; button.className = 'station-link'; button.textContent = row.name + ' ↗';
        button.setAttribute('aria-label', '查看' + row.name + '小时观测');
        button.setAttribute('aria-controls', 'stationExplore');
        button.onclick = () => stationExplorer.open(row.code);
        name.append(button);
        const n = document.createElement('td'); n.className = 'num'; n.textContent = fmt(row.rows);
        const aqi = document.createElement('td'); aqi.className = 'num'; aqi.textContent = fmt(row.aqi, 1);
        tr.append(code, name, n, aqi); tbody.append(tr);
      }
      return;
    }
    tbody.innerHTML = rows.length
      ? rows.map(s => '<tr><td>' + s.code + '</td><td>' + s.name + '</td><td class="num">' +
          fmt(s.rows) + '</td><td class="num">' + fmt(s.aqi, 1) + '</td></tr>').join('')
      : '<tr><td colspan="4" class="small">该城市暂无站点数据</td></tr>';
  }

  function buildMetricButtons() {
    metricBox.innerHTML = POLLUTANTS.map(p =>
      '<button data-key="' + p.key + '" class="' + (p.key === currentMetric ? 'primary' : '') + '">' + p.label + '</button>'
    ).join('');
    metricBox.querySelectorAll('button').forEach(btn => {
      btn.addEventListener('click', () => {
        currentMetric = btn.dataset.key;
        buildMetricButtons();
        renderSeries();
      });
    });
  }

  async function loadCity(code, station = null, metric = null, keepAnchor = false) {
    lastLoad = [code, station, metric, keepAnchor];
    const id = ++requestNo;
    currentCode = code;
    cityData = null;
    loadedCode = '';
    retry.hidden = true;
    exportButton.disabled = true;
    content.hidden = true;
    content.setAttribute('aria-busy', 'true');
    cityMeta.textContent = '正在读取城市观测…';
    stationExplorer?.setCity('');
    try {
      const data = await getJSON('/api/city/' + encodeURIComponent(code));
      if (id !== requestNo) return;
      if (!data?.series?.length) throw new Error('city data unavailable');
      cityData = data;
      loadedCode = code;
      content.hidden = false;
      content.setAttribute('aria-busy', 'false');
      renderCards(cityData);
      seriesChart.resize(); levelChart.resize(); weatherChart.resize();
      renderSeries();
      renderLevels();
      renderWeather();
      renderStations();
      exportButton.disabled = false;
      history.replaceState(null, '', atlasPath('/city?code=' + encodeURIComponent(code) + (keepAnchor ? location.hash || '' : '')));
      stationExplorer?.setCity(code);
      if (station) {
        await stationExplorer?.open(station, metric, false, params.get('from'), params.get('to'));
      }
      if (id === requestNo && location.hash === '#stations') document.getElementById('stations').scrollIntoView();
    } catch (_) {
      if (id !== requestNo) return;
      loadedCode = '';
      cityData = null;
      content.hidden = true;
      content.setAttribute('aria-busy', 'false');
      exportButton.disabled = true;
      cityMeta.textContent = '城市观测读取失败，请重试。';
      retry.hidden = false;
    }
  }

  compareButton.onclick = () => stationExplorer?.open('both');
  exportButton.onclick = () => {
    if (!loadedCode) return;
    if (!atlasRoot()) { location.href = '/api/export/city/' + encodeURIComponent(loadedCode) + '.csv'; return; }
    const fields = ['t', 'aqi', 'pm25', 'pm10', 'so2', 'no2', 'o3', 'co', 'temp', 'rh', 'ws', 'precip', 'level'];
    const header = ['obs_time', 'aqi', 'pm25', 'pm10', 'so2', 'no2', 'o3', 'co', 'temperature_c', 'humidity_pct', 'wind_speed_ms', 'precipitation_mm', 'aqi_level'];
    const text = '\ufeff' + [header, ...cityData.series.map(p => fields.map(key => p[key] ?? ''))].map(row => row.join(',')).join('\r\n') + '\r\n';
    const url = URL.createObjectURL(new Blob([text], {type: 'text/csv;charset=utf-8'}));
    const link = document.createElement('a');
    link.href = url;
    link.download = `${loadedCode}_城市观测样例.csv`;
    document.body.append(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  };

  async function boot() {
    select.disabled = true;
    cityMeta.textContent = '读取城市列表…';
    retry.hidden = true;
    const ov = await getJSON('/api/overview');
    select.innerHTML = ov.cities
      .slice().sort((a, b) => a.name.localeCompare(b.name, 'zh'))
      .map(c => '<option value="' + c.code + '">' + c.name + '（' + c.province + '）</option>').join('');
    if (!ov.cities.some(c => c.code === currentCode)) currentCode = ov.cities[0].code;
    select.value = currentCode;
    select.disabled = false;
    select.onchange = () => loadCity(select.value);
    buildMetricButtons();
    await loadCity(currentCode, params.get('station'), params.get('metric'), true);
  }

  function start() {
    boot().catch(() => {
      cityMeta.textContent = '城市列表读取失败，请重试。';
      retry.hidden = false;
    });
  }
  retry.onclick = () => select.disabled ? start() : loadCity(...lastLoad);
  start();

  window.addEventListener('resize', () => {
    seriesChart.resize(); levelChart.resize(); weatherChart.resize();
  });
})();
