// Member Club phase 3 for admins: intakes, parent links and analytics tabs.
// Loaded after membership-admin.js. Each tab loads its own data when opened.
(() => {
  const TEXT = {   // key: [English, Chinese, Malay]
    'mca.intakes': ['Intakes', '开班', 'Pengambilan'],
    'mca.parents': ['Parents', '家长', 'Ibu bapa'],
    'mca.analytics': ['Analytics', '数据分析', 'Analitis'],
    'mcm.off': ['This is switched off in Settings, so people can’t use it yet.', '此功能在“设置”中已关闭，目前无法使用。', 'Ciri ini dimatikan di Tetapan, jadi belum boleh digunakan.'],
    'mcm.iHelp': ['Members register from their LMS first. On the public date the intake also appears on the form portal. Every sign-up arrives in Registrations for you to approve.', '会员可先在 LMS 中报名；到公开日期后，也会显示在表单门户。所有报名都会进入“报名记录”等待您批准。', 'Ahli mendaftar dahulu dari LMS. Pada tarikh umum, pengambilan turut dipaparkan di portal borang. Setiap pendaftaran masuk ke Pendaftaran untuk kelulusan anda.'],
    'mcm.iAdd': ['Add intake', '添加开班', 'Tambah pengambilan'],
    'mcm.iEdit': ['Edit intake', '编辑开班', 'Sunting pengambilan'],
    'mcm.edit': ['Edit', '编辑', 'Sunting'],
    'mcm.save': ['Save', '保存', 'Simpan'],
    'mcm.iNone': ['No intakes yet.', '暂无开班。', 'Belum ada pengambilan.'],
    'mcm.course': ['Course', '课程', 'Kursus'],
    'mcm.details': ['Day, time and place (optional)', '日期、时间及地点（可选）', 'Hari, masa dan tempat (pilihan)'],
    'mcm.starts': ['First class', '首堂课', 'Kelas pertama'],
    'mcm.memberFrom': ['Members can register from', '会员可报名日期', 'Ahli boleh mendaftar dari'],
    'mcm.publicFrom': ['Everyone can register from', '公开报名日期', 'Semua boleh mendaftar dari'],
    'mcm.dates': ['Members / everyone', '会员 / 公开', 'Ahli / semua'],
    'mcm.seats': ['Places (blank = no limit)', '名额（留空 = 不限）', 'Tempat (kosong = tiada had)'],
    'mcm.tiers': ['Who gets early access', '可优先报名的等级', 'Siapa mendapat akses awal'],
    'mcm.publish': ['Publish: people can see this intake', '发布：对外可见', 'Terbitkan: orang boleh melihat pengambilan ini'],
    'mcm.signups': ['Members / public', '会员 / 公众', 'Ahli / umum'],
    'mcm.places': ['Places', '名额', 'Tempat'],
    'mcm.status': ['Status', '状态', 'Status'],
    'mcm.draft': ['Draft', '草稿', 'Draf'],
    'mcm.live': ['Published', '已发布', 'Diterbitkan'],
    'mcm.over': ['Started', '已开课', 'Telah bermula'],
    'mcm.pHelp': ['A private link lets a parent see one child’s email, phone, payments, lessons, grades, points, rewards, certificates and approved projects. They can’t change anything. Anyone who has the link can open it, so send it only to the parent.', '家长可通过私人链接查看一名孩子的电邮、电话、付款、课程、成绩、积分、奖励、证书及已批准作品，但不能更改任何内容。任何持有链接的人都能打开，请仅发送给家长本人。', 'Pautan peribadi membolehkan ibu bapa melihat e-mel, telefon, bayaran, pelajaran, gred, mata, ganjaran, sijil dan projek diluluskan seorang anak. Mereka tidak boleh mengubah apa-apa. Sesiapa yang memiliki pautan boleh membukanya, jadi hantar kepada ibu bapa sahaja.'],
    'mcm.pAdd': ['Create link', '创建链接', 'Cipta pautan'],
    'mcm.pNone': ['No parent links yet.', '暂无家长链接。', 'Belum ada pautan ibu bapa.'],
    'mcm.student': ['Student', '学员', 'Pelajar'],
    'mcm.studentEg': ['Type a name or email', '输入姓名或邮箱', 'Taip nama atau e-mel'],
    'mcm.studentPick': ['Choose a student from the list', '请从列表中选择学员', 'Pilih pelajar daripada senarai'],
    'mcm.for': ['Who is it for?', '给谁使用？', 'Untuk siapa?'],
    'mcm.forEg': ['e.g. Mdm Tan (mother)', '例如：陈女士（母亲）', 'cth. Puan Tan (ibu)'],
    'mcm.created': ['Created', '创建日期', 'Dicipta'],
    'mcm.used': ['Last opened', '最后打开', 'Terakhir dibuka'],
    'mcm.never': ['Not yet', '尚未打开', 'Belum'],
    'mcm.cancelLink': ['Cancel link', '取消链接', 'Batalkan pautan'],
    'mcm.qCancel': ['Cancel the link for {n}?', '确定取消 {n} 的链接？', 'Batalkan pautan untuk {n}?'],
    'mcm.qCancelText': ['It stops working at once and can’t be turned back on. You can create a new one.', '链接将立即失效且无法恢复，但您可以创建新链接。', 'Pautan akan berhenti serta-merta dan tidak boleh dihidupkan semula. Anda boleh mencipta yang baharu.'],
    'mcm.ready': ['Link ready', '链接已创建', 'Pautan sedia'],
    'mcm.readyText': ['Copy it now. For safety it won’t be shown again.', '请立即复制。为安全起见，链接不会再次显示。', 'Salin sekarang. Demi keselamatan, ia tidak akan dipaparkan lagi.'],
    'mcm.copy': ['Copy link', '复制链接', 'Salin pautan'],
    'mcm.close': ['Close', '关闭', 'Tutup'],
    'mcm.copied': ['Link copied', '链接已复制', 'Pautan disalin'],
    'mcm.aActive': ['Active members', '有效会员', 'Ahli aktif'],
    'mcm.aFounding': ['{n} Founding Members', '创始会员 {n} 位', '{n} Ahli Pengasas'],
    'mcm.aLogin': ['Logged in, last {n} days', '近 {n} 天登录', 'Log masuk, {n} hari lepas'],
    'mcm.aAttend': ['Attendance, last {n} days', '近 {n} 天出席率', 'Kehadiran, {n} hari lepas'],
    'mcm.aMarks': ['{a} of {b} lessons marked', '已登记 {b} 课中出席 {a} 课', '{a} daripada {b} pelajaran ditanda'],
    'mcm.aNoMarks': ['No attendance marked', '没有出席记录', 'Tiada kehadiran ditanda'],
    'mcm.aMakers': ['Members with a project', '有作品的会员', 'Ahli dengan projek'],
    'mcm.aOf': ['{p}% of active members', '占有效会员 {p}%', '{p}% daripada ahli aktif'],
    'mcm.aJoined': ['New members by month', '每月新会员', 'Ahli baharu mengikut bulan'],
    'mcm.aTiers': ['Active members by tier', '各等级有效会员', 'Ahli aktif mengikut peringkat'],
    'mcm.aUse': ['Use of member benefits', '会员权益使用情况', 'Penggunaan manfaat ahli'],
    'mcm.aReferrals': ['Referrals', '推荐', 'Rujukan'],
    'mcm.aClaims': ['Reward and privilege claims', '奖励及礼遇申请', 'Tuntutan ganjaran dan keistimewaan'],
    'mcm.aProjects': ['Portfolio projects', '作品集作品', 'Projek portfolio'],
    'mcm.aSignups': ['Intake sign-ups', '开班报名', 'Pendaftaran pengambilan'],
    'mcm.aCounts': ['{a} approved or used, {b} waiting, {c} other', '已批准或使用 {a}，待处理 {b}，其他 {c}', '{a} diluluskan atau digunakan, {b} menunggu, {c} lain'],
    'mcm.aBy': ['{a} by members, {b} by the public', '会员 {a}，公众 {b}', '{a} oleh ahli, {b} oleh umum'],
    'mcm.aQuiet': ['Quiet members ({n})', '不活跃会员（{n}）', 'Ahli senyap ({n})'],
    'mcm.aQuietText': ['No login and no class attended in the last {n} days. Worth a message.', '近 {n} 天没有登录或出席课程，建议主动联系。', 'Tiada log masuk dan tiada kelas dihadiri dalam {n} hari lepas. Elok dihubungi.'],
    'mcm.aQuietNone': ['Everyone has been active.', '所有会员均保持活跃。', 'Semua ahli aktif.'],
    'mcm.aFirst': ['Showing the first {n}.', '仅显示前 {n} 位。', 'Memaparkan {n} yang pertama.'],
    'mcm.phone': ['Phone', '电话', 'Telefon'],
    'mcm.lastLogin': ['Last login', '最后登录', 'Log masuk terakhir'],
    'mca.s.priority_open': ['Open Priority Registration', '开放“优先报名”', 'Buka Pendaftaran Keutamaan'],
    'mca.s.priority_openText': ['Members see published intakes and can register before the public.', '会员可查看已发布的开班并优先报名。', 'Ahli melihat pengambilan yang diterbitkan dan boleh mendaftar lebih awal.'],
    'mca.s.parent_access': ['Allow parent links', '启用家长链接', 'Benarkan pautan ibu bapa'],
    'mca.s.parent_accessText': ['Parents can open the private links you create. Turning this off stops every link until you turn it back on.', '家长可打开您创建的私人链接。关闭后所有链接将暂停使用，直至重新开启。', 'Ibu bapa boleh membuka pautan peribadi yang anda cipta. Mematikannya menghentikan semua pautan sehingga dihidupkan semula.'],
    'mca.a.parent_link_added': ['Parent link created', '创建家长链接', 'Pautan ibu bapa dicipta'],
    'mca.a.parent_link_cancelled': ['Parent link cancelled', '取消家长链接', 'Pautan ibu bapa dibatalkan'],
    'mca.a.intake_added': ['Intake added', '添加开班', 'Pengambilan ditambah'],
    'mca.a.intake_changed': ['Intake changed', '更改开班', 'Pengambilan diubah'],
  };
  ['en', 'zh', 'bm'].forEach((l, i) => { for (const k in TEXT) I18N[l][k] = TEXT[k][i]; });

  const {TABS, V, tag, btn, table, ask, data} = mcaKit, e = escHtml, $ = id => document.getElementById(id);
  let D = null;

  const note = key => data().settings[key] ? '' : `<div class="mca-note">${T('mcm.off')}</div>`;
  const sum = (o, ...keys) => keys.reduce((n, k) => n + (o[k] || 0), 0);
  const total = o => Object.values(o).reduce((a, b) => a + b, 0);
  const pct = (a, b) => b ? Math.round(a / b * 100) : 0;

  const tile = (label, value, sub = '') => `<div class="card mca-tile"><span class="mca-mut">${label}</span><b>${value}</b><span class="mca-mut">${sub}</span></div>`;
  // Bars inside a table, so every value is also readable as text.
  function bars(title, rows) {
    const max = Math.max(1, ...rows.map(r => r[1]));
    return `<div class="card mca-pad"><h3>${title}</h3><table class="mca-bars">${rows.map(([label, n]) => `<tr title="${label}: ${n}"><th scope="row">${label}</th><td><i style="width:${n / max * 100}%"></i></td><td>${n}</td></tr>`).join('')}</table></div>`;
  }
  const month = s => new Date(s + '-01T00:00').toLocaleDateString({zh: 'zh-CN', bm: 'ms-MY'}[window.LANG] || 'en-MY', {month: 'short', year: 'numeric'});
  const counts = (o, good, wait) => { const a = sum(o, ...good), b = sum(o, ...wait); return T('mcm.aCounts', {a, b, c: total(o) - a - b}); };

  const PAGES = {
    intakes: () => `${note('priority_open')}<p class="mca-mut mca-bar">${T('mcm.iHelp')}</p><div class="mca-bar">${btn(T('mcm.iAdd'), 'mcaM.intake()', 'btn-primary')}</div>
      ${table([T('mcm.course'), T('mcm.starts'), T('mcm.dates'), T('mcm.signups'), T('mcm.places'), T('mcm.status'), ''], D.intakes.map(i => `<tr>
        <td><b>${e(i.course)}</b><div class="mca-mut">${e(i.details)}</div></td><td>${i.starts_on}</td><td>${i.member_from}<div class="mca-mut">${i.public_from}</div></td>
        <td>${i.members} / ${i.public}</td><td>${i.seats === null ? '–' : `${i.members + i.public} / ${i.seats}`}</td>
        <td>${i.over ? tag(T('mcm.over'), 'grey') : i.is_published ? tag(T('mcm.live')) : tag(T('mcm.draft'), 'gold')}</td><td>${btn(T('mcm.edit'), `mcaM.intake(${i.id})`)}</td></tr>`).join(''), T('mcm.iNone'))}`,
    parents: () => `${note('parent_access')}<p class="mca-mut mca-bar">${T('mcm.pHelp')}</p><div class="mca-bar">${btn(T('mcm.pAdd'), 'mcaM.link()', 'btn-primary')}</div>
      ${table([T('mcm.student'), T('mcm.for'), T('mcm.created'), T('mcm.used'), ''], D.links.map(k => `<tr><td><b>${e(k.student)}</b></td><td>${e(k.label)}</td><td>${k.created}</td><td>${k.last_used || `<span class="mca-mut">${T('mcm.never')}</span>`}</td><td>${btn(T('mcm.cancelLink'), `mcaM.cancel(${k.id})`)}</td></tr>`).join(''), T('mcm.pNone'))}`,
    analytics: () => {
      const a = D.attendance, n = D.members.active, share = x => T('mcm.aOf', {p: pct(x, n)});
      const use = (label, all, text) => `<tr><td><b>${label}</b></td><td>${all}</td><td class="mca-mut">${text}</td></tr>`;
      return `<div class="mca-tiles">${tile(T('mcm.aActive'), n, T('mcm.aFounding', {n: D.members.founding}))}${tile(T('mcm.aLogin', {n: D.quiet_days}), D.logged_in, share(D.logged_in))}
          ${tile(T('mcm.aAttend', {n: a.days}), a.marked ? pct(a.attended, a.marked) + '%' : '–', a.marked ? T('mcm.aMarks', {a: a.attended, b: a.marked}) : T('mcm.aNoMarks'))}${tile(T('mcm.aMakers'), D.makers, share(D.makers))}</div>
        <div class="mca-cols">${bars(T('mcm.aJoined'), D.joined.map(j => [month(j.month), j.n]))}${bars(T('mcm.aTiers'), D.tiers.map(t => [e(t.name), t.n]))}</div>
        <h3 class="mca-h">${T('mcm.aUse')}</h3><div class="card"><div class="table-wrap"><table><tbody>
          ${use(T('mcm.aReferrals'), total(D.referrals), counts(D.referrals, ['approved'], ['pending']))}${use(T('mcm.aClaims'), total(D.claims), counts(D.claims, ['approved', 'used'], ['requested']))}
          ${use(T('mcm.aProjects'), total(D.projects), counts(D.projects, ['approved'], ['pending']))}${use(T('mcm.aSignups'), total(D.signups), T('mcm.aBy', {a: D.signups.members, b: D.signups.public}))}</tbody></table></div></div>
        <h3 class="mca-h">${T('mcm.aQuiet', {n: D.quiet_total})}</h3><p class="mca-mut mca-bar">${T('mcm.aQuietText', {n: D.quiet_days})}${D.quiet_total > D.quiet.length ? ' ' + T('mcm.aFirst', {n: D.quiet.length}) : ''}</p>
        ${table([T('mca.member'), T('mca.id'), T('mcm.phone'), T('mcm.lastLogin')], D.quiet.map(q => `<tr><td><b>${e(q.name)}</b></td><td>${e(q.member_id)}</td><td>${e(q.phone)}</td><td>${q.last_login || T('mcm.never')}</td></tr>`).join(''), T('mcm.aQuietNone'))}`;
    },
  };

  async function show(tab) {
    const el = $('mca-' + tab);
    let got;
    try { got = await GET('/api/admin/membership/' + tab); }
    catch (err) { if (el.isConnected) el.innerHTML = `<div class="card mca-empty">${e(err.message)}</div>`; return; }
    if (!el.isConnected) return;        // another tab was opened meanwhile
    D = got;
    el.innerHTML = PAGES[tab]();
  }
  // render() places the empty box first; the data follows.
  const studentLabel = s => `${s.name} (${s.email})`;
  for (const tab in PAGES) TABS[tab] = () => { queueMicrotask(() => show(tab)); return `<div id="mca-${tab}"></div>`; };

  window.mcaM = {
    intake: id => {
      const i = D.intakes.find(x => x.id === id) || {course: '', details: '', starts_on: '', member_from: '', public_from: '', seats: null, tiers: [], is_published: false};
      const date = (name, label) => `<label>${T(label)}<input class="form-input" type="date" name="${name}" value="${i[name]}" required></label>`;
      ask({title: T(id ? 'mcm.iEdit' : 'mcm.iAdd'), ok: T('mcm.save'), body: `
          <label>${T('mcm.course')}<select class="form-select" name="course" required><option value=""></option>${D.courses.map(c => `<option ${c === i.course ? 'selected' : ''}>${e(c)}</option>`).join('')}</select></label>
          <label>${T('mcm.details')}<input class="form-input" name="details" maxlength="120" value="${e(i.details)}"></label>
          ${date('member_from', 'mcm.memberFrom')}${date('public_from', 'mcm.publicFrom')}${date('starts_on', 'mcm.starts')}
          <label>${T('mcm.seats')}<input class="form-input" type="number" name="seats" min="1" max="1000" value="${i.seats ?? ''}"></label>
          <fieldset class="mca-field"><legend>${T('mcm.tiers')}</legend><div class="mca-row">${D.tiers.map(t => `<label class="mca-set"><input type="checkbox" name="tier" value="${t.code}" ${!i.tiers.length || i.tiers.includes(t.code) ? 'checked' : ''}>${e(t.name)}</label>`).join('')}</div></fieldset>
          <label class="mca-set"><input type="checkbox" name="is_published" ${i.is_published ? 'checked' : ''}>${T('mcm.publish')}</label>`,
        onOk: async f => {
          const v = f.elements, body = {tiers: [...f.querySelectorAll('[name=tier]:checked')].map(x => x.value), seats: v.seats.value ? +v.seats.value : null, is_published: v.is_published.checked};
          for (const k of ['course', 'details', 'member_from', 'public_from', 'starts_on']) body[k] = v[k].value;
          await (id ? PUT(`/api/admin/membership/intakes/${id}`, body) : POST('/api/admin/membership/intakes', body));
          toast(T('mca.saved'));
          await show('intakes');
        }});
    },
    link: () => ask({title: T('mcm.pAdd'), ok: T('mcm.pAdd'), body: `
        <label>${T('mcm.student')}<input class="form-input" name="student" list="mcm-students" required autocomplete="off" placeholder="${T('mcm.studentEg')}"></label>
        <datalist id="mcm-students">${D.students.map(s => `<option value="${e(studentLabel(s))}"></option>`).join('')}</datalist>
        <label>${T('mcm.for')}<input class="form-input" name="label" maxlength="80" required placeholder="${T('mcm.forEg')}"></label>`,
      onOk: async f => {
        const typed = f.elements.student.value.trim().toLowerCase(), s = D.students.find(x => studentLabel(x).toLowerCase() === typed);
        if (!s) throw new Error(T('mcm.studentPick'));
        const r = await POST('/api/admin/membership/parents', {student_id: s.id, label: f.elements.label.value});
        await show('parents');
        const d = ask({title: T('mcm.ready'), text: T('mcm.readyText'), ok: T('mcm.copy'), body: `<input class="form-input" readonly name="url" value="${e(r.url)}" onfocus="this.select()">`,
          onOk: async g => {
            try { await navigator.clipboard.writeText(r.url); } catch (err) { g.elements.url.select(); document.execCommand('copy'); }
            toast(T('mcm.copied'));
          }});
        d.querySelector('.btn-secondary').textContent = T('mcm.close');
      }}),
    cancel: id => ask({title: T('mcm.qCancel', {n: V(D.links.find(k => k.id === id).label)}), text: T('mcm.qCancelText'), ok: T('mcm.cancelLink'),
      onOk: async () => { await DELETE(`/api/admin/membership/parents/${id}`); toast(T('mca.saved')); await show('parents'); }}),
  };
  applyLanguage(window.LANG, {rerender: false});
})();
