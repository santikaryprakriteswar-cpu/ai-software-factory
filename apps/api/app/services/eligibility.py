"""Clinical trial eligibility rules."""

from datetime import date

from app.models import Trial


def age_on(dob: date, on: date) -> int:
    """Age in whole years on a given date."""
    return on.year - dob.year


def is_eligible(trial: Trial, dob: date, on: date) -> tuple[bool, str]:
    age = age_on(dob, on)
    if age < trial.min_age:
        return False, f"subject age {age} is below minimum {trial.min_age}"
    if age > trial.max_age:
        return False, f"subject age {age} is above maximum {trial.max_age}"
    return True, "eligible"
