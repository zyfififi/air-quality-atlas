/* 污染过程页 */
(function () {
  const timelineEl = document.getElementById('timelineChart');
  const timelineChart = echarts.init(timelineEl);
  const peakChart = echarts.init(document.getElementById('peakChart'));
  const cityFilter = document.getElementById('cityFilter');
  const btn100 = document.getElementById('btn100');
  const btn200 = document.getElementById('btn200');
  const selectScope = document.getElementById('epiScope');
  const timePanel = document.getElementById('episode-timeline');
  const timeRecent = document.getElementById('timelineRecent');
  const timeReset = document.getElementById('timelineReset');
  const timeRange = document.getElementById('timelineRange');
  const timeCount = document.getElementById('timelineCount');
  const epiMeta = document.getElementById('epiMeta');
  const day = 24 * 60 * 60 * 1000;
  const reduceMotion = window.matchMedia?.('(prefers-reduced-motion: reduce)');

  document.querySelectorAll('[data-episode-level]').forEach(key => {
    key.style.setProperty('--key-color', levelColor(Number(key.dataset.episodeLevel)));
  });

  let threshold = 100;
  let all = null;
  let requestNo = 0;
  let timelineItems = [];
  let extent = null;
  let bounds = null;

  // Encode Beijing wall-clock labels on a UTC scale so browsers in other time zones display the same times.
  const timeValue = text => Date.parse(String(text).slice(0, 19).replace(' ', 'T') + 'Z');
  const timeLabel = value => new Date(value).toISOString().slice(5, 16).replace('T', ' ');
  const peakColor = peak => levelColor(peak > 300 ? 6 : peak > 200 ? 5 : peak > 150 ? 4 : 3);

  // 单块渲染失败不影响其他块
  function safe(name, fn) {
    try {
      fn();
    } catch (err) {
      console.error('[' + name + '] 渲染失败', err);
      const box = document.getElementById(name === 'timeline' ? 'timelineChart'
        : (name === 'peak' ? 'peakChart' : 'epiTable'));
      if (box && name !== 'table') {
        box.innerHTML = '<div class="small" style="padding:16px">' + name + ' 渲染失败：' + err.message + '</div>';
      }
    }
  }

  function renderCards(items) {
    document.getElementById('cSeg').textContent = fmt(items.length);
    const cities = new Set(items.map(e => e.city));
    document.getElementById('cCity').textContent = cities.size;
    const longest = items.reduce((a, b) => (a.hours >= b.hours ? a : b), items[0] || null);
    document.getElementById('cLong').textContent = longest ? longest.hours : '—';
    const peak = items.reduce((a, b) => (a.peak >= b.peak ? a : b), items[0] || null);
    document.getElementById('cPeak').textContent = peak ? fmt(peak.peak, 0) : '—';
  }

  function renderTimeline(items) {
    const cities = Array.from(new Set(items.map(e => e.city))).sort();
    timelineEl.classList[cities.length > 5 ? 'remove' : 'add']('timeline-chart-compact');
    timelineChart.resize();
    const maxHours = Math.max(1, ...items.map(e => e.hours));
    timelineChart.setOption({
      useUTC: true, animation: !reduceMotion?.matches,
      tooltip: {
        confine: true,
        formatter: p => {
          const d = p.data;
          if (!d) return '';
          return '<b>' + d.city + (d.station ? ' · ' + d.station : '') + '</b><br/>起 ' + fmtTime(d.start) + '<br/>止 ' + fmtTime(d.end) +
            '<br/>持续 ' + d.hours + ' 小时 · 峰值 ' + d.peak;
        }
      },
      grid: {left: 57, right: 26, top: 14, bottom: extent ? 94 : 30},
      xAxis: {type: 'time', show: !!extent, min: extent?.[0], max: extent?.[1],
        axisLabel: {hideOverlap: true, color: '#476568', formatter: '{MM}-{dd}'},
        splitLine: {show: true, lineStyle: {color: '#ddebe8'}}},
      yAxis: {type: 'category', show: !!extent, data: cities, inverse: true,
        axisLabel: {fontSize: 10, color: '#35585d', hideOverlap: true},
        axisTick: {show: false}, axisLine: {show: false},
        splitArea: {show: true, areaStyle: {color: ['#ffffff', '#edf6f3']}}},
      dataZoom: extent ? [{
        id: 'episode-window', type: 'slider', xAxisIndex: 0, filterMode: 'none',
        height: 44, bottom: 10, left: 57, right: 26, start: 0, end: 100, minValueSpan: 60 * 60 * 1000,
        realtime: false, brushSelect: true, showDataShadow: false, labelFormatter: value => timeLabel(Number(value)),
        backgroundColor: '#e4efed', borderColor: '#b7d2ca', fillerColor: '#72b8a85c',
        handleIcon: 'path://M2 0h8q2 0 2 2v30q0 2-2 2H2q-2 0-2-2V2q0-2 2-2Z',
        handleSize: '84%', handleStyle: {color: '#12685b', borderColor: '#fff', borderWidth: 1.6},
        moveHandleSize: 12, moveHandleStyle: {color: '#468d81'},
        emphasis: {handleStyle: {color: '#0e5147', borderColor: '#fff'}, moveHandleStyle: {color: '#12685b'}},
        textStyle: {color: '#1d484c', fontSize: 10}
      }] : [],
      graphic: extent ? [] : [{type: 'text', left: 'center', top: 'middle',
        style: {text: all ? '当前条件下没有污染过程' : '未读取到时间分布', fill: '#536d70', fontSize: 14}}],
      series: [{
        type: 'scatter', clip: true,
        data: items.map(e => ({
          name: e.city,
          value: [e.timeValue, cities.indexOf(e.city)],
          // 气泡大小在数据项上直接给定，避免依赖回调签名
          symbolSize: 6 + Math.sqrt((Number(e.hours) || 1) / maxHours) * 22,
          hours: e.hours, peak: e.peak, start: e.start, end: e.end, city: e.city, station: e.station,
          itemStyle: {color: peakColor(e.peak), opacity: .76, borderColor: '#fff', borderWidth: 1}
        })),
        emphasis: {itemStyle: {opacity: 1, borderColor: '#214c48'}}
      }]
    }, true);
  }

  function renderPeaks(items) {
    const top = items.slice().sort((a, b) => b.peak - a.peak).slice(0, 10).reverse();
    peakChart.setOption({
      tooltip: { trigger: 'axis', confine: true, axisPointer: { type: 'shadow' } },
      grid: { left: 88, right: 35, top: 16, bottom: 30 },
      xAxis: { type: 'value' },
      yAxis: { type: 'category', data: top.map(e => e.city + ' ' + String(e.start).slice(5, 10)) },
      graphic: top.length ? [] : [{type: 'text', left: 'center', top: 'middle',
        style: {text: '当前选区没有过程段', fill: '#536d70', fontSize: 13}}],
      series: [{
        type: 'bar',
        data: top.map(e => ({
          value: e.peak,
          itemStyle: {color: peakColor(e.peak), borderRadius: [0, 5, 5, 0]}
        })),
        label: { show: true, position: 'right', fontSize: 10 }
      }]
    }, true);
  }

  function renderTable(items) {
    const tbody = document.querySelector('#epiTable tbody');
    const rows = items.slice().sort((a, b) => b.peak - a.peak).slice(0, 120);
    tbody.innerHTML = rows.length ? rows.map(e =>
      '<tr><td>' + e.city + '</td><td>' + (e.station || '—') + '</td><td class="num">' + e.threshold + '</td>' +
      '<td class="nowrap">' + fmtTime(e.start) + '</td><td class="nowrap">' + fmtTime(e.end) + '</td>' +
      '<td class="num">' + e.hours + '</td><td class="num">' + fmt(e.peak, 0) + '</td>' +
      '<td>' + ((e.left_censored ? '左' : '') + (e.right_censored ? '右' : '') || '—') + '</td></tr>'
    ).join('') : '<tr><td colspan="8" class="small">当前筛选下没有过程段</td></tr>';
  }

  function refresh() {
    const city = cityFilter.value;
    timelineItems = (all?.items ?? []).filter(e => !city || e.code === city)
      .map(e => ({...e, timeValue: timeValue(e.start)})).filter(e => Number.isFinite(e.timeValue));
    const values = timelineItems.map(e => e.timeValue);
    extent = values.length ? [Math.floor(Math.min(...values) / day) * day,
      (Math.floor(Math.max(...values) / day) + 1) * day] : null;
    bounds = extent;
    safe('timeline', () => renderTimeline(timelineItems));
    refreshSelection();
  }

  function refreshSelection() {
    const items = bounds ? timelineItems.filter(e => e.timeValue >= bounds[0] && e.timeValue <= bounds[1]) : [];
    const isFull = !!extent && bounds[0] === extent[0] && bounds[1] === extent[1];
    timeRange.textContent = !extent ? '没有可选择的时段' : isFull ? '已选：全部时段' :
      '已选：' + timeLabel(bounds[0]) + ' — ' + timeLabel(bounds[1]);
    timeCount.textContent = fmt(items.length) + ' 段';
    timeReset.disabled = !extent || isFull;
    timeRecent.disabled = !extent || extent[1] - extent[0] <= 7 * day;
    epiMeta.textContent = all ? fmt(all.total) + ' 段过程' : '';
    safe('cards', () => renderCards(items));
    safe('peak', () => renderPeaks(items));
    safe('table', () => renderTable(items));
  }

  timelineChart.on('datazoom', () => {
    const zoom = timelineChart.getOption().dataZoom?.[0];
    if (!extent || !zoom) return;
    const span = extent[1] - extent[0];
    const interpolate = percent => Math.round(extent[0] + span * percent / 100);
    bounds = [zoom.startValue ?? interpolate(zoom.start ?? 0), zoom.endValue ?? interpolate(zoom.end ?? 100)];
    refreshSelection();
  });
  function selectTime(start, end) {
    if (extent) timelineChart.dispatchAction({type: 'dataZoom', dataZoomId: 'episode-window',
      startValue: start, endValue: end});
  }
  timeRecent.onclick = () => { if (extent) selectTime(Math.max(extent[0], extent[1] - 7 * day), extent[1]); };
  timeReset.onclick = () => { if (extent) selectTime(extent[0], extent[1]); };

  async function load() {
    const id = ++requestNo;
    epiMeta.textContent = '读取中…';
    timePanel.setAttribute('aria-busy', 'true');
    cityFilter.disabled = true;
    try {
      const result = await getJSON('/api/episodes?threshold=' + threshold + '&limit=2000&scope=' + (selectScope.value || 'city'));
      if (id !== requestNo) return;
      all = result;
      refresh();
    } catch (err) {
      if (id !== requestNo) return;
      all = null;
      refresh();
      epiMeta.textContent = '过程数据读取失败，请重新选择条件。';
      console.error(err);
    } finally {
      if (id === requestNo) {
        cityFilter.disabled = false;
        timePanel.setAttribute('aria-busy', 'false');
      }
    }
  }

  btn100.onclick = () => {
    threshold = 100; btn100.classList.add('primary'); btn200.classList.remove('primary');
    btn100.setAttribute('aria-pressed', 'true'); btn200.setAttribute('aria-pressed', 'false'); load();
  };
  btn200.onclick = () => {
    threshold = 200; btn200.classList.add('primary'); btn100.classList.remove('primary');
    btn100.setAttribute('aria-pressed', 'false'); btn200.setAttribute('aria-pressed', 'true'); load();
  };
  cityFilter.onchange = refresh;
  selectScope.onchange = load;

  getJSON('/api/overview').then(ov => {
    const opts = ov.cities.slice().sort((a, b) => a.name.localeCompare(b.name, 'zh'))
      .map(c => '<option value="' + c.code + '">' + c.name + '</option>').join('');
    cityFilter.insertAdjacentHTML('beforeend', opts);
  }).catch(console.error);

  load();

  window.addEventListener('resize', () => { timelineChart.resize(); peakChart.resize(); });
})();
