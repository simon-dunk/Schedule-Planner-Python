async function apiGet(path) {
  const res = await fetch(path);
  if (!res.ok) throw new Error(`GET ${path} -> ${res.status}`);
  return await res.json();
}
async function apiPost(path, body) {
  const res = await fetch(path, { method: 'POST', headers: {'Content-Type':'application/json'}, body: JSON.stringify(body) });
  let json;
  try { json = await res.json(); } catch { json = { ok:false, error: 'Invalid JSON response' }; }
  if (!json.ok) throw new Error(json.error || `POST ${path} failed`);
  return json;
}

function el(id) { return document.getElementById(id); }
function renderCatalog(catalog) {
  const ul = el('catalog_list');
  ul.innerHTML = '';
  (catalog.courses || []).forEach(c => {
    const li = document.createElement('li');
    const tags = (c.tags || []).map(t => `<span class="pill">${t}</span>`).join(' ');
    li.innerHTML = `<strong>${c.code}</strong> — ${c.title} · <span class="small">${c.credits} cr · ${c.area} · L${c.level}</span> ${tags}`;
    ul.appendChild(li);
  });
}

function renderPrograms(programs) {
  const sel = el('program_select');
  sel.innerHTML = '';
  programs.forEach(p => {
    const opt = document.createElement('option');
    opt.value = p.name;
    opt.textContent = p.name;
    sel.appendChild(opt);
  });
}

function renderRules(program) {
  const ul = el('rules_list');
  ul.innerHTML = '';
  (program.requirements || []).forEach(r => {
    const li = document.createElement('li');
    const type = r.type || 'unknown';
    li.innerHTML = `<strong>${r.name}</strong> <span class="small mono">[${type}]</span>`;
    ul.appendChild(li);
  });
}

function fieldsForRuleType() {
  const type = el('r_type').value;
  const wrap = el('r_fields');
  wrap.innerHTML = '';
  const mk = (label, id, ph='') => {
    const l = document.createElement('label'); l.textContent = label;
    const i = document.createElement('input'); i.id = id; i.placeholder = ph;
    wrap.appendChild(l); wrap.appendChild(i);
  };

  if (type === 'courses') {
    mk('Required Courses (comma-separated)', 'rf_required', 'CS 101, CS 201, CS 301');
    mk('Min Grade (0.0-4.0)', 'rf_min_grade', '0.0');
  } else if (type === 'credits') {
    mk('Min Credits', 'rf_min_credits', '6');
    mk('Area (optional)', 'rf_area', 'CS');
    mk('Level at least (optional)', 'rf_level', '300');
    mk('Tags ANY (optional, comma-separated)', 'rf_tags', 'writing, lab');
  } else if (type === 'gpa') {
    mk('Threshold', 'rf_threshold', '2.0');
    mk('Area (optional; blank = overall)', 'rf_gpa_area', 'CS');
  } else if (type === 'composite') {
    const l = document.createElement('label'); l.textContent = 'Composite JSON (subs array of rules, mode=ALL|ANY|K_OF_N, k optional)';
    const t = document.createElement('textarea'); t.id = 'rf_composite'; t.placeholder = '{"mode":"ALL","subs":[{"type":"courses","name":"Capstone","required_courses":["CS 495"]},{"type":"credits","name":"UD CS ≥ 6","min_credits":6,"area":"CS","level_at_least":300}]}';
    wrap.appendChild(l); wrap.appendChild(t);
  }
}

async function refreshState() {
  const state = await apiGet('/api/kb/state');
  renderCatalog(state.catalog);
  renderPrograms(state.programs);
  el('program_select').value = state.program.name;
  renderRules(state.program);
}

async function onAddCourse() {
  const code = el('c_code').value.trim();
  if (!code) return alert('Course code required');
  const payload = {
    code,
    title: el('c_title').value.trim() || code,
    credits: parseInt(el('c_credits').value || '0', 10),
    area: el('c_area').value.trim(),
    level: parseInt(el('c_level').value || '100', 10),
    tags: (el('c_tags').value || '').split(',').map(s => s.trim()).filter(Boolean)
  };
  await apiPost('/api/kb/add_course', payload);
  await refreshState();
  el('c_code').value = ''; el('c_title').value = ''; el('c_credits').value = '3';
  el('c_area').value = ''; el('c_level').value = '200'; el('c_tags').value = '';
}

async function onSetPrereq() {
  const course = el('p_course').value.trim();
  if (!course) return alert('Target course required');
  let expr;
  try {
    expr = JSON.parse(el('p_expr').value || '{}');
  } catch (e) {
    return alert('Invalid JSON for prereq expression');
  }
  await apiPost('/api/kb/set_prereq', { course_code: course, expr });
  alert('Prerequisite set.');
}

function buildRuleFromUI() {
  const type = el('r_type').value;
  const name = el('r_name').value.trim() || type;
  if (type === 'courses') {
    const required = (el('rf_required').value || '').split(',').map(s => s.trim()).filter(Boolean);
    const min_grade = parseFloat(el('rf_min_grade').value || '0.0');
    return { type, name, required_courses: required, min_grade, enforce_prereqs: true };
  } else if (type === 'credits') {
    const tags = (el('rf_tags').value || '').split(',').map(s => s.trim()).filter(Boolean);
    const level = el('rf_level').value.trim();
    return {
      type, name,
      min_credits: parseInt(el('rf_min_credits').value || '0', 10),
      area: el('rf_area').value.trim() || null,
      level_at_least: level ? parseInt(level, 10) : null,
      tags_any: tags
    };
  } else if (type === 'gpa') {
    const area = el('rf_gpa_area').value.trim();
    return { type, name, threshold: parseFloat(el('rf_threshold').value || '0.0'), in_area: area || null };
  } else if (type === 'composite') {
    let def;
    try { def = JSON.parse(el('rf_composite').value || '{}'); } catch { alert('Invalid composite JSON'); return null; }
    def.type = 'composite';
    def.name = name;
    return def;
  }
  return null;
}

async function onAddRule() {
  const rule = buildRuleFromUI();
  if (!rule) return;
  const program = el('program_select').value;
  await apiPost('/api/kb/add_rule', { program, rule });
  await refreshState();
  el('r_name').value = '';
}

async function onEvaluate() {
  const program = el('program_select').value;
  const student = {
    id: el('s_id').value || 'N/A',
    name: el('s_name').value || 'Student',
    program_name: program,
  };
  let transcript = [];
  try {
    transcript = JSON.parse(el('s_transcript').value || '[]');
  } catch {
    return alert('Transcript must be valid JSON array');
  }
  const res = await apiPost('/api/kb/report', { program, student: { ...student, transcript } });
  const report = res.report;
  el('report_text').textContent = res.text || '';
  const summary = document.createElement('div');
  summary.innerHTML = `
    <div><strong>Program:</strong> ${report.program}</div>
    <div><strong>Eligible:</strong> ${report.can_graduate ? '<span class="ok">YES</span>' : '<span class="bad">NO</span>'}</div>
    <div><strong>Missing items:</strong> ${report.missing_all.length}</div>
  `;
  el('report_summary').innerHTML = '';
  el('report_summary').appendChild(summary);
}

window.addEventListener('DOMContentLoaded', async () => {
  fieldsForRuleType();
  el('r_type').addEventListener('change', fieldsForRuleType);
  el('btn_add_course').addEventListener('click', onAddCourse);
  el('btn_set_prereq').addEventListener('click', onSetPrereq);
  el('btn_add_rule').addEventListener('click', onAddRule);
  el('btn_eval').addEventListener('click', onEvaluate);
  await refreshState();
});
