"""Lead qualification (SRS section 4.5). Plain rules, so every score can be explained."""

# Change per business with the workspace setting "lead_scoring": {"weights": {...}}
DEFAULT_WEIGHTS = {
    "weak_website": 25,
    "clear_business_activity": 20,
    "potential_digital_needs": 20,
    "contact_information": 15,
    "business_relevance": 10,
    "commercial_opportunity": 10,
}


def weights_from_setting(setting: dict | None) -> dict[str, int]:
    """Use custom weights only if they are complete, whole, non-negative and total 100."""
    weights = (setting or {}).get("weights")
    if (
        isinstance(weights, dict)
        and set(weights) == set(DEFAULT_WEIGHTS)
        and all(type(v) is int and v >= 0 for v in weights.values())
        and sum(weights.values()) == 100
    ):
        return weights
    return DEFAULT_WEIGHTS


def score(assessment: dict, has_contact: bool, weights: dict[str, int]) -> tuple[int, dict]:
    met = {
        "weak_website": assessment.get("website_status") in ("none", "poor"),
        "contact_information": has_contact,
        **{
            key: bool(assessment.get(key))
            for key in (
                "clear_business_activity",
                "potential_digital_needs",
                "business_relevance",
                "commercial_opportunity",
            )
        },
    }
    breakdown = {key: weight if met[key] else 0 for key, weight in weights.items()}
    return sum(breakdown.values()), breakdown
