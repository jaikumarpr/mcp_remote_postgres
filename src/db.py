import asyncpg
from typing import Optional
from contextlib import asynccontextmanager


class Database:
    _instance: Optional['Database'] = None

    def __new__(cls) -> 'Database':
        if cls._instance is None:
            instance = super().__new__(cls)
            instance.pool = None
            cls._instance = instance
        return cls._instance

    def __init__(self) -> None:
        pass

    async def create_pool(self, db_url: str, options: Optional[dict] = None) -> None:
        pool_options = options or {}
        self.pool = await asyncpg.create_pool(db_url, **pool_options)

    async def close_pool(self) -> None:
        if self.pool:
            await self.pool.close()

    @asynccontextmanager
    async def get_connection(self):
        if not self.pool:
            raise RuntimeError("Database pool not initialized")
        async with self.pool.acquire() as connection:
            yield connection

    def get_connection_pool(self) -> asyncpg.Pool:
        if not self.pool:
            raise RuntimeError("Database pool not initialized")
        return self.pool

    async def execute_query(self, query: str, params: Optional[list] = None) -> list:
        if not self.pool:
            raise RuntimeError("Database pool not initialized")
        query_params = params or []
        return await self.pool.fetch(query, *query_params)


async def initialize_database(db_url: str, db: Database) -> None:
    if not db_url:
        raise ValueError("DATABASE_URL is not set")

    try:
        await db.create_pool(db_url, {"min_size": 1, "max_size": 10, "command_timeout": 60})
    except Exception as e:
        raise RuntimeError(f"Failed to initialize database: {e}") from e


async def cleanup_database(db: Database) -> None:
    try:
        await db.close_pool()
    except Exception as e:
        raise RuntimeError(f"Failed to cleanup database: {e}") from e
