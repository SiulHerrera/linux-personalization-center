"""Desktop adapters: one interface, environment-specific implementations."""

from lpc.adapters.base import BaseAdapter, UnsupportedAdapter
from lpc.adapters.registry import select_adapter

__all__ = ["BaseAdapter", "UnsupportedAdapter", "select_adapter"]
