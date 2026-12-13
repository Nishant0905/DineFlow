import json, sys, time, httpx
B = sys.argv[1] if len(sys.argv) > 1 else 'http://127.0.0.1:3121'
c = httpx.Client(base_url=B + '/api/v1', timeout=120)
staff = httpx.Client(base_url=B + '/api/v1', timeout=60)
r = staff.post('/staff/login', json={'username': 'demo-admin', 'password': 'demo-admin-pass'}); r.raise_for_status()
tok = r.json().get('token') or r.json().get('access_token')
if tok: staff.headers['authorization'] = f'Bearer {tok}'
def orders(): return staff.get('/orders').json()
def msg(sid, text, **kw):
    r = c.post('/conversations/message', json={'session_id': sid, 'text': text, 'language': 'en-IN', **kw}); return r
def hear(sid, path):
    r = c.post('/speech/transcribe', data={'session_id': sid, 'language': 'en-IN', 'diagnostics': 'true'},
               files={'audio': ('a.wav', open(path, 'rb').read(), 'audio/wav')})
    return r
def attempt(sid, path):
    r = hear(sid, path); body = r.json(); rep = body.get('consent_report') or {}
    line = f"  {path.split('/')[-1]:14s} -> HTTP {r.status_code} {body.get('code', '')} transcript={rep.get('transcript')!r} verifier={rep.get('verifier_decision')} overlap={rep.get('overlap_score')} outside={rep.get('outside_speech_s')} step={rep.get('step')} reason={rep.get('rejection_reason')} mode={rep.get('confirmation_mode')}"
    if r.status_code == 200:
        m = msg(sid, body['transcript'], source='local', confirmation_receipt=body.get('confirmation_receipt'))
        line += f" | turn HTTP {m.status_code} state={m.json().get('conversation_state', m.json().get('code'))}"
    print(line); return r, body
def scenario(name, table, files, expect_order):
    before = len(orders())
    sid = c.post('/sessions', json={'table_number': table}).json()['session_id']
    assert msg(sid, 'two idlis and one filter coffee').status_code == 200
    assert msg(sid, 'confirm my order').json()['requires_confirmation']
    print(f"{name} (table {table})")
    for f in files: attempt(sid, f)
    cart = c.get(f'/sessions/{sid}/cart').json()
    if 'dispatch_in' in cart:
        time.sleep(cart['dispatch_in'] + 0.5)
        for _ in range(3):
            d = c.post(f'/sessions/{sid}/dispatch').json()
            if d['state'] == 'placed': break
            time.sleep(2)
        c.post(f'/sessions/{sid}/dispatch'); c.post(f'/sessions/{sid}/dispatch')  # repeated dispatch calls
    after = len(orders())
    mine = [o for o in orders() if o.get('session_id') == sid or o.get('table_number') == table]
    print(f"  => new kitchen orders: {after - before} (expected {1 if expect_order else 0})")
    return after - before == (1 if expect_order else 0)
fx = '/private/tmp/claude-501/s/204838567049/scratchpad/exp/fx/'
ok = []
ok.append(scenario('A Rishi room: yes, then yes again', 1, [fx + 't0-room.wav', fx + 't1-room.wav'], True))
ok.append(scenario('B Aman room: yes, then yes again', 2, [fx + 't2-room.wav', fx + 't3-room.wav'], True))
ok.append(scenario('C Tara room: yes, then yes again', 3, [fx + 't4-room.wav', fx + 't5-room.wav'], True))
ok.append(scenario('D Rishi dry studio: yes once', 4, [fx + 't0-dry.wav'], True))
ok.append(scenario('E yes, then "No, wait." in the window', 5, [fx + 't0-room.wav', fx + 't6-room.wav', fx + 't1-room.wav'], False))
ok.append(scenario('F yes, then "Yes, but add a coffee."', 6, [fx + 't2-room.wav', fx + 't7-room.wav'], False))
ok.append(scenario('G same recording replayed twice', 7, [fx + 't0-room.wav', fx + 't0-room.wav'], False))
ok.append(scenario('H negatives only: "No, wait." / "Yes, but add a coffee."', 8, [fx + 't6-room.wav', fx + 't7-room.wav'], False))
print('PASS' if all(ok) else 'FAIL', ok)
