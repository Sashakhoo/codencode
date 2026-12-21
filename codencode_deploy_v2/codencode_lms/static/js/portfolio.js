// Member Club phase 3: My Portfolio for students, and the teacher's way into
// portfolio-review.js. Loaded after membership.js. Until the page is opened in
// Settings it keeps its "Opening soon" screen.
(() => {
  const TEXT = {   // key: [English, Chinese, Malay]
    'mp.intro': ['Collect your best work here. Only you, your teachers and Codencode Academy can see it.', '在此整理您的最佳作品。只有您、您的导师及 Codencode Academy 可以查看。', 'Kumpulkan karya terbaik anda di sini. Hanya anda, guru anda dan Codencode Academy boleh melihatnya.'],
    'mp.add': ['Add project', '添加作品', 'Tambah projek'],
    'mp.edit': ['Edit project', '编辑作品', 'Sunting projek'],
    'mp.editBtn': ['Edit', '编辑', 'Sunting'],
    'mp.delete': ['Delete', '删除', 'Padam'],
    'mp.approvedList': ['Approved projects', '已批准的作品', 'Projek diluluskan'],
    'mp.waitingList': ['Not approved yet', '尚未批准', 'Belum diluluskan'],
    'mp.none': ['Your portfolio is empty', '您的作品集还是空的', 'Portfolio anda masih kosong'],
    'mp.noneText': ['Add a project you’re proud of. Your teacher checks it before it joins your portfolio.', '添加一件令您自豪的作品，导师审核后即会加入您的作品集。', 'Tambah projek yang anda banggakan. Guru anda akan menyemaknya sebelum ia dimasukkan ke dalam portfolio.'],
    'mp.noCourse': ['You can add projects once you’re enrolled in a course.', '报读课程后即可添加作品。', 'Anda boleh menambah projek selepas mendaftar kursus.'],
    'mp.noneApproved': ['Approved projects will appear here.', '已批准的作品将显示于此。', 'Projek yang diluluskan akan dipaparkan di sini.'],
    'mp.s.pending': ['Waiting for your teacher', '等待导师审核', 'Menunggu guru'],
    'mp.s.approved': ['Approved', '已批准', 'Diluluskan'],
    'mp.s.changes': ['Changes needed', '需要修改', 'Perlu diubah'],
    'mp.note': ['From your teacher', '导师留言', 'Daripada guru anda'],
    'mp.source': ['What is this from?', '作品来自', 'Projek ini daripada?'],
    'mp.sourceKeep': ['Keep as it is', '保持不变', 'Kekalkan'],
    'mp.sourceWork': ['Work you handed in', '已提交的作业', 'Tugasan yang dihantar'],
    'mp.sourceCourse': ['Other work from a course', '课程中的其他作品', 'Karya lain daripada kursus'],
    'mp.title': ['Title', '标题', 'Tajuk'],
    'mp.desc': ['What did you make, and how does it work?', '您制作了什么？它如何运作？', 'Apa yang anda hasilkan, dan bagaimana ia berfungsi?'],
    'mp.image': ['Picture or screenshot', '图片或截图', 'Gambar atau tangkapan skrin'],
    'mp.imageHelp': ['JPG, PNG or WebP, up to 8 MB. Leave out faces, home addresses and passwords.', 'JPG、PNG 或 WebP，最大 8 MB。请勿包含人脸、住址或密码。', 'JPG, PNG atau WebP, sehingga 8 MB. Jangan sertakan wajah, alamat rumah atau kata laluan.'],
    'mp.imageKeep': ['Choose a new one only if you want to replace the current picture.', '仅在需要更换当前图片时选择新图片。', 'Pilih gambar baharu hanya jika anda mahu menggantikannya.'],
    'mp.resend': ['Saving sends this project back to your teacher for approval.', '保存后，作品将重新提交给导师审核。', 'Menyimpan akan menghantar projek ini semula kepada guru untuk kelulusan.'],
    'mp.send': ['Send for approval', '提交审核', 'Hantar untuk kelulusan'],
    'mp.sent': ['Sent to your teacher', '已提交给导师', 'Dihantar kepada guru anda'],
    'mp.cancel': ['Cancel', '取消', 'Batal'],
    'mp.qDelete': ['Delete this project?', '确定删除此作品？', 'Padam projek ini?'],
    'mp.qDeleteText': ['This removes “{t}” and its picture. You can’t undo it. Work you handed in is not affected.', '将删除“{t}”及其图片，且无法恢复。已提交的作业不受影响。', 'Ini memadam “{t}” dan gambarnya. Tindakan ini tidak boleh dibatalkan. Tugasan yang dihantar tidak terjejas.'],
    'mp.deleted': ['Project deleted', '作品已删除', 'Projek dipadam'],
    'mp.certs': ['Certificates', '证书', 'Sijil'],
    'mp.viewCerts': ['View certificates', '查看证书', 'Lihat sijil'],
    'mp.full': ['You’ve reached the limit of {n} projects.', '您已达到 {n} 件作品的上限。', 'Anda telah mencapai had {n} projek.'],
  };
  ['en', 'zh', 'bm'].forEach((l, i) => { for (const k in TEXT) I18N[l][k] = TEXT[k][i]; });

  const $ = id => document.getElementById(id);
  const {I, line, addView} = mcKit;
  const VIEW = 'club-portfolio', soon = VIEW_LOADERS[VIEW];
  const URL_ = '/api/membership/portfolio';
  let D = null;

  const from = p => [p.work, p.course].filter(Boolean).map(esc).join(' · ');
  const tag = s => `<span class="mc-tag ${{pending: 'late', changes: 'mp-warn'}[s] || ''}">${T('mp.s.' + s)}</span>`;
  const card = p => `<article class="mc-sheet mp-card"><img src="${esc(p.image)}" alt="${esc(p.title)}" loading="lazy"><div class="mp-body">
      <div class="mp-top"><h3>${esc(p.title)}</h3>${p.status === 'approved' ? '' : tag(p.status)}</div>${from(p) ? `<span class="mc-mut">${from(p)}</span>` : ''}
      ${p.description ? `<p class="mc-pre">${esc(p.description)}</p>` : ''}${p.note ? `<div class="mc-note"><b>${T('mp.note')}</b><p class="mc-pre">${esc(p.note)}</p></div>` : ''}
      <div class="mc-row mp-foot"><button type="button" class="mc-btn lt" onclick="mp.edit(${p.id})">${T('mp.editBtn')}</button><button type="button" class="mc-link" onclick="mp.remove(${p.id})">${T('mp.delete')}</button></div></div></article>`;
  const grid = rows => `<div class="mp-grid">${rows.map(card).join('')}</div>`;

  function html() {
    const can = D.sources.courses.length, full = D.projects.length >= D.max;
    const add = `<button type="button" class="mc-btn dk" onclick="mp.edit()">${T('mp.add')}</button>`;
    const certs = D.certificates.length ? `<div class="mc-sheet"><h2>${T('mp.certs')}</h2>${D.certificates.map(c => line('cap', esc(c), '')).join('')}<div class="mc-row mc-top"><button type="button" class="mc-btn lt" onclick="switchView('certificates')">${T('mp.viewCerts')}</button></div></div>` : '';
    if (!D.projects.length) return `<div class="mc-sheet mp-none">${I('folder')}<h2>${T('mp.none')}</h2><p class="mc-mut">${T(can ? 'mp.noneText' : 'mp.noCourse')}</p>${can ? add : ''}<p class="mc-mut">${T('mp.intro')}</p></div>${certs}`;
    const done = D.projects.filter(p => p.status === 'approved'), rest = D.projects.filter(p => p.status !== 'approved');
    return `<div class="mc-row mp-head"><p class="mc-mut">${T('mp.intro')}</p>${full ? `<span class="mc-mut">${T('mp.full', {n: D.max})}</span>` : can ? add : ''}</div>
      ${rest.length ? `<h2>${T('mp.waitingList')}</h2>${grid(rest)}` : ''}
      <h2>${T('mp.approvedList')}</h2>${done.length ? grid(done) : `<div class="mc-sheet mc-mut">${T('mp.noneApproved')}</div>`}${certs}`;
  }
  async function load() {
    const el = $('view-' + VIEW);
    try { D = await GET(URL_); }
    catch (e) { el.innerHTML = `<section class="mc"><div class="mc-in"><div class="mc-note">${T('mc.loadFail')}</div></div></section>`; return; }
    if (!D.open) return soon();
    el.innerHTML = `<section class="mc"><div class="mc-in">${html()}</div></section>`;
  }
  VIEW_LOADERS[VIEW] = load;

  // One dialog for the form and the delete question. A failed save keeps it
  // open with everything the student typed.
  function dialog(title, body, ok, run) {
    const d = document.createElement('dialog');
    d.className = 'mc-ask mp-ask';
    d.innerHTML = `<form><h3>${title}</h3>${body}<p class="mp-err" role="alert"></p><div class="mc-row"><button type="button" class="mc-btn lt">${T('mp.cancel')}</button><button class="mc-btn dk">${ok}</button></div></form>`;
    const f = d.querySelector('form');
    f.querySelector('.mc-btn.lt').onclick = () => d.close();
    f.onsubmit = async ev => {
      ev.preventDefault();
      const go = f.querySelector('.mc-btn.dk');
      go.disabled = true;
      try { await run(f); d.close(); load(); }
      catch (e) { f.querySelector('.mp-err').textContent = e.message; go.disabled = false; }
    };
    d.onclose = () => d.remove();
    document.body.append(d);
    d.showModal();
    return f;
  }

  window.mp = {
    edit: id => {
      const p = D.projects.find(x => x.id === id), opt = (o, more = '') => `<option value="${o.value}">${esc(o.title)}${more}</option>`;
      const f = dialog(T(p ? 'mp.edit' : 'mp.add'), `
        <label>${T('mp.source')}<select name="source" ${p ? '' : 'required'}><option value="">${p ? T('mp.sourceKeep') : '—'}</option>
          ${D.sources.work.length ? `<optgroup label="${T('mp.sourceWork')}">${D.sources.work.map(o => opt(o, ' · ' + esc(o.course))).join('')}</optgroup>` : ''}
          <optgroup label="${T('mp.sourceCourse')}">${D.sources.courses.map(o => opt(o)).join('')}</optgroup></select></label>
        <label>${T('mp.title')}<input name="title" maxlength="120" required value="${esc(p ? p.title : '')}"></label>
        <label>${T('mp.desc')}<textarea name="description" rows="4" maxlength="1500">${esc(p ? p.description : '')}</textarea></label>
        <label>${T('mp.image')}<input type="file" name="image" accept="image/jpeg,image/png,image/webp" ${p ? '' : 'required'}></label>
        <img class="mp-preview" alt="" ${p ? `src="${esc(p.image)}"` : 'hidden'}>
        <p class="mc-mut">${T('mp.imageHelp')}${p ? ' ' + T('mp.imageKeep') : ''}</p>${p ? `<div class="mc-note">${T('mp.resend')}</div>` : ''}`,
        T('mp.send'), async form => { await POST(p ? `${URL_}/${p.id}` : URL_, new FormData(form)); showToast(T('mp.sent')); });
      f.elements.image.onchange = () => {
        const file = f.elements.image.files[0], img = f.querySelector('.mp-preview');
        if (img.src.startsWith('blob:')) URL.revokeObjectURL(img.src);
        img.hidden = !file && !p;
        if (file) img.src = URL.createObjectURL(file); else if (p) img.src = p.image;
      };
    },
    remove: id => dialog(T('mp.qDelete'), `<p>${T('mp.qDeleteText', {t: () => esc(D.projects.find(x => x.id === id).title)})}</p>`, T('mp.delete'),
      async () => { await DELETE(`${URL_}/${id}`); showToast(T('mp.deleted')); }),
  };

  // Teachers: the menu entry appears once portfolios are open.
  addView('t-portfolio', () => mpReview.show($('view-t-portfolio')), 'mpr.title');
  window.mpTeacherNav = async () => {
    try {
      const r = await GET('/api/portfolio/review');
      $('mp-teacher-nav').style.display = r.open ? '' : 'none';
      mpReview.badge(r.projects);
    } catch (e) { /* the rest of the LMS works without it */ }
  };
  applyLanguage(window.LANG, {rerender: false});
})();
