# -*- coding: utf-8 -*-
"""Анализ на ЕКГ от Polar H10 на живо (130 Hz, едно отвеждане). Ползва се от polar_h10_read.py.

Всеки удар се намира по кривата и се сравнява по форма с обичайния удар. Видове:
  N нормален
  W слаб (камерен извънреден): идва по-рано И е с друга форма
  S ранен с обичайна форма (вероятно предсърден извънреден)
  X неясен / смущение
Събития, които се следят: двойка, поредица от 3+ слаби (камерна поредица), бигеминия, тригеминия,
пауза над 2 сек, бърз ритъм (над 120/мин за 20+ удара), бавен ритъм (под 40/мин за 8+ удара),
неравен ритъм (силно неравни интервали без извънредни удари - повод за проверка за предсърдно мъждене).
Това е помощно следене от едно отвеждане, не е диагноза и не е медицинско изделие.
"""
import collections, datetime as dt, time, math
import numpy as np

HZ = 130.0
NAMES = {'N': 'нормален', 'W': 'слаб (камерен)', 'S': 'ранен с обичайна форма', 'X': 'неясен'}


def movavg(x, n):
    n = max(1, int(n)); c = np.cumsum(np.insert(x, 0, 0.0))
    y = (c[n:] - c[:-n]) / n
    pad = n - 1; return np.concatenate([np.full(pad // 2, y[0]), y, np.full(pad - pad // 2, y[-1])])


def detect(x):
    """Индекси на ударите (най-стръмното спускане R към S) и кривата с изгладена основна линия."""
    hp = x - movavg(x, int(0.6 * HZ))
    d = np.diff(hp, prepend=hp[0]); e = movavg(d * d, int(0.08 * HZ))
    blk = int(2 * HZ); nb = max(1, len(e) // blk)
    bmax = np.array([e[i * blk:(i + 1) * blk].max() for i in range(nb)])
    thr_b = np.array([0.25 * np.median(bmax[max(0, i - 5):i + 6]) for i in range(nb)])
    thr = np.repeat(thr_b, blk); thr = np.concatenate([thr, np.full(len(e) - len(thr), thr_b[-1])])
    above = e > thr; peaks = []; i = 0; n = len(e); ref = int(0.28 * HZ)
    while i < n:
        if above[i]:
            j = i
            while j < n and above[j] and j - i < int(0.25 * HZ): j += 1
            a = max(0, i - 4); b = min(n, j + 4)
            p = a + int(np.argmin(d[a:b]))
            if peaks and p - peaks[-1] < ref:
                if d[p] < d[peaks[-1]] * 1.5: peaks[-1] = p
            else: peaks.append(p)
            i = max(j, p + 1)
        else: i += 1
    # Търсене назад: при празнина над 1,5 обичайни интервала се търси по-слаб удар вътре в нея с по-нисък праг
    # (ниски широки камерни удари иначе се пропускат и празнината изглежда като пауза).
    if len(peaks) >= 6:
        pk = sorted(peaks); rrm = float(np.median(np.diff(pk)))
        typ = float(np.median([np.ptp(hp[max(0, q - 10):q + 10]) for q in pk])); add = []
        for a0, b0 in zip(pk[:-1], pk[1:]):
            if b0 - a0 <= 1.5 * rrm: continue
            lo = a0 + int(0.30 * HZ); hi = b0 - int(0.30 * HZ)
            if hi - lo < 5: continue
            j = lo + int(np.argmax(e[lo:hi]))
            if e[j] > 0.2 * thr[min(j, len(thr) - 1)] and np.ptp(hp[max(0, j - 12):j + 12]) > 0.25 * typ:
                add.append(max(0, j - 4) + int(np.argmin(d[max(0, j - 4):j + 5])))
        peaks = sorted(pk + add)
    return np.array(peaks, dtype=int), hp


def _orient(avg, t):
    """Ориентация на усреднения удар: (QRS обърнат?, T надолу?). QRS е обърнат, когато големият зъбец надолу идва
    преди големия нагоре; T е надолу, когато по-голямото отклонение след удара е отрицателно."""
    m = (t > -90) & (t < 70); q = avg[m]; tq = t[m]
    qrs_inv = bool(tq[np.argmin(q)] < tq[np.argmax(q)] and abs(q.min()) > 0.5 * abs(q.max()))
    tw = avg[(t > 140) & (t < 400)]
    t_neg = bool(abs(tw.min()) > 1.3 * abs(tw.max()) and abs(tw.min()) > 30)
    return qrs_inv, t_neg


def is_inverted(W):
    """Обърнат сигнал (колан наопаки): в усреднения спокоен удар и QRS, и T вълната са обърнати."""
    if len(W) < 10: return False
    pre = int(0.30 * HZ); post = int(0.65 * HZ); t = np.arange(-pre, post) / HZ * 1000.0
    avg = np.median(np.array(W), axis=0); avg = avg - np.median(avg[(t > -290) & (t < -230)])
    qi, tn = _orient(avg, t)
    return qi and tn


def measure_intervals(W, R):
    """PR, QRS, QT и QTc от усреднения нормален удар. W: прозорци от -0,30 до +0,65 сек около удара (микроволти),
    R: интервалите им (ms). Едно отвеждане, 130 Hz: ориентир с грешка около +-20-30 ms."""
    if len(W) < 30: return None
    pre = int(0.30 * HZ); post = int(0.65 * HZ)
    t = np.arange(-pre, post) / HZ * 1000.0; avg = np.median(np.array(W), axis=0)
    avg = avg - np.median(avg[(t > -290) & (t < -230)])
    # обърнат QRS (коланът е наопаки): обръщам целия удар и го подравнявам наново. Отделно: ако след това T вълната
    # пак сочи надолу, краят й се мери по нея (иначе се взима малката гърбица след нея и QT излиза с 80-90 ms по-дълъг)
    qi, tn = _orient(avg, t); inv = qi and tn
    if qi:
        avg = -avg; tn = not tn if tn else _orient(avg, t)[1]
        mm = (t > -90) & (t < 60); g = np.gradient(avg)
        t = t - t[mm][np.argmin(g[mm])]
        bm = (t > -290) & (t < -230)
        if bm.sum() >= 3: avg = avg - np.median(avg[bm])
    tsign = -1.0 if tn else 1.0
    ti = np.arange(np.ceil(t[0]), np.floor(t[-1])); a = np.interp(ti, t, avg); d = np.gradient(a)
    m0 = (ti > -60) & (ti < 10); i = int(np.where(ti == ti[m0][np.argmax(a[m0])])[0][0])
    while i > 0 and not (abs(d[i]) < 1.2 and abs(a[i]) < 40): i -= 1
    qon = ti[i]
    m1 = (ti > 0) & (ti < 60); smin = ti[m1][np.argmin(a[m1])]; j = int(np.where(ti == smin)[0][0])
    while j < len(ti) - 1 and not (abs(d[j]) < 1.0 and ti[j] - smin > 15): j += 1
    jp = ti[j]
    aT = a * tsign; dT = d * tsign                      # T вълната, обърната нагоре, ако сочи надолу
    m2 = (ti > jp + 60) & (ti < 480); tp = ti[m2][np.argmax(aT[m2])]; tamp = float(aT[m2].max())
    if tamp < 30: return None
    m3 = (ti > tp) & (ti < tp + 200); k = int(np.argmin(dT[m3])); sl = dT[m3][k]
    if sl >= 0: return None
    tail = np.median(aT[(ti > tp + 180) & (ti < tp + 260)]) if tp + 260 < ti[-1] else 0.0
    tend = ti[m3][k] + (tail - aT[m3][k]) / sl
    m4 = (ti > qon - 260) & (ti < qon - 60); pamp = float(a[m4].max()); pr = None
    if pamp > 20:
        q = int(np.where(ti == ti[m4][np.argmax(a[m4])])[0][0])
        while q > 0 and a[q] > 0.15 * pamp: q -= 1
        pr = float(qon - ti[q])
    rrm = float(np.median(R)); qt = float(tend - qon)
    if not (250 < qt < 650): return None
    return dict(n=len(W), inv=inv, t_neg=bool(tn), rr=round(rrm), pr=round(pr) if pr else None, qrs=round(float(jp - qon)), qt=round(qt),
                qtc_bazett=round(qt / (rrm / 1000.0) ** 0.5), qtc_fridericia=round(qt / (rrm / 1000.0) ** (1 / 3.0)))


def swings_per_sec(seg, thr=250.0):
    """Качество на сигнала: брой големи размахи (над 0,25 mV между съседни върхове) в секунда.
    Чиста ЕКГ дава 3-7 в секунда (и при бигеминия и движение); колан без контакт с кожата дава над 50."""
    if len(seg) < 20: return 0.0
    d = np.diff(seg); sg = np.sign(d); idx = np.nonzero(sg[1:] * sg[:-1] < 0)[0] + 1
    if len(idx) < 2: return 0.0
    return float((np.abs(np.diff(seg[idx])) > thr).sum()) / (len(seg) / HZ)


SETTLE_BEATS = 6                                            # толкова равни удара подред трябват след връщане на сигнала, преди да се брои
SETTLE_MAX = 20                                             # но не повече от толкова удара общо (при бигеминия равни удари няма)
STUCK_BEATS = 12                                            # толкова поредни равни "неясни" удара = запомненото е грешно, учи се наново
ARTEFACT_UV = 2500.0                                        # връх над това (и над 3 пъти обичайния размах) е смущение, не удар
QUIET_SEC = 20.0                                            # толкова секунди след успокояването не се обявяват паузи и изпуснати удари
OFF_BODY_UV = 10000.0                                       # размах над 10 mV за 2 секунди не е от сърцето
NOISE_SWINGS = 30.0                                         # над толкова размаха в секунда сигналът не е ЕКГ (чиста ЕКГ: до ~17, колан без контакт: над 50)


class Window:
    """Брояч за плъзгащ се прозорец (секунди)."""
    def __init__(self, sec): self.sec = sec; self.q = collections.deque(); self.c = collections.Counter()
    def add(self, t, lab):
        self.q.append((t, lab)); self.c[lab] += 1
        while self.q and t - self.q[0][0] > self.sec:
            _, l = self.q.popleft(); self.c[l] -= 1
    MIN_BEATS = 30                                          # под толкова удара в прозореца процентът не значи нищо

    def pct(self, lab='W'):
        """Дял в проценти, или None, ако в прозореца има твърде малко класирани удари (след прекъсване, лош сигнал)."""
        n = self.c['N'] + self.c['W'] + self.c['S']
        return (100.0 * self.c[lab] / n) if n >= self.MIN_BEATS else None
    def full(self, t0, t): return t - t0 >= self.sec


# ---------------------------------------------------------------------------------------------
# Обучен модел за камерните (слабите) удари: градиентни дървета, обучени върху публичните бази MIT-BIH, INCART и
# Icentia11k (виж VALIDATION.md). Чете се от pvc_model.json до този файл; ако файлът липсва, броят правилата.
# ---------------------------------------------------------------------------------------------
def _load_model():
    import json, os
    p = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'pvc_model.json')
    if os.environ.get('POLAR_H10_NO_MODEL'): return None
    try:
        M = json.load(open(p, encoding='utf-8'))
        return M if (M.get('trees') and M.get('n_features') == LiveECG_NF) else None
    except Exception:
        return None


LiveECG_NF = 41
# Движение (акселерометър на колана), разсейване на ускорението за секунда в mg: покой е под ~20
MOTION_ANY = 50.0        # над това: "движение" - събитията се отбелязват като по-несигурни
REST_MG = 25.0           # под това (медиана за интервала) тялото е в покой: бърз пулс тогава не е от натоварване
PAIR_MIN_TPL = 8          # толкова единични слаби удара трябват, за да има образец на обичайния слаб
PAIR_FIRST_MAX = 0.65     # първият от двойката прилича на обичайния слаб по-малко от това
PAIR_SAME = 0.85          # и двата удара приличат на обичайния слаб поне толкова: двойка с еднаква форма
PAIR_SECOND_MIN = 0.90    # а вторият е обичайният слаб (иначе образецът не важи и двойката остава)
MOTION_STRONG = 150.0    # над това: сътресение - за "слаб удар" се иска много сигурен модел
MOTION_TH = 0.8
MOTION_EVENTS = ('уязвима зона', 'двойка', 'камерна поредица', 'камерна тахикардия', 'ускорен камерен ритъм', 'продължителна камерна тахикардия', 'бигеминия', 'тригеминия')
MODEL = _load_model()


def model_prob(F):
    """Вероятност ударът да е камерен, по признаците F (липсващите стойности са nan)."""
    nanv = MODEL['nan']; x = [(nanv if (v != v) else v) for v in F]; s = MODEL['init']; lr = MODEL.get('lr', 1.0)
    for T in MODEL['trees']:
        k = 0; L = T['l']; f = T['f']; th = T['t']; R = T['r']
        while L[k] != -1: k = L[k] if x[f[k]] <= th[k] else R[k]
        s += lr * T['v'][k]
    return 1.0 / (1.0 + math.exp(-s)) if s > -50 else 0.0


# ---------------------------------------------------------------------------------------------
# Ритми "за всеки случай": предсърдно мъждене (по интервалите) и камерно мъждене/трептене (по самата крива).
# И двете са ОРИЕНТИР - едно отвеждане от колан не замества ЕКГ. Точността е описана в ACCURACY по-долу.
# ---------------------------------------------------------------------------------------------
def _load_rhythm():
    import json, os
    try:
        M = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'rhythm_model.json'), encoding='utf-8'))
        return M if (M.get('trees') and M.get('n_features') == 14) else None
    except Exception:
        return None


