"""Start only a fresh owned synthetic app; block dotenv before all app imports."""
import os
from pathlib import Path
from urllib.parse import urlparse

from pydantic_settings.sources import DotEnvSettingsSource
DotEnvSettingsSource._read_env_files = lambda self: {}
DotEnvSettingsSource.__call__ = lambda self: {}
root = Path(os.environ['ZHIMOU_TEST_RUNTIME_ROOT']).resolve()
repo = Path(__file__).resolve().parents[1]
root.relative_to(repo / '.runtime')
target = urlparse(os.environ['DATABASE_URL'])
assert os.environ.get('ZHIMOU_TEST_SYNTHETIC_FIXTURES') == '1'
assert target.hostname == '127.0.0.1' and target.username.startswith('m11_')
assert target.path.lstrip('/').startswith('m11_')
assert os.environ.get('SEED_DEMO_DATA') == 'false' and os.environ.get('OUTBOX_DISPATCH_ENABLED') == 'false'
assert not os.environ.get('AI_API_KEY') and not os.environ.get('ZHIMOU_AI_API_KEY')
port = int(os.environ['ZHIMOU_DECISION_HTTP_PORT'])
assert port not in {3000, 8000, 8001} and port > 1024
import seed
async def reject_seed(*args, **kwargs):
    raise RuntimeError('Synthetic runtime requires its explicit fixture; seed is forbidden')
seed.seed = reject_seed
import uvicorn
uvicorn.run('app.main:app', host='127.0.0.1', port=port, reload=False, workers=1, log_level='warning')
