from __future__ import annotations

import logging
import matplotlib.dates as mdates
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import shutil

from datetime import datetime, timedelta
from pathlib import Path
from typing import cast

from ..config import ChartConfig, CompareConfig, CompareAgainstConfig
from ..render import Figure, Template, Title
from ..render.util import get_local_timezone, subplots
from ..util import get_output_paths
from ..sample import Sample

LOGGER = logging.getLogger('energy_consumption_visualization.postprocess.compare')

def compare(
        measurement: str,
        site_id: str,
        samples: list[Sample],
        extra_histories: dict[str, list[Sample]],
        config: CompareConfig,
        processing_date: datetime,
    ) -> None:
    """
    Postprocessing: compare the given measurement for a specific site with other data
    """
    LOGGER.info(f'processing comparison at {processing_date.strftime("%Y-%m-%d %H:%M:%S")}')

    site_series = _build_measurement_series(measurement, site_id, samples, config)
    if site_series.empty:
        LOGGER.warning(
            f'skipping comparison for {measurement!r}/site_id={site_id!r}: empty series'
        )
        return

    extra_configs = {a.history_provider.dp_name: a for a in config.compare_against}
    extra_series = _build_extra_series(
        extra_histories,
        extra_configs,
        target_index=pd.DatetimeIndex(site_series.index),
        bin_width=config.chart_resample_bin_width,
    )

    _render_site_comparison(measurement, site_id, site_series, extra_series, processing_date, config, extra_configs)

def _samples_to_series(
        samples: list[Sample],
        config: ChartConfig,
        bin_width: timedelta,
        target_index: pd.DatetimeIndex | None = None,
    ) -> pd.Series:
    """Convert the samples to a pandas series."""
    df = pd.DataFrame([Sample.to_dict(s, include_quality=False) for s in samples])
    df.set_index('timestamp', inplace=True)
    df.sort_index(inplace=True)

    method = config.chart_resample_method
    if target_index is not None and len(target_index) > 0:
        return (
            df.resample(bin_width, origin=target_index[0])
            .agg(method)['value']
            .reindex(target_index)
        )  # type: ignore[return-value]

    return df.resample(bin_width).agg(method)['value']  # type: ignore[return-value]

def _build_measurement_series(
        measurement: str,
        site_id: str,
        samples: list[Sample],
        config: CompareConfig,
    ) -> pd.Series:
    """Build the series for the site."""
    samples.sort(key=lambda s: s.timestamp)
    try:
        LOGGER.debug(
            f'processing samples for {measurement!r}/site_id={site_id!r}: '
            f'samples={len(samples)}, first={samples[0].timestamp}, last={samples[-1].timestamp}'
        )
    except IndexError:
        LOGGER.warning(
            f'no samples for {measurement!r}/site_id={site_id!r}'
        )
        return pd.Series()

    # Convert the samples to a pandas series
    series = _samples_to_series(samples, config, config.chart_resample_bin_width)
    series = series * config.compare_scale
    series.rename(measurement, inplace=True)
    return series

def _build_extra_series(
        histories: dict[str, list[Sample]],
        extra_configs: dict[str, CompareAgainstConfig],
        target_index: pd.DatetimeIndex,
        bin_width: timedelta,
    ) -> dict[str, pd.Series]:
    """Build the series for the comparison on the main series bin grid."""
    series: dict[str, pd.Series] = {}
    # Iterate over all sites in the histories
    for name, samples in histories.items():
        # Sort the samples by timestamp
        samples.sort(key=lambda s: s.timestamp)
        try:
            LOGGER.debug(
                f'processing samples for {name!r}: '
                f'samples={len(samples)}, first={samples[0].timestamp}, last={samples[-1].timestamp}'
            )
        except IndexError:
            LOGGER.warning(
                f'no samples for {name!r}'
            )
            continue

        # Convert the samples to a pandas series on the main bin grid
        series[name] = _samples_to_series(
            samples, extra_configs[name], bin_width, target_index=target_index,
        )
        series[name] = series[name] * extra_configs[name].compare_scale
        series[name].rename(name, inplace=True)
    return series

def _to_mpl_dates(
        index: pd.DatetimeIndex,
        tz_name: str,
        bin_shift: timedelta,
    ):
    """Convert the index to matplotlib dates."""
    tz = get_local_timezone(tz_name, cast(datetime, index[-1]))
    return mdates.date2num(index.tz_convert(tz) + bin_shift)


def _minus_width_points(tick_size: float, dpi: float) -> float:
    """Rendered width of Matplotlib's unicode minus at the tick label size, in points."""
    fig = plt.figure(dpi=dpi)
    fig.canvas.draw()
    text = fig.text(0.0, 0.0, '\u2212', fontsize=tick_size)
    width_px = float(text.get_window_extent(fig.canvas.get_renderer()).width)
    plt.close(fig)
    return width_px * 72.0 / dpi


def _plot_series(
        ax: plt.Axes,
        fig: plt.Figure,
        series: pd.Series,
        config: ChartConfig,
        bin_width: timedelta,
        font_size: float,
        xlim: tuple[float, float] | None = None,
    ) -> tuple[float, float]:
    """Plot the series data. Extra plots pass xlim from the main series."""
    # Calculate the resample bin width in hours
    resample_bin_width_hours = bin_width.total_seconds() / 3600
    # Calculate the bin shift
    bin_shift = bin_width / 2

    # Convert the site series and median index to matplotlib dates
    sts = _to_mpl_dates(pd.DatetimeIndex(series.index), config.chart_time_zone, bin_shift)

    # Negative tick labels are wider by the minus sign, which pushes the y title left.
    tick_size = 0.85 * font_size
    labelpad = 15.0
    if np.nanmin(series.to_numpy(dtype=float)) < 0:
        labelpad = 15.0 - _minus_width_points(tick_size, fig.dpi)

    # Plot the series
    ax.bar(
        sts, series.values,
        color=config.chart_color,
        linestyle=config.chart_linestyle,
        linewidth=config.chart_linewidth,
        width=(resample_bin_width_hours - 1) / 24,
    )

    # Apply plot style specific to this plot
    fig.autofmt_xdate(rotation=45)
    ax.xaxis.set_major_locator(mdates.DayLocator())
    ax.xaxis.set_major_formatter(mdates.DateFormatter(config.chart_date_format))
    ax.set_ylabel(
        f'{config.chart_label.replace(r'\n', ' ')} / {config.chart_unit}',
        fontsize=font_size,
        labelpad=labelpad,
    )
    fig.subplots_adjust(
        top=config.chart_top_adjust,
        bottom=config.chart_bottom_adjust,
        left=config.chart_left_adjust,
        right=config.chart_right_adjust,
    )

    ax.spines[:].set_color(config.chart_text_color)
    ax.tick_params(colors=config.chart_text_color, labelsize=tick_size)
    ax.yaxis.label.set_color(config.chart_text_color)
    ax.xaxis.label.set_color(config.chart_text_color)

    if config.chart_autoscale_factor:
        y_min = float(np.nanmin(series.values))
        y_max = float(np.nanmax(series.values))
        if np.isfinite(y_min) and np.isfinite(y_max):
            # Get the autoscale factor from the config.
            factor = config.chart_autoscale_factor

            # Compute autoscale factor for bottom.
            if y_min >= 0: # Positive minimum: scale up
                bottom = (1. - factor) * y_min
            else: # Negative minimum: scale down
                bottom = (1. + factor) * y_min

            # Compute autoscale factor for top.
            if y_max > 0: # Positive maximum: scale up
                top = (1. + factor) * y_max
            else: # Negative maximum: keep at zero
                top = 0.0

            # Set the y limits.
            ax.set_ylim(bottom=bottom, top=top)

    if config.chart_title:
        fig.suptitle(
            config.chart_title,
            color=config.chart_title_color,
            fontsize=font_size,
            fontweight='bold',
        )

    if xlim is not None:
        ax.set_xlim(xlim)
    return ax.get_xlim()

