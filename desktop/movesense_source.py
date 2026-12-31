# -*- coding: utf-8 -*-
"""Movesense MD като втори източник на ЕКГ за програмата на компютъра (до колана Polar H10).

ВНИМАНИЕ: НЕ Е ПРОБВАНО НА ИСТИНСКИ СЕНЗОР. Частта, която разчита пакетите и смята, е проверена със симулиран
сензор (movesense_test.py); самото свързване по Bluetooth е писано по документацията и тепърва ще се проверява.

Сензорът има собствено броене (собствен LiveECG) и собствени файлове, така че Polar H10 не се променя от него:
  Movesense_ecg_*.csv     ЕКГ, преизчислен към 130 Hz, в микроволти - същият вид като PolarH10_ecg_*.csv
  Movesense_raw200_*.csv  суровият сигнал на 200 Hz, в микроволти (за по-късно обучение на по-висока честота)
  Movesense_beats_*.csv, Movesense_events_*.csv, Movesense_acc_*.csv
"""
import asyncio, collections, csv, datetime as dt, os, time
import numpy as np
import movesense_gsp as G

try:
    from ecg_live import LiveECG
except Exception:                                           # без numpy няма анализ
    LiveECG = None

NAMES = {'N': 'нормален', 'W': 'слаб', 'S': 'ранен с обичайна форма', 'X': 'неясен'}


def _ts(epoch):
    return dt.datetime.fromtimestamp(epoch).strftime('%Y-%m-%d %H:%M:%S.%f')[:-3]


class Unit:
    """Състоянието на един сензор Movesense: връзка, батерия, броене и файлове."""

    def __init__(self, out, on_event=None):
        self.out = out; self.on_event = on_event or (lambda *a: None)
        self.conn = 'търся сензора ...'; self.conn_ok = False; self.name = ''; self.battery = None; self.info = ''
        self.live = None; self.dec = G.Decoder(); self.st = G.EcgStream()
        self.f = {}; self.w = {}; self.gaps = 0; self.samples = 0; self.t0 = None; self.last_data = None
        self.ui_events = collections.deque(maxlen=9); self.move = None; self.acc_ok = False; self.acc_rate = None
        self._acc_buf = []; self._acc_t = None

    # ---- файлове ----
    def _open(self):
        self.close()
        stamp = dt.datetime.now().strftime('%Y%m%d_%H%M%S')
        day = os.path.join(self.out, 'записи', '%s-%s-%s' % (stamp[:4], stamp[4:6], stamp[6:8])); os.makedirs(day, exist_ok=True)
        for key, name, head in (('ecg', 'ecg', ['time', 'ecg_uV']), ('raw', 'raw%d' % G.ECG_RATE, ['time', 'ecg_uV']),
                                ('beat', 'beats', ['time', 'rr_ms', 'beat', 'similarity']), ('ev', 'events', ['time', 'event', 'detail']),
                                ('acc', 'acc', ['time', 'x_mg', 'y_mg', 'z_mg', 'move_sd_mg'])):
            p = os.path.join(day, 'Movesense_%s_%s.csv' % (name, stamp))
            self.f[key] = open(p, 'w', newline='', encoding='utf-8'); self.w[key] = csv.writer(self.f[key]); self.w[key].writerow(head)
        self.dir = day

    def close(self):
        for f in self.f.values():
            try: f.close()
            except Exception: pass
        self.f = {}; self.w = {}

    def flush(self):
        for f in self.f.values():
            try: f.flush()
            except Exception: pass

    # ---- връзка ----
    def _event(self, t, kind, detail=''):
        if 'ev' in self.w: self.w['ev'].writerow([_ts(t), kind, detail])
        self.ui_events.append((dt.datetime.fromtimestamp(t).strftime('%H:%M:%S'), kind.upper() + ((' - ' + detail) if detail else ''), kind))
        self.on_event(t, kind, detail)

    def connected(self, name):
        """Нова връзка: нов комплект файлове и ново броене (всеки файл с ЕКГ е непрекъснат)."""
        self.name = name or 'Movesense'; self.conn_ok = True; self.conn = 'има (%s)' % self.name
        self.dec = G.Decoder(); self.st = G.EcgStream(); self._open()
        if self.live is None and LiveECG: self.live = LiveECG(on_event=self._event)
        elif self.live is not None: self.live.gap()
        if self.t0 is None: self.t0 = time.time()

    def lost(self, why='няма връзка'):
        if self.conn_ok: self.gaps += 1
        self.conn_ok = False; self.conn = why; self.flush()

    # ---- данни ----
    def on_notify(self, data, t_arrival):
        """Едно известие от сензора. Връща събитията от протокола (за отговорите на командите)."""
        evs = self.dec.feed(data)
        for ev in evs:
            if ev[0] == 'ecg': self._ecg(ev[1], ev[2], t_arrival)
            elif ev[0] == 'acc': self._acc(ev[1], ev[2], t_arrival)
            elif ev[0] == 'hello': self.info = ', '.join(ev[1][:5])
        return evs

    def _ecg(self, ts_ms, counts, t_arrival):
        uv, t_raw, out, t_last, gap = self.st.feed(ts_ms, counts, t_arrival)
        self.last_data = t_arrival; self.samples += len(uv)
        if 'raw' in self.w:
            n = len(uv)
            for i, v in enumerate(uv): self.w['raw'].writerow([_ts(t_raw - (n - 1 - i) / self.st.rate), int(round(v))])
        if not len(out): return
        if 'ecg' in self.w:
            n = len(out)
            for i, v in enumerate(out): self.w['ecg'].writerow([_ts(t_last - (n - 1 - i) / G.ENGINE_HZ), int(round(v))])
        if self.live is None: return
        try:
            if gap: self.live.gap()
            for bt, rr, lab, corr in self.live.feed(out, t_last):
                self.w['beat'].writerow([_ts(bt), int(round(rr)) if rr else '', NAMES[lab], '%.2f' % corr])
        except Exception as e:                              # анализът никога не бива да спира записа
            self.live = None; self.conn = 'анализът спря (%s); записът продължава' % e

    def _acc(self, ts_ms, a, t_arrival):
        """Движение: разсейването на големината на ускорението за една секунда (в mg), както при колана."""
        self.acc_ok = True
        for row in a:
            self._acc_buf.append(row)
        if self._acc_t is None: self._acc_t = t_arrival
        if t_arrival - self._acc_t >= 1.0 and len(self._acc_buf) >= 5:
            b = np.asarray(self._acc_buf); mag = np.sqrt((b * b).sum(axis=1)); sd = float(np.std(mag)); m = b.mean(axis=0)
            self.move = sd
            if 'acc' in self.w: self.w['acc'].writerow([_ts(t_arrival), int(round(m[0])), int(round(m[1])), int(round(m[2])), '%.1f' % sd])
            if self.live is not None:
                try: self.live.set_motion(t_arrival, sd)
                except Exception: pass
            self._acc_buf = []; self._acc_t = t_arrival


