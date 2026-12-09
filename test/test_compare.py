"""Tests for compare series logic and SVG/PNG smoke render."""
from dataclasses import replace
from datetime import timedelta

import matplotlib.pyplot as plt
import pandas as pd
import pytest

from energy_consumption_visualization.postprocess.compare import (
    _build_extra_series,
    _build_measurement_series,
    _plot_series,
    compare,
)
from test.helpers import make_samples


def test_plot_series_applies_main_xlim_to_extra(compare_config, start_time):
    extra_configs = {a.history_provider.dp_name: a for a in compare_config.compare_against}
    main = _build_measurement_series(
        'heat',
        'site_a',
        make_samples(start_time, [1.0, 2.0, 3.0, 4.0], step=timedelta(hours=1)),
        compare_config,
    )
    extra = _build_extra_series(
        {'outdoor_temp': make_samples(start_time, [5.0, 6.0], step=timedelta(hours=1))},
        extra_configs,
        target_index=pd.DatetimeIndex(main.index),
        bin_width=compare_config.chart_resample_bin_width,
    )['outdoor_temp']

    font_size = compare_config.compare_font_size
    fig_main, ax_main = plt.subplots()
    xlim = _plot_series(
        ax_main, fig_main, main, compare_config, compare_config.chart_resample_bin_width,
        font_size,
    )
    fig_extra, ax_extra = plt.subplots()
    extra_xlim = _plot_series(
        ax_extra, fig_extra, extra, compare_config.compare_against[0],
        compare_config.chart_resample_bin_width,
        font_size,
    )
    fig_aligned, ax_aligned = plt.subplots()
    aligned_xlim = _plot_series(
        ax_aligned, fig_aligned, extra, compare_config.compare_against[0],
        compare_config.chart_resample_bin_width,
        font_size,
        xlim=xlim,
    )
    plt.close('all')

    assert extra_xlim != pytest.approx(xlim)
    assert aligned_xlim == pytest.approx(xlim)


def test_plot_series_uses_explicit_font_sizes_not_rcparams(compare_config, start_time):
    extra_configs = {a.history_provider.dp_name: a for a in compare_config.compare_against}
    extra = _build_extra_series(
        {'outdoor_temp': make_samples(start_time, [5.0, 6.0], step=timedelta(hours=1))},
        extra_configs,
        target_index=pd.DatetimeIndex(
            [start_time, start_time + timedelta(hours=1)],
        ),
        bin_width=compare_config.chart_resample_bin_width,
    )['outdoor_temp']

    font_size = compare_config.compare_font_size
    tick_size = 0.85 * font_size
    fig, ax = plt.subplots()
    with plt.rc_context({
        'font.size': 99,
        'xtick.labelsize': 99,
        'ytick.labelsize': 99,
        'figure.titleweight': 'light',
    }):
        _plot_series(
            ax, fig, extra, compare_config.compare_against[0],
            compare_config.chart_resample_bin_width,
            font_size,
        )
        fig.canvas.draw()

    assert ax.yaxis.label.get_fontsize() == font_size
    assert fig._suptitle.get_fontsize() == font_size
    assert fig._suptitle.get_fontweight() == 'bold'
    assert ax.yaxis.get_ticklabels()[0].get_fontsize() == pytest.approx(tick_size)
    visible_xticks = [t for t in ax.xaxis.get_ticklabels() if t.get_text()]
    assert visible_xticks[0].get_fontsize() == pytest.approx(tick_size)
    plt.close(fig)


def test_build_measurement_series_empty_samples(compare_config, start_time):
    series = _build_measurement_series('heat', 'site_a', [], compare_config)
    assert isinstance(series, pd.Series)
    assert series.empty


def test_build_measurement_series_resamples(compare_config, start_time):
    samples = make_samples(start_time, [1.0, 2.0, 3.0], step=timedelta(hours=1))
    series = _build_measurement_series('heat', 'site_a', samples, compare_config)
    assert list(series.values) == pytest.approx([1.0, 2.0, 3.0])