AFMODEL = _load_rhythm()
AF_NB = 32


def af_features(rr):
    """Признаци за предсърдно мъждене от последните 32 интервала (ms) - само от интервалите."""
    r = np.asarray(rr, float); m = float(r.mean()); med = float(np.median(r)); d = np.diff(r); ad = np.abs(d)
    rm = float(np.sqrt(np.mean(d * d))) / m
    c = r - m; v = float(np.dot(c, c)) or 1.0
    ac1 = float(np.dot(c[1:], c[:-1])) / v; ac2 = float(np.dot(c[2:], c[:-2])) / v
    tp = float(np.mean((d[1:] * d[:-1]) < 0))
    h = np.histogram(np.clip(d / m, -0.5, 0.5), bins=16, range=(-0.5, 0.5))[0] / len(d); h = h[h > 0]
    ent = float(-(h * np.log(h)).sum()) / np.log(16)
    q25, q50, q75 = np.percentile(ad, [25, 50, 75])
    dev = np.abs(r - med) / med
    return [m, rm, float(np.mean(ad > 0.06 * m)), float(np.mean(dev > 0.08)), ac1, ac2, tp, ent,
            q50 / m, q25 / (q75 + 1e-9), float(np.std(r)) / m, float(np.mean(dev > 0.20)),
            float(np.percentile(r, 5)) / med, float(np.percentile(r, 95)) / med]


def af_prob(F):
    s = AFMODEL['init']
    for T in AFMODEL['trees']:
        k = 0; L = T['l']
        while L[k] != -1: k = L[k] if F[T['f'][k]] <= T['t'][k] else T['r'][k]
        s += T['v'][k]
    return 1.0 / (1.0 + math.exp(-s)) if s > -50 else 0.0


VF_WN = int(4 * HZ)
_VF_HANN = np.hanning(VF_WN); _VF_FR = np.fft.rfftfreq(VF_WN, 1 / HZ)
VF_LEAK, VF_CONC, VF_ISO = 0.50, 0.45, 0.50                           # резервно правило, ако липсва обученият модел
VFMODEL = (AFMODEL or {}).get('vf')                                     # обучен върху VFDB: камерно мъждене/трептене и бърза камерна тахикардия
VF_NEED, VF_OF = ((VFMODEL['need'], VFMODEL['of']) if VFMODEL else (5, 8))   # толкова от последните секунди


