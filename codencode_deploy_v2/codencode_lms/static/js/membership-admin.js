// Membership Management for the admin dashboard. Loaded after the main script in
// admin.html and uses its helpers: GET, POST, PUT, T, toast, escHtml, I18N.
(() => {
  const TEXT = {   // key: [English, Chinese, Malay]
    'mca.title': ['Membership', '会员管理', 'Keahlian'],
    'mca.members': ['Members', '会员', 'Ahli'],
    'mca.issue': ['Issue cards', '发放会员卡', 'Keluarkan kad'],
    'mca.settings': ['Settings', '设置', 'Tetapan'],
    'mca.log': ['Activity log', '操作记录', 'Log aktiviti'],
    'mca.off': ['Member Club is hidden from students and the form portal. Turn it on in Settings when you’re ready.', '会员俱乐部目前对学员及表单门户隐藏。准备好后可在“设置”中开启。', 'Kelab Ahli tersembunyi daripada pelajar dan portal borang. Hidupkan di Tetapan apabila anda bersedia.'],
    'mca.search': ['Search name, email or member ID', '搜索姓名、邮箱或会员编号', 'Cari nama, e-mel atau ID ahli'],
    'mca.export': ['Export CSV', '导出 CSV', 'Eksport CSV'],
    'mca.member': ['Member', '会员', 'Ahli'],
    'mca.student': ['Student', '学员', 'Pelajar'],
    'mca.courses': ['Courses', '课程', 'Kursus'],
    'mca.id': ['Member ID', '会员编号', 'ID ahli'],
    'mca.tier': ['Tier', '等级', 'Peringkat'],
    'mca.founding': ['Founding Member', '创始会员', 'Ahli Pengasas'],
    'mca.foundingText': ['A permanent mark, kept through tier changes.', '永久身份标识，更改等级后仍会保留。', 'Pengiktirafan kekal, dikekalkan walaupun peringkat berubah.'],
    'mca.qTier': ['Change {name} to {t}?', '将 {name} 更改为 {t}？', 'Tukar {name} kepada {t}?'],
    'mca.changeTier': ['Change tier', '更改等级', 'Tukar peringkat'],
    'mca.a.tier_points_changed': ['Tier level changed', '更改等级所需积分', 'Mata peringkat ditukar'],
    'mca.a.past_added': ['Past courses sent to Requests', '以往课程已转至待处理', 'Kursus lalu dihantar ke Permintaan'],
    'mca.a.founding_added': ['Made Founding Member', '设为创始会员', 'Dijadikan Ahli Pengasas'],
    'mca.a.founding_removed': ['Founding Member removed', '取消创始会员', 'Ahli Pengasas dibuang'],
    'mca.status': ['Status', '状态', 'Status'],
    'mca.since': ['Since', '入会', 'Sejak'],
    'mca.actions': ['Actions', '操作', 'Tindakan'],
    'mca.active': ['Active', '有效', 'Aktif'],
    'mca.suspended': ['Suspended', '已暂停', 'Digantung'],
    'mca.lessons': ['Lessons', '课时', 'Pelajaran'],
    'mca.newQr': ['Replace QR', '更换二维码', 'Ganti QR'],
    'mca.suspend': ['Suspend', '暂停', 'Gantung'],
    'mca.reactivate': ['Reactivate', '恢复', 'Aktifkan semula'],
    'mca.noMembers': ['No members yet. Start in Issue cards.', '暂无会员，请先在“发放会员卡”中发卡。', 'Belum ada ahli. Mulakan di Keluarkan kad.'],
    'mca.noMatch': ['No members match your search.', '没有符合搜索条件的会员。', 'Tiada ahli sepadan dengan carian.'],
    'mca.issueHelp': ['Check the list, then issue cards to the students you tick. Nothing is issued until you approve it.', '请先核对名单，再为勾选的学员发卡。未经您批准不会发放。', 'Semak senarai, kemudian keluarkan kad kepada pelajar yang ditanda. Tiada kad dikeluarkan tanpa kelulusan anda.'],
    'mca.issueN': ['Issue {n} cards', '发放 {n} 张会员卡', 'Keluarkan {n} kad'],
    'mca.issue1': ['Issue 1 card', '发放 1 张会员卡', 'Keluarkan 1 kad'],
    'mca.selectNone': ['Select students', '请选择学员', 'Pilih pelajar'],
    'mca.selectAll': ['Select everyone who is ready', '全选可发卡学员', 'Pilih semua yang sedia'],
    'mca.check': ['Check', '核查结果', 'Semakan'],
    'mca.proposed': ['{id} (proposed)', '{id}（拟定）', '{id} (cadangan)'],
    'mca.noCandidates': ['No enrolled students to show.', '没有已报名的学员。', 'Tiada pelajar berdaftar untuk dipaparkan.'],
    'mca.showMembers': ['Show existing members', '显示现有会员', 'Tunjuk ahli sedia ada'],
    'mca.v.ready': ['Ready', '可发卡', 'Sedia'],
    'mca.v.member': ['Already a member', '已是会员', 'Sudah menjadi ahli'],
    'mca.v.duplicate': ['Possible duplicate: same name or IC', '可能重复：姓名或证件号相同', 'Mungkin pendua: nama atau IC sama'],
    'mca.v.foon_yew': ['Foon Yew student, no card by default', '宽中夜校学员，默认不发卡', 'Pelajar Foon Yew, tiada kad secara lalai'],
    'mca.v.shared_phone': ['Shares a phone number, maybe a sibling', '与他人共用电话号码，可能为兄弟姐妹', 'Berkongsi nombor telefon, mungkin adik-beradik'],
    'mca.v.inactive': ['Student account is inactive', '学员账号已停用', 'Akaun pelajar tidak aktif'],
    'mca.v.missing': ['Missing: {f}', '缺少：{f}', 'Tiada: {f}'],
    'mca.v.not_paid': ['No paid enrolment', '没有已付款的报名', 'Tiada pendaftaran berbayar'],
    'mca.f.name': ['name', '姓名', 'nama'],
    'mca.f.email': ['email', '邮箱', 'e-mel'],
    'mca.f.phone': ['phone number', '电话号码', 'nombor telefon'],
    'mca.issueAnyway': ['Issue anyway', '仍要发卡', 'Keluarkan juga'],
    'mca.issued': ['Cards issued: {n}', '已发放会员卡：{n}', 'Kad dikeluarkan: {n}'],
    'mca.issuedSkip': ['Cards issued: {n}. Skipped: {s}.', '已发放：{n}，跳过：{s}。', 'Kad dikeluarkan: {n}. Dilangkau: {s}.'],
    'mca.saved': ['Saved', '已保存', 'Disimpan'],
    'mca.qrDone': ['New QR code issued. The old one no longer works.', '已生成新二维码，旧码已失效。', 'Kod QR baharu dikeluarkan. Kod lama tidak lagi berfungsi.'],
    'mca.cancel': ['Cancel', '取消', 'Batal'],
    'mca.reason': ['Reason', '原因', 'Sebab'],
    'mca.qIssue': ['Issue {n} membership cards?', '确定发放 {n} 张会员卡？', 'Keluarkan {n} kad keahlian?'],
    'mca.qIssueText': ['Member IDs are permanent once issued.', '会员编号一经发放即为永久编号。', 'ID ahli adalah kekal selepas dikeluarkan.'],
    'mca.qAnyway': ['Issue a card to {name}?', '确定为 {name} 发放会员卡？', 'Keluarkan kad kepada {name}?'],
    'mca.qAnywayText': ['First make sure this student doesn’t already have another account.', '请先确认该学员没有其他账号。', 'Pastikan dahulu pelajar ini tiada akaun lain.'],
    'mca.qSuspend': ['Suspend {name}?', '确定暂停 {name} 的会籍？', 'Gantung {name}?'],
    'mca.qSuspendText': ['Their card stops working. Courses and learning records are not affected.', '其会员卡将失效，课程与学习记录不受影响。', 'Kad ahli ini tidak lagi berfungsi. Kursus dan rekod pembelajaran tidak terjejas.'],
    'mca.qQr': ['Replace the QR code for {name}?', '确定更换 {name} 的二维码？', 'Ganti kod QR untuk {name}?'],
    'mca.qQrText': ['Downloaded or printed cards will stop working.', '已下载或打印的会员卡将失效。', 'Kad yang telah dimuat turun atau dicetak tidak lagi berfungsi.'],
    'mca.lessonsFor': ['Lessons for {name}', '{name} 的课时', 'Pelajaran {name}'],
    'mca.lessonsHelp': ['Use this for lessons taken before attendance was recorded. Attendance after the last lesson you check is counted automatically.', '用于补录登记出席之前已上的课程。所核对课次之后的出席会自动计算。', 'Gunakan untuk pelajaran sebelum kehadiran direkodkan. Kehadiran selepas pelajaran terakhir yang disemak dikira secara automatik.'],
    'mca.balance': ['{d} of {t} completed, {m} missed, {r} remaining', '已完成 {d} / {t}，缺席 {m}，剩余 {r}', '{d} daripada {t} selesai, {m} terlepas, baki {r}'],
    'mca.course': ['Course', '课程', 'Kursus'],
    'mca.through': ['Last lesson checked', '核对至第几课', 'Pelajaran terakhir disemak'],
    'mca.done': ['Lessons completed up to then', '截至该课已完成课数', 'Pelajaran selesai setakat itu'],
    'mca.confirmLessons': ['Confirm lessons', '确认课时', 'Sahkan pelajaran'],
    'mca.noCourses': ['This student has no courses.', '该学员没有课程。', 'Pelajar ini tiada kursus.'],
    'mca.s.enabled': ['Show Member Club to students', '向学员显示会员俱乐部', 'Tunjuk Kelab Ahli kepada pelajar'],
    'mca.s.enabledText': ['Adds the Membership menu to the student LMS and the Member Club tile to the form portal.', '在学员 LMS 中显示会员菜单，并在表单门户中显示会员俱乐部入口。', 'Menambah menu Keahlian dalam LMS pelajar dan jubin Kelab Ahli di portal borang.'],
    'mca.s.auto_issue': ['Issue a Classic card on approval', '批准报名时自动发放 Classic 会员卡', 'Keluarkan kad Classic semasa kelulusan'],
    'mca.s.auto_issueText': ['Approving a registration also issues the card. Possible duplicates wait for you in Issue cards.', '批准报名的同时发放会员卡。疑似重复的学员会留在“发放会员卡”中等待您确认。', 'Meluluskan pendaftaran turut mengeluarkan kad. Pelajar yang mungkin bertindih menunggu semakan anda.'],
    'mca.s.require_paid': ['Only paid students are eligible', '仅限已付款学员', 'Hanya pelajar berbayar layak'],
    'mca.s.require_paidText': ['When off, any enrolled student can be issued a card.', '关闭时，所有已报名学员均可获发会员卡。', 'Jika dimatikan, mana-mana pelajar berdaftar boleh menerima kad.'],
    'mca.s.missed_uses_lesson': ['A missed lesson uses up a lesson', '缺席也扣除课时', 'Pelajaran terlepas turut ditolak'],
    'mca.s.missed_uses_lessonText': ['Applies to lessons marked absent. Cancelled classes never use a lesson.', '适用于登记为缺席的课程。已取消的课程不会扣除课时。', 'Untuk pelajaran yang ditanda tidak hadir. Kelas yang dibatalkan tidak ditolak.'],
    'mca.s.rewards_open': ['Open My Rewards', '开放“我的奖励”', 'Buka Ganjaran Saya'],
    'mca.s.rewards_openText': ['Members see their points and can claim published rewards. Until then the page says “Opening soon”.', '会员可查看积分并兑换已发布的奖励。开放前页面显示“即将开放”。', 'Ahli boleh melihat mata dan menuntut ganjaran yang diterbitkan. Sebelum itu halaman memaparkan “Akan dibuka”.'],
    'mca.s.referrals_open': ['Open Refer & Earn', '开放“推荐有礼”', 'Buka Rujuk & Dapat'],
    'mca.s.referrals_openText': ['Members get an invitation link, and sign-ups through it are recorded. Set the referral reward first.', '会员可获得邀请链接，通过链接的报名会被记录。请先设置推荐奖励。', 'Ahli mendapat pautan jemputan dan pendaftaran melaluinya direkodkan. Tetapkan ganjaran rujukan dahulu.'],
    'mca.s.privileges_open': ['Open Exclusive Privileges', '开放“尊享礼遇”', 'Buka Keistimewaan Eksklusif'],
    'mca.s.privileges_openText': ['Members see the privileges you have published.', '会员可查看您已发布的礼遇。', 'Ahli melihat keistimewaan yang anda terbitkan.'],
    'mca.portfolios': ['Portfolios', '作品集', 'Portfolio'],
    'mca.s.portfolio_open': ['Open My Portfolio', '开放“我的作品集”', 'Buka Portfolio Saya'],
    'mca.s.portfolio_openText': ['Members add projects and a teacher or admin approves each one. Nothing is public.', '会员可添加作品，由导师或管理员逐一审核。所有内容均不公开。', 'Ahli menambah projek dan guru atau pentadbir meluluskan setiap satu. Tiada yang dipaparkan kepada umum.'],
    'mca.a.portfolio_approved': ['Portfolio project approved', '批准作品', 'Projek portfolio diluluskan'],
    'mca.a.portfolio_returned': ['Portfolio changes asked', '要求修改作品', 'Perubahan portfolio diminta'],
    'mca.noLog': ['Nothing recorded yet.', '暂无记录。', 'Belum ada rekod.'],
    'mca.when': ['When', '时间', 'Masa'],
    'mca.who': ['By', '操作人', 'Oleh'],
    'mca.what': ['Action', '操作', 'Tindakan'],
    'mca.detail': ['Details', '详情', 'Butiran'],
    'mca.a.issued': ['Card issued', '发放会员卡', 'Kad dikeluarkan'],
    'mca.a.suspended': ['Suspended', '暂停会籍', 'Digantung'],
    'mca.a.reactivated': ['Reactivated', '恢复会籍', 'Diaktifkan semula'],
    'mca.a.tier_changed': ['Tier changed', '更改等级', 'Peringkat ditukar'],
    'mca.a.number_changed': ['Member ID changed', '更改会员编号', 'ID ahli ditukar'],
    'mca.a.qr_replaced': ['QR code replaced', '更换二维码', 'Kod QR diganti'],
    'mca.a.setting_changed': ['Setting changed', '更改设置', 'Tetapan diubah'],
    'mca.a.lessons_confirmed': ['Lessons confirmed', '确认课时', 'Pelajaran disahkan'],
    'mca.a.exported': ['List exported', '导出名单', 'Senarai dieksport'],
    'mca.a.member_deleted': ['Member deleted', '删除会员', 'Ahli dipadam'],
  };
  ['en', 'zh', 'bm'].forEach((l, i) => { for (const k in TEXT) I18N[l][k] = TEXT[k][i]; });

  const e = escHtml, $ = id => document.getElementById(id);
  const root = () => $('view-membership');
  const V = n => () => e(n);      // a function, so "$" in a name is never special to replace()
  let D = null, tab = 'members', query = '', showMembers = false, picked = null;

  const tag = (text, c = 'green') => `<span class="mca-tag ${c}">${text}</span>`;
  const btn = (label, call, cls = 'btn-secondary') => `<button type="button" class="btn ${cls} btn-sm" onclick="${call}">${label}</button>`;
  const table = (heads, rows, empty) => `<div class="card"><div class="table-wrap"><table><thead><tr>${heads.map(h => `<th>${h}</th>`).join('')}</tr></thead><tbody>${rows || `<tr><td colspan="${heads.length}" class="mca-empty">${empty}</td></tr>`}</tbody></table></div></div>`;

  async function load() {
    try { const [a, r] = await Promise.all([GET('/api/admin/membership'), GET('/api/admin/membership/rewards')]); D = {...a, r}; }
    catch (err) { root().innerHTML = `<div class="card mca-empty">${e(err.message)}</div>`; return; }
    picked = new Set(D.candidates.filter(c => c.verdict === 'ready' && (!picked || picked.has(c.student_id))).map(c => c.student_id));
    render();
  }
  function render() {
    root().innerHTML = `<div class="section-header mca-head"><div class="section-title">${T('mca.title')}</div></div>
      <div class="mca-tabs" role="tablist">${['members', 'requests', 'offers', 'portfolios', 'parents', 'analytics', 'issue', 'settings', 'log'].map(t => `<button type="button" role="tab" aria-selected="${t === tab}" onclick="mca.tab('${t}')">${T('mca.' + t)}${t === 'requests' && mcaR.waiting() ? ` (${mcaR.waiting()})` : ''}</button>`).join('')}</div>
      ${D.settings.enabled ? '' : `<div class="mca-note">${T('mca.off')}</div>`}<div id="mca-body">${TABS[tab]()}</div>`;
    if (tab === 'portfolios') mpReview.show($('mca-body'));
  }

  function memberRows() {
    const q = query.trim().toLowerCase();
    return D.members.filter(m => !q || `${m.name} ${m.email} ${m.member_id}`.toLowerCase().includes(q)).map(m => `<tr>
      <td><b>${e(m.name)}</b><div class="mca-mut">${e(m.email)}</div></td><td>${e(m.member_id)}</td>
      <td><select class="form-select mca-sel" aria-label="${T('mca.tier')}" onchange="mca.tier(${m.id}, this)">${D.tiers.map(t => `<option value="${t.id}" ${t.id === m.tier_id ? 'selected' : ''}>${e(t.name)}</option>`).join('')}</select><div class="mca-mut">${T('mcr.life', {n: (D.r.balances[m.student_id] || {tier: 0}).tier})}</div></td>
      <td><input type="checkbox" aria-label="${T('mca.founding')}: ${e(m.name)}" ${m.founding ? 'checked' : ''} onchange="mca.founding(${m.id}, this.checked)"></td>
      <td>${m.status === 'active' ? tag(T('mca.active')) : tag(T('mca.suspended'), 'red')}</td><td>${e(m.since)}</td>
      <td><div class="mca-row">${btn(T('mca.lessons'), `mca.lessons(${m.student_id})`)}${btn(T('mcr.balance'), `mcaR.balance(${m.student_id})`)}${btn(T('mca.newQr'), `mca.qr(${m.id})`)}${m.status === 'active' ? btn(T('mca.suspend'), `mca.suspend(${m.id})`) : btn(T('mca.reactivate'), `mca.reactivate(${m.id})`)}</div></td></tr>`).join('');
  }
  function verdict(c) {
    if (c.verdict === 'ready') return tag(T('mca.v.ready'));
    if (c.verdict === 'member') return tag(T('mca.v.member'), 'grey');
    if (c.verdict === 'missing') return tag(T('mca.v.missing', {f: c.reasons.map(r => T('mca.f.' + r)).join(', ')}), 'red');
    if (c.verdict === 'review') return tag(T('mca.v.' + c.reasons[0]), 'gold');
    return tag(T('mca.v.' + c.verdict), c.verdict === 'duplicate' ? 'gold' : 'grey');
  }
  const TABS = {
    portfolios: () => '',      // filled by portfolio-review.js
    members: () => `<div class="mca-row mca-bar"><input class="form-input" id="mca-q" value="${e(query)}" placeholder="${T('mca.search')}" aria-label="${T('mca.search')}" oninput="mca.search(this.value)"><a class="btn btn-secondary btn-sm" href="/api/admin/membership/export">${T('mca.export')}</a></div>
      <div id="mca-members">${membersTable()}</div>`,
    issue: () => {
      const rows = D.candidates.filter(c => showMembers || c.verdict !== 'member'), n = picked.size;
      const ready = D.candidates.filter(c => c.verdict === 'ready').length;
      // Proposed numbers follow the ticked students only, like the server does.
      let next = Math.min(...D.candidates.filter(c => c.proposed_id).map(c => +c.proposed_id.slice(3)));
      return `<p class="mca-mut mca-bar">${T('mca.issueHelp')}</p><div class="mca-row mca-bar"><button type="button" class="btn btn-primary" ${n ? '' : 'disabled'} onclick="mca.issue()">${n ? T(n === 1 ? 'mca.issue1' : 'mca.issueN', {n}) : T('mca.selectNone')}</button>
        <label class="mca-check"><input type="checkbox" ${ready && n === ready ? 'checked' : ''} ${ready ? '' : 'disabled'} onchange="mca.all(this.checked)"> ${T('mca.selectAll')}</label>
        <label class="mca-check"><input type="checkbox" ${showMembers ? 'checked' : ''} onchange="mca.showMembers(this.checked)"> ${T('mca.showMembers')}</label></div>
        ${table(['', T('mca.student'), T('mca.courses'), T('mca.check'), T('mca.id')], rows.map(c => `<tr>
          <td>${c.verdict === 'ready' ? `<input type="checkbox" aria-label="${e(c.name)}" ${picked.has(c.student_id) ? 'checked' : ''} onchange="mca.pick(${c.student_id}, this.checked)">` : ''}</td>
          <td><b>${e(c.name)}</b><div class="mca-mut">${e(c.email)}</div></td><td>${c.courses.map(e).join('<br>')}</td><td>${verdict(c)}</td>
          <td>${c.member_id ? e(c.member_id) : picked.has(c.student_id) ? `<span class="mca-mut">${T('mca.proposed', {id: 'CCA' + String(next++).padStart(4, '0')})}</span>` : (c.verdict === 'duplicate' || (c.verdict === 'review' && c.reasons.length === 1 && c.reasons[0] !== 'inactive')) ? btn(T('mca.issueAnyway'), `mca.anyway(${c.student_id})`) : ''}</td></tr>`).join(''), T('mca.noCandidates'))}`;
    },
    settings: () => `<div class="card mca-pad">${['enabled', 'rewards_open', 'referrals_open', 'privileges_open', 'portfolio_open', 'parent_access', 'auto_issue', 'require_paid', 'missed_uses_lesson'].map(k => `<label class="mca-set"><input type="checkbox" ${D.settings[k] ? 'checked' : ''} onchange="mca.set('${k}', this)"><span><b>${T('mca.s.' + k)}</b><span class="mca-mut">${T('mca.s.' + k + 'Text')}</span></span></label>`).join('')}</div>${mcaR.rules()}`,
    log: () => table([T('mca.when'), T('mca.who'), T('mca.what'), T('mca.id'), T('mca.detail')], D.audit.map(a => `<tr><td class="mca-mut">${e(a.created_at)}</td><td>${e(a.actor)}</td><td>${T('mca.a.' + a.action)}</td><td>${e(a.member_id)}</td><td class="mca-mut">${e(a.detail)}</td></tr>`).join(''), T('mca.noLog')),
  };
  const membersTable = () => table([T('mca.member'), T('mca.id'), T('mca.tier'), T('mca.founding'), T('mca.status'), T('mca.since'), T('mca.actions')], memberRows(), T(D.members.length ? 'mca.noMatch' : 'mca.noMembers'));

  // Small confirm/edit dialog. onOk may throw; the message then shows inside it.
  function ask({title, text = '', body = '', ok, onOk}) {
    const d = document.createElement('dialog');
    d.className = 'mca-dialog';
    d.innerHTML = `<form><h3>${title}</h3>${text ? `<p class="mca-mut">${text}</p>` : ''}${body}<p class="mca-err" role="alert"></p><div class="mca-row mca-end"><button type="button" class="btn btn-secondary">${T('mca.cancel')}</button>${ok ? `<button class="btn btn-primary">${ok}</button>` : ''}</div></form>`;
    const f = d.querySelector('form');
    f.querySelector('.btn-secondary').onclick = () => d.close();
    f.onsubmit = async ev => {
      ev.preventDefault();
      const go = f.querySelector('.btn-primary');
      go.disabled = true;
      try { await onOk(f); d.close(); }
      catch (err) { f.querySelector('.mca-err').textContent = err.message; go.disabled = false; }
    };
    d.onclose = () => d.remove();
    document.body.append(d);
    d.showModal();
    return d;
  }
  const act = async (fn, msg) => { try { await fn(); toast(msg || T('mca.saved')); } catch (err) { toast(e(err.message), true); } await load(); };
  const member = id => D.members.find(m => m.id === id);
  async function issue(ids, extra = {}) {
    const r = await POST('/api/admin/membership/issue', {student_ids: ids, ...extra});
    toast(T(r.skipped.length ? 'mca.issuedSkip' : 'mca.issued', {n: r.issued.length, s: r.skipped.length}));
    picked = null;
    await load();
  }

  const issueFields = () => `<label>${T('mca.tier')}<select class="form-select" name="tier">${D.tiers.map(t => `<option value="${t.id}">${e(t.name)}</option>`).join('')}</select></label>
    <label class="mca-set"><input type="checkbox" name="founding"><span><b>${T('mca.founding')}</b><span class="mca-mut">${T('mca.foundingText')}</span></span></label>`;
  const chosen = f => ({tier_id: +f.elements.tier.value, founding: f.elements.founding.checked});

  window.mca = {
    tab: t => { tab = t; render(); },
    search: v => { query = v; $('mca-members').innerHTML = membersTable(); },
    pick: (id, on) => { on ? picked.add(id) : picked.delete(id); render(); },
    all: on => { picked = new Set(on ? D.candidates.filter(c => c.verdict === 'ready').map(c => c.student_id) : []); render(); },
    showMembers: on => { showMembers = on; render(); },
    issue: () => ask({title: T('mca.qIssue', {n: picked.size}), text: T('mca.qIssueText'), ok: T(picked.size === 1 ? 'mca.issue1' : 'mca.issueN', {n: picked.size}), body: issueFields(), onOk: f => issue([...picked], chosen(f))}),
    anyway: id => ask({title: T('mca.qAnyway', {name: V(D.candidates.find(c => c.student_id === id).name)}), text: T('mca.qAnywayText'), ok: T('mca.issue1'), body: issueFields(), onOk: f => issue([id], {...chosen(f), confirm_flagged: true})}),
    tier: (id, box) => {
      const m = member(id), to = +box.value;
      box.value = m.tier_id;               // stays as it was until the change is saved
      ask({title: T('mca.qTier', {name: V(m.name), t: V(D.tiers.find(t => t.id === to).name)}), ok: T('mca.changeTier'),
        body: `<label>${T('mca.reason')}<input class="form-input" name="reason" maxlength="300" required></label>`,
        onOk: async f => { await PUT(`/api/admin/membership/${id}`, {tier_id: to, reason: f.elements.reason.value}); toast(T('mca.saved')); await load(); }});
    },
    founding: (id, on) => act(() => PUT(`/api/admin/membership/${id}`, {founding: on})),
    reactivate: id => act(() => PUT(`/api/admin/membership/${id}`, {status: 'active'})),
    suspend: id => ask({title: T('mca.qSuspend', {name: V(member(id).name)}), text: T('mca.qSuspendText'), ok: T('mca.suspend'),
      body: `<label>${T('mca.reason')}<input class="form-input" name="reason" maxlength="300"></label>`,
      onOk: async f => { await PUT(`/api/admin/membership/${id}`, {status: 'suspended', reason: f.elements.reason.value}); toast(T('mca.saved')); await load(); }}),
    qr: id => ask({title: T('mca.qQr', {name: V(member(id).name)}), text: T('mca.qQrText'), ok: T('mca.newQr'),
      onOk: async () => { await POST(`/api/admin/membership/${id}/qr`, {}); toast(T('mca.qrDone')); await load(); }}),
    set: async (k, box) => { box.disabled = true; await act(() => PUT('/api/admin/membership/settings', {[k]: box.checked})); },
    lessons: async uid => {
      let r;
      try { r = await GET(`/api/admin/membership/students/${uid}/lessons`); } catch (err) { toast(e(err.message), true); return; }
      const has = r.courses.length;
      const d = ask({title: T('mca.lessonsFor', {name: V(r.name)}), text: has ? T('mca.lessonsHelp') : T('mca.noCourses'), ok: has && T('mca.confirmLessons'),
        body: has ? `<label>${T('mca.course')}<select class="form-select" name="course">${r.courses.map((c, i) => `<option value="${i}">${e(c.title)}</option>`).join('')}</select></label><p class="mca-bal"></p>
          <div class="mca-two"><label>${T('mca.through')}<input class="form-input" type="number" name="through" min="0" required></label><label>${T('mca.done')}<input class="form-input" type="number" name="done" min="0" required></label></div>
          <label>${T('mca.reason')}<input class="form-input" name="reason" maxlength="300" required></label>` : '',
        onOk: async f => {
          await POST(`/api/admin/membership/students/${uid}/lessons`, {course_id: r.courses[+f.elements.course.value].course_id, through_session: +f.elements.through.value, completed_count: +f.elements.done.value, reason: f.elements.reason.value});
          toast(T('mca.saved')); await load();
        }});
      if (!has) return;
      const f = d.querySelector('form'), show = () => {
        const c = r.courses[+f.elements.course.value];
        f.querySelector('.mca-bal').textContent = T('mca.balance', {d: c.completed, t: c.total, m: c.missed, r: c.remaining});
        f.elements.through.max = c.total;
        f.elements.through.oninput = () => { f.elements.done.max = f.elements.through.value || c.total; };
      };
      f.elements.course.onchange = show; show();
    },
  };
  window.mcaKit = {TABS, V, tag, btn, table, ask, act, load, data: () => D};     // for membership-rewards-admin.js and membership-more-admin.js
  window.loadMembershipAdmin = load;
  applyLanguage(window.LANG, {rerender: false});
})();
