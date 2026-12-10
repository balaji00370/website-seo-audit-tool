"""Create the PostgreSQL database named in DATABASE_URL, if it does not exist yet.

    python -m app.create_db

Then create the tables with:  alembic upgrade head
"""

import asyncio
import sys

import asyncpg
from sqlalchemy.engine import make_url

from app.config import settings


async def main() -> int:
    url = make_url(settings.database_url)
    if not url.drivername.startswith("postgresql"):
        print("DATABASE_URL is not a PostgreSQL URL; nothing to do.")
        return 0
    name = url.database
    try:
        conn = await asyncpg.connect(
            user=url.username, password=url.password, host=url.host or "localhost",
            port=url.port or 5432, database="postgres",
        )
    except Exception as exc:
        print(f"Could not connect to PostgreSQL: {exc}", file=sys.stderr)
        print("Check the user name and password in DATABASE_URL (backend/.env).", file=sys.stderr)
        return 1
    try:
        exists = await conn.fetchval("SELECT 1 FROM pg_database WHERE datname = $1", name)
        if exists:
            print(f"Database '{name}' already exists.")
        else:
            await conn.execute(f'CREATE DATABASE "{name}"')
            print(f"Created database '{name}'.")
    finally:
        await conn.close()
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
