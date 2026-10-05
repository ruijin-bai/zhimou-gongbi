"""Real app smoke checks inside the initialized, isolated devcontainer."""
import json
import os
from urllib.request import Request, urlopen
from urllib.error import HTTPError


def request(path, token=None, payload=None):
    headers = {'Content-Type': 'application/json'}
    if token:
        headers['Authorization'] = f'Bearer {token}'
    body = json.dumps(payload).encode() if payload is not None else None
    with urlopen(Request('http://127.0.0.1:3000' + path, data=body, headers=headers), timeout=60) as response:
        data = json.load(response)
    assert data['code'] == 200, path
    return data['data']


password = os.environ['SIM_DEMO_PASSWORD']
leader = request('/api/v1/auth/login', payload={'username': 'sim_leader', 'password': password})
field = request('/api/v1/auth/login', payload={'username': 'sim_field1', 'password': password})
projects = request('/api/v1/projects?status=active', leader['access_token'])
assert len(projects) == 2, 'expected LOT1 and LOT2 simulation projects'
lot1 = next(p for p in projects if p['code'] == 'LEKKI-LOT1-SIM')
request('/api/v1/siteloop/workbench?project_id=' + lot1['id'], leader['access_token'])
field_projects = request('/api/v1/projects?status=active', field['access_token'])
assert [p['code'] for p in field_projects] == ['LEKKI-LOT1-SIM']
for path in ('/', '/mobile/'):
    with urlopen('http://127.0.0.1:3000' + path, timeout=60) as response:
        assert response.status == 200
        assert b'<html' in response.read().lower()
if os.environ.get('CODESPACE_NAME'):
    host = f"{os.environ['CODESPACE_NAME']}-3000.{os.environ.get('GITHUB_CODESPACES_PORT_FORWARDING_DOMAIN', 'app.github.dev')}"
    with urlopen(Request('http://127.0.0.1:3000/', headers={'Host': host}), timeout=60) as response:
        assert response.status == 200
    try:
        urlopen(Request('http://127.0.0.1:3000/', headers={'Host': 'untrusted.example'}), timeout=60)
        raise AssertionError('untrusted hostname must be rejected')
    except HTTPError as error:
        assert error.code == 403
print('Real app smoke passed: login, project visibility, workbench, desktop/mobile, same-origin API.')
