// Member Club phase 3: priority registration for members. Loaded after
// membership.js. Says "Opening soon" until an admin opens it in Settings.
(() => {
  const TEXT = {   // key: [English, Chinese, Malay]
    'mi.title': ['Priority Registration', '优先报名', 'Pendaftaran Keutamaan'],
    'mi.intro': ['Members can register for new classes before they open to everyone.', '会员可在新班对外开放前优先报名。', 'Ahli boleh mendaftar kelas baharu sebelum dibuka kepada semua.'],
    'mi.none': ['No new classes are listed right now', '目前没有新开课程', 'Tiada kelas baharu buat masa ini'],
    'mi.noneText': ['We’ll list upcoming classes here first.', '即将开办的课程会优先在此公布。', 'Kelas akan datang akan disenaraikan di sini dahulu.'],
    'mi.starts': ['Starts {d}', '{d} 开课', 'Bermula {d}'],
    'mi.public': ['Opens to everyone on {d}', '{d} 对外开放', 'Dibuka kepada semua pada {d}'],
    'mi.left': ['Places left: {n}', '剩余名额：{n}', 'Tempat tinggal: {n}'],
    'mi.register': ['Register', '报名', 'Daftar'],
    'mi.s.registered': ['You’ve registered', '您已报名', 'Anda telah mendaftar'],
    'mi.s.full': ['Full', '已满', 'Penuh'],
    'mi.s.not_started': ['Opens to members on {d}', '{d} 对会员开放', 'Dibuka kepada ahli pada {d}'],
    'mi.s.tier': ['Early access for {t} members', '{t} 会员优先', 'Akses awal untuk ahli {t}'],
    'mi.ask': ['Register for {c}?', '报名 {c}？', 'Daftar untuk {c}?'],
    'mi.askText': ['We’ll use the name, email and phone number on your account, then WhatsApp you to confirm your place and payment.', '我们将使用您账号中的姓名、邮箱和电话，并通过 WhatsApp 与您确认名额及付款。', 'Kami akan menggunakan nama, e-mel dan nombor telefon akaun anda, kemudian WhatsApp anda untuk mengesahkan tempat dan bayaran.'],
    'mi.cancel': ['Cancel', '取消', 'Batal'],
    'mi.done': ['Registered. We’ll WhatsApp you to confirm.', '报名成功，我们将通过 WhatsApp 与您确认。', 'Berjaya didaftarkan. Kami akan WhatsApp anda untuk pengesahan.'],
  };
  ['en', 'zh', 'bm'].forEach((l, i) => { for (const k in TEXT) I18N[l][k] = TEXT[k][i]; });

  const $ = id => document.getElementById(id);
  const {I, locale, addView} = mcKit;
  const day = s => new Date(s + 'T00:00').toLocaleDateString(locale(), {day: 'numeric', month: 'short', year: 'numeric'});
  let D = null;

  function card(i) {
    const early = new Date(i.public_from + 'T00:00') > new Date();
    const status = {
      registered: () => `<span class="mc-tag">${T('mi.s.registered')}</span>`,
      full: () => `<span class="mc-tag absent">${T('mi.s.full')}</span>`,
      not_started: () => `<span class="mc-tag late">${T('mi.s.not_started', {d: day(i.member_from)})}</span>`,
      tier: () => `<span class="mc-tag late">${T('mi.s.tier', {t: i.tiers.join(', ')})}</span>`,
      open: () => `<button type="button" class="mc-btn dk" onclick="mi.ask(${i.id})">${T('mi.register')}</button>`,
    }[i.state]();
    return `<div class="mc-sheet mc-offer"><h3>${esc(i.course)}</h3><div class="mc-mut"><div>${T('mi.starts', {d: day(i.starts_on)})}</div>${i.details ? `<div>${esc(i.details)}</div>` : ''}${i.left !== null && i.state === 'open' ? `<div>${T('mi.left', {n: i.left})}</div>` : ''}${early ? `<div>${T('mi.public', {d: day(i.public_from)})}</div>` : ''}</div><div class="mc-row mc-foot">${status}</div></div>`;
  }
  async function load() {
    const el = $('view-club-priority');
    try { D = await GET('/api/membership/intakes'); }
    catch (e) { el.innerHTML = `<section class="mc"><div class="mc-in"><div class="mc-note">${T('mc.loadFail')}</div></div></section>`; return; }
    if (!D.open || !D.intakes.length) {
      el.innerHTML = `<section class="mc"><div class="mc-empty">${I('calc')}<h2>${T(D.open ? 'mi.none' : 'mc.soon')}</h2>${D.open ? `<p>${T('mi.noneText')}</p>` : `<p>${T('mi.intro')}</p>`}</div></section>`;
      return;
    }
    el.innerHTML = `<section class="mc"><div class="mc-in"><p class="mc-mut">${T('mi.intro')}</p><div class="mp-grid">${D.intakes.map(card).join('')}</div></div></section>`;
  }
  addView('club-priority', load, 'mi.title');

  window.mi = {
    ask: id => {
      const i = D.intakes.find(x => x.id === id), d = document.createElement('dialog');
      d.className = 'mc-ask';
      d.innerHTML = `<h3>${T('mi.ask', {c: () => esc(i.course)})}</h3><p>${[T('mi.starts', {d: day(i.starts_on)}), esc(i.details)].filter(Boolean).join(' · ')}</p><p>${T('mi.askText')}</p><p class="mp-err" role="alert"></p>
        <div class="mc-row"><button type="button" class="mc-btn lt">${T('mi.cancel')}</button><button type="button" class="mc-btn dk">${T('mi.register')}</button></div>`;
      const [no, yes] = d.querySelectorAll('button');
      no.onclick = () => d.close();
      yes.onclick = async () => {
        yes.disabled = true;
        try { await POST(`/api/membership/intakes/${id}/register`, {}); showToast(T('mi.done')); d.close(); }
        catch (e) { d.querySelector('.mp-err').textContent = e.message; }
        load();
      };
      d.onclose = () => d.remove();
      document.body.append(d);
      d.showModal();
    },
  };
  applyLanguage(window.LANG, {rerender: false});
})();
