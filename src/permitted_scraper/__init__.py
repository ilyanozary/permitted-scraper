"""Schema-driven HTML extraction, as a CLI or a Python library."""
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .sdk import InputError, LiveError, Result, Schema, Scraper

__all__ = ["Schema", "Scraper", "Result", "InputError", "LiveError"]


def __getattr__(name: str):
    if name in __all__:
        from . import sdk
        return getattr(sdk, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
