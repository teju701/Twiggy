import asyncio
from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.api.schemas import (
    CartItemSetRequest,
    CartOut,
    OrderOut,
    PlaceOrderRequest,
    PreviewOrderOut,
    UsualItemOut,
)
from app.db import get_db
from app.models.user import User
from app.services import commerce_service
from app.services.commerce_service import CommerceError

router = APIRouter(prefix="/api", tags=["commerce"])

DbSession = Annotated[AsyncSession, Depends(get_db)]
CurrentUser = Annotated[User, Depends(get_current_user)]


def _raise_http(exc: CommerceError) -> HTTPException:
    return HTTPException(
        status_code=exc.status_code,
        detail={"code": exc.code, "message": exc.message, "suggestions": exc.suggestions},
    )


@router.get("/cart", response_model=CartOut)
async def get_cart(user: CurrentUser, session: DbSession) -> CartOut:
    """View the authenticated user's cart and safety receipt."""
    try:
        return await commerce_service.view_cart(session, user)
    except CommerceError as exc:
        raise _raise_http(exc) from exc


@router.post("/cart/items", response_model=CartOut)
async def set_cart_item(
    payload: CartItemSetRequest, user: CurrentUser, session: DbSession
) -> CartOut:
    """Add or update dish quantity in the user's cart (0 removes)."""
    try:
        return await commerce_service.add_to_cart(
            session, user, dish_id=payload.dish_id, quantity=payload.quantity
        )
    except CommerceError as exc:
        raise _raise_http(exc) from exc


@router.post("/orders/preview", response_model=PreviewOrderOut)
async def preview_order(user: CurrentUser, session: DbSession) -> PreviewOrderOut:
    """Preview cart and generate a single-use expiring confirmation_id."""
    try:
        return await commerce_service.preview_order(session, user)
    except CommerceError as exc:
        raise _raise_http(exc) from exc


@router.post("/orders", response_model=OrderOut, status_code=201)
async def place_order(
    payload: PlaceOrderRequest, user: CurrentUser, session: DbSession
) -> OrderOut:
    """Place an order using a valid confirmation_id from preview_order."""
    try:
        return await commerce_service.place_order(
            session,
            user,
            confirmation_id=payload.confirmation_id,
            acknowledge_high_value=payload.acknowledge_high_value,
        )
    except CommerceError as exc:
        raise _raise_http(exc) from exc


@router.get("/orders", response_model=list[OrderOut])
async def list_orders(user: CurrentUser, session: DbSession) -> list[OrderOut]:
    """List the authenticated user's orders."""
    return await commerce_service.list_orders(session, user)


@router.get("/orders/usual", response_model=list[UsualItemOut])
async def get_usual_orders(user: CurrentUser, session: DbSession) -> list[UsualItemOut]:
    """Return policy-checked usual dishes from the user's past orders (G2)."""
    return await commerce_service.get_usual_items(session, user)


@router.get("/orders/{order_id}", response_model=OrderOut)
async def track_order(order_id: str, user: CurrentUser, session: DbSession) -> OrderOut:
    """Track an order's live simulated status and timeline."""
    try:
        return await commerce_service.track_order(session, user, order_id)
    except CommerceError as exc:
        raise _raise_http(exc) from exc


@router.get("/orders/{order_id}/stream")
async def stream_order_status(
    order_id: str,
    user: CurrentUser,
    session: DbSession,
    poll_interval_seconds: Annotated[float, Query(ge=0.05, le=10.0)] = 2.0,
    max_ticks: Annotated[int | None, Query(ge=1, le=200)] = None,
) -> StreamingResponse:
    """Stream live simulated order status updates over SSE."""
    try:
        initial = await commerce_service.track_order(session, user, order_id)
    except CommerceError as exc:
        raise _raise_http(exc) from exc

    async def _generator() -> AsyncIterator[str]:
        ticks = 0
        last_status = ""
        current = initial
        while True:
            if current.status != last_status:
                yield f"event: status\ndata: {current.model_dump_json()}\n\n"
                last_status = current.status
            ticks += 1
            if current.status in {"DELIVERED", "CANCELLED"}:
                break
            if max_ticks is not None and ticks >= max_ticks:
                break
            await asyncio.sleep(poll_interval_seconds)
            current = await commerce_service.track_order(session, user, order_id)

    return StreamingResponse(_generator(), media_type="text/event-stream")


@router.post("/orders/{order_id}/cancel", response_model=OrderOut)
async def cancel_order(order_id: str, user: CurrentUser, session: DbSession) -> OrderOut:
    """Cancel an order before it enters PREPARING."""
    try:
        return await commerce_service.cancel_order(session, user, order_id)
    except CommerceError as exc:
        raise _raise_http(exc) from exc
