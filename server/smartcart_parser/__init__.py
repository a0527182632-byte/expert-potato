"""SmartCart IL price engine: parse Israeli price-transparency files and kosher online stores."""
from .parsers import parse_prices, parse_promos, parse_stores, parse_file, file_info  # noqa: F401

__version__ = "0.1.0"
