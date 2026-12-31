#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""PDF доклад за лекаря от записите на Polar H10 (PolarH10_ecg_*.csv): справка в реда на холтера,
отрязъци по 10 сек около събитията (около 25 mm/s) и ЦЯЛАТА ЕКГ, ред по ред (по 60 сек на ред),
с отбелязан всеки камерен (червено) и надкамерен (оранжево) извънреден удар.

    python3 ecg_report.py                 # последният запис (съседни файлове с прекъсване до 30 мин се събират)
    python3 ecg_report.py ФАЙЛ1 ФАЙЛ2 ... # точно тези файлове
    python3 ecg_report.py --name "Име, възраст" --note "лекарства и др."

Ударите се броят със същия алгоритъм като на живо (ecg_live.LiveECG). Едно отвеждане, 130 Hz.
Помощен документ за преглед от лекар; не е медицинско изделие и не е диагноза.
"""
import argparse, csv, datetime as dt, glob, os, re, sys
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from ecg_live import LiveECG, holter_table, movavg, HZ

_OWN = os.path.normpath(os.path.join(HERE, '..', '..', 'сърце_вени', 'O2Ring', 'PolarH10'))
DEFAULT_DIR = os.environ.get('POLAR_H10_OUT') or (_OWN if os.path.isdir(_OWN) else os.path.join(HERE, 'recordings'))
RED, ORANGE, INK, GRID = '#c0392b', '#e08e0b', '#1f3a5f', '#e6b8b8'


def load(path):
    first = last = None; v = []
    with open(path, encoding='utf-8') as f:
        r = csv.reader(f); next(r, None)
        for row in r:
            if len(row) < 2: continue
            try: v.append(float(row[1]))
            except ValueError: continue
            if first is None: first = row[0]
            last = row[0]
    if len(v) < HZ * 20: return None
    end = dt.datetime.strptime(last, '%Y-%m-%d %H:%M:%S.%f')
    return end - dt.timedelta(seconds=(len(v) - 1) / HZ), np.asarray(v)


def pick_files(folder):
    """Последният запис: съседни файлове с прекъсване до 30 минути."""
    files = [f for f in sorted(glob.glob(os.path.join(folder, '**', 'PolarH10_ecg_*.csv'), recursive=True)) if '_to_delete' not in f]   # и в подпапките записи/ГГГГ-ММ-ДД
    segs = []
    for f in files:
        got = load(f)
        if got: segs.append((f, got[0], got[1]))
    if not segs: return []
    group = [segs[-1]]
    for s in reversed(segs[:-1]):
        end = s[1] + dt.timedelta(seconds=len(s[2]) / HZ)
        if (group[0][1] - end).total_seconds() <= 1800: group.insert(0, s)
        else: break
    return group


def analyse(segs):
    """Пуска алгоритъма върху всички части подред (както на живо, с прекъсване между частите)."""
    L = LiveECG(); parts = []; ev = []
    L.on_event = lambda t, k, d: ev.append((dt.datetime.fromtimestamp(t), k, d))
    for n, (f, start, x) in enumerate(segs):
        if n: L.gap()
        t0 = start.timestamp(); nb0 = len(L.beats)
        try: L.use_motion_file(f, start, t0)                 # движение от акселерометъра, ако има файл
        except Exception: pass
        for i in range(0, len(x), 73):
            ch = x[i:i + 73]; L.feed(ch, t0 + (i + len(ch) - 1) / HZ)
        beats = [(b[0] - t0, b[1], b[2]) for b in L.beats[nb0:]]      # секунди от началото на частта
        parts.append(dict(file=os.path.basename(f), start=start, x=x, hp=x - movavg(x, int(0.6 * HZ)), beats=beats))
    return L, parts, ev


def strips(parts, ev_all, maxn=18):
    """Избира отрязъци по 10 сек: първо серии и тахикардии, после бигеминия, двойки, паузи, после единични."""
    rank = {'продължителна камерна тахикардия': 0, 'камерна тахикардия': 0, 'ускорен камерен ритъм': 0, 'камерна поредица': 1, 'пауза': 1,
            'надкамерна поредица': 2, 'бигеминия': 2, 'тригеминия': 3, 'двойка': 3, 'изпуснат удар': 3, 'неравен ритъм': 3, 'надкамерна двойка': 4}
    cand = [(rank[k], t, k) for t, k, d in ev_all if k in rank]
    for p in parts:                                                 # единични камерни, през равни разстояния
        w = [b[0] for b in p['beats'] if b[2] == 'W']
        for t in w[::max(1, len(w) // 12)]: cand.append((5, p['start'] + dt.timedelta(seconds=t), 'камерен извънреден удар'))
    out = []
    for r, t, k in sorted(cand, key=lambda c: (c[0], c[1])):
        if any(abs((t - o[0]).total_seconds()) < 9 for o in out): continue
        out.append((t, k))
        if len(out) >= maxn: break
    return sorted(out)


def draw_trace(ax, p, a, b, lw=0.7, marks=True, ylim=None):
    """Чертае ЕКГ на частта p от секунда a до b; връща нищо."""
    i0 = max(0, int(a * HZ)); i1 = min(len(p['hp']), int(b * HZ))
    if i1 - i0 < 2: return
    seg = p['hp'][i0:i1] / 1000.0
    ax.plot(np.arange(i0, i1) / HZ - a, seg, lw=lw, color=INK, rasterized=(b - a) > 30)
    if marks:
        top = (ylim[1] if ylim else float(np.percentile(seg, 99.8)) + 0.3) - 0.12
        for t, rr, lab in p['beats']:
            if a <= t < b and lab in ('W', 'S'):
                ax.plot(t - a, top, marker='v', color=RED if lab == 'W' else ORANGE, ms=5 if (b - a) <= 30 else 3, lw=0)


def make_pdf(segs, out, name='', note=''):
    import matplotlib; matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    from matplotlib.backends.backend_pdf import PdfPages
    plt.rcParams['font.family'] = 'DejaVu Sans'
    L, parts, ev = analyse(segs)
    start = parts[0]['start']; end = parts[-1]['start'] + dt.timedelta(seconds=len(parts[-1]['x']) / HZ)
    ts = [p['start'] + dt.timedelta(seconds=b[0]) for p in parts for b in p['beats']]
    rr = [b[1] for p in parts for b in p['beats']]; lab = [b[2] for p in parts for b in p['beats']]
    rec_s = sum(len(p['x']) for p in parts) / HZ
    noise_s = L.noise_ms / 1000.0; good_s = max(1.0, rec_s - noise_s)          # времето с лош сигнал не влиза в сметките
    rows, nums = holter_table(ts, rr, lab, good_s, (L.ront, L.cpl_n) if getattr(L, 'cpl_n', 0) else None)
    if noise_s > 30: rows.insert(1, ('Лош сигнал (не е ЕКГ, не се брои)', '%d мин от общо %d мин запис' % (round(noise_s / 60), round(rec_s / 60))))
    if L.iv:
        rows += [('QT / QTc на нормалния удар (ориентир)', 'QT %d; QTc %d (Fridericia) / %d (Bazett); най-висок %d ms' % (L.iv['qt'], L.iv['qtc_fridericia'], L.iv['qtc_bazett'], L.iv_max['qtc_fridericia'] if L.iv_max else L.iv['qtc_fridericia'])),
                 ('PR / ширина на QRS (ориентир)', '%s / %d ms' % (('%d ms' % L.iv['pr']) if L.iv['pr'] else '–', L.iv['qrs']))]
    rows.insert(1, ('Части на записа / прекъсвания', '%d / %d (общо без запис %d мин)' % (len(parts), len(parts) - 1, round(((end - start).total_seconds() - rec_s) / 60))))
    hours = {}
    for t, l in zip(ts, lab):
        if l == 'X': continue
        h = hours.setdefault(t.strftime('%d.%m %H:00'), [0, 0]); h[0] += 1; h[1] += (l == 'W')
    A4 = (11.69, 8.27)
    title = 'ЕКГ запис с Polar H10   %s – %s' % (start.strftime('%d.%m.%Y %H:%M'), end.strftime('%d.%m.%Y %H:%M' if end.date() != start.date() else '%H:%M'))
    foot = 'Polar H10, едно отвеждане (гръден колан), 130 Hz. Автоматично броене, помощен документ за преглед от лекар – не е медицинско изделие и не е диагноза.'
    with PdfPages(out) as pdf:
        # ---- стр. 1: справка
        fig = plt.figure(figsize=A4); fig.text(0.05, 0.94, title, fontsize=15, weight='bold')
        fig.text(0.05, 0.905, ('Пациент: %s' % name) if name else 'Пациент: ____________________', fontsize=10)
        if note: fig.text(0.05, 0.88, note, fontsize=9)
        ax = fig.add_axes([0.04, 0.08, 0.60, 0.78]); ax.axis('off')
        short = {'R върху T (R-on-T): под 350 ms, QT не е измерен': 'R върху T (R-on-T), под 350 ms',
                 'Изпуснати удари (пауза колкото два интервала)': 'Изпуснати удари (пауза = два интервала)',
                 'Неравен ритъм без извънредни удари (съмнение за предсърдно мъждене)': 'Неравен ритъм (съмнение за мъждене)',
                 'Променливост на нормалните интервали (SDNN / RMSSD)': 'Променливост SDNN / RMSSD'}
        tb = ax.table(cellText=[[short.get(a, a), b] for a, b in rows], colLabels=['Показател (в реда на холтера)', 'Стойност'], loc='upper left', cellLoc='left', colWidths=[0.44, 0.56])
        tb.auto_set_font_size(False); tb.set_fontsize(7.2); tb.scale(1, 1.22)
        for (r, c), cell in tb.get_celld().items():
            cell.set_edgecolor('#bbbbbb'); cell.set_linewidth(0.4)
            if r == 0: cell.set_facecolor('#e8eef5'); cell.set_text_props(weight='bold')
            if rows and r >= 1 and rows[r - 1][0].startswith('Камерни екстрасистоли'): cell.set_text_props(weight='bold')
        ax2 = fig.add_axes([0.66, 0.50, 0.30, 0.36]); hk = list(hours)
        ax2.bar(range(len(hk)), [100.0 * hours[k][1] / max(1, hours[k][0]) for k in hk], color=RED)
        ax2.set_xticks(range(len(hk))); ax2.set_xticklabels([k[6:] for k in hk], rotation=60, fontsize=7); ax2.tick_params(axis='y', labelsize=7)
        ax2.set_title('Товар по часове, % от ударите', fontsize=9); ax2.grid(axis='y', alpha=.3)
        ax3 = fig.add_axes([0.66, 0.08, 0.30, 0.34]); ax3.axis('off')
        evs = [e for e in ev if e[1] != 'двойка' or True][:22]
        txt = 'Събития с час (първите %d от %d)\n\n' % (len(evs), len(ev)) + '\n'.join('%s  %s' % (t.strftime('%H:%M:%S'), k) for t, k, d in evs) if ev else 'Събития: няма'
        ax3.text(0, 1, txt, va='top', fontsize=7.5, linespacing=1.45)
        fig.text(0.05, 0.03, foot, fontsize=7, color='#555555')
        try:
            from ecg_live import ABBR
            fig.text(0.05, 0.012, ABBR, fontsize=6.2, color='#555555')
        except Exception:
            pass
        pdf.savefig(fig); plt.close(fig)
        # ---- отрязъци около събитията, 10 сек на ред (около 25 mm/s)
        st = strips(parts, ev)
        for pg in range(0, len(st), 6):
            fig, axes = plt.subplots(6, 1, figsize=A4); fig.subplots_adjust(left=0.05, right=0.98, top=0.92, bottom=0.07, hspace=0.55)
            fig.text(0.05, 0.965, title + '   –   отрязъци около събитията', fontsize=9, weight='bold')
            fig.text(0.05, 0.945, '10 сек на ред (около 25 mm/s), мрежа 0,2 сек и 0,5 mV; червен триъгълник = камерен извънреден удар, оранжев = надкамерен', fontsize=7.5)
            for ax, item in zip(axes, st[pg:pg + 6] + [None] * 6):
                if item is None: ax.axis('off'); continue
                t, k = item
                p = max((q for q in parts if q['start'] <= t), key=lambda q: q['start'], default=parts[0])
                c = (t - p['start']).total_seconds(); a = max(0.0, min(c - 5, len(p['x']) / HZ - 10))
                ax.set_xticks(np.arange(0, 10.01, 0.2), minor=True); ax.set_yticks(np.arange(-2, 2.01, 0.5))
                ax.grid(which='both', color=GRID, lw=0.3); ax.grid(which='major', color=GRID, lw=0.6)
                draw_trace(ax, p, a, a + 10, lw=0.8, ylim=(-1.5, 1.5)); ax.set_xlim(0, 10); ax.set_ylim(-1.5, 1.5); ax.set_xticks(range(0, 11))
                ax.tick_params(labelsize=6); ax.set_ylabel('mV', fontsize=6)
                ax.set_title('%s   %s' % ((p['start'] + dt.timedelta(seconds=a)).strftime('%d.%m %H:%M:%S'), k), fontsize=8, loc='left')
            fig.text(0.05, 0.03, foot, fontsize=7, color='#555555'); pdf.savefig(fig); plt.close(fig)
        # ---- цялата ЕКГ: 60 сек на ред, 20 реда на страница
        lines = []
        for p in parts:
            for a in np.arange(0, len(p['x']) / HZ, 60.0): lines.append((p, float(a)))
        PER = 20
        for pg in range(0, len(lines), PER):
            fig = plt.figure(figsize=A4)
            fig.text(0.05, 0.965, title + '   –   цялата ЕКГ (60 сек на ред), стр. %d от %d' % (pg // PER + 1, (len(lines) + PER - 1) // PER), fontsize=9, weight='bold')
            for n, (p, a) in enumerate(lines[pg:pg + PER]):
                ax = fig.add_axes([0.075, 0.94 - (n + 1) * 0.0445, 0.905, 0.0425]); ax.set_xlim(0, 60); ax.set_ylim(-1.3, 1.3); ax.axis('off')
                for xg in range(0, 61, 10): ax.axvline(xg, color='#dddddd', lw=0.4)
                draw_trace(ax, p, a, a + 60, lw=0.35, ylim=(-1.3, 1.3))
                fig.text(0.008, 0.94 - (n + 1) * 0.0445 + 0.016, (p['start'] + dt.timedelta(seconds=a)).strftime('%H:%M:%S'), fontsize=6.5)
            fig.text(0.05, 0.022, foot + '  Вертикалните линии са през 10 сек.', fontsize=6.5, color='#555555'); pdf.savefig(fig, dpi=200); plt.close(fig)
    return dict(out=out, rows=rows, nums=nums, parts=len(parts), strips=len(st), lines=len(lines), events=len(ev))


def main():
    ap = argparse.ArgumentParser(description='PDF доклад за лекаря от записите на Polar H10.')
    ap.add_argument('files', nargs='*'); ap.add_argument('--dir', default=DEFAULT_DIR)
    ap.add_argument('--name', default=''); ap.add_argument('--note', default=''); ap.add_argument('--out')
    a = ap.parse_args()
    for k, fn in (('name', 'report_name.txt'), ('note', 'report_note.txt')):      # местни файлове с име и бележка (не се качват)
        p = os.path.join(HERE, fn)
        if not getattr(a, k) and os.path.exists(p): setattr(a, k, open(p, encoding='utf-8').read().strip())
    if a.files:
        segs = []
        for f in sorted(a.files):
            got = load(f)
            if got: segs.append((f, got[0], got[1]))
    else:
        segs = pick_files(a.dir)
    if not segs:
        print('Няма записи с ЕКГ в', a.dir); return 1
    rep_dir = os.path.join(a.dir if not a.files else os.path.dirname(segs[0][0]), 'доклади'); os.makedirs(rep_dir, exist_ok=True)
    out = a.out or os.path.join(rep_dir, 'EKG_doklad_%s.pdf' % segs[0][1].strftime('%Y-%m-%d_%H%M'))
    r = make_pdf(segs, out, a.name, a.note)
    print('PDF: %s' % out)
    print('части %d, отрязъци %d, редове с пълна ЕКГ %d, събития %d' % (r['parts'], r['strips'], r['lines'], r['events']))
    for x, y in r['rows']: print('  %-48s %s' % (x + ':', y))
    return 0


if __name__ == '__main__':
    sys.exit(main())
