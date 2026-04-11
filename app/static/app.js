const askButton = document.getElementById('askButton');
const results = document.getElementById('results');
const symbolInput = document.getElementById('symbol');
const questionInput = document.getElementById('question');
const traceToggle = document.getElementById('traceToggle');
const tracePanel = document.getElementById('tracePanel');

traceToggle.addEventListener('click', () => {
  const isHidden = tracePanel.classList.contains('hidden');
  tracePanel.classList.toggle('hidden', !isHidden);
  traceToggle.textContent = isHidden ? '收起' : '展开';
});

document.querySelectorAll('.chip').forEach((button) => {
  button.addEventListener('click', () => {
    questionInput.value = button.dataset.question;
  });
});

askButton.addEventListener('click', async () => {
  const symbol = symbolInput.value.trim();
  const question = questionInput.value.trim();
  if (!symbol || !question) {
    alert('请填写股票代码和问题');
    return;
  }

  askButton.disabled = true;
  askButton.textContent = '分析中...';

  try {
    const response = await fetch('/api/ask', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ symbol, question }),
    });
    if (!response.ok) {
      const error = await response.json();
      throw new Error(error.detail || '分析失败');
    }
    const data = await response.json();
    renderResult(data);
    await loadTrace(symbol, question);
  } catch (error) {
    alert(error.message || '分析失败，请稍后重试');
  } finally {
    askButton.disabled = false;
    askButton.textContent = '开始分析';
  }
});

function renderResult(data) {
  results.classList.remove('hidden');
  document.getElementById('answer').textContent = data.answer;
  document.getElementById('recommendation').textContent = `${labelAction(data.recommendation.action)} ｜ 置信度 ${toPercent(data.recommendation.confidence)} ｜ ${data.recommendation.rationale}`;

  const signals = document.getElementById('signals');
  signals.replaceChildren(
    makeListItem(`方向：${labelBias(data.signals.bias)}`),
    makeListItem(`入场提示：${data.signals.entry_hint}`),
    makeListItem(`离场提示：${data.signals.exit_hint}`),
    makeListItem(`风险提示：${data.signals.risk_note}`),
  );

  const evidence = document.getElementById('evidence');
  evidence.replaceChildren(...data.evidence.map(makeEvidenceItem));

  const evaluation = document.getElementById('evaluation');
  evaluation.replaceChildren(...[
    ['相关性', data.evaluation.answer_relevance],
    ['可信度', data.evaluation.answer_groundedness],
    ['时效性', data.evaluation.timeliness],
    ['推荐质量', data.evaluation.recommendation_quality],
  ].map(([label, value]) => makeMetric(label, value)));

  const evaluationNotes = document.getElementById('evaluationNotes');
  const noteItems = data.evaluation.breakdown?.length
    ? data.evaluation.breakdown.map((item) => `${item.label}：${item.summary}`)
    : data.evaluation.notes;
  evaluationNotes.replaceChildren(...noteItems.map(makeListItem));
}

async function loadTrace(symbol, question) {
  try {
    const params = new URLSearchParams({ symbol, question });
    const response = await fetch(`/api/trace/latest?${params.toString()}`);
    if (!response.ok) {
      throw new Error('Trace not found');
    }
    renderTrace(await response.json());
  } catch {
    renderTrace(null);
  }
}

