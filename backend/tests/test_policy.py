from datetime import UTC, datetime

from app.policy import (
    CartItemInput,
    DishInput,
    RestaurantInput,
    effective_constraints,
    evaluate_cart,
    evaluate_dish,
    is_restaurant_open,
)


def _dish(
    *,
    dish_id: str = "D0001",
    name: str = "Test Dish",
    veg_type: str | None = "veg",
    jain_friendly: bool | None = True,
    allergens: list[str] | None = None,
    price_paise: int = 25_000,
    spice_level: int = 2,
) -> DishInput:
    return DishInput(
        id=dish_id,
        name=name,
        veg_type=veg_type,
        jain_friendly=jain_friendly,
        allergens=[] if allergens is None else allergens,
        price_paise=price_paise,
        spice_level=spice_level,
    )


def test_diet_hierarchy_and_fail_closed() -> None:
    veg_only = _dish(veg_type="veg", jain_friendly=False)
    jain_dish = _dish(veg_type="veg", jain_friendly=True)
    egg_dish = _dish(veg_type="egg", jain_friendly=False, allergens=["egg"])
    nonveg_dish = _dish(veg_type="nonveg", jain_friendly=False)

    c_jain = effective_constraints(profile_diet="jain", profile_allergens=[])
    assert evaluate_dish(jain_dish, c_jain).allowed is True
    assert evaluate_dish(veg_only, c_jain).allowed is False
    assert evaluate_dish(egg_dish, c_jain).allowed is False
    assert evaluate_dish(nonveg_dish, c_jain).allowed is False

    c_veg = effective_constraints(profile_diet="veg", profile_allergens=[])
    assert evaluate_dish(veg_only, c_veg).allowed is True
    assert evaluate_dish(egg_dish, c_veg).allowed is False
    assert evaluate_dish(nonveg_dish, c_veg).allowed is False

    c_egg = effective_constraints(profile_diet="eggetarian", profile_allergens=[])
    assert evaluate_dish(veg_only, c_egg).allowed is True
    assert evaluate_dish(egg_dish, c_egg).allowed is True
    assert evaluate_dish(nonveg_dish, c_egg).allowed is False

    c_nonveg = effective_constraints(profile_diet="nonveg", profile_allergens=[])
    assert evaluate_dish(nonveg_dish, c_nonveg).allowed is True

    # Missing/unknown veg_type fails closed for restricted users
    unknown = _dish(veg_type=None, jain_friendly=None)
    verdict = evaluate_dish(unknown, c_veg)
    assert verdict.allowed is False
    assert "UNKNOWN_DIET_DATA" in verdict.reason_codes


def test_request_constraints_can_only_tighten_never_loosen() -> None:
    c = effective_constraints(
        profile_diet="veg",
        profile_allergens=["peanut"],
        profile_budget_paise=40_000,
        request_diet="nonveg",  # attempt to loosen -> ignored
        request_allergens=["dairy"],  # adds dairy
        request_budget_paise=60_000,  # attempt to raise -> ignored
    )
    assert c.diet == "veg"
    assert c.allergens == frozenset({"peanut", "dairy"})
    assert c.max_budget_paise == 40_000

    # Tightening diet and budget works
    c2 = effective_constraints(
        profile_diet="nonveg",
        profile_allergens=[],
        profile_budget_paise=50_000,
        request_diet="jain",
        request_budget_paise=30_000,
    )
    assert c2.diet == "jain"
    assert c2.max_budget_paise == 30_000


def test_allergens_and_missing_allergen_data() -> None:
    c = effective_constraints(profile_diet="nonveg", profile_allergens=["peanut", "shellfish"])
    safe = _dish(veg_type="nonveg", allergens=["dairy"])
    unsafe = _dish(veg_type="nonveg", allergens=["Peanut"])
    missing = DishInput(
        id="D9999",
        name="Mystery Bowl",
        veg_type="veg",
        jain_friendly=True,
        allergens=None,
        price_paise=10_000,
    )

    assert evaluate_dish(safe, c).allowed is True
    v_unsafe = evaluate_dish(unsafe, c)
    assert v_unsafe.allowed is False
    assert "ALLERGEN_MATCH" in v_unsafe.reason_codes

    v_missing = evaluate_dish(missing, c)
    assert v_missing.allowed is False
    assert "UNKNOWN_ALLERGEN_DATA" in v_missing.reason_codes


def test_open_hours_ist_and_overnight_windows() -> None:
    # 12:00 UTC == 17:30 IST
    utc_1730_ist = datetime(2026, 12, 23, 12, 0, tzinfo=UTC)
    # 19:30 UTC == 01:00 IST (next day)
    utc_0100_ist = datetime(2026, 12, 23, 19, 30, tzinfo=UTC)

    assert is_restaurant_open(False, "10:00-23:00", now_utc=utc_1730_ist) is False
    assert is_restaurant_open(True, "10:00-23:00", now_utc=utc_1730_ist) is True
    assert is_restaurant_open(True, "10:00-23:00", now_utc=utc_0100_ist) is False

    # Overnight window 18:00-02:00
    assert is_restaurant_open(True, "18:00-02:00", now_utc=utc_1730_ist) is False
    assert is_restaurant_open(True, "18:00-02:00", now_utc=utc_0100_ist) is True


def test_cart_report_high_value_and_closed_restaurant() -> None:
    c = effective_constraints(
        profile_diet="veg", profile_allergens=["peanut"], profile_budget_paise=250_000
    )
    open_rest = RestaurantInput(id="R001", name="Chaat Hub", is_open=True, open_hours="10:00-23:00")
    closed_rest = RestaurantInput(
        id="R002", name="Closed Place", is_open=False, open_hours="10:00-23:00"
    )

    items = [CartItemInput(dish=_dish(price_paise=30_000), quantity=7)]  # Rs 2,100
    report = evaluate_cart(items, c, open_rest)
    assert report.allowed is True
    assert report.total_paise == 210_000
    assert report.high_value is True
    assert "HIGH_VALUE_OVER_2000" in report.warnings
    assert set(report.checks_passed) >= {"DIET_OK", "ALLERGEN_FREE", "RESTAURANT_OPEN"}

    closed_report = evaluate_cart(items, c, closed_rest)
    assert closed_report.allowed is False
    assert any(v.code == "RESTAURANT_CLOSED" for v in closed_report.violations)
