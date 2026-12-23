from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.catalog import Dish, Restaurant


async def list_restaurants_with_dishes(
    session: AsyncSession,
    *,
    city: str | None = None,
    cuisine: str | None = None,
    min_rating: float | None = None,
) -> list[Restaurant]:
    """Fetch restaurants with their dishes, optionally filtered by city, cuisine, and rating."""
    stmt = select(Restaurant).options(selectinload(Restaurant.dishes))
    if city:
        stmt = stmt.where(Restaurant.city.ilike(city.strip()))
    if cuisine:
        stmt = stmt.where(Restaurant.cuisine.ilike(f"%{cuisine.strip()}%"))
    if min_rating is not None:
        stmt = stmt.where(Restaurant.rating >= min_rating)
    stmt = stmt.order_by(Restaurant.rating.desc(), Restaurant.id.asc())
    result = await session.scalars(stmt)
    return list(result.all())


async def get_restaurant_with_dishes(
    session: AsyncSession, restaurant_id: str
) -> Restaurant | None:
    """Fetch a single restaurant and its dishes by ID."""
    stmt = (
        select(Restaurant)
        .options(selectinload(Restaurant.dishes))
        .where(Restaurant.id == restaurant_id.strip())
    )
    return await session.scalar(stmt)


async def get_dish_with_restaurant(session: AsyncSession, dish_id: str) -> Dish | None:
    """Fetch a single dish with its parent restaurant loaded."""
    stmt = (
        select(Dish)
        .options(selectinload(Dish.restaurant))
        .where(Dish.id == dish_id.strip())
    )
    return await session.scalar(stmt)
