#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Запис на живо от гръден колан Polar H10 през Bluetooth на компютъра.

Записва два файла в сърце_вени/O2Ring/PolarH10:
  PolarH10_rr_ДАТА_ЧАС.csv   - всеки удар: час, интервал до предишния удар (ms), пулс, оценка на удара
  PolarH10_ecg_ДАТА_ЧАС.csv  - ЕКГ сигнал, 130 стойности в секунда, в микроволти
На екрана показва пулса и - по ЕКГ кривата, на живо (ecg_live.py) - дела на слабите удари от началото,
за последните 5 минути и за последния час, и съобщава събития: двойка, поредица, бигеминия, тригеминия,
пауза, бърз/бавен/неравен ритъм. Още два файла: PolarH10_beats_*.csv (всеки удар по ЕКГ) и
PolarH10_events_*.csv (събитията с час).

Пускане (от папката на файла):
    python3 polar_h10_read.py                # търси колана сам, пише до Ctrl-C
    python3 polar_h10_read.py --seconds 600  # спира сам след 10 минути
    python3 polar_h10_read.py --no-ecg       # само интервалите между ударите
    python3 polar_h10_read.py --simulate     # проба без колан (за проверка на програмата)

Нужни библиотеки: bleak и bleakheart (https://github.com/fsmeraldi/bleakheart).
Коланът трябва да е на гърдите с навлажнени електроди; приложението Polar на телефона
да е затворено, иначе то държи връзката.

Оценка на ударите (груба, не е диагноза):
  ранен     - интервалът е под 80% от обичайния (медиана на последните нормални)
  след ранен - по-дългата пауза след ранен удар
  нормален
Бигеминия = редуване ранен / след ранен поне три пъти подред.
Това не е медицинско изделие.
"""
import argparse
import asyncio
import collections
import csv
import datetime as dt
import math
import os
import shutil
import statistics
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
# Папка за записите: променливата POLAR_H10_OUT, иначе съществуващата папка на автора, иначе ./recordings
_OWN = os.path.normpath(os.path.join(HERE, '..', '..', 'сърце_вени', 'O2Ring', 'PolarH10'))
DEFAULT_OUT = os.environ.get('POLAR_H10_OUT') or (_OWN if os.path.isdir(os.path.dirname(_OWN)) else os.path.join(HERE, 'recordings'))
ECG_HZ = 130.0

try:                                   # анализ на ЕКГ на живо (иска numpy); без него работи само по интервалите
    from ecg_live import LiveECG
except Exception:
    LiveECG = None


# ------------------------------------------------------------------------------------------
# Табло на екрана: една таблица, която се прерисува на място всяка секунда (без превъртане).
# Рамката и надписите са зелени; стойностите са оцветени според нивото:
# зелено = спокойно, жълто = за внимание, червено = да се покаже на лекар.
# ------------------------------------------------------------------------------------------
# ярки цветове върху черен фон, за да се чете при всяка тема на Terminal (и светла, и тъмна)
G, Y, R, C, W, DIM, B, X0 = '\x1b[92m', '\x1b[93m', '\x1b[91m', '\x1b[96m', '\x1b[97m', '\x1b[37m', '\x1b[1m', '\x1b[0m\x1b[40m'
# Номер на версията: X.Y.Z
#   Z (1.3.1 -> 1.3.2) - поправка на грешка
#   Y (1.3.2 -> 1.4.0) - нещо ново в програмата
#   X (1.x -> 2.0.0)   - съвсем нова програма / нов начин на броене
# История (29.12.2026):
#   1.1.0 версията и часът на кода се виждат на таблото
#   1.2.0 разпознава обърнат колан; QT се мери вярно и при обърнат сигнал
#   1.2.1 обърнатият колан се познава за секунди и по по-сигурен признак
#   1.3.0 разпознава свален колан за 3-4 сек; пулсът не се показва, докато коланът не е на тялото
#   1.3.1 посоката на колана се определя наново след сваляне/прекъсване; пише "правилно сложен"
#   1.3.2 след връщане на сигнала образецът се учи наново и първите 6 удара не се броят (фалшива двойка/поредица)
#   1.4.0 акселерометър: поза и движение на таблото, товар и бигеминия по поза, файл PolarH10_acc_*.csv
#   2.0.0 нов начин на броене: обучен модел (градиентни дървета) решава кой удар е слаб; обучен върху MIT-BIH и Icentia11k,
#         проверен върху MIT-BIH, INCART и Icentia11k (VALIDATION.md). При свален колан не се показва и не се брои поза.
#   2.0.1 надкамерните удари са означени навсякъде като "само ориентир, без точност" (проверката показа, че не са надеждни)
#   2.1.0 моделът е обучен върху всичките три бази (MIT-BIH, INCART, Icentia11k) с още признаци (редуване, P вълна);
#         по-нисък праг там, където бигеминията/тригеминията очаква слаб удар и веднага след слаб удар;
#         "лош сигнал" вече не се обявява при едри удари и едри T вълни (прагът следва големината на удара)
#   2.1.1 файловете се подреждат в подпапки: записи/ГГГГ-ММ-ДД, доклади, картинки, polar_flow
#   2.2.0 движение от акселерометъра: при сътресение удар се брои за слаб само при много сигурен модел (0,8);
#         двойка/серия/бигеминия по време на движение се отбелязват като по-несигурни; ред "Слаби при движение"
#   2.2.1 ред Пулс: при по-ранен удар (или дълга пауза) не се изписва число, а червен знак
#         'неравномерен импулс'; числото се връща след 3 равни удара поред
#   2.3.0 ритми за всеки случай: предсърдно мъждене (модел по интервалите) и камерно мъждене/трептене (по кривата);
#         под таблото се изписва какво хваща програмата (ecg_live.ACCURACY)
#   2.4.0 ритмите са обучени и върху VFDB и CPSC 2021: предсърдно мъждене (30 болни), камерно мъждене/трептене и
#         бърза камерна тахикардия (обучен модел вместо правило)
#   2.4.1 под таблото: точността върху невиждани бази (svdb, ltdb, nsrdb); моделът за ударите не е сменен
#   2.5.0 слаб удар в уязвимата зона (преди края на QT): съобщение, червен надпис на ред Пулс и ред със запаса спрямо QT
#   2.6.0 втори източник по избор: Movesense MD (собствено броене и файлове Movesense_*.csv); екрани 1 = Polar H10,
#         2 = Movesense, 3 = двата един до друг. Включва се с --movesense или с файл movesense_on.txt до програмата;
#         без това програмата работи както преди. Връзката с Movesense още не е пробвана на истински сензор.
#   2.6.1 след връщане на сигнала се чакат 6 ПОРЕДНИ равни удара (не просто 6), а 20 сек след това и при неясни
#         удари наоколо не се обявяват "пауза" и "изпуснат удар" - бяха лъжливи тревоги при наместване на колана
#   2.7.0 справката и докладът носят приетите съкращения (PVC/VES, couplet, NSVT, SVES/PAC, R-on-T); R върху T се брои
#         по едно правило навсякъде: слаб удар преди края на QT (старото "под 350 ms" остава само ако QT не е измерен)
#   2.7.1 Movesense: точният публикуван коефициент за микроволти (0,381469726563 вместо 0,381)
#   2.7.2 Movesense: пробите се четат и като int16, и като int32 (разпознава се само); първо движение, после ЕКГ
#   2.7.3 Поправка: след силни смущения (наместване на колана) програмата можеше да заседне и да брои всички удари като
#         "неясни" до спиране на записа. Сега след 12 поредни равни неясни удара учи наново образеца и обичайния интервал.
#   2.7.4 Поправка: лъжлива "пауза" веднага след смущение (ударите след него са дребни и се пропускаха).
#   2.7.5 Поправка: лъжлива "двойка" в началото на смущение (първите му върхове се брояха за слаби удари). Двойка или
#         поредица, след която веднага идват неясни удари, се отменя и ударите ѝ стават "неясни".
#   2.7.6 Поправка: и единичен слаб удар, след който веднага идват неясни удари, се отменя (беше начало на смущение);
#         така отпада и лъжлива "уязвима зона" в началото на смущение.
#   2.7.7 При "уязвима зона" числото на пулса остава видимо до червения надпис (екранът изглеждаше застинал за 1 мин).
#   2.7.8 Поправки: връх над 2,5 mV и над 3 пъти обичайния размах не се брои за слаб удар (скок от електрода - лъжлива
#         "уязвима зона" при ставане); тревога "дълъг QTc" само при две поредни измервания над прага.
#   2.8.0 Обща проверка на лента около тревога (strip_check): прилича ли на смущение - скок от електрода, неясни удари,
#         движение, прекъсване, плаваща нулева линия. В приложението за Android: страница "Ленти" с бутон "Анализирай".
#   2.9.0 Бързият пулс се дели по движението (акселерометъра): "тахикардия" при движение е очаквана (жълто),
#         "тахикардия в покой" и "внезапна тахикардия" (скок за един-два удара без движение) са червени и с лента.
#   2.10.0 При всяка двойка се пише формата на двата удара спрямо образеца на обичайния слаб удар: "и двата с формата
#         на обичайния слаб" или "първият е с друга форма". Двойката се брои и в двата случая (отмяната ѝ беше пробвана
#         върху MIT-BIH и INCART и отхвърлена: криеше истински двойки с различна форма).
#   2.11.0 Интервал на сцепление "начало-начало" за всеки слаб удар след нормален (както се мери на 12 отвеждания):
#         медиана, 5-95% и променливост в справката.
VERSION = '2.11.0'
_CODE = [os.path.join(os.path.dirname(os.path.abspath(__file__)), f) for f in ('polar_h10_read.py', 'ecg_live.py', 'pvc_model.json', 'rhythm_model.json', 'movesense_gsp.py', 'movesense_source.py')]


def _code_time():
    """Кога последно е променян кодът на диска (по-новият от двата файла)."""
    t = [os.path.getmtime(f) for f in _CODE if os.path.exists(f)]
    return max(t) if t else 0.0


CODE_TIME = _code_time()               # версията, която реално върви: взима се веднъж, при пускането
VERSION_TXT = 'версия %s от %s ч.' % (VERSION, dt.datetime.fromtimestamp(CODE_TIME).strftime('%d.%m.%Y %H:%M'))
try:
    import ecg_live as _el
    VERSION_TXT += '  -  брои обученият модел' if getattr(_el, 'MODEL', None) else '  -  БЕЗ модел (броят правилата)'
except Exception:
    pass
_newer = [0.0, False]                  # кога е гледано последно; има ли по-нов код на диска


def _newer_code():
    if time.time() - _newer[0] > 30:
        _newer[0] = time.time(); _newer[1] = _code_time() > CODE_TIME + 1
    return _newer[1]


LW, VW = 24, 47                      # ширина на колоната с надписи и на колоната със стойности


def _cut(t, n):
    t = str(t)
    return t if len(t) <= n else t[:n - 1] + '…'


def _line(l, m, r):
    return G + l + '─' * (LW + 2) + m + '─' * (VW + 2) + r + X0


def _accuracy_lines():
    """Редовете под таблото: какво хваща програмата (от ecg_live.ACCURACY), пренесени до ширината на таблото."""
    try:
        import textwrap, ecg_live
        out = []
        for q in getattr(ecg_live, 'ACCURACY', []): out += textwrap.wrap(q, LW + VW + 5) or ['']
        return out
    except Exception:
        return []


def _row(label, value, color=W, bold=False):
    return (G + '│ ' + _cut(label, LW).ljust(LW) + ' │ ' + X0 + (B if bold else '') + color + _cut(value, VW).ljust(VW) + X0 + G + ' │' + X0)


def _full(text, color=W, bold=False):
    n = LW + VW + 3
    return G + '│ ' + X0 + (B if bold else '') + color + _cut(text, n).ljust(n) + X0 + G + ' │' + X0


def _lvl(v, warn, bad):
    return R if v >= bad else (Y if v >= warn else G)


def _bg(x, nd=1):
    return ('%.*f' % (nd, x)).replace('.', ',')


_KEYS = DIM + ' екран: 1 = Polar H10   2 = Movesense   3 = двата един до друг' + X0
_VIEWS = {'1': 'h10', '2': 'ms', '3': 'both'}
_BAD = ('тахикардия в покой', 'внезапна тахикардия', 'камерна тахикардия', 'продължителна камерна тахикардия', 'пауза', 'дълъг QTc', 'неравен ритъм', 'предсърдно мъждене', 'камерно мъждене', 'уязвима зона')
_CALM = ('двойка', 'надкамерна двойка')
V3 = (VW - 3) // 2                    # ширина на всяка от двете колони при сравнение


def _line3(l, m1, m2, r):
    return G + l + '─' * (LW + 2) + m1 + '─' * (V3 + 2) + m2 + '─' * (VW - 3 - V3 + 2) + r + X0


def _row3(label, v1, v2, c1=W, c2=W, bold=False):
    w2 = VW - 3 - V3; b = B if bold else ''
    return (G + '│ ' + _cut(label, LW).ljust(LW) + ' │ ' + X0 + b + c1 + _cut(v1, V3).ljust(V3) + X0 + G + ' │ ' + X0
            + b + c2 + _cut(v2, w2).ljust(w2) + X0 + G + ' │' + X0)


def _stat_rows(lv):
    """Основните показатели на едно броене като (надпис, стойност, цвят, удебелено) - за екраните на втория сензор."""
    e = lv.events; tot = lv.pct_total(); big = lv.pct_bigeminy(); out = []
    if getattr(lv, 'bad_signal', False): out.append(('Ритъм в момента', 'НЯМА КОНТАКТ', Y, True))
    else: out.append(('Ритъм в момента', lv.state.upper() if lv.state else ('КАМЕРНА ПОРЕДИЦА' if lv.wrun >= 3 else 'равен'), (R if lv.wrun >= 3 else Y) if (lv.state or lv.wrun >= 3) else G, True))
    out.append(('ТОВАР от началото', '%s %% (%d от %d)' % (_bg(tot), lv.total['W'], lv.valid()), _lvl(tot, 1, 10), True))
    for name, w in (('Товар - последни 5 мин', lv.w5), ('Товар - последен час', lv.w60)):
        v = w.pct(); out.append((name, 'изчаквам' if v is None else '%s %%' % _bg(v), DIM if v is None else _lvl(v, 1, 10), False))
    out.append(('В бигеминия', '%s %%, епизоди %d' % (_bg(big), e['бигеминия']), _lvl(big, 0.01, 10), False))
    out.append(('Двойки / серии (3+)', '%d / %d' % (e['двойка'], e['камерна поредица']), R if e['камерна поредица'] else (Y if e['двойка'] else G), False))
    vt = e['камерна тахикардия'] + e['продължителна камерна тахикардия']
    out.append(('Камерна тахикардия', '%d' % vt, R if vt else G, False))
    out.append(('Паузи >2 сек / изпуснати', '%d / %d' % (e['пауза'], e['изпуснат удар']), R if e['пауза'] else (Y if e['изпуснат удар'] else G), False))
    if lv.iv:
        q = lv.iv['qtc_fridericia']; out.append(('QTc (QT)', '%d ms (%d)' % (q, lv.iv['qt']), _lvl(q, 450, 480), False))
        if lv.cpl_n: out.append(('Слаб удар след QT', '%+d ms, уязв. зона %d' % (round(lv.cpl_sum / lv.cpl_n), lv.ront), R if lv.ront else G, bool(lv.ront)))
    else:
        out.append(('QTc (QT)', 'събирам удари ...', DIM, False))
    return out


POSES = ('по гръб', 'ляв хълбок', 'десен хълбок', 'по корем', 'изправен', 'движение')


class Posture:
    """Поза и движение по акселерометъра на колана (25 пъти в секунда, в хилядни от g).

    В покой акселерометърът мери само земното притегляне, значи посоката му казва как е обърнат гръдният кош.
    Оси на Polar H10 при правилно сложен колан: x - по дължината на тялото (изправен: x силно отрицателно),
    y - наляво/надясно (на ляв хълбок: y положително), z - напред/назад (по гръб: z положително).
    При колан, сложен наопаки, x и y сменят знака си - това се познава по x в изправено положение,
    а докато няма такова - по обърнатата ЕКГ. "Движение" = притеглянето се мени в рамките на секундата."""
    MOVE_STD = 50.0                                         # mg разсейване на големината за 1 сек = движение
    UPRIGHT = 0.70                                          # дял на притеглянето по дължината на тялото

    def __init__(self):
        self.buf = []; self.pose = None; self.moving = False; self.vec = None
        self.up_pos = self.up_neg = 0; self.ecg_inv = None; self.rows = []; self.n = 0

    def flipped(self):
        if self.up_pos + self.up_neg >= 10: return self.up_pos > self.up_neg
        return bool(self.ecg_inv)

    def add(self, t_last, samples, hz=25.0):
        """Нови проби [(x, y, z), ...]; t_last = час на последната. Връща редове по секунда: (t, x, y, z, разсейване, поза)."""
        out = []; n = len(samples)
        for i, v in enumerate(samples):
            self.buf.append((t_last - (n - 1 - i) / hz, float(v[0]), float(v[1]), float(v[2])))
        k = int(hz)
        while len(self.buf) >= k:
            chunk = self.buf[:k]; del self.buf[:k]
            xs = [c[1] for c in chunk]; ys = [c[2] for c in chunk]; zs = [c[3] for c in chunk]
            mx, my, mz = sum(xs) / k, sum(ys) / k, sum(zs) / k
            mag = [math.sqrt(a * a + b * b + c * c) for a, b, c in zip(xs, ys, zs)]
            mm = sum(mag) / k; sd = math.sqrt(sum((m - mm) ** 2 for m in mag) / k)
            g = math.sqrt(mx * mx + my * my + mz * mz) or 1.0
            ux, uy, uz = mx / g, my / g, mz / g
            if sd < self.MOVE_STD:
                if ux > self.UPRIGHT: self.up_pos += 1
                elif ux < -self.UPRIGHT: self.up_neg += 1
            if self.flipped(): ux, uy = -ux, -uy
            self.moving = sd >= self.MOVE_STD
            if self.moving: pose = 'движение'
            elif abs(ux) > self.UPRIGHT: pose = 'изправен'
            elif abs(uz) >= abs(uy): pose = 'по гръб' if uz > 0 else 'по корем'
            else: pose = 'ляв хълбок' if uy > 0 else 'десен хълбок'
            self.pose = pose; self.vec = (mx, my, mz); self.n += 1
            out.append((chunk[-1][0], round(mx), round(my), round(mz), round(sd, 1), pose))
        return out


class BeatLabeler:
    """Класира всеки удар по интервала до предишния."""

    def __init__(self):
        self.normal = collections.deque(maxlen=12)
        self.prev = 'нормален'
        self.recent = collections.deque()   # (време, етикет) за последната минута
        self.total = collections.Counter()
        self.run = 0                         # поредни двойки ранен/след ранен
        self.bigeminy_beats = 0

    def add(self, t, rr):
        base = statistics.median(self.normal) if len(self.normal) >= 4 else None
        if rr < 250 or rr > 3000:
            label = 'шум'
        elif base is None:
            label = 'нормален'
            self.normal.append(rr)
        elif rr < 0.80 * base:
            # втори къс интервал поред: или нормален удар след вмъкнат ранен, или втори ранен (двойка) -
            # по интервала не се различават, вижда се на ЕКГ
            label = 'втори кратък' if self.prev == 'ранен' else 'ранен'
        elif self.prev == 'ранен' and rr > 1.08 * base:
            label = 'след ранен'
        else:
            label = 'нормален'
            if 0.85 * base <= rr <= 1.20 * base:
                self.normal.append(rr)
        if label == 'след ранен':
            self.run += 1
            if self.run >= 3:
                self.bigeminy_beats += 2 if self.run > 3 else 6
        elif label not in ('ранен',):
            self.run = 0
        self.prev = label
        self.total[label] += 1
        self.recent.append((t, label))
        while self.recent and t - self.recent[0][0] > 60:
            self.recent.popleft()
        return label

    def last_minute(self):
        n = len(self.recent)
        early = sum(1 for _, l in self.recent if l == 'ранен')
        return n, early

    def in_bigeminy(self):
        return self.run >= 3


class Recorder:
    def __init__(self, out, with_ecg, say=print):
        os.makedirs(out, exist_ok=True)
        self.out = out; self.with_ecg = with_ecg
        self.live = None; self.beat_f = self.ev_f = None
        stamp = dt.datetime.now().strftime('%Y%m%d_%H%M%S')
        self._open(stamp)
        if with_ecg and LiveECG:
            self.live = LiveECG(on_event=self._event)
            self.beat_path = os.path.join(self._day_dir(stamp), 'PolarH10_beats_%s.csv' % stamp)
            self.ev_path = os.path.join(self._day_dir(stamp), 'PolarH10_events_%s.csv' % stamp)
            self.beat_f = open(self.beat_path, 'w', newline='', encoding='utf-8'); self.beat_w = csv.writer(self.beat_f)
            self.beat_w.writerow(['time', 'rr_ms', 'beat', 'similarity'])
            self.ev_f = open(self.ev_path, 'w', newline='', encoding='utf-8'); self.ev_w = csv.writer(self.ev_f)
            self.ev_w.writerow(['time', 'event', 'detail'])
        self.gaps = 0; self.gap_sec = 0.0; self.lost_at = None; self.files = 1
        self.posture = Posture(); self.acc_ok = False; self.acc_f = self.acc_w = None
        self.by_pose = {p: [0, 0, 0.0, 0.0] for p in POSES}   # поза -> [удари, слаби, записано време ms, време в бигеминия ms]
        self._acc_open(stamp)
        self.gap_times = collections.deque(maxlen=20)      # кога е прекъсвала връзката (за подсказка при чести прекъсвания)
        self.tty = False                                    # табло на екрана (включва се от main при истински терминал)
        self.ui_events = collections.deque(maxlen=9)        # последните събития за таблото: (час, текст, цвят)
        self.conn = 'търся колана ...'; self.conn_ok = False
        self.lab = BeatLabeler()
        self.beats = 0
        self.samples = 0
        self.rrs = []
        self.t0 = time.time()
        self.last_hr = None
        self.irreg = False; self.rr_ok = []; self.rr_prev = None; self.calm_rr = []
        self.say = say
        self.ms = None; self.view = 'h10'                  # втори източник (Movesense) и кой екран се показва: h10 / ms / both

    def _day_dir(self, stamp):
        """Записите се подреждат по дни: <папка>/записи/ГГГГ-ММ-ДД/."""
        d = os.path.join(self.out, 'записи', '%s-%s-%s' % (stamp[:4], stamp[4:6], stamp[6:8])); os.makedirs(d, exist_ok=True); return d

    def _open(self, stamp):
        """Отваря файловете за интервалите и ЕКГ. След прекъсване се отваря нов комплект, за да е всеки
        файл с ЕКГ непрекъснат (иначе времето на ударите след прекъсването би се изместило)."""
        self.rr_path = os.path.join(self._day_dir(stamp), 'PolarH10_rr_%s.csv' % stamp)
        self.ecg_path = os.path.join(self._day_dir(stamp), 'PolarH10_ecg_%s.csv' % stamp) if self.with_ecg else None
        self.rr_f = open(self.rr_path, 'w', newline='', encoding='utf-8')
        self.rr_w = csv.writer(self.rr_f)
        self.rr_w.writerow(['time', 'rr_ms', 'pulse', 'beat'])
        self.ecg_f = self.ecg_w = None
        if self.with_ecg:
            self.ecg_f = open(self.ecg_path, 'w', newline='', encoding='utf-8')
            self.ecg_w = csv.writer(self.ecg_f)
            self.ecg_w.writerow(['time', 'ecg_uV'])

    def _acc_open(self, stamp):
        try:
            if self.acc_f: self.acc_f.close()
            self.acc_path = os.path.join(self._day_dir(stamp), 'PolarH10_acc_%s.csv' % stamp)
            self.acc_f = open(self.acc_path, 'w', newline='', encoding='utf-8'); self.acc_w = csv.writer(self.acc_f)
            self.acc_w.writerow(['time', 'x_mg', 'y_mg', 'z_mg', 'move_sd_mg', 'pose'])
        except Exception:
            self.acc_f = self.acc_w = None

    def on_acc(self, frame):
        """('ACC', t_ns на последната проба, [(x, y, z) в mg]) - поза и движение, по един ред в секунда."""
        try:
            _, t_ns, samples = frame
            if self.live is not None: self.posture.ecg_inv = getattr(self.live, 'inverted', None)
            for row in self.posture.add(t_ns / 1e9, samples):
                if self.acc_w: self.acc_w.writerow([self._ts(row[0])] + list(row[1:]))
                if self.live is not None: self.live.set_motion(row[0], row[4])      # за правилото при сътресение
            self.acc_ok = True
        except Exception:
            pass                                             # позата е допълнение: никога не бива да спира записа

    def lost(self):
        """Връзката с колана прекъсна."""
        self.lost_at = time.time(); self.gaps += 1; self.gap_times.append(self.lost_at)
        self.flush()
        if self.ev_f:
            self.ev_w.writerow([self._ts(self.lost_at), 'прекъсване', 'загубена връзка с колана']); self.ev_f.flush()
        if self.live:
            try: self.live.gap()
            except Exception: pass
        self.lab = BeatLabeler()
        self.conn_ok = False; self.conn = 'няма връзка - чакам колана'
        self.ui_events.append((dt.datetime.now().strftime('%H:%M:%S'), 'ВРЪЗКАТА ПРЕКЪСНА - чакам колана', Y))
        if not self.tty:
            sys.stdout.write('\n  %s  ВРЪЗКАТА ПРЕКЪСНА - чакам колана и продължавам сам (Ctrl-C за край)\n' % dt.datetime.now().strftime('%H:%M:%S'))

    def reconnected(self):
        """Връзката е възстановена: нов комплект файлове, броячите на екрана продължават."""
        gap = (time.time() - self.lost_at) if self.lost_at else 0.0
        self.gap_sec += gap; self.lost_at = None
        self.rr_f.close()
        if self.ecg_f: self.ecg_f.close()
        stamp2 = dt.datetime.now().strftime('%Y%m%d_%H%M%S')
        self._open(stamp2); self._acc_open(stamp2); self.files += 1
        if self.ev_f:
            self.ev_w.writerow([self._ts(time.time()), 'възстановена връзка', 'без връзка %d сек' % round(gap)]); self.ev_f.flush()
        self.conn_ok = True; self.conn = 'има'
        self.ui_events.append((dt.datetime.now().strftime('%H:%M:%S'), 'ВРЪЗКАТА Е ВЪЗСТАНОВЕНА (без връзка %d мин %02d сек)' % divmod(int(round(gap)), 60), G))
        if not self.tty:
            sys.stdout.write('\n  %s  ВРЪЗКАТА Е ВЪЗСТАНОВЕНА (без връзка %d мин %02d сек); записът продължава в нов файл\n' % ((dt.datetime.now().strftime('%H:%M:%S'),) + divmod(int(round(gap)), 60)))

    @staticmethod
    def _ts(epoch):
        return dt.datetime.fromtimestamp(epoch).strftime('%Y-%m-%d %H:%M:%S.%f')[:-3]

    def _event(self, t, kind, detail):
        if self.ev_f:
            self.ev_w.writerow([self._ts(t), kind, detail])
        hh = dt.datetime.fromtimestamp(t).strftime('%H:%M:%S')
        bad = ('тахикардия в покой', 'внезапна тахикардия', 'камерна тахикардия', 'продължителна камерна тахикардия', 'пауза', 'дълъг QTc', 'неравен ритъм', 'предсърдно мъждене', 'камерно мъждене', 'уязвима зона')
        calm = ('двойка', 'надкамерна двойка')
        self.ui_events.append((hh, kind.upper() + ((' - ' + detail) if detail else ''), R if kind in bad else (G if kind in calm else Y)))
        if not self.tty:
            sys.stdout.write('\n  %s  %s%s\n' % (hh, kind.upper(), (' - ' + detail) if detail else ''))

    def _pulse_gate(self, rr):
        """Ред Пулс: числото се крие от по-ранния удар до 3 равни удара поред."""
        prev, self.rr_prev = self.rr_prev, rr
        if not self.irreg:
            med = statistics.median(self.rr_ok) if len(self.rr_ok) >= 3 else None
            if med and (rr < 0.80 * med or rr > 1.30 * med):
                self.irreg = True; self.calm_rr = []
            else:
                self.rr_ok.append(rr); del self.rr_ok[:-5]
        else:
            if prev and 0.85 <= rr / prev <= 1.18: self.calm_rr.append(rr)
            else: self.calm_rr = []
            if len(self.calm_rr) >= 3:
                self.irreg = False; self.rr_ok = list(self.calm_rr)

    def on_hr(self, frame):
        # ('HR', t_ns, (hr, rr), energy) - при unpack=True по един удар
        _, t_ns, (hr, rr), _ = frame
        if rr is None:
            self.last_hr = hr
            return
        t = t_ns / 1e9
        label = self.lab.add(t, rr)
        self.rr_w.writerow([self._ts(t), int(round(rr)), int(round(60000.0 / rr)) if rr else '', label])
        self.beats += 1
        self.rrs.append(rr)
        self.last_hr = hr
        self._pulse_gate(rr)

    def on_ecg(self, frame):
        # ('ECG', t_ns на последната проба, [микроволти])
        if not self.ecg_w:
            return
        _, t_ns, samples = frame
        t_last = t_ns / 1e9
        n = len(samples)
        for i, v in enumerate(samples):
            self.ecg_w.writerow([self._ts(t_last - (n - 1 - i) / ECG_HZ), v])
        self.samples += n
        if self.live:
            names = {'N': 'нормален', 'W': 'слаб', 'S': 'ранен с обичайна форма', 'X': 'неясен'}
            try:
                lv = self.live; b0 = (lv.valid(), lv.total['W'], lv.rec_ms, lv.big_ms)
                for bt, rr, lab, corr in self.live.feed(samples, t_last):
                    self.beat_w.writerow([self._ts(bt), int(round(rr)) if rr else '', names[lab], '%.2f' % corr])
                pose = self.posture.pose if (self.acc_ok and not getattr(lv, 'bad_signal', False)) else None
                if pose in self.by_pose:                     # новите удари и време отиват към сегашната поза
                    a = self.by_pose[pose]
                    a[0] += lv.valid() - b0[0]; a[1] += lv.total['W'] - b0[1]; a[2] += lv.rec_ms - b0[2]; a[3] += lv.big_ms - b0[3]
            except Exception as e:           # анализът на живо никога не бива да спира самия запис
                self.live = None
                sys.stdout.write('\n  Анализът на живо спря (%s); записът на ЕКГ продължава.\n' % e)

    def flush(self):
        self.rr_f.flush()
        if self.ecg_f:
            self.ecg_f.flush()
        if self.beat_f:
            self.beat_f.flush(); self.ev_f.flush()
        if self.acc_f:
            try: self.acc_f.flush()
            except Exception: pass

    def pose_lines(self):
        """Товар и бигеминия по поза: [(поза, минути, товар %, бигеминия % от времето)], само пози с поне 1 минута."""
        out = []
        for p in POSES:
            n, w, ms, big = self.by_pose[p]
            if ms >= 60000 and n >= 30:
                out.append((p, ms / 60000.0, 100.0 * w / n, 100.0 * min(big, ms) / ms))
        return out

    def board(self):
        """Таблото: цялата таблица като текст, прерисува се на място."""
        now = dt.datetime.now(); el = int(time.time() - self.t0)
        opt = []                                            # редове, които отпадат първи, ако прозорецът е нисък
        L = [_line('┌', '─', '┐'),
             _full('Polar H10 - ЕКГ на живо     %s     запис %02d:%02d:%02d' % (now.strftime('%d.%m.%Y %H:%M:%S'), el // 3600, el % 3600 // 60, el % 60), G, True),
             _full(VERSION_TXT + ('   -  ИМА ПО-НОВА: спри и пусни наново' if _newer_code() else ''), Y if _newer_code() else DIM, _newer_code()),
             _line('├', '┬', '┤')]
        if self.ms is not None and self.view == 'ms': return self.board_ms()
        if self.ms is not None and self.view == 'both': return self.board_both()
        hr = self.last_hr
        L.append(_row('Връзка с колана', self.conn + (('  (прекъсвания: %d)' % self.gaps) if self.gaps else ''), G if self.conn_ok else Y))
        if self.ms is not None:
            L.append(_row('Movesense (втори сензор)', self.ms.conn + (('  бат. %d%%' % self.ms.battery) if self.ms.battery is not None else ''), G if self.ms.conn_ok else DIM))
        lv = self.live
        if lv and getattr(lv, 'bad_signal', False):            # свален колан / без контакт: пулсът от колана не е верен
            L.append(_row('Пулс', '-  (коланът не е на тялото)', Y, True))
        elif lv and self.conn_ok and lv.ront_t is not None and lv.last_t is not None and lv.last_t - lv.ront_t < 60:
            L.append(_row('Пулс', (('%d /мин  ' % hr) if hr is not None else '') + '\u25cf  неравномерен - В УЯЗВИМА ЗОНА, да се провери', R, True))
        elif self.irreg and self.conn_ok:
            L.append(_row('Пулс', '\u25cf  неравномерен импулс', R, True))
        else:
            L.append(_row('Пулс', ('%d /мин' % hr) if hr is not None and self.conn_ok else '-', (G if hr is not None and 50 <= hr <= 100 else Y)))
        recent = sum(1 for x in self.gap_times if time.time() - x < 600)
        if recent >= 3:
            L.append(_row('Колан', 'чести прекъсвания (%d за 10 мин) - намести го' % recent, Y, True))
        elif lv and self.conn_ok and self.samples:
            try: txt, lvl = lv.strap_status()
            except Exception: txt, lvl = '-', 0
            L.append(_row('Колан', txt, (G, Y, R)[lvl], lvl > 0))
        if self.acc_ok and self.posture.pose:
            if lv and getattr(lv, 'bad_signal', False):
                L.append(_row('Поза', '-  (коланът не е на тялото)', DIM))
            else:
                fl = '  (колан наопаки)' if self.posture.flipped() else ''
                L.append(_row('Поза', self.posture.pose + fl, Y if self.posture.pose == 'движение' else C))
        if lv and lv.valid() >= 8:
            e = lv.events; v = lv.valid(); tot = lv.pct_total(); big = lv.pct_bigeminy()
            if getattr(lv, 'bad_signal', False):
                L.append(_row('Ритъм в момента', 'НЯМА КОНТАКТ - коланът не е на тялото (не се брои)', Y, True))
            else:
                now_txt = lv.state.upper() if lv.state else ('КАМЕРНА ПОРЕДИЦА' if lv.wrun >= 3 else 'равен, без слаби удари в момента')
                L.append(_row('Ритъм в момента', now_txt, (R if lv.wrun >= 3 else Y) if (lv.state or lv.wrun >= 3) else G, True))
            L.append(_line('├', '┼', '┤'))
            L.append(_row('ТОВАР от началото', '%s %%    (%d слаби от %d удара)' % (_bg(tot), lv.total['W'], v), _lvl(tot, 1, 10), True))
            for name, w in (('Товар - последни 5 мин', lv.w5), ('Товар - последен час', lv.w60)):
                v5 = w.pct()
                if v5 is None: L.append(_row(name, 'малко удари в този отрязък - изчаквам', DIM))
                else: L.append(_row(name, '%s %%' % _bg(v5), _lvl(v5, 1, 10)))
            L.append(_row('В бигеминия', '%s %% от времето, епизоди: %d' % (_bg(big), e['бигеминия']), _lvl(big, 0.01, 10)))
            opt.append(len(L)); L.append(_row('Тригеминия (епизоди)', '%d' % e['тригеминия'], Y if e['тригеминия'] else G))
            L.append(_row('Двойки / серии (3+)', '%d / %d' % (e['двойка'], e['камерна поредица']), R if e['камерна поредица'] else (Y if e['двойка'] else G)))
            L.append(_row('Камерна тахикардия', '%d' % (e['камерна тахикардия'] + e['продължителна камерна тахикардия']), R if e['камерна тахикардия'] else G))
            opt.append(len(L)); L.append(_row('Надкамерни (ед./серии)', '%d / %d   само ориентир, без точност' % (lv.total['S'], e['надкамерна поредица']), DIM))
            L.append(_row('Паузи >2 сек / изпуснати', '%d / %d' % (e['пауза'], e['изпуснат удар']), R if e['пауза'] else (Y if e['изпуснат удар'] else G)))
            opt.append(len(L)); L.append(_row('Тахикардия / брадикардия', '%d / %d епизода' % (e['тахикардия'], e['брадикардия']), Y if (e['тахикардия'] or e['брадикардия']) else G))
            L.append(_row('Неравен ритъм', 'няма' if not e['неравен ритъм'] else '%d пъти - да се види от лекар' % e['неравен ритъм'], R if e['неравен ритъм'] else G))
            if lv.iv:
                q = lv.iv['qtc_fridericia']
                L.append(_row('QTc (QT)', '%d ms (%d)   най-висок %d' % (q, lv.iv['qt'], lv.iv_max['qtc_fridericia'] if lv.iv_max else q), _lvl(q, 450, 480)))
                if lv.cpl_n:
                    L.append(_row('Слаб удар след QT', 'средно %+d ms   най-малко %+d   в уязвима зона: %d' % (round(lv.cpl_sum / lv.cpl_n), round(lv.cpl_min), lv.ront), R if lv.ront else G, bool(lv.ront)))
                opt.append(len(L)); L.append(_row('PR / ширина на QRS', '%s / %d ms' % (('%d' % lv.iv['pr']) if lv.iv['pr'] else '-', lv.iv['qrs']), C))
            else:
                L.append(_row('QTc (QT)', 'събирам удари ...', DIM))
            if self.acc_ok and lv.total['W']:
                L.append(_row('Слаби при движение', '%d от %d%s' % (lv.w_motion, lv.total['W'], ('   (отхвърлени при сътресение: %d)' % lv.w_blocked) if lv.w_blocked else ''), Y if lv.w_motion else G))
            pl = self.pose_lines()
            if pl:
                L.append(_line('├', '┼', '┤'))
                for p, mins, bur, bg in pl:
                    L.append(_row(p, '%4.0f мин  товар %s %%  бигеминия %s %%' % (mins, _bg(bur), _bg(bg)), _lvl(bur, 1, 10)))
        else:
            L.append(_row('Анализ на ЕКГ', 'събирам образец на удара ...' if lv else 'няма (липсва numpy) - само интервали', DIM))
            n, early = self.lab.last_minute()
            L.append(_row('Ранни за минута', '%d от %d' % (early, n), Y if early else G))
        try:
            rows = shutil.get_terminal_size((80, 24)).lines
        except Exception:
            rows = 24
        foot = _accuracy_lines()
        room = rows - 1 - len(L) - 4 - len(foot)                        # място за събития (4 = разделител, заглавие, долна рамка, легенда)
        while room < 2 and opt:                             # нисък прозорец: махаме по-маловажните редове
            L.pop(opt.pop()); room += 1
        ev = list(self.ui_events)[-max(1, min(len(self.ui_events), room)):] if self.ui_events else []
        L.append(_line('├', '┴', '┤'))
        L.append(_full('Събития (последните %d)' % max(1, len(ev)), G, True))
        if ev:
            for hh, txt, col in ev:
                L.append(_full('%s  %s' % (hh, txt), col))
        else:
            L.append(_full('няма', DIM))
        L.append(_line('└', '─', '┘'))
        L.append(DIM + ' зелено = спокойно   жълто = внимание   червено = за лекаря   Ctrl-C = край' + X0)
        if self.ms is not None: L.append(_KEYS)
        for q in foot: L.append(DIM + ' ' + q + X0)
        return '\x1b[40m\x1b[H' + '\x1b[K\n'.join(L) + '\x1b[K\x1b[J'

    # ---- втори източник: Movesense ----
    def poll_keys(self):
        """Клавиши 1 / 2 / 3 сменят екрана (само когато има втори източник). Връща True, ако екранът е сменен."""
        if self.ms is None or not self.tty: return False
        keys = ''
        try:
            if os.name == 'nt':
                import msvcrt
                while msvcrt.kbhit(): keys += msvcrt.getwch()
            else:
                import select
                fd = sys.stdin.fileno()
                while select.select([fd], [], [], 0)[0]:
                    b = os.read(fd, 32)
                    if not b: break
                    keys += b.decode('utf-8', 'ignore')
        except Exception:
            return False
        old = self.view
        for ch in keys:
            if ch in _VIEWS: self.view = _VIEWS[ch]
        return self.view != old

    def _head(self, title):
        now = dt.datetime.now(); el = int(time.time() - self.t0)
        return [_line('┌', '─', '┐'),
                _full('%s     %s     запис %02d:%02d:%02d' % (title, now.strftime('%d.%m.%Y %H:%M:%S'), el // 3600, el % 3600 // 60, el % 60), G, True),
                _full(VERSION_TXT, DIM)]

    def _tail(self, L, events, note):
        L.append(_line('├', '─', '┤'))
        L.append(_full('Събития (последните %d)' % max(1, len(events)), G, True))
        if events:
            for hh, txt, col in events: L.append(_full('%s  %s' % (hh, txt), col))
        else:
            L.append(_full('няма', DIM))
        L.append(_line('└', '─', '┘'))
        L.append(_KEYS)
        for q in note: L.append(DIM + ' ' + q + X0)
        return '\x1b[40m\x1b[H' + '\x1b[K\n'.join(L) + '\x1b[K\x1b[J'

    def board_ms(self):
        """Екран 2: само Movesense."""
        u = self.ms; lv = u.live; L = self._head('Movesense MD - ЕКГ на живо')
        L.append(_line('├', '┬', '┤'))
        L.append(_row('Връзка със сензора', u.conn + (('  (прекъсвания: %d)' % u.gaps) if u.gaps else ''), G if u.conn_ok else Y))
        L.append(_row('Батерия', ('%d %%' % u.battery) if u.battery is not None else '-', G if (u.battery or 100) > 20 else R))
        L.append(_row('Сигнал', '%d Hz -> 130 Hz, изгубени %.1f сек, запълнени дупки %d' % (u.st.rate, u.st.lost_ms / 1000.0, u.st.filled), Y if u.st.lost_ms > 5000 else C))
        if u.acc_ok: L.append(_row('Движение', ('%.0f mg' % u.move) if u.move is not None else '-', Y if (u.move or 0) >= 50 else C))
        if lv and lv.valid() >= 8:
            for label, value, color, bold in _stat_rows(lv): L.append(_row(label, value, color, bold))
        else:
            L.append(_row('Анализ на ЕКГ', 'събирам образец на удара ...' if (lv and u.conn_ok) else ('чакам сензора' if lv else 'няма (липсва numpy)'), DIM))
        ev = [(hh, txt, R if k in _BAD else (G if k in _CALM else Y)) for hh, txt, k in list(u.ui_events)[-6:]]
        return self._tail(L, ev, ['Movesense: връзката още не е проверена на истински сензор; числата са ориентир.'])

    def board_both(self):
        """Екран 3: двата сензора един до друг."""
        u = self.ms; a = self.live; b = u.live; L = self._head('Polar H10 и Movesense MD - сравнение')
        L.append(_line3('├', '┬', '┬', '┤'))
        L.append(_row3('', 'Polar H10', 'Movesense MD', G, G, True))
        L.append(_line3('├', '┼', '┼', '┤'))
        L.append(_row3('Връзка', self.conn, u.conn, G if self.conn_ok else Y, G if u.conn_ok else Y))
        ra = _stat_rows(a) if (a and a.valid() >= 8) else []; rb = _stat_rows(b) if (b and b.valid() >= 8) else []
        da = {r[0]: r for r in ra}; db = {r[0]: r for r in rb}
        for label in [r[0] for r in (ra or rb)]:
            x = da.get(label); y = db.get(label)
            L.append(_row3(label, x[1] if x else '-', y[1] if y else '-', x[2] if x else DIM, y[2] if y else DIM, bool((x or y)[3])))
        if not (ra or rb): L.append(_row3('Анализ на ЕКГ', 'събирам ...', 'събирам ...', DIM, DIM))
        if ra and rb:
            d = a.pct_total() - b.pct_total()
            L.append(_line3('├', '┴', '┴', '┤'))
            L.append(_full('Разлика в товара (H10 - Movesense): %s %%   слаби удари: %d срещу %d' % (('%+.1f' % (d if abs(d) >= 0.05 else 0.0)).replace('.', ',').replace('+0,0', '0,0'), a.total['W'], b.total['W']), Y if abs(d) >= 1 else G, True))
        ev = list(self.ui_events)[-3:] + [(hh, 'MOVESENSE: ' + txt, R if k in _BAD else (G if k in _CALM else Y)) for hh, txt, k in list(u.ui_events)[-3:]]
        return self._tail(L, ev, ['Всеки сензор брои сам; обединяването по удари е следващата стъпка.'])

    def status(self):
        if self.tty:
            return self.board()
        if self.live and self.samples:
            return ('\r%5.0f сек  пулс %3s  | %s      '
                    % (time.time() - self.t0, self.last_hr if self.last_hr is not None else '-', self.live.status()))
        n, early = self.lab.last_minute()
        pct = (100.0 * early / n) if n else 0
        flag = '  БИГЕМИНИЯ' if self.lab.in_bigeminy() else ''
        return ('\r%5.0f сек  пулс %3s  удари %d  ранни общо: %d  за последната минута: %d от %d (%.0f%%)%s      '
                % (time.time() - self.t0, self.last_hr if self.last_hr is not None else '-', self.beats,
                   self.lab.total['ранен'], early, n, pct, flag))

    def close(self):
        self.flush()
        self.rr_f.close()
        if self.ecg_f:
            self.ecg_f.close()
        if self.beat_f:
            self.beat_f.close(); self.ev_f.close()
        say = self.say
        dur = time.time() - self.t0
        say('')
        say('Край. %d удара за %.0f сек; ЕКГ проби: %d.' % (self.beats, dur, self.samples))
        if self.gaps:
            if self.lost_at: self.gap_sec += time.time() - self.lost_at
            say('Прекъсвания на връзката: %d, общо %d мин %02d сек без запис; файлове с ЕКГ: %d.' % ((self.gaps,) + divmod(int(self.gap_sec), 60) + (self.files,)))
        tot = self.lab.total
        valid = self.beats - tot['шум']
        if valid > 0:
            early = tot['ранен']
            say('Ранни (извънредни) удари: %d от %d = %.1f%%.' % (early, valid, 100.0 * early / valid))
            if tot['втори кратък']:
                say('От тях %d са последвани веднага от втори къс интервал (вмъкнат удар или двойка - вижда се на ЕКГ).' % tot['втори кратък'])
            say('Удари в бигеминия (редуване поне 3 пъти): %d = %.1f%%.' % (min(self.lab.bigeminy_beats, valid), 100.0 * min(self.lab.bigeminy_beats, valid) / valid))
            ok = [r for r in self.rrs if 250 <= r <= 3000]
            if ok:
                say('Интервали: медиана %d ms (%.0f/мин), най-къс %d, най-дълъг %d.'
                    % (statistics.median(ok), 60000.0 / statistics.median(ok), min(ok), max(ok)))
        else:
            say('Няма получени удари. Провери: коланът е на гърдите, електродите са влажни, телефонът не държи връзката.')
        if self.live and self.samples:
            say('')
            try:
                lines = self.live.summary()
            except Exception as e:
                lines = ['Справката по ЕКГ не се получи (%s); файловете са записани.' % e]
            for line in lines:
                say(line)
            say('(Броенето по ЕКГ е по-точното; горните числа са само по интервалите.)')
            say('Файл с ударите по ЕКГ: %s' % self.beat_path)
            say('Файл със събитията:    %s' % self.ev_path)
        if self.acc_ok and self.live and self.live.total['W']:
            say('Слаби удари по време на движение: %d от %d; отхвърлени при сътресение: %d.' % (self.live.w_motion, self.live.total['W'], self.live.w_blocked))
        pl = self.pose_lines()
        if pl:
            say('')
            say('Товар и бигеминия по поза (по акселерометъра на колана):')
            for p, mins, bur, bg in pl:
                say('  %-13s %4.0f мин   товар %5.1f %%   в бигеминия %5.1f %% от времето' % (p, mins, bur, bg))
        if self.acc_f:
            try: self.acc_f.close()
            except Exception: pass
        if self.ms is not None:
            try:
                self.ms.close()
                if self.ms.live and self.ms.samples:
                    say(''); say('MOVESENSE MD (втори сензор, брои отделно):')
                    for line in self.ms.live.summary(): say(line)
                    say('Файловете му са в: %s' % getattr(self.ms, 'dir', self.out))
            except Exception as e:
                say('Справката за Movesense не се получи (%s).' % e)
        say('Файл с ударите: %s' % self.rr_path)
        if self.ecg_path:
            say('Файл с ЕКГ:     %s' % self.ecg_path)


async def run_device(args, rec, say):
    """Свързва се с колана и записва. При загуба на връзката чака колана да се появи пак и продължава сам,
    докато не се спре с Ctrl-C (или изтече --seconds)."""
    from bleak import BleakScanner, BleakClient
    from bleakheart import HeartRate, PolarMeasurementData
    first = True; hinted = False; wait_from = None

    def time_up():
        return bool(args.seconds and time.time() - rec.t0 >= args.seconds)

    say('Програма за Polar H10, ' + VERSION_TXT)
    say('Търся Polar H10 ...')
    scan_lock = ms_task = None
    if rec.ms is not None:                                  # втори сензор: върви отделно и не пречи на колана
        import movesense_source
        scan_lock = asyncio.Lock()
        ms_task = asyncio.ensure_future(movesense_source.run(rec.ms, scan_lock, time_up, getattr(args, 'movesense_name', None)))

    async def find_h10():
        f = BleakScanner.find_device_by_filter(
            lambda d, adv: bool(d.name and 'polar h10' in d.name.lower()) and (not args.name or args.name.lower() in d.name.lower()), timeout=15.0)
        if scan_lock is None: return await f
        async with scan_lock: return await f
    while not time_up():
        try:
            # търсенето върви на заден план, а таблото се рисува веднага и всяка секунда (екранът не стои празен)
            scan = asyncio.ensure_future(find_h10())
            t_scan = time.time()
            while not scan.done():
                if rec.tty:
                    if not rec.conn_ok:
                        w = int(time.time() - (wait_from or t_scan))
                        rec.conn = 'търся колана ... %d сек' % w if wait_from is None else 'чакам колана ... %d мин %02d сек без връзка' % divmod(w, 60)
                    rec.poll_keys()
                    sys.stdout.write(rec.status()); sys.stdout.flush()
                await asyncio.sleep(0.5)
            dev = scan.result()
        except Exception as e:
            dev = None
            if not hinted:
                say('Bluetooth не отговаря (%s). Провери дали е включен; чакам.' % e)
        if dev is None:
            if not hinted:
                hinted = True
                say('Не намирам колана. Сложи го на гърдите с влажни електроди (включва се от контакта с кожата) и затвори приложението Polar на телефона.')
                say('Ако macOS попита за Bluetooth достъп на Terminal - разреши го. Чакам колана и тръгвам сам, щом се появи (Ctrl-C за край).')
            if wait_from is None:
                wait_from = time.time()
            rec.conn_ok = False; rec.conn = 'чакам колана ... %d мин %02d сек без връзка' % divmod(int(time.time() - wait_from), 60)
            sys.stdout.write(rec.status() if rec.tty else '\r  ' + rec.conn + '      '); sys.stdout.flush()
            if rec.ms is None:
                await asyncio.sleep(4)
            else:                                           # с втори сензор екранът продължава да се обновява и клавишите работят
                for _ in range(8):
                    await asyncio.sleep(0.5); rec.poll_keys()
                    if rec.tty: sys.stdout.write(rec.status()); sys.stdout.flush()
            continue
        lost = asyncio.Event(); streamed = False
        if rec.tty:
            rec.conn = 'намерен (%s) - свързвам се ...' % dev.name
            sys.stdout.write(rec.status()); sys.stdout.flush()
        try:
            async with BleakClient(dev, disconnected_callback=lambda c: lost.set()) as client:
                hr_q, ecg_q, acc_q = asyncio.Queue(), asyncio.Queue(), asyncio.Queue()
                hr = HeartRate(client, queue=hr_q, instant_rate=True, unpack=True)
                await hr.start_notify()
                pmd = None
                if not args.no_ecg:
                    try: pmd = PolarMeasurementData(client, ecg_queue=ecg_q, acc_queue=acc_q)
                    except TypeError: pmd = PolarMeasurementData(client, ecg_queue=ecg_q); args.no_acc = True   # стара библиотека без акселерометър
                    err, msg, _ = await pmd.start_streaming('ECG')
                    if err:
                        say('ЕКГ потокът не тръгна (%s); продължавам само с интервалите.' % msg)
                        pmd = None
                    acc_on = False
                    if pmd and not getattr(args, 'no_acc', False):
                        try:                                 # акселерометър (поза, движение); ако не тръгне, ЕКГ продължава без него
                            err2, _, _ = await asyncio.wait_for(pmd.start_streaming('ACC', RANGE=2, SAMPLE_RATE=25), 8)
                            acc_on = not err2
                        except Exception:
                            acc_on = False
                rec.conn_ok = True; rec.conn = 'има (%s)' % dev.name
                if first:
                    say('\nНамерен: %s' % dev.name)
                    say('Записвам в %s' % os.path.dirname(rec.rr_path))
                    say('Спиране: Ctrl-C. При загуба на връзката чакам и продължавам сам.')
                else:
                    rec.reconnected()
                first = False; hinted = True; wait_from = None; streamed = True
                last = time.time(); last_data = time.time()
                try:
                    while not lost.is_set() and not time_up():
                        got = False
                        while not hr_q.empty():
                            rec.on_hr(hr_q.get_nowait()); got = True
                        while not ecg_q.empty():
                            rec.on_ecg(ecg_q.get_nowait()); got = True
                        while not acc_q.empty():
                            rec.on_acc(acc_q.get_nowait())
                        if got:
                            last_data = time.time()
                        elif time.time() - last_data > 20:       # свързан, но без данни (колан без контакт с кожата)
                            break
                        if time.time() - last >= 1.0 or rec.poll_keys():
                            rec.flush()
                            sys.stdout.write(rec.status()); sys.stdout.flush()
                            last = time.time()
                        if not got:
                            await asyncio.sleep(0.05)
                finally:
                    try:
                        if pmd:
                            await pmd.stop_streaming('ECG')
                            if acc_on: await pmd.stop_streaming('ACC')
                        await hr.stop_notify()
                    except Exception:
                        pass
        except (asyncio.CancelledError, KeyboardInterrupt):
            raise
        except Exception as e:
            if first and not hinted:
                say('Свързването не стана (%s); опитвам пак.' % e)
        if time_up():
            break
        if streamed:
            rec.lost()
            wait_from = time.time()
        await asyncio.sleep(3)
    if ms_task is not None:
        ms_task.cancel()
        try: await ms_task
        except BaseException: pass
    return 0


async def run_simulated(args, rec, say):
    """Изкуствен сигнал: 40 сек нормален ритъм, 30 сек бигеминия, пак нормален."""
    say('Проба без колан (изкуствен сигнал).')
    t = time.time()
    total = args.seconds or 100
    elapsed = 0.0
    k = 0
    while elapsed < total:
        big = 40 <= elapsed < 70
        if big:
            rr = 520 if k % 2 == 0 else 1180
        else:
            rr = 880 + 25 * math.sin(k / 3.0)
        k += 1
        elapsed += rr / 1000.0
        rec.on_hr(('HR', int((t + elapsed) * 1e9), (round(60000 / rr), rr), None))
        n = int(ECG_HZ * rr / 1000.0)
        rec.on_ecg(('ECG', int((t + elapsed) * 1e9), [int(900 * math.exp(-((i - n + 5) ** 2) / 4.0)) for i in range(n)]))
    sys.stdout.write(rec.status() + '\n')
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description='Запис на живо от Polar H10 през Bluetooth.')
    ap.add_argument('--out', default=DEFAULT_OUT, help='папка за файловете')
    ap.add_argument('--seconds', type=float, default=0, help='спира след толкова секунди')
    ap.add_argument('--no-ecg', action='store_true', help='без ЕКГ сигнала, само интервалите')
    ap.add_argument('--name', help='част от името на колана, ако наоколо има няколко')
    ap.add_argument('--simulate', action='store_true', help='проба без колан')
    ap.add_argument('--no-acc', action='store_true', help='без акселерометър (без поза и движение)')
    ap.add_argument('--plain', action='store_true', help='без табло: по един ред, както преди')
    ap.add_argument('--movesense', action='store_true', help='търси и втори сензор Movesense MD (същото става с файл movesense_on.txt до програмата)')
    ap.add_argument('--movesense-name', help='част от името на сензора Movesense, ако наоколо има няколко')
    args = ap.parse_args(argv)
    if args.simulate and args.out == DEFAULT_OUT:          # пробата с изкуствен сигнал не бива да оставя файлове при истинските записи
        import tempfile
        args.out = tempfile.mkdtemp(prefix='polar_h10_proba_')
    rec = Recorder(args.out, with_ecg=not args.no_ecg)
    rec.tty = bool(sys.stdout.isatty() and not args.plain and not args.simulate)
    code = 1; term = None
    if (args.movesense or os.path.exists(os.path.join(HERE, 'movesense_on.txt'))) and not args.simulate and not args.no_ecg:
        try:
            import movesense_source
            rec.ms = movesense_source.Unit(args.out)
        except Exception as e:
            print('Movesense няма да се търси (%s).' % e)
        if rec.ms is not None and rec.tty and os.name != 'nt':   # клавишите 1/2/3 да се четат без Enter
            try:
                import termios, tty
                term = (sys.stdin.fileno(), termios.tcgetattr(sys.stdin.fileno())); tty.setcbreak(term[0])
            except Exception:
                term = None

    def say(msg=''):
        if rec.tty:                                         # в таблото съобщенията отиват в списъка със събития
            m = str(msg).strip()
            if m: rec.ui_events.append((dt.datetime.now().strftime('%H:%M:%S'), m, C))
        else:
            print(msg)
    try:
        if rec.tty:
            sys.stdout.write('\x1b[8;34;82t\x1b[?1049h\x1b[?25l\x1b[40m\x1b[2J'); sys.stdout.write(rec.status()); sys.stdout.flush()   # прозорец 34 x 82, отделен екран, без курсор
        code = asyncio.run((run_simulated if args.simulate else run_device)(args, rec, say))
    except KeyboardInterrupt:
        code = 0
    except ImportError as e:
        print('Липсва библиотека (%s). Пусни: python3 -m pip install bleak bleakheart' % e.name)
        code = 3
    finally:
        if term is not None:
            try:
                import termios
                termios.tcsetattr(term[0], termios.TCSADRAIN, term[1])
            except Exception:
                pass
        if rec.tty:
            sys.stdout.write('\x1b[0m\x1b[?25h\x1b[?1049l'); sys.stdout.flush()            # връща обикновения екран за справката
        rec.close()
    return code


if __name__ == '__main__':
    sys.exit(main())
