from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.api.schemas import RestaurantMenuOut, RestaurantSearchOut
from app.db import get_db
from app.models.user import User
from app.services import catalog_service
from app.services.catalog_service import CatalogNotFoundError

router = APIRouter(prefix="/api/restaurants", tags=["catalog"])

DbSession = Annotated[AsyncSession, Depends(get_db)]
CurrentUser = Annotated[User, Depends(get_current_user)]


@router.get("", response_model=list[RestaurantSearchOut])
async def search_restaurants(
    user: CurrentUser,
    session: DbSession,
    query: str | None = None,
    cuisine: str | None = None,
    veg: bool | None = None,
    max_price: Annotated[int | None, Query(ge=0)] = None,
    min_rating: Annotated[float | None, Query(ge=0, le=5)] = None,
    max_eta_min: Annotated[int | None, Query(ge=1)] = None,
    include_closed: bool = False,
) -> list[RestaurantSearchOut]:
    """Search open restaurants in the user's city with policy and ETA filtering."""
    return await catalog_service.search_restaurants(
        session,
        user,
        query=query,
        cuisine=cuisine,
        veg=veg,
        max_price=max_price,
        min_rating=min_rating,
        max_eta_min=max_eta_min,
        include_closed=include_closed,
    )


@router.get("/{restaurant_id}/menu", response_model=RestaurantMenuOut)
async def get_menu(
    restaurant_id: str,
    user: CurrentUser,
    session: DbSession,
) -> RestaurantMenuOut:
    """Get a restaurant's menu with each dish marked allowed or blocked."""
    try:
        return await catalog_service.get_menu(session, user, restaurant_id)
    except CatalogNotFoundError as exc:
        raise HTTPException(status_code=404, detail=exc.message) from exc
