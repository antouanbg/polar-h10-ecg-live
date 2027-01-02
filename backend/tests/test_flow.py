"""Проби на етап 1: вход и роли, двата начина за връзка лекар-пациент, права, качване, смятане, доклад.
ЕКГ сигналът в пробите е изкуствен (в хранилището няма записи на хора). Проба с истински запис: задай
ECG_TEST_RECORDING=/път/до/PolarH10_....zip и ECG_TEST_EXPECT="удари,слаби" - тогава се сверяват и числата."""
import datetime as dt, io, math, os, zipfile
import pytest
from app.worker import process_pending

PW = 'parola-za-proba-1'


def reg(c, email, role, name=''):
    r = c.post('/auth/register', json={'email': email, 'password': PW, 'role': role, 'name': name}); assert r.status_code == 201, r.text
    return r.json()


def H(tok): return {'Authorization': 'Bearer ' + tok['access_token']}


def synth_zip(minutes=3, hz=130.0, bpm=60, with_acc=True):
    """Равномерен изкуствен ритъм: тесни удари през 1 сек. Достатъчно, за да мине през целия път."""
    t0 = dt.datetime(2027, 1, 1, 10, 0, 0); n = int(minutes * 60 * hz); rr = int(hz * 60 / bpm)
    ecg = io.StringIO(); ecg.write('time,ecg_uV\n')
    for i in range(n):
        k = i % rr
        v = 900 if k == 2 else (-250 if k == 3 else (120 * math.exp(-((k - 40) / 9.0) ** 2) if 20 < k < 60 else 0))
        ts = t0 + dt.timedelta(seconds=i / hz)
        ecg.write('%s,%d\n' % (ts.strftime('%Y-%m-%d %H:%M:%S.%f')[:-3], round(v + 8 * math.sin(i / 50.0))))
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as z:
        z.writestr('PolarH10_ecg_20270101_100000.csv', ecg.getvalue())
        acc = 'time,x_mg,y_mg,z_mg,move_sd_mg,pose\n'
        if with_acc:
            for s in range(int(minutes * 60)): acc += '%s,0,0,1000,3.0,по гръб\n' % (t0 + dt.timedelta(seconds=s)).strftime('%Y-%m-%d %H:%M:%S.000')
        z.writestr('PolarH10_acc_20270101_100000.csv', acc)
    return buf.getvalue()


def test_health(client):
    assert client.get('/health').json()['ok'] is True


def test_roles_and_links(client):
    c = client
    admin = reg(c, 'admin@example.org', 'patient'); assert admin['role'] == 'admin'
    pat = reg(c, 'pat1@example.org', 'patient', 'Пациент Едно'); doc = reg(c, 'doc1@example.org', 'doctor', 'Д-р Едно')
    assert doc['verified'] is False
    assert c.post('/auth/register', json={'email': 'pat1@example.org', 'password': PW, 'role': 'patient'}).status_code == 409
    assert c.post('/auth/register', json={'email': 'x@example.org', 'password': 'kasa', 'role': 'patient'}).status_code == 422      # къса парола
    assert c.post('/auth/login', json={'email': 'pat1@example.org', 'password': 'greshna-parola'}).status_code == 401
    assert c.get('/auth/me').status_code == 401
    me = c.get('/auth/me', headers=H(pat)).json(); pid = me['patient_id']; assert me['role'] == 'patient' and pid

    # (а) пациентът кани лекар с код
    code = c.post('/invites', headers=H(pat)).json()['code']
    assert c.post('/invites/accept', headers=H(doc), json={'code': code}).status_code == 403          # лекарят още не е одобрен
    assert c.post('/admin/doctors/%d/verify' % doc['id'], headers=H(pat)).status_code == 403          # само администратор
    assert c.post('/admin/doctors/%d/verify' % doc['id'], headers=H(admin)).status_code == 200
    assert c.get('/recordings', headers=H(doc), params={'patient_id': pid}).status_code == 403        # още няма връзка
    assert c.post('/invites/accept', headers=H(doc), json={'code': 'GRESHENKOD'}).status_code == 404
    assert c.post('/invites/accept', headers=H(doc), json={'code': code.lower()}).json()['status'] == 'active'
    assert c.post('/invites/accept', headers=H(doc), json={'code': code}).status_code == 404          # кодът е еднократен
    assert c.get('/recordings', headers=H(doc), params={'patient_id': pid}).status_code == 200
    assert [p['patient_id'] for p in c.get('/doctor/patients', headers=H(doc)).json()] == [pid]
    assert c.get('/recordings', headers=H(admin), params={'patient_id': pid}).status_code == 403      # администраторът не вижда здравни данни

    # пациентът спира достъпа
    link = c.get('/me/doctors', headers=H(pat)).json()[0]['link_id']
    assert c.post('/me/doctors/%d/revoke' % link, headers=H(pat)).json()['status'] == 'revoked'
    assert c.get('/recordings', headers=H(doc), params={'patient_id': pid}).status_code == 403

    # (б) лекарят създава пациента; връзката действа след потвърждение от пациента
    r = c.post('/doctor/patients', headers=H(doc), json={'email': 'pat2@example.org', 'name': 'Пациент Две'}); assert r.status_code == 201
    pid2 = r.json()['patient_id']; temp = r.json()['temporary_password']
    assert c.get('/recordings', headers=H(doc), params={'patient_id': pid2}).status_code == 403
    p2 = c.post('/auth/login', json={'email': 'pat2@example.org', 'password': temp}).json(); assert p2['must_change_password'] is True
    assert c.post('/auth/password', headers=H(p2), json={'old_password': temp, 'new_password': PW}).status_code == 200
    l2 = c.get('/me/doctors', headers=H(p2)).json()[0]; assert l2['status'] == 'pending'
    assert c.post('/me/doctors/%d/confirm' % l2['link_id'], headers=H(p2)).json()['status'] == 'active'
    assert c.get('/recordings', headers=H(doc), params={'patient_id': pid2}).status_code == 200
    # чужд пациент не може да пипа чужда връзка
    assert c.post('/me/doctors/%d/revoke' % l2['link_id'], headers=H(pat)).status_code == 404
    # опресняване на токена
    assert c.post('/auth/refresh', json={'refresh_token': pat['refresh_token']}).status_code == 200
    assert c.post('/auth/refresh', json={'refresh_token': pat['access_token']}).status_code == 401


