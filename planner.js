async function apiGet(path) {
  const res = await fetch(path);
  if (!res.ok) throw new Error(`GET ${path} -> ${res.status}`);
  return res.json();
}
async function apiPost(path, body) {
  const res = await fetch(path, { method: 'POST', headers: {'Content-Type':'application/json'}, body: JSON.stringify(body) });
  const json = await res.json().catch(() => ({ ok:false, error:'Invalid JSON response'}));
  if (!json.ok) throw new Error(json.error || `POST ${path} failed`);
  return json;
}
function el(id){ return document.getElementById(id); }

function renderPrograms(programs, current) {
  const sel = el('program_select');
  sel.innerHTML = '';
  programs.forEach(p => {
    const opt = document.createElement('option');
    opt.value = p.name; opt.textContent = p.name;
    sel.appendChild(opt);
  });
  if (current) sel.value = current.name;
}

function renderPlans(result) {
  const plansWrap = el('plans');
  const notesWrap = el('notes');
  const summary = el('summary');
  plansWrap.innerHTML = '';
  notesWrap.innerHTML = '';
  summary.textContent = '';

  (result.notes || []).forEach(n => {
    const d = document.createElement('div');
    d.className = 'warn small';
    d.textContent = n;
    notesWrap.appendChild(d);
  });

  const plans = result.plans || [];
  summary.textContent = plans.length
    ? `Showing ${plans.length} pathway option(s).`
    : 'No pathways generated. Consider increasing Max Plans or adjusting the KB.';

  plans.forEach((plan, idx) => {
    const card = document.createElement('div');
    card.className = 'plan';
    const hdr = document.createElement('h3');
    hdr.innerHTML = `Plan ${idx+1} ${plan.can_graduate ? '<span class="chip" style="background:#eaffea;color:#0a8a00;">Meets All Requirements</span>' : '<span class="chip" style="background:#ffecec;color:#b10e0e;">Still Missing</span>'}`;
    card.appendChild(hdr);

    (plan.courses || []).forEach(c => {
      const row = document.createElement('div');
      row.className = 'course';
      const title = document.createElement('div');
      title.innerHTML = `<strong>${c.code}</strong> — ${c.title}`;
      const meta = document.createElement('div');
      meta.className = 'meta';
      meta.innerHTML = `<div>${c.credits} cr</div><div class="muted">${(c.reasons||[]).join(' · ')}</div>`;
      row.appendChild(title); row.appendChild(meta);
      card.appendChild(row);
    });

    const foot = document.createElement('div');
    foot.className = 'footer';
    const left = document.createElement('div');
    left.className = 'small';
    left.innerHTML = plan.can_graduate
      ? '<span class="ok">Eligible to Graduate if completed</span>'
      : `<span class="bad">Not fully satisfied</span>`;
    const right = document.createElement('div');
    right.className = 'right small';
    right.innerHTML = `<strong>Total Planned Credits:</strong> ${plan.total_credits}`;
    foot.appendChild(left); foot.appendChild(right);
    card.appendChild(foot);

    if (!plan.can_graduate && (plan.still_missing || []).length) {
      const miss = document.createElement('div');
      miss.className = 'small muted';
      miss.style.marginTop = '6px';
      miss.innerHTML = `<div><strong>Still Missing:</strong></div>` + plan.still_missing.map(m => `• (${m.kind}) ${m.details}`).join('<br/>');
      card.appendChild(miss);
    }

    const populateButton = document.createElement('button');
    populateButton.textContent = 'Populate Schedule';
    populateButton.style.marginTop = '10px';
    populateButton.onclick = () => {
      const courseCodes = plan.courses.map(c => c.code);
      localStorage.setItem('whatIfSchedule', JSON.stringify(courseCodes));
      window.location.href = '/';
    };
    card.appendChild(populateButton);

    plansWrap.appendChild(card);
  });
}

async function refreshPrograms() {
  const state = await apiGet('/api/kb/state');
  renderPrograms(state.programs, state.program);
}

async function onGenerate() {
  let transcript = [];
  try {
    transcript = JSON.parse(el('s_transcript').value || '[]');
  } catch {
    return alert('Transcript must be valid JSON array');
  }
  const payload = {
    program: el('program_select').value,
    max_plans: parseInt(el('max_plans').value || '6', 10),
    max_options_per_course: parseInt(el('max_opts').value || '3', 10),
    include_elective_prereqs: el('include_prereqs').value === 'true',
    student: {
      id: el('s_id').value || 'N/A',
      name: el('s_name').value || 'Student',
      program_name: el('program_select').value,
      transcript
    }
  };
  try {
    const res = await apiPost('/api/kb/plans', payload);
    renderPlans(res);
  } catch (e) {
    alert(e.message || String(e));
  }
}

window.addEventListener('DOMContentLoaded', async () => {
  await refreshPrograms();
  el('btn_generate').addEventListener('click', onGenerate);
});