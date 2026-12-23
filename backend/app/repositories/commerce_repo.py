from datetime import datetime
from typing import Any

from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.commerce import Cart, CartItem, Confirmation, Order, OrderEvent


async def get_cart_with_items(session: AsyncSession, user_id: str) -> Cart | None:
    """Fetch the user's cart and items scoped by user_id."""
    stmt = (
        select(Cart)
        .options(selectinload(Cart.items))
        .where(Cart.user_id == user_id)
    )
    return await session.scalar(stmt)


async def get_or_create_cart(session: AsyncSession, user_id: str) -> Cart:
    """Fetch or create a Cart for user_id."""
    cart = await get_cart_with_items(session, user_id)
    if cart is None:
        cart = Cart(user_id=user_id, restaurant_id=None, version=1)
        session.add(cart)
        await session.flush()
        # Reload with items relationship initialized
        cart = await get_cart_with_items(session, user_id)
        assert cart is not None
    return cart


async def set_cart_item(
    session: AsyncSession,
    cart: Cart,
    *,
    restaurant_id: str,
    dish_id: str,
    quantity: int,
    unit_price_paise: int,
) -> Cart:
    """Set absolute quantity for a dish in the cart (0 removes)."""
    existing = next((item for item in cart.items if item.dish_id == dish_id), None)

    if quantity <= 0:
        if existing is not None:
            await session.delete(existing)
            await session.flush()
            cart.items = [item for item in cart.items if item.dish_id != dish_id]
        if not cart.items:
            cart.restaurant_id = None
        cart.version += 1
        await session.flush()
        return cart

    if cart.restaurant_id is None:
        cart.restaurant_id = restaurant_id

    if existing is not None:
        existing.quantity = quantity
        existing.unit_price_paise = unit_price_paise
    else:
        item = CartItem(
            cart_id=cart.id,
            dish_id=dish_id,
            quantity=quantity,
            unit_price_paise=unit_price_paise,
        )
        session.add(item)
        cart.items.append(item)

    cart.version += 1
    await session.flush()
    return cart


async def clear_cart(session: AsyncSession, cart: Cart) -> None:
    """Remove all items from a cart and reset restaurant_id."""
    await session.execute(delete(CartItem).where(CartItem.cart_id == cart.id))
    cart.items = []
    cart.restaurant_id = None
    cart.version += 1
    await session.flush()


async def create_confirmation(
    session: AsyncSession,
    *,
    user_id: str,
    cart_id: str,
    cart_hash: str,
    total_paise: int,
    high_value: bool,
    expires_at: datetime,
) -> Confirmation:
    """Create a single-use expiring confirmation record."""
    conf = Confirmation(
        user_id=user_id,
        cart_id=cart_id,
        cart_hash=cart_hash,
        total_paise=total_paise,
        high_value=high_value,
        expires_at=expires_at,
    )
    session.add(conf)
    await session.flush()
    return conf


async def get_confirmation_for_user(
    session: AsyncSession, confirmation_id: str, user_id: str
) -> Confirmation | None:
    """Fetch a confirmation scoped by user_id."""
    stmt = select(Confirmation).where(
        Confirmation.id == confirmation_id,
        Confirmation.user_id == user_id,
    )
    return await session.scalar(stmt)


async def consume_confirmation_atomic(
    session: AsyncSession,
    *,
    confirmation_id: str,
    user_id: str,
    cart_hash: str,
    now_utc: datetime,
) -> bool:
    """Atomically mark a valid, unexpired, unused confirmation as used."""
    stmt = (
        update(Confirmation)
        .where(
            Confirmation.id == confirmation_id,
            Confirmation.user_id == user_id,
            Confirmation.cart_hash == cart_hash,
            Confirmation.used_at.is_(None),
            Confirmation.expires_at > now_utc,
        )
        .values(used_at=now_utc)
    )
    result = await session.execute(stmt)
    return (result.rowcount or 0) == 1


async def create_order(
    session: AsyncSession,
    *,
    user_id: str,
    restaurant_id: str,
    confirmation_id: str,
    total_paise: int,
    eta_minutes: int,
    items_snapshot: list[dict[str, Any]],
    placed_at: datetime,
) -> Order:
    """Create an Order and its initial PLACED OrderEvent."""
    order = Order(
        user_id=user_id,
        restaurant_id=restaurant_id,
        confirmation_id=confirmation_id,
        status="PLACED",
        total_paise=total_paise,
        eta_minutes=eta_minutes,
        items_snapshot=items_snapshot,
        placed_at=placed_at,
    )
    event = OrderEvent(
        order=order,
        status="PLACED",
        note="Order placed",
        occurred_at=placed_at,
    )
    session.add(order)
    session.add(event)
    await session.flush()
    return order


async def get_order_for_user(
    session: AsyncSession, order_id: str, user_id: str
) -> Order | None:
    """Fetch an order scoped by user_id."""
    stmt = select(Order).where(Order.id == order_id, Order.user_id == user_id)
    return await session.scalar(stmt)


async def list_orders_for_user(session: AsyncSession, user_id: str) -> list[Order]:
    """List recent orders for user_id."""
    stmt = (
        select(Order)
        .where(Order.user_id == user_id)
        .order_by(Order.placed_at.desc())
    )
    result = await session.scalars(stmt)
    return list(result.all())


async def mark_order_cancelled(
    session: AsyncSession, order: Order, cancelled_at: datetime
) -> Order:
    """Mark an order cancelled and record an OrderEvent."""
    order.status = "CANCELLED"
    order.cancelled_at = cancelled_at
    session.add(
        OrderEvent(
            order_id=order.id,
            status="CANCELLED",
            note="Cancelled by user",
            occurred_at=cancelled_at,
        )
    )
    await session.flush()
    return order
