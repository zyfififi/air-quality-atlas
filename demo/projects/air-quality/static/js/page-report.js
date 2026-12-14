/* Charts and tables from the frozen supplement. Each page only renders its own section. */
(function () {
  const $ = id => document.getElementById(id);
  const blocks = {monthlyChart: monthly, balanceChart: balance, episodeHoursChart: weather, responseStatus: response};
  const active = Object.entries(blocks).filter(([id]) => $(id));
  if (!active.length) return;
  const charts = [];
  const chart = id => { const c = echarts.init($(id)); charts.push(c); return c; };
  const grid = {left: 62, right: 24, top: 48, bottom: 55};
  const tooltip = {trigger: 'axis', confine: true};
  const timeZoom = () => [{type: 'inside', zoomOnMouseWheel: 'ctrl', moveOnMouseMove: false}, {type: 'slider', height: 18, bottom: 7}];
  function rows(id, values) {
    const body = $(id).querySelector('tbody');
    body.textContent = '';
    values.forEach(cells => {
      const tr = document.createElement('tr');
      cells.forEach(value => { const td = document.createElement('td'); td.textContent = value; tr.appendChild(td); });
      body.appendChild(tr);
    });
  }
  function monthly(data) {
    const c = chart('monthlyChart');
    const mods = [['GB3095_2012', '旧版标准', '#206778'], ['GB3095_2026', '新版标准', '#b4521e']];
    c.setOption({color: mods.map(x => x[2]), tooltip, grid, legend: {top: 0},
      xAxis: {type: 'category', axisLabel: {hideOverlap: true}, data: data.monthly.map(r => r.month)},
      yAxis: {name: 'PM₂.₅（µg/m³）', type: 'value'},
      dataZoom: timeZoom(),
      series: mods.map(([standard, name]) => ({name, type: 'line', connectNulls: false, symbolSize: 5,
        data: data.monthly.map(r => r.standard === standard ? r.pm25 : null)}))});
    const select = $('monthSource');
    data.monthly.forEach(({month}) => {
      const option = document.createElement('option'); option.value = month; option.textContent = month; select.appendChild(option);
    });
    select.value = data.monthly.at(-1).month;
    const update = () => {
      const row = data.monthly.find(r => r.month === select.value);
      if (!row) return;
      $('monthlyLink').href = row.url;
      $('monthlySelected').textContent = fmt(row.pm25, 1);
      $('monthlyCaption').textContent = row.month + ' · ' + row.cities + ' 城 · ' + (row.standard === 'GB3095_2026' ? '新版标准' : '旧版标准');
    };
    select.onchange = update;
    c.on('click', params => {
      if (params.componentType !== 'series' || !data.monthly[params.dataIndex]) return;
      select.value = data.monthly[params.dataIndex].month;
      update();
    });
    update();
    const event = data.response;
    if (event) $('pathEventStat').textContent = event.start.slice(5, 10) + ' → ' + event.end_exclusive.slice(5, 10);
    const north = data.balanced.find(r => r.dimension === '南北' && r.metric === 'aqi' && r.group === '北方');
    const south = data.balanced.find(r => r.dimension === '南北' && r.metric === 'aqi' && r.group === '南方');
    if (north && south) $('pathRegionStat').textContent = fmt(north.balanced, 1) + ' / ' + fmt(south.balanced, 1);
  }
  function balance(data) {
    const c = chart('balanceChart');
    const dim = $('balanceDim'), metric = $('balanceMetric');
    const params = new URLSearchParams(location.search);
    if (['区域', '南北', '城市群'].includes(params.get('group'))) dim.value = params.get('group');
    if (['aqi', 'pm25'].includes(params.get('metric'))) metric.value = params.get('metric');
    const update = () => {
      const groups = data.balanced.filter(r => r.dimension === (dim.value || '区域') && r.metric === (metric.value || 'aqi'))
        .sort((a, b) => b.balanced - a.balanced);
      c.setOption({color: ['#759caf', '#237a70'], tooltip, grid, legend: {top: 0},
        xAxis: {type: 'category', data: groups.map(r => r.group), axisLabel: {interval: 0, rotate: groups.length > 4 ? 25 : 0}},
        yAxis: {type: 'value', name: metric.value === 'pm25' ? 'PM₂.₅（µg/m³）' : 'AQI'},
        series: [['pooled', '小时池化'], ['balanced', '城市等权']].map(([key, name]) =>
          ({name, type: 'bar', data: groups.map(r => Number(r[key].toFixed(2))), barMaxWidth: 38}))}, true);
      rows('balanceTable', groups.map(r => [r.group, fmt(r.cities), fmt(r.hours), fmt(r.pooled, 2), fmt(r.balanced, 2)]));
    };
    dim.onchange = metric.onchange = update;
    update();
  }
  function weather(data) {
    const c = chart('episodeHoursChart');
    c.setOption({color: ['#227b75', '#ad481c'], tooltip, grid, legend: {top: 0},
      xAxis: {type: 'category', axisLabel: {hideOverlap: true}, data: Array.from({length: 24}, (_, i) => String(i).padStart(2, '0') + ' 时')},
      yAxis: {type: 'value', name: '占该时刻有效小时（%）'},
      series: [100, 200].map(threshold => ({name: 'AQI > ' + threshold, type: 'line',
        data: data.episodes.by_hour.filter(r => r.threshold === threshold)
          .map(r => r.valid_aqi_hours ? Number((100 * r.hours / r.valid_aqi_hours).toFixed(2)) : null)}))});
    rows('episodeWeather', data.episodes.weather.map(r => ['AQI > ' + r.threshold, r.group === 'inside' ? '阈值内' : '阈值外',
      fmt(r.hours), fmt(r.wind_ms_mean, 2) + '（n=' + fmt(r.wind_ms_n) + '）', fmt(r.humidity_pct_mean, 2) + '（n=' + fmt(r.humidity_pct_n) + '）']));
  }
  function response(data) {
    const r = data.response;
    const status = $('responseStatus');
    if (!r) { status.textContent = '本数据批次暂无预警案例。'; return; }
    const city = $('cityFilter');
    const content = $('responseContent');
    let c;

    function syncCase() {
      if (city.value && city.value !== String(r.city_code)) {
        const name = city.selectedOptions[0]?.textContent || '当前城市';
        content.hidden = true;
        status.textContent = '本数据批次暂无' + name + '的预警案例。';
        status.hidden = false;
        return;
      }
      content.hidden = false;
      status.hidden = true;
      status.textContent = '';
      if (c) { c.resize(); return; }
      try {
        c = renderResponse(r);
      } catch (err) {
        content.hidden = true;
        status.textContent = '案例无法显示，请刷新重试。';
        status.hidden = false;
        console.error(err);
      }
    }
    city.addEventListener('change', syncCase);
    syncCase();
  }
  function renderResponse(r) {
    $('responseTitle').textContent = r.title;
    $('responseMeta').textContent = fmtTime(r.start) + ' 至 ' + fmtTime(r.end_exclusive) +
      ' · 前中后各 ' + r.windows[0].expected_hours + ' 小时 · 仅作时段对照';
    const c = chart('responseChart');
    c.setOption({color: ['#245f83', '#247e70'], tooltip, grid: {...grid, right: 69}, legend: {top: 0},
      xAxis: {type: 'category', data: r.hourly.map(x => x.time), axisLabel: {hideOverlap: true, formatter: t => t.slice(5, 10)}},
      yAxis: [{type: 'value', name: 'PM₂.₅（µg/m³）'}, {type: 'value', name: '风速（m/s）'}],
      dataZoom: timeZoom(),
      series: [{name: 'PM₂.₅', type: 'line', showSymbol: false, data: r.hourly.map(x => x.pm25),
        markArea: {itemStyle: {color: 'rgba(228,154,63,.19)'}, data: [[{name: '预警窗口', xAxis: r.start}, {xAxis: r.end_exclusive}]]}},
        {name: '风速', type: 'line', yAxisIndex: 1, showSymbol: false, data: r.hourly.map(x => x.wind_ms)}]});
    rows('responseTable', r.windows.map(w => [w.phase + ' · ' + w.start.slice(5, 10) + ' 至 ' + w.end_exclusive.slice(5, 10) + ' 00:00（不含）',
      w.pm25_n + ' / ' + w.expected_hours, fmt(w.pm25_mean, 2), fmt(w.wind_ms_mean, 2), fmt(w.humidity_pct_mean, 2), fmt(w.precip_mm_sum, 2)]));
    $('responseMeasures').textContent = r.measures;
    $('responseNote').textContent = r.note;
    r.sources.forEach(s => {
      const a = document.createElement('a'); a.href = s.url; a.target = '_blank'; a.rel = 'noopener';
      a.textContent = s.label + ' ↗'; $('responseSources').appendChild(a);
    });
    return c;
  }
  getJSON('/api/report').then(data => active.forEach(([id, render]) => {
    try { render(data); } catch (err) { $(id).textContent = '分析图表无法显示'; console.error(err); }
  })).catch(err => { active.forEach(([id]) => { $(id).textContent = '分析数据读取失败，请刷新重试。'; }); console.error(err); });
  window.addEventListener('resize', () => charts.forEach(c => { if (c.getDom().offsetWidth) c.resize(); }));
})();
