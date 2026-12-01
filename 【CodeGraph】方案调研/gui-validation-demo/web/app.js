(() => {
  'use strict';
  const $ = id => document.getElementById(id);
  const names = {capture_consistency:'采集版本一致',business_to_ui:'业务状态映射',amount_matches:'业务金额一致',retry_visibility:'重试入口符合规则',message_complete:'说明文案完整',message_clearance:'说明与商品卡片不重叠'};
  let report = null, activeTab = 'trace', busy = false;
  const boxes = [...document.querySelectorAll('.check input')];
  const svgUrl = svg => 'data:image/svg+xml;charset=utf-8,' + encodeURIComponent(svg);
  const pretty = v => typeof v === 'string' ? v : JSON.stringify(v);
  function setFaults(values) { boxes.forEach(b => { b.checked = values.includes(b.value); }); }
  function invalidate() {
    $('summary').textContent = '配置已改变，请重新运行；下方仍为上次执行证据。';
  }
  function showTab() {
    document.querySelectorAll('[data-tab]').forEach(b => b.setAttribute('aria-selected', String(b.dataset.tab === activeTab)));
    $('trace').hidden = activeTab !== 'trace'; $('data').hidden = activeTab === 'trace';
    if (!report) return;
    const value = activeTab === 'capture' ? {...report.capture, svg:'[完整 SVG 已包含在导出证据包中]'} : report[activeTab];
    if (activeTab !== 'trace') $('data').textContent = JSON.stringify(value,null,2);
  }
  function display(data) {
    report = data;
    $('reference').src = svgUrl(data.reference.svg); $('actual').src = svgUrl(data.capture.svg);
    $('capture-id').textContent = data.capture.captureId;
    $('run-id').textContent = `Run ${data.runId} · ${new Date(data.capturedAt).toLocaleTimeString()}`;
    $('visual-status').textContent = data.review.visualChanged ? '渲染产物发生变化' : '渲染产物与参考一致';
    const verdict = data.review.verdict;
    $('verdict').className = 'verdict ' + verdict.toLowerCase();
    $('verdict').textContent = verdict;
    const failed = data.review.checks.filter(c => !c.passed).length;
    $('summary').textContent = verdict === 'INCONCLUSIVE' ? '采集版本不一致，证据不足。先重新采集，再判断功能是否正确。' : verdict === 'PASS' ? '所有已定义规则通过。仅覆盖本演示规则，不代表完整设计验收。' : `发现 ${failed} 项不符合规则的证据。`;
    $('checks').replaceChildren();
    data.review.checks.forEach(c => {
      const row = document.createElement('div'); row.className = 'check-result';
      const title = document.createElement('div'); title.className = 'check-title';
      const icon = document.createElement('span'); icon.className = c.passed ? 'ok' : 'bad'; icon.textContent = c.passed ? '✓' : '✕';
      const label = document.createElement('span'); label.textContent = names[c.code] || c.code; title.append(icon,label);
      const detail = document.createElement('small'); detail.textContent = c.passed ? `${c.layer} · 符合预期` : `${c.layer} · 预期：${pretty(c.expected)}；实际：${pretty(c.actual)}`;
      row.append(title,detail); $('checks').append(row);
    });
    $('trace').replaceChildren();
    data.trace.forEach(t => {
      const row = document.createElement('div'); row.className = 'trace-row';
      const num = document.createElement('span'); num.className = 'trace-number'; num.textContent = String(t.step).padStart(2,'0');
      const tool = document.createElement('code'); tool.textContent = t.tool;
      const action = document.createElement('span'); action.textContent = t.action;
      const result = document.createElement('small'); result.textContent = t.result; action.append(result);
      row.append(num,tool,action); $('trace').append(row);
    });
    $('export').disabled = false; showTab();
  }
  async function run() {
    if (busy) return;
    busy = true;
    const buttons = [$('run'),$('repair'),$('demo')]; buttons.forEach(b => b.disabled = true);
    $('run').textContent = '采集并验证中…';
    try {
      const res = await fetch('/api/run',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({scenario:$('scenario').value,faults:boxes.filter(b=>b.checked).map(b=>b.value)})});
      const data = await res.json(); if (!res.ok) throw new Error(data.error || '请求失败'); display(data);
    } catch(e) { $('verdict').textContent = '执行失败'; $('verdict').className = 'verdict fail'; $('summary').textContent = e.message; }
    finally { busy = false; buttons.forEach(b => b.disabled = false); $('run').textContent = '运行验证 →'; }
  }
  $('run').addEventListener('click',run);
  $('demo').addEventListener('click',() => { $('scenario').value = 'failed'; setFaults(['missing_button','wrong_amount']); run(); });
  $('repair').addEventListener('click',() => { setFaults([]); run(); });
  $('scenario').addEventListener('change',invalidate); boxes.forEach(b => b.addEventListener('change',invalidate));
  document.querySelectorAll('[data-tab]').forEach(b => b.addEventListener('click',()=>{activeTab=b.dataset.tab;showTab();}));
  $('export').addEventListener('click',()=>{
    if (!report) return;
    const blob = new Blob([JSON.stringify(report,null,2)],{type:'application/json'});
    const url = URL.createObjectURL(blob), a = document.createElement('a'); a.href=url; a.download=`gui-evidence-${report.runId}.json`; a.click(); setTimeout(()=>URL.revokeObjectURL(url),1000);
  });
  run();
})();