def vf_prep(x):
    """Маха бавното плаване (пълзяща средна 0,6 s) и леко изглажда."""
    x = np.asarray(x, float); n = int(0.6 * HZ) | 1
    c = np.cumsum(np.insert(x, 0, 0.0)); ma = (c[n:] - c[:-n]) / n
    ma = np.concatenate([np.full(n // 2, ma[0]), ma, np.full(len(x) - len(ma) - n // 2, ma[-1])])
    return np.convolve(x - ma, np.ones(3) / 3, mode='same')


def vf_features(w):
    """4 секунди крива -> (вълнообразност, честота Hz, събраност на спектъра, дял време край нулата, размах)."""
    w = w - w.mean(); a = np.abs(w); s = a.sum(); ds = np.abs(np.diff(w)).sum()
    if s <= 0 or ds <= 0: return (1.0, 0.0, 0.0, 1.0, 0.0)
    N = int(np.pi * s / ds + 0.5); N = max(1, min(N, VF_WN // 2))
    leak = float(np.abs(w[N:] + w[:-N]).sum() / (a[N:] + a[:-N]).sum())
    P = np.abs(np.fft.rfft(w * _VF_HANN)) ** 2
    band = (_VF_FR >= 1.0) & (_VF_FR <= 10.0); k = int(np.argmax(np.where(band, P, 0))); f = float(_VF_FR[k])
    tot = float(P[(_VF_FR >= 0.5) & (_VF_FR <= 40)].sum()) or 1.0
    conc = float(P[(_VF_FR >= 0.7 * f) & (_VF_FR <= 1.4 * f)].sum()) / tot
    return (leak, f, conc, float(np.mean(a < 0.15 * float(a.max()))), float(w.max() - w.min()))


def vf_like(w):
    F = vf_features(w); lk, f, cc, iso, pp = F
    if VFMODEL:
        s = VFMODEL['init']
        for T in VFMODEL['trees']:
            k = 0; L = T['l']
            while L[k] != -1: k = L[k] if F[T['f'][k]] <= T['t'][k] else T['r'][k]
            s += T['v'][k]
        return (s > -50 and 1.0 / (1.0 + math.exp(-s)) >= VFMODEL['threshold']), f
    return (lk < VF_LEAK and 2.0 <= f <= 9.0 and cc > VF_CONC and iso < VF_ISO and pp > 150.0), f


# Какво хваща програмата - мерено върху публични бази с удари и ритми, надписани от кардиолози (не върху записи с колана).
# Изписва се под таблото. Обновява се тук, когато се добави база или се обучи наново.
ACCURACY = [
    'Какво хваща (по публични бази, не по записи с колана):',
    'слаби удари 84-90% (вкл. 103 невиждани болни) | при здрави: 2 лъжливи/24 ч',
    'бигеминия 77% | двойки ~70% | серии ~50%',
    'предсърдно мъждене 87% от епизодите (30 болни), ~3 лъжливи на 24 ч',
    'камерно мъждене 89% (VFDB) | камерна тахикардия над 8 сек: 68-84%',
    'надкамерни удари: без точност. Всичко е ориентир от едно отвеждане.',
]


ALARM_KINDS = ('двойка', 'камерна поредица', 'камерна тахикардия', 'продължителна камерна тахикардия', 'ускорен камерен ритъм',
               'пауза', 'изпуснат удар', 'уязвима зона', 'дълъг QTc', 'тахикардия в покой', 'внезапна тахикардия')


def qrs_onset_before(x, c, up=8):
    """Колко ms преди точката на удара c (индекс в x) започва QRS. Сигналът се сгъстява 8 пъти (около 1 ms стъпка);
    началото е мястото, от което наклонът остава под прага 12 ms назад. Връща None, ако няма достатъчно сигнал.
    Служи за интервала на сцепление "начало-начало", както се мери на 12 отвеждания: при широк слаб удар точката
    на удара е около 70 ms след началото, при нормалния около 23 ms (проверено на 328 двойки, 01.01.2027)."""
    a = c - int(0.25 * HZ); b = c + int(0.08 * HZ)
    if a < 0 or b >= len(x): return None
    y = x[a:b] - np.median(x[a:a + 10]); n = len(y)
    z = np.interp(np.arange(0, n - 1, 1.0 / up), np.arange(n), y); f = HZ * up
    cc = int(0.25 * f); w = int(0.06 * f)
    k = cc - w + int(np.argmax(np.abs(z[cc - w:cc + w])))
    d = np.abs(np.gradient(z)); base = float(np.median(d[:int(0.08 * f)])) + 1e-9
    thr = max(6.0 * base, 0.08 * float(d[max(0, k - int(0.08 * f)):k + 1].max())); q = int(0.012 * f); j = k
    while j > int(0.02 * f) and not np.all(d[j - q:j] < thr): j -= 1
    return (cc - j) / f * 1000.0


def strip_check(x, beats, ev_off, usual_uv, motion_mg=0.0, had_gap=False):
    """Проверка на лента около тревога: прилича ли на истинско събитие или на смущение.
    x - отчетите (микроволти); beats - [(секунда от началото на лентата, етикет)]; ev_off - на коя секунда е тревогата;
    usual_uv - обичайният размах на удара. Връща (оценка, [причини]). Това е ориентир, не диагноза."""
    x = np.asarray(x, dtype=float); why = []; bad = 0
    w = int(0.3 * HZ); step = max(1, w // 3); big = 0.0
    for i in range(0, max(1, len(x) - w), step):
        seg = x[i:i + w]; big = max(big, float(seg.max() - seg.min()))
    usual = float(usual_uv) if usual_uv else 0.0
    if usual and big > max(2.0 * ARTEFACT_UV, 6.0 * usual):
        bad += 2; why.append('скок от %.1f mV при обичаен удар %.1f mV - смущение от електрода (допир, ставане)' % (big / 1000.0, 2 * usual / 1000.0))
    elif usual and big > max(ARTEFACT_UV, 4.0 * usual):
        bad += 1; why.append('връх от %.1f mV при обичаен удар %.1f mV - по-голям от нормален удар' % (big / 1000.0, 2 * usual / 1000.0))
    near = [l for o, l in beats if abs(o - ev_off) <= 4.0]
    nx = near.count('X')
    if nx >= 3: bad += 2; why.append('%d неясни удара до 4 сек около тревогата - сигналът не се чете' % nx)
    elif nx >= 1: bad += 1; why.append('%d неясен удар до тревогата' % nx)
    if had_gap: bad += 2; why.append('прекъсване на връзката с колана в лентата')
    if motion_mg >= MOTION_STRONG: bad += 1; why.append('движение на тялото в същия момент (%d mg)' % round(motion_mg))
    if len(x) > HZ:                                             # плаваща нулева линия: бавни колебания, по-големи от самия удар
        slow = movavg(x, int(0.6 * HZ)); drift = float(np.percentile(slow, 98) - np.percentile(slow, 2))
        if usual and drift > 3.0 * usual: bad += 1; why.append('нулевата линия плава с %.1f mV' % (drift / 1000.0))
    if bad >= 2: return 'вероятно смущение', why
    if bad == 1: return 'несигурно', why
    return 'чиста лента - покажи я на лекаря', ['няма скокове, неясни удари, движение или прекъсване около тревогата']


class LiveECG:
    PRE = int(0.10 * HZ); POST = int(0.22 * HZ)

    def __init__(self, on_event=None, clock=time.time):
        self.buf = np.zeros(0); self.seen = 0            # seen = общ брой получени проби
        self.keep_feat = False; self.feat = []; self.last_p = None   # признаци на ударите (за обучение) и последна вероятност от модела
        self._mot_t = []; self._mot_v = []; self.events_motion = collections.Counter(); self.w_motion = 0; self.w_blocked = 0   # движение
        self.last_abs = None; self.done_to = 0           # абсолютен индекс на последния приет удар
        self.tpl = collections.deque(maxlen=40)          # форми на последните нормални удари
        self.rrn = collections.deque(maxlen=15)          # интервали на последните нормални удари
        self.rr3 = collections.deque(maxlen=3)           # последните 3 интервала на удари с обичайна форма (текущият ритъм)
        self.amp = collections.deque(maxlen=40)
        self._xreg = 0; self._xprev = None
        self.total = collections.Counter(); self.events = collections.Counter()
        self.w5 = Window(300); self.w60 = Window(3600)
        self.hist = collections.deque(maxlen=12)         # последните етикети (за бигеминия/тригеминия)
        self.rrall = collections.deque(maxlen=60)        # (интервал, етикет) за ритъма
        self.wrun = 0; self.big_w = 0; self.tri_w = 0; self.big_beats = 0
        self.big_ms = 0.0; self.rec_ms = 0.0; self.rr5 = collections.deque(maxlen=5)   # време в бигеминия / общо време
        self.state = ''; self.t0 = None; self.clock = clock; self.on_event = on_event or (lambda *a: None)
        self._fast = self._slow = 0; self._irr_on = False; self._pending = 0
        self.srun = 0; self.run_rr = []; self.run_t0 = None; self._sust = False
        self.hr10 = collections.deque(maxlen=10); self.tachy_ms = self.brady_ms = self.irr_ms = 0.0
        self._jq = collections.deque(maxlen=16); self._jump_t = -1e9
        self.pair_same = 0; self.pair_diff = 0; self._pair_note = ''
        self.ci_recent = collections.deque(maxlen=64)       # (час на удара, сцепление) за записа във файла с ударите
        self.ci = []; self.ci_last = None                   # сцепление: (ms, предходен синусов интервал или None, предходен интервал, час)
        self.wtpl = collections.deque(maxlen=30); self._wpend = None      # форми на обичайния слаб удар (единични, между два нормални)
        self._tachy_s = self._brady_s = 0.0; self._tachy_on = self._brady_on = False
        self.beats = []                                   # приети удари: (време, интервал ms, етикет, сходство)
        self.noise_run = 0; self.noise_ms = 0.0; self.bad_signal = False
        self.pol = collections.deque(maxlen=40)          # за всеки нормален удар: (най-висока, най-ниска точка) - посока на кривата
        self.relearn_t = None; self.last_t = None
        self._sprev = None; self._sn = 0; self.quiet_t = None    # успокояване след връщане на сигнала
        self.qtw = collections.deque(maxlen=200); self.qtr = collections.deque(maxlen=200)   # последните ~3 мин нормални удари за QT
        self.iv = None; self.iv_max = None; self._qt_n = 0
        self.ront = 0; self.ront_t = None                  # слаби удари преди края на QT (в уязвимата зона) и кога е бил последният
        self.cpl_n = 0; self.cpl_sum = 0.0; self.cpl_min = None   # запас: интервал до слабия удар минус QT (ms)
        self.af_rr = collections.deque(maxlen=AF_NB); self.af_p = collections.deque(maxlen=16); self.af_on = False; self.af_n = 0; self.af_ms = 0.0
        self.vf_q = collections.deque(maxlen=VF_OF); self.vf_on = False; self.vf_s = 0

    # --- вход ---
    def feed(self, samples, t_last=None):
        """Подава нови проби (микроволти). t_last = час на последната проба. Връща новите удари."""
        x = np.asarray(samples, dtype=float)
        if not len(x): return []
        self.buf = np.concatenate([self.buf, x])[-int(20 * HZ):]
        self.seen += len(x); self._pending += len(x)
        self._t_last = t_last if t_last is not None else self.clock()
        if self.t0 is None: self.t0 = self._t_last - len(x) / HZ
        if self._pending < HZ or len(self.buf) < 6 * HZ: return []
        self._pending = 0
        self._vf_check()
        return self._process()

    def _vf_check(self):
        """Веднъж в секунда: последните 4 секунди приличат ли на камерно мъждене/трептене (вълна без отделни удари)."""
        if len(self.buf) < int(6 * HZ): return
        hit, f = vf_like(vf_prep(self.buf[-int(6 * HZ):])[-VF_WN:])
        if hit and (self.bad_signal or self.motion_at(self._t_last - 2.0) >= MOTION_STRONG): hit = False   # сътресение или колан без контакт
        self.vf_q.append(1 if hit else 0); n = sum(self.vf_q)
        if hit: self.vf_s += 1
        if not self.vf_on and n >= VF_NEED:
            self.vf_on = True
            self._ev(self._t_last, 'камерно мъждене', 'мъждене/трептене или бърза камерна тахикардия: вълна без ясни удари, %d/мин (ориентир) - ако ти е зле: 112' % round(f * 60))
        elif self.vf_on and n <= 1: self.vf_on = False

    def _af_check(self, t, rr):
        """На всеки 4 удара: по последните 32 интервала - съмнение за предсърдно мъждене."""
        if not AFMODEL or not (200 < rr < 3000): return
        self.af_rr.append(rr); self.af_n += 1
        if self.af_on: self.af_ms += rr
        if len(self.af_rr) < AF_NB or self.af_n % 4: return
        self.af_p.append(af_prob(af_features(self.af_rr)))
        if len(self.af_p) < 16: return
        md = float(np.median(self.af_p))
        if not self.af_on and md >= AFMODEL.get('on', 0.9):
            self.af_on = True; self._ev(t, 'предсърдно мъждене', 'съмнение: интервалите са безредни от около минута (ориентир) - да се види от лекар')
        elif self.af_on and md < AFMODEL.get('off', 0.4): self.af_on = False

    def _process(self):
        peaks, hp = detect(self.buf)
        off = self.seen - len(self.buf); out = []
        for p in peaks:
            a = off + int(p)
            if a <= self.done_to or p + self.POST + 3 + int(0.5 * HZ) > len(self.buf) or p - self.PRE - 3 < 0: continue
            if self.last_abs is not None and a - self.last_abs < int(0.25 * HZ): continue
            out.append(self._beat(a, p, hp))
            self._qt_collect(p, out[-1])
            self.done_to = a
        return out

    def _qt_collect(self, p, beat):
        """Трупа спокойните нормални удари и на всеки 20 преизчислява QT/QTc от усреднения удар."""
        t, rr, lab, corr = beat
        pre = int(0.30 * HZ); post = int(0.65 * HZ)
        prev = self.hist[-2] if len(self.hist) > 1 else 'N'
        if lab != 'N' or prev != 'N' or corr < 0.95 or not rr or not (600 < rr < 1300): return
        if p - pre < 0 or p + post > len(self.buf): return
        self.qtw.append(self.buf[p - pre:p + post].copy()); self.qtr.append(rr); self._qt_n += 1
        if self._qt_n >= 10 and self._qt_n % 5 == 0:          # бърза проверка за обърнат колан: след първите 10 спокойни удара
            try: self.inverted = is_inverted(list(self.qtw)[-40:])
            except Exception: pass
        if self._qt_n % 20 == 0 and len(self.qtw) >= 30:
            try: iv = measure_intervals(list(self.qtw), list(self.qtr))
            except Exception: iv = None
            if iv:
                self.iv = iv
                if self.iv_max is None or iv['qtc_fridericia'] > self.iv_max['qtc_fridericia']: self.iv_max = dict(iv, at=t)
                # тревога за дълъг QTc само ако две поредни измервания (по 20 удара едно след друго) са над прага:
                # единично измерване може да е сбъркало края на Т-вълната при плаваща нулева линия
                self._qt_hi = getattr(self, '_qt_hi', 0) + 1 if iv['qtc_fridericia'] >= 480 else 0
                if self._qt_hi >= 2 and not getattr(self, '_qt_warned', False):
                    self._qt_warned = True; self._ev(t, 'дълъг QTc', 'QTc %d ms по Fridericia (ориентир от едно отвеждане); да се покаже на лекаря' % iv['qtc_fridericia'])

    def _qt_reset(self):
        """Коланът може да е преместен или обърнат: посоката му и QT се определят наново, само от новите удари."""
        self.qtw.clear(); self.qtr.clear(); self._qt_n = 0; self.inverted = None

    def gap(self):
        """Прекъсване на сигнала: следващият удар не се сравнява по време с последния преди прекъсването.
        Броячите и образецът на удара се пазят."""
        self.buf = np.zeros(0); self.done_to = self.seen; self.last_abs = None; self._pending = 0
        self._jq.clear()
        self.settle = SETTLE_BEATS; self._sprev = None; self._sn = 0; self.rrn.clear(); self.rr3.clear()         # и пулсът може да е друг след прекъсването
        self._qt_reset()
        self.tpl.clear(); self._wpend = None; self.amp.clear(); self.pol.clear(); self.xrun = 0      # след прекъсване коланът може да е преместен: образецът се учи наново
        self.hist.clear(); self.hr10.clear(); self.rr5.clear(); self.rrall.clear()
        self.wrun = self.srun = 0; self.state = ''; self._fast = self._slow = 0
        self.af_rr.clear(); self.af_p.clear(); self.af_on = False; self.vf_q.clear(); self.vf_on = False
        self._tachy_s = self._brady_s = 0.0; self._tachy_on = self._brady_on = self._irr_on = False

    # --- един удар ---
    def _beat(self, a, p, hp):
        self._wcheck(self._t_last)
        rr = None if self.last_abs is None else (a - self.last_abs) / HZ * 1000.0
        t = self._t_last - (self.seen - 1 - a) / HZ
        w0 = hp[p - self.PRE:p + self.POST]; amp = float(np.max(np.abs(w0)))
        corr = 1.0
        if len(self.tpl) >= 8:
            tp = np.median(np.array(self.tpl), axis=0); tp = tp - tp.mean(); tn = np.linalg.norm(tp) or 1.0
            corr = -1.0
            for sh in (-2, -1, 0, 1, 2):
                w = hp[p - self.PRE + sh:p + self.POST + sh]; w = w - w.mean()
                corr = max(corr, float(np.dot(w, tp) / ((np.linalg.norm(w) or 1.0) * tn)))
        base = float(np.median(self.rrn)) if len(self.rrn) >= 4 else None
        amed = float(np.median(self.amp)) if len(self.amp) >= 8 else None
        early = bool(rr and base and rr < 0.90 * base)
        odd = corr < 0.88
        prev = self.hist[-1] if self.hist else 'N'
        w2 = hp[max(0, p - int(HZ)):p + int(HZ)]
        F = self._features(a, p, hp, rr, w0, amp, corr, base, amed, w2)
        # не е ЕКГ: или ситен шум (сухи електроди), или огромни отклонения над 10 mV (коланът е свален и виси)
        # прагът за "голям размах" следва големината на удара: при силен сигнал (едри удари, едри T вълни) чистата ЕКГ
        # иначе се взема за шум (в базата INCART така отпадаха до 2/3 от ударите)
        sw_thr = max(250.0, 0.3 * amed) if amed else 250.0
        noise = swings_per_sec(w2, sw_thr) > NOISE_SWINGS or (len(w2) and float(w2.max() - w2.min()) > max(OFF_BODY_UV, 8.0 * amed if amed else 0.0))
        if noise:                                            # не е ЕКГ (колан без контакт, сухи електроди): нищо не се брои
            lab = 'X'; self.noise_run += 1
            if rr and rr < 6000: self.noise_ms += rr
            if self.noise_run == 8 and not self.bad_signal:
                self.bad_signal = True; self._ev(t, 'лош сигнал', 'това не е ЕКГ - коланът няма контакт с кожата или електродите са сухи; ударите не се броят')
            self.hist.append('X'); self.wrun = self.srun = 0; self.state = ''
            self.total['X'] += 1; self.last_abs = a
            self.beats.append((t, rr, 'X', 0.0)); self._fin(F, 'X', 1)
            return (t, rr, 'X', 0.0)
        if self.noise_run:
            if self.bad_signal:
                # Коланът е бил свален и сложен пак: може да е на друго място или обърнат, а пулсът да е друг.
                # Старият образец и старият обичаен интервал не важат - всичко се учи наново, а първите удари
                # не се броят, докато сигналът се успокои (иначе нормални удари излизат "слаби", "двойка", "поредица").
                self._qt_reset(); self.tpl.clear(); self._wpend = None; self.amp.clear(); self.pol.clear(); self.rrn.clear(); self.rr3.clear()
                self.hist.clear(); self.wrun = self.srun = 0; self.state = ''; self.xrun = 0
                self.settle = SETTLE_BEATS; self._sprev = None; self._sn = 0
                self._ev(t, 'сигналът се върна', 'ЕКГ се чете отново; изчаквам %d равни удара подред, преди да броя' % SETTLE_BEATS)
            self.noise_run = 0; self.bad_signal = False; rr = None; early = False   # първият удар след смущението не се сравнява по време
            base = float(np.median(self.rrn)) if len(self.rrn) >= 4 else None
            amed = float(np.median(self.amp)) if len(self.amp) >= 8 else None
            if len(self.tpl) < 8: corr = 1.0; odd = False
        if getattr(self, 'settle', 0) > 0:                   # успокояване след връщане на сигнала или след прекъсване
            # Докато коланът се намества, върховете са смущения и идват през неравни интервали. Затова не стигат
            # 6 удара: трябват 6 ПОРЕДНИ с равен интервал (всеки в рамките на 0,8-1,25 от предишния); иначе
            # смущенията се броят за нормални удари и се обявяват лъжливи "пауза" и "изпуснат удар".
            rr_ok = rr is not None and 300 < rr < 2000
            if rr is not None and (not rr_ok or (self._sprev is not None and not (0.8 <= rr / self._sprev <= 1.25))):
                self.settle = SETTLE_BEATS
            else:
                self.settle -= 1
            self._sprev = rr if rr_ok else None; self._sn += 1
            if self._sn >= SETTLE_MAX: self.settle = 0
            if self.settle <= 0: self.quiet_t = t; self._sprev = None; self._sn = 0
            self.hist.append('X'); self.total['X'] += 1; self.last_abs = a
            self.beats.append((t, rr, 'X', 0.0)); self._fin(F, 'X', 2)
            return (t, rr, 'X', 0.0)
        s2 = hp[max(0, p - int(HZ)):p + int(HZ)]
        busy = bool(amed and float((np.abs(s2) > 0.6 * amed).mean()) > 0.20)      # основната линия „плува“ силно: движение
        if amed and (busy or amp > 3 * amed or amp < 0.2 * amed): lab = 'X'     # необичайно висок размах = смущение от движение
        elif rr is not None and (rr < 250 or rr > 6000): lab = 'X'
        elif len(self.tpl) < 8 and early: lab = 'X'       # още няма образец: ранният удар не се класира
        elif odd and early: lab = 'W'                       # и вторият удар от двойка идва рано; друга форма без ранно идване = неясен
                                                            # (иначе нормален удар, изкривен от движение след слаб удар, се броеше за серия)
        elif odd:
            lab = 'X'
            # Много поредни удари с друга форма, но в обичайното си време: не са извънредни, а формата на
            # нормалния удар се е сменила (преместен или обърнат колан, смяна на позата). Образецът се учи наново.
            self.xrun = getattr(self, 'xrun', 0) + 1
            if self.xrun >= 8:
                self.xrun = 0; self.tpl.clear(); self._wpend = None; self.amp.clear(); self.pol.clear(); self.relearn_t = t
                self._qt_reset()
                self._ev(t, 'нов образец', 'формата на нормалния удар се смени (преместен колан?) - уча я наново')
        elif early and rr < 0.80 * base and 'W' not in list(self.hist)[-2:] and (len(self.rr3) < 3 or rr < 0.85 * float(np.median(self.rr3))): lab = 'S'
        else: lab = 'N'
        if lab != 'X': self.xrun = 0
        if lab == 'N' and rr:
            # ускоряване на пулса, а не надкамерни удари: последните удари бяха "ранни", но интервалите им са равни на сегашния
            k = 0
            while k < min(8, len(self.beats)) and self.beats[-1 - k][2] == 'S' and self.beats[-1 - k][1] and abs(self.beats[-1 - k][1] - rr) <= 0.12 * rr: k += 1
            if k >= 2: self._undo_s(k, t)
        if lab == 'N':
            if corr >= 0.93 or len(self.tpl) < 8: self.tpl.append(w0.copy()); self.amp.append(amp); self.pol.append((float(w0.max()), float(w0.min())))
            r3 = float(np.median(self.rr3)) if len(self.rr3) == 3 else None
            if rr and (base is None or 0.85 * base <= rr <= 1.25 * base or (r3 and 0.88 * r3 <= rr <= 1.12 * r3)): self.rrn.append(rr)
        if not odd and rr and lab != 'X': self.rr3.append(rr)
        self.last_abs = a
        rule = lab                                           # етикетът по правилата: по него се учат образецът и обичайният интервал
        F[26] = {'N': 0, 'S': 1, 'W': 2, 'X': 3}[rule]
        if MODEL is not None:
            # Обученият модел решава дали ударът е камерен (слаб). Ако правилата са го сметнали за слаб, а моделът не -
            # ударът остава "неясен" и не се брои (най-често е излишен връх от шум или изкривен нормален удар).
            # Според мястото в ритъма: веднага след слаб удар (двойка, серия) и там, където бигеминията или тригеминията
            # "очаква" слаб удар (W N ? и W N N ?), прагът е по-нисък - там слабият удар е много по-вероятен.
            try:
                pv = model_prob(F); self.last_p = pv
                hs = ''.join(list(self.hist)[-3:])
                th = MODEL.get('ctx_threshold', MODEL['threshold']) if (hs.endswith('W') or hs.endswith('WN') or hs.endswith('WNN')) else MODEL['threshold']
                # Сътресение: при силно движение в същата секунда удар се брои за слаб само ако моделът е много сигурен.
                mot = self.motion_at(t)
                if mot >= MOTION_STRONG and th < MOTION_TH:
                    if th <= pv < MOTION_TH: self.w_blocked += 1
                    th = MOTION_TH
                # Размах над 3 пъти обичайния и над 2,5 mV: това не е удар, а скок от електрода (допир, ставане). Моделът
                # вижда само широк и ранен връх и го взимаше за слаб удар - оттам идваше лъжлива "уязвима зона".
                if amed and amp > 3 * amed and amp > ARTEFACT_UV: pv = 0.0
                if pv >= th:
                    lab = 'W'
                    if mot >= MOTION_ANY: self.w_motion += 1
                elif rule == 'W': lab = 'X'
            except Exception:
                lab = rule
        # Пазач срещу засядане: ако много удари подред са "неясни", а идват през равни интервали, значи не ударите са
        # странни, а запомненото е грешно (образецът и обичайният интервал са научени от смущения, докато коланът се е
        # намествал). Без това всичко остава "неясно" до спиране на записа. Тогава се учи наново от нулата.
        if lab == 'X' and rr is not None and 300 < rr < 2000 and (self._xprev is None or 0.8 <= rr / self._xprev <= 1.25):
            self._xreg += 1
        elif lab == 'X' and rr is not None: self._xreg = 1
        else: self._xreg = 0
        self._xprev = rr if lab == 'X' else None
        if self._xreg >= STUCK_BEATS:
            self._xreg = 0; self._xprev = None; self.xrun = 0
            self.tpl.clear(); self._wpend = None; self.amp.clear(); self.pol.clear(); self.rrn.clear(); self.rr3.clear(); self._qt_reset()
            self.relearn_t = t
            self._ev(t, 'нов образец', 'много поредни равни удари излизаха неясни - запомненото беше от смущения; уча наново')
        # Интервал на сцепление (начало на нормалния QRS -> начало на слабия): само за слаб удар точно след нормален.
        if lab == 'W' and rr and self.beats and self.beats[-1][2] == 'N' and 250 < rr < 1200:
            try:
                ow = qrs_onset_before(hp, p); on = qrs_onset_before(hp, p - int(round(rr * HZ / 1000.0)))
                ci = rr + on - ow if (ow is not None and on is not None and abs(on - ow) < 90) else rr
                prev = self.beats[-1][1]
                base = float(np.median(self.rrn)) if len(self.rrn) >= 4 else None
                # само истински ранни удари: под 900 ms и по-къси от обичайния нормален интервал (иначе е закъснял или слят удар)
                if 300 < ci < 900 and (base is None or ci < 0.92 * base):
                    self.ci.append((float(ci), float(prev) if (prev and 400 < prev < 1800 and len(self.beats) > 1 and self.beats[-2][2] == 'N') else None, float(prev) if prev else None, t))
                    self.ci_last = float(ci); self.ci_recent.append((t, float(ci)))
            except Exception: pass
        # Образец на обичайния слаб удар и проверка на двойките по него (виж _pair_check).
        if lab == 'W':
            if self.wrun == 1 and self._wpend is not None: self._pair_check(t, w0, hp, p)
            self._wpend = (w0.copy(), corr) if self.wrun == 0 else None
        else:
            if lab == 'N' and self._wpend is not None: self.wtpl.append(self._wpend[0])
            self._wpend = None
        self._account(t, rr, lab)
        self.beats.append((t, rr, lab, corr)); self._fin(F, rule, 0)
        return (t, rr, lab, corr)

    # ---- признаци за обучения модел (не зависят от крайния етикет) ----
    NF = 41
    def _fin(self, F, lab, gate):
        F[26] = {'N': 0, 'S': 1, 'W': 2, 'X': 3}[lab]; F[27] = gate
        if self.keep_feat: self.feat.append(F)               # пазят се само при обучение/проверка (иначе паметта расте)
        self._prev_rule = lab

    def _features(self, a, p, hp, rr, w0, amp, corr, base, amed, w2):
        nan = float('nan'); F = [nan] * self.NF
        if not hasattr(self, 'cl'):
            self.cl = []; self.cl_recent = collections.deque(maxlen=40); self.rr_all = collections.deque(maxlen=8)
            self.rough = collections.deque(maxlen=60); self.nbeat = 0; self.det_t = collections.deque(maxlen=40); self._prev_rule = 'N'
            self._rr_hist = collections.deque(maxlen=3)
        self.nbeat += 1
        def _wd(tp):
            z = np.abs(tp - np.median(tp)); return float((z > 0.3 * z.max()).sum()) / HZ * 1000.0
        ws = []
        for sh in (-2, -1, 0, 1, 2):
            w = hp[p - self.PRE + sh:p + self.POST + sh]; w = w - w.mean(); ws.append(w / (np.linalg.norm(w) or 1.0))
        best = -1; bc = -1.0
        for i, c in enumerate(self.cl):
            tp = c['tpl'] - c['tpl'].mean(); tp = tp / (np.linalg.norm(tp) or 1.0)
            cc = max(float(np.dot(w, tp)) for w in ws)
            if cc > bc: bc = cc; best = i
        ref_all = float(np.median(self.rr_all)) if len(self.rr_all) >= 6 else None
        pre = bool(rr and ref_all and rr < 0.88 * ref_all)
        rgh = float(np.median(np.abs(np.diff(w2)))) if len(w2) > 20 else 0.0
        rmed = float(np.median(self.rough)) if len(self.rough) >= 20 else None
        noisy = bool((rmed and rgh > 3.0 * rmed) or (amed and (amp > 3.5 * amed or amp < 0.25 * amed)))
        self.rough.append(rgh)
        if best >= 0 and bc >= 0.88:
            c = self.cl[best]
            if bc >= 0.93 and not noisy: c['tpl'] = 0.85 * c['tpl'] + 0.15 * w0
        elif noisy and self.cl: c = None
        else:
            c = dict(tpl=w0.astype(float).copy(), n=0, pre=0, iso=0, id=self.nbeat)
            if len(self.cl) >= 6:
                dom0 = collections.Counter(self.cl_recent).most_common(1)
                old = [x for x in self.cl if not dom0 or x['id'] != dom0[0][0]]
                victim = min(old, key=lambda x: x.get('last', 0)); self.cl = [x for x in self.cl if x is not victim]
            self.cl.append(c)
        dom = None
        if c is not None:
            c['n'] += 1; c['pre'] += int(pre); c['last'] = self.nbeat
            c['iso'] += int(bool(self.cl_recent) and self.cl_recent[-1] != c['id']); self.cl_recent.append(c['id'])
        dm = collections.Counter(self.cl_recent).most_common(1)
        domc = next((x for x in self.cl if dm and x['id'] == dm[0][0]), None)
        F[0] = corr; F[1] = (rr / base) if (rr and base) else nan; F[2] = (rr / ref_all) if (rr and ref_all) else nan
        F[3] = (amp / amed) if amed else nan; F[4] = bc
        if c is not None:
            F[5] = math.log1p(c['n']); F[6] = c['pre'] / c['n']; F[7] = c['iso'] / c['n']
            F[8] = float(bool(domc is c and dm[0][1] >= 3))
            big = [_wd(x['tpl']) for x in self.cl if x is not c and x['n'] >= 20]
            F[9] = (_wd(c['tpl']) - min(big)) if big else nan
            F[28] = c['n'] / float(self.nbeat)
        wd0 = _wd(w0); F[10] = wd0; F[11] = (wd0 - _wd(domc['tpl'])) if domc is not None else nan
        F[12] = swings_per_sec(w2); F[13] = (rgh / rmed) if rmed else nan
        F[14] = (float(w2.max() - w2.min()) / amed) if (amed and len(w2)) else nan
        F[15] = float((np.abs(w2) > 0.6 * amed).mean()) if (amed and len(w2)) else nan
        self.det_t.append(a)
        k3 = sum(1 for q in self.det_t if a - q <= 3 * HZ)
        F[16] = (k3 / (3000.0 / base)) if base else nan
        F[17] = float(self._prev_rule == 'W'); F[18] = float(self._prev_rule == 'X')
        i_max = int(np.argmax(w0)); i_min = int(np.argmin(w0)); F[19] = (i_min - i_max) / HZ * 1000.0
        F[20] = rr if rr else nan; F[21] = base if base else nan
        pr = self._rr_hist[-1] if self._rr_hist else None
        F[22] = (pr / base) if (pr and base) else nan
        q0 = p + int(0.10 * HZ); q1 = min(len(hp), p + int(0.35 * HZ))
        tw = float(np.mean(hp[q0:q1])) if q1 - q0 > 5 else nan
        F[23] = (tw / amed) if amed else nan
        if domc is not None and amed:
            tpd = domc['tpl']; o = self.PRE; z0 = o + int(0.10 * HZ); z1 = min(len(tpd), o + int(0.35 * HZ))
            F[24] = F[23] - (float(np.mean(tpd[z0:z1])) / amed if z1 - z0 > 3 else 0.0)
        F[25] = float(w0.max() + w0.min()) / (amp or 1.0)            # кое надделява: връх нагоре или надолу
        F[29] = float(len(self.cl))
        # --- още признаци (версия 4): рязкост на идването, неравност на ритъма, P вълна, близост до предишен "ранен" удар
        F[30] = (rr / pr) if (rr and pr) else nan
        ra = list(self.rr_all)
        F[31] = (float(np.std(ra)) / float(np.mean(ra))) if len(ra) >= 6 else nan
        r3 = float(np.median(self.rr3)) if len(self.rr3) == 3 else None
        F[32] = (rr / r3) if (rr and r3) else nan
        a0 = p - int(0.30 * HZ); a1 = p - int(0.08 * HZ)
        if a0 >= 0 and domc is not None and amed:
            ps = hp[a0:a1].astype(float); ps = ps - ps.mean()
            pt = domc.get('ptpl')
            if pt is not None:
                d0 = pt - pt.mean(); nn = (np.linalg.norm(ps) * np.linalg.norm(d0)) or 1.0
                F[33] = float(np.dot(ps, d0) / nn); F[34] = float(np.abs(ps).mean() / (np.abs(d0).mean() or 1.0))
            if c is domc and not noisy and bc >= 0.93:
                domc['ptpl'] = ps.copy() if pt is None else 0.85 * pt + 0.15 * ps
        # редуване (бигеминия): прилича ли ударът на този отпреди два удара, а не на предишния; редуват ли се интервалите
        if not hasattr(self, '_wh'): self._wh = collections.deque(maxlen=3); self._rh = collections.deque(maxlen=3)
        wn = w0 - w0.mean(); wn = wn / (np.linalg.norm(wn) or 1.0); wh = list(self._wh); rh = list(self._rh)
        if len(wh) >= 2: F[36] = float(np.dot(wn, wh[-2]))
        if len(wh) >= 1: F[37] = float(np.dot(wn, wh[-1]))
        if len(wh) >= 3: F[38] = float(np.dot(wh[-1], wh[-3]))
        if rr and len(rh) >= 2 and rh[-2]: F[39] = rr / rh[-2]
        if len(rh) >= 3 and rh[-1] and rh[-3]: F[40] = rh[-1] / rh[-3]
        self._wh.append(wn); self._rh.append(rr)
        if not hasattr(self, '_since_e'): self._since_e = 20
        ect = bool(c is not None and c['n'] >= 3 and c['pre'] / c['n'] >= 0.6)
        F[35] = float(self._since_e); self._since_e = 0 if (ect or pre) else min(20, self._since_e + 1)
        if rr: self._rr_hist.append(rr)
        if rr and not noisy: self.rr_all.append(rr)
        return F

    def _undo_s(self, k, t):
        """Последните k удара са били отбелязани като надкамерни, а са ускорен нормален ритъм: поправя броячите."""
        for i in range(k):
            b = self.beats[-1 - i]; self.beats[-1 - i] = (b[0], b[1], 'N', b[3]); self.rrn.append(b[1])
            if i < len(self.hist): self.hist[-1 - i] = 'N'
            for w in (self.w5, self.w60):
                if i < len(w.q) and w.q[-1 - i][1] == 'S': w.q[-1 - i] = (w.q[-1 - i][0], 'N'); w.c['S'] -= 1; w.c['N'] += 1
        self.total['S'] -= k; self.total['N'] += k; self.srun = 0
        key = 'надкамерна двойка' if k == 2 else 'надкамерна поредица'
        if self.events[key] > 0: self.events[key] -= 1
        self.on_event(t, 'поправка', 'последните %d "надкамерни" са ускоряване на пулса, не извънредни удари' % k)

    def _wcheck(self, t):
        """Двойка или поредица, след която веднага идват неясни удари, е началото на смущение (първите му върхове приличат
        на широки удари), не истински слаби удари. Гледат се трите удара след края ѝ; при поне два неясни се отменя."""
        wt = getattr(self, '_wwatch', None)
        if wt is None or len(self.beats) - wt['end'] < 3: return
        self._wwatch = None; e = wt['end']; k = wt['k']; nxt = [b[2] for b in self.beats[e:e + 3]]
        if nxt.count('X') < 2 or 'W' in nxt or e - k < 0: return
        if any(self.beats[i][2] != 'W' for i in range(e - k, e)): return
        ts = set()
        for i in range(e - k, e):
            b = self.beats[i]; self.beats[i] = (b[0], b[1], 'X', b[3]); ts.add(b[0])
            hi = i - len(self.beats)                         # същият удар в късата история, ако още е там
            if -hi <= len(self.hist) and self.hist[hi] == 'W': self.hist[hi] = 'X'
        for w in (self.w5, self.w60):
            for n, q in enumerate(w.q):
                if q[0] in ts and q[1] == 'W': w.q[n] = (q[0], 'X'); w.c['W'] -= 1; w.c['X'] += 1
        self.total['W'] -= k; self.total['X'] += k
        for key in (() if k == 1 else (wt['kind'],) if k == 2 else (wt['kind'], 'камерна поредица')):
            if self.events[key] > 0: self.events[key] -= 1
        wq = wt.get('wq')
        if wq:                                               # и запасът спрямо QT, и "уязвима зона" за този удар се отменят
            self.cpl_n -= 1; self.cpl_sum -= wq[0]; self.cpl_min = wq[1]
            if wq[2]:
                self.ront = max(0, self.ront - 1); self.ront_t = wq[3]
                if self.events['уязвима зона'] > 0: self.events['уязвима зона'] -= 1
        if k >= 2 or (wq and wq[2]):                         # единичен удар се поправя мълком; тревогите се отменят с съобщение
            self.on_event(t, 'поправка', 'отменям "%s": това беше начало на смущение (след него сигналът не се чете)' % ('уязвима зона' if k == 1 else wt['kind']))

    def _pair_check(self, t, w0, hp, p):
        """Формата на двата удара от двойката спрямо образеца на обичайния слаб удар на човека (учи се от единичните
        слаби между два нормални; под 8 такива бележка няма). Двойката винаги се брои - само се отбелязва дали е
        с еднаква форма, или първият удар е с друга форма.
        Пробвано и отхвърлено (01.01.2027): да се отменя двойката, когато първият удар прилича повече на нормалния,
        а вторият е обичайният слаб ("ранен надкамерен + камерен"). В MIT-BIH и INCART от 33 такива двойки лекарите
        са отбелязали първия удар като камерен в 20, слят в 6, нормален в 7 и нито веднъж като надкамерен - тоест
        отмяната щеше да крие истински двойки с различна форма (запис 233). Образецът не се трие при прекъсване."""
        self._pair_note = ''
        if len(self.wtpl) < PAIR_MIN_TPL or not self.beats or self.beats[-1][2] != 'W': return
        wt = np.median(np.array(self.wtpl), axis=0); wt = wt - wt.mean(); wn = np.linalg.norm(wt) or 1.0
        f = self._wpend[0] - self._wpend[0].mean(); c1w = float(np.dot(f, wt) / ((np.linalg.norm(f) or 1.0) * wn))
        c2w = -1.0
        for sh in (-2, -1, 0, 1, 2):
            w = hp[p - self.PRE + sh:p + self.POST + sh]; w = w - w.mean()
            c2w = max(c2w, float(np.dot(w, wt) / ((np.linalg.norm(w) or 1.0) * wn)))
        if c1w >= PAIR_SAME and c2w >= PAIR_SAME:
            self.pair_same += 1; self._pair_note = '; и двата с формата на обичайния слаб удар (%.2f и %.2f)' % (c1w, c2w)
        elif c1w < PAIR_FIRST_MAX and c2w >= PAIR_SECOND_MIN:
            self.pair_diff += 1
            self._pair_note = '; ПЪРВИЯТ Е С ДРУГА ФОРМА (прилика с обичайния слаб %.2f, с нормалния %.2f), вторият е обичайният слаб (%.2f) - друго огнище, слят или надкамерен удар; по едно отвеждане не се различава' % (c1w, self._wpend[1], c2w)
        else:
            self._pair_note = '; форма спрямо обичайния слаб: %.2f и %.2f' % (c1w, c2w)

    def _ev(self, t, kind, detail=''):
        if kind in MOTION_EVENTS and self.motion_at(t) >= MOTION_ANY:   # за да се знае, че тревогата е при движение
            detail = (detail + '; ' if detail else '') + 'ПО ВРЕМЕ НА ДВИЖЕНИЕ - по-несигурно'; self.events_motion[kind] += 1
        self.events[kind] += 1; self.on_event(t, kind, detail)

    # ---- движение по акселерометъра на колана (подава се отвън: на живо от polar_h10_read, при повторение от файла acc) ----
    def set_motion(self, t, sd):
        """t - час в същата мярка като подавания на feed; sd - разсейване на ускорението за секундата, в mg."""
        self._mot_t.append(float(t)); self._mot_v.append(float(sd))
        if len(self._mot_t) > 20000: del self._mot_t[:10000]; del self._mot_v[:10000]

    def motion_at(self, t):
        """Най-силното движение в интервала t +- 1,5 сек (mg); 0, ако няма данни от акселерометъра."""
        if not self._mot_t: return 0.0
        import bisect
        i = bisect.bisect_left(self._mot_t, t - 1.5); j = bisect.bisect_right(self._mot_t, t + 1.5)
        return max(self._mot_v[i:j]) if j > i else 0.0

    def motion_median(self, t0, t1):
        """Обичайното движение в интервала (медиана на секундните стойности, mg); None, ако няма данни от акселерометъра."""
        if not self._mot_t: return None
        import bisect
        i = bisect.bisect_left(self._mot_t, t0); j = bisect.bisect_right(self._mot_t, t1)
        return float(np.median(self._mot_v[i:j])) if j - i >= 3 else None

    def use_motion_file(self, ecg_path, start, t0=0.0):
        """При повторение на запис: чете файла PolarH10_acc_* до файла с ЕКГ. start - начало на записа (datetime),
        t0 - часът, който feed получава за началото. Без такъв файл нищо не се променя."""
        import os
        p = ecg_path.replace('PolarH10_ecg_', 'PolarH10_acc_')
        if p == ecg_path or not os.path.exists(p): return 0
        n = 0
        with open(p, encoding='utf-8') as f:
            next(f, None)
            for line in f:
                q = line.rstrip('\n').split(',')
                try:
                    tt = dt.datetime.strptime(q[0], '%Y-%m-%d %H:%M:%S.%f'); self.set_motion(t0 + (tt - start).total_seconds(), float(q[4])); n += 1
                except Exception: continue
        return n

    def _account(self, t, rr, lab):
        self.last_t = t
        self.total[lab] += 1; self.w5.add(t, lab); self.w60.add(t, lab)
        if rr and rr < 6000: self.rec_ms += rr; self.rr5.append(rr)
        h = self.hist; prev = h[-1] if h else 'N'
        # двойки и поредици
        self._wq = None if lab == 'W' and self.wrun == 0 else getattr(self, '_wq', None)      # запасът спрямо QT за първия удар от поредицата (за отмяна)
        if lab == 'W' and prev == 'N' and self.iv and rr and 200 < rr < 2000:    # колко след края на QT идва слабият удар
            m = rr - self.iv['qt']; self._wq = (m, self.cpl_min, m < 0, self.ront_t); self.cpl_n += 1; self.cpl_sum += m
            if self.cpl_min is None or m < self.cpl_min: self.cpl_min = m
            if m < 0:
                self.ront += 1; self.ront_t = t
                self._ev(t, 'уязвима зона', 'слаб удар на %d ms, преди края на QT (%d ms), R-on-T - да се провери по кривата' % (round(rr), self.iv['qt']))
        if lab == 'W':
            self.wrun += 1
            if self.wrun == 1: self.run_rr = []; self.run_t0 = t; self._sust = False
            elif rr: self.run_rr.append(rr)
            if self.wrun == 2: self._ev(t, 'двойка', 'два слаби удара поред (couplet)' + getattr(self, '_pair_note', '')); self._pair_note = ''
            elif self.wrun == 3: self.events['двойка'] -= 1; self._ev(t, 'камерна поредица', '3 или повече слаби удара поред (run)')
            if self.wrun >= 3 and not self._sust and t - self.run_t0 >= 30 and self.run_rr and 60000.0 / (sum(self.run_rr) / len(self.run_rr)) > 100:
                self._sust = True; self._ev(t, 'продължителна камерна тахикардия', 'над 30 сек - ПОТЪРСИ ЛЕКАР / 112')
        else:
            if self.wrun >= 3:
                rate = 60000.0 / (sum(self.run_rr) / len(self.run_rr)) if self.run_rr else 0
                kind = 'камерна тахикардия' if rate > 100 else 'ускорен камерен ритъм'
                self._ev(t, kind, '%d слаби удара поред, %d/мин, %.0f сек (%s)' % (self.wrun, round(rate), t - self.run_t0, 'NSVT' if rate > 100 else 'AIVR'))
            if self.wrun >= 1:
                self._wwatch = dict(k=self.wrun, kind='слаб удар' if self.wrun == 1 else 'двойка' if self.wrun == 2 else ('камерна тахикардия' if rate > 100 else 'ускорен камерен ритъм'), end=len(self.beats), wq=getattr(self, '_wq', None))
            self.wrun = 0
        # надкамерни двойки и поредици
        if lab == 'S':
            self.srun += 1
            if self.srun == 2: self._ev(t, 'надкамерна двойка', 'два ранни удара с обичайна форма поред (само ориентир)')
            elif self.srun == 3: self.events['надкамерна двойка'] -= 1; self._ev(t, 'надкамерна поредица', '3 или повече ранни удара с обичайна форма (надкамерна тахикардия)')
        else: self.srun = 0
        h.append(lab)
        s = ''.join(h)
        # бигеминия: W N W N W ; тригеминия: W N N W N N W
        if lab == 'W' and s.endswith('WNWNW'):
            if self.state != 'бигеминия': self.state = 'бигеминия'; self._ev(t, 'бигеминия', 'слаб удар през един (PVC bigeminy)'); self.big_beats += 5; self.big_ms += sum(self.rr5)
            else: self.big_beats += 2; self.big_ms += sum(list(self.rr5)[-2:])
        elif lab == 'W' and s.endswith('WNNWNNW'):
            if self.state != 'тригеминия': self.state = 'тригеминия'; self._ev(t, 'тригеминия', 'слаб удар на всеки трети (PVC trigeminy)')
        elif self.state == 'бигеминия' and not (s.endswith('WN') or s.endswith('W')): self.state = ''
        elif self.state == 'тригеминия' and s.endswith('NNN'): self.state = ''
        # пауза
        # веднага след връщане на сигнала или след нов образец коланът още се намества: паузите тогава са от пропуснати върхове
        quiet = any(q is not None and 0 <= t - q < QUIET_SEC for q in (self.quiet_t, self.relearn_t))
        if 'X' in list(h)[-4:]: quiet = True                # неясни удари точно преди това: смущение, не истинска пауза
        # смущение до 8 сек преди началото на "паузата": прагът за откриване още е вдигнат от него и дребните удари след
        # това се пропускат - излиза лъжлива пауза (31.12, 22:07: "4,0 сек без удар", а на кривата ударите са си там)
        if lab == 'X': self._lastx_t = t
        lx = getattr(self, '_lastx_t', None)
        if rr and lx is not None and (t - rr / 1000.0) - lx < 8.0: quiet = True
        if rr and rr > 2000 and lab != 'X' and prev != 'X' and not quiet: self._ev(t, 'пауза', '%.1f сек без удар' % (rr / 1000.0))
        b = float(np.median(self.rrn)) if len(self.rrn) >= 4 else None
        if rr and b and lab == 'N' and prev == 'N' and 1.7 * b < rr < 2.3 * b and rr <= 2000 and not quiet:
            self._ev(t, 'изпуснат удар', 'пауза колкото два интервала (%.1f сек) между нормални удари' % (rr / 1000.0))
        if rr and lab != 'X' and rr < 6000:
            self.hr10.append(rr)
            if len(self.hr10) == 10:
                h = 60000.0 / (sum(self.hr10) / 10.0)
                if h > 100: self.tachy_ms += rr; self._tachy_s += rr / 1000.0
                elif h < 95: self._tachy_s = 0.0; self._tachy_on = False
                if h < 50: self.brady_ms += rr; self._brady_s += rr / 1000.0
                elif h > 55: self._brady_s = 0.0; self._brady_on = False
                if self._tachy_s >= 30 and not self._tachy_on:
                    # Бърз пулс при движение е очакван (натоварване). Същият пулс в покой не е - отделно събитие, за лекаря.
                    self._tachy_on = True; mv = self.motion_median(t - 30.0, t)
                    if mv is None: self._ev(t, 'тахикардия', 'пулс над 100/мин за 30 сек (сега %d/мин)' % round(h))
                    elif mv < REST_MG: self._ev(t, 'тахикардия в покой', 'пулс над 100/мин за 30 сек БЕЗ движение (сега %d/мин, движение %d mg) - да се провери по лентата' % (round(h), round(mv)))
                    else: self._ev(t, 'тахикардия', 'пулс над 100/мин за 30 сек при движение (сега %d/мин, движение %d mg) - очаквано при натоварване' % (round(h), round(mv)))
                if self._brady_s >= 60 and not self._brady_on: self._brady_on = True; self._ev(t, 'брадикардия', 'пулс под 50/мин за 1 мин (сега %d/мин)' % round(h))
        # Внезапно ускорение: пулсът скача за един удар и остава бърз. Синусовият пулс при натоварване се качва постепенно;
        # пристъпните тахикардии започват изведнъж. Гледат се само ясни удари; при движение не се вдига тревога.
        if rr and lab != 'X' and rr < 3000:
            q = self._jq; q.append(rr); self._jx = 0
            if len(q) == 16 and t - self._jump_t > 120.0:
                before = sorted(list(q)[:9])[4]; last = list(q)[10:]; first = list(q)[9]
                if before > 0 and max(last) < 0.75 * before and sum(last) / 6.0 < 545 and first < 0.80 * before:
                    mv = self.motion_median(t - 6.0, t); self._jump_t = t
                    if mv is None or mv < REST_MG:
                        self._ev(t, 'внезапна тахикардия', 'пулсът скочи от %d на %d/мин за един-два удара%s - да се провери по лентата' % (round(60000.0 / before), round(60000.0 * 6 / sum(last)), ' БЕЗ движение' if mv is not None else ''))
        elif lab == 'X':                                     # един неясен удар не прекъсва следенето; три поредни - да
            self._jx = getattr(self, '_jx', 0) + 1
            if self._jx >= 3: self._jq.clear()
        if rr and self._irr_on: self.irr_ms += rr
        if rr: self._af_check(t, rr)
        # бърз / бавен ритъм (по истинския брой удари)
        if rr and lab != 'X':
            self.rrall.append((rr, lab))
            self._fast = self._fast + 1 if rr < 500 else 0
            self._slow = self._slow + 1 if rr > 1500 else 0
            if self._fast == 20: self._ev(t, 'бърз ритъм', 'над 120/мин за 20 удара подред')
            if self._slow == 8: self._ev(t, 'бавен ритъм', 'под 40/мин за 8 удара подред')
            # неравен ритъм: 40 нормални удара подред, без извънредни, с много неравни интервали
            last = list(self.rrall)[-40:]
            if len(last) == 40 and all(l == 'N' for _, l in last):
                r = np.array([x for x, _ in last]); d = np.abs(np.diff(r))
                irr = (np.sqrt(np.mean(d * d)) / r.mean() > 0.12) and (np.mean(d > 50) > 0.6)
                if irr and not self._irr_on: self._ev(t, 'неравен ритъм', 'интервалите са много неравни без извънредни удари; да се види от лекар (проверка за предсърдно мъждене)')
                self._irr_on = bool(irr)

    def strap_status(self):
        """Положение и контакт на колана, по самия сигнал. Връща (текст, ниво): 0 добре, 1 за внимание, 2 лошо."""
        if self.bad_signal:
            return ('НЯМА КОНТАКТ - навлажни и затегни колана', 2)
        if len(self.amp) < 8:
            return ('проверявам ... (трябват няколко удара)', 0)
        a = float(np.median(self.amp)) / 1000.0
        up = float(np.median([p[0] for p in self.pol])) if self.pol else 0.0
        dn = -float(np.median([p[1] for p in self.pol])) if self.pol else 0.0
        if a < 0.35:
            return ('слаб сигнал (%s mV) - навлажни електродите' % _f(a, 1), 1)
        # Дали коланът е обърнат не може да се познае само по посоката на кривата (при някои хора и пози главното
        # острие сочи надолу и при правилно сложен колан) - затова се следи само СМЯНАТА на формата по време на записа.
        if self.relearn_t and self.last_t and self.last_t - self.relearn_t < 180 and getattr(self, 'inverted', None) is None:
            return ('формата се смени - провери дали не е разместен', 1)
        if self.noise_run:
            return ('смущения в момента - намести колана', 1)
        inv = getattr(self, 'inverted', None)
        if inv: return ('сложен е наопаки (обърнат сигнал) - обърни го', 1)
        if inv is None: return ('добър контакт (%s mV); проверявам посоката ...' % _f(a, 1), 0)
        return ('правилно сложен, добър контакт (%s mV)' % _f(a, 1), 0)

    # --- за екрана и доклада ---
    def valid(self): return self.total['N'] + self.total['W'] + self.total['S']

    def coupling(self):
        """Интервал на сцепление за записа: брой, медиана, 5-95%, и променливост по приетия начин - разсейване на
        сцеплението, разделено на корен от предходния синусов интервал (в секунди), средно по групи от 20 поредни
        удара (van Huls van Taxis 2018; за ориентир там: около 35 при постоянно и около 74 при променливо сцепление).
        Само слаби удари точно след нормален; вътре в бигеминия предходният удар също е нормален и влизат."""
        v = [q[0] for q in self.ci]
        if len(v) < 5: return None
        a = np.array(v); out = dict(n=len(v), median=int(round(float(np.median(a)))), p5=int(round(float(np.percentile(a, 5)))),
                                    p95=int(round(float(np.percentile(a, 95)))), last=int(round(self.ci_last)) if self.ci_last else None, sd_corr=None, delta=None)
        ok = [(q[0], q[1]) for q in self.ci if q[1] and q[0] < 0.92 * q[1]]
        k = [c / math.sqrt(r / 1000.0) for c, r in ok]; raw = [c for c, r in ok]
        if len(k) >= 20:
            g = [float(np.std(k[i:i + 20])) for i in range(0, len(k) - 19, 20)]; dl = [max(raw[i:i + 20]) - min(raw[i:i + 20]) for i in range(0, len(raw) - 19, 20)]
            out['sd_corr'] = round(float(np.mean(g)), 1); out['delta'] = int(round(float(np.median(dl))))
        return out
    def pct_total(self, lab='W'):
        v = self.valid(); return (100.0 * self.total[lab] / v) if v else 0.0
    def pct_bigeminy(self):
        """Дял на записаното време, прекарано в бигеминия."""
        return (100.0 * min(self.big_ms, self.rec_ms) / self.rec_ms) if self.rec_ms else 0.0

    def status(self):
        v = self.valid()
        if v < 8: return 'ЕКГ: събирам образец на удара...'
        # товар = слаби (камерни извънредни) удари / всички удари x 100 - както го дава холтерът
        pc = lambda v: '-' if v is None else '%.1f%%' % v
        s = 'ТОВАР %.1f%%  (5 мин %s, 1 ч %s)  | в бигеминия %.1f%% от времето' % (self.pct_total(), pc(self.w5.pct()), pc(self.w60.pct()), self.pct_bigeminy())
        s += ('  | QTc %d ms (QT %d)' % (self.iv['qtc_fridericia'], self.iv['qt'])) if self.iv else '  | QTc ...'
        e = self.events
        extra = []
        if e['двойка']: extra.append('двойки %d' % e['двойка'] + (' (еднаква форма %d, първият с друга форма %d)' % (self.pair_same, self.pair_diff) if self.pair_same or self.pair_diff else ''))
        if e['камерна поредица']: extra.append('поредици %d' % e['камерна поредица'])
        if self.total['S']: extra.append('ранни с обичайна форма %d' % self.total['S'])
        for k in ('камерна тахикардия', 'ускорен камерен ритъм', 'надкамерна двойка', 'надкамерна поредица', 'тахикардия', 'брадикардия', 'изпуснат удар', 'пауза', 'бърз ритъм', 'бавен ритъм', 'неравен ритъм', 'тригеминия', 'предсърдно мъждене', 'камерно мъждене'):
            if e[k]: extra.append('%s %d' % (k, e[k]))
        if extra: s += '  | ' + ', '.join(extra)
        if self.bad_signal: s += '  | ЛОШ СИГНАЛ - провери колана'
        elif self.state: s += '  | СЕГА: ' + self.state.upper()
        elif self.wrun >= 3: s += '  | СЕГА: ПОРЕДИЦА'
        return s

    def summary(self):
        """Справка в реда на холтера."""
        v = self.valid()
        if not v: return ['По ЕКГ: няма разпознати удари.']
        ts = [dt.datetime.fromtimestamp(b[0]) if b[0] > 1e8 else b[0] for b in self.beats]
        dur = self.rec_ms / 1000.0                          # само записаното време, без прекъсванията
        rows, _ = holter_table(ts, [b[1] for b in self.beats], [b[2] for b in self.beats], dur, (self.ront, self.cpl_n) if self.cpl_n else None)
        L = ['СПРАВКА ПО ЕКГ (показателите на холтера):'] + ['  %-36s %s' % (a + ':', b) for a, b in rows]
        L.append('  %-36s %s%%' % ('Допълнително - време в бигеминия:', _f(self.pct_bigeminy(), 1)))
        if self.noise_ms > 5000: L.append('  %-36s %d мин (не се брои)' % ('Време с лош сигнал (не е ЕКГ):', round(self.noise_ms / 60000.0)))
        if self.iv:
            L.append('  %-36s QT %d ms, QTc %d ms по Fridericia / %d ms по Bazett (при интервал %d ms)' % ('QT на нормалния удар (последно):', self.iv['qt'], self.iv['qtc_fridericia'], self.iv['qtc_bazett'], self.iv['rr']))
            if self.iv_max: L.append('  %-36s %d ms' % ('Най-висок QTc за записа:', self.iv_max['qtc_fridericia']))
            if self.cpl_n: L.append('  %-36s средно %+d ms, най-малко %+d ms; в уязвимата зона (преди края на QT): %d от %d' % ('Слаб удар спрямо края на QT:', round(self.cpl_sum / self.cpl_n), round(self.cpl_min), self.ront, self.cpl_n))
            L.append('  %-36s %s / %d ms' % ('PR / ширина на QRS:', ('%d ms' % self.iv['pr']) if self.iv['pr'] else '-', self.iv['qrs']))
            L.append('  (QT, PR и QRS са ориентир от едно отвеждане, грешка около 20-30 ms.)')
        c = self.coupling()
        if c:
            L.append('  %-36s %d ms (5-95%%: %d-%d), по %d удара%s' % ('Интервал на сцепление (начало-начало):', c['median'], c['p5'], c['p95'], c['n'],
                     ('; променливост %s (около 35 = постоянно, около 74 = променливо), размах по 20 удара %d ms' % (_f(c['sd_corr'], 1), c['delta'])) if c['sd_corr'] is not None else ''))
        L.append('  ' + ABBR)
        return L

    def summary_old(self):
        v = self.valid(); e = self.events; L = []
        if not v: return ['По ЕКГ: няма разпознати удари.']
        L.append('ТОВАР (слаби удари от всички удари, както при холтера): %.2f%%  (%d от %d; неясни %d).' % (self.pct_total(), self.total['W'], v, self.total['X']))
        L.append('В бигеминия: %.2f%% от времето (%d епизода). Двойки: %d; поредици от 3 и повече: %d; тригеминия: %d епизода.'
                 % (self.pct_bigeminy(), e['бигеминия'], e['двойка'], e['камерна поредица'], e['тригеминия']))
        L.append('Ранни с обичайна форма (вероятно предсърдни): %d. Паузи над 2 сек: %d. Бърз ритъм: %d. Бавен ритъм: %d. Неравен ритъм: %d.'
                 % (self.total['S'], e['пауза'], e['бърз ритъм'], e['бавен ритъм'], e['неравен ритъм']))
        return L


# ---------------------------------------------------------------------------------------------
# Справка със същите показатели и в същия ред като обичайната справка на холтер:
# общо удари; камерни екстрасистоли (брой, %, средно на час); единични; двойки; епизоди на
# бигеминия; епизоди на тригеминия; серии (3 и повече); вмъкнати; R върху T; надкамерни
# екстрасистоли; среден / най-нисък / най-висок пулс; паузи над 2 сек.
# Както при холтера, единични са само тези извън двойки, серии, бигеминия и тригеминия.
# ---------------------------------------------------------------------------------------------
def _f(x, nd=1):
    return ('%.*f' % (nd, x)).replace('.', ',')


ABBR = ('Съкращения: PVC/VES = камерна екстрасистола ("слаб удар"); burden = товар, PVC от всички удари; couplet = двойка; '
        'NSVT = камерна тахикардия под 30 сек; SVES/PAC = надкамерна екстрасистола; R-on-T = PVC преди края на QT.')


def holter_table(times, rrs, labs, duration_s, ront_qt=None):
    """times: час на удара (сек или datetime), rrs: интервал до предишния (ms или None), labs: N/W/S/X.
    ront_qt: (брой, от колко) слаби удари, дошли преди края на QT, броени на живо от LiveECG - едно и също правило
    за R върху T навсякъде; без него (QT не е измерен) се ползва старото правило "под 350 ms".
    Надписите носят и приетите съкращения (PVC/VES, couplet, NSVT, SVES/PAC ...), за да се четат от лекар.
    Връща (редове [(показател, стойност)], числа {…})."""
    n = len(labs); rr = [float(r) if r else float('nan') for r in rrs]
    ok = lambda r: r == r
    valid = sum(1 for l in labs if l != 'X'); ve = sum(1 for l in labs if l == 'W'); sve = sum(1 for l in labs if l == 'S')
    hours = duration_s / 3600.0 if duration_s else 0
    def base(i):
        v = sorted(rr[k] for k in range(max(0, i - 10), min(n, i + 11)) if labs[k] == 'N' and ok(rr[k]) and rr[k] > 300)
        return v[len(v) // 2] if v else float('nan')
    def clock(i):
        t = times[i]
        return t.strftime('%H:%M:%S') if hasattr(t, 'strftime') else ''
    singles = pairs = runs = big = tri = interp = ront = 0; longest = 0; fastest = 0.0; fast_at = ''
    used = [False] * n; i = 0
    while i < n:
        if labs[i] != 'W': i += 1; continue
        if ok(rr[i]) and rr[i] < 350: ront += 1                       # ранен удар под 350 ms след предишния
        j = i
        while j + 1 < n and labs[j + 1] == 'W': j += 1
        if j > i:                                                      # двойка или серия
            ln = j - i + 1
            if ln == 2: pairs += 1
            else: runs += 1
            longest = max(longest, ln) if ln >= 3 else longest
            inner = [rr[k] for k in range(i + 1, j + 1) if ok(rr[k])]
            if ln >= 3 and inner:
                rate = 60000.0 / (sum(inner) / len(inner))
                if rate > fastest: fastest = rate; fast_at = clock(i)
            i = j + 1; continue
        k = i; c = 1                                                   # бигеминия: W N W N W ...
        while k + 2 < n and labs[k + 1] == 'N' and labs[k + 2] == 'W' and not (k + 3 < n and labs[k + 3] == 'W'):
            k += 2; c += 1
        if c >= 3: big += 1; i = k + 1; continue
        k = i; c = 1                                                   # тригеминия: W N N W N N W ...
        while k + 3 < n and labs[k + 1] == 'N' and labs[k + 2] == 'N' and labs[k + 3] == 'W' and not (k + 4 < n and labs[k + 4] == 'W'):
            k += 3; c += 1
        if c >= 3: tri += 1; i = k + 1; continue
        singles += 1
        b = base(i)                                                    # вмъкнат: нормалният ритъм не се измества
        if i + 1 < n and labs[i + 1] == 'N' and ok(rr[i]) and ok(rr[i + 1]) and b == b and rr[i] + rr[i + 1] <= 1.25 * b: interp += 1
        i += 1
    # пулс: среден за записа (с екстрасистолите); най-нисък и най-висок като средно на 10 поредни удара
    lo = hi = None; lo_at = hi_at = ''
    win = collections.deque(); s = 0.0
    for k in range(n):
        if labs[k] == 'X' or not ok(rr[k]) or rr[k] > 6000: win.clear(); s = 0.0; continue
        win.append(rr[k]); s += rr[k]
        if len(win) > 10: s -= win.popleft()
        if len(win) == 10:
            h = 60000.0 / (s / 10)
            if lo is None or h < lo: lo = h; lo_at = clock(k)
            if hi is None or h > hi: hi = h; hi_at = clock(k)
    good = [rr[k] for k in range(n) if labs[k] != 'X' and ok(rr[k]) and rr[k] < 6000 and (k == 0 or labs[k - 1] != 'X')]
    pauses = sum(1 for r in good if r > 2000); longest_rr = max(good) if good else float('nan')
    mean_hr = valid / (duration_s / 60.0) if duration_s else float('nan')
    at = lambda s: (' (в %s)' % s) if s else ''
    # надкамерни двойки и поредици
    sp = sr = 0; k = 0
    while k < n:
        if labs[k] != 'S': k += 1; continue
        j2 = k
        while j2 + 1 < n and labs[j2 + 1] == 'S': j2 += 1
        if j2 - k == 1: sp += 1
        elif j2 - k >= 2: sr += 1
        k = j2 + 1
    # време с пулс над 100 и под 50 (средно на 10 удара), изпуснати удари, неравен ритъм, променливост
    t_hi = t_lo = t_all = irr_ms = 0.0; dropped = 0; w10 = collections.deque(); s10 = 0.0; nn = collections.deque(maxlen=40)
    nnall = []
    for k in range(n):
        if labs[k] == 'X' or not ok(rr[k]) or rr[k] > 6000: w10.clear(); s10 = 0.0; nn.clear(); continue
        t_all += rr[k]; w10.append(rr[k]); s10 += rr[k]
        if len(w10) > 10: s10 -= w10.popleft()
        if len(w10) == 10:
            h = 60000.0 / (s10 / 10)
            if h > 100: t_hi += rr[k]
            if h < 50: t_lo += rr[k]
        if labs[k] == 'N' and k > 0 and labs[k - 1] == 'N':
            nnall.append(rr[k]); b = base(k)
            if b == b and 1.7 * b < rr[k] < 2.3 * b and rr[k] <= 2000: dropped += 1
        if labs[k] == 'N': nn.append(rr[k])
        else: nn.clear()
        if len(nn) == 40:
            r = np.array(nn); dd = np.abs(np.diff(r))
            if np.sqrt(np.mean(dd * dd)) / r.mean() > 0.12 and np.mean(dd > 50) > 0.6: irr_ms += rr[k]
    pc = lambda v: _f(100.0 * v / t_all, 1) if t_all else '0'
    sdnn = float(np.std(nnall)) if len(nnall) > 20 else None
    dn = np.diff(np.array(nnall)) if len(nnall) > 20 else None
    rmssd = float(np.sqrt(np.mean(dn * dn))) if dn is not None else None
    rows = [
        ('Продължителност на записа', '%s мин' % _f(duration_s / 60.0, 1) if duration_s < 5400 else '%s ч' % _f(hours, 1)),
        ('Общо удари (QRS)', '%d' % valid),
        ('Камерни екстрасистоли PVC/VES (товар)', '%d (%s%%)%s' % (ve, _f(100.0 * ve / valid, 1) if valid else '0', (', средно %d на час' % round(ve / hours)) if hours else '')),
        ('Единични (isolated)', '%d' % singles),
        ('Двойки (couplets)', '%d' % pairs),
        ('Епизоди на бигеминия (bigeminy)', '%d' % big),
        ('Епизоди на тригеминия (trigeminy)', '%d' % tri),
        ('Серии от 3 и повече (runs)', '%d' % runs + ((', най-дълга %d удара, най-бърза %d/мин%s%s' % (longest, round(fastest), at(fast_at), ' – камерна тахикардия (NSVT)' if fastest > 100 else ' – ускорен камерен ритъм')) if runs else '')),
        ('Вмъкнати (interpolated)', '%d' % interp),
        (('R върху T (R-on-T): преди края на QT', '%d от %d слаби удара' % ront_qt) if ront_qt else ('R върху T (R-on-T): под 350 ms, QT не е измерен', '%d' % ront)),
        ('Надкамерни екстрасистоли SVES/PAC', '%d (%s%%) - само ориентир, без точност' % (sve, _f(100.0 * sve / valid, 1) if valid else '0')),
        ('Среден пулс HR (с екстрасистолите)', '%d/мин' % round(mean_hr) if mean_hr == mean_hr else '–'),
        ('Най-нисък / най-висок пулс', ('%d/мин%s / %d/мин%s' % (round(lo), at(lo_at), round(hi), at(hi_at))) if lo else '–'),
        ('Паузи над 2 сек (pauses > 2.0 s)', '%d' % pauses + ((', най-дълъг интервал %s сек' % _f(longest_rr / 1000.0, 1)) if longest_rr == longest_rr else '')),
        ('Надкамерни двойки / поредици (SVT)', '%d / %d - само ориентир' % (sp, sr)),
        ('Време с пулс над 100/мин / под 50/мин', '%s%% / %s%%' % (pc(t_hi), pc(t_lo))),
        ('Изпуснати удари (пауза колкото два интервала)', '%d' % dropped),
        ('Неравен ритъм без извънредни удари (съмнение за предсърдно мъждене)', ('няма' if irr_ms == 0 else '%s%% от времето – да се види от лекар' % pc(irr_ms))),
        ('Променливост на нормалните интервали (SDNN / RMSSD)', ('%d / %d ms' % (round(sdnn), round(rmssd))) if sdnn is not None else '–'),
    ]
    nums = dict(beats=valid, ve=ve, ve_pct=round(100.0 * ve / valid, 2) if valid else None, singles=singles, pairs=pairs, bigeminy_episodes=big,
                trigeminy_episodes=tri, runs=runs, longest_run=longest, fastest_run=round(fastest), interpolated=interp, r_on_t=(ront_qt[0] if ront_qt else ront), r_on_t_rule=('QT' if ront_qt else '350ms'),
                sve=sve, mean_hr=round(mean_hr) if mean_hr == mean_hr else None, min_hr=round(lo) if lo else None, max_hr=round(hi) if hi else None,
                pauses=pauses)
    return rows, nums
