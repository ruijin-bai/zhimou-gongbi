"""Additional owned test actors/evidence only; never production data."""
import asyncio
import json
import os
from pathlib import Path
from app.database import async_session_factory, engine
from app.models.user import User, UserRole
from app.models.user_project_link import UserProjectLink
from app.models.image import SiteImage
from app.core.security import hash_password


async def main():
    root = Path(os.environ['MOBILE_P1_ROOT']).resolve()
    assert root == Path.cwd().resolve() and root.name.startswith('mobile-p1-')
    assert not (root / '.env').exists()
    assert (root / 'test.sqlite').as_posix() in os.environ['DATABASE_URL']
    fixture = json.loads((root / 'fixture.json').read_text(encoding='utf-8'))
    async with async_session_factory() as db:
        reader = User(username='mobile-high-reader', full_name='合成只读用户', role=UserRole.documenter,
                      password_hash=hash_password('Synthetic-P1-Only-2026'))
        db.add(reader)
        await db.flush()
        db.add(UserProjectLink(user_id=reader.id, project_id=fixture['project']))
        hidden = SiteImage(project_id=fixture['other_project'], uploaded_by=fixture['accounts']['peer']['id'],
                           file_path=str(root/'uploads'/'unavailable-synthetic.png'), original_filename='未授权合成影像', source_kind='synthetic')
        db.add(hidden)
        await db.commit()
        fixture['accounts']['reader'] = {'id': str(reader.id), 'username': reader.username, 'password': 'Synthetic-P1-Only-2026'}
        fixture['hidden_image'] = str(hidden.id)
        (root/'fixture.json').write_text(json.dumps(fixture, ensure_ascii=False), encoding='utf-8')
    await engine.dispose()


asyncio.run(main())
