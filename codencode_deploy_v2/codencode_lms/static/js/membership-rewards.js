// Member Club phase 2: rewards, referrals and privileges. Loaded after
// membership.js. A page that isn't open yet keeps its "Opening soon" screen.
(() => {
  const TEXT = {   // key: [English, Chinese, Malay]
    'mr.points': ['Points balance', '可用积分', 'Baki mata'],
    'mr.pending': ['Waiting for approval', '待批准', 'Menunggu kelulusan'],
    'mr.credit': ['Course credit', '课程抵用金', 'Kredit kursus'],
    'mr.available': ['Rewards you can claim', '可兑换奖励', 'Ganjaran boleh dituntut'],
    'mr.expiry': ['{n} points expire on {d}', '{n} 积分将于 {d} 到期', '{n} mata luput pada {d}'],
    'mr.life': ['Lifetime points', '累计积分', 'Mata sepanjang hayat'],
    'mr.toNext': ['{n} more to reach {t}', '再获 {n} 分即可升级至 {t}', '{n} lagi untuk mencapai {t}'],
    'mr.nextSoon': ['You have enough points for {t}. We’ll update your tier.', '您的积分已达 {t} 等级，我们会为您更新。', 'Mata anda mencukupi untuk {t}. Kami akan mengemas kini peringkat anda.'],
    'mr.topTier': ['You’re on our highest tier.', '您已达到最高等级。', 'Anda berada di peringkat tertinggi.'],
    'mr.lifeEarn': ['You earn {n} for every paid course hour: part when you enrol and the rest when you complete the course.', '每个付费课时可获 {n} 分：报读时获得一部分，完成课程后获得其余部分。', 'Anda memperoleh {n} bagi setiap jam kursus berbayar: sebahagian semasa mendaftar dan selebihnya apabila kursus selesai.'],
    'mr.lifeHelp': ['Claiming rewards never lowers your lifetime points or your tier.', '兑换奖励不会减少累计积分，也不会影响您的等级。', 'Menuntut ganjaran tidak mengurangkan mata sepanjang hayat atau peringkat anda.'],
    'mr.catalogue': ['Rewards', '奖励', 'Ganjaran'],
    'mr.privileges': ['Your privileges', '您的礼遇', 'Keistimewaan anda'],
    'mr.noRewards': ['No rewards are available right now. Your points stay in your balance.', '目前暂无可兑换的奖励，您的积分会保留在余额中。', 'Tiada ganjaran buat masa ini. Mata anda kekal dalam baki.'],
    'mr.noPrivileges': ['No privileges are available right now.', '目前暂无会员礼遇。', 'Tiada keistimewaan buat masa ini.'],
    'mr.cost': ['{n} points', '{n} 积分', '{n} mata'],
    'mr.claim': ['Claim', '兑换', 'Tuntut'],
    'mr.details': ['Details and terms', '详情与条款', 'Butiran dan terma'],
    'mr.howTo': ['How to use it', '使用方式', 'Cara menggunakan'],
    'mr.terms': ['Terms and conditions', '条款与条件', 'Terma dan syarat'],
    'mr.eligible': ['Who can use it', '适用对象', 'Siapa yang layak'],
    'mr.allMembers': ['All members', '所有会员', 'Semua ahli'],
    'mr.valid': ['Valid', '有效期', 'Sah'],
    'mr.until': ['Until {d}', '至 {d}', 'Hingga {d}'],
    'mr.from': ['From {d}', '{d} 起', 'Dari {d}'],
    'mr.noEnd': ['No end date', '无截止日期', 'Tiada tarikh tamat'],
    'mr.st.tier': ['For {t} members', '仅限 {t} 会员', 'Untuk ahli {t}'],
    'mr.st.founding': ['For Founding Members', '仅限创始会员', 'Untuk Ahli Pengasas'],
    'mr.st.not_started': ['Opens {d}', '{d} 开放', 'Dibuka {d}'],
    'mr.st.sold_out': ['Fully claimed', '已兑完', 'Habis dituntut'],
    'mr.st.limit': ['Already claimed', '已兑换', 'Sudah dituntut'],
    'mr.st.points': ['{n} more points needed', '还需 {n} 积分', 'Perlu {n} mata lagi'],
    'mr.st.no_seats': ['No session is open right now', '目前没有开放的场次', 'Tiada sesi dibuka buat masa ini'],
    'mr.session': ['Choose a session', '选择场次', 'Pilih sesi'],
    'mr.seatsLeft': ['{n} left', '剩余 {n} 位', 'baki {n}'],
    'mr.discount': ['As a {t} member, you get {n}% off eligible course fees. You can add one voucher to the same course.', '{t} 会员报读合资格课程可享 {n}% 折扣，并可在同一课程使用一张优惠券。', 'Sebagai ahli {t}, anda mendapat diskaun {n}% untuk yuran kursus yang layak. Anda boleh menambah satu baucar pada kursus yang sama.'],
    'mr.st.info': ['Included with your membership', '会员专享', 'Termasuk dalam keahlian anda'],
    'mr.qClaim': ['Claim {t}?', '兑换{t}？', 'Tuntut {t}?'],
    'mr.qClaimCost': ['This uses {n} points. You’ll have {left} left. If your claim isn’t approved, the points come back.', '将使用 {n} 积分，剩余 {left} 积分。若申请未获批准，积分将退回。', 'Ini menggunakan {n} mata. Baki anda {left}. Jika tuntutan tidak diluluskan, mata dikembalikan.'],
    'mr.qClaimFree': ['We’ll review your claim, then show your voucher here.', '我们会审核您的申请，然后在此显示优惠券。', 'Kami akan menyemak tuntutan anda, kemudian memaparkan baucar di sini.'],
    'mr.cancel': ['Cancel', '取消', 'Batal'],
    'mr.claimed': ['Claim sent for approval', '申请已提交审核', 'Tuntutan dihantar untuk kelulusan'],
    'mr.claimFail': ['Couldn’t claim this. Refresh the page and try again.', '无法兑换，请刷新页面后重试。', 'Tidak dapat dituntut. Muat semula halaman dan cuba lagi.'],
    'mr.mine': ['Your claims and vouchers', '您的申请与优惠券', 'Tuntutan dan baucar anda'],
    'mr.s.requested': ['Being reviewed', '审核中', 'Sedang disemak'],
    'mr.s.approved': ['Ready to use', '可使用', 'Sedia digunakan'],
    'mr.s.used': ['Used', '已使用', 'Digunakan'],
    'mr.s.rejected': ['Not approved', '未获批准', 'Tidak diluluskan'],
    'mr.s.cancelled': ['Cancelled', '已取消', 'Dibatalkan'],
    'mr.s.expired': ['Expired', '已过期', 'Luput'],
    'mr.s.pending': ['Being reviewed', '审核中', 'Sedang disemak'],
    'mr.s.voided': ['Returned', '已退回', 'Dikembalikan'],
    'mr.s.refApproved': ['Approved', '已批准', 'Diluluskan'],
    'mr.voucher': ['Voucher code', '优惠券代码', 'Kod baucar'],
    'mr.useBy': ['Use by {d}', '请于 {d} 前使用', 'Guna sebelum {d}'],
    'mr.cancelClaim': ['Cancel claim', '取消申请', 'Batalkan tuntutan'],
    'mr.cancelled': ['Claim cancelled', '申请已取消', 'Tuntutan dibatalkan'],
    'mr.history': ['Points history', '积分记录', 'Sejarah mata'],
    'mr.creditHistory': ['Course credit history', '抵用金记录', 'Sejarah kredit kursus'],
    'mr.noHistory': ['Nothing here yet.', '暂无记录。', 'Belum ada rekod.'],
    'mr.k.enrolment': ['Course enrolment', '报读课程', 'Pendaftaran kursus'],
    'mr.k.completion': ['Course completed', '完成课程', 'Kursus selesai'],
    'mr.k.referral': ['Referral reward', '推荐奖励', 'Ganjaran rujukan'],
    'mr.k.event': ['Event participation', '参与活动', 'Penyertaan acara'],
    'mr.k.achievement': ['Learning achievement', '学习成就', 'Pencapaian pembelajaran'],
    'mr.k.redeem': ['Reward claimed', '兑换奖励', 'Ganjaran dituntut'],
    'mr.k.use': ['Used for a course', '用于课程', 'Digunakan untuk kursus'],
    'mr.k.adjust': ['Adjustment', '调整', 'Pelarasan'],
    'mr.expires': ['expires {d}', '{d} 到期', 'luput {d}'],
    'mr.invite': ['Invite a friend to learn with us', '邀请朋友一起学习', 'Jemput rakan belajar bersama kami'],
    'mr.inviteText': ['Share your link. When your friend joins as a new student and pays for a course, we review the referral and add your reward.', '分享您的链接。当朋友成为新学员并支付课程费用后，我们会审核推荐并发放奖励。', 'Kongsi pautan anda. Apabila rakan menjadi pelajar baharu dan membayar kursus, kami menyemak rujukan dan menambah ganjaran anda.'],
    'mr.earn': ['You receive {r} for each approved referral.', '每次推荐获批可得 {r}。', 'Anda menerima {r} bagi setiap rujukan yang diluluskan.'],
    'mr.and': [' and ', '及', ' dan '],
    'mr.creditOf': ['{a} course credit', '{a} 课程抵用金', 'kredit kursus {a}'],
    'mr.link': ['Your link', '您的链接', 'Pautan anda'],
    'mr.copy': ['Copy link', '复制链接', 'Salin pautan'],
    'mr.copied': ['Link copied', '链接已复制', 'Pautan disalin'],
    'mr.whatsapp': ['Share on WhatsApp', '通过 WhatsApp 分享', 'Kongsi di WhatsApp'],
    'mr.shareText': ['Join me at Codencode Academy:', '和我一起在 Codencode Academy 学习：', 'Sertai saya di Codencode Academy:'],
    'mr.refPending': ['Pending referrals', '待审核推荐', 'Rujukan menunggu'],
    'mr.refDone': ['Successful referrals', '成功推荐', 'Rujukan berjaya'],
    'mr.refList': ['Your referrals', '您的推荐', 'Rujukan anda'],
    'mr.refNone': ['No one has signed up with your link yet.', '还没有人通过您的链接报名。', 'Belum ada yang mendaftar melalui pautan anda.'],
    'mr.refOne': ['Sign-up through your link', '通过您的链接报名', 'Pendaftaran melalui pautan anda'],
    'mr.refPrivacy': ['To protect privacy, we don’t show who signed up.', '为保护隐私，我们不会显示报名者的身份。', 'Demi privasi, kami tidak memaparkan siapa yang mendaftar.'],
    'mr.creditNote': ['Course credit comes off your next course fee. Ask us to apply it. It can’t be combined with a tier discount or voucher, or exchanged for cash.', '课程抵用金可抵扣下一次课程费用，请联系我们使用。不可与等级折扣或优惠券同时使用，也不可兑换现金。', 'Kredit kursus ditolak daripada yuran kursus seterusnya. Minta kami menggunakannya. Tidak boleh digabungkan dengan diskaun peringkat atau baucar, atau ditukar kepada wang tunai.'],
  };
  ['en', 'zh', 'bm'].forEach((l, i) => { for (const k in TEXT) I18N[l][k] = TEXT[k][i]; });

  const {I, line, locale} = mcKit, $ = id => document.getElementById(id);
  const V = s => () => esc(s);           // "$" in a title is never special to replace()
  const day = d => new Date(d + 'T00:00').toLocaleDateString(locale(), {day: 'numeric', month: 'short', year: 'numeric'});
  const num = n => n.toLocaleString('en-MY');
  const rm = sen => `RM ${(sen / 100).toFixed(2)}`;
  const tag = (s, key) => `<span class="mc-tag ${{requested: 'late', pending: 'late', approved: '', used: 'absent'}[s] ?? 'absent'}">${T(key || 'mr.s.' + s)}</span>`;
  const fig = (k, v, sub = '') => `<div><span class="mc-mut">${T(k)}</span><b>${v}</b>${sub && `<span class="mc-mut">${sub}</span>`}</div>`;
  const note = k => `<p class="mc-mut">${T(k)}</p>`;
  const own = (o, k) => (o.tr[window.LANG] || {})[k] || o[k];      // a reward's wording in this language
  const when = s => new Date(s).toLocaleString(locale(), {weekday: 'short', day: 'numeric', month: 'short', hour: 'numeric', minute: '2-digit'});
  const place = s => [esc(s.title), when(s.start), esc(s.venue)].filter(Boolean).join(' · ');
  let R = null;

  function validity(o) {
    if (o.starts_on && o.ends_on) return `${day(o.starts_on)} – ${day(o.ends_on)}`;
    return o.ends_on ? T('mr.until', {d: day(o.ends_on)}) : o.starts_on ? T('mr.from', {d: day(o.starts_on)}) : T('mr.noEnd');
  }
  function offerCard(o) {
    const why = o.state !== 'available' && T('mr.st.' + o.state, {t: () => esc(o.tier_names.join(' / ')), d: o.starts_on ? day(o.starts_on) : '', n: num(Math.max(0, o.points_cost - R.points.balance))});
    const who = [o.tier_names.length ? T('mr.st.tier', {t: () => esc(o.tier_names.join(' / '))}) : '', o.founding_only ? T('mr.st.founding') : ''].filter(Boolean).join(' · ') || T('mr.allMembers');
    return `<article class="mc-sheet mc-offer"><h3>${esc(own(o, 'title'))}</h3><p class="mc-pre">${esc(own(o, 'description'))}</p>
      <details><summary>${T('mr.details')}</summary><dl><dt>${T('mr.eligible')}</dt><dd>${who}</dd><dt>${T('mr.valid')}</dt><dd>${validity(o)}</dd><dt>${T('mr.howTo')}</dt><dd class="mc-pre">${esc(own(o, 'how_to_use'))}</dd><dt>${T('mr.terms')}</dt><dd class="mc-pre">${esc(own(o, 'terms'))}</dd></dl></details>
      <div class="mc-row mc-foot">${o.points_cost ? `<b>${T('mr.cost', {n: num(o.points_cost)})}</b>` : ''}${why ? `<span class="mc-mut">${why}</span>` : `<button type="button" class="mc-btn dk" onclick="mr.claim(${o.id})">${T('mr.claim')}</button>`}</div></article>`;
  }
  const offers = (list, empty) => list.length ? `<div class="mc-2">${list.map(offerCard).join('')}</div>` : `<div class="mc-sheet mc-mut">${T(empty)}</div>`;
  function claims(list) {
    if (!list.length) return '';
    return `<div class="mc-sheet"><h2>${T('mr.mine')}</h2>${list.map(r => `<div class="mc-li">${I('gift')}<div><h3>${esc(own(r, 'title'))}</h3>${r.session ? `<span class="mc-mut">${place(r.session)}</span>` : ''}
      ${r.voucher && r.status === 'approved' ? `<div class="mc-code" aria-label="${T('mr.voucher')}">${esc(r.voucher)}</div>${r.session ? '' : `<span class="mc-mut">${T('mr.useBy', {d: day(r.expires_on)})}</span>`}<p class="mc-mut mc-pre">${esc(own(r, 'how_to_use'))}</p>` : `<span class="mc-mut">${day(r.on)}${r.points ? ' · ' + T('mr.cost', {n: num(r.points)}) : ''}</span>`}
      ${r.status === 'requested' ? `<div><button type="button" class="mc-link" onclick="mr.cancel(${r.id}, this)">${T('mr.cancelClaim')}</button></div>` : ''}</div>${tag(r.status)}</div>`).join('')}</div>`;
  }
  function history(currency, title) {
    const rows = R.history.filter(t => t.currency === currency), show = n => (n > 0 ? '+' : '−') + (currency === 'points' ? num(Math.abs(n)) : rm(Math.abs(n)));
    return `<div class="mc-sheet"><h2>${T(title)}</h2>${rows.length ? rows.map(t => line(t.amount > 0 ? 'spark' : 'gift', T('mr.k.' + t.kind),
      [esc(t.kind === 'redeem' ? own(R.redemptions.find(r => r.title === t.detail) || {tr: {}, title: t.detail}, 'title') : t.detail), day(t.on), t.expires_on && t.status === 'approved' ? T('mr.expires', {d: day(t.expires_on)}) : ''].filter(Boolean).join(' · '),
      `<div class="mc-amt"><b>${show(t.amount)}</b>${t.status === 'approved' ? '' : tag(t.status)}</div>`)).join('') : note('mr.noHistory')}</div>`;
  }

  function tierProgress() {
    const {lifetime, next, per_hour} = R.tier, left = next ? next.at - lifetime : 0;
    return `<div class="mc-sheet"><h2>${T('mr.life')}: ${num(lifetime)}</h2>
      ${next ? `<progress class="mc-prog" max="${next.at}" value="${lifetime}" aria-label="${T('mr.life')}"></progress>` : ''}
      <p><b>${!next ? T('mr.topTier') : left > 0 ? T('mr.toNext', {n: num(left), t: next.name}) : T('mr.nextSoon', {t: next.name})}</b></p><p class="mc-mut">${per_hour ? T('mr.lifeEarn', {n: per_hour}) + ' ' : ''}${T('mr.lifeHelp')}</p>${R.tier.discount ? `<p class="mc-top">${T('mr.discount', {t: R.tier.name, n: R.tier.discount})}</p>` : ''}</div>`;
  }

  const PAGES = {
    'club-rewards': ['rewards', () => `<div class="mc-figs mc-figs3">${fig('mr.points', num(R.points.balance), R.points.next_expiry ? T('mr.expiry', {n: num(R.points.next_expiry.amount), d: day(R.points.next_expiry.on)}) : '')}${fig('mr.pending', num(R.points.pending))}${fig('mr.credit', rm(R.credit.balance))}</div>${tierProgress()}
      <h2>${T('mr.catalogue')}</h2>${offers(R.offers.filter(o => o.points_cost), 'mr.noRewards')}${claims(R.redemptions.filter(r => r.points))}${history('points', 'mr.history')}`],
    'club-privileges': ['privileges', () => `<h2>${T('mr.privileges')}</h2>${offers(R.offers.filter(o => !o.points_cost), 'mr.noPrivileges')}${claims(R.redemptions.filter(r => !r.points))}`],
    'club-refer': ['referrals', () => {
      const f = R.referral, w = f.reward, n = s => f.list.filter(r => r.status === s).length;
      const earn = w && [w.points ? T('mr.cost', {n: num(w.points)}) : '', w.credit_sen ? T('mr.creditOf', {a: rm(w.credit_sen)}) : ''].filter(Boolean).join(T('mr.and'));
      return `<div class="mc-sheet mc-invite"><h2>${w && w.credit_sen ? T('mc.referOffer', {r: rm(w.credit_sen).replace(/ |\.00$/g, '')}) : T('mr.invite')}</h2><p>${T('mr.inviteText')}${earn ? ' ' + T('mr.earn', {r: earn}) : ''}</p>
        <label>${T('mr.link')}<input id="mr-link" readonly value="${esc(f.link)}" onfocus="this.select()"></label>
        <div class="mc-row"><button type="button" class="mc-btn dk" onclick="mr.copy()">${T('mr.copy')}</button><a class="mc-btn lt" target="_blank" rel="noopener" href="https://wa.me/?text=${encodeURIComponent(T('mr.shareText') + ' ' + f.link)}">${T('mr.whatsapp')}</a></div></div>
        <div class="mc-figs mc-figs3">${fig('mr.refPending', n('pending'))}${fig('mr.refDone', n('approved'))}${fig('mr.credit', rm(R.credit.balance))}</div>
        <div class="mc-sheet"><h2>${T('mr.refList')}</h2>${f.list.length ? f.list.map(r => line('users', T('mr.refOne'), day(r.on), tag(r.status, r.status === 'approved' ? 'mr.s.refApproved' : ''))).join('') : note('mr.refNone')}<p class="mc-mut mc-top">${T('mr.refPrivacy')}</p></div>
        ${history('credit', 'mr.creditHistory')}<p class="mc-mut">${T('mr.creditNote')}</p>`;
    }],
  };

  const soon = {};
  let current = '';
  async function load(view) {
    current = view;
    const el = $('view-' + view), [key, html] = PAGES[view];
    try { R = await GET('/api/membership/rewards'); }
    catch (e) { el.innerHTML = `<section class="mc"><div class="mc-in"><div class="mc-note">${T('mc.loadFail')}</div></div></section>`; return; }
    if (!R.open[key]) return soon[view]();
    el.innerHTML = `<section class="mc"><div class="mc-in">${html()}</div></section>`;
  }
  for (const v in PAGES) { soon[v] = VIEW_LOADERS[v]; VIEW_LOADERS[v] = () => load(v); }

  // Figures on the main Member Club page.
  window.mcPerks = async () => {
    try { R = await GET('/api/membership/rewards'); } catch (e) { return; }
    const box = $('mc-perks'), o = R.open;
    if (!box || !(o.rewards || o.referrals)) return;
    box.className = 'mc-figs mc-figs3'; box.hidden = false;
    box.innerHTML = (o.rewards ? fig('mr.points', num(R.points.balance)) : '') + fig('mr.credit', rm(R.credit.balance))
      + (o.rewards ? fig('mr.available', R.offers.filter(x => x.points_cost && x.state === 'available').length) : '');
  };

  window.mr = {
    claim: id => {
      const o = R.offers.find(x => x.id === id), d = document.createElement('dialog');
      d.className = 'mc-ask';
      d.innerHTML = `<h3>${T('mr.qClaim', {t: V(own(o, 'title'))})}</h3><p>${o.points_cost ? T('mr.qClaimCost', {n: num(o.points_cost), left: num(R.points.balance - o.points_cost)}) : T('mr.qClaimFree')}</p>
        ${o.sessions.length ? `<fieldset class="mc-pick"><legend>${T('mr.session')}</legend>${o.sessions.map((s, i) => `<label><input type="radio" name="run" value="${s.id}" ${i ? '' : 'checked'}><span>${place(s)}<br><span class="mc-mut">${T('mr.seatsLeft', {n: s.left})}</span></span></label>`).join('')}</fieldset>` : ''}
        <div class="mc-row"><button type="button" class="mc-btn lt">${T('mr.cancel')}</button><button type="button" class="mc-btn dk">${T('mr.claim')}</button></div>`;
      const [no, yes] = d.querySelectorAll('button');
      no.onclick = () => d.close();
      yes.onclick = async () => {
        yes.disabled = true;
        const run = d.querySelector('[name=run]:checked');
        try { await POST(`/api/membership/offers/${id}/claim`, run ? {run_id: +run.value} : {}); showToast(T('mr.claimed')); }
        catch (e) { showToast(T('mr.claimFail'), true); }
        d.close();
        load(current);
      };
      d.onclose = () => d.remove();
      document.body.append(d);
      d.showModal();
    },
    cancel: async (id, btn) => {
      btn.disabled = true;
      try { await POST(`/api/membership/redemptions/${id}/cancel`, {}); showToast(T('mr.cancelled')); }
      catch (e) { showToast(T('mr.claimFail'), true); }
      load(current);
    },
    copy: async () => {
      const f = $('mr-link');
      try { await navigator.clipboard.writeText(f.value); } catch (e) { f.select(); document.execCommand('copy'); }
      showToast(T('mr.copied'));
    },
  };
  applyLanguage(window.LANG, {rerender: false});
})();
