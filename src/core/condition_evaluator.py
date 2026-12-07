"""Evaluate equality conditions against current known device state."""


def conditions_match(conditions, manager):
    for condition in conditions:
        try:
            state = manager.get(condition.device_id).status()
        except KeyError:
            return False
        actual = state.get(condition.field)
        if not state.get("online") or type(actual) is not type(condition.value):
            return False
        if actual != condition.value:
            return False
    return True
