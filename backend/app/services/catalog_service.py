from sqlalchemy.ext.asyncio import AsyncSession

from app.api.schemas import DishMenuOut, RestaurantMenuOut, RestaurantSearchOut, SafeDishPreview
from app.config import get_settings
from app.models.catalog import Dish, Restaurant
from app.models.user import User
from app.policy import (
    DishInput,
    RestaurantInput,
    effective_constraints,
    evaluate_dish,
    is_restaurant_open,
)
from app.repositories import catalog_repo
from app.services.geo import estimate_eta_minutes


class CatalogNotFoundError(Exception):
    """Raised when a requested restaurant or dish does not exist."""

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


def _to_dish_input(dish: Dish) -> DishInput:
    return DishInput(
        id=dish.id,
        name=dish.name,
        veg_type=dish.veg_type,
        jain_friendly=dish.jain_friendly,
        allergens=list(dish.allergens) if dish.allergens is not None else None,
        price_paise=dish.price_paise,
        spice_level=dish.spice_level,
    )


def _to_restaurant_input(rest: Restaurant) -> RestaurantInput:
    return RestaurantInput(
        id=rest.id,
        name=rest.name,
        is_open=rest.is_open,
        open_hours=rest.open_hours,
    )


async def search_restaurants(
    session: AsyncSession,
    user: User,
    *,
    query: str | None = None,
    cuisine: str | None = None,
    veg: bool | None = None,
    max_price: int | None = None,
    min_rating: float | None = None,
    max_eta_min: int | None = None,
    include_closed: bool = False,
) -> list[RestaurantSearchOut]:
    """Search restaurants in the user's city enforcing profile + request policy constraints."""
    profile = user.profile
    settings = get_settings()

    constraints = effective_constraints(
        profile_diet=profile.diet,
        profile_allergens=profile.allergens,
        profile_budget_paise=profile.default_budget_paise,
        request_diet="veg" if veg else None,
        request_budget_paise=max_price * 100 if max_price is not None else None,
    )

    restaurants = await catalog_repo.list_restaurants_with_dishes(
        session,
        city=profile.city,
        cuisine=cuisine,
        min_rating=min_rating,
    )

    q_lower = query.strip().lower() if query and query.strip() else None
    max_price_paise = max_price * 100 if max_price is not None else None
    results: list[RestaurantSearchOut] = []

    for rest in restaurants:
        open_now = is_restaurant_open(rest.is_open, rest.open_hours)
        if not open_now and not include_closed:
            continue

        safe_dishes: list[Dish] = []
        for dish in rest.dishes:
            verdict = evaluate_dish(_to_dish_input(dish), constraints)
            if not verdict.allowed:
                continue
            if max_price_paise is not None and dish.price_paise > max_price_paise:
                continue
            safe_dishes.append(dish)

        if not safe_dishes:
            continue

        if q_lower:
            rest_match = q_lower in rest.name.lower() or q_lower in rest.cuisine.lower()
            matching_dishes = [d for d in safe_dishes if q_lower in d.name.lower()]
            if not rest_match and not matching_dishes:
                continue
            preview_pool = matching_dishes if matching_dishes else safe_dishes
        else:
            preview_pool = safe_dishes

        min_prep = min(d.prep_minutes for d in preview_pool)
        eta_min = estimate_eta_minutes(
            min_prep,
            profile.lat,
            profile.lng,
            rest.lat,
            rest.lng,
            speed_kmph=settings.avg_delivery_speed_kmph,
        )
        if max_eta_min is not None and eta_min > max_eta_min:
            continue

        preview_sorted = sorted(preview_pool, key=lambda d: (-d.rating, d.price_paise))[:5]
        results.append(
            RestaurantSearchOut(
                id=rest.id,
                name=rest.name,
                city=rest.city,
                cuisine=rest.cuisine,
                rating=rest.rating,
                is_open=open_now,
                open_hours=rest.open_hours,
                price_band=rest.price_band,
                eta_minutes=eta_min,
                safe_dish_count=len(preview_pool),
                sample_dishes=[
                    SafeDishPreview(
                        id=d.id,
                        name=d.name,
                        price=d.price_paise // 100,
                        price_paise=d.price_paise,
                        spice_level=d.spice_level,
                        prep_minutes=d.prep_minutes,
                        rating=d.rating,
                    )
                    for d in preview_sorted
                ],
            )
        )

    results.sort(key=lambda r: (-r.rating, r.eta_minutes))
    return results


async def get_menu(
    session: AsyncSession, user: User, restaurant_id: str
) -> RestaurantMenuOut:
    """Return a restaurant's menu with every dish marked allowed or blocked with reasons."""
    rest = await catalog_repo.get_restaurant_with_dishes(session, restaurant_id)
    if rest is None:
        raise CatalogNotFoundError(f"Restaurant '{restaurant_id}' not found.")

    profile = user.profile
    settings = get_settings()
    constraints = effective_constraints(
        profile_diet=profile.diet,
        profile_allergens=profile.allergens,
        profile_budget_paise=profile.default_budget_paise,
    )
    rest_input = _to_restaurant_input(rest)
    open_now = is_restaurant_open(rest.is_open, rest.open_hours)
    min_prep = min((d.prep_minutes for d in rest.dishes), default=15)
    eta_min = estimate_eta_minutes(
        min_prep,
        profile.lat,
        profile.lng,
        rest.lat,
        rest.lng,
        speed_kmph=settings.avg_delivery_speed_kmph,
    )

    menu_dishes: list[DishMenuOut] = []
    for dish in sorted(rest.dishes, key=lambda d: d.id):
        verdict = evaluate_dish(_to_dish_input(dish), constraints, restaurant=rest_input)
        menu_dishes.append(
            DishMenuOut(
                id=dish.id,
                restaurant_id=dish.restaurant_id,
                name=dish.name,
                veg_type=dish.veg_type,
                jain_friendly=dish.jain_friendly,
                spice_level=dish.spice_level,
                allergens=list(dish.allergens),
                price=dish.price_paise // 100,
                price_paise=dish.price_paise,
                prep_minutes=dish.prep_minutes,
                rating=dish.rating,
                allowed=verdict.allowed,
                blocked_reasons=[v.message for v in verdict.violations],
            )
        )

    return RestaurantMenuOut(
        id=rest.id,
        name=rest.name,
        city=rest.city,
        cuisine=rest.cuisine,
        rating=rest.rating,
        is_open=open_now,
        open_hours=rest.open_hours,
        price_band=rest.price_band,
        eta_minutes=eta_min,
        dishes=menu_dishes,
    )
