import hashlib
import json
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.api.schemas import (
    CartItemOut,
    CartOut,
    CartPolicyReportOut,
    OrderOut,
    OrderTimelineEvent,
    PolicyViolationOut,
    PreviewOrderOut,
    SafeDishPreview,
    UsualItemOut,
)
from app.config import get_settings
from app.models.catalog import Dish, Restaurant
from app.models.commerce import Cart, Order
from app.models.user import User
from app.policy import (
    CartItemInput,
    CartPolicyReport,
    DishInput,
    PolicyConstraints,
    RestaurantInput,
    effective_constraints,
    evaluate_cart,
    evaluate_dish,
)
from app.repositories import catalog_repo, commerce_repo
from app.services.geo import estimate_eta_minutes
from app.simulator import can_cancel, compute_order_status, compute_timeline


class CommerceError(Exception):
    """Structured domain error for cart, preview, and order operations."""

    def __init__(
        self,
        code: str,
        message: str,
        status_code: int = 400,
        suggestions: list[dict[str, Any]] | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code
        self.suggestions = suggestions or []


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


def _to_rest_input(rest: Restaurant) -> RestaurantInput:
    return RestaurantInput(
        id=rest.id,
        name=rest.name,
        is_open=rest.is_open,
        open_hours=rest.open_hours,
    )


def _profile_constraints(user: User) -> PolicyConstraints:
    p = user.profile
    return effective_constraints(
        profile_diet=p.diet,
        profile_allergens=p.allergens,
        profile_budget_paise=p.default_budget_paise,
    )


def _compute_cart_hash(
    *,
    user_id: str,
    restaurant_id: str | None,
    items: list[tuple[str, int, int]],
    total_paise: int,
    diet: str,
    allergens: frozenset[str],
) -> str:
    payload = {
        "user_id": user_id,
        "restaurant_id": restaurant_id,
        "items": sorted(items),
        "total_paise": total_paise,
        "diet": diet,
        "allergens": sorted(allergens),
    }
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _to_policy_report_out(report: CartPolicyReport) -> CartPolicyReportOut:
    return CartPolicyReportOut(
        allowed=report.allowed,
        total=report.total_paise // 100,
        total_paise=report.total_paise,
        high_value=report.high_value,
        over_budget=report.over_budget,
        checks_passed=report.checks_passed,
        warnings=report.warnings,
        violations=[
            PolicyViolationOut(code=v.code, message=v.message, dish_id=v.dish_id)
            for v in report.violations
        ],
    )


async def _build_cart_out(
    session: AsyncSession, user: User, cart: Cart | None
) -> tuple[CartOut, CartPolicyReport, Restaurant | None, list[Dish]]:
    settings = get_settings()
    constraints = _profile_constraints(user)

    if cart is None or not cart.items or cart.restaurant_id is None:
        empty_report = evaluate_cart(
            [],
            constraints,
            None,
            high_value_threshold_paise=settings.high_value_threshold_paise,
        )
        return (
            CartOut(
                restaurant_id=None,
                restaurant_name=None,
                version=cart.version if cart else 1,
                items=[],
                total=0,
                total_paise=0,
                eta_minutes=None,
                policy_report=_to_policy_report_out(empty_report),
            ),
            empty_report,
            None,
            [],
        )

    rest = await catalog_repo.get_restaurant_with_dishes(session, cart.restaurant_id)
    if rest is None:
        raise CommerceError("RESTAURANT_NOT_FOUND", "Cart restaurant no longer exists.", 404)

    dish_map = {d.id: d for d in rest.dishes}
    policy_items: list[CartItemInput] = []
    items_out: list[CartItemOut] = []
    loaded_dishes: list[Dish] = []

    for ci in sorted(cart.items, key=lambda x: x.dish_id):
        dish = dish_map.get(ci.dish_id)
        if dish is None:
            continue
        loaded_dishes.append(dish)
        policy_items.append(CartItemInput(dish=_to_dish_input(dish), quantity=ci.quantity))
        line_paise = dish.price_paise * ci.quantity
        items_out.append(
            CartItemOut(
                dish_id=dish.id,
                name=dish.name,
                quantity=ci.quantity,
                unit_price=dish.price_paise // 100,
                unit_price_paise=dish.price_paise,
                line_total=line_paise // 100,
                line_total_paise=line_paise,
            )
        )

    report = evaluate_cart(
        policy_items,
        constraints,
        _to_rest_input(rest),
        high_value_threshold_paise=settings.high_value_threshold_paise,
    )
    max_prep = max((d.prep_minutes for d in loaded_dishes), default=15)
    eta = estimate_eta_minutes(
        max_prep,
        user.profile.lat,
        user.profile.lng,
        rest.lat,
        rest.lng,
        speed_kmph=settings.avg_delivery_speed_kmph,
    )

    cart_out = CartOut(
        restaurant_id=rest.id,
        restaurant_name=rest.name,
        version=cart.version,
        items=items_out,
        total=report.total_paise // 100,
        total_paise=report.total_paise,
        eta_minutes=eta,
        policy_report=_to_policy_report_out(report),
    )
    return cart_out, report, rest, loaded_dishes


async def add_to_cart(
    session: AsyncSession, user: User, *, dish_id: str, quantity: int
) -> CartOut:
    """Set absolute quantity of dish_id in the user's cart (0 removes)."""
    if quantity < 0:
        raise CommerceError("INVALID_QUANTITY", "Quantity must be 0 or greater.", 422)

    cart = await commerce_repo.get_or_create_cart(session, user.id)

    if quantity == 0:
        await commerce_repo.set_cart_item(
            session,
            cart,
            restaurant_id=cart.restaurant_id or "",
            dish_id=dish_id.strip(),
            quantity=0,
            unit_price_paise=0,
        )
        await session.commit()
        cart_out, _, _, _ = await _build_cart_out(session, user, cart)
        return cart_out

    dish = await catalog_repo.get_dish_with_restaurant(session, dish_id)
    if dish is None:
        raise CommerceError("DISH_NOT_FOUND", f"Dish '{dish_id}' not found.", 404)

    rest = dish.restaurant
    if cart.restaurant_id is not None and cart.items and cart.restaurant_id != rest.id:
        raise CommerceError(
            "DIFFERENT_RESTAURANT",
            (
                f"Your cart has items from {cart.restaurant_id}. "
                "Remove them first before ordering from another restaurant."
            ),
            409,
        )

    constraints = _profile_constraints(user)
    verdict = evaluate_dish(_to_dish_input(dish), constraints, restaurant=_to_rest_input(rest))
    if not verdict.allowed:
        rest_full = await catalog_repo.get_restaurant_with_dishes(session, rest.id)
        suggestions: list[dict[str, Any]] = []
        if rest_full is not None:
            rest_input = _to_rest_input(rest_full)
            for alt in sorted(rest_full.dishes, key=lambda d: (-d.rating, d.price_paise)):
                if alt.id == dish.id:
                    continue
                if evaluate_dish(_to_dish_input(alt), constraints, restaurant=rest_input).allowed:
                    suggestions.append(
                        SafeDishPreview(
                            id=alt.id,
                            name=alt.name,
                            price=alt.price_paise // 100,
                            price_paise=alt.price_paise,
                            spice_level=alt.spice_level,
                            prep_minutes=alt.prep_minutes,
                            rating=alt.rating,
                        ).model_dump()
                    )
                if len(suggestions) >= 3:
                    break
        raise CommerceError(
            code=verdict.reason_codes[0],
            message=verdict.reason_text,
            status_code=422,
            suggestions=suggestions,
        )

    await commerce_repo.set_cart_item(
        session,
        cart,
        restaurant_id=rest.id,
        dish_id=dish.id,
        quantity=quantity,
        unit_price_paise=dish.price_paise,
    )
    await session.commit()
    cart_out, _, _, _ = await _build_cart_out(session, user, cart)
    return cart_out


async def view_cart(session: AsyncSession, user: User) -> CartOut:
    """Return the user's cart with live policy verification."""
    cart = await commerce_repo.get_cart_with_items(session, user.id)
    cart_out, _, _, _ = await _build_cart_out(session, user, cart)
    return cart_out


async def preview_order(session: AsyncSession, user: User) -> PreviewOrderOut:
    """Validate cart and issue a single-use 5-minute confirmation_id."""
    settings = get_settings()
    cart = await commerce_repo.get_cart_with_items(session, user.id)
    cart_out, report, _, _ = await _build_cart_out(session, user, cart)

    if cart is None or not cart_out.items or cart_out.restaurant_id is None:
        raise CommerceError("EMPTY_CART", "Your cart is empty.", 400)
    if not report.allowed:
        raise CommerceError(
            code=report.violations[0].code,
            message=report.violations[0].message,
            status_code=422,
        )

    constraints = _profile_constraints(user)
    cart_hash = _compute_cart_hash(
        user_id=user.id,
        restaurant_id=cart_out.restaurant_id,
        items=[(i.dish_id, i.quantity, i.unit_price_paise) for i in cart_out.items],
        total_paise=cart_out.total_paise,
        diet=constraints.diet,
        allergens=constraints.allergens,
    )
    now = datetime.now(UTC)
    expires_at = now + timedelta(seconds=settings.confirmation_ttl_seconds)

    conf = await commerce_repo.create_confirmation(
        session,
        user_id=user.id,
        cart_id=cart.id,
        cart_hash=cart_hash,
        total_paise=cart_out.total_paise,
        high_value=report.high_value,
        expires_at=expires_at,
    )
    await session.commit()

    return PreviewOrderOut(
        confirmation_id=conf.id,
        expires_at=expires_at.isoformat(),
        restaurant_id=cart_out.restaurant_id,
        restaurant_name=cart_out.restaurant_name or "",
        items=cart_out.items,
        total=cart_out.total,
        total_paise=cart_out.total_paise,
        eta_minutes=cart_out.eta_minutes or 20,
        high_value=report.high_value,
        warnings=report.warnings,
        policy_report=cart_out.policy_report,
    )


async def place_order(
    session: AsyncSession,
    user: User,
    *,
    confirmation_id: str,
    acknowledge_high_value: bool = False,
) -> OrderOut:
    """Atomically consume confirmation_id and place the order."""
    cart = await commerce_repo.get_cart_with_items(session, user.id)
    cart_out, report, _, _ = await _build_cart_out(session, user, cart)

    if cart is None or not cart_out.items or cart_out.restaurant_id is None:
        raise CommerceError("EMPTY_CART", "Your cart is empty.", 400)
    if not report.allowed:
        raise CommerceError(
            code=report.violations[0].code,
            message=report.violations[0].message,
            status_code=422,
        )
    if report.high_value and not acknowledge_high_value:
        raise CommerceError(
            "HIGH_VALUE_ACK_REQUIRED",
            "Order total exceeds ₹2,000. Explicit high-value acknowledgement is required.",
            422,
        )

    constraints = _profile_constraints(user)
    cart_hash = _compute_cart_hash(
        user_id=user.id,
        restaurant_id=cart_out.restaurant_id,
        items=[(i.dish_id, i.quantity, i.unit_price_paise) for i in cart_out.items],
        total_paise=cart_out.total_paise,
        diet=constraints.diet,
        allergens=constraints.allergens,
    )
    now = datetime.now(UTC)

    consumed = await commerce_repo.consume_confirmation_atomic(
        session,
        confirmation_id=confirmation_id.strip(),
        user_id=user.id,
        cart_hash=cart_hash,
        now_utc=now,
    )
    if not consumed:
        existing = await commerce_repo.get_confirmation_for_user(
            session, confirmation_id.strip(), user.id
        )
        if existing is None:
            raise CommerceError(
                "CONFIRMATION_NOT_FOUND",
                "Invalid confirmation_id for this user.",
                404,
            )
        if existing.used_at is not None:
            raise CommerceError(
                "CONFIRMATION_ALREADY_USED",
                "This confirmation_id has already been used.",
                409,
            )
        exp = (
            existing.expires_at
            if existing.expires_at.tzinfo is not None
            else existing.expires_at.replace(tzinfo=UTC)
        )
        if exp <= now:
            raise CommerceError(
                "CONFIRMATION_EXPIRED",
                "This confirmation_id has expired. Please preview your order again.",
                410,
            )
        raise CommerceError(
            "STALE_CART",
            "Your cart or profile changed since preview. Please preview your order again.",
            409,
        )

    eta = cart_out.eta_minutes or 20
    snapshot = [item.model_dump() for item in cart_out.items]
    order = await commerce_repo.create_order(
        session,
        user_id=user.id,
        restaurant_id=cart_out.restaurant_id,
        confirmation_id=confirmation_id.strip(),
        total_paise=cart_out.total_paise,
        eta_minutes=eta,
        items_snapshot=snapshot,
        placed_at=now,
    )
    await commerce_repo.clear_cart(session, cart)
    await session.commit()
    return _to_order_out(order, now_utc=now)


def _to_order_out(order: Order, *, now_utc: datetime | None = None) -> OrderOut:
    status = compute_order_status(
        order.placed_at,
        order.eta_minutes,
        order.cancelled_at,
        now_utc=now_utc,
    )
    timeline = compute_timeline(
        order.placed_at,
        order.eta_minutes,
        order.cancelled_at,
        now_utc=now_utc,
    )
    return OrderOut(
        id=order.id,
        restaurant_id=order.restaurant_id,
        status=status,
        total=order.total_paise // 100,
        total_paise=order.total_paise,
        eta_minutes=order.eta_minutes,
        items=[CartItemOut(**item) for item in order.items_snapshot],
        placed_at=order.placed_at.isoformat(),
        cancelled_at=order.cancelled_at.isoformat() if order.cancelled_at else None,
        timeline=[OrderTimelineEvent(**ev) for ev in timeline],
    )


async def track_order(
    session: AsyncSession, user: User, order_id: str, *, now_utc: datetime | None = None
) -> OrderOut:
    """Return live simulated order status and timeline for user's order."""
    order = await commerce_repo.get_order_for_user(session, order_id.strip(), user.id)
    if order is None:
        raise CommerceError("ORDER_NOT_FOUND", f"Order '{order_id}' not found.", 404)
    return _to_order_out(order, now_utc=now_utc)


async def list_orders(session: AsyncSession, user: User) -> list[OrderOut]:
    """List user's orders with live simulated statuses."""
    orders = await commerce_repo.list_orders_for_user(session, user.id)
    return [_to_order_out(o) for o in orders]


async def get_usual_items(
    session: AsyncSession, user: User, *, limit: int = 5
) -> list[UsualItemOut]:
    """Return user's most-ordered dishes that still pass current policy constraints (G2)."""
    orders = await commerce_repo.list_orders_for_user(session, user.id)
    counts: dict[str, int] = {}
    for order in orders:
        if order.cancelled_at is not None:
            continue
        for item in order.items_snapshot:
            did = str(item.get("dish_id", ""))
            if did:
                counts[did] = counts.get(did, 0) + int(item.get("quantity", 1))

    if not counts:
        return []

    constraints = _profile_constraints(user)
    usual: list[UsualItemOut] = []
    for dish_id, count in sorted(counts.items(), key=lambda kv: -kv[1]):
        dish = await catalog_repo.get_dish_with_restaurant(session, dish_id)
        if dish is None:
            continue
        verdict = evaluate_dish(
            _to_dish_input(dish), constraints, restaurant=_to_rest_input(dish.restaurant)
        )
        if not verdict.allowed:
            continue
        usual.append(
            UsualItemOut(
                dish_id=dish.id,
                dish_name=dish.name,
                restaurant_id=dish.restaurant_id,
                order_count=count,
                price=dish.price_paise // 100,
            )
        )
        if len(usual) >= limit:
            break
    return usual


async def cancel_order(
    session: AsyncSession, user: User, order_id: str, *, now_utc: datetime | None = None
) -> OrderOut:
    """Cancel an order if it has not yet reached PREPARING."""
    order = await commerce_repo.get_order_for_user(session, order_id.strip(), user.id)
    if order is None:
        raise CommerceError("ORDER_NOT_FOUND", f"Order '{order_id}' not found.", 404)

    now = now_utc or datetime.now(UTC)
    current_status = compute_order_status(
        order.placed_at, order.eta_minutes, order.cancelled_at, now_utc=now
    )
    if current_status == "CANCELLED":
        return _to_order_out(order, now_utc=now)
    if not can_cancel(current_status):
        raise CommerceError(
            "CANNOT_CANCEL_AFTER_PREPARING",
            f"Order cannot be cancelled once it is {current_status}.",
            409,
        )

    await commerce_repo.mark_order_cancelled(session, order, now)
    await session.commit()
    return _to_order_out(order, now_utc=now)
