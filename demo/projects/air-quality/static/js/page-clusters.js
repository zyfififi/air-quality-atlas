/* 聚类页 */
(function () {
  const radarChart = echarts.init(document.getElementById('radarChart'));
  const sizeChart = echarts.init(document.getElementById('sizeChart'));
  const cityChart = echarts.init(document.getElementById('cityChart'));
  const hourNode = document.getElementById('hourChart');
  const hourChart = echarts.init(hourNode);
  const hourLabels = document.getElementById('clusterShowValues');
  const hourScroll = document.getElementById('hourScroll');
  const hourScrollTip = document.getElementById('hourScrollTip');
  const compact = window.matchMedia?.('(max-width: 760px)');
  const CLUSTER_COLORS = ['#4C78A8', '#E45756', '#54A24B', '#B279A2', '#F58518', '#72B7B2'];
  const POLL_KEYS = ['pm25', 'pm10', 'so2', 'no2', 'o3', 'co'];
  const POLL_LABELS = ['PM2.5', 'PM10', 'SO₂', 'NO₂', 'O₃', 'CO'];
  let hourData = null;

  // ECharts confines to the full canvas; the scroll port can be much narrower.
  function heatTipPosition([x, y], _params, _dom, _rect, {contentSize, viewSize}) {
    const [width, height] = contentSize;
    const first = hourScroll.scrollLeft + 5;
    const last = Math.max(first, hourScroll.scrollLeft + hourScroll.clientWidth - width - 5);
    const side = x + 12 <= last ? x + 12 : x - width - 12;
    const above = y - height - 8;
    return [Math.max(first, Math.min(last, side)), Math.max(0, Math.min(viewSize[1] - height, above >= 0 ? above : y + 12))];
  }

  function drawHeatmap() {
    if (!hourData) return;
    const {centers, cells} = hourData;
    const narrow = !!compact?.matches;
    const showValues = hourLabels.checked;
    hourNode.classList.toggle('has-values', showValues);
    hourChart.resize();
    const overflows = showValues && hourScroll.scrollWidth > hourScroll.clientWidth;
    hourScrollTip.hidden = !overflows;
    hourScroll.tabIndex = overflows ? 0 : -1;
    if (!showValues) hourScroll.scrollLeft = 0;
    hourChart.setOption({
      animation: false,
      tooltip: {trigger: 'item', confine: true, position: heatTipPosition, formatter: p => {
        const [hour, type, percent, count] = p.value;
        return '<b>' + String(hour).padStart(2, '0') + ':00 · ' + centers[type].name + '</b><br/>' +
          '该时段占比 ' + fmt(percent, 1) + '% · ' + fmt(count) + ' 条样本';
      }},
      grid: {left: narrow ? 52 : 149, right: narrow ? 8 : 24, top: 16, bottom: 76},
      xAxis: {type: 'category', data: Array.from({length: 24}, (_, i) => String(i).padStart(2, '0')),
        axisLabel: {interval: showValues ? 0 : narrow ? 3 : 1, color: '#436463'}, axisTick: {show: false},
        axisLine: {lineStyle: {color: '#b9d2cc'}}},
      yAxis: {type: 'category', inverse: true,
        data: centers.map(c => narrow ? '簇' + c.cluster_id : c.name),
        axisLabel: {color: '#28524f', fontSize: narrow ? 11 : 12}, axisTick: {show: false}, axisLine: {show: false}},
      visualMap: {type: 'continuous', min: 0, max: 100, dimension: 2, calculable: false,
        orient: 'horizontal', left: 'center', bottom: 9, itemWidth: 9, itemHeight: narrow ? 110 : 205,
        text: ['100%', '0%'], textStyle: {color: '#476466'}, inRange: {color: ['#e8f3ee', '#a5d6bd', '#4b9f91', '#225979', '#101e44']}},
      series: [{type: 'heatmap', data: cells, itemStyle: {borderColor: '#fff', borderWidth: narrow ? 1 : 2},
        label: {show: showValues, fontFamily: 'Consolas, monospace', fontSize: 11, fontWeight: 700,
          formatter: ({value}) => `{${value[2] >= 62 ? 'light' : 'dark'}|${value[2].toFixed(1)}%}`,
          rich: {light: {color: '#fff'}, dark: {color: '#101b1d'}}},
        emphasis: {itemStyle: {borderWidth: 2, borderColor: '#184a43'}}}]
    }, true);
  }

  function zscores(centers) {
    // 每个污染物在四簇之间做 z 变换，突出“谁偏高、谁偏低”
    const out = centers.map(() => []);
    POLL_KEYS.forEach((k, i) => {
      const vals = centers.map(c => c[k] == null ? 0 : c[k]);
      const mean = vals.reduce((a, b) => a + b, 0) / vals.length;
      const sd = Math.sqrt(vals.reduce((a, b) => a + (b - mean) ** 2, 0) / vals.length) || 1;
      centers.forEach((c, ci) => { out[ci][i] = (vals[ci] - mean) / sd; });
    });
    return out;
  }

  function render(data) {
    const centers = data.centers || [];
    const z = zscores(centers);

    radarChart.setOption({
      tooltip: {},
      legend: { bottom: 0, textStyle: { fontSize: 11 } },
      radar: {
        indicator: POLL_LABELS.map(l => ({ name: l, max: 2.2, min: -1.6 })),
        radius: '62%', center: ['50%', '46%'],
        axisName: { fontSize: 11 }
      },
      series: [{
        type: 'radar',
        data: centers.map((c, i) => ({
          name: '簇' + c.cluster_id + '（n=' + fmt(c.samples) + '）',
          value: z[i],
          lineStyle: { width: 1.8, color: CLUSTER_COLORS[i % 6] },
          itemStyle: { color: CLUSTER_COLORS[i % 6] },
          areaStyle: { opacity: 0.06 }
        }))
      }]
    }, true);

    sizeChart.setOption({
      tooltip: { trigger: 'item', formatter: p => p.name + '：' + fmt(p.value) + '（' + p.percent + '%）' },
      legend: { bottom: 0, textStyle: { fontSize: 11 } },
      series: [{
        type: 'pie', radius: ['45%', '70%'], center: ['50%', '45%'],
        data: centers.map((c, i) => ({
          name: c.name, value: c.samples,
          itemStyle: { color: CLUSTER_COLORS[i % 6] }
        })),
        label: { formatter: '{b}\n{d}%', fontSize: 10 }
      }]
    }, true);

    // 城市 × 簇构成：取样本最多的前 15 个城市
    const byCity = data.by_city || [];
    const cityTotals = {};
    byCity.forEach(r => { cityTotals[r.city] = (cityTotals[r.city] || 0) + r.n; });
    const topCities = Object.keys(cityTotals).sort((a, b) => cityTotals[b] - cityTotals[a]).slice(0, 15).reverse();
    const series = centers.map((c, i) => ({
      name: '簇' + c.cluster_id,
      type: 'bar',
      stack: 'total',
      itemStyle: { color: CLUSTER_COLORS[i % 6] },
      data: topCities.map(city => {
        const row = byCity.find(r => r.city === city && r.cluster_id === c.cluster_id);
        return row ? +(row.n / cityTotals[city] * 100).toFixed(1) : 0;
      })
    }));
    cityChart.setOption({
      tooltip: { trigger: 'axis', axisPointer: { type: 'shadow' }, valueFormatter: v => v + '%' },
      legend: { bottom: 0, textStyle: { fontSize: 11 } },
      grid: { left: 70, right: 20, top: 20, bottom: 46 },
      xAxis: { type: 'value', max: 100, axisLabel: { formatter: '{value}%' } },
      yAxis: { type: 'category', data: topCities, axisLabel: { fontSize: 10 } },
      series: series
    }, true);

    // 每列保持原有的「该小时各簇占比」口径。
    const byHour = data.by_hour || [];
    const hours = Array.from({ length: 24 }, (_, i) => i);
    const totals = hours.map(h => byHour.filter(r => r.hour === h).reduce((a, b) => a + b.n, 0));
    const counts = new Map(byHour.map(r => [r.cluster_id + ':' + r.hour, r.n]));
    hourData = {centers, cells: centers.flatMap((c, row) => hours.filter(h => totals[h]).map(hour => {
      const n = counts.get(c.cluster_id + ':' + hour) || 0;
      return [hour, row, +(n / totals[hour] * 100).toFixed(1), n];
    }))};
    hourLabels.disabled = !hourData.cells.length;
    drawHeatmap();

    const tbody = document.querySelector('#centerTable tbody');
    tbody.innerHTML = centers.map((c, i) =>
      '<tr><td><span class="tag" style="background:' + CLUSTER_COLORS[i % 6] + '22;color:' +
      CLUSTER_COLORS[i % 6] + '">簇' + c.cluster_id + '</span></td>' +
      '<td>' + c.name + '</td>' +
      '<td class="num">' + fmt(c.samples) + '</td>' +
      '<td class="num">' + fmt(c.aqi, 1) + '</td>' +
      POLL_KEYS.map(k => '<td class="num">' + fmt(c[k], 2) + '</td>').join('') +
      '</tr>').join('');
  }

  getJSON('/api/clusters').then(render).catch(err => {
    console.error(err);
    document.getElementById('radarChart').innerHTML =
      '<div class="small" style="padding:20px">聚类结果读取失败：' + err.message + '</div>';
  });

  window.addEventListener('resize', () => {
    radarChart.resize(); sizeChart.resize(); cityChart.resize(); drawHeatmap();
  });
  hourLabels.addEventListener('change', drawHeatmap);
})();
