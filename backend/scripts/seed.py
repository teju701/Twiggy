import asyncio
import json
from pathlib import Path
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_sessionmaker
from app.models.catalog import Dish, Restaurant

DEFAULT_DATA_DIR = Path(__file__).resolve().parents[2] / "data" / "twiggy_genie_v1"


def _load_json(path: Path) -> list[dict[str, Any]]:
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)  # type: ignore[no-any-return]


async def seed_catalog(
    session: AsyncSession, data_dir: Path = DEFAULT_DATA_DIR
) -> tuple[int, int]:
    """Idempotently seed all restaurants and dishes from the dataset JSON files."""
    restaurants_raw = _load_json(data_dir / "restaurants.json")
    dishes_raw = _load_json(data_dir / "dishes.json")

    for row in restaurants_raw:
        await session.merge(
            Restaurant(
                id=str(row["id"]),
                name=str(row["name"]),
                city=str(row["city"]),
                cuisine=str(row["cuisine"]),
                description=str(row.get("description", "")),
                lat=float(row["lat"]),
                lng=float(row["lng"]),
                rating=float(row["rating"]),
                open_hours=str(row["open_hours"]),
                is_open=bool(row["is_open"]),
                price_band=int(row["price_band"]),
            )
        )

    for row in dishes_raw:
        await session.merge(
            Dish(
                id=str(row["id"]),
                restaurant_id=str(row["restaurant_id"]),
                name=str(row["name"]),
                veg_type=str(row["veg_type"]),
                jain_friendly=bool(row["jain_friendly"]),
                spice_level=int(row["spice_level"]),
                allergens=[str(a) for a in row.get("allergens", [])],
                price_paise=int(round(float(row["price"]) * 100)),
                prep_minutes=int(row["prep_minutes"]),
                rating=float(row["rating"]),
            )
        )

    await session.commit()
    return len(restaurants_raw), len(dishes_raw)


async def main() -> None:
    session_factory = get_sessionmaker()
    async with session_factory() as session:
        restaurants_count, dishes_count = await seed_catalog(session)
        print(f"Seeded {restaurants_count} restaurants and {dishes_count} dishes.")


if __name__ == "__main__":
    asyncio.run(main())
