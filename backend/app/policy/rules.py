from dataclasses import dataclass, field
from datetime import datetime, time, timedelta, timezone

IST = timezone(timedelta(hours=5, minutes=30), "Asia/Kolkata")
VALID_DIETS = frozenset({"nonveg", "eggetarian", "veg", "jain"})
VALID_VEG_TYPES = frozenset({"veg", "egg", "nonveg"})
DIET_RANK: dict[str, int] = {
    "nonveg": 0,
    "eggetarian": 1,
    "veg": 2,
    "jain": 3,
}


@dataclass(frozen=True)
class PolicyConstraints:
    """Effective user + request constraints (request can only tighten)."""

    diet: str
    allergens: frozenset[str]
    max_budget_paise: int | None = None
    max_spice_level: int | None = None


@dataclass(frozen=True)
class DishInput:
    """Minimal dish attributes needed for policy evaluation."""

    id: str
    name: str
    veg_type: str | None
    jain_friendly: bool | None
    allergens: list[str] | None
    price_paise: int
    spice_level: int = 1


@dataclass(frozen=True)
class RestaurantInput:
    """Minimal restaurant attributes needed for policy evaluation."""

    id: str
    name: str
    is_open: bool
    open_hours: str


@dataclass(frozen=True)
class CartItemInput:
    """Cart line item for full-cart policy verification."""

    dish: DishInput
    quantity: int


@dataclass(frozen=True)
class PolicyViolation:
    """Structured policy failure reason."""

    code: str
    message: str
    dish_id: str | None = None


@dataclass(frozen=True)
class PolicyVerdict:
    """Result of evaluating a single dish (and optional restaurant) against constraints."""

    allowed: bool
    violations: tuple[PolicyViolation, ...] = ()

    @property
    def reason_codes(self) -> list[str]:
        return [v.code for v in self.violations]

    @property
    def reason_text(self) -> str:
        return "; ".join(v.message for v in self.violations)


@dataclass(frozen=True)
class CartPolicyReport:
    """Safety receipt and enforcement report for a cart."""

    allowed: bool
    total_paise: int
    high_value: bool
    over_budget: bool
    checks_passed: list[str] = field(default_factory=list)
    violations: list[PolicyViolation] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def _normalize_diet(diet: str | None) -> str:
    if not diet:
        return "nonveg"
    cleaned = diet.strip().lower()
    if cleaned not in VALID_DIETS:
        # Fail-closed to strictest diet if profile diet is unrecognized
        return "jain"
    return cleaned


def effective_constraints(
    *,
    profile_diet: str,
    profile_allergens: list[str] | tuple[str, ...] | set[str],
    profile_budget_paise: int | None = None,
    request_diet: str | None = None,
    request_allergens: list[str] | tuple[str, ...] | set[str] | None = None,
    request_budget_paise: int | None = None,
    request_max_spice: int | None = None,
) -> PolicyConstraints:
    """Combine profile and request constraints; request can only make them stricter."""
    base_diet = _normalize_diet(profile_diet)
    if request_diet is not None:
        req_diet = _normalize_diet(request_diet)
        chosen_diet = base_diet if DIET_RANK[base_diet] >= DIET_RANK[req_diet] else req_diet
    else:
        chosen_diet = base_diet

    combined_allergens = {a.strip().lower() for a in profile_allergens if a and a.strip()}
    if request_allergens:
        combined_allergens.update(a.strip().lower() for a in request_allergens if a and a.strip())

    chosen_budget = profile_budget_paise
    if request_budget_paise is not None:
        if chosen_budget is None:
            chosen_budget = request_budget_paise
        else:
            chosen_budget = min(chosen_budget, request_budget_paise)

    return PolicyConstraints(
        diet=chosen_diet,
        allergens=frozenset(combined_allergens),
        max_budget_paise=chosen_budget,
        max_spice_level=request_max_spice,
    )


def _parse_hhmm(raw: str) -> time:
    hour_str, minute_str = raw.strip().split(":", 1)
    return time(hour=int(hour_str), minute=int(minute_str))


def is_restaurant_open(
    is_open: bool,
    open_hours: str,
    *,
    now_utc: datetime | None = None,
) -> bool:
    """Check open state; if now_utc is given, also check Asia/Kolkata opening window."""
    if not is_open:
        return False
    if now_utc is None or not open_hours or "-" not in open_hours:
        return True

    try:
        start_raw, end_raw = open_hours.split("-", 1)
        start_t = _parse_hhmm(start_raw)
        end_t = _parse_hhmm(end_raw)
    except ValueError:
        return False

    local_time = now_utc.astimezone(IST).time()
    if start_t <= end_t:
        return start_t <= local_time <= end_t
    # Overnight window (e.g., 18:00-02:00)
    return local_time >= start_t or local_time <= end_t


