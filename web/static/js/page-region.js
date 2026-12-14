/* 区域对比页 */
(function () {
  const zoneChart = echarts.init(document.getElementById('zoneChart'));
  const structChart = echarts.init(document.getElementById('structChart'));
  const nsChart = echarts.init(document.getElementById('nsChart'));
  const clusterChart = echarts.init(document.getElementById('clusterChart'));
  const POLL = [['pm25', 'PM2.5'], ['pm10', 'PM10'], ['o3', 'O₃']];
  const ZONE_COLORS = { '东部': '#4C78A8', '中部': '#E45756', '西部': '#54A24B', '东北': '#B279A2' };

  function render(data) {
    const zones = data.zone4 || [];
    const ns = data.north_south || [];
    const clusters = data.cluster || [];

    // 指标卡
    const top = zones[0];
    document.getElementById('cTopZone').textContent = top ? fmt(top.aqi, 1) : '—';
    document.getElementById('cTopZoneNote').textContent = top ? (top.group + ' · ' + top.provinces + ' 个省级单位') : '—';
    const north = ns.find(x => x.group === '北方');
    const south = ns.find(x => x.group === '南方');
    document.getElementById('cNS').textContent = (north ? fmt(north.aqi, 1) : '—') + ' / ' + (south ? fmt(south.aqi, 1) : '—');
    const overTop = zones.slice().sort((a, b) => b.over100 - a.over100)[0];
    document.getElementById('cOver').textContent = overTop ? overTop.over100.toFixed(1) + '%' : '—';
    document.getElementById('cOverNote').textContent = overTop ? overTop.group : '—';
    document.getElementById('cCluster').textContent = clusters[0] ? fmt(clusters[0].aqi, 1) : '—';
    document.getElementById('cClusterNote').textContent = clusters[0] ? clusters[0].group : '—';

    // 四大区域：柱 + 折线
    zoneChart.setOption({
      tooltip: { trigger: 'axis' },
      legend: { bottom: 0, textStyle: { fontSize: 11 } },
      grid: { left: 56, right: 56, top: 24, bottom: 46 },
      xAxis: { type: 'category', data: zones.map(z => z.group) },
      yAxis: [
        { type: 'value', name: 'AQI 均值' },
        { type: 'value', name: 'AQI > 100（%）', splitLine: { show: false } }
      ],
      series: [
        {
          name: 'AQI 均值', type: 'bar', barWidth: 42,
          data: zones.map(z => ({ value: z.aqi, itemStyle: { color: ZONE_COLORS[z.group] || '#4C78A8' } })),
          label: { show: true, position: 'top', fontSize: 11 }
        },
        {
          name: 'AQI > 100 小时占比', type: 'line', yAxisIndex: 1, symbolSize: 8,
          data: zones.map(z => z.over100), lineStyle: { width: 2, color: '#E45756' },
          itemStyle: { color: '#E45756' }
        }
      ]
    }, true);

    // 污染物结构（z 值）
    const keys = ['pm25', 'pm10', 'so2', 'no2', 'o3', 'co'];
    const labels = ['PM2.5', 'PM10', 'SO₂', 'NO₂', 'O₃', 'CO'];
    const mat = zones.map(z => keys.map(k => z[k] == null ? 0 : z[k]));
    const means = keys.map((_, i) => mat.reduce((a, r) => a + r[i], 0) / mat.length);
    const sds = keys.map((_, i) => {
      const m = means[i];
      return Math.sqrt(mat.reduce((a, r) => a + (r[i] - m) ** 2, 0) / mat.length) || 1;
    });
    const zoneZ = mat.map(r => r.map((v, i) => (v - means[i]) / sds[i]));

    structChart.setOption({
      tooltip: {},
      legend: { bottom: 0, textStyle: { fontSize: 11 } },
      radar: {
        indicator: labels.map(l => ({ name: l, max: 2.2, min: -1.8 })),
        radius: '62%', center: ['50%', '46%']
      },
      series: [{
        type: 'radar',
        data: zones.map((z, i) => ({
          name: z.group, value: zoneZ[i].map(v => +v.toFixed(2)),
          lineStyle: { width: 1.8, color: ZONE_COLORS[z.group] || '#4C78A8' },
          itemStyle: { color: ZONE_COLORS[z.group] || '#4C78A8' },
          areaStyle: { opacity: 0.06 }
        }))
      }]
    }, true);

    // 南北
    nsChart.setOption({
      tooltip: { trigger: 'axis' },
      grid: { left: 56, right: 24, top: 20, bottom: 34 },
      xAxis: { type: 'category', data: ns.map(x => x.group) },
      yAxis: { type: 'value', name: 'AQI 均值' },
      series: [{
        type: 'bar', barWidth: 56,
        data: ns.map(x => ({ value: x.aqi, itemStyle: { color: x.group === '北方' ? '#5B8FF9' : '#F6BD16' } })),
        label: { show: true, position: 'top', fontSize: 11 }
      }]
    }, true);

    // 城市群
    const cl = clusters.slice().sort((a, b) => a.aqi - b.aqi);
    clusterChart.setOption({
      tooltip: { trigger: 'axis', axisPointer: { type: 'shadow' } },
      grid: { left: 76, right: 40, top: 16, bottom: 30 },
      xAxis: { type: 'value', name: 'AQI 均值' },
      yAxis: { type: 'category', data: cl.map(x => x.group), axisLabel: { fontSize: 10 } },
      series: [{
        type: 'bar', barWidth: 16,
        data: cl.map(x => x.aqi), label: { show: true, position: 'right', fontSize: 10 }
      }]
    }, true);

    // 省级明细
    const tbody = document.querySelector('#provTable tbody');
    const mapping = data.provinces || [];
    const tbodyHtml = mapping.map(p => {
      const full = (data.zone4 || []).length ? null : null;
      return '<tr><td>' + p.province + '</td>' +
        '<td>' + zoneOf(p.province) + '</td>' +
        '<td>' + nsOf(p.province) + '</td>' +
        '<td>' + clusterOf(p.province) + '</td>' +
        '<td class="num">' + p.cities + '</td>' +
        '<td class="num">' + fmt(p.aqi, 2) + '</td>' +
        '<td class="num">' + fmt(p.over100, 2) + '%</td>' +
        '<td class="num">' + fmt(p.pm25, 2) + '</td>' +
        '<td class="num">' + fmt(p.o3, 2) + '</td></tr>';
    }).join('');
    tbody.innerHTML = tbodyHtml;
  }

  let MAP = {};
  function zoneOf(p) { return (MAP[p] || {})['zone4'] || '—'; }
  function nsOf(p) { return (MAP[p] || {})['north_south'] || '—'; }
  function clusterOf(p) { return (MAP[p] || {})['cluster'] || '—'; }

  getJSON('/api/regions')
    .then(data => {
      // 省份 → 维度 映射从后端随数据带一份，避免前端重复维护
      MAP = data.mapping_index || {};
      render(data);
    })
    .catch(err => {
      console.error(err);
      document.getElementById('zoneChart').innerHTML =
        '<div class="small" style="padding:20px">区域数据读取失败：' + err.message + '</div>';
    });

  // 若后端未提供 mapping_index，则退化为用 /api/provinces 反查（后端已带 city_list，不含维度）
  window.addEventListener('resize', () => {
    zoneChart.resize(); structChart.resize(); nsChart.resize(); clusterChart.resize();
  });
})();
