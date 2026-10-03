"""Full synthetic App lifecycle with only a verified loopback model receiver."""
import os
from pathlib import Path
from urllib.parse import urlparse

from pydantic_settings.sources import DotEnvSettingsSource
DotEnvSettingsSource._read_env_files = lambda self: {}
DotEnvSettingsSource.__call__ = lambda self: {}
root = Path(os.environ['ZHIMOU_TEST_RUNTIME_ROOT']).resolve()
repo = Path(__file__).resolve().parents[1]
assert root.parent == repo / '.runtime' and root.name.startswith('mainline-pg-')
assert root.is_dir() and not root.is_symlink()
target = urlparse(os.environ['DATABASE_URL'])
assert os.environ.get('ZHIMOU_TEST_SYNTHETIC_FIXTURES') == '1'
assert target.hostname == '127.0.0.1' and target.username.startswith('m11_')
assert target.path.lstrip('/').startswith('m11_')
assert os.environ.get('SEED_DEMO_DATA') == 'false' and os.environ.get('OUTBOX_DISPATCH_ENABLED') == 'false'
http_port = int(os.environ['ZHIMOU_DECISION_HTTP_PORT'])
provider_port = int(os.environ['ZHIMOU_R07_PROVIDER_PORT'])
for value in [http_port, provider_port]:
    assert value > 1024 and value not in {3000, 8000, 8001}
assert http_port != provider_port
assert os.environ['AI_PROVIDER'] == 'gpt-4o'
assert os.environ['AI_API_BASE_URL'] == f'http://127.0.0.1:{provider_port}/v1'
assert os.environ['AI_API_KEY'] == f'r07-synthetic-only-key-{provider_port}'
assert not os.environ.get('ZHIMOU_AI_API_KEY')

# Verify every production httpx request remains on this owned receiver; never
# silently connect to a vendor if a runtime setting ignores the configured URL.
import httpx
original_async_send = httpx.AsyncClient.send
original_sync_send = httpx.Client.send

def verify_request(request):
    assert request.url.scheme == 'http' and request.url.host == '127.0.0.1' and request.url.port == provider_port, 'R07 rejected outbound request outside the owned model receiver'

async def guarded_async_send(self, request, *args, **kwargs):
    verify_request(request)
    return await original_async_send(self, request, *args, **kwargs)

def guarded_sync_send(self, request, *args, **kwargs):
    verify_request(request)
    return original_sync_send(self, request, *args, **kwargs)

httpx.AsyncClient.send = guarded_async_send
httpx.Client.send = guarded_sync_send

import seed
async def reject_seed(*args, **kwargs):
    raise RuntimeError('R07 requires its explicit synthetic fixture; product seed is forbidden')
seed.seed = reject_seed
import uvicorn
uvicorn.run('app.main:app', host='127.0.0.1', port=http_port, reload=False, workers=1, log_level='warning')
