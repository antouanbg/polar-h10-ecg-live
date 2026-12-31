# Втори източник: Movesense MD. Собствено копие на моста (отделно броене и отделни файлове Movesense_*.csv),
# така че Polar H10 не се променя от него. Kotlin подава суровите известия от сензора като шестнайсетичен низ.
# НЕ Е ПРОБВАНО НА ИСТИНСКИ СЕНЗОР - виж movesense_gsp.py.
import importlib.util, json
import numpy as np
import movesense_gsp as G

_spec = importlib.util.find_spec('bridge')
B = importlib.util.module_from_spec(_spec); _spec.loader.exec_module(B)      # второ, независимо копие на bridge
B.PREFIX = 'Movesense'
M = dict(dec=G.Decoder(), st=G.EcgStream(), acc=[], acc_t=None, info='', acc_i=0, lost=0.0)


def start(out_dir, record):
    M.update(dec=G.Decoder(), st=G.EcgStream(), acc=[], acc_t=None, acc_i=0)
    return B.start(out_dir, record)


def stop():
    B.stop()


def reconnect():
    """Нова връзка със сензора: часовникът и преизчисляването започват наново, броенето отбелязва прекъсване."""
    M.update(dec=G.Decoder(), st=G.EcgStream(), acc=[], acc_t=None, acc_i=0)
    B.gap()


def commands():
    """Командите след свързване, като шестнайсетични низове, по реда на изпращане."""
    return json.dumps([G.cmd_hello().hex(), G.cmd_subscribe(G.REF_ACC, G.acc_path(G.ACC_RATES[0])).hex(),
                       G.cmd_subscribe(G.REF_ECG, G.ecg_path()).hex()])


def feed_packet(hexdata, t_arrival):
    """Едно известие. Връща команда за изпращане (шестнайсетичен низ) или празен низ."""
    reply = ''
    for ev in M['dec'].feed(bytes.fromhex(hexdata)):
        if ev[0] == 'ecg':
            uv, t_raw, out, t_last, gap = M['st'].feed(ev[1], ev[2], t_arrival)
            if gap: B.gap()
            if len(out): B.feed(out, t_last)
        elif ev[0] == 'acc':
            a = M['acc']; a.extend(ev[2].tolist())
            if M['acc_t'] is None: M['acc_t'] = t_arrival
            if t_arrival - M['acc_t'] >= 1.0 and len(a) >= 5:
                b = np.asarray(a); B.set_motion(float(np.std(np.sqrt((b * b).sum(axis=1)))), t_arrival)
                M['acc'] = []; M['acc_t'] = t_arrival
        elif ev[0] == 'hello':
            M['info'] = ', '.join(ev[1][:5])
        elif ev[0] == 'status' and ev[2] >= 300:
            if ev[1] == G.REF_ACC and M['acc_i'] + 1 < len(G.ACC_RATES):     # тази честота не се приема - следващата
                M['acc_i'] += 1; reply = G.cmd_subscribe(G.REF_ACC, G.acc_path(G.ACC_RATES[M['acc_i']])).hex()
            elif ev[1] == G.REF_ECG:
                B.note('Movesense', 'сензорът отказа ЕКГ на %d Hz (код %d)' % (G.ECG_RATE, ev[2]))
    return reply


def note(kind, detail=''):
    B.note(kind, detail)


def state():
    o = json.loads(B.state())
    o['source'] = 'movesense'; o['info'] = M['info']; o['lost_sec'] = round(M['st'].lost_ms / 1000.0, 1); o['rate'] = int(M['st'].rate)
    return json.dumps(o, ensure_ascii=False)


def files():
    return B.files()


def events_all():
    return B.events_all()
