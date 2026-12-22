"""The first rewards, added once as drafts (see membership_rewards.seed_rewards).
After that they live in the database and are edited in Membership > Rewards."""

_ACCESS = (
    'Once your claim is approved, contact us with your voucher code to get access.',
    '申请获批后，请凭优惠券代码联系我们获取。',
    'Setelah tuntutan diluluskan, hubungi kami dengan kod baucar anda untuk mendapatkan akses.')
_SEAT = (
    'Choose a scheduled session when you claim. Once approved, your seat is booked. Show your voucher code when you arrive.',
    '兑换时请选择已安排的场次。获批后即为您预留名额，到场时请出示优惠券代码。',
    'Pilih sesi yang dijadualkan semasa menuntut. Setelah diluluskan, tempat anda ditempah. Tunjukkan kod baucar semasa hadir.')
_MENTOR = (
    'Once your claim is approved, contact us with your voucher code to arrange a time.',
    '申请获批后，请凭优惠券代码联系我们预约时间。',
    'Setelah tuntutan diluluskan, hubungi kami dengan kod baucar anda untuk menetapkan masa.')
_COURSE = (
    'Sign up for your next course with the same email as your account and give us your voucher code before you pay.',
    '使用与账户相同的电邮报读下一门课程，并在付款前告知我们优惠券代码。',
    'Daftar kursus seterusnya dengan e-mel yang sama seperti akaun anda dan beri kami kod baucar sebelum membayar.')
_T_REWARD = (
    'For your own use. Can’t be exchanged for cash.',
    '仅限本人使用，不可兑换现金。',
    'Untuk kegunaan anda sendiri. Tidak boleh ditukar kepada wang tunai.')
_T_SEAT = (
    'Only for sessions already scheduled, while redemption seats last. For the member only. Can’t be exchanged for cash.',
    '仅限已安排的场次，名额兑完即止。仅限会员本人使用，不可兑换现金。',
    'Hanya untuk sesi yang telah dijadualkan, selagi tempat penebusan masih ada. Untuk ahli sahaja. Tidak boleh ditukar kepada wang tunai.')
_T_VOUCHER = (
    'Valid for 90 days after approval. Course fees only, one voucher per course. Can be used with your tier discount, '
    'but not with referral credit. Can’t be exchanged for cash.',
    '获批后 90 天内有效。仅可抵扣课程费用，每门课程限用一张。可与等级折扣同时使用，但不可与推荐抵用金同时使用。不可兑换现金。',
    'Sah selama 90 hari selepas diluluskan. Untuk yuran kursus sahaja, satu baucar bagi setiap kursus. Boleh digunakan bersama '
    'diskaun peringkat anda, tetapi bukan dengan kredit rujukan. Tidak boleh ditukar kepada wang tunai.')

_ALL, _GROUP, _ELITE = '', 'premium,elite', 'elite'


def _r(points, category, tiers, title, description, how, terms, **extra):
    fields = {'title': title, 'description': description, 'how_to_use': how, 'terms': terms}
    return {'points_cost': points, 'category': category, 'tiers': tiers, **extra,
            **{k: v[0] for k, v in fields.items()},
            'translations': {lang: {k: v[i] for k, v in fields.items()} for i, lang in ((1, 'zh'), (2, 'bm'))}}


REWARDS = [
    _r(500, 'activity', _ALL, ('AI prompt library', 'AI 提示词库', 'Pustaka prompt AI'),
       ('A digital collection of AI prompts you can copy and use.', '可直接复制使用的 AI 提示词数字合集。',
        'Koleksi digital prompt AI yang boleh anda salin dan guna.'), _ACCESS, _T_REWARD),
    _r(800, 'activity', _ALL, ('Coding and automation templates', '编程与自动化模板', 'Templat pengekodan dan automasi'),
       ('Digital templates to start your own coding and automation projects.', '帮助您开始编程与自动化项目的数字模板。',
        'Templat digital untuk memulakan projek pengekodan dan automasi anda.'), _ACCESS, _T_REWARD),
    _r(1000, 'activity', _ALL, ('Future Series live talk or webinar', 'Future Series 直播讲座或网络研讨会',
                                'Ceramah langsung atau webinar Future Series'),
       ('A seat at a live talk or webinar, 45 to 60 minutes.', '一场 45 至 60 分钟的直播讲座或网络研讨会名额。',
        'Satu tempat di ceramah langsung atau webinar, 45 hingga 60 minit.'), _ACCESS, _T_REWARD),
    _r(1500, 'activity', _ALL, ('Guest expert session or recorded mini-course', '专家分享会或录播迷你课程',
                                'Sesi pakar jemputan atau kursus mini rakaman'),
       ('Join a guest expert session, or watch a recorded mini-course.', '参加专家分享会，或观看录播迷你课程。',
        'Sertai sesi pakar jemputan, atau tonton kursus mini rakaman.'), _ACCESS, _T_REWARD),
    _r(2500, 'voucher', _ALL, ('RM50 course voucher', 'RM50 课程优惠券', 'Baucar kursus RM50'),
       ('RM50 off a course fee.', '课程费用立减 RM50。', 'Potongan RM50 daripada yuran kursus.'),
       _COURSE, _T_VOUCHER, voucher_sen=5000),
    _r(3000, 'workshop', _ALL, ('AI Discovery masterclass', 'AI Discovery 大师班', 'Kelas induk AI Discovery'),
       ('A seat in an AI Discovery masterclass, 1 to 2 hours.', '一场 1 至 2 小时的 AI Discovery 大师班名额。',
        'Satu tempat di kelas induk AI Discovery, 1 hingga 2 jam.'), _SEAT, _T_SEAT, needs_session=True),
    _r(4000, 'workshop', _GROUP, ('Practical group workshop', '实战小组工作坊', 'Bengkel kumpulan praktikal'),
       ('A seat in a hands-on group workshop, 2 hours.', '一场 2 小时的实战小组工作坊名额。',
        'Satu tempat di bengkel kumpulan praktikal, 2 jam.'), _SEAT, _T_SEAT, needs_session=True),
    _r(4000, 'activity', _ELITE, ('Private mentoring session', '一对一导师辅导', 'Sesi bimbingan peribadi'),
       ('30 minutes of one-to-one mentoring.', '30 分钟一对一导师辅导。', '30 minit bimbingan satu dengan satu.'),
       _MENTOR, _T_REWARD),
    _r(5000, 'voucher', _ALL, ('RM100 course voucher', 'RM100 课程优惠券', 'Baucar kursus RM100'),
       ('RM100 off a course fee.', '课程费用立减 RM100。', 'Potongan RM100 daripada yuran kursus.'),
       _COURSE, _T_VOUCHER, voucher_sen=10000),
    _r(5000, 'course', _GROUP, ('Selected short course', '精选短期课程', 'Kursus pendek terpilih'),
       ('A seat in a selected short course, 4 hours.', '一门 4 小时精选短期课程的名额。',
        'Satu tempat di kursus pendek terpilih, 4 jam.'), _SEAT, _T_SEAT, needs_session=True),
]
