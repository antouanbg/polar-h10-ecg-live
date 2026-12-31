# -*- coding: utf-8 -*-
"""Movesense MD: общата част за компютър и Android - разчитане на пакетите по GATT Sensor Data Protocol (GSP),
часовник и преизчисляване на сигнала към 130 Hz, за да го чете същото ядро (ecg_live.py) без промяна.

ВНИМАНИЕ: писано по документацията на производителя, НЕ Е ПРОБВАНО НА ИСТИНСКИ СЕНЗОР. Проверено е само със
симулирани пакети (movesense_test.py). Нещата, отбелязани с "да се провери", са предположения.

Протокол (movesense.com/docs/esw/gatt_sensordata_protocol):
  команда към сензора:  [код, референция, данни...]   0 = HELLO, 1 = SUBSCRIBE (път като UTF-8), 2 = UNSUBSCRIBE, 4 = GET
  от сензора:           [1, референция, uint16 статус, данни]      отговор на команда (200 = наред)
                        [2, референция, данни] / [3, референция, продължение]   данни от абонамент
  данните от /Meas/ECG/{честота}: uint32 време в ms от пускането на сензора, после проби int32 или int16
  (разпознава се само; броят на пакет се смята от дължината)
  данните от /Meas/Acc/{честота}: uint32 време, после тройки float32 x, y, z
"""
import struct
import numpy as np

SERVICE = '34802252-7185-4d5d-b431-630e7050e8f0'
WRITE = '34800001-7185-4d5d-b431-630e7050e8f0'
NOTIFY = '34800002-7185-4d5d-b431-630e7050e8f0'
BATTERY = '00002a19-0000-1000-8000-00805f9b34fb'
NAME_PREFIX = 'movesense'

CMD_HELLO, CMD_SUBSCRIBE, CMD_UNSUBSCRIBE, CMD_GET = 0, 1, 2, 4
RESP, DATA, DATA2 = 1, 2, 3
REF_HELLO, REF_ECG, REF_ACC = 90, 100, 101

ECG_RATE = 200                 # производителят препоръчва 125-200 Hz; над 256 Hz през Bluetooth се губят проби
ACC_RATES = (13, 26, 52)       # 13 Hz е примерът от документацията; другите се пробват, ако сензорът откаже
UV_PER_COUNT = 0.381469726563  # микроволти на единица: публикуваният коефициент на Movesense, 1 LSB = 0,000381469726563 mV
                               # (= 100 / 2^18 mV); амплитудата тепърва ще се свери със самия сензор
ENGINE_HZ = 130.0              # честотата, на която работят ядрото и моделите


def cmd_hello():
    return bytes([CMD_HELLO, REF_HELLO])


def cmd_subscribe(ref, path):
    return bytes([CMD_SUBSCRIBE, ref]) + path.encode('utf-8')


def cmd_unsubscribe(ref):
    return bytes([CMD_UNSUBSCRIBE, ref])


def ecg_path(rate=ECG_RATE):
    return '/Meas/ECG/%d' % rate


def acc_path(rate):
    return '/Meas/Acc/%d' % rate


class Decoder:
    """Разчита известията от сензора. feed(байтове) връща списък от събития:
       ('hello', [низове]) | ('status', референция, код) | ('ecg', време_ms, проби int32) | ('acc', време_ms, масив N x 3 в mg)
    Пакет с данни се задържа до следващия, защото може да има продължение (код 3) - закъснение около 80 ms."""

    def __init__(self):
        self.held = None                                   # (референция, байтове), чака евентуално продължение
        self.width = None; self._votes = []                # ширина на пробите в байтове (4 = int32, 2 = int16), разпознава се сама

    def _emit(self, ref, payload):
        if len(payload) < 4: return []
        ts = struct.unpack_from('<I', payload, 0)[0]; body = payload[4:]
        if ref == REF_ECG:
            # Пробите идват или като int32, или като int16 (според фърмуера и пътя; проект, проверен на истински
            # сензор, чете int16). Разпознава се по данните: при int32 горната половина на всяко число е само
            # знак (0 или -1). Решението се взима по първите пакети и после не се сменя.
            if self.width is None:
                if len(body) >= 8 and len(body) % 4 == 0:
                    w = np.frombuffer(body, dtype='<i2').reshape(-1, 2).astype(int)
                    self._votes.append(bool(np.all(w[:, 1] == np.where(w[:, 0] < 0, -1, 0))))
                else:
                    self._votes.append(False)
                if len(self._votes) >= 5: self.width = 4 if sum(self._votes) >= 4 else 2
                wd = 4 if (self._votes and all(self._votes)) else 2
            else:
                wd = self.width
            n = len(body) // wd
            if n < 1: return []
            return [('ecg', ts, np.frombuffer(body[:n * wd], dtype='<i4' if wd == 4 else '<i2').astype(np.int32))]
        if ref == REF_ACC:
            n = len(body) // 12
            if n < 1: return []
            a = np.frombuffer(body[:n * 12], dtype='<f4').reshape(n, 3).astype(float)
            if float(np.mean(np.sqrt((a * a).sum(axis=1)))) < 60.0:      # идва в m/s2 (около 9,8), не в mg (около 1000)
                a = a * (1000.0 / 9.80665)
            return [('acc', ts, a)]
        return []

    def feed(self, data):
        data = bytes(data); out = []
        if len(data) < 2: return out
        code, ref = data[0], data[1]
        if code == DATA2:
            if self.held is not None and self.held[0] == ref:
                self.held = (ref, self.held[1] + data[2:])
            return out
        if self.held is not None:
            out += self._emit(*self.held); self.held = None
        if code == DATA:
            self.held = (ref, data[2:])
        elif code == RESP and len(data) >= 4:
            status = struct.unpack_from('<H', data, 2)[0]
            if ref == REF_HELLO and len(data) > 5:
                out.append(('hello', [s.decode('utf-8', 'replace') for s in data[5:].split(b'\x00') if s]))
            out.append(('status', ref, status))
        return out


