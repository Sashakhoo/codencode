// Portfolio approval. Shared by the teacher LMS (lms.html) and the admin
// dashboard (admin.html), so it uses only what both have: GET, POST, T, I18N.
(() => {
  const TEXT = {   // key: [English, Chinese, Malay]
    'mpr.title': ['Portfolios', '学员作品集', 'Portfolio'],
    'mpr.help': ['Check that the work is the student’s own and that the picture shows no faces, addresses or other private details. Approved projects stay private to the student, their teachers and admins.', '请确认作品由学员本人完成，且图片中没有人脸、住址或其他个人信息。已批准的作品仅学员本人、其导师及管理员可见。', 'Pastikan karya ini hasil pelajar sendiri dan gambar tidak memaparkan wajah, alamat atau maklumat peribadi. Projek yang diluluskan hanya boleh dilihat oleh pelajar, guru mereka dan pentadbir.'],
    'mpr.closed': ['Portfolios are not open to students yet.', '作品集尚未向学员开放。', 'Portfolio belum dibuka kepada pelajar.'],
    'mpr.show': ['Show', '显示', 'Tunjuk'],
    'mpr.f.pending': ['To review', '待审核', 'Untuk disemak'],
    'mpr.f.approved': ['Approved', '已批准', 'Diluluskan'],
    'mpr.f.changes': ['Changes asked', '已要求修改', 'Perlu diubah'],
    'mpr.student': ['Student', '学员', 'Pelajar'],
    'mpr.all': ['All students', '所有学员', 'Semua pelajar'],
    'mpr.none.pending': ['Nothing is waiting for you.', '没有待审核的作品。', 'Tiada projek menunggu semakan.'],
    'mpr.none.approved': ['No approved projects yet.', '暂无已批准的作品。', 'Belum ada projek diluluskan.'],
    'mpr.none.changes': ['No projects are waiting for changes.', '没有等待修改的作品。', 'Tiada projek menunggu perubahan.'],
    'mpr.approve': ['Approve', '批准', 'Luluskan'],
    'mpr.ask': ['Ask for changes', '要求修改', 'Minta perubahan'],
    'mpr.askText': ['Tell the student what to change. They will see this note.', '请告诉学员需要修改的内容，学员会看到此留言。', 'Beritahu pelajar apa yang perlu diubah. Mereka akan melihat nota ini.'],
    'mpr.note': ['Note to the student', '给学员的留言', 'Nota kepada pelajar'],
    'mpr.send': ['Send', '发送', 'Hantar'],
    'mpr.cancel': ['Cancel', '取消', 'Batal'],
    'mpr.by': ['Reviewed by {n}', '审核人：{n}', 'Disemak oleh {n}'],
    'mpr.open': ['Open picture', '打开图片', 'Buka gambar'],
    'mpr.fail': ['Couldn’t load portfolios. Refresh the page to try again.', '无法载入作品集，请刷新页面重试。', 'Portfolio tidak dapat dimuatkan. Muat semula halaman untuk cuba lagi.'],
  };
  ['en', 'zh', 'bm'].forEach((l, i) => { for (const k in TEXT) I18N[l][k] = TEXT[k][i]; });

  const e = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
  const FILTERS = ['pending', 'changes', 'approved'];
  let root = null, D = null, filter = 'pending', student = 0;

  const card = p => `<article class="mpr-card"><a href="${e(p.image)}" target="_blank" rel="noopener" aria-label="${T('mpr.open')}: ${e(p.title)}"><img src="${e(p.image)}" alt="${e(p.title)}" loading="lazy"></a><div class="mpr-body">
      <h3>${e(p.title)}</h3><span class="mpr-mut">${[p.student, p.work, p.course, p.updated].filter(Boolean).map(e).join(' · ')}</span>
      ${p.description ? `<p>${e(p.description)}</p>` : ''}${p.note ? `<div class="mpr-note">${e(p.note)}</div>` : ''}${p.reviewed_by ? `<span class="mpr-mut">${T('mpr.by', {n: () => e(p.reviewed_by)})}</span>` : ''}
      <p class="mpr-err" role="alert"></p><div class="mpr-row mpr-foot">${p.status === 'approved' ? '' : `<button type="button" class="mpr-btn go" onclick="mpReview.approve(${p.id}, this)">${T('mpr.approve')}</button>`}${p.status === 'changes' ? '' : `<button type="button" class="mpr-btn" onclick="mpReview.ask(${p.id})">${T('mpr.ask')}</button>`}</div></div></article>`;

  function render() {
    if (!root || !root.isConnected) return;
    const names = [...new Map(D.projects.map(p => [p.student_id, p.student]))].sort((a, b) => a[1].localeCompare(b[1]));
    if (student && !names.some(n => n[0] === student)) student = 0;
    const mine = D.projects.filter(p => !student || p.student_id === student), rows = mine.filter(p => p.status === filter);
    root.innerHTML = `<div class="mpr">${D.open ? '' : `<div class="mpr-note">${T('mpr.closed')}</div>`}<p class="mpr-mut">${T('mpr.help')}</p>
      <div class="mpr-row"><div class="mpr-row" role="group" aria-label="${T('mpr.show')}">${FILTERS.map(f => `<button type="button" class="mpr-tab" aria-pressed="${f === filter}" onclick="mpReview.filter('${f}')">${T('mpr.f.' + f)} (${mine.filter(p => p.status === f).length})</button>`).join('')}</div>
        <select aria-label="${T('mpr.student')}" onchange="mpReview.student(+this.value)"><option value="0">${T('mpr.all')}</option>${names.map(n => `<option value="${n[0]}" ${n[0] === student ? 'selected' : ''}>${e(n[1])}</option>`).join('')}</select></div>
      ${rows.length ? `<div class="mpr-grid">${rows.map(card).join('')}</div>` : `<div class="mpr-empty">${T('mpr.none.' + filter)}</div>`}</div>`;
  }
  async function load() {
    try { D = await GET('/api/portfolio/review'); }
    catch (err) { root.innerHTML = `<div class="mpr"><div class="mpr-note">${T('mpr.fail')}</div></div>`; return; }
    badge(D.projects);
    render();
  }
  function badge(projects) {
    const el = document.getElementById('mp-review-badge'), n = projects.filter(p => p.status === 'pending').length;
    if (el) { el.textContent = n; el.style.display = n ? '' : 'none'; }
  }
  const decide = (id, approve, note = '') => POST(`/api/portfolio/${id}/decide`, {approve, note, version: D.projects.find(p => p.id === id).version});

  window.mpReview = {
    badge,
    show: el => { root = el; return load(); },
    filter: f => { filter = f; render(); },
    student: id => { student = id; render(); },
    approve: async (id, btn) => {
      btn.disabled = true;
      try { await decide(id, true); await load(); }
      catch (err) { btn.closest('.mpr-body').querySelector('.mpr-err').textContent = err.message; btn.disabled = false; }
    },
    ask: id => {
      const d = document.createElement('dialog');
      d.className = 'mpr-dialog';
      d.innerHTML = `<form><h3>${T('mpr.ask')}</h3><p class="mpr-mut">${T('mpr.askText')}</p><label>${T('mpr.note')}<textarea name="note" rows="4" maxlength="500" required></textarea></label><p class="mpr-err" role="alert"></p>
        <div class="mpr-row mpr-end"><button type="button" class="mpr-btn">${T('mpr.cancel')}</button><button class="mpr-btn go">${T('mpr.send')}</button></div></form>`;
      const f = d.querySelector('form'), [no, go] = f.querySelectorAll('button');
      no.onclick = () => d.close();
      f.onsubmit = async ev => {
        ev.preventDefault();
        go.disabled = true;
        try { await decide(id, false, f.elements.note.value); d.close(); await load(); }
        catch (err) { f.querySelector('.mpr-err').textContent = err.message; go.disabled = false; }
      };
      d.onclose = () => d.remove();
      document.body.append(d);
      d.showModal();
    },
  };
  applyLanguage(window.LANG, {rerender: false});
})();