def test_upload_analyse_report(client):
    c = client
    pat = reg(c, 'pat3@example.org', 'patient'); doc = reg(c, 'doc3@example.org', 'doctor'); other = reg(c, 'pat4@example.org', 'patient')
    admin = c.post('/auth/login', json={'email': 'admin@example.org', 'password': PW}).json()
    c.post('/admin/doctors/%d/verify' % doc['id'], headers=H(admin))
    pid = c.get('/auth/me', headers=H(pat)).json()['patient_id']
    data = synth_zip()
    assert c.post('/recordings', headers=H(doc), files={'file': ('a.zip', data, 'application/zip')}).status_code == 403
    assert c.post('/recordings', headers=H(pat), files={'file': ('a.txt', b'x', 'text/plain')}).status_code == 415
    r = c.post('/recordings', headers=H(pat), files={'file': ('PolarH10_test.zip', data, 'application/zip')}); assert r.status_code == 201, r.text
    rid = r.json()['id']; assert r.json()['status'] == 'queued'
    assert c.post('/recordings', headers=H(pat), files={'file': ('pak.zip', data, 'application/zip')}).json()['duplicate'] is True
    assert process_pending() == 1
    rec = c.get('/recordings', headers=H(pat)).json()[0]; assert rec['status'] == 'done', rec; assert rec['has_acc'] is True
    reps = c.get('/reports', headers=H(pat)).json(); assert len(reps) == 1 and reps[0]['recording_id'] == rid
    d = c.get('/reports/%d' % reps[0]['id'], headers=H(pat)).json()['data']
    assert 150 <= d['beats'] <= 185, d['beats']                    # 3 минути при 60/мин
    assert d['weak'] == 0 and d['gaps'] == 0 and d['engine'] and d['holter'] and d['hours']
    assert c.get('/reports/%d' % reps[0]['id'], headers=H(other)).status_code == 403          # друг пациент
    assert c.get('/reports/%d' % reps[0]['id'], headers=H(doc)).status_code == 403            # лекар без връзка
    code = c.post('/invites', headers=H(pat)).json()['code']; c.post('/invites/accept', headers=H(doc), json={'code': code})
    assert c.get('/reports/%d' % reps[0]['id'], headers=H(doc)).status_code == 200
    assert c.get('/reports', headers=H(doc), params={'patient_id': pid}).status_code == 200
    # повреден файл: задачата се проваля, записът го показва
    bad = c.post('/recordings', headers=H(pat), files={'file': ('bad.zip', b'PK\x03\x04 not a zip', 'application/zip')}).json()
    process_pending()
    st = [x for x in c.get('/recordings', headers=H(pat)).json() if x['id'] == bad['id']][0]; assert st['status'] == 'failed' and st['error']
    # запис без акселерометър се отбелязва
    r2 = c.post('/recordings', headers=H(pat), files={'file': ('noacc.zip', synth_zip(minutes=2, with_acc=False), 'application/zip')}).json()
    process_pending()
    rep2 = [x for x in c.get('/reports', headers=H(pat)).json() if x['recording_id'] == r2['id']][0]
    d2 = c.get('/reports/%d' % rep2['id'], headers=H(pat)).json()['data']; assert d2['has_acc'] is False and d2['notes']


@pytest.mark.skipif(not os.environ.get('ECG_TEST_RECORDING'), reason='няма зададен истински запис')
def test_real_recording(client):
    c = client; pat = reg(c, 'real@example.org', 'patient')
    path = os.environ['ECG_TEST_RECORDING']
    with open(path, 'rb') as f:
        r = c.post('/recordings', headers=H(pat), files={'file': (os.path.basename(path), f, 'application/zip')}); assert r.status_code == 201
    assert process_pending() == 1
    rep = c.get('/reports', headers=H(pat)).json()[0]; d = c.get('/reports/%d' % rep['id'], headers=H(pat)).json()['data']
    print('ИСТИНСКИ ЗАПИС:', d['start'], d['end'], 'удари', d['beats'], 'слаби', d['weak'], 'товар', d['burden_pct'], 'прекъсвания', d['gaps'], d['events'])
    if os.environ.get('ECG_TEST_EXPECT'):
        beats, weak = [int(x) for x in os.environ['ECG_TEST_EXPECT'].split(',')]
        assert d['beats'] == beats and d['weak'] == weak
