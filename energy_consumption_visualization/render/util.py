import matplotlib
import matplotlib.pyplot as plt
import pytz
import warnings
from datetime import datetime, timedelta,timezone
from functools import lru_cache
from pathlib import Path

def get_local_timezone(country_code: str, utc_dt: datetime) -> pytz.tzinfo.BaseTzInfo:
    """
    Returns a timezone object representing the local timezone.

    country_code: ISO 3166-1 alpha-2 code, e.g. 'FI', 'US', 'JP'
    utc_dt: A datetime representing a UTC timestamp.
            Can be naive (assumed UTC) or timezone-aware.
    """
    # Normalize input to an aware UTC datetime
    if utc_dt.tzinfo is None:
        utc_dt = utc_dt.replace(tzinfo=timezone.utc)
    else:
        utc_dt = utc_dt.astimezone(timezone.utc)

    # Get the timezone names for the country code.
    zone_names = pytz.country_timezones.get(country_code.upper())
    if not zone_names:
        raise ValueError(f"No timezones found for country code '{country_code}'")
    if 1 < len(zone_names):
        warnings.warn(f"Multiple timezones found for country code '{country_code}': Using '{zone_names[0]}'")

    # Return the timezone object for the first timezone name.
    return pytz.timezone(zone_names[0])

def subplots(width_px: int, height_px: int, dpi: float, **kwargs) -> tuple[plt.Figure, plt.Axes]:
    """
    Helper function wrapping :func:`matplotlib.pyplot.subplots`: Create a figure sized for a
    template slot using width and height in pixels.
    Template embed fills the slot from the SVG viewBox, so a wrong figsize still “fits” but
    leaves fonts and line widths tiny relative to the axes. Proper sizing keeps the figure
    readable once the chart is scaled into the dashboard slot.
    """
    return plt.subplots(nrows=1, ncols=1, figsize=(width_px / dpi, height_px / dpi), dpi=dpi, **kwargs)

@lru_cache(maxsize=1)
def resvg_font_dirs() -> list[str]:
    """
    Return matplotlib's bundled TTF directory for resvg font loading.

    Context: SVG text (table, title, footer) uses DejaVu Sans, but python:slim images often have
    no system fonts installed, so resvg would drop the glyphs. However, Matplotlib ships those fonts,
    so we can use them here.
    """
    return [str(Path(matplotlib.get_data_path()) / "fonts" / "ttf")]