async def run(unit, scan_lock, done, name=None):
    """Търси сензора, свързва се и предава известията на unit. При загуба чака и опитва пак. Не хвърля грешки навън."""
    try:
        from bleak import BleakScanner, BleakClient
    except Exception as e:
        unit.lost('липсва библиотеката bleak (%s)' % e); return

    def match(d, adv):
        n = (d.name or getattr(adv, 'local_name', None) or '').lower()
        return n.startswith(G.NAME_PREFIX) and (not name or name.lower() in n)

    while not done():
        dev = None
        try:
            async with scan_lock:                           # никога две търсения едновременно (другото е за Polar H10)
                dev = await BleakScanner.find_device_by_filter(match, timeout=5.0)
        except Exception as e:
            unit.lost('Bluetooth не отговаря (%s)' % e)
        if dev is None:
            if not unit.conn_ok: unit.conn = 'не е намерен - търся пак на всеки 30 сек'
            for _ in range(60):
                if done(): return
                await asyncio.sleep(0.5)
            continue
        lost = asyncio.Event(); wait = 5
        try:
            async with BleakClient(dev, disconnected_callback=lambda c: lost.set()) as cl:
                q = asyncio.Queue()
                try:
                    await cl.start_notify(G.NOTIFY, lambda _, data: q.put_nowait((time.time(), bytes(data))))
                except Exception as e:
                    unit.lost('сензорът няма услугата за данни на живо (GSP) - трябва друг фърмуер (%s)' % e); wait = 120
                    raise
                unit.connected(dev.name)
                await cl.write_gatt_char(G.WRITE, G.cmd_hello(), response=True)
                acc_i = 0                                   # първо лекият поток (движение), после тежкият (ЕКГ) - иначе понякога няма отговор
                await cl.write_gatt_char(G.WRITE, G.cmd_subscribe(G.REF_ACC, G.acc_path(G.ACC_RATES[acc_i])), response=True)
                unit.acc_rate = G.ACC_RATES[acc_i]
                await cl.write_gatt_char(G.WRITE, G.cmd_subscribe(G.REF_ECG, G.ecg_path()), response=True)
                t_bat = 0.0; t_data = time.time(); t_flush = time.time()
                while not lost.is_set() and not done():
                    if time.time() - t_bat > 600:           # батерията: при свързване и на всеки 10 минути
                        t_bat = time.time()
                        try: unit.battery = int((await cl.read_gatt_char(G.BATTERY))[0])
                        except Exception: pass
                    try:
                        t, data = await asyncio.wait_for(q.get(), 1.0)
                    except asyncio.TimeoutError:
                        if time.time() - t_data > 20: break   # свързан, но без данни
                        continue
                    t_data = t
                    for ev in unit.on_notify(data, t):
                        if ev[0] != 'status' or ev[2] < 300: continue
                        if ev[1] == G.REF_ACC and acc_i + 1 < len(G.ACC_RATES):      # тази честота не се приема - следващата
                            acc_i += 1; unit.acc_rate = G.ACC_RATES[acc_i]
                            await cl.write_gatt_char(G.WRITE, G.cmd_subscribe(G.REF_ACC, G.acc_path(G.ACC_RATES[acc_i])), response=True)
                        elif ev[1] == G.REF_ECG:
                            unit.conn = 'сензорът отказа ЕКГ на %d Hz (код %d)' % (G.ECG_RATE, ev[2])
                    if time.time() - t_flush > 1.0:
                        unit.flush(); t_flush = time.time()
                try:
                    await cl.write_gatt_char(G.WRITE, G.cmd_unsubscribe(G.REF_ECG), response=True)
                    await cl.write_gatt_char(G.WRITE, G.cmd_unsubscribe(G.REF_ACC), response=True)
                except Exception:
                    pass
        except (asyncio.CancelledError, KeyboardInterrupt):
            raise
        except Exception as e:
            if wait < 100: unit.lost('връзката се разпадна (%s)' % e)
        else:
            unit.lost('няма връзка - чакам сензора')
        for _ in range(wait * 2):
            if done(): return
            await asyncio.sleep(0.5)
