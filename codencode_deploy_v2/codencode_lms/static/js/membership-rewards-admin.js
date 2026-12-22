// Member Club phase 2 admin: requests queue, offers, reward rules and member
// balances. Loaded after membership-admin.js, which draws the tabs.
(() => {
  const TEXT = {   // key: [English, Chinese, Malay]
    'mca.requests': ['Requests', '待处理', 'Permintaan'],
    'mca.offers': ['Rewards & privileges', '奖励与礼遇', 'Ganjaran & keistimewaan'],
    'mcr.balance': ['Points', '积分', 'Mata'],
    'mcr.voucherCheck': ['Check a voucher', '查验优惠券', 'Semak baucar'],
    'mcr.voucherCode': ['Voucher code', '优惠券代码', 'Kod baucar'],
    'mcr.check': ['Check', '查验', 'Semak'],
    'mcr.use': ['Mark as used', '标记为已使用', 'Tandakan sudah digunakan'],
    'mcr.useBy': ['Use by {d}', '有效期至 {d}', 'Guna sebelum {d}'],
    'mcr.referrals': ['Referrals', '推荐', 'Rujukan'],
    'mcr.noReferrals': ['No referrals waiting.', '没有待处理的推荐。', 'Tiada rujukan menunggu.'],
    'mcr.claims': ['Claims and open vouchers', '兑换申请与未使用优惠券', 'Tuntutan dan baucar terbuka'],
    'mcr.noClaims': ['No claims waiting.', '没有待处理的申请。', 'Tiada tuntutan menunggu.'],
    'mcr.points': ['Points to approve', '待批准积分', 'Mata untuk diluluskan'],
    'mcr.noPoints': ['No points waiting.', '没有待批准的积分。', 'Tiada mata menunggu.'],
    'mcr.member': ['Member', '会员', 'Ahli'],
    'mcr.newStudent': ['New student', '新学员', 'Pelajar baharu'],
    'mcr.check2': ['Check', '核查结果', 'Semakan'],
    'mcr.offer': ['Offer', '优惠', 'Tawaran'],
    'mcr.for': ['For', '事由', 'Untuk'],
    'mcr.amount': ['Points', '积分', 'Mata'],
    'mcr.date': ['Date', '日期', 'Tarikh'],
    'mcr.approve': ['Approve', '批准', 'Luluskan'],
    'mcr.reject': ['Reject', '拒绝', 'Tolak'],
    'mcr.cancelV': ['Cancel voucher', '取消优惠券', 'Batalkan baucar'],
    'mcr.approveAll': ['Approve all {n}', '全部批准（{n}）', 'Luluskan semua {n}'],
    'mcr.qApproveAll': ['Approve {n} points entries?', '批准 {n} 条积分记录？', 'Luluskan {n} rekod mata?'],
    'mcr.qApproveAllText': ['{p} points will be added to members’ balances.', '将向会员账户共添加 {p} 积分。', '{p} mata akan ditambah ke baki ahli.'],
    'mcr.decided': ['Done: {n}. Skipped: {s}.', '已处理：{n}，跳过：{s}。', 'Selesai: {n}. Dilangkau: {s}.'],
    'mcr.c.ready': ['Enrolled and paid', '已报读并付款', 'Berdaftar dan dibayar'],
    'mcr.c.waiting': ['Not enrolled yet', '尚未报读', 'Belum berdaftar'],
    'mcr.c.unpaid': ['Not paid yet', '尚未付款', 'Belum dibayar'],
    'mcr.c.existing': ['Already a student before signing up', '报名前已是学员', 'Sudah menjadi pelajar sebelum mendaftar'],
    'mcr.c.duplicate': ['Already rewarded for this student', '该学员的推荐已奖励', 'Pelajar ini telah diberi ganjaran'],
    'mcr.c.self': ['Member’s own account', '会员本人账号', 'Akaun ahli sendiri'],
    'mcr.c.same_phone': ['Same phone as the member, maybe family', '与会员电话相同，可能为家人', 'Nombor telefon sama dengan ahli, mungkin keluarga'],
    'mcr.c.cancelled': ['Sign-up cancelled', '报名已取消', 'Pendaftaran dibatalkan'],
    'mcr.qRef': ['Approve this referral?', '批准此推荐？', 'Luluskan rujukan ini?'],
    'mcr.qRefText': ['{name} will receive {r}.', '{name} 将获得 {r}。', '{name} akan menerima {r}.'],
    'mcr.qRefPhone': ['The new student has the same phone number as the member. Make sure they’re a different person.', '新学员与会员使用相同电话号码，请确认并非同一人。', 'Pelajar baharu mempunyai nombor telefon yang sama. Pastikan mereka orang berlainan.'],
    'mcr.ruleFirst': ['Set the referral reward in Settings first.', '请先在“设置”中设置推荐奖励。', 'Tetapkan ganjaran rujukan di Tetapan dahulu.'],
    'mcr.qReject': ['Reject this?', '确定拒绝？', 'Tolak ini?'],
    'mcr.qRejectText': ['This can’t be undone.', '此操作无法撤销。', 'Tindakan ini tidak boleh dibatalkan.'],
    'mcr.qRejectClaim': ['Any points used go back to the member.', '已使用的积分将退回会员。', 'Mata yang digunakan dikembalikan kepada ahli.'],
    'mcr.s.requested': ['Waiting', '待处理', 'Menunggu'],
    'mcr.s.approved': ['Voucher issued', '已发优惠券', 'Baucar dikeluarkan'],
    'mcr.s.used': ['Used', '已使用', 'Digunakan'],
    'mcr.s.expired': ['Expired', '已过期', 'Luput'],
    'mcr.s.pending': ['Waiting', '待处理', 'Menunggu'],
    'mcr.s.rejected': ['Rejected', '已拒绝', 'Ditolak'],
    'mcr.s.voided': ['Returned', '已退回', 'Dikembalikan'],
    'mcr.newOffer': ['Add reward or privilege', '添加奖励或礼遇', 'Tambah ganjaran atau keistimewaan'],
    'mcr.offersHelp': ['A reward costs points and shows in My Rewards. A privilege is free and shows in Exclusive Privileges. Only published ones are visible to members.', '奖励需使用积分，显示于“我的奖励”；礼遇免费，显示于“尊享礼遇”。只有已发布的项目对会员可见。', 'Ganjaran memerlukan mata dan dipaparkan di Ganjaran Saya. Keistimewaan adalah percuma dan dipaparkan di Keistimewaan Eksklusif. Hanya yang diterbitkan dapat dilihat ahli.'],
    'mcr.noOffers': ['Nothing here yet.', '暂无内容。', 'Belum ada apa-apa.'],
    'mcr.edit': ['Edit', '编辑', 'Edit'],
    'mcr.save': ['Save', '保存', 'Simpan'],
    'mcr.published': ['Published', '已发布', 'Diterbitkan'],
    'mcr.draft': ['Draft', '草稿', 'Draf'],
    'mcr.free': ['Free', '免费', 'Percuma'],
    'mcr.who': ['Who', '对象', 'Siapa'],
    'mcr.all': ['All members', '所有会员', 'Semua ahli'],
    'mcr.claimed': ['Claimed', '已兑换', 'Dituntut'],
    'mcr.status': ['Status', '状态', 'Status'],
    'mcr.title': ['Title', '标题', 'Tajuk'],
    'mcr.category': ['Category', '类别', 'Kategori'],
    'mcr.cat.course': ['Exclusive course', '专属课程', 'Kursus eksklusif'],
    'mcr.cat.workshop': ['Workshop', '工作坊', 'Bengkel'],
    'mcr.cat.discount': ['Course discount', '课程折扣', 'Diskaun kursus'],
    'mcr.cat.voucher': ['Voucher', '优惠券', 'Baucar'],
    'mcr.cat.priority': ['Priority registration', '优先报名', 'Pendaftaran keutamaan'],
    'mcr.cat.activity': ['Member activity', '会员活动', 'Aktiviti ahli'],
    'mcr.cat.partner': ['Partner benefit', '合作伙伴优惠', 'Manfaat rakan'],
    'mcr.description': ['Description', '说明', 'Penerangan'],
    'mcr.how': ['How to use it', '使用方式', 'Cara menggunakan'],
    'mcr.terms': ['Terms and conditions', '条款与条件', 'Terma dan syarat'],
    'mcr.cost': ['Points needed (0 = free privilege)', '所需积分（0 = 免费礼遇）', 'Mata diperlukan (0 = percuma)'],
    'mcr.voucherDays': ['Voucher lasts (days)', '优惠券有效天数', 'Tempoh baucar (hari)'],
    'mcr.starts': ['Starts (optional)', '开始日期（可选）', 'Mula (pilihan)'],
    'mcr.ends': ['Ends (optional)', '结束日期（可选）', 'Tamat (pilihan)'],
    'mcr.quantity': ['Total available (blank = no limit)', '总数量（留空 = 不限）', 'Jumlah tersedia (kosong = tiada had)'],
    'mcr.perMember': ['Limit per member (blank = no limit)', '每位会员上限（留空 = 不限）', 'Had setiap ahli (kosong = tiada had)'],
    'mcr.perYear': ['The member limit resets every January', '会员上限每年一月重置', 'Had ahli ditetapkan semula setiap Januari'],
    'mcr.claimable': ['Members claim this and get a voucher. Untick for information only.', '会员可申请并获得优惠券。取消勾选则仅供参考。', 'Ahli menuntut dan menerima baucar. Nyahtanda untuk maklumat sahaja.'],
    'mcr.tiers': ['Tiers', '会员等级', 'Peringkat'],
    'mcr.needTier': ['Tick at least one tier', '请至少选择一个等级', 'Tandakan sekurang-kurangnya satu peringkat'],
    'mcr.founding': ['Founding Members only', '仅限创始会员', 'Ahli Pengasas sahaja'],
    'mcr.publish': ['Publish: members can see this', '发布：会员可见', 'Terbitkan: ahli boleh melihat'],
    'mcr.rules': ['What members earn', '会员可获奖励', 'Apa yang ahli peroleh'],
    'mcr.rulesHelp': ['Points for enrolments and completed courses are worked out per paid course hour and proposed automatically from the moment you turn a rule on, never for earlier activity. You approve each one in Requests.', '报读和完成课程的积分按付费课时计算。规则开启后由系统自动提出建议，不追溯之前的活动。每项均需在“待处理”中批准。', 'Mata untuk pendaftaran dan kursus selesai dikira bagi setiap jam kursus berbayar dan dicadangkan secara automatik sejak peraturan dihidupkan, bukan untuk aktiviti terdahulu. Anda meluluskan setiap satu di Permintaan.'],
    'mcr.perHour': ['{n} per hour', '每课时 {n}', '{n} sejam'],
    'mcr.amountH': ['Points per paid course hour', '每付费课时积分', 'Mata bagi setiap jam kursus berbayar'],
    'mcr.hours': ['Paid course hours', '付费课时', 'Jam kursus berbayar'],
    'mcr.hoursHelp': ['Enter each course’s training hours, without breaks. A course with no hours earns no points. Changing the hours updates points still waiting in Requests, not approved ones.', '请输入每门课程的培训时数（不含休息）。未填写时数的课程不会产生积分。更改时数会更新“待处理”中的积分，已批准的不变。', 'Masukkan jam latihan setiap kursus, tanpa rehat. Kursus tanpa jam tidak memberi mata. Menukar jam mengemas kini mata yang menunggu di Permintaan, bukan yang telah diluluskan.'],
    'mcr.course': ['Course', '课程', 'Kursus'],
    'mcr.hoursOf': ['Hours: {t}', '课时：{t}', 'Jam: {t}'],
    'mcr.levels': ['Tier levels and discounts', '等级所需积分与折扣', 'Tahap dan diskaun peringkat'],
    'mcr.offOf': ['{t}: course discount (%)', '{t}：课程折扣（%）', '{t}: diskaun kursus (%)'],
    'mca.a.tier_discount_changed': ['Tier discount changed', '更改等级折扣', 'Diskaun peringkat ditukar'],
    'mca.a.discount_used': ['Tier discount used', '已使用等级折扣', 'Diskaun peringkat digunakan'],
    'mcr.voucherRm': ['Takes off a course fee (RM, 0 = not a course voucher)', '抵扣课程费用（RM，0 = 非课程优惠券）', 'Potongan yuran kursus (RM, 0 = bukan baucar kursus)'],
    'mcr.needsSession': ['Members choose a seat in a scheduled session. Open the seats in Workshops, when you schedule or edit a run.', '会员从已安排的场次中选择名额。请在“工作坊”安排或编辑场次时开放名额。', 'Ahli memilih tempat dalam sesi yang dijadualkan. Buka tempat di Bengkel semasa menjadualkan atau mengedit sesi.'],
    'mcr.tr': ['Chinese and Malay', '中文与马来文', 'Cina dan Melayu'],
    'mcr.trHelp': ['If a box is blank, members see the English.', '留空则显示英文。', 'Jika kosong, ahli melihat teks Inggeris.'],
    'mcr.seatsLeft': ['{n} seats open', '开放 {n} 个名额', '{n} tempat dibuka'],
    'mcr.seatFor': ['Seats for member points', '会员积分兑换名额', 'Tempat untuk mata ahli'],
    'mcr.seatNone': ['— none —', '— 无 —', '— tiada —'],
    'mcr.seatNum': ['Number of seats', '名额数量', 'Bilangan tempat'],
    'mcr.levelsHelp': ['Lifetime points come from paid enrolments and completed courses, not from bonuses. Members move up on their own when they reach these levels. They never move down on their own.', '累计积分来自已付款报读和完成的课程，不包括额外奖励积分。会员达到以下积分后会自动升级，系统不会自动降级。', 'Mata sepanjang hayat datang daripada pendaftaran berbayar dan kursus selesai, bukan bonus. Ahli naik peringkat secara automatik apabila mencapai tahap ini. Mereka tidak turun secara automatik.'],
    'mcr.levelOf': ['{t}: lifetime points needed', '{t}：所需累计积分', '{t}: mata sepanjang hayat diperlukan'],
    'mcr.past': ['Past courses', '以往课程', 'Kursus lalu'],
    'mcr.pastHelp': ['These enrolments and completed courses are from before the points rules were turned on. Nothing is given automatically. Tick the ones that should earn points and they will wait above for your approval.', '以下报读和完成记录早于积分规则开启的时间，系统不会自动给予积分。请勾选应获积分的记录，它们会移至上方等待您批准。', 'Pendaftaran dan kursus selesai ini berlaku sebelum peraturan mata dihidupkan. Tiada mata diberi secara automatik. Tandakan yang patut memperoleh mata dan ia akan menunggu kelulusan anda di atas.'],
    'mcr.pastAdd': ['Send ticked to approval', '将勾选项送交批准', 'Hantar yang ditanda untuk kelulusan'],
    'mcr.pastAll': ['Select all', '全选', 'Pilih semua'],
    'mcr.pastNone': ['Tick at least one course.', '请至少勾选一项。', 'Tandakan sekurang-kurangnya satu.'],
    'mcr.noHours': ['Set the course hours first', '请先设置课时', 'Tetapkan jam kursus dahulu'],
    'mcr.life': ['{n} lifetime points', '累计 {n} 积分', '{n} mata sepanjang hayat'],
    'mca.a.hours_changed': ['Course hours changed', '更改课时', 'Jam kursus diubah'],
    'mcr.r.enrolment': ['Paid course enrolment', '已付款报读课程', 'Pendaftaran kursus berbayar'],
    'mcr.r.completion': ['Course completed (certificate released)', '完成课程（证书已发布）', 'Kursus selesai (sijil dikeluarkan)'],
    'mcr.r.referral': ['Approved referral', '推荐获批', 'Rujukan diluluskan'],
    'mcr.r.event': ['Event participation', '参与活动', 'Penyertaan acara'],
    'mcr.r.achievement': ['Learning achievement', '学习成就', 'Pencapaian pembelajaran'],
    'mcr.r.adjust': ['Correction', '更正', 'Pembetulan'],
    'mcr.r.use': ['Used for a course', '用于课程', 'Digunakan untuk kursus'],
    'mcr.r.redeem': ['Reward claimed', '兑换奖励', 'Ganjaran dituntut'],
    'mcr.activity': ['Activity', '活动', 'Aktiviti'],
    'mcr.credit': ['Course credit', '课程抵用金', 'Kredit kursus'],
    'mcr.creditRm': ['Course credit (RM)', '课程抵用金 (RM)', 'Kredit kursus (RM)'],
    'mcr.expires': ['Expires after (days, 0 = never)', '有效天数（0 = 永久）', 'Luput selepas (hari, 0 = tidak)'],
    'mcr.on': ['On', '开启', 'Hidup'],
    'mcr.off': ['Off', '关闭', 'Mati'],
    'mcr.ruleOn': ['Turn this on', '开启此规则', 'Hidupkan'],
    'mcr.never': ['Never', '永久', 'Tidak'],
    'mcr.days': ['{n} days', '{n} 天', '{n} hari'],
    'mcr.nPoints': ['{n} points', '{n} 积分', '{n} mata'],
    'mcr.balanceOf': ['Balance for {name}', '{name} 的余额', 'Baki {name}'],
    'mcr.balanceLine': ['{p} points, {c} course credit, {t} lifetime points', '{p} 积分，{c} 课程抵用金，累计 {t} 积分', '{p} mata, {c} kredit kursus, {t} mata sepanjang hayat'],
    'mcr.change': ['Change', '更改', 'Perubahan'],
    'mcr.o.event': ['Award points: event participation', '奖励积分：参与活动', 'Beri mata: penyertaan acara'],
    'mcr.o.achievement': ['Award points: learning achievement', '奖励积分：学习成就', 'Beri mata: pencapaian'],
    'mcr.o.use': ['Use course credit for a course fee', '使用抵用金支付课程费', 'Guna kredit untuk yuran kursus'],
    'mcr.o.adjustP': ['Correct points (+ or −)', '更正积分（+ 或 −）', 'Betulkan mata (+ atau −)'],
    'mcr.o.adjustC': ['Correct course credit (+ or −)', '更正抵用金（+ 或 −）', 'Betulkan kredit (+ atau −)'],
    'mcr.o.adjustT': ['Correct lifetime points, which decide the tier (+ or −)', '更正累计积分（决定等级，+ 或 −）', 'Betulkan mata sepanjang hayat, yang menentukan peringkat (+ atau −)'],
    'mcr.amountP': ['Points', '积分', 'Mata'],
    'mcr.amountC': ['Amount (RM)', '金额 (RM)', 'Jumlah (RM)'],
    'mcr.why': ['Reason (the member sees this)', '原因（会员可见）', 'Sebab (dilihat oleh ahli)'],
    'mcr.useNote': ['This only records the credit. Enter the discount on the student’s payment yourself.', '此处仅记录抵用金，请自行在学员付款中录入折扣。', 'Ini hanya merekod kredit. Masukkan diskaun pada bayaran pelajar sendiri.'],
    'mcr.history': ['History', '记录', 'Sejarah'],
    'mca.a.rule_changed': ['Reward rule changed', '更改奖励规则', 'Peraturan ganjaran diubah'],
    'mca.a.offer_added': ['Offer added', '添加优惠', 'Tawaran ditambah'],
    'mca.a.offer_changed': ['Offer changed', '更改优惠', 'Tawaran diubah'],
    'mca.a.points_approved': ['Points approved', '批准积分', 'Mata diluluskan'],
    'mca.a.points_rejected': ['Points rejected', '拒绝积分', 'Mata ditolak'],
    'mca.a.balance_changed': ['Balance changed', '更改余额', 'Baki diubah'],
    'mca.a.referral_approved': ['Referral approved', '批准推荐', 'Rujukan diluluskan'],
    'mca.a.referral_rejected': ['Referral rejected', '拒绝推荐', 'Rujukan ditolak'],
    'mca.a.claim_approved': ['Claim approved', '批准兑换', 'Tuntutan diluluskan'],
    'mca.a.claim_rejected': ['Claim rejected', '拒绝兑换', 'Tuntutan ditolak'],
    'mca.a.voucher_used': ['Voucher used', '优惠券已使用', 'Baucar digunakan'],
  };
  ['en', 'zh', 'bm'].forEach((l, i) => { for (const k in TEXT) I18N[l][k] = TEXT[k][i]; });

  const {TABS, V, tag, btn, table, ask, act, load, data} = mcaKit, e = escHtml;
  const R = () => data().r, $ = id => document.getElementById(id);
  const rm = sen => `RM ${(sen / 100).toFixed(2)}`, sen = v => Math.round(parseFloat(v || 0) * 100);
  const API = '/api/admin/membership/';
  const who = x => `<b>${e(x.name)}</b><div class="mca-mut">${e(x.member_id)}</div>`;
  const row = (...b) => `<div class="mca-row">${b.join('')}</div>`;
  const reward = r => [r.points ? T('mcr.nPoints', {n: r.points}) : '', r.credit_sen ? `${rm(r.credit_sen)} ${T('mcr.credit').toLowerCase()}` : ''].filter(Boolean).join(' + ');
  const hourly = code => code === 'enrolment' || code === 'completion';
  const save = async fn => { await fn(); toast(T('mca.saved')); await load(); };
  const check = (name, on, label, attr = '') => `<label class="mca-set"><input type="checkbox" name="${name}" ${on ? 'checked' : ''} ${attr}><span>${label}</span></label>`;
  const statusTag = s => tag(T('mcr.s.' + s), {approved: 'green', requested: 'gold', pending: 'gold'}[s] || 'grey');

  TABS.requests = () => {
    const r = R();
    return `<form class="card mca-pad" onsubmit="event.preventDefault();mcaR.voucher(this.elements.code.value)"><h3>${T('mcr.voucherCheck')}</h3><div class="mca-row" style="margin-top:10px"><input class="form-input mca-code" name="code" required maxlength="20" placeholder="CC-XXXX-XXXX" aria-label="${T('mcr.voucherCode')}" autocapitalize="characters"><button class="btn btn-secondary btn-sm">${T('mcr.check')}</button></div></form>
      <h3 class="mca-h">${T('mcr.claims')}</h3>${table([T('mcr.member'), T('mcr.offer'), T('mcr.amount'), T('mcr.date'), T('mcr.status'), ''], r.claims.map(c => `<tr><td>${who(c)}</td><td>${e(c.title)}${c.session ? `<div class="mca-mut">${e(c.session.title)}, ${e(c.session.start.replace('T', ' ').slice(0, 16))}</div>` : ''}</td><td>${c.points || T('mcr.free')}</td><td>${c.on}</td><td>${statusTag(c.status)}</td>
        <td>${c.status === 'requested' ? row(btn(T('mcr.approve'), `mcaR.claim(${c.id},'approve')`, 'btn-primary'), btn(T('mcr.reject'), `mcaR.reject('claims',${c.id})`)) : row(c.status === 'approved' ? btn(T('mcr.use'), `mcaR.claim(${c.id},'use')`) : '', btn(T('mcr.cancelV'), `mcaR.reject('claims',${c.id})`))}</td></tr>`).join(''), T('mcr.noClaims'))}
      <h3 class="mca-h">${T('mcr.referrals')}</h3>${table([T('mcr.member'), T('mcr.newStudent'), T('mcr.date'), T('mcr.check2'), ''], r.referrals.map(f => `<tr><td>${who(f)}</td><td>${e(f.new_student)}<div class="mca-mut">${e(f.course)}</div></td><td>${f.on}</td><td>${tag(T('mcr.c.' + f.check), {ready: 'green', same_phone: 'gold', waiting: 'grey', unpaid: 'grey'}[f.check] || 'red')}</td>
        <td>${row(['ready', 'same_phone'].includes(f.check) ? btn(T('mcr.approve'), `mcaR.referral(${f.id})`, 'btn-primary') : '', btn(T('mcr.reject'), `mcaR.reject('referrals',${f.id})`))}</td></tr>`).join(''), T('mcr.noReferrals'))}
      <div class="mca-row mca-h"><h3>${T('mcr.points')}</h3>${r.points.length > 1 ? btn(T('mcr.approveAll', {n: r.points.length}), 'mcaR.approveAll()') : ''}</div>${table([T('mcr.member'), T('mcr.for'), T('mcr.amount'), T('mcr.date'), ''], r.points.map(p => `<tr><td>${who(p)}</td><td>${T('mcr.r.' + p.kind)}<div class="mca-mut">${e(p.detail)}</div></td><td>${p.amount}</td><td>${p.on}</td><td>${row(btn(T('mcr.approve'), `mcaR.points([${p.id}],true)`, 'btn-primary'), btn(T('mcr.reject'), `mcaR.reject('points',${p.id})`))}</td></tr>`).join(''), T('mcr.noPoints'))}${past(r.past)}`;
  };
  const past = list => !list.length ? '' : `<form id="mcr-past" onsubmit="event.preventDefault();mcaR.past(this)"><h3 class="mca-h">${T('mcr.past')}</h3><p class="mca-mut mca-bar">${T('mcr.pastHelp')}</p>
    <div class="mca-row mca-bar"><button class="btn btn-secondary btn-sm">${T('mcr.pastAdd')}</button>${list.some(p => p.amount) ? `<label class="mca-check"><input type="checkbox" onchange="this.form.querySelectorAll('[name=key]').forEach(b => b.checked = this.checked)"> ${T('mcr.pastAll')}</label>` : ''}</div>
    ${table(['', T('mcr.member'), T('mcr.for'), T('mcr.amount'), T('mcr.date')], list.map(p => `<tr><td>${p.amount ? `<input type="checkbox" name="key" value="${p.key}" aria-label="${e(p.name)}: ${e(p.detail)}">` : ''}</td><td>${who(p)}</td><td>${T('mcr.r.' + p.kind)}<div class="mca-mut">${e(p.detail)}</div></td><td>${p.amount || `<span class="mca-mut">${T('mcr.noHours')}</span>`}</td><td>${p.on || '–'}</td></tr>`).join(''), '')}</form>`;

  TABS.offers = () => `<p class="mca-mut mca-bar">${T('mcr.offersHelp')}</p><div class="mca-bar"><button type="button" class="btn btn-primary" onclick="mcaR.offer()">${T('mcr.newOffer')}</button></div>
    ${table([T('mcr.title'), T('mcr.amount'), T('mcr.who'), T('mcr.claimed'), T('mcr.status'), ''], R().offers.map(o => `<tr><td><b>${e(o.title)}</b><div class="mca-mut">${T('mcr.cat.' + o.category)}</div></td><td>${o.points_cost || T('mcr.free')}</td>
      <td>${[o.tier_names.map(e).join(', '), o.founding_only ? T('mcr.founding') : ''].filter(Boolean).join('<br>') || T('mcr.all')}</td><td>${o.claimed}${o.quantity ? ' / ' + o.quantity : ''}${o.needs_session ? `<div class="mca-mut">${T('mcr.seatsLeft', {n: o.seats_left})}</div>` : ''}</td><td>${o.is_published ? tag(T('mcr.published')) : tag(T('mcr.draft'), 'grey')}</td><td>${btn(T('mcr.edit'), `mcaR.offer(${o.id})`)}</td></tr>`).join(''), T('mcr.noOffers'))}`;

  function offer(id) {
    const o = R().offers.find(x => x.id === id) || {title: '', category: 'workshop', description: '', how_to_use: '', terms: '', points_cost: 0, voucher_days: 90, tiers: [], claimable: true, voucher_sen: 0, tr: {}};
    const area = (k, label) => `<label>${T(label)}<textarea class="form-textarea" name="${k}" rows="2" maxlength="2000">${e(o[k])}</textarea></label>`;
    const input = (k, label, type = 'number', attr = 'min="1" step="1"') => `<label>${T(label)}<input class="form-input" type="${type}" name="${k}" value="${o[k] ?? ''}" ${attr}></label>`;
    ask({title: T(id ? 'mcr.edit' : 'mcr.newOffer'), ok: T('mcr.save'), body: `<label>${T('mcr.title')}<input class="form-input" name="title" maxlength="120" required value="${e(o.title)}"></label>
      <label>${T('mcr.category')}<select class="form-select" name="category">${['course', 'workshop', 'discount', 'voucher', 'priority', 'activity', 'partner'].map(c => `<option value="${c}" ${c === o.category ? 'selected' : ''}>${T('mcr.cat.' + c)}</option>`).join('')}</select></label>
      ${area('description', 'mcr.description')}${area('how_to_use', 'mcr.how')}${area('terms', 'mcr.terms')}
      <div class="mca-two">${input('points_cost', 'mcr.cost', 'number', 'min="0" step="1" required')}${input('voucher_days', 'mcr.voucherDays', 'number', 'min="1" max="3650" step="1" required')}${input('starts_on', 'mcr.starts', 'date', '')}${input('ends_on', 'mcr.ends', 'date', '')}${input('quantity', 'mcr.quantity')}${input('per_member', 'mcr.perMember')}</div>
      <label>${T('mcr.voucherRm')}<input class="form-input" type="number" name="voucher_rm" min="0" step="0.01" value="${(o.voucher_sen / 100).toFixed(2)}"></label>
      ${check('needs_session', o.needs_session, T('mcr.needsSession'))}
      <details><summary>${T('mcr.tr')}</summary><p class="mca-mut">${T('mcr.trHelp')}</p>${[['zh', '中文'], ['bm', 'BM']].map(([l, n]) => [['title', 'mcr.title'], ['description', 'mcr.description'], ['how_to_use', 'mcr.how'], ['terms', 'mcr.terms']].map(([k, label]) => `<label style="margin-top:10px">${T(label)} (${n})<textarea class="form-textarea" name="${l}_${k}" rows="${k === 'title' ? 1 : 2}" maxlength="${k === 'title' ? 120 : 2000}">${e((o.tr[l] || {})[k] || '')}</textarea></label>`).join('')).join('')}</details>
      ${check('per_year', o.per_year, T('mcr.perYear'))}${check('claimable', o.claimable, T('mcr.claimable'))}
      <fieldset class="mca-field"><legend>${T('mcr.tiers')}</legend><div class="mca-row">${data().tiers.map(t => check('tier', !o.tiers.length || o.tiers.includes(t.code), e(t.name), `value="${t.code}"`)).join('')}</div></fieldset>
      ${check('founding_only', o.founding_only, T('mcr.founding'))}${check('is_published', o.is_published, `<b>${T('mcr.publish')}</b>`)}`,
      onOk: f => {
        const x = f.elements, n = k => x[k].value === '' ? null : +x[k].value, tiers = [...f.querySelectorAll('[name=tier]:checked')].map(b => b.value);
        if (!tiers.length) throw new Error(T('mcr.needTier'));
        const body = {tiers, voucher_sen: sen(x.voucher_rm.value), needs_session: x.needs_session.checked, tr: {}};
        for (const l of ['zh', 'bm']) body.tr[l] = Object.fromEntries(['title', 'description', 'how_to_use', 'terms'].map(k => [k, x[`${l}_${k}`].value]));
        for (const k of ['title', 'category', 'description', 'how_to_use', 'terms', 'starts_on', 'ends_on']) body[k] = x[k].value;
        for (const k of ['points_cost', 'voucher_days', 'quantity', 'per_member']) body[k] = n(k);
        for (const k of ['per_year', 'claimable', 'founding_only', 'is_published']) body[k] = x[k].checked;
        return save(() => id ? PUT(`${API}offers/${id}`, body) : POST(API + 'offers', body));
      }});
  }

  function balance(uid) {
    GET(`${API}students/${uid}/ledger`).then(r => {
      const kinds = {event: ['points', 1], achievement: ['points', 1], use: ['credit', -1], adjustP: ['points', 0], adjustC: ['credit', 0], adjustT: ['tier', 0]};
      const d = ask({title: T('mcr.balanceOf', {name: V(r.name)}), ok: T('mcr.save'), body: `<p class="mca-bal">${T('mcr.balanceLine', {p: r.points, c: rm(r.credit), t: r.tier})}</p>
        <label>${T('mcr.change')}<select class="form-select" name="kind">${Object.keys(kinds).map(k => `<option value="${k}">${T('mcr.o.' + k)}</option>`).join('')}</select></label>
        <label><span class="mca-amt"></span><input class="form-input" type="number" name="amount" required></label><p class="mca-mut mca-use" hidden>${T('mcr.useNote')}</p>
        <label>${T('mcr.why')}<input class="form-input" name="detail" maxlength="150" required></label>
        ${r.history.length ? `<details><summary>${T('mcr.history')}</summary><div class="mca-hist">${r.history.map(t => `<div><span>${t.on} · ${T('mcr.r.' + t.kind)}${t.detail ? ': ' + e(t.detail) : ''}${t.status === 'approved' ? '' : ' (' + T('mcr.s.' + t.status) + ')'}</span><b>${t.amount > 0 ? '+' : '−'}${t.currency === 'tier' ? T('mcr.life', {n: Math.abs(t.amount)}) : t.currency === 'points' ? Math.abs(t.amount) : rm(Math.abs(t.amount))}</b></div>`).join('')}</div></details>` : ''}`,
        onOk: f => {
          const k = f.elements.kind.value, [currency, sign] = kinds[k], v = currency !== 'credit' ? +f.elements.amount.value : sen(f.elements.amount.value);
          return save(() => POST(`${API}students/${uid}/ledger`, {currency, kind: k.replace(/[PCT]$/, ''), amount: sign < 0 ? -v : v, detail: f.elements.detail.value}));
        }});
      const f = d.querySelector('form'), show = () => {
        const k = f.elements.kind.value, [currency, sign] = kinds[k], a = f.elements.amount, rule = R().rules.find(x => x.code === k);
        f.querySelector('.mca-amt').textContent = T(currency !== 'credit' ? 'mcr.amountP' : 'mcr.amountC');
        f.querySelector('.mca-use').hidden = k !== 'use';
        a.step = currency !== 'credit' ? 1 : 0.01; a.min = sign ? a.step : ''; a.value = rule && rule.points || '';
      };
      f.elements.kind.onchange = show; show();
    }).catch(err => toast(e(err.message), true));
  }

  window.mcaR = {
    offer, balance,
    waiting: () => R().points.length + R().claims.filter(c => c.status === 'requested').length + R().referrals.filter(f => ['ready', 'same_phone'].includes(f.check)).length,
    rules: () => `<h3 class="mca-h">${T('mcr.rules')}</h3><p class="mca-mut mca-bar">${T('mcr.rulesHelp')}</p>${table([T('mcr.activity'), T('mcr.amount'), T('mcr.credit'), T('mcr.expires'), T('mcr.status'), ''], R().rules.map(r => `<tr><td>${T('mcr.r.' + r.code)}</td><td>${hourly(r.code) ? T('mcr.perHour', {n: r.points}) : r.points}</td><td>${r.code === 'referral' ? rm(r.credit_sen) : '–'}</td><td>${r.expires_days ? T('mcr.days', {n: r.expires_days}) : T('mcr.never')}</td><td>${r.is_active ? tag(T('mcr.on')) : tag(T('mcr.off'), 'grey')}</td><td>${btn(T('mcr.edit'), `mcaR.rule('${r.code}')`)}</td></tr>`).join(''), '')}
      <h3 class="mca-h">${T('mcr.levels')}</h3><p class="mca-mut mca-bar">${T('mcr.levelsHelp')}</p><form class="mca-row" style="align-items:end" onsubmit="event.preventDefault();mcaR.levels(this)">${data().tiers.filter(t => t.code !== 'classic').map(t => `<label class="mca-mut">${T('mcr.levelOf', {t: V(t.name)})}<input class="form-input" type="number" name="${t.code}" min="1" step="1" required value="${t.points}"></label><label class="mca-mut">${T('mcr.offOf', {t: V(t.name)})}<input class="form-input" type="number" name="${t.code}_discount" min="0" max="100" step="1" required value="${t.discount}"></label>`).join('')}<button class="btn btn-secondary">${T('mcr.save')}</button></form>
      <h3 class="mca-h">${T('mcr.hours')}</h3><p class="mca-mut mca-bar">${T('mcr.hoursHelp')}</p>${table([T('mcr.course'), T('mcr.hours')], R().courses.map(c => `<tr><td>${e(c.title)}</td><td><input class="form-input mca-hrs" type="number" min="0.5" max="1000" step="any" value="${c.hours ?? ''}" aria-label="${T('mcr.hoursOf', {t: V(c.title)})}" onchange="mcaR.hours(${c.id}, this.value)"></td></tr>`).join(''), '')}`,
    hours: (id, v) => act(() => PUT(`${API}courses/${id}/hours`, {hours: v === '' ? null : +v})),
    rule: code => {
      const r = R().rules.find(x => x.code === code);
      ask({title: T('mcr.r.' + code), ok: T('mcr.save'), body: `<label>${T(hourly(code) ? 'mcr.amountH' : 'mcr.amountP')}<input class="form-input" type="number" name="points" min="0" step="1" required value="${r.points}"></label>
        ${code === 'referral' ? `<label>${T('mcr.creditRm')}<input class="form-input" type="number" name="credit" min="0" step="0.01" required value="${(r.credit_sen / 100).toFixed(2)}"></label>` : ''}
        <label>${T('mcr.expires')}<input class="form-input" type="number" name="days" min="0" max="3650" step="1" required value="${r.expires_days}"></label>${check('on', r.is_active, `<b>${T('mcr.ruleOn')}</b>`)}`,
        onOk: f => save(() => PUT(API + 'rules/' + code, {points: +f.elements.points.value, credit_sen: code === 'referral' ? sen(f.elements.credit.value) : 0, expires_days: +f.elements.days.value, is_active: f.elements.on.checked}))});
    },
    levels: f => act(() => PUT(API + 'tiers', {premium: +f.elements.premium.value, elite: +f.elements.elite.value, premium_discount: +f.elements.premium_discount.value, elite_discount: +f.elements.elite_discount.value})),
    past: f => {
      const keys = [...f.querySelectorAll('[name=key]:checked')].map(b => b.value);
      return keys.length ? act(() => POST(API + 'points/past', {keys})) : toast(T('mcr.pastNone'), true);
    },
    claim: (id, action) => act(() => POST(`${API}claims/${id}`, {action})),
    points: async (ids, approve) => {
      try { const r = await POST(API + 'points/decide', {ids, approve}); toast(T('mcr.decided', {n: r.done, s: r.skipped})); }
      catch (err) { toast(e(err.message), true); }
      await load();
    },
    approveAll: () => {
      const p = R().points;
      ask({title: T('mcr.qApproveAll', {n: p.length}), text: T('mcr.qApproveAllText', {p: p.reduce((n, x) => n + x.amount, 0)}), ok: T('mcr.approveAll', {n: p.length}), onOk: () => mcaR.points(p.slice(0, 500).map(x => x.id), true)});
    },
    reject: (what, id) => ask({title: T('mcr.qReject'), text: (what === 'claims' ? T('mcr.qRejectClaim') + ' ' : '') + T('mcr.qRejectText'), ok: T('mcr.reject'),
      onOk: () => what === 'points' ? mcaR.points([id], false) : save(() => POST(`${API}${what}/${id}`, what === 'claims' ? {action: 'reject'} : {approve: false}))}),
    referral: id => {
      const f = R().referrals.find(x => x.id === id), rule = R().rules.find(x => x.code === 'referral');
      if (!rule.is_active) { toast(T('mcr.ruleFirst'), true); return; }
      ask({title: T('mcr.qRef'), text: (f.check === 'same_phone' ? T('mcr.qRefPhone') + ' ' : '') + T('mcr.qRefText', {name: V(f.name), r: reward(rule)}), ok: T('mcr.approve'),
        onOk: () => save(() => POST(`${API}referrals/${id}`, {approve: true, confirm_flagged: f.check === 'same_phone'}))});
    },
    voucher: async code => {
      let r;
      try { r = await GET(API + 'voucher?code=' + encodeURIComponent(code)); } catch (err) { toast(e(err.message), true); return; }
      const good = r.status === 'approved';
      ask({title: e(r.title), text: `${e(r.name)} · ${e(r.member_id)}`, body: `<p>${statusTag(r.status)} ${r.expires_on ? T('mcr.useBy', {d: r.expires_on}) : ''}</p>`, ok: good && T('mcr.use'),
        onOk: () => save(() => POST(`${API}claims/${r.id}`, {action: 'use'}))});
    },
  };
  applyLanguage(window.LANG, {rerender: false});
})();