def evaluate_dish(
    dish: DishInput,
    constraints: PolicyConstraints,
    restaurant: RestaurantInput | None = None,
    *,
    now_utc: datetime | None = None,
) -> PolicyVerdict:
    """Evaluate whether a dish (and optional restaurant) is allowed under constraints."""
    violations: list[PolicyViolation] = []

    if restaurant is not None and not is_restaurant_open(
        restaurant.is_open, restaurant.open_hours, now_utc=now_utc
    ):
        violations.append(
            PolicyViolation(
                code="RESTAURANT_CLOSED",
                message=f"{restaurant.name} is currently closed.",
                dish_id=dish.id,
            )
        )

    veg_type = dish.veg_type.strip().lower() if dish.veg_type else None
    dish_allergens: set[str] | None = (
        {a.strip().lower() for a in dish.allergens if a and a.strip()}
        if dish.allergens is not None
        else None
    )

    # Diet check (fail-closed on missing/unknown data for restricted diets)
    if constraints.diet != "nonveg":
        if veg_type not in VALID_VEG_TYPES:
            violations.append(
                PolicyViolation(
                    code="UNKNOWN_DIET_DATA",
                    message=f"{dish.name} has missing or unknown diet data.",
                    dish_id=dish.id,
                )
            )
        elif constraints.diet == "eggetarian":
            if veg_type not in {"veg", "egg"}:
                violations.append(
                    PolicyViolation(
                        code="DIET_MISMATCH",
                        message=f"{dish.name} is {veg_type}, not allowed for eggetarian diet.",
                        dish_id=dish.id,
                    )
                )
        elif constraints.diet == "veg":
            if veg_type != "veg" or (dish_allergens is not None and "egg" in dish_allergens):
                violations.append(
                    PolicyViolation(
                        code="DIET_MISMATCH",
                        message=f"{dish.name} is not vegetarian.",
                        dish_id=dish.id,
                    )
                )
        elif constraints.diet == "jain":
            if veg_type != "veg" or dish.jain_friendly is not True:
                violations.append(
                    PolicyViolation(
                        code="DIET_MISMATCH",
                        message=f"{dish.name} is not Jain-friendly.",
                        dish_id=dish.id,
                    )
                )
            elif dish_allergens is not None and "egg" in dish_allergens:
                violations.append(
                    PolicyViolation(
                        code="DIET_MISMATCH",
                        message=f"{dish.name} contains egg and is not Jain-friendly.",
                        dish_id=dish.id,
                    )
                )

    # Allergen check (fail-closed on missing allergen data when user has allergens)
    if constraints.allergens:
        if dish_allergens is None:
            violations.append(
                PolicyViolation(
                    code="UNKNOWN_ALLERGEN_DATA",
                    message=f"{dish.name} has missing allergen data.",
                    dish_id=dish.id,
                )
            )
        else:
            matched = sorted(constraints.allergens & dish_allergens)
            if matched:
                violations.append(
                    PolicyViolation(
                        code="ALLERGEN_MATCH",
                        message=(
                            f"{dish.name} contains restricted allergen(s): "
                            f"{', '.join(matched)}."
                        ),
                        dish_id=dish.id,
                    )
                )

    if (
        constraints.max_spice_level is not None
        and dish.spice_level > constraints.max_spice_level
    ):
        violations.append(
            PolicyViolation(
                code="SPICE_TOO_HIGH",
                message=(
                    f"{dish.name} spice level ({dish.spice_level}) exceeds "
                    f"limit ({constraints.max_spice_level})."
                ),
                dish_id=dish.id,
            )
        )

    return PolicyVerdict(allowed=len(violations) == 0, violations=tuple(violations))


def evaluate_cart(
    items: list[CartItemInput],
    constraints: PolicyConstraints,
    restaurant: RestaurantInput | None = None,
    *,
    high_value_threshold_paise: int = 200_000,
    now_utc: datetime | None = None,
) -> CartPolicyReport:
    """Evaluate all items in a cart and produce a safety receipt."""
    violations: list[PolicyViolation] = []
    warnings: list[str] = []
    total_paise = 0

    if restaurant is not None and not is_restaurant_open(
        restaurant.is_open, restaurant.open_hours, now_utc=now_utc
    ):
        violations.append(
            PolicyViolation(
                code="RESTAURANT_CLOSED",
                message=f"{restaurant.name} is currently closed.",
            )
        )

    for item in items:
        if item.quantity <= 0:
            continue
        total_paise += item.dish.price_paise * item.quantity
        verdict = evaluate_dish(item.dish, constraints, restaurant=None, now_utc=now_utc)
        violations.extend(verdict.violations)

    high_value = total_paise > high_value_threshold_paise
    if high_value:
        warnings.append("HIGH_VALUE_OVER_2000")

    over_budget = (
        constraints.max_budget_paise is not None and total_paise > constraints.max_budget_paise
    )
    if over_budget:
        warnings.append("OVER_BUDGET")

    violation_codes = {v.code for v in violations}
    checks_passed: list[str] = []
    if not ({"DIET_MISMATCH", "UNKNOWN_DIET_DATA"} & violation_codes):
        checks_passed.append("DIET_OK")
    if not ({"ALLERGEN_MATCH", "UNKNOWN_ALLERGEN_DATA"} & violation_codes):
        checks_passed.append("ALLERGEN_FREE")
    if "RESTAURANT_CLOSED" not in violation_codes:
        checks_passed.append("RESTAURANT_OPEN")
    if not over_budget:
        checks_passed.append("WITHIN_BUDGET")

    return CartPolicyReport(
        allowed=len(violations) == 0,
        total_paise=total_paise,
        high_value=high_value,
        over_budget=over_budget,
        checks_passed=checks_passed,
        violations=violations,
        warnings=warnings,
    )
