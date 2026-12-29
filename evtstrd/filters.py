import datetime
import logging
import re
from collections.abc import Callable
from inspect import iscoroutinefunction
from typing import Any, TypeAlias, cast

from jsonget import JsonType, JsonValue, json_get

from evtstrd.date import parse_iso_date
from evtstrd.exc import PluginError
from evtstrd.plugins import load_plugin

EventFilter: TypeAlias = Callable[[str, JsonValue, str | None], bool]


def get_event_filter(auth_data: object, subsystem: str) -> EventFilter | None:
    """Bind the optional filter plugin to one authenticated subscription."""
    plugin = load_plugin("filter", "filter_event")
    if plugin is None:
        return None
    if not callable(plugin) or iscoroutinefunction(plugin):
        raise PluginError("filter", "expected a synchronous filter_event")

    def filter_event(
        event_type: str, data: JsonValue, event_id: str | None
    ) -> bool:
        try:
            allowed = plugin(auth_data, subsystem, event_type, data, event_id)
            return allowed is True
        except Exception:
            logging.exception("filter plugin failed; skipping this delivery")
            return False

    return filter_event


_Comparator: TypeAlias = Callable[[str, Any], bool]


class Filter:
    def __init__(
        self, field: str, comparator: _Comparator, value: Any, string: str
    ) -> None:
        self._field = field
        self._comparator = comparator
        self._value = value
        self.string = string

    def __call__(self, message: JsonValue) -> bool:
        try:
            v = self._get_value(message)
        except ValueError:
            return False
        return self._comparator(v, self._value)

    def __str__(self) -> str:
        return self.string

    def _get_value(self, message: JsonValue) -> Any:
        try:
            v = json_get(message, self._field, self.field_type)
        except (ValueError, TypeError) as exc:
            raise ValueError(str(exc)) from exc
        return self.parse_value(cast(Any, v))

    @property
    def field_type(self) -> JsonType:
        raise NotImplementedError()

    def parse_value(self, v: str) -> Any:
        raise NotImplementedError()


class StringFilter(Filter):
    @property
    def field_type(self) -> JsonType:
        return type(self._value)

    def parse_value(self, v: str) -> str:
        return v


class DateFilter(Filter):
    @property
    def field_type(self) -> type[str]:
        return str

    def parse_value(self, v: str) -> datetime.date:
        return parse_iso_date(v)


_filter_re = re.compile(r"^([a-z.-]+)(=|>=|<=|<|>)(.*)$")
_comparators = {
    "=": lambda v1, v2: v1 == v2,
    ">": lambda v1, v2: v1 > v2,
    ">=": lambda v1, v2: v1 >= v2,
    "<": lambda v1, v2: v1 < v2,
    "<=": lambda v1, v2: v1 <= v2,
}


def _parse_value(v: str) -> str | int | datetime.date:
    if len(v) >= 2 and v.startswith("'") and v.endswith("'"):
        return v[1:-1]
    try:
        return parse_iso_date(v)
    except ValueError:
        pass
    return int(v)


def parse_filter(string: str) -> Filter:
    m = _filter_re.match(string)
    if not m:
        raise ValueError(f"invalid filter '{string}'")
    field = m.group(1).replace(".", "/")
    comparator = _comparators[m.group(2)]
    value = _parse_value(m.group(3))
    if type(value) is datetime.date:
        cls: type[Filter] = DateFilter
    else:
        cls = StringFilter
    return cls(field, comparator, value, string)
