"""HelixVM treatment eligibility rules (minimum patient age per treatment line)."""

from datetime import date

# Treatment lines with an age floor. Anything else is open to all ages (with a guardian).
MIN_AGE: dict[str, int] = {
    "weight": 18,  # weight loss & metabolic (GLP-1)
    "mens": 18,  # men's health
    "mental": 18,  # anxiety & depression (adult protocol)
    "birth_control": 16,
}


def age_on(dob: date, on: date) -> int:
    """Age in whole years on a given date."""
    return on.year - dob.year


def check(condition: str, dob: date, on: date) -> tuple[bool, str]:
    minimum = MIN_AGE.get(condition)
    if minimum is None:
        return True, "eligible"
    age = age_on(dob, on)
    if age < minimum:
        return False, f"patient age {age} is below the minimum {minimum} for this treatment"
    return True, "eligible"
