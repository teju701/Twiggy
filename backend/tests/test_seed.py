from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.models import Base, Dish, Restaurant
from scripts.seed import seed_catalog


async def test_seed_catalog_is_complete_and_idempotent() -> None:
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    async with session_factory() as session:
        r_count, d_count = await seed_catalog(session)
        assert r_count == 120
        assert d_count == 3000

        # Re-seeding must remain idempotent
        r_count_2, d_count_2 = await seed_catalog(session)
        assert r_count_2 == 120
        assert d_count_2 == 3000

        total_restaurants = await session.scalar(select(func.count()).select_from(Restaurant))
        total_dishes = await session.scalar(select(func.count()).select_from(Dish))
        assert total_restaurants == 120
        assert total_dishes == 3000

        r001 = await session.get(Restaurant, "R001")
        d0001 = await session.get(Dish, "D0001")
        assert r001 is not None
        assert r001.name == "Chaat Hub 1"
        assert d0001 is not None
        assert d0001.restaurant_id == "R001"
        assert d0001.price_paise == 34300

    await engine.dispose()