def test_build_measurement_series_applies_compare_scale(compare_config, start_time):
    compare_config = replace(compare_config, compare_scale=1000.0)
    samples = make_samples(start_time, [1.0, 2.0, 3.0], step=timedelta(hours=1))
    series = _build_measurement_series('heat', 'site_a', samples, compare_config)
    assert list(series.values) == pytest.approx([1000.0, 2000.0, 3000.0])


def test_build_extra_series_keyed_by_dp_name(compare_config, start_time):
    extra_configs = {a.history_provider.dp_name: a for a in compare_config.compare_against}
    histories = {
        'outdoor_temp': make_samples(start_time, [5.0, 6.0]),
        'missing': [],
    }
    extra_configs['missing'] = extra_configs['outdoor_temp']
    target_index = pd.DatetimeIndex([start_time, start_time + timedelta(hours=1)])
    series = _build_extra_series(
        histories,
        extra_configs,
        target_index=target_index,
        bin_width=compare_config.chart_resample_bin_width,
    )
    assert set(series) == {'outdoor_temp'}
    assert list(series['outdoor_temp'].values) == pytest.approx([5.0, 6.0])


def test_build_extra_series_applies_compare_scale(compare_config, start_time):
    against = replace(compare_config.compare_against[0], compare_scale=1000.0)
    extra_configs = {against.history_provider.dp_name: against}
    target_index = pd.DatetimeIndex([start_time, start_time + timedelta(hours=1)])
    series = _build_extra_series(
        {'outdoor_temp': make_samples(start_time, [5.0, 6.0])},
        extra_configs,
        target_index=target_index,
        bin_width=compare_config.chart_resample_bin_width,
    )
    assert list(series['outdoor_temp'].values) == pytest.approx([5000.0, 6000.0])


def test_build_extra_series_aligns_to_main_index(compare_config, start_time):
    extra_configs = {a.history_provider.dp_name: a for a in compare_config.compare_against}
    main = _build_measurement_series(
        'heat',
        'site_a',
        make_samples(start_time, [1.0, 2.0, 3.0, 4.0], step=timedelta(hours=1)),
        compare_config,
    )
    extra = _build_extra_series(
        {'outdoor_temp': make_samples(start_time, [5.0, 6.0], step=timedelta(hours=1))},
        extra_configs,
        target_index=pd.DatetimeIndex(main.index),
        bin_width=compare_config.chart_resample_bin_width,
    )['outdoor_temp']

    assert extra.index.equals(main.index)
    assert list(extra.values[:2]) == pytest.approx([5.0, 6.0])
    assert extra.isna().tolist() == [False, False, True, True]


def test_compare_skips_empty_site_series(compare_config, start_time, tmp_path):
    extra = {'outdoor_temp': make_samples(start_time, [-2.0, -1.0])}
    compare('heat', 'site_a', [], extra, compare_config, start_time)

    assert list(tmp_path.rglob('*.svg')) == []
    assert list(tmp_path.rglob('*.png')) == []


def test_compare_smoke_writes_svg_and_png(compare_config, start_time, tmp_path):
    samples = make_samples(start_time, [10.0, 12.0, 8.0, 9.0])
    extra = {'outdoor_temp': make_samples(start_time, [-2.0, -1.0, 0.0, 1.0])}
    compare('heat', 'site_a', samples, extra, compare_config, start_time)

    date_dir = start_time.strftime(compare_config.output_date_format)
    svg_path = tmp_path / date_dir / 'site_a' / 'heat-compare.svg'
    png_path = tmp_path / date_dir / 'site_a' / 'heat-compare.png'
    assert svg_path.is_file()
    assert png_path.is_file()
    svg_text = svg_path.read_text(encoding='utf-8')
    assert 'A Street' in svg_text
    assert png_path.read_bytes()[:8] == b'\x89PNG\r\n\x1a\n'
