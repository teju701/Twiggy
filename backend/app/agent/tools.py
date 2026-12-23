from types import SimpleNamespace
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.user import User
from app.policy import DIET_RANK
from app.services import catalog_service, commerce_service
from app.services.catalog_service import CatalogNotFoundError
from app.services.commerce_service import CommerceError

TOOL_SCHEMAS: list[dict[str, Any]] = [
    {
        "name": "search_restaurants",
        "description": "Search open restaurants in the user's city with policy and ETA filters.",
        "parameters": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Dish, cuisine, or restaurant name"},
                "cuisine": {"type": "string"},
                "veg": {"type": "boolean"},
                "max_price": {"type": "integer", "description": "Max dish price in rupees"},
                "min_rating": {"type": "number"},
                "max_eta_min": {"type": "integer", "description": "Max delivery ETA in minutes"},
            },
        },
    },
    {
        "name": "get_menu",
        "description": "Get a restaurant's menu with each dish marked allowed or blocked.",
        "parameters": {
            "type": "object",
            "properties": {
                "restaurant_id": {"type": "string", "description": "Restaurant ID e.g. R001"},
            },
            "required": ["restaurant_id"],
        },
    },
    {
        "name": "add_to_cart",
        "description": "Set absolute quantity of a dish in the cart (0 removes).",
        "parameters": {
            "type": "object",
            "properties": {
                "dish_id": {"type": "string", "description": "Dish ID e.g. D0001"},
                "quantity": {"type": "integer", "description": "Absolute quantity (0 removes)"},
            },
            "required": ["dish_id", "quantity"],
        },
    },
    {
        "name": "view_cart",
        "description": "View current cart items, total, ETA, and safety policy report.",
        "parameters": {"type": "object", "properties": {}},
    },
    {
        "name": "preview_order",
        "description": "Preview cart and generate a confirmation_id before placing an order.",
        "parameters": {"type": "object", "properties": {}},
    },
    {
        "name": "place_order",
        "description": "Place the order using the confirmation_id from preview_order.",
        "parameters": {
            "type": "object",
            "properties": {
                "confirmation_id": {"type": "string"},
                "acknowledge_high_value": {"type": "boolean"},
            },
            "required": ["confirmation_id"],
        },
    },
    {
        "name": "track_order",
        "description": "Track live status and timeline for an order.",
        "parameters": {
            "type": "object",
            "properties": {"order_id": {"type": "string"}},
            "required": ["order_id"],
        },
    },
    {
        "name": "cancel_order",
        "description": "Cancel an order if it has not reached PREPARING.",
        "parameters": {
            "type": "object",
            "properties": {"order_id": {"type": "string"}},
            "required": ["order_id"],
        },
    },
]


def _effective_user_view(user: User, session_constraints: dict[str, Any]) -> User:
    """Return a plain detached user/profile view tightened by sticky session constraints."""
    p = user.profile
    eff_diet = p.diet
    sess_diet = session_constraints.get("diet")
    if sess_diet and DIET_RANK.get(sess_diet, -1) > DIET_RANK.get(eff_diet, -1):
        eff_diet = sess_diet

    eff_allergens = sorted(set(p.allergens) | set(session_constraints.get("allergens", [])))
    eff_budget_paise = p.default_budget_paise
    sess_budget = session_constraints.get("max_budget")
    if sess_budget is not None:
        eff_budget_paise = min(eff_budget_paise, int(sess_budget) * 100)

    profile_view = SimpleNamespace(
        user_id=p.user_id,
        name=p.name,
        address=p.address,
        city=p.city,
        lat=p.lat,
        lng=p.lng,
        diet=eff_diet,
        allergens=eff_allergens,
        default_budget_paise=eff_budget_paise,
    )
    return SimpleNamespace(id=user.id, email=user.email, profile=profile_view)  # type: ignore[return-value]


def _err(
    code: str, message: str, suggestions: list[dict[str, Any]] | None = None
) -> dict[str, Any]:
    return {"error": {"code": code, "message": message, "suggestions": suggestions or []}}


async def execute_tool(
    session: AsyncSession,
    user: User,
    name: str,
    arguments: dict[str, Any],
    session_constraints: dict[str, Any],
) -> dict[str, Any]:
    """Execute one of the 8 MCP tools with sticky session constraints applied."""
    scoped_user = _effective_user_view(user, session_constraints)
    try:
        if name == "search_restaurants":
            sess_budget = session_constraints.get("max_budget")
            sess_eta = session_constraints.get("max_eta_min")
            max_price = arguments.get("max_price")
            if sess_budget is not None:
                max_price = (
                    sess_budget if max_price is None else min(int(max_price), int(sess_budget))
                )
            max_eta = arguments.get("max_eta_min")
            if sess_eta is not None:
                max_eta = sess_eta if max_eta is None else min(int(max_eta), int(sess_eta))
            hits = await catalog_service.search_restaurants(
                session,
                scoped_user,
                query=arguments.get("query"),
                cuisine=arguments.get("cuisine"),
                veg=arguments.get("veg"),
                max_price=max_price,
                min_rating=arguments.get("min_rating"),
                max_eta_min=max_eta,
            )
            return {"restaurants": [h.model_dump() for h in hits]}

        if name == "get_menu":
            menu = await catalog_service.get_menu(
                session, scoped_user, str(arguments["restaurant_id"])
            )
            return menu.model_dump()

        if name == "add_to_cart":
            cart = await commerce_service.add_to_cart(
                session,
                scoped_user,
                dish_id=str(arguments["dish_id"]),
                quantity=int(arguments.get("quantity", 1)),
            )
            return cart.model_dump()

        if name == "view_cart":
            cart = await commerce_service.view_cart(session, scoped_user)
            return cart.model_dump()

        if name == "preview_order":
            preview = await commerce_service.preview_order(session, scoped_user)
            return preview.model_dump()

        if name == "place_order":
            order = await commerce_service.place_order(
                session,
                scoped_user,
                confirmation_id=str(arguments["confirmation_id"]),
                acknowledge_high_value=bool(arguments.get("acknowledge_high_value", False)),
            )
            return order.model_dump()

        if name == "track_order":
            order = await commerce_service.track_order(
                session, scoped_user, str(arguments["order_id"])
            )
            return order.model_dump()

        if name == "cancel_order":
            order = await commerce_service.cancel_order(
                session, scoped_user, str(arguments["order_id"])
            )
            return order.model_dump()

        return _err("UNKNOWN_TOOL", f"Tool '{name}' is not supported.")
    except (CommerceError, CatalogNotFoundError) as exc:
        code = exc.code if isinstance(exc, CommerceError) else "RESTAURANT_NOT_FOUND"
        suggestions = exc.suggestions if isinstance(exc, CommerceError) else []
        return _err(code, exc.message, suggestions)
