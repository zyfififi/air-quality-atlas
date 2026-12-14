/* Local, chart-specific guidance. No chart actions or network requests are issued here. */
(function () {
  const $ = id => document.getElementById(id);
  const read = id => $(id)?.textContent.trim() || '';
  const selected = id => $(id)?.selectedOptions?.[0]?.textContent.trim() || '';
  const pressed = id => $(id)?.getAttribute('aria-pressed') === 'true';
  const city = () => selected('citySelect').split('（')[0] || '所选城市';
  const scope = () => $('epiScope')?.value === 'station' ? '站点小时' : '城市小时';
  const threshold = () => pressed('btn200') ? 200 : 100;
  const guides = {
    mapChart: () => document.body?.dataset?.atlasRoot ? ['31 城样本分布 · 城市点位',
      '按经纬度排列样本城市，颜色对应最后一次有效 AQI 的等级。点气泡可查城市详情，也可从省份菜单筛选排名。'] : pressed('btnProv') ? ['31 城地图 · 省份着色',
      '颜色看的是该省入选城市的 AQI，不是全省平均。点一个省份，下面的排名就会切换到该省的入选城市。'] : ['31 城地图 · 城市气泡',
      '一颗气泡对应一座样本城市，颜色表示该城最后一条有效观测的 AQI 等级。点气泡，就能看这座城的小时变化和监测站点。'],
    rankChart: () => $('backBar')?.hidden === false ? [read('rankTitle') || '入选城市 AQI',
      '这里对比所选省份入选城市的最后有效 AQI。点城市能看详情；各城的实际观测时刻可在旁边的表里查。'] : ['最新观测排名',
      '按各城最后一条有效 AQI 排序，前十图挑出数值最高的城市。上方色条看等级构成，明细表查各城观测时刻。点一个城市可继续往下看。'],
    monthlyChart: ['全国 PM₂.₅ 月度趋势',
      '每个点是生态环境部发布的全国 339 城月度汇总，不是 31 城样本的平均。两种颜色对应新旧标准，换版处不连线。选月份就能查看官方原文。'],
    seriesChart: () => ['污染物与 AQI 时序',
      `这条线是${city()}的${$('metricButtons')?.querySelector('button.primary')?.textContent.trim() || 'AQI'}小时变化。用上方按钮换指标，用底部滑块看某一段。线断开的地方没有有效观测。`],
    weatherChart: () => ['同期气象',
      `这里看${city()}同一时段的气温、湿度和风速，来自城市中心的 ERA5 网格。看风速时读右轴；拖底部滑块只改变这张图的视野。`],
    levelChart: () => ['AQI 等级构成',
      `这个圆环把${city()}有有效 AQI 的观测小时按等级分组。哪一块越大，说明相应等级的小时占比越高；这里数的是小时，不是天数。`],
    stationChart: () => [read('stationViewTitle') || '站点小时曲线',
      `这张图看${selected('stationMetric') || '所选指标'}在固定站点的小时变化。缺测处断线；比较两站均值时，只用两站同一指标都有值的共同小时。导出与上方站点、指标和日期选择一致。`],
    timelineChart: () => ['污染过程时间探索',
      `当前看的是${scope()}中 AQI > ${threshold()} 的连续过程。一粒气泡是一段，横向位置是起始时刻，大小是持续小时，颜色看峰值。拖滑块会按起点筛选，并更新统计、前十和明细。`],
    peakChart: ['AQI 峰值前 10',
      '这是当前城市、阈值、口径和时间选区里，峰值最高的最多十段污染过程。条越长，最高 AQI 越高，但不表示这段持续得更久。'],
    episodeHoursChart: ['过程时段与气象',
      '折线看 31 城在一天各小时中，超出两档阈值的有效观测占比。下面的表用风速和湿度做对照；这个区块是固定汇总，不随上面的选城和滑块变化。'],
    responseChart: () => [read('responseTitle') || '预警案例',
      '底色标出预警窗口，两条线分别看 PM₂.₅ 和风速。下表再对照预警前、中、后各时段。图能说明观测变化，不能单凭它判断变化由措施造成。'],
    radarChart: ['各类污染物特征',
      '一条轮廓代表一种类型，每根轴是一种污染物。沿同一根轴比较，越往外表示相对越高。图上是标准化特征，实际浓度看下方表格，不能拿它判断污染来源。'],
    sizeChart: ['各类型样本占比',
      '每块扇形表示一种污染类型在全部已聚类城市小时样本中的比例。扇形大说明这个组合出现得更多，不代表覆盖了更多城市。'],
    hourChart: ['污染类型 · 24 小时热力图',
      '每列是一天中的一个小时，每行是一种污染类型。同一列里，颜色越深表示该类型占当小时已聚类样本的比例越高。点「显示数值」可直接读百分比。'],
    cityChart: ['各城市的类型构成',
      '每根条代表一座城市，颜色表示不同类型在该城已聚类样本中的占比。图上只放样本数最多的 15 城，条带长短不是浓度高低。'],
    balanceChart: () => ['城市等权与小时池化',
      `当前按${selected('balanceDim') || '区域'}分组对比${selected('balanceMetric') || 'AQI'}。城市等权先算各城均值再平均；小时池化直接把有效小时放在一起平均。看成对的柱子，就知道换权重后差多少。`],
    zoneChart: ['四大区域对比',
      '柱子读左轴，是样本城市有效小时的 AQI 均值；折线读右轴，是 AQI 超过 100 的有效小时占比。两条轴单位不同，别直接比高度。'],
    structChart: ['区域污染物结构',
      '每根轴代表一种污染物。同一根轴越靠外，这个区域在四组样本中的相对水平越高。轴上是标准化值，不能当成污染物浓度。'],
    nsChart: ['南北方对比',
      '两根柱子对比纳入样本的北方和南方城市的 AQI 均值。这里用小时池化，不是整个南方和北方的监测结果。'],
    clusterChart: ['城市群对比',
      '横条对比各城市群所含样本城市的小时池化 AQI 均值。条越长均值越高，但不代表该城市群所有城市的表现。'],
  };

  const bubble = $('mascotChartGuide'), pet = $('mascotLaunch'), space = $('mascotSpace');
  if (!bubble || !pet || !space) return;
  const title = $('mascotChartTitle'), text = $('mascotChartText'), feedback = $('mascotChartFeedback');
  const play = $('mascotChartPlay'), close = $('mascotChartClose');
  const assistant = $('mascotDialog'), journal = $('fieldJournal');
  const voice = window.atlasVoice;
  const hoverDelay = 650, leaveDelay = 1250;
  let active = null, pending = null, pinned = false, wait, linger, frame;

  const available = entry => entry.chart.isConnected && !entry.chart.closest('[hidden]');
  const covered = () => document.hidden || assistant?.open || journal?.open;
  const sayFeedback = message => {
    feedback.textContent = message;
    feedback.hidden = !message;
    requestPlacement();
  };
  function stopSpeech() {
    if (play.getAttribute('aria-pressed') === 'true') voice?.stop();
  }
  function cancelPending() { clearTimeout(wait); pending = null; }
  function cancelLinger() { clearTimeout(linger); }

  function hide(restoreFocus = false) {
    cancelPending(); cancelLinger();
    if (!active) return;
    const previous = active;
    active = null;
    pinned = false;
    stopSpeech();
    previous.button.setAttribute('aria-expanded', 'false');
    bubble.hidden = true;
    pet.classList.remove('is-explaining', 'is-narrating');
    sayFeedback('');
    if (restoreFocus && !covered()) (available(previous) ? previous.button : pet).focus({preventScroll: true});
  }

  // Use the pet's safe area (above the bottom navigation on mobile), not the page scroll coordinates.
  function place() {
    const gap = 8;
    const above = Math.max(0, pet.offsetTop - gap);
    const below = Math.max(0, space.clientHeight - pet.offsetTop - pet.offsetHeight - gap);
    const need = Math.min(280, bubble.scrollHeight + 2);
    const isAbove = above >= need || above >= below;
    const room = isAbove ? above : below;
    const fitBetween = room >= Math.min(need, 150);
    bubble.style.maxHeight = `${Math.min(fitBetween ? room : space.clientHeight, 320)}px`;
    const left = Math.min(pet.offsetLeft + pet.offsetWidth - bubble.offsetWidth, space.clientWidth - bubble.offsetWidth);
    const top = fitBetween && !isAbove ? pet.offsetTop + pet.offsetHeight + gap : Math.max(0, above - bubble.offsetHeight);
    bubble.style.left = `${Math.max(0, left)}px`;
    bubble.style.top = `${top}px`;
  }

  function requestPlacement() {
    if (bubble.hidden || frame !== undefined) return;
    frame = requestAnimationFrame(() => {
      frame = undefined;
      if (!bubble.hidden) place();
    });
  }

  function refreshText() {
    if (!active) return;
    if (covered() || !available(active)) { hide(bubble.contains(document.activeElement)); return; }
    const [heading, explanation] = typeof active.copy === 'function' ? active.copy() : active.copy;
    if (title.textContent === heading && text.textContent === explanation) return;
    stopSpeech();
    title.textContent = heading;
    text.textContent = explanation;
    sayFeedback('');
    // Make the scroll origin predictable when changing charts or filters.
    bubble.scrollTop = 0;
  }

  function show(entry, explicit) {
    if (covered() || !available(entry)) return;
    cancelPending(); cancelLinger();
    if (entry !== active) {
      stopSpeech();
      active?.button.setAttribute('aria-expanded', 'false');
      active = entry;
      entry.button.setAttribute('aria-expanded', 'true');
      sayFeedback('');
    }
    pinned = explicit;
    refreshText();
    bubble.hidden = false;
    pet.classList.add('is-explaining');
    place();
    if (explicit) bubble.focus({preventScroll: true});
  }

  function lingerThenHide() {
    cancelLinger();
    if (active && !pinned) linger = setTimeout(() => { if (!pinned) hide(); }, leaveDelay);
  }

  const entries = [];
  document.querySelectorAll('[data-chart-guide]').forEach(button => {
    const chart = $(button.dataset.chartGuide), copy = guides[button.dataset.chartGuide];
    if (!chart || !copy) return;
    const entry = {chart, button, copy};
    entries.push(entry);
    const hover = event => {
      if (event.pointerType !== 'mouse' || event.buttons || pinned || covered()) return;
      cancelPending(); cancelLinger();
      if (active === entry) return;
      pending = entry;
      wait = setTimeout(() => { if (pending === entry && !pinned) show(entry, false); }, hoverDelay);
    };
    const leave = () => {
      if (pending === entry) cancelPending();
      lingerThenHide();
    };
    chart.addEventListener('pointerenter', hover);
    chart.addEventListener('pointerleave', leave);
    const manipulating = () => {
      if (pending === entry) cancelPending();
      if (!pinned) hide();
    };
    chart.addEventListener('pointerdown', manipulating, {passive: true});
    chart.addEventListener('wheel', manipulating, {passive: true});
    button.addEventListener('click', () => {
      if (active === entry && pinned) hide(true);
      else show(entry, true);
    });
  });

  bubble.addEventListener('pointerenter', () => { cancelPending(); cancelLinger(); });
  bubble.addEventListener('pointerleave', lingerThenHide);
  bubble.addEventListener('focusin', () => { pinned = true; cancelPending(); cancelLinger(); });
  close.addEventListener('click', () => hide(true));
  play.addEventListener('click', () => {
    if (!active) return;
    pinned = true;
    cancelPending(); cancelLinger();
    if (!voice) { sayFeedback('此处暂不支持语音，仍可阅读讲解。'); return; }
    voice.play(text.textContent, play, {
      onSpeaking: value => pet.classList.toggle('is-narrating', value), onFeedback: sayFeedback,
    });
  });
  pet.addEventListener('atlas:pet-position', requestPlacement);
  window.addEventListener('resize', requestPlacement);
  window.addEventListener('scroll', () => { if (!pinned) hide(); }, {passive: true});
  window.addEventListener('pagehide', () => hide());
  document.addEventListener('visibilitychange', () => { if (document.hidden) hide(); });
  document.addEventListener('keydown', event => {
    if (event.key !== 'Escape' || !active || covered() || event.defaultPrevented) return;
    event.preventDefault();
    hide(bubble.contains(document.activeElement));
  });
  document.addEventListener('change', refreshText);

  const refresh = () => {
    entries.forEach(entry => { entry.button.hidden = !available(entry); });
    if (covered()) hide();
    else refreshText();
  };
  const observer = new MutationObserver(refresh);
  // Observe only filter state and changing headings, never the canvas or the whole document.
  ['btnProv', 'btn200', 'backBar', 'rankVisuals', 'responseContent', 'cityContent', 'stationExplore',
    'stationDisplay', 'fieldJournal', 'mascotDialog'].map($).filter(Boolean).forEach(node => {
    observer.observe(node, {attributes: true, attributeFilter: ['aria-pressed', 'hidden', 'open']});
  });
  ['rankTitle', 'metricButtons', 'stationViewTitle', 'responseTitle'].map($).filter(Boolean).forEach(node => {
    observer.observe(node, {childList: true});
  });
  refresh();
})();
