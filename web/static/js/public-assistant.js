/* Browser-only project guide for Pages. Only reads this site's published JSON. */
(() => {
  const has = (text, ...parts) => parts.some(p => text.includes(p));
  const tidy = text => text.normalize('NFKC').toLowerCase().replace(/\s+/g, '');
  const link = (label, url) => ({label, url});
  const home = link('样本观测', '/#observations'), monthly = link('全国月报', '/#national');
  const methods = link('数据说明', '/#data-method'), episodes = link('污染与防控', '/episodes');
  const clusters = link('污染特征聚类', '/clusters'), region = link('双权重对比', '/region#balance');
  const cityLink = city => link(city.name + '详情', '/city?code=' + city.code);
  const stationLink = city => link('同城站点对比', '/city?code=' + city.code + '&station=both#stations');
  const reply = (answer, sources = [], city_code) => ({answer, sources, city_code});
  const metrics = [
    ['pm25', 'PM₂.₅', ' µg/m³', 'pm2.5', 'pm25', '细颗粒物'], ['pm10', 'PM₁₀', ' µg/m³', 'pm10'],
    ['so2', 'SO₂', ' µg/m³', 'so2', '二氧化硫'], ['no2', 'NO₂', ' µg/m³', 'no2', '二氧化氮'],
    ['o3', 'O₃', ' µg/m³', 'o3', '臭氧'], ['co', 'CO', ' mg/m³', '一氧化碳'],
    ['temp', '气温', ' °C', '气温', '温度'], ['rh', '湿度', '%', '湿度'],
    ['ws', '风速', ' m/s', '风速'], ['precip', '降水', ' mm', '降水', '降雨'], ['aqi', 'AQI', '', 'aqi', '空气质量指数']
  ];
  const byKey = key => metrics.find(m => m[0] === key);
  const findMetric = q => metrics.find(m => m.slice(3).some(token => q.includes(token))) || (/\bco\b/.test(q) ? byKey('co') : null);
  const display = n => n == null ? '无有效值' : n.toLocaleString('zh-CN', {maximumFractionDigits: 2});
  const mean = values => values.length ? values.reduce((a, b) => a + b, 0) / values.length : null;
  const show = (n, unit) => display(n) + (n == null ? '' : unit);

  window.atlasPublicAsk = async (question, context, signal) => {
    const q = tidy(question), read = path => getJSON('/api/' + path, signal);
    if (has(q, '项目能做什么', '介绍项目', '介绍一下', '你好', '你是谁', '数据来源', '样本范围', '数据范围', '全量')) {
      const m = await read('meta');
      return reply(`可以从 ${m.cities} 城的观测、污染过程、聚类和区域对比入手，再看全国 339 城月报。城市和站点的小时曲线使用批次末 3 天展示样例，报告汇总仍按验收批次。`, [home, monthly, methods]);
    }
    if (has(q, '预测', '明天', '明日', '未来', '预报')) {
      return reply('本站不提供空气质量或天气预测；可以看看已收录的观测与月报。', [home, monthly]);
    }
    if (has(q, '什么是aqi', 'aqi是什么', 'aqi是什么意思')) {
      return reply('AQI 是空气质量指数，没有浓度单位；PM₂.₅ 是细颗粒物浓度。本项目使用来源提供的 AQI，不从单项浓度反推。', [methods]);
    }
    if (has(q, '聚类', '分型', '分出', '污染源')) {
      const {centers} = await read('clusters');
      return reply(`已验收样本分出 ${centers.length} 种污染物组合：${centers.map(x => x.name).join('、')}。这些类型描述污染特征，不是污染源解析，也不是官方等级。`, [clusters]);
    }
    if (has(q, '等权', '池化', '南北', '北方', '南方', '区域', '城市群', '京津冀', '长三角', '珠三角', '成渝', '长江中游') ||
        (context.page === 'region' && has(q, '当前', '这张图'))) {
      const {balanced} = await read('report');
      const dim = has(q, '南北', '北方', '南方') ? '南北' : has(q, '城市群', '京津冀', '长三角', '珠三角', '成渝', '长江中游') ? '城市群' :
        has(q, '区域', '东北', '东部', '中部', '西部') ? '区域' : context.balance_dim || '区域';
      const metric = findMetric(q)?.[0] || context.balance_metric || 'aqi';
      if (!['aqi', 'pm25'].includes(metric)) return reply('双权重图目前可对比 AQI 和 PM₂.₅。', [region]);
      const rows = balanced.filter(r => r.dimension === dim && r.metric === metric);
      return reply(`城市等权是先算各城均值再平均；小时池化是把各城有效小时放在一起平均。\n${dim} · ${byKey(metric)[1]}（等权 / 池化）：` +
        rows.map(r => `${r.group} ${display(r.balanced)} / ${display(r.pooled)}`).join('；') + '。', [region]);
    }

    const {cities} = await read('overview');
    const named = cities.filter(c => q.includes(c.name) || q.includes(c.code));
    const current = named[0] || cities.find(c => c.code === context.city_code);
    if (has(q, '月报', '月度', '全国趋势', '标准换版')) {
      if (named.length) return reply('这个模块提供全国 339 城汇总，不提供单城月报。', [monthly, cityLink(named[0])]);
      const {monthly: rows} = await read('report');
      const wanted = [...new Set(Array.from(q.matchAll(/(20\d{2})(?:年|[-/.])(\d{1,2})(?:月|(?!\d))/g), m => `${m[1]}-${m[2].padStart(2, '0')}`))];
      if (wanted.length > 4) return reply('一次可核对至多四个月，完整序列请查看月报曲线。', [monthly]);
      const found = wanted.map(month => rows.find(r => r.month === month));
      if (found.some(r => !r)) return reply('未收录 ' + wanted.filter((_, i) => !found[i]).join('、') + ' 的月报。', [monthly]);
      if (!wanted.length) {
        const latest = rows.at(-1);
        return reply(`全国月报覆盖 ${rows[0].month} 至 ${latest.month}，共 ${rows.length} 个月。图按新旧标准分段，换版处不连线。`, [monthly, link('末月官方原文', latest.url)]);
      }
      const note = new Set(found.map(r => r.standard)).size > 1 ? '\n这些月份标准不同，仅并列展示。' : '';
      return reply(found.map(r => `${r.month}：${display(r.pm25)} µg/m³（全国 ${r.cities} 城）。`).join('\n') + note,
        [monthly, ...found.map(r => link(`${r.month} 官方月报`, r.url))]);
    }
    if (has(q, '预警', '防控成效', '政策') || (context.page === 'episodes' && q.includes('案例'))) {
      const {response: event} = await read('report');
      if (current && current.code !== event.city_code) {
        return reply(`本站没有收录${current.name}的预警对照，不会用北京案例替代。`, [episodes], current.code);
      }
      return reply(`${event.title}前、中、后的 PM₂.₅ 小时均值依次为 ${event.windows.map(r => display(r.pm25_mean)).join('、')} µg/m³。同期气象也变了，不能从前后差异判断措施的因果效果。`,
        [link('预警案例', '/episodes#response'), ...event.sources.slice(0, 2).map(x => link(x.label, x.url))]);
    }
    if (has(q, '过程', '持续', '超阈值') || /aqi[>≥]\d+/.test(q)) {
      const explicit = q.match(/aqi[>≥](\d+)/)?.[1];
      if (explicit && !['100', '200'].includes(explicit)) return reply('污染过程提供 AQI > 100 与 > 200 两档。', [episodes]);
      const scope = q.includes('站点') ? 'station' : q.includes('城市小时') ? 'city' : context.scope || 'city';
      const threshold = explicit || context.threshold || 100;
      const data = await read(`episodes?scope=${scope}&threshold=${threshold}`);
      const records = current ? data.items.filter(e => e.code === current.code) : data.items;
      return reply(`${current ? current.name : '所选样本'}按${scope === 'station' ? '站点小时' : '城市小时'}、AQI > ${threshold} 识别出 ${records.length} 段过程（完整时间范围）。` +
        (records.length ? `最长 ${Math.max(...records.map(e => e.hours))} 小时，最高峰值 ${Math.max(...records.map(e => e.peak))}。` : ''), [episodes], current?.code);
    }
    if (!named.length && has(q, '排名', '榜单', '哪座城市', '哪个城市')) {
      const top = cities.filter(c => c.aqi != null).sort((a, b) => b.aqi - a.aqi).slice(0, 3);
      return reply(`排名按各城最后有效 AQI 排序。前三位：${top.map(c => `${c.name} ${display(c.aqi)}`).join('、')}。各城观测时刻见表。`, [home]);
    }
    if (current && (has(q, '站点', '两站', '哪个站', '此站', '所选站') || (context.station && has(q, '这个站', '这个指标')))) {
      const data = await read(`city/${current.code}/stations`);
      const inContext = current.code === context.city_code;
      if (has(q, '哪些', '几个', '多少个', '怎么找') || !has(q, '对比', '比较', '均值', '平均', '当前站', '这个站', '所选站') && !findMetric(q)) {
        return reply(`${current.name}的两个固定站点：${data.stations.map(s => s.name).join('、')}。打开曲线可比较共同有效小时。`, [stationLink(current)], current.code);
      }
      const [metric, label, unit] = findMetric(q) || byKey(inContext ? context.station_metric : '') || byKey('aqi');
      const start = inContext && context.station_from || data.start.slice(0, 10);
      const end = inContext && context.station_to || data.end.slice(0, 10);
      const both = has(q, '两站', '对比', '比较');
      const chosen = data.stations.filter(s => both || !inContext || !context.station || context.station === 'both' || s.code === context.station);
      const series = chosen.map(s => new Map(s.series.filter(p => p.t.slice(0, 10) >= start && p.t.slice(0, 10) <= end && p[metric] != null).map(p => [p.t, p[metric]])));
      const times = [...(series[0]?.keys() || [])].filter(t => series.every(s => s.has(t)));
      const lines = chosen.map((s, i) => `${s.name}：${show(mean(times.map(t => series[i].get(t))), unit)}`).join('；');
      return reply(`展示样例 ${start} 至 ${end}，${times.length} 个${chosen.length > 1 ? '共同' : ''}有效小时。${times.length ? `${label}均值：${lines}。` : '没有足够的有效观测来比较。'}`, [stationLink(current)], current.code);
    }
    if (current && (findMetric(q) || has(q, '最新', '平均', '最高', '最大', '最低', '最后', '当前城市', '观测', '对比'))) {
      if (/20\d{2}(?:年|[-/])|\d{1,2}月\d{1,2}|上周|前天|昨晚|同比|环比/.test(q)) {
        return reply('指定日期请到图表查看；问答不会用其他日期的数值代替。', [cityLink(current)]);
      }
      const [metric, label, unit] = findMetric(q) || byKey('aqi');
      const average = has(q, '平均', '均值'), high = has(q, '最高', '最大', '峰值'), low = has(q, '最低', '最小');
      const targets = named.length ? named : [current];
      if (targets.length > 3) return reply('一次可对照至多三座城市。', [home]);
      const lines = await Promise.all(targets.map(async c => {
        if (metric === 'aqi' && !average && !high && !low) return `${c.name}：${label} ${display(c.aqi)}（${fmtTime(c.time)}）。`;
        const detail = await read('city/' + c.code), stats = detail.aqi_summary;
        if (metric === 'aqi' && (average || high)) {
          return `${c.name}：验收批次 ${label} ${average ? '均值 ' + display(stats.mean) : '最高 ' + display(stats.max)}（${display(stats.valid)} 个有效小时）。`;
        }
        const points = detail.series.filter(r => r[metric] != null), values = points.map(r => r[metric]);
        if (!values.length) return `${c.name}：展示样例没有有效的 ${label}。`;
        const value = average ? mean(values) : high ? Math.max(...values) : low ? Math.min(...values) : values.at(-1);
        return `${c.name}：展示样例 ${label} ${average ? '均值 ' : high ? '最高 ' : low ? '最低 ' : ''}${show(value, unit)}${average || high || low ? '' : `（${fmtTime(points.at(-1).t)}）`}。`;
      }));
      return reply(lines.join('\n'), targets.map(cityLink), targets.length === 1 ? current.code : undefined);
    }
    return reply('我暂时没有匹配到这条问题。试试「郑州最新 AQI 是多少」「2023 年 10 月全国月报是多少」，或到图旁点「讲图」。', [home, monthly]);
  };
})();
