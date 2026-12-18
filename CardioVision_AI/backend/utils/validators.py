"""Input validation for patient payloads."""
import re

GENDERS = {"male": "Male", "female": "Female", "other": "Other"}
PID_RE = re.compile(r"^[A-Za-z0-9_\-]{3,32}$")


def validate_patient(data: dict, partial=False):
    """Return (clean_dict, errors_list)."""
    errors, clean = [], {}
    if not isinstance(data, dict):
        return {}, ["Request body must be JSON."]

    if not partial or "name" in data:
        name = str(data.get("name", "")).strip()
        if len(name) < 2 or len(name) > 120:
            errors.append("Name must be 2-120 characters.")
        clean["name"] = name
    if not partial or "age" in data:
        try:
            age = int(data.get("age"))
            if not 0 <= age <= 120:
                raise ValueError
            clean["age"] = age
        except (TypeError, ValueError):
            errors.append("Age must be a whole number between 0 and 120.")
    if not partial or "gender" in data:
        g = GENDERS.get(str(data.get("gender", "")).strip().lower())
        if not g:
            errors.append("Gender must be Male, Female or Other.")
        else:
            clean["gender"] = g
    pid = str(data.get("patient_id", "") or "").strip()
    if pid:
        if not PID_RE.match(pid):
            errors.append("Patient ID must be 3-32 characters (letters, digits, - or _).")
        clean["patient_id"] = pid
    return clean, errors
