/* The mascot uses site-owned evidence and browser text-to-speech. No client secrets. */
(function () {
  const $ = id => document.getElementById(id);
  const dialog = $('mascotDialog');
  if (!dialog) return;
  const form = $('mascotForm'), input = $('mascotInput'), send = $('mascotSend');
  const log = $('mascotLog'), choices = $('mascotSuggestions'), cloud = $('mascotCloud');
  const launcher = $('mascotLaunch'), feedback = $('mascotFeedback');
  const page = document.body.dataset.page;
  const intro = '嗨，我是小清！想知道哪座城的空气怎么样？可以先从地图选一座城，也可以直接问我。分析页里还藏着我的五个形态，找到它们，就能收集数据线索。';
  const voice = window.atlasVoice;
  const prompts = {
    index: ['这个项目能做什么？', '观测排名怎么看？', '全国月报覆盖哪些月份？'],
    city: ['当前城市最后观测是多少？', '当前城市可以看哪些站点？', '帮我对比两站'],
    episodes: ['筛选下有多少段污染过程？', '当前城市有预警案例吗？', '北京预警前后有什么变化？'],
    clusters: ['项目分出了几类污染特征？', '聚类能说明污染源吗？'],
    region: ['城市等权和小时池化有什么区别？', '南北方的 AQI 有什么差异？']
  };
  let lastTrigger, busy = false, statusPromise, briefing, lastCity = '';

  function setFeedback(text) {
    feedback.textContent = text;
    feedback.hidden = !text;
  }

  function speak(text, button) {
    voice?.play(text, button, {onSpeaking: active => dialog.classList.toggle('is-speaking', active), onFeedback: setFeedback});
  }

  const voicePanel = $('mascotVoicePanel'), voiceToggle = $('mascotVoiceToggle');
  const voiceSelect = $('mascotVoice'), pace = $('mascotPace');
  function refreshVoices() {
    const all = voice?.voices() || [];
    const auto = document.createElement('option');
    auto.value = ''; auto.textContent = all.length ? '自动选择' : '本机暂无中文音色';
    const options = all.map(v => {
      const option = document.createElement('option');
      option.value = v.voiceURI; option.textContent = v.name;
      return option;
    });
    voiceSelect.replaceChildren(auto, ...options);
    const preferred = voice?.prefs();
    voiceSelect.value = all.some(v => v.voiceURI === preferred?.voice) ? preferred.voice : '';
    pace.value = ['natural', 'gentle', 'bright'].includes(preferred?.pace) ? preferred.pace : 'natural';
  }
  voice?.whenVoicesChange(refreshVoices);
  voiceToggle.onclick = () => {
    voicePanel.hidden = !voicePanel.hidden;
    voiceToggle.setAttribute('aria-expanded', String(!voicePanel.hidden));
    if (!voicePanel.hidden) refreshVoices();
  };
  voiceSelect.onchange = pace.onchange = () => {
    voice?.stop();
    voice?.configure(voiceSelect.value, pace.value);
  };
  $('mascotPreview').onclick = e => speak('嗨，我是小清！我们先去看一座城吧。想找监测站？点一下站名，就能看到它自己的曲线。', e.currentTarget);

  function safeSource(source) {
    if (!source || typeof source.url !== 'string' || typeof source.label !== 'string') return null;
    try {
      const url = new URL(atlasPath(source.url), location.href);
      if (url.origin !== location.origin && url.protocol !== 'https:') return null;
      const link = document.createElement('a');
      link.textContent = source.label;
      link.href = url.href;
      if (url.origin !== location.origin) { link.target = '_blank'; link.rel = 'noopener noreferrer'; }
      else link.addEventListener('click', () => dialog.close());
      return link;
    } catch (_) { return null; }
  }

  function appendMessage(kind, text, sources = [], note = '', cloudState = 'off', speech = '') {
    const item = document.createElement('article');
    item.className = 'mascot-msg ' + (kind === 'user' ? 'is-user' : 'is-guide');
    const label = document.createElement('span');
    label.className = 'mascot-msg-label';
    label.textContent = kind === 'user' ? '你' : '小清';
    const paragraph = document.createElement('p');
    paragraph.textContent = text;
    item.append(label, paragraph);
    if (note) {
      const extra = document.createElement('p');
      extra.className = 'mascot-note';
      const tag = document.createElement('strong');
      tag.textContent = 'DeepSeek 补充解读';
      extra.append(tag, document.createTextNode(note));
      item.append(extra);
    } else if (cloudState === 'fallback' || cloudState === 'local-only') {
      const notice = document.createElement('p');
      notice.className = 'mascot-result-status';
      notice.textContent = cloudState === 'fallback' ? 'DeepSeek 暂不可用，已保留本地回答。' : '此问题仅使用本地回答。';
      item.append(notice);
    }
    let speakButton;
    if (kind !== 'user') {
      const actions = document.createElement('div');
      actions.className = 'mascot-links';
      speakButton = document.createElement('button');
      speakButton.type = 'button';
      speakButton.textContent = '语音播报';
      speakButton.setAttribute('aria-pressed', 'false');
      speakButton.addEventListener('click', () => speak(speech || text, speakButton));
      actions.append(speakButton);
      sources.map(safeSource).filter(Boolean).forEach(link => actions.append(link));
      item.append(actions);
    }
    log.append(item);
    // Keep the beginning of a new answer visible, even on a narrow sheet.
    log.scrollTop = item.offsetTop - log.offsetTop - 8;
    return speakButton;
  }

  function show(trigger) {
    if (dialog.open) return;
    lastTrigger = trigger;
    dialog.showModal();
    launcher.setAttribute('aria-expanded', 'true');
    document.body.classList.add('assistant-open');
    if (!briefing) briefing = appendMessage('guide', intro);
    if (cloud && !statusPromise) {
      statusPromise = getJSON('/api/assistant/status').then(state => {
        $('mascotCloudOption').hidden = !state.cloud_available;
      }).catch(() => { statusPromise = null; });
    }
    if (trigger.hasAttribute('data-guide-intro')) speak(intro, briefing);
  }

  document.querySelectorAll('[data-open-assistant]').forEach(trigger => trigger.addEventListener('click', () => show(trigger)));
  $('mascotClose').addEventListener('click', () => dialog.close());
  dialog.addEventListener('click', e => { if (e.target === dialog) dialog.close(); });
  dialog.addEventListener('close', () => {
    launcher.setAttribute('aria-expanded', 'false');
    document.body.classList.remove('assistant-open');
    voice?.stop();
    if (!$('fieldJournal').open) lastTrigger?.focus({preventScroll: true});
  });
  cloud?.addEventListener('change', () => {
    $('mascotPrivacy').hidden = !cloud.checked;
  });

  function context() {
    const city = page === 'city' ? window.atlasCityContext?.() : null;
    const selected = page === 'episodes' ? $('cityFilter')?.value : page === 'index' ? lastCity : '';
    return {page, city_code: selected || '', ...city,
      scope: $('epiScope')?.value || 'city', threshold: $('btn200')?.getAttribute('aria-pressed') === 'true' ? 200 : 100,
      balance_dim: $('balanceDim')?.value, balance_metric: $('balanceMetric')?.value};
  }

  async function ask(question) {
    if (busy || !question.trim() || question.length > 360) return;
    voice?.stop();
    setFeedback('');
    const ctx = context();
    busy = true;
    send.disabled = true;
    send.textContent = '查询中…';
    choices.querySelectorAll('button').forEach(button => { button.disabled = true; });
    appendMessage('user', question);
    const wait = document.createElement('p');
    wait.className = 'mascot-pending';
    wait.textContent = cloud?.checked ? '小清正在核对资料，并尝试补充解读…' : '小清正在查阅项目资料…';
    log.append(wait);
    log.scrollTop = wait.offsetTop - log.offsetTop;
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), 25000);
    try {
      let reply;
      if (atlasRoot()) reply = await window.atlasPublicAsk(question, ctx, controller.signal);
      else {
        const resp = await fetch('/api/assistant', {method: 'POST', headers: {'Content-Type': 'application/json'},
          body: JSON.stringify({question, context: ctx, cloud: cloud.checked}), signal: controller.signal});
        reply = await resp.json();
        if (!resp.ok || typeof reply.answer !== 'string') throw new Error(reply.error || '暂时无法取得回答，请再试一次。');
      }
      wait.remove();
      appendMessage('guide', reply.answer, Array.isArray(reply.sources) ? reply.sources : [], reply.note, reply.cloud, reply.speech);
      if (reply.city_code) lastCity = reply.city_code;
    } catch (err) {
      wait.remove();
      appendMessage('guide', err.name === 'AbortError' ? '查询超时，请再试一次。' :
        (err instanceof TypeError || err instanceof SyntaxError ? '项目资料暂时无法读取，请稍后再试。' : err.message));
    } finally {
      clearTimeout(timeout);
      busy = false;
      send.disabled = false;
      send.textContent = '发送 ↑';
      choices.querySelectorAll('button').forEach(button => { button.disabled = false; });
    }
  }

  (prompts[page] || prompts.index).forEach(question => {
    const button = document.createElement('button');
    button.type = 'button';
    button.textContent = question;
    button.addEventListener('click', () => ask(question));
    choices.append(button);
  });
  form.addEventListener('submit', e => {
    e.preventDefault();
    if (busy || !input.value.trim()) return;
    const question = input.value.trim();
    input.value = '';
    ask(question);
  });
  input.addEventListener('keydown', e => {
    if (e.key === 'Enter' && !e.shiftKey && !e.isComposing && e.keyCode !== 229) {
      e.preventDefault();
      if (!busy && input.value.trim()) form.requestSubmit();
    }
  });
})();
