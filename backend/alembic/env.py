import asyncio

from sqlalchemy.ext.asyncio import create_async_engine

from alembic import context
from app.core.settings import settings
from app.models.entities import Base


def migrate(connection=None):
    context.configure(
        connection=connection,
        url=settings.database_url,
        target_metadata=Base.metadata,
        literal_binds=connection is None,
    )
    with context.begin_transaction():
        context.run_migrations()


async def online():
    engine = create_async_engine(settings.database_url)
    async with engine.connect() as connection:
        await connection.run_sync(migrate)
    await engine.dispose()


if context.is_offline_mode():
    migrate()
else:
    asyncio.run(online())
