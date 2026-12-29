from jsonget import JsonValue


def filter_event(
    auth_data: object,
    subsystem: str,
    event_type: str,
    data: JsonValue,
    event_id: str | None,
) -> bool:
    # The example auth plugin returns the set of allowed event types.
    return isinstance(auth_data, set) and event_type in auth_data
