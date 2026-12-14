/* 总览页：城市气泡 / 省份着色、滚轮缩放与观测排名 */
(function () {
  const mapEl = document.getElementById('mapChart');
  const mapChart = echarts.init(mapEl);
  const btnCity = document.getElementById('btnCity');
  const btnProv = document.getElementById('btnProv');
  const btnBack = document.getElementById('btnBack');
  const backBar = document.getElementById('backBar');
  const provinceSelect = document.getElementById('provinceSelect');
  const hint = document.getElementById('mapHint');
  const zoomIn = document.getElementById('mapZoomIn');
  const zoomOut = document.getElementById('mapZoomOut');
  const zoomReset = document.getElementById('mapReset');
  const cityLegend = document.getElementById('cityMapLegend');
  const provinceLegend = document.getElementById('provinceMapLegend');
  const rankTitle = document.getElementById('rankTitle');
  const rankStatus = document.getElementById('rankStatus');
  const rankVisuals = document.getElementById('rankVisuals');
  const rankBreakdown = document.getElementById('rankBreakdown');
  const rankLevels = document.getElementById('rankLevels');
  const rankTrack = document.getElementById('rankTrack');
  const rankChartEl = document.getElementById('rankChart');
  const rankChartTitle = document.getElementById('rankChartTitle');
  const rankScroll = document.getElementById('rankScroll');
  const rankToggle = document.getElementById('rankToggle');
  const reduceMotion = window.matchMedia?.('(prefers-reduced-motion: reduce)');
  const mapCanPan = window.matchMedia?.('(min-width: 761px) and (pointer: fine)');
  const publicView = !!atlasRoot();
  const maxZoom = 2.4;

  document.querySelectorAll('[data-aqi-level]').forEach(key => {
    key.style.setProperty('--key-color', levelColor(Number(key.dataset.aqiLevel)));
  });

  let geoReady = false;
  let cities = [];
  let provinces = [];
  let mode = 'city';
  let provinceFilter = '';
  let mapZoom = 1;
  let compactMap = mapEl.clientWidth <= 480;
  let mapVisible = typeof IntersectionObserver === 'undefined';
  let mapPulsing = false;
  let rankChart = null;
  let rankPaused = !!reduceMotion?.matches;
  let rankVisible = true;
  let rankHover = false;
  let lastInteraction = 0;
  let rankTimer = null;
  let rankFrame = null;

  function stopRankMotion() {
    if (rankFrame !== null) cancelAnimationFrame(rankFrame);
    rankFrame = null;
  }

  function stepRanking() {
    if (!rankVisible || document.hidden || rankHover || rankScroll.contains(document.activeElement) ||
        Date.now() - lastInteraction < 5000) return;
    const remaining = rankScroll.scrollHeight - rankScroll.clientHeight - rankScroll.scrollTop;
    const step = document.querySelector('#rankTable tbody tr')?.offsetHeight || 36;
    if (remaining <= 1) { rankScroll.scrollTop = 0; return; }
    const from = rankScroll.scrollTop;
    const distance = Math.min(step, remaining);
    if (reduceMotion?.matches) { rankScroll.scrollTop = from + distance; return; }
    const started = performance.now();
    function slide(now) {
      const progress = Math.min(1, Math.max(0, (now - started) / 350));
      rankScroll.scrollTop = from + distance * (1 - (1 - progress) ** 3);
      rankFrame = progress < 1 ? requestAnimationFrame(slide) : null;
    }
    stopRankMotion();
    rankFrame = requestAnimationFrame(slide);
  }

  function syncRanking() {
    const canScroll = !provinceFilter && rankScroll.scrollHeight - rankScroll.clientHeight > 1;
    rankToggle.hidden = !canScroll;
    rankToggle.textContent = rankPaused ? '继续滚动' : '暂停滚动';
    const shouldRun = canScroll && !rankPaused && rankVisible && !document.hidden;
    if (shouldRun && rankTimer === null) rankTimer = setInterval(stepRanking, 2000);
    else if (!shouldRun) {
      clearInterval(rankTimer);
      rankTimer = null;
      stopRankMotion();
    }
  }

  rankToggle.onclick = () => {
    rankPaused = !rankPaused;
    syncRanking();
  };
  rankScroll.addEventListener('pointerenter', e => { if (e.pointerType === 'mouse') { rankHover = true; stopRankMotion(); } });
  rankScroll.addEventListener('pointerleave', e => { if (e.pointerType === 'mouse') rankHover = false; });
  rankScroll.addEventListener('focusin', stopRankMotion);
  ['wheel', 'pointerdown', 'touchmove', 'keydown'].forEach(event => {
    rankScroll.addEventListener(event, () => { lastInteraction = Date.now(); stopRankMotion(); }, {passive: true});
  });
  reduceMotion?.addEventListener('change', e => { rankPaused = e.matches; syncRanking(); syncMapMotion(); });
  document.addEventListener('visibilitychange', () => { syncRanking(); syncMapMotion(); });
  if (typeof IntersectionObserver !== 'undefined') {
    new IntersectionObserver(([entry]) => {
      mapVisible = entry.isIntersecting;
      syncMapMotion();
    }).observe(mapEl);
    rankVisible = false;
    new IntersectionObserver(([entry]) => {
      rankVisible = entry.isIntersecting && entry.intersectionRatio >= 0.3;
      syncRanking();
    }, {threshold: 0.3}).observe(rankScroll);
  }

  const mapLayout = {
    map: 'china', roam: false, zoom: 1, aspectScale: .86,
    scaleLimit: {min: 1, max: maxZoom},
    layoutCenter: ['50%', '50%'], layoutSize: '95%'
  };
  const mapTooltip = {
    trigger: 'item', confine: true, backgroundColor: '#fff', borderColor: '#a7c7bf',
    textStyle: {color: '#173941'}
  };
  const mapLand = {areaColor: '#e0ece9', borderColor: '#94b5ad', borderWidth: 1};
  const provinceColors = ['#2eb872', '#a8d04a', '#f2c14e', '#ef8f3e', '#d64545'];
  provinceLegend.querySelector('.map-ramp-colors')?.style.setProperty?.('--ramp-colors', provinceColors.join(', '));

  function shouldPulse() { return mapVisible && !document.hidden && !reduceMotion?.matches; }

  function syncMapMotion() {
    const next = shouldPulse();
    if (!geoReady || (!publicView && mode !== 'city') || next === mapPulsing) return;
    mapPulsing = next;
    // Replace the series to restart/stop ripples without resetting the map camera.
    mapChart.setOption({series: [citySeries(publicView ? visiblePoints() : cities)]}, {replaceMerge: ['series']});
  }

  function citySeries(list) {
    const points = list.filter(c => c.lat && c.lon && c.aqi != null);
    const maxAqi = Math.max(50, ...points.map(c => c.aqi));
    return {
      id: mapPulsing ? 'cities-pulsing' : 'cities-still', type: mapPulsing ? 'effectScatter' : 'scatter',
      coordinateSystem: publicView ? 'cartesian2d' : 'geo',
      data: points.map(c => ({
        name: c.name, code: c.code, value: [c.lon, c.lat, c.aqi], province: c.province,
        level: c.level, time: c.time, itemStyle: {color: levelColor(c.level)},
        rippleEffect: {color: levelColor(c.level) + '66'},
        // 直接在数据项上给定大小，不依赖回调签名
        symbolSize: compactMap ? 5 + Math.sqrt(c.aqi / maxAqi) * 10 : 9 + Math.sqrt(c.aqi / maxAqi) * 18
      })),
      itemStyle: {borderColor: '#164f4c', borderWidth: compactMap ? 1 : 1.4},
      cursor: 'pointer', animationDuration: 0, animationDurationUpdate: 0,
      showEffectOn: 'render',
      rippleEffect: {scale: compactMap ? 2.25 : 2.55, period: 3.8, brushType: 'fill', number: 2},
      label: {show: !compactMap, position: 'right', formatter: '{b}', fontSize: 12,
        color: '#1d454b', textBorderColor: '#ffffff', textBorderWidth: 3},
      labelLayout: {hideOverlap: true},
      emphasis: {scale: 1.2}
    };
  }

  function cityOption(list) {
    return {
      tooltip: {
        ...mapTooltip,
        formatter: p => {
          const d = p.data;
          if (!d?.code) return '';
          return '<b>' + d.name + '</b>（' + d.province + '）<br/>AQI ' + fmt(d.value[2], 0) +
            ' · ' + levelText(d.level) + '<br/>观测 ' + fmtTime(d.time);
        }
      },
      geo: {
        ...mapLayout, silent: true,
        itemStyle: mapLand,
        emphasis: { disabled: true }
      },
      series: [citySeries(list)]
    };
  }

  function visiblePoints() {
    return mode === 'prov' && provinceFilter ? cities.filter(c => c.province === provinceFilter) : cities;
  }

  function publicPointOption() {
    const range = {show: true, axisLabel: {fontSize: compactMap ? 9 : 11}, splitLine: {lineStyle: {color: '#e4efed'}}};
    return {
      ...cityOption(visiblePoints()), geo: undefined, animation: !reduceMotion?.matches,
      grid: {left: compactMap ? 42 : 57, right: 38, top: 23, bottom: 45},
      xAxis: {...range, type: 'value', min: 70, max: 135, name: '东经', nameLocation: 'middle', nameGap: 29},
      yAxis: {...range, type: 'value', min: 18, max: 53, name: '北纬', nameGap: 7},
      dataZoom: [{type: 'inside', xAxisIndex: 0, yAxisIndex: 0, zoomOnMouseWheel: false, moveOnMouseMove: true}]
    };
  }

  function provinceOption(list) {
    const data = list.map(p => ({ name: p.province, value: p.aqi, cities: p.cities,
                                  max: p.aqi_max, min: p.aqi_min, cityList: p.city_list }));
    return {
      tooltip: {
        ...mapTooltip,
        formatter: p => {
          const d = p.data;
          if (!p.name) return '';
          if (!d) return '<b>' + p.name + '</b><br/>无观测数据';
          return '<b>' + d.name + '</b><br/>城市数 ' + d.cities +
            '<br/>AQI 均值 ' + fmt(d.value, 1) + '（' + d.min + '—' + d.max + '）' +
            '<br/><span style="color:#3f6765">点击查看该省城市</span>';
        }
      },
      visualMap: {
        min: 20, max: 100, show: false,
        inRange: { color: provinceColors }
      },
      series: [{
        id: 'provinces', type: 'map', ...mapLayout,
        label: { show: !compactMap, formatter: p => p.data?.cities ? p.name : '',
                 fontSize: 11, color: '#102c37', textBorderColor: '#ebf9f3', textBorderWidth: 2 },
        labelLayout: { hideOverlap: true },
        itemStyle: mapLand,
        emphasis: { label: { show: true }, itemStyle: { borderColor: '#295d56', borderWidth: 2 } },
        data: data
      }]
    };
  }

  function applyFilter() {
    stopRankMotion();
    let filteredCities = cities;
    if (provinceFilter) {
      const prov = provinces.find(p => p.province === provinceFilter);
      const list = prov ? prov.city_list : [];
      filteredCities = list.map(c => {
        const hit = cities.find(x => x.code === c.code) || {};
        return Object.assign({}, hit, c);
      });
      rankTitle.textContent = provinceFilter + ' · 城市明细';
      rankChartTitle.textContent = '入选城市 AQI';
      backBar.hidden = false;
    } else {
      rankTitle.textContent = '最新观测排名';
      rankChartTitle.textContent = 'AQI 前 10 城';
      backBar.hidden = true;
    }
    const sorted = filteredCities.slice().sort((a, b) => (b.aqi ?? -Infinity) - (a.aqi ?? -Infinity));
    renderTable(sorted);
    renderRankChart(sorted);
    provinceSelect.value = provinceFilter;
    rankScroll.scrollTop = 0;
    syncRanking();
  }

  function draw() {
    if (!geoReady) return;
    mapZoom = 1;
    updateZoomButtons();
    mapChart.off('click');
    if (publicView) {
      mapPulsing = shouldPulse();
      mapChart.setOption(publicPointOption(), true);
      mapChart.on('click', p => openCity(p.data?.code));
    } else if (mode === 'city') {
      mapPulsing = shouldPulse();
      mapChart.setOption(cityOption(cities), true);
      mapChart.on('click', p => openCity(p.data?.code));
    } else {
      mapChart.setOption(provinceOption(provinces), true);
      mapChart.on('click', p => {
        if (!provinces.some(item => item.province === p.name)) return;
        selectProvince(p.name);
      });
    }
  }

  function openCity(code) {
    if (code) location.href = atlasPath('/city?code=' + encodeURIComponent(code));
  }

  function selectProvince(name) {
    provinceFilter = name;
    applyFilter();
    if (publicView) draw();
    if (name) document.getElementById('ranking').scrollIntoView();
  }

  function updateZoomButtons() {
    zoomIn.disabled = !geoReady || mapZoom >= maxZoom;
    zoomOut.disabled = zoomReset.disabled = !geoReady || mapZoom <= 1;
  }

  function changeZoom(next, x = mapChart.getWidth() / 2, y = mapChart.getHeight() / 2) {
    if (!geoReady || !mapCanPan?.matches) return;
    const target = Math.max(1, Math.min(maxZoom, next));
    if (target === mapZoom) return;
    if (target === 1) { draw(); return; }
    if (publicView) {
      const span = 100 / target, start = (100 - span) / 2;
      mapChart.dispatchAction({type: 'dataZoom', dataZoomIndex: 0, start, end: start + span});
      mapZoom = target;
      updateZoomButtons();
      return;
    }
    if (mapZoom === 1) {
      const view = {roam: 'move'};
      mapChart.setOption(mode === 'city' ? {geo: view} : {series: [{id: 'provinces', ...view}]});
    }
    mapChart.dispatchAction({type: 'geoRoam', componentType: mode === 'city' ? 'geo' : 'series',
      zoom: target / mapZoom, originX: x, originY: y});
    mapZoom = target;
    updateZoomButtons();
  }

  zoomIn.onclick = () => changeZoom(mapZoom * 1.25);
  zoomOut.onclick = () => changeZoom(mapZoom / 1.25);
  zoomReset.onclick = draw;
  mapEl.addEventListener('wheel', event => {
    if (!geoReady || !mapCanPan?.matches || event.ctrlKey || event.metaKey || !event.deltaY ||
        Math.abs(event.deltaX) > Math.abs(event.deltaY)) return;
    const out = event.deltaY > 0;
    // At the base view, a downward scroll continues the page as usual.
    if (out && mapZoom <= 1) return;
    event.preventDefault();
    const rect = mapEl.getBoundingClientRect();
    const pixels = Math.abs(event.deltaY) * (event.deltaMode === 1 ? 16 : event.deltaMode === 2 ? 120 : 1);
    const scale = Math.exp(Math.min(.30, pixels * .0022));
    changeZoom(mapZoom * (out ? 1 / scale : scale), event.clientX - rect.left, event.clientY - rect.top);
  }, {passive: false});
  mapCanPan?.addEventListener('change', draw);
  updateZoomButtons();

  function renderTable(list) {
    const tbody = document.querySelector('#rankTable tbody');
    tbody.innerHTML = list.length ? list.map(c => {
      const time = fmtTime(c.time);
      const dateTime = /^\d{4}-\d{2}-\d{2} \d{2}:\d{2}$/.test(time)
        ? '<time datetime="' + time.replace(' ', 'T') + '+08:00" class="rank-time">' + time.slice(0, 10) + ' <span>' + time.slice(11) + '</span></time>'
        : '—';
      return '<tr><td><a href="' + atlasPath('/city?code=' + encodeURIComponent(c.code)) + '">' + c.name + '</a></td><td class="rank-province">' + (c.province || '—') + '</td>' +
        '<td class="num">' + fmt(c.aqi, 0) + '</td><td>' + tagFor(c.level) + '</td><td>' + dateTime + '</td></tr>';
    }).join('') : '<tr><td colspan="5" class="small">暂无城市观测</td></tr>';
  }

  function renderRankChart(sorted) {
    const valid = sorted.filter(c => c.aqi != null);
    const groups = Object.keys(LEVEL_TEXT).map(level => ({
      label: levelText(level), color: levelColor(level), n: valid.filter(c => Number(c.level) === Number(level)).length
    }));
    const ungrouped = sorted.length - groups.reduce((sum, group) => sum + group.n, 0);
    if (ungrouped) groups.push({label: '未分级', color: levelColor(null), n: ungrouped});
    rankBreakdown.hidden = !sorted.length;
    rankLevels.innerHTML = groups.map(g => '<li><span class="rank-level-dot" style="background:' + g.color + '"></span>' +
      '<span>' + g.label + '</span><strong>' + g.n + '</strong></li>').join('');
    rankTrack.innerHTML = groups.filter(g => g.n).map(g => '<span style="flex-grow:' + g.n + ';background:' + g.color + '"></span>').join('');

    const top = valid.slice(0, 10);
    rankChartEl.style.setProperty('--rank-chart-height', Math.max(148, 57 + top.length * 31) + 'px');
    if (!rankChart) {
      rankChart = echarts.init(rankChartEl);
      rankChart.on('click', p => openCity(p.data?.code));
    } else rankChart.resize();
    rankChart.setOption({
      animation: !reduceMotion?.matches,
      tooltip: {...mapTooltip, formatter: p => p.data?.code ? '<b>' + p.name + '</b><br/>AQI ' +
        fmt(p.data.value[0], 0) + ' · ' + levelText(p.data.level) + '<br/>' + fmtTime(p.data.time) : ''},
      grid: {left: 58, right: 44, top: 12, bottom: 30},
      xAxis: {type: 'value', min: 0, max: ({max}) => Math.max(50, Math.ceil(max / 20) * 20),
        axisLabel: {color: '#536d70'}, splitLine: {lineStyle: {color: '#e4efed'}}},
      yAxis: {type: 'category', data: top.map(c => c.name), inverse: true,
        axisLabel: {color: '#23484b'}, axisTick: {show: false}, axisLine: {show: false}},
      graphic: top.length ? [] : [{type: 'text', left: 'center', top: 'middle',
        style: {text: '暂无有效 AQI', fill: '#536d70', fontSize: 13}}],
      series: [{type: 'custom', cursor: 'pointer', encode: {x: 0, y: 1},
        data: top.map((c, row) => ({name: c.name, code: c.code, level: c.level, time: c.time,
          value: [c.aqi, row], itemStyle: {color: levelColor(c.level)}})),
        renderItem: (params, api) => {
          const value = api.value(0), row = api.value(1);
          const [x, y] = api.coord([value, row]);
          const [left] = api.coord([0, row]);
          const color = api.visual('color');
          return {type: 'group', children: [
            {type: 'rect', shape: {x: left, y: y - 12, width: params.coordSys.width + 40, height: 24},
              style: {fill: 'transparent'}, emphasis: {style: {fill: '#e8f3f0'}}},
            {type: 'line', shape: {x1: left, x2: x, y1: y, y2: y},
              style: {stroke: color, lineWidth: 3, opacity: .64}},
            {type: 'circle', shape: {cx: x, cy: y, r: 6}, style: {fill: color, stroke: '#385b57', lineWidth: .9}},
            {type: 'text', style: {x: x + 12, y, text: String(value), fill: '#245055', fontSize: 12, verticalAlign: 'middle'}}
          ]};
        }}]
    }, true);
  }

  function renderCards(list) {
    const valid = list.filter(c => c.aqi != null);
    document.getElementById('cCities').textContent = list.length;
    document.getElementById('cValid').textContent = valid.length;
    document.getElementById('cPolluted').textContent = valid.filter(c => c.aqi > 100).length;
    if (valid.length) {
      const top = valid.reduce((a, b) => (a.aqi > b.aqi ? a : b));
      document.getElementById('cMax').textContent = fmt(top.aqi, 0);
      document.getElementById('cMaxNote').textContent = top.name + ' · ' + levelText(top.level);
    }
  }

  function setMode(next) {
    mode = next; provinceFilter = '';
    const city = mode === 'city';
    (city ? btnCity : btnProv).classList.add('primary');
    (city ? btnProv : btnCity).classList.remove('primary');
    btnCity.setAttribute('aria-pressed', String(city));
    btnProv.setAttribute('aria-pressed', String(!city));
    cityLegend.hidden = !publicView && !city;
    provinceLegend.hidden = publicView || city;
    provinceSelect.hidden = city;
    hint.textContent = city ? '点击城市查看详情' : publicView ? '选择省份，联动点位与排名' : '点击省份查看入选城市';
    if (!rankVisuals.hidden) applyFilter();
    draw();
  }
  btnCity.onclick = () => setMode('city');
  btnProv.onclick = () => setMode('prov');
  provinceSelect.onchange = () => selectProvince(provinceSelect.value);
  btnBack.onclick = () => { provinceFilter = ''; applyFilter(); if (publicView) draw(); };

  async function load() {
    const [ov, pv] = await Promise.all([getJSON('/api/overview'), getJSON('/api/provinces')]);
    cities = ov.cities;
    provinces = pv.provinces;
    provinces.slice().sort((a, b) => a.province.localeCompare(b.province, 'zh-CN')).forEach(p => {
      const option = document.createElement('option');
      option.value = option.textContent = p.province;
      provinceSelect.appendChild(option);
    });
    renderCards(cities);
    rankStatus.hidden = true;
    rankVisuals.hidden = false;
    applyFilter();
    draw();
  }

  async function loadMap() {
    if (publicView) { geoReady = true; return; }
    try {
      const response = await fetch('/static/geo/china.json');
      if (!response.ok) throw new Error('HTTP ' + response.status);
      echarts.registerMap('china', await response.json());
      geoReady = true;
      draw();
    } catch (err) {
      console.error('地图加载失败', err);
      mapEl.innerHTML = '<div class="small" style="padding:20px">地图底图加载失败，排名表仍可用。</div>';
    }
  }

  loadMap();
  load().catch(err => {
    console.error(err);
    rankStatus.hidden = false;
    rankStatus.textContent = '城市观测读取失败，请刷新重试。';
  });

  window.addEventListener('resize', () => {
    mapChart.resize();
    rankChart?.resize();
    const nextCompact = mapEl.clientWidth <= 480;
    if (compactMap !== nextCompact) { compactMap = nextCompact; draw(); }
    syncRanking();
  });
})();