def _embed_chart(
        template: Template,
        site_series: pd.Series,
        config: ChartConfig,
        width_px: int,
        height_px: int,
        bin_width: timedelta,
        font_size: float,
        xlim: tuple[float, float] | None = None,
    ) -> tuple[float, float]:
    """Embed the plot into the template."""
    # Create the plot
    fig, ax = subplots(width_px, height_px, dpi=config.chart_dpi)
    # Plot the site series
    applied_xlim = _plot_series(
        ax, fig, site_series, config, bin_width, font_size, xlim=xlim,
    )
    # Embed the plot into the template
    template.embed(Figure(fig, config.chart_slot))
    return applied_xlim

def _embed_title(
        template: Template,
        config: CompareConfig,
        site_id: str,
        width_px: int,
        height_px: int,
    ) -> None:
    """Embed the title into the template."""
    # Create the title element
    title_element = Title(
        slot_id=config.title_slot,
        title=config.title_label.format(site_label=config.site_map[site_id]),
        font_size=config.title_font_size, color=config.title_color,
        width=width_px, height=height_px,
    )
    # Embed the title element into the template
    template.embed(title_element)

def _render_site_comparison(
        measurement: str,
        site_id: str,
        site_series: pd.Series,
        extra_series: dict[str, pd.Series],
        processing_date: datetime,
        config: CompareConfig,
        extra_configs: dict[str, CompareAgainstConfig],
    ) -> None:
    """Render the site overview for the measurement and site."""
    LOGGER.info(f'creating comparison plot for {measurement!r}/site={site_id!r}')

    template = Template(config.template_path)

    # Check if the template has the required slots
    required_slots = [config.chart_slot, config.title_slot]
    for extra_config in config.compare_against:
        required_slots.append(extra_config.chart_slot)

    if not template.check_slot_presence(required_slots):
        str_required_slots = ', '.join(required_slots)
        LOGGER.warning(f'template "{config.template_path!r}" does not have the required slots: {str_required_slots}')
        return

    # Embed the title into the template
    title_dimensions = template.get_slot_dimensions(config.title_slot)
    LOGGER.debug(f'adding title to template with dimensions: {title_dimensions}')
    _embed_title(template, config, site_id, *title_dimensions)

    # Embed the main into the template
    chart_dimensions = template.get_slot_dimensions(config.chart_slot)
    LOGGER.debug(f'adding chart to template with dimensions: {chart_dimensions}')
    xlim = _embed_chart(
        template, site_series, config, *chart_dimensions,
        bin_width=config.chart_resample_bin_width,
        font_size=config.compare_font_size,
    )

    for dp_name, series in extra_series.items():
        if series.empty:
            LOGGER.warning(
                f'skipping extra series {dp_name!r} for {measurement!r}/site={site_id!r}: empty series'
            )
            continue
        extra_config = extra_configs[dp_name]
        extra_chart_dimensions = template.get_slot_dimensions(extra_config.chart_slot)
        LOGGER.debug(f'adding extra to template with dimensions: {extra_chart_dimensions}')
        _embed_chart(
            template, series, extra_config, *extra_chart_dimensions,
            bin_width=config.chart_resample_bin_width,
            font_size=config.compare_font_size,
            xlim=xlim,
        )

    # Render the template
    out_svg, out_png = get_output_paths(config, site_id, measurement, processing_date)
    template.render(out_svg[0], out_png[0])
    if len(out_svg) > 1:
        for out_svg_path in out_svg[1:]:
            shutil.copy2(out_svg[0], out_svg_path)
        for out_png_path in out_png[1:]:
            shutil.copy2(out_png[0], out_png_path)
    LOGGER.info(f'rendered rating plot for {measurement!r}/site={site_id!r} to {out_svg} and {out_png}')