function renderTrace(trace) {
  const summary = document.getElementById('traceSummary');
  const mode = document.getElementById('traceMode');
  const intent = document.getElementById('traceIntent');
  const finalState = document.getElementById('traceFinalState');
  const states = document.getElementById('traceStates');
  const failure = document.getElementById('traceFailure');
  const plan = document.getElementById('tracePlan');
  const expectedTools = document.getElementById('traceExpectedTools');
  const tools = document.getElementById('traceTools');
  const observations = document.getElementById('traceObservations');
  const evaluator = document.getElementById('traceEvaluator');
  const reflection = document.getElementById('traceReflection');

  if (!trace) {
    summary.textContent = '暂时没有可展示的 trace。';
    mode.textContent = '-';
    intent.textContent = '-';
    finalState.textContent = '-';
    states.replaceChildren();
    failure.classList.add('hidden');
    failure.textContent = '';
    plan.replaceChildren();
    expectedTools.replaceChildren();
    tools.replaceChildren();
    observations.replaceChildren();
    evaluator.replaceChildren();
    reflection.replaceChildren();
    tracePanel.classList.add('hidden');
    traceToggle.textContent = '展开';
    return;
  }

  summary.textContent = `${trace.mode} ｜ ${trace.intent} ｜ 最终状态：${trace.final_state} ｜ 最近反思：${trace.reflection?.[trace.reflection.length - 1] || '无'}`;
  mode.textContent = trace.mode;
  intent.textContent = trace.intent;
  finalState.textContent = trace.final_state;
  states.replaceChildren(...(trace.state_transitions || []).map(makeStateItem));
  if (trace.failure_reason) {
    failure.textContent = `Failure: ${trace.failure_reason}`;
    failure.classList.remove('hidden');
  } else {
    failure.textContent = '';
    failure.classList.add('hidden');
  }
  plan.replaceChildren(...trace.plan.map(makeListItem));
  expectedTools.replaceChildren(...(trace.expected_tools || []).map(makeTagItem));
  tools.replaceChildren(...trace.tool_calls.map(makeToolItem));
  observations.replaceChildren(...trace.observations.map((item) => makeListItem(`${item.kind}：${item.summary}`)));
  evaluator.replaceChildren(...(trace.evaluator_decisions || []).map(makeEvaluatorItem));
  reflection.replaceChildren(...trace.reflection.map(makeListItem));
}

function makeListItem(text) {
  const item = document.createElement('li');
  item.textContent = text;
  return item;
}

function makeEvidenceItem(item) {
  const wrapper = document.createElement('div');
  wrapper.className = 'evidence-item';

  const meta = document.createElement('div');
  meta.className = 'evidence-meta';
  meta.textContent = `${item.source} · 相关性 ${toPercent(item.relevance)} · ${item.timestamp}`;

  const content = document.createElement('div');
  content.textContent = item.content;

  wrapper.append(meta, content);
  return wrapper;
}

function makeToolItem(item) {
  const wrapper = document.createElement('div');
  wrapper.className = 'trace-tool';

  const title = document.createElement('div');
  title.className = 'trace-tool-title';
  title.textContent = `${item.name} · ${item.status}`;

  const meta = document.createElement('div');
  meta.className = 'trace-tool-meta';
  const argumentText = Object.keys(item.arguments || {}).length ? JSON.stringify(item.arguments) : '{}';
  meta.textContent = `${argumentText} ｜ ${item.summary}`;

  wrapper.append(title, meta);
  return wrapper;
}

function makeStateItem(item) {
  const wrapper = document.createElement('div');
  wrapper.className = 'trace-state-item';

  const title = document.createElement('div');
  title.className = 'trace-tool-title';
  title.textContent = `${item.state}`;

  const meta = document.createElement('div');
  meta.className = 'trace-tool-meta';
  meta.textContent = `${item.timestamp} ｜ ${item.summary}`;

  wrapper.append(title, meta);
  return wrapper;
}

function makeEvaluatorItem(item) {
  const wrapper = document.createElement('div');
  wrapper.className = 'trace-tool';

  const title = document.createElement('div');
  title.className = 'trace-tool-title';
  title.textContent = `${item.phase} · sufficient=${item.evidence_sufficient} · retry=${item.should_retry}`;

  const meta = document.createElement('div');
  meta.className = 'trace-tool-meta';
  meta.textContent = `count=${item.evidence_count} ｜ top=${toPercent(item.top_relevance)} ｜ ${item.reason}${item.selected_result ? ` ｜ selected=${item.selected_result}` : ''}`;

  wrapper.append(title, meta);
  return wrapper;
}

function makeTagItem(text) {
  const tag = document.createElement('span');
  tag.className = 'trace-tag';
  tag.textContent = text;
  return tag;
}

function makeMetric(label, value) {
  const wrapper = document.createElement('div');
  wrapper.className = 'metric';

  const span = document.createElement('span');
  span.textContent = label;

  const strong = document.createElement('strong');
  strong.textContent = toPercent(value);

  wrapper.append(span, strong);
  return wrapper;
}

function labelAction(action) {
  return {
    buy: '建议买入',
    hold: '建议持有',
    sell: '建议卖出',
    watch: '建议观察',
  }[action] || action;
}

function labelBias(bias) {
  return {
    bullish: '偏多',
    neutral: '中性',
    bearish: '偏空',
  }[bias] || bias;
}

function toPercent(value) {
  return `${Math.round(value * 100)}%`;
}
