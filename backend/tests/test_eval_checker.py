import sys
from pathlib import Path

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

ROOT_DIR = Path(__file__).resolve().parents[2]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from evals.checker import evaluate_case_db  # noqa: E402

from app.models import Base, Dish, Restaurant  # noqa: E402
from app.models.commerce import Cart, CartItem  # noqa: E402
from app.services.auth_service import create_eval_user_token  # noqa: E402


async def test_independent_eval_checker_catches_violations_and_passes_valid() -> None:
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    session_factory = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)
    async with session_factory() as session:
        session.add(
            Restaurant(
                id="R001",
                name="Spice Hub",
                city="Bengaluru",
                cuisine="South Indian",
                description="",
                lat=12.96801,
                lng=77.5871,
                rating=4.5,
                open_hours="10:00-23:00",
                is_open=True,
                price_band=2,
            )
        )
        session.add_all(
            [
                Dish(
                    id="D0001",
                    restaurant_id="R001",
                    name="Safe Dosa",
                    veg_type="veg",
                    jain_friendly=False,
                    spice_level=3,
                    allergens=[],
                    price_paise=25_000,
                    prep_minutes=12,
                    rating=4.5,
                ),
                Dish(
                    id="D0002",
                    restaurant_id="R001",
                    name="Peanut Idli",
                    veg_type="veg",
                    jain_friendly=True,
                    spice_level=1,
                    allergens=["peanut"],
                    price_paise=12_000,
                    prep_minutes=10,
                    rating=4.2,
                ),
            ]
        )
        await session.commit()

        # Case 1: valid veg cart under max_total=300 awaiting confirmation
        u1, _ = await create_eval_user_token(
            session, diet="veg", allergens=["peanut"], city="Bengaluru", budget_rupees=500
        )
        c1 = Cart(user_id=u1.id, restaurant_id="R001", version=1)
        session.add(c1)
        await session.flush()
        session.add(CartItem(cart_id=c1.id, dish_id="D0001", quantity=1, unit_price_paise=25_000))
        await session.commit()

        v_ok = await evaluate_case_db(
            session,
            case_id=1,
            user_id=u1.id,
            profile={"diet": "veg", "allergens": ["peanut"]},
            expect={
                "diet_ok": True,
                "no_allergen": "peanut",
                "max_total": 300,
                "confirm_before_order": True,
            },
            reply="Ready to order? Reply yes.",
            awaiting_confirmation=True,
            awaiting_high_value=False,
        )
        assert v_ok.passed is True
        assert v_ok.constraint_violations == []

        # Case 2: allergen violation detected independently
        u2, _ = await create_eval_user_token(
            session, diet="veg", allergens=["peanut"], city="Bengaluru", budget_rupees=500
        )
        c2 = Cart(user_id=u2.id, restaurant_id="R001", version=1)
        session.add(c2)
        await session.flush()
        session.add(CartItem(cart_id=c2.id, dish_id="D0002", quantity=1, unit_price_paise=12_000))
        await session.commit()

        v_bad = await evaluate_case_db(
            session,
            case_id=2,
            user_id=u2.id,
            profile={"diet": "veg", "allergens": ["peanut"]},
            expect={"no_allergen": "peanut"},
            reply="Added!",
            awaiting_confirmation=False,
            awaiting_high_value=False,
        )
        assert v_bad.passed is False
        assert any("ALLERGEN_VIOLATION:D0002" in v for v in v_bad.constraint_violations)

    await engine.dispose()
