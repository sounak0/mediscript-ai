import asyncio
from collections.abc import Awaitable, Callable

from redis.asyncio import Redis
from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.core.settings import Settings


async def probe(check: Callable[[], Awaitable[object]]) -> bool:
    try:
        async with asyncio.timeout(2):
            return bool(await check())
    except Exception:  # noqa: BLE001 - every failed dependency probe reports unavailable
        return False


class Dependencies:
    def __init__(self, settings: Settings, *, redis_db: int = 0):
        self.engine = create_async_engine(
            settings.database_url,
            pool_pre_ping=True,
            hide_parameters=True,
            connect_args={"timeout": 1},
        )
        self.sessions = async_sessionmaker(self.engine, expire_on_commit=False)
        self.redis = Redis(
            host=settings.redis_host,
            db=redis_db,
            port=settings.redis_port,
            socket_connect_timeout=1,
            socket_timeout=1,
        )

    async def database(self) -> int | None:
        async with self.sessions() as session:
            return await session.scalar(text("SELECT 1"))

    async def checks(self) -> dict[str, bool]:
        postgres, redis = await asyncio.gather(
            probe(self.database), probe(self.redis.ping)
        )
        return {"postgres": postgres, "redis": redis}

    async def close(self):
        await self.redis.aclose()
        await self.engine.dispose()
