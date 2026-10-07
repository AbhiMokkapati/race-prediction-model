"""
Access matrix for the only two "actors" this app has - there are no accounts:

  hosted (READ_ONLY=1, public internet): reads allowed, EVERY write refused,
      API explorer hidden.
  local  (READ_ONLY unset, localhost):   writes allowed (it's the owner's machine).

READ_ONLY is read at import time, so each mode runs in its own subprocess
against a throwaway database.
"""
import json
import os
import subprocess
import sys
import textwrap
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

SCRIPT = textwrap.dedent("""
    import json
    from fastapi.testclient import TestClient
    from backend.main import app
    out = {}
    with TestClient(app) as c:
        out['health'] = c.get('/api/health').status_code
        out['read'] = c.get('/api/races/seasons').status_code
        out['docs'] = c.get('/docs').status_code
        out['openapi'] = c.get('/openapi.json').status_code
        for m in ('post', 'put', 'delete', 'patch'):
            out[m] = getattr(c, m)('/api/predictions/2024/Test%20GP/refresh').status_code
        out['backfill'] = c.post('/api/backtest/2024/backfill').status_code
    print('RESULT' + json.dumps(out))
""")


def _run(tmp_path, read_only):
    env = {**os.environ, 'F1_DB_PATH': str(tmp_path / 'app.db'), 'PYTHONPATH': str(ROOT)}
    env.pop('READ_ONLY', None)
    if read_only:
        env['READ_ONLY'] = '1'
    proc = subprocess.run([sys.executable, '-c', SCRIPT], cwd=ROOT, env=env,
                          capture_output=True, text=True, timeout=120)
    line = next(l for l in proc.stdout.splitlines() if l.startswith('RESULT'))
    return json.loads(line[len('RESULT'):])


def test_hosted_is_read_only_and_hides_docs(tmp_path):
    r = _run(tmp_path, read_only=True)
    assert r['health'] == 200 and r['read'] == 200
    assert r['docs'] == 404 and r['openapi'] == 404
    for m in ('post', 'put', 'delete', 'patch', 'backfill'):
        assert r[m] == 403, f"{m} must be refused on the hosted deploy"


RATE_SCRIPT = textwrap.dedent("""
    import json
    from fastapi.testclient import TestClient
    from backend.main import app
    with TestClient(app) as c:
        codes = [c.get('/api/races/seasons', headers={'x-forwarded-for': '1.1.1.1'}).status_code for _ in range(6)]
        other = c.get('/api/races/seasons', headers={'x-forwarded-for': '2.2.2.2'}).status_code
        health = [c.get('/api/health', headers={'x-forwarded-for': '1.1.1.1'}).status_code for _ in range(3)]
    print('RESULT' + json.dumps({'codes': codes, 'other': other, 'health': health}))
""")


def test_hosted_rate_limits_per_ip_but_not_health(tmp_path):
    env = {**os.environ, 'F1_DB_PATH': str(tmp_path / 'app.db'), 'PYTHONPATH': str(ROOT),
           'READ_ONLY': '1', 'RATE_LIMIT_PER_IP': '3'}
    proc = subprocess.run([sys.executable, '-c', RATE_SCRIPT], cwd=ROOT, env=env,
                          capture_output=True, text=True, timeout=120)
    line = next(l for l in proc.stdout.splitlines() if l.startswith('RESULT'))
    r = json.loads(line[len('RESULT'):])
    assert r['codes'][:3] == [200, 200, 200] and set(r['codes'][3:]) == {429}
    assert r['other'] == 200, "another client must not be throttled"
    assert r['health'] == [200, 200, 200], "health checks are exempt"
