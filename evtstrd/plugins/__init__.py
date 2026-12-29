from importlib import import_module
from typing import Any

from evtstrd.exc import PluginError


def load_plugin(plugin: str, obj: str) -> Any | None:
    try:
        pkg = import_module("." + plugin, "evtstrd.plugins")
    except ModuleNotFoundError as exc:
        # A missing dependency must not silently disable an installed plugin.
        if exc.name != f"evtstrd.plugins.{plugin}":
            raise
        return None
    value = getattr(pkg, obj, None)
    if value is None:
        raise PluginError(plugin, f"object '{obj}' not found")
    return value
