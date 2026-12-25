import re
from typing import Any

from app.policy import DIET_RANK

KNOWN_ALLERGENS = (
    "peanut",
    "shellfish",
    "dairy",
    "egg",
    "gluten",
    "soy",
    "tree_nut",
)

_ALLERGEN_PATTERNS: dict[str, str] = {
    "peanut": r"\b(?:no|without|avoid|allergic to|bina)\s+peanuts?\b|\bpeanuts?\s+mat\b",
    "shellfish": r"\b(?:no|without|avoid|allergic to|bina)\s+(?:shellfish|prawns?|shrimp)\b",
    "dairy": r"\b(?:no|without|avoid|allergic to|bina)\s+(?:dairy|milk|lactose)\b",
    "egg": r"\b(?:no|without|avoid|allergic to|bina)\s+eggs?\b",
    "gluten": r"\b(?:no|without|avoid|allergic to|bina)\s+(?:gluten|wheat)\b",
    "soy": r"\b(?:no|without|avoid|allergic to|bina)\s+soy\b",
    "tree_nut": (
        r"\b(?:no|without|avoid|allergic to|bina)\s+"
        r"(?:tree[_\s]?nuts?|almonds?|cashews?)\b"
    ),
}

_CONFIRM_PHRASES = frozenset(
    {
        "yes",
        "y",
        "yeah",
        "yep",
        "confirm",
        "confirmed",
        "ok",
        "okay",
        "go ahead",
        "place order",
        "place the order",
        "order it",
        "haan",
        "ha",
        "theek hai",
    }
)


def is_explicit_yes(text: str) -> bool:
    """Return True only for an explicit user confirmation phrase."""
    cleaned = re.sub(r"[.!?,]+$", "", text.strip().lower())
    return cleaned in _CONFIRM_PHRASES


def merge_session_constraints(existing: dict[str, Any], user_text: str) -> dict[str, Any]:
    """Extract and tighten sticky constraints from a user turn (never loosen)."""
    lowered = user_text.lower()
    updated = dict(existing)
    updated["diet"] = existing.get("diet")
    updated["allergens"] = sorted(set(existing.get("allergens", [])))
    updated["max_budget"] = existing.get("max_budget")
    updated["max_eta_min"] = existing.get("max_eta_min")

    # Diet tightening
    detected_diet: str | None = None
    if re.search(r"\bjain\b", lowered):
        detected_diet = "jain"
    elif re.search(r"\b(?:vegetarian|pure veg|i am veg|i'm veg)\b", lowered):
        detected_diet = "veg"
    elif re.search(r"\beggetarian\b", lowered):
        detected_diet = "eggetarian"

    if detected_diet is not None:
        current = updated["diet"]
        if current is None or DIET_RANK[detected_diet] > DIET_RANK.get(current, -1):
            updated["diet"] = detected_diet

    # Allergen tightening (union)
    allergens = set(updated["allergens"])
    for allergen, pattern in _ALLERGEN_PATTERNS.items():
        if re.search(pattern, lowered):
            allergens.add(allergen)
    updated["allergens"] = sorted(allergens)

    # Budget tightening (min)
    budget_match = re.search(
        r"(?:under|below|max|within|budget)\s*(?:₹|rs\.?|inr)?\s*(\d{2,5})", lowered
    )
    if budget_match:
        val = int(budget_match.group(1))
        current_budget = updated["max_budget"]
        updated["max_budget"] = val if current_budget is None else min(current_budget, val)

    # ETA tightening (min)
    eta_match = re.search(r"(?:in|within|under)\s*(\d{1,3})\s*(?:min|mins|minutes)", lowered)
    if eta_match:
        eta_val = int(eta_match.group(1))
        current_eta = updated["max_eta_min"]
        updated["max_eta_min"] = eta_val if current_eta is None else min(current_eta, eta_val)

    return updated