class Clock:
    """Времето на сензора (ms от пускането му) към часа на компютъра/телефона. Пакетите закъсняват различно,
    затова се взима най-малкото видяно закъснение и се следи бавното разминаване на двата часовника."""

    def __init__(self):
        self.off = None

    def to_wall(self, ts_ms, t_arrival):
        off = t_arrival - ts_ms / 1000.0
        if self.off is None or abs(off - self.off) > 5.0: self.off = off      # начало или сензорът е пуснат наново
        else: self.off = min(self.off + 0.00002, off)
        return self.off + ts_ms / 1000.0


class Resampler:
    """Преизчислява поток от проби от една честота към друга (линейно, без да губи или дублира време между пакетите)."""

    def __init__(self, src_hz, dst_hz=ENGINE_HZ):
        self.src = float(src_hz); self.r = float(src_hz) / float(dst_hz); self.pos = 0.0; self.last = None

    def reset(self):
        self.pos = 0.0; self.last = None

    def feed(self, x):
        """Връща (нови проби, колко секунди преди последната входна проба е последната изходна)."""
        x = np.asarray(x, dtype=float)
        if len(x) == 0: return x, 0.0
        buf = x if self.last is None else np.concatenate(([self.last], x))
        n = len(buf)
        k = np.arange(self.pos, n - 1 + 1e-9, self.r)
        if len(k):
            out = np.interp(k, np.arange(n), buf); nxt = k[-1] + self.r; lag = (n - 1 - k[-1]) / self.src
        else:
            out = np.zeros(0); nxt = self.pos; lag = 0.0
        self.pos = nxt - (n - 1); self.last = buf[-1]
        return out, lag


class EcgStream:
    """От пакети с ЕКГ към проби на 130 Hz в микроволти с час на последната проба - готови за ecg_live.LiveECG.feed."""

    def __init__(self, rate=ECG_RATE):
        self.rate = float(rate); self.clock = Clock(); self.rs = Resampler(rate); self.next_ts = None
        self.lost_ms = 0.0; self.packets = 0; self.raw_n = 0; self.last_uv = None; self.filled = 0

    def feed(self, ts_ms, counts, t_arrival):
        """Връща (сурови микроволти, час на последната сурова проба, проби на 130 Hz, час на последната от тях, прекъсване ли е).
        Къса дупка (изпуснат пакет, до половин секунда) се запълва с права линия, за да не се учи ядрото наново;
        удар, паднал точно в дупката, се губи. По-дълга дупка се обявява за прекъсване."""
        n = len(counts); gap = False
        uv = np.asarray(counts, dtype=float) * UV_PER_COUNT; fill = np.zeros(0)
        if self.next_ts is not None:
            d = ts_ms - self.next_ts
            if abs(d) > 1000.0 * 2.5 / self.rate:
                self.lost_ms += max(0.0, d)
                if 0 < d <= 500.0 and self.last_uv is not None:
                    m = int(round(d * self.rate / 1000.0)); self.filled += 1
                    fill = np.linspace(self.last_uv, uv[0], m + 2)[1:-1]
                else:
                    gap = True; self.rs.reset()
        self.next_ts = ts_ms + 1000.0 * n / self.rate; self.last_uv = float(uv[-1])
        t_last = self.clock.to_wall(ts_ms, t_arrival) + (n - 1) / self.rate
        out, lag = self.rs.feed(np.concatenate((fill, uv)) if len(fill) else uv)
        self.packets += 1; self.raw_n += n
        return uv, t_last, out, t_last - lag, gap
