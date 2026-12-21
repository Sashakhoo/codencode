// Member Club views for the student LMS. Loaded after the main script in
// lms.html and uses its helpers: GET, T, esc, showToast, switchView, I18N.
(() => {
  const TEXT = {   // key: [English, Chinese, Malay]
    'mc.membership': ['Membership', '会员', 'Keahlian'],
    'mc.club': ['Member Club', '会员俱乐部', 'Kelab Ahli'],
    'mc.rewards': ['My Rewards', '我的奖励', 'Ganjaran Saya'],
    'mc.refer': ['Refer & Earn', '推荐有礼', 'Rujuk & Dapat'],
    'mc.portfolio': ['My Portfolio', '我的作品集', 'Portfolio Saya'],
    'mc.events': ['Member Events', '会员活动', 'Acara Ahli'],
    'mc.privileges': ['Exclusive Privileges', '尊享礼遇', 'Keistimewaan Eksklusif'],
    'mc.soon': ['Opening soon', '即将开放', 'Akan dibuka'],
    'mc.referOffer': ['Get {r} off your next course when you refer a friend', '推荐朋友，下一门课程立减 {r}', 'Dapatkan potongan {r} untuk kursus anda yang seterusnya apabila anda merujuk rakan'],
    'mc.soon.rewards': ['You’ll see your points and the rewards you can redeem here.', '您将可在此查看积分及可兑换的奖励。', 'Anda akan dapat melihat mata dan ganjaran yang boleh ditebus di sini.'],
    'mc.soon.refer': ['You’ll get your own link to invite friends and follow your referrals here.', '您将可在此获取专属推荐链接并查看推荐进度。', 'Anda akan mendapat pautan jemputan sendiri dan menyemak rujukan di sini.'],
    'mc.soon.portfolio': ['You’ll be able to collect and show your projects here.', '您将可在此整理并展示您的作品。', 'Anda akan dapat mengumpul dan mempamerkan projek anda di sini.'],
    'mc.soon.events': ['Workshops, camps and showcases for members will be listed here.', '会员专属工作坊、营队与作品展将在此公布。', 'Bengkel, kem dan pameran untuk ahli akan disenaraikan di sini.'],
    'mc.soon.privileges': ['Member offers and how to use them will be listed here.', '会员优惠及使用方式将在此公布。', 'Tawaran ahli dan cara menggunakannya akan disenaraikan di sini.'],
    'mc.welcome': ['Welcome back, {name}.', '欢迎回来，{name}。', 'Selamat kembali, {name}.'],
    'mc.status': ['Status', '状态', 'Status'],
    'mc.active': ['Active', '有效', 'Aktif'],
    'mc.suspended': ['Suspended', '已暂停', 'Digantung'],
    'mc.id': ['Member ID', '会员编号', 'ID Ahli'],
    'mc.tier': ['Tier', '会员等级', 'Peringkat'],
    'mc.founding': ['Founding Member', '创始会员', 'Ahli Pengasas'],
    'mc.since': ['Member since', '入会日期', 'Ahli sejak'],
    'mc.flip': ['Flip card', '翻转', 'Balikkan'],
    'mc.flipLabel': ['Flip membership card', '翻转会员卡', 'Balikkan kad keahlian'],
    'mc.full': ['Full screen', '全屏显示', 'Skrin penuh'],
    'mc.close': ['Close', '关闭', 'Tutup'],
    'mc.png': ['Download PNG', '下载 PNG', 'Muat turun PNG'],
    'mc.pdf': ['Download PDF', '下载 PDF', 'Muat turun PDF'],
    'mc.pngDone': ['Card image downloaded', '会员卡图片已下载', 'Imej kad dimuat turun'],
    'mc.pngFail': ['Couldn’t create the image. Try the PDF instead.', '无法生成图片，请改为下载 PDF。', 'Imej tidak dapat dibuat. Cuba PDF.'],
    'mc.completed': ['Completed lessons', '已完成课程', 'Pelajaran selesai'],
    'mc.remaining': ['Remaining lessons', '剩余课程', 'Baki pelajaran'],
    'mc.missed': ['Missed lessons', '缺席课程', 'Pelajaran terlepas'],
    'mc.certs': ['Certificates', '证书', 'Sijil'],
    'mc.viewCerts': ['View certificates', '查看证书', 'Lihat sijil'],
    'mc.journey': ['Your learning journey', '您的学习历程', 'Perjalanan pembelajaran anda'],
    'mc.progress': ['{d} of {t} lessons attended, {r} remaining.', '已出席 {d} / {t} 课，剩余 {r} 课。', '{d} daripada {t} pelajaran dihadiri, baki {r}.'],
    'mc.notRecorded': ['Your trainer hasn’t recorded any lessons yet.', '导师尚未登记您的课程出席记录。', 'Jurulatih anda belum merekodkan sebarang pelajaran.'],
    'mc.noCourses': ['You’re not enrolled in a course right now.', '您目前没有报读课程。', 'Anda tidak mendaftar dalam mana-mana kursus buat masa ini.'],
    'mc.upcoming': ['Coming up', '即将上课', 'Akan datang'],
    'mc.noUpcoming': ['No classes are scheduled yet.', '暂无排定课程。', 'Belum ada kelas dijadualkan.'],
    'mc.attendance': ['Recent attendance', '最近出席', 'Kehadiran terkini'],
    'mc.noAttendance': ['Lessons appear here once your trainer marks attendance.', '导师登记出席后，课程将显示于此。', 'Pelajaran dipaparkan di sini selepas jurulatih menanda kehadiran.'],
    'mc.lesson': ['Lesson {n}', '第 {n} 课', 'Pelajaran {n}'],
    'mc.present': ['Attended', '已出席', 'Hadir'],
    'mc.late': ['Attended, late', '已出席（迟到）', 'Hadir, lewat'],
    'mc.absent': ['Missed', '缺席', 'Tidak hadir'],
    'mc.notMember': ['You’re not a member yet', '您尚未成为会员', 'Anda belum menjadi ahli'],
    'mc.notMemberText': ['Codencode Academy issues membership cards to students. Contact us if you think you should have one.', 'Codencode Academy 会为学员发放会员卡。如您认为应已获得会员卡，请联系我们。', 'Codencode Academy mengeluarkan kad keahlian kepada pelajar. Hubungi kami jika anda sepatutnya memilikinya.'],
    'mc.contact': ['WhatsApp us', 'WhatsApp 联系我们', 'WhatsApp kami'],
    'mc.suspendedText': ['Your membership is suspended. Your courses and learning records are not affected. Please contact us for help.', '您的会籍已暂停，课程与学习记录不受影响。请联系我们。', 'Keahlian anda digantung. Kursus dan rekod pembelajaran anda tidak terjejas. Sila hubungi kami.'],
    'mc.loadFail': ['Couldn’t load your membership. Refresh the page to try again.', '无法载入会籍资料，请刷新页面重试。', 'Keahlian anda tidak dapat dimuatkan. Muat semula halaman untuk cuba lagi.'],
  };
  ['en', 'zh', 'bm'].forEach((l, i) => { for (const k in TEXT) I18N[l][k] = TEXT[k][i]; });

  const P = {cap:'M2 9l10-5 10 5-10 5zM6 11.5V16c3 2.6 9 2.6 12 0v-4.5M22 9v5',gift:'M4 11h16v10H4zM3 7h18v4H3zM12 7v14M12 7C9 7 7 6 7.5 4S11 3 12 7c1-4 4-5 4.5-3S15 7 12 7',cal:'M4 6h16v15H4zM4 10h16M8 3v4M16 3v4',calc:'M4 6h16v15H4zM4 10h16M8 3v4M16 3v4M9 15l2 2 4-4',crown:'M3 7l4.5 4L12 5l4.5 6L21 7l-2 10H5zM5 20.5h14',users:'M9 4a3.5 3.5 0 100 7 3.5 3.5 0 000-7M2.5 20c0-4 3-6 6.5-6s6.5 2 6.5 6M16 4.5a3.5 3.5 0 010 6.5M18 14.5c2.2.8 3.5 2.7 3.5 5.5',folder:'M3 5h6l2 3h10v12H3z',spark:'M12 3l2 7 7 2-7 2-2 7-2-7-7-2 7-2z',expand:'M4 9V4h5M15 4h5v5M20 15v5h-5M9 20H4v-5',dl:'M12 4v11M7 11l5 5 5-5M4 20h16',flip:'M4 12a8 8 0 0114-5l2 2M20 4v5h-5M20 12a8 8 0 01-14 5l-2-2M4 20v-5h5',x:'M6 6l12 12M18 6L6 18',check:'M12 3a9 9 0 100 18 9 9 0 000-18M8 12l3 3 5-6'};
  const CODE = 'M7 2L1 7l6 5M17 2l6 5-6 5M14 1l-4 12';
  const I = n => `<svg class="mc-i" viewBox="0 0 24 24" aria-hidden="true"><path d="${P[n]}"/></svg>`;
  const $ = id => document.getElementById(id);
  const WHATSAPP = 'https://wa.me/60196811628';
  const PERKS = [['cap', 'Exclusive Courses'], ['gift', 'Member Rewards'], ['calc', 'Priority Registration'], ['crown', 'Special Privileges']];
  let ME = null, upcoming = null, openCard = false;

  // The printed card always reads in English, in every language setting.
  const cardSince = m => {
    const [y, mo] = m.since.split('-');
    return `Member since ${['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec'][mo - 1]} ${y}`;
  };
  function faces(m) {
    return `<span class="mc-face"><span class="mc-f1">THE\nSEASONS\nMEMBER CLUB</span><span class="mc-f1u"></span><span class="mc-f2">ESTD 2026</span><span class="mc-f3">Codencode</span><span class="mc-f4 mc-c">Academy</span><span class="mc-f5l"></span><span class="mc-f5 mc-c">MEMBER CLUB</span><span class="mc-f5r"></span><span class="mc-f6">${esc(ME.name)}</span><span class="mc-f7">${cardSince(m)}</span>${m.founding ? '<span class="mc-f8">FOUNDING MEMBER</span>' : ''}<span class="mc-f9">${esc(m.tier.toUpperCase())}</span></span>
      <span class="mc-face b"><span class="mc-b1">CODENCODE ACADEMY</span><span class="mc-b2">MEMBER CLUB</span><svg class="mc-b3" viewBox="0 0 24 14" fill="none" stroke="currentColor" aria-hidden="true"><path d="${CODE}"/></svg><span class="mc-b4 mc-c">Symphony</span><span class="mc-b5 mc-c">MEMBER EXPERIENCE</span>
      <span class="mc-b6">${PERKS.map(p => `<div>${I(p[0])}<span>${p[1]}</span></div>`).join('')}</span><span class="mc-b7"></span><span class="mc-b8">MEMBER ID</span><span class="mc-b9">${esc(m.member_id)}</span>
      ${m.qr ? `<span class="mc-b10"><svg viewBox="0 0 ${m.qr.size} ${m.qr.size}" shape-rendering="crispEdges" role="img" aria-label="QR"><path d="${m.qr.path}"/></svg></span>` : ''}</span>`;
  }
  const card = (m, id, back) => `<div class="mc-flip mc-${m.tier_code}${back ? ' back' : ''}${m.status === 'active' ? '' : ' off'}" id="${id}"><button type="button" class="mc-body" onclick="mcFlip('${id}')" aria-label="${T('mc.flipLabel')}">${faces(m)}</button></div>`;

  const locale = () => ({zh: 'zh-CN', bm: 'ms-MY'}[window.LANG] || 'en-MY');
  const tag = s => `<span class="mc-tag ${s}">${T('mc.' + s)}</span>`;
  const line = (icon, a, b, c = '') => `<div class="mc-li">${I(icon)}<div><h3>${a}</h3><span class="mc-mut">${b}</span></div>${c}</div>`;

  function journey(c) {
    const steps = c.total <= 40 ? `<div class="mc-steps" aria-hidden="true">${Array.from({length: c.total}, (_, i) => `<i class="${i < c.completed ? 'd' : ''}"></i>`).join('')}</div>` : '';
    return `<div class="mc-sheet"><h3>${esc(c.title)}</h3>${steps}<p class="mc-mut">${c.recorded ? T('mc.progress', {d: c.completed, t: c.total, r: c.remaining}) : T('mc.notRecorded')}</p></div>`;
  }

  function clubHtml() {
    const m = ME.member;
    if (!m) return `<div class="mc-empty">${I('crown')}<h2>${T('mc.notMember')}</h2><p>${T('mc.notMemberText')}</p><a class="mc-btn solid" href="${WHATSAPP}" target="_blank" rel="noopener">${T('mc.contact')}</a></div>`;
    const on = m.status === 'active', since = new Date(m.since + '-01T00:00').toLocaleDateString(locale(), {year: 'numeric', month: 'long'});
    const hero = `<div class="mc-hero mc-${m.tier_code}"><div>${card(m, 'mc-card')}<div class="mc-row mid" style="margin-top:18px"><button type="button" class="mc-btn" onclick="mcFlip('mc-card')">${I('flip')}${T('mc.flip')}</button>${on ? `<button type="button" class="mc-btn" onclick="mcFull()">${I('expand')}${T('mc.full')}</button>` : ''}</div></div>
      <div><div class="mc-sy">Symphony Member Experience</div><h2>${T('mc.welcome', {name: () => esc(ME.name.split(' ')[0])})}</h2><dl class="mc-facts"><dt>${T('mc.status')}</dt><dd><span class="mc-dot${on ? '' : ' off'}"></span>${T('mc.' + (on ? 'active' : 'suspended'))}</dd><dt>${T('mc.id')}</dt><dd>${esc(m.member_id)}</dd><dt>${T('mc.tier')}</dt><dd>${esc(m.tier)}${m.founding ? ` <span class="mc-found">${T('mc.founding')}</span>` : ''}</dd><dt>${T('mc.since')}</dt><dd>${since}</dd></dl>
      ${on ? `<div class="mc-row"><button type="button" class="mc-btn solid" onclick="mcPng(this)">${I('dl')}${T('mc.png')}</button><a class="mc-btn" href="/api/membership/me/card.pdf">${I('dl')}${T('mc.pdf')}</a></div>` : ''}</div></div>`;
    if (!on) return hero + `<div class="mc-in"><div class="mc-note">${T('mc.suspendedText')}</div></div>`;
    const cs = ME.courses, sum = k => cs.reduce((n, c) => n + c[k], 0);
    const fig = (k, v) => `<div><span class="mc-mut">${T(k)}</span><b>${v}</b></div>`;
    const recent = cs.flatMap(c => c.recent.map(r => ({...r, course: c.title}))).slice(0, 5);
    return hero + `<div class="mc-in">
      <div class="mc-figs">${fig('mc.completed', `${sum('completed')} / ${sum('total')}`)}${fig('mc.remaining', sum('remaining'))}${fig('mc.missed', sum('missed'))}${fig('mc.certs', ME.certificates)}</div>
      <div id="mc-perks" hidden></div>
      <h2>${T('mc.journey')}</h2>${cs.length ? cs.map(journey).join('') : `<div class="mc-sheet mc-mut">${T('mc.noCourses')}</div>`}
      ${ME.certificates ? `<div><button type="button" class="mc-btn dk" onclick="switchView('certificates')">${T('mc.viewCerts')}</button></div>` : ''}
      <div class="mc-2"><div class="mc-sheet"><h2>${T('mc.upcoming')}</h2><div id="mc-upcoming">${upcomingHtml()}</div></div>
      <div class="mc-sheet"><h2>${T('mc.attendance')}</h2>${recent.length ? recent.map(r => line(r.status === 'absent' ? 'x' : 'check', T('mc.lesson', {n: r.session}), esc(r.course), tag(r.status))).join('') : `<p class="mc-mut" style="margin-top:10px">${T('mc.noAttendance')}</p>`}</div></div></div>`;
  }
  function upcomingHtml() {
    if (!upcoming) return '';
    if (!upcoming.length) return `<p class="mc-mut" style="margin-top:10px">${T('mc.noUpcoming')}</p>`;
    const opts = {weekday: 'short', day: 'numeric', month: 'short', hour: 'numeric', minute: '2-digit'};
    return upcoming.map(s => line('cal', esc(s.title), `${new Date(s.start_datetime).toLocaleString(locale(), opts)}${s.course_title ? ' · ' + esc(s.course_title) : ''}`)).join('');
  }

  async function loadClub() {
    const el = $('view-club');
    try { ME = await GET('/api/membership/me'); }
    catch (e) { el.innerHTML = `<section class="mc"><div class="mc-in"><div class="mc-note">${T('mc.loadFail')}</div></div></section>`; return; }
    el.innerHTML = `<section class="mc">${clubHtml()}</section>`;
    if (openCard) { openCard = false; if (ME.member && ME.member.status === 'active') mcFull(); }
    if (!$('mc-upcoming')) return;
    if (window.mcPerks) mcPerks();       // points and credit, see membership-rewards.js
    try {
      const now = new Date();          // reuses the LMS timetable, no separate schedule
      upcoming = ((await GET('/api/sessions/timetable')).events || []).filter(s => new Date(s.start_datetime) >= now).slice(0, 3);
    } catch (e) { upcoming = []; }
    if ($('mc-upcoming')) $('mc-upcoming').innerHTML = upcomingHtml();
  }

  window.mcFlip = id => $(id).classList.toggle('back');
  window.mcFull = () => {
    const d = document.createElement('dialog');
    d.className = 'mc-full mc-' + ME.member.tier_code;
    d.setAttribute('aria-label', T('mc.club'));
    d.innerHTML = `<button type="button" class="mc-btn x">${I('x')}${T('mc.close')}</button>${card(ME.member, 'mc-card-full', true)}<button type="button" class="mc-btn solid" onclick="mcFlip('mc-card-full')">${I('flip')}${T('mc.flip')}</button>`;
    d.querySelector('.x').onclick = () => d.close();
    history.replaceState(null, '', '/membership/card');
    d.onclose = () => { d.remove(); if (location.pathname === '/membership/card') history.replaceState(null, '', '/membership'); };
    document.body.append(d);
    d.showModal();
  };

  window.mcPng = async btn => {
    btn.disabled = true;
    try {
      const blob = await drawPng(ME.member), a = document.createElement('a');
      a.download = `codencode-member-${ME.member.member_id}.png`;
      a.href = URL.createObjectURL(blob);
      a.click();
      setTimeout(() => URL.revokeObjectURL(a.href), 5000);
      showToast(T('mc.pngDone'));
    } catch (e) { showToast(T('mc.pngFail'), true); }
    btn.disabled = false;
  };
  async function drawPng(m) {
    await Promise.all(['100px McScript', '100px McSerif', '500 30px Inter'].map(f => document.fonts.load(f)));
    const css = getComputedStyle($('mc-card')), [GLOW, BASE, DARK] = ['--glow', '--base', '--dark'].map(v => css.getPropertyValue(v).trim());
    const W = 1500, H = 1000, G = 60, cv = document.createElement('canvas');
    cv.width = W * 2 + G * 3; cv.height = H + G * 2;
    const x = cv.getContext('2d'), SERIF = 'McSerif, Georgia, serif';
    const text = (s, px, py, size, o = {}) => {
      x.font = `${o.w || 400} ${size}px ${o.f || 'Inter, system-ui, "PingFang SC", sans-serif'}`;
      x.textAlign = o.a || 'left'; x.textBaseline = 'top';
      if ('letterSpacing' in x) x.letterSpacing = (o.ls || 0) * size + 'px';
      x.fillText(s, px + (o.a === 'center' ? (o.ls || 0) * size / 2 : 0), py, o.max);
    };
    const face = ox => {
      x.save(); x.translate(ox, G); x.beginPath(); x.roundRect(0, 0, W, H, 75);
      let g = x.createLinearGradient(0, 0, W * .7, H); g.addColorStop(0, BASE); g.addColorStop(1, DARK); x.fillStyle = g; x.fill();
      g = x.createRadialGradient(W * .18, 0, 0, W * .18, 0, 900); g.addColorStop(0, GLOW); g.addColorStop(1, GLOW + '00'); x.fillStyle = g; x.fill();
      x.strokeStyle = 'rgba(212,188,137,.5)'; x.lineWidth = 3; x.stroke(); x.fillStyle = x.strokeStyle = '#D4BC89';
    };
    const icon = (d, px, py, k, w) => { x.save(); x.translate(px, py); x.scale(k, k); x.lineWidth = w; x.stroke(new Path2D(d)); x.restore(); };
    face(G);
    ['THE', 'SEASONS', 'MEMBER CLUB'].forEach((s, i) => text(s, 105, 100 + i * 51, 35, {ls: .14}));
    x.fillRect(105, 272, 82, 5);
    text('ESTD 2026', W - 105, 100, 35, {a: 'right', ls: .12});
    text('Codencode', W * .26, 200, 300, {f: 'McScript'});
    text('Academy', W / 2, 440, 219, {f: SERIF, a: 'center', ls: -.035});
    text('MEMBER CLUB', W / 2, 726, 50, {a: 'center', ls: .3});
    x.fillRect(W * .15, 748, W * .14, 4); x.fillRect(W * .71, 748, W * .14, 4);
    text(ME.name, 105, 873, 45, {w: 500, max: 800});
    text(cardSince(m), W - 105, 882, 35, {a: 'right'});
    if (m.founding) text('FOUNDING MEMBER', 105, 828, 33, {ls: .14});
    text(m.tier.toUpperCase(), W - 105, 828, 33, {a: 'right', ls: .14});
    x.restore();
    face(W + G * 2);
    text('CODENCODE ACADEMY', 105, 86, 52, {f: SERIF, ls: .1});
    text('MEMBER CLUB', 105, 162, 33, {ls: .14});
    icon(CODE, W * .845, 85, 5.3, 1);
    text('Symphony', W / 2, 205, 165, {f: 'McScript', a: 'center'});
    text('MEMBER EXPERIENCE', W / 2, 386, 34, {a: 'center', ls: .34});
    PERKS.forEach(([i, s], k) => {
      const cx = W * (.05 + .225 * (k + .5));
      icon(P[i], cx - 38, 465, 3.15, 1.6);
      s.split(' ').forEach((w, j) => text(w, cx, 553 + j * 36, 30, {a: 'center'}));
      if (k) x.fillRect(W * (.05 + .225 * k), 470, 2, 155);
    });
    x.lineWidth = 3; x.beginPath(); x.roundRect(105, 670, W - 210, 260, 30); x.stroke();
    text('MEMBER ID', 150, 725, 33, {ls: .14});
    text(m.member_id, 150, 780, 87, {f: SERIF, ls: .08});
    const q = 228, qx = W - 126 - q, n = m.qr.size;
    x.fillStyle = '#fff'; x.fillRect(qx, 686, q, q); x.fillStyle = '#0D0D0D';
    x.translate(qx + 15, 701); x.scale((q - 30) / n, (q - 30) / n); x.fill(new Path2D(m.qr.path)); x.restore();
    return new Promise((ok, no) => cv.toBlob(b => b ? ok(b) : no(new Error('empty')), 'image/png'));
  }

  // Views: the club itself, plus the parts that arrive in later phases.
  const SOON = {rewards: 'gift', refer: 'users', portfolio: 'folder', events: 'calc', privileges: 'spark'};
  const addView = (id, loader, key) => {
    const v = document.createElement('div');
    v.className = 'view'; v.id = 'view-' + id;
    $('main-content').append(v);
    VIEW_LOADERS[id] = loader; VIEW_TITLE_KEYS[id] = key;
  };
  addView('club', loadClub, 'mc.club');
  for (const k in SOON) addView('club-' + k, () => {
    $('view-club-' + k).innerHTML = `<section class="mc"><div class="mc-empty">${I(SOON[k])}<h2>${k === 'refer' ? T('mc.referOffer', {r: 'RM50'}) : T('mc.soon')}</h2>${k === 'refer' ? `<p><b>${T('mc.soon')}</b></p>` : ''}<p>${T('mc.soon.' + k)}</p></div></section>`;
  }, 'mc.' + k);

  window.mcKit = {I, line, locale, addView};       // for membership-rewards.js, portfolio.js and priority.js

  // Called by bootApp() after login: shows the menu if Member Club is switched
  // on and says which view to open first. Must never stop the LMS from loading.
  const PATHS = {'/membership': 'club', '/membership/card': 'club', '/membership/rewards': 'club-rewards', '/membership/referrals': 'club-refer',
    '/membership/portfolio': 'club-portfolio', '/membership/events': 'club-events', '/membership/privileges': 'club-privileges',
    '/membership/priority': 'club-priority'};
  // Keep the address in step with the open screen, so a refresh or a copied link returns to it.
  const go = window.switchView;
  window.switchView = function (id) {
    const path = Object.keys(PATHS).find(p => PATHS[p] === id);
    if (path) history.replaceState(null, '', path);
    else if (PATHS[location.pathname]) history.replaceState(null, '', '/lms');
    return go.apply(this, arguments);
  };
  window.mcStartView = async () => {
    const path = location.pathname.replace(/\/$/, ''), asked = PATHS[path];
    let on = false;
    try { on = (await GET('/api/membership/me')).enabled; } catch (e) {}
    $('mc-nav').hidden = !on;
    openCard = on && path === '/membership/card';
    return asked && on ? asked : 'dashboard';
  };
  applyLanguage(window.LANG, {rerender: false});
})();
