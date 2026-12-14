/* Local voices only. Speech phrasing is separate from the visible evidence. */
(function () {
  const synth = typeof window.SpeechSynthesisUtterance === 'function' ? window.speechSynthesis : null;
  const configKey = 'aq-atlas-voice-v1';
  const styles = {natural: {rate: 1.02, pitch: 1.03}, gentle: {rate: .9, pitch: 1.01}, bright: {rate: 1.12, pitch: 1.09}};
  let prefs = {};
  let current = null;
  try { prefs = JSON.parse(localStorage.getItem(configKey) || '{}') || {}; } catch (_) { /* optional */ }

  function voices() {
    return (synth?.getVoices() || []).filter(v => v.localService && /^zh(?:[-_]|$)/i.test(v.lang))
      .sort((a, b) => score(b) - score(a) || a.name.localeCompare(b.name, 'zh'));
  }

  function score(voice) {
    return (/^zh[-_]cn$/i.test(voice.lang) ? 4 : 0) + (/natural|neural|增强|自然|premium/i.test(voice.name) ? 2 : 0) + Number(voice.default);
  }

  function configure(voice, pace) {
    prefs = {voice, pace: Object.hasOwn(styles, pace) ? pace : 'natural'};
    try { localStorage.setItem(configKey, JSON.stringify(prefs)); } catch (_) { /* still usable */ }
  }

  function spokenTime(y, m, d, h, minutes) {
    let text = `${y}年${+m}月`;
    if (d !== undefined) text += `${+d}日`;
    if (h === undefined) return text;
    const hour = +h;
    text += hour === 0 ? '凌晨零点' : hour < 6 ? `凌晨${hour}点`
      : hour < 12 ? `上午${hour}点` : hour === 12 ? '中午十二点' : hour < 18 ? `下午${hour - 12}点` : `晚上${hour - 12}点`;
    return text + (+minutes ? `${+minutes}分` : '');
  }

  function prepare(text) {
    const replacements = [
      [/PM\s*[₂2][.．][₅5]/gi, '细颗粒物'], [/PM\s*(?:₁₀|10)(?!\d)/gi, '可吸入颗粒物'],
      [/AQI\s*([>＞≥<＜≤=＝])\s*(\d+)/gi, (_, mark, n) => '空气质量指数' + ({'≥':'达到或超过','<':'低于','＜':'低于','≤':'不超过','=':'等于','＝':'等于'}[mark] || '超过') + n],
      [/\bAQI\b/gi, '空气质量指数'], [/SO[₂2]/gi, '二氧化硫'], [/NO[₂2]/gi, '二氧化氮'], [/O[₃3]/gi, '臭氧'], [/\bCO\b/gi, '一氧化碳'],
      [/[µμu]g\s*\/\s*m[³3]/gi, '微克每立方米'], [/mg\s*\/\s*m[³3]/gi, '毫克每立方米'], [/m\/s\b/gi, '米每秒'], [/°C/g, '摄氏度'],
      [/(\d+(?:\.\d+)?)\s*%/g, '百分之$1'], [/\bCSV\b/gi, '表格文件'],
      [/\b(20\d{2})-(\d{2})(?:-(\d{2})(?:[ T](\d{2}):(\d{2})(?::\d{2})?)?)?/g, (_, ...parts) => spokenTime(...parts.slice(0, 5))],
      [/(?<!\d)(0?[1-9]|1[0-2])-(0?[1-9]|[12]\d|3[01])(?!\d)/g, (_, m, d) => `${+m}月${+d}日`],
      [/(?<=[\d年月日点分])\s*[—–～]\s*(?=\d)/g, '到'],
      [/(?<!\d)([01]?\d|2[0-3])\s*时(?![间段刻期])/g, (all, h, offset, source) =>
        /个\s*$/.test(source.slice(0, offset)) ? all : `${+h}点`],
      [/(?<=\d),(?=\d{3}(?:\D|$))/g, ''], [/[（(]/g, '，'], [/[）)]/g, '，'], [/\n+/g, '。'],
      [/([。！？；])[,，。]+/g, '$1'], [/，{2,}/g, '，'], [/\s+/g, ' '],
    ];
    return replacements.reduce((value, [pattern, replacement]) => value.replace(pattern, replacement), String(text)).trim();
  }

  function finish() {
    const state = current;
    if (!state) return;
    current = null;
    state.btn.textContent = state.label;
    state.btn.setAttribute('aria-pressed', 'false');
    state.callbacks.onSpeaking?.(false);
  }

  function stop() {
    if (!current) return;
    finish();
    synth.cancel();
  }

  function play(text, btn, callbacks = {}) {
    if (current?.btn === btn) { stop(); return; }
    stop();
    callbacks.onFeedback?.('');
    if (!synth) { callbacks.onFeedback?.('这个浏览器不支持播报，文字内容仍可查看。'); return; }
    const all = voices();
    const voice = all.find(v => v.voiceURI === prefs.voice) || all[0];
    if (!voice) { callbacks.onFeedback?.('暂时没有可用的本地中文音色。可在系统里启用中文语音，或继续阅读文字。'); return; }
    const script = prepare(text);
    if (!script) return;
    const utterance = new window.SpeechSynthesisUtterance(script);
    utterance.voice = voice;
    utterance.lang = voice.lang;
    const style = Object.hasOwn(styles, prefs.pace) ? styles[prefs.pace] : styles.natural;
    utterance.rate = style.rate;
    utterance.pitch = style.pitch;
    const state = {utterance, btn, label: btn.textContent, callbacks};
    current = state;
    btn.textContent = '停止播报';
    btn.setAttribute('aria-pressed', 'true');
    utterance.onstart = () => { if (current === state) callbacks.onSpeaking?.(true); };
    utterance.onend = () => { if (current === state) finish(); };
    utterance.onerror = () => {
      if (current !== state) return;
      finish();
      callbacks.onFeedback?.('这次没有播出来。可以换一种中文音色再试。');
    };
    try { synth.speak(utterance); } catch (_) { utterance.onerror(); }
  }

  window.atlasVoice = {play, stop, voices, configure, prepare, prefs: () => ({...prefs}),
    whenVoicesChange: callback => synth?.addEventListener?.('voiceschanged', callback)};
  synth?.getVoices();
})();
