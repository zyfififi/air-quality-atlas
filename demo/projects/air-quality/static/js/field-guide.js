/* Five optional encounters, saved only in this browser. No analytics or game API. */
(function () {
  const $ = id => document.getElementById(id);
  const journal = $('fieldJournal'), scene = $('fieldScene'), sighting = $('fieldSighting');
  if (!journal || !sighting || typeof journal.showModal !== 'function') return;
  const entries = [
    {id: 'index', no: '01', name: '月迹', place: '全国月报', color: '#83bee9', symbol: '☾',
      href: '/#national', clue: '在全国月度曲线下面。',
      fact: '这条曲线是全国 339 城发布的月报汇总，不是 31 城样本，也不是逐站明细。',
      question: '70 个月的曲线记录了什么？', choices: ['全国发布的 PM₂.₅ 月度汇总', '各个站点的实时 AQI'], correct: 0},
    {id: 'city', no: '02', name: '双栖', place: '固定站点', color: '#7bd2b5', symbol: '⋈',
      href: '/city?code=110000#stations', clue: '去城市页的固定站点表找找。',
      fact: '两站曲线用同一小时对齐；某一站没测到时，曲线留空，不用另一站的值替代。',
      question: '做两站对比时，遇到缺测怎么办？', choices: ['拿另一站的数据补上', '保留为空，不补值'], correct: 1},
    {id: 'episodes', no: '03', name: '风信', place: '预警案例', color: '#efab6b', symbol: '↝',
      href: '/episodes#response', clue: '在污染与防控页的预警案例旁。',
      fact: '预警前后有观测差异，不等于防控措施造成了变化。同期的风速等条件也可能不同。',
      question: '预警解除后数值更低，能否单凭这点判断政策效果？', choices: ['不能，只能做时段对照', '能，下降一定是政策造成的'], correct: 0},
    {id: 'clusters', no: '04', name: '微粒', place: '污染特征', color: '#b6a3eb', symbol: '✳',
      href: '/clusters#patterns', clue: '在聚类页的代表浓度表下面。',
      fact: '聚类把相似的污染物组合分到一起。它不能直接告诉我们污染来自哪里。',
      question: '这些分型能直接判定污染来源吗？', choices: ['能，每类都对应一个来源', '不能，它们描述的是污染物组合'], correct: 1},
    {id: 'region', no: '05', name: '衡衡', place: '城市等权', color: '#ebc675', symbol: '◇',
      href: '/region#balance', clue: '在区域页的双权重对比旁。',
      fact: '城市等权先算每座城市的均值，再平均。观测小时更多的城市也不会因此权重更大。',
      question: '用城市等权时，谁的权重相同？', choices: ['每个有效观测小时', '每座纳入统计的样本城市'], correct: 1},
  ];
  const key = 'aq-atlas-field-v1';
  const local = entries.find(e => e.id === sighting.dataset.habitat);
  const avatar = $('mascotAvatar');
  let storageOk = true, returnTo = null;
  let caught = read();
  let screen = 'journal';

  function read() {
    try {
      const saved = JSON.parse(localStorage.getItem(key) || '[]');
      return new Set(Array.isArray(saved) ? saved.filter(id => entries.some(e => e.id === id)) : []);
    } catch (_) { storageOk = false; return new Set(); }
  }

  function el(tag, name, text) {
    const node = document.createElement(tag);
    if (name) node.className = name;
    if (text) node.textContent = text;
    return node;
  }

  function button(text, action, name = '') {
    const node = el('button', name, text);
    node.type = 'button'; node.onclick = action;
    return node;
  }

  function art(entry) {
    const orb = el('span', 'field-orb');
    orb.style.setProperty('--sprite', entry.color);
    orb.setAttribute('aria-hidden', 'true');
    const img = el('img');
    img.src = avatar.src; img.alt = ''; img.width = 64; img.height = 64;
    orb.append(img, el('i', '', entry.symbol));
    return orb;
  }

  function progress() {
    const badge = $('fieldBadge');
    badge.textContent = caught.size || '!';
    badge.hidden = caught.size === 0 && !local;
    $('mascotField').textContent = `✧ 探索图鉴 ${caught.size}/${entries.length}`;
    const meter = el('progress');
    meter.max = entries.length; meter.value = caught.size;
    meter.setAttribute('aria-label', '精灵收集进度');
    $('fieldProgress').replaceChildren(el('strong', '', `${caught.size} / ${entries.length} 已收集`), meter);
    if (!local) return;
    const found = caught.has(local.id);
    const info = el('span', 'field-sighting-copy');
    info.append(el('strong', '', found ? `已发现 · ${local.name}` : '附近有一只小精灵'),
      el('small', '', found ? '回看这条数据线索' : '查看线索，解锁收集球'));
    const entry = button('', e => open(e.currentTarget, local), 'field-sighting-button');
    entry.setAttribute('aria-haspopup', 'dialog');
    entry.append(art(local), info, el('span', 'field-sighting-arrow', found ? '查看 ↗' : '发现 ↗'));
    sighting.replaceChildren(entry);
    sighting.hidden = false;
  }

  function syncVoice(text, btn) {
    if (!window.atlasVoice) return;
    window.atlasVoice.play(text, btn, {
      onSpeaking: active => journal.classList.toggle('is-speaking', active),
      onFeedback: message => { const feedback = $('fieldSpeechStatus'); if (feedback) feedback.textContent = message; },
    });
  }

  function renderJournal(focus = false) {
    screen = 'journal';
    window.atlasVoice?.stop();
    const grid = el('div', 'field-grid');
    for (const entry of entries) {
      const found = caught.has(entry.id);
      const tile = found ? button('', () => renderEncounter(entry, 'quiz', true), 'field-tile') : el('a', 'field-tile');
      if (tile.tagName === 'A') tile.href = atlasPath(entry.href);
      if (!found && entry.id === local?.id) {
        tile.addEventListener('click', event => {
          if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
          event.preventDefault();
          returnTo = sighting.querySelector('button');
          journal.close();
          sighting.scrollIntoView({block: 'center'});
        });
      }
      tile.classList.toggle('is-caught', found);
      tile.append(art(entry), el('span', 'field-tile-index', `${entry.no} · ${entry.place}`),
        el('strong', '', found ? entry.name : '待发现'), el('small', '', found ? '查看线索' : entry.clue));
      grid.append(tile);
    }
    const hint = caught.size === entries.length ? '五个形态集齐了。随时可以回看它们留下的数据线索。'
      : '到分析页寻找小清的不同形态。每找到一只，就能收集一条数据线索。';
    const saveNote = storageOk ? '进度仅保存在这个浏览器。' : '浏览器无法持久保存进度，当前页面仍可体验。';
    scene.replaceChildren(el('p', 'field-hint', hint), grid, el('p', 'field-save', saveNote));
    if (focus) grid.querySelector('button, a')?.focus();
  }

  function saveCapture(entry) {
    for (const id of read()) caught.add(id);
    caught.add(entry.id);
    try { localStorage.setItem(key, JSON.stringify([...caught])); } catch (_) { storageOk = false; }
    progress();
    renderEncounter(entry, 'caught', true);
  }

  function renderEncounter(entry, stage = 'quiz', focus = false) {
    screen = 'encounter';
    window.atlasVoice?.stop();
    const found = caught.has(entry.id);
    const card = el('section', 'field-encounter' + (stage === 'caught' ? ' field-success' : stage === 'ready' ? ' field-ready' : ''));
    card.style.setProperty('--sprite', entry.color);
    const back = button('← 返回图鉴', () => renderJournal(true), 'field-back');
    const visual = el('div', 'field-visual'); visual.append(art(entry));
    if (stage === 'caught') {
      const trail = el('span', 'field-capture-trail');
      trail.setAttribute('aria-hidden', 'true');
      trail.append(el('i', 'field-ball'), el('b', '', '✦'), el('b', '', '✧'), el('b', '', '✦'));
      visual.append(trail);
    }
    const body = el('div', 'field-detail');
    const heading = el('h3', '', stage === 'caught' ? `捕捉成功 · ${entry.name}` : entry.name);
    heading.tabIndex = -1;
    body.append(el('p', 'field-number', `${entry.no} / 05 · ${entry.place}`),
      heading);
    let target = back;
    if (found) {
      body.append(el('p', 'field-fact', entry.fact));
      const actions = el('div', 'field-actions');
      const listen = button('听它说', e => syncVoice(`我是${entry.name}。${entry.fact}`, e.currentTarget));
      listen.setAttribute('aria-pressed', 'false');
      const data = el('a', '', '回到对应数据 ↗'); data.href = atlasPath(entry.href);
      data.addEventListener('click', () => journal.close());
      actions.append(listen, data);
      const voiceNote = el('p', 'field-save'); voiceNote.id = 'fieldSpeechStatus'; voiceNote.setAttribute('role', 'status');
      body.append(actions, voiceNote);
      target = heading;
    } else if (stage === 'ready') {
      body.append(el('p', 'field-ready-title', '线索答对了！小精灵愿意靠近。'), el('p', 'field-fact', entry.fact));
      const cast = button('', () => saveCapture(entry), 'field-cast');
      const ball = el('i', 'field-ball'); ball.setAttribute('aria-hidden', 'true');
      cast.append(ball, el('span', '', '投出收集球'));
      body.append(cast);
      target = cast;
    } else {
      body.append(el('p', 'field-fact', entry.question));
      const choices = el('div', 'field-choices');
      const hint = el('p', 'field-hint'); hint.setAttribute('role', 'status');
      entry.choices.forEach((choice, index) => choices.append(button(choice, () => {
        if (index !== entry.correct) {
          hint.textContent = '再试一次。' + entry.fact;
          return;
        }
        renderEncounter(entry, 'ready', true);
      })));
      body.append(choices, hint);
    }
    card.append(visual, body);
    scene.replaceChildren(back, card);
    $('fieldFeedback').textContent = stage === 'caught' ? `${entry.name}已收录。${caught.size === entries.length ? '五个形态已集齐。' : ''}` : '';
    if (focus) target.focus();
  }

  function open(trigger, entry) {
    const assistant = $('mascotDialog');
    returnTo = assistant.open ? $('mascotLaunch') : trigger;
    if (assistant.open) assistant.close();
    window.atlasVoice?.stop();
    progress();
    if (entry) renderEncounter(entry);
    else renderJournal();
    if (!journal.open) journal.showModal();
  }

  document.querySelectorAll('[data-open-field]').forEach(trigger => trigger.addEventListener('click', () => open(trigger)));
  $('fieldClose').onclick = () => journal.close();
  journal.addEventListener('click', e => { if (e.target === journal) journal.close(); });
  journal.addEventListener('close', () => {
    window.atlasVoice?.stop();
    if (returnTo?.isConnected) returnTo.focus({preventScroll: true});
    else sighting.querySelector('button')?.focus({preventScroll: true});
  });
  window.addEventListener('storage', e => {
    if (e.key !== key) return;
    caught = read(); progress();
    if (journal.open && screen === 'journal') renderJournal();
  });
  progress();
})();
