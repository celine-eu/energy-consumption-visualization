# Energy consumption visualization

Renders **ranking** and **comparison** plots as SVG and PNG from a time window of history, triggered by an IO source.

## How it works

![One channel cycle: IO source, fetch history, ranking and/or compare, embed in template, write SVG and PNG](docs/figures/pipeline.svg)

In **service** mode each channel thread blocks on the IO source, waits until every configured site has arrived (a barrier), then processes one round.
With **`--one-shot`**, each channel runs once and the process exits. **`--end now`** (the default) uses `datetime.now()` as the window end. **`--one-shot --end tip`** uses the newest `valid_time` already on each site's stream, the same end service mode uses, and does not wait for a new sample.

## History providers and IO sources

![History provider and IO source abstractions with TimescaleDB and Redis as current backends](docs/figures/backends.svg)

Data acquisition is done with the help of an IO source and a history provider:

- **IO source**:
  Listens for new samples per site. Waits until new samples from every configured site have arrived (multi-site barrier), then starts a processing round.
- **History provider**:
  Retrieve samples for the interval `[end - history_window, end]` from a database.
  Optionally, sample quality is reported as `measured`, `imputed`, or `forecast` in case a corresponding quality series exists.
  If a query returns no samples, the fetch is retried according to `retry_n` and `retry_wait_s` on that provider's config.

**Current status:**
[TimescaleDB](https://timescaledb.org/) for history, [Redis](https://redis.io/) streams for IO.
The stream name is `stream_template` with `{site_id}` filled in; the client starts at the current stream tip and `XREAD`s new entries.
Further backends (HTTP/REST) are planned; they are not implemented yet.

## Requirements

- Python `>=3.13,<4.0`
- [uv](https://docs.astral.sh/uv/)
- Git dependency `pyrdp-commons`
- history backend & IO source (currently TimescaleDB & Redis)
- SVG template files on disk

## Install and run

```bash
uv sync --group dev
uv run python -m energy_consumption_visualization -c config.yml
uv run python -m energy_consumption_visualization -c config.yml --one-shot
uv run python -m energy_consumption_visualization -c config.yml --one-shot --end tip
```

Default config path is `config.yml`.
YAML is loaded with environment expansion (`${REDIS_PASSWORD}`, `${POSTGRES_USER}`, etc.).

## Configuration

Top-level keys: `channels`, `redis`, `timescale`, `logging`.

Per channel:

- `sites`: each entry has `id`, `label`, and a positive `n_apartments`
- `stream_template`: Redis stream pattern with `{site_id}`
- `history_window`: duration (`ms`, `s`, `m`, `h`, `d`, `w`; bare numbers are seconds)
- `history_provider`: datapoint identity for the channel series (`dp_name` plus optional `dp_unit`, `dp_data_provider`, `dp_device_id`, `dp_location_code`); optional retry on empty results (`retry_n` with default `0`, `retry_wait_s` with default `5`)
- optional `ranking` and/or `compare`

Ranking chart fields:

- `chart_date_format`: strftime pattern for the x-axis (default `%Y-%m-%d`)
- `chart_left_adjust`, `chart_right_adjust`, `chart_top_adjust`, `chart_bottom_adjust`: fractions passed to `subplots_adjust` (defaults `0.125`, `0.9`, `1.0`, `0.14`)
- `ranking_scale`: multiplies the per-apartment series before the chart and the ranking table (default `1.0`). Use `1000` to show m³ as litres, and set `chart_unit` to match.
- `info_text`, `info_font_size`, `info_color`: text for the optional `info` slot. `{site_label}` is replaced with the site label. Empty text draws nothing. The font weight is regular.

Compare chart fields, on the main chart and on each `against` entry:

- `chart_date_format` and the same four margin fields (`chart_top_adjust` and `chart_bottom_adjust` default to `0.87` and `0.14`)
- `compare_scale`: multiplies that chart's resampled series (default `1.0`). The main chart and each `against` entry have their own factor. Use `1000` to show m³ as litres, and set `chart_unit` to match.
- `chart_autoscale_factor`: when set and non-zero, a non-negative endpoint uses `(1 - factor) * y_min` or `(1 + factor) * y_max`. A negative endpoint expands away from the data. An all-negative series keeps zero as the top. Unset keeps Matplotlib's autoscaling.

Colors are names from [`energy_consumption_visualization/render/colors.py`](energy_consumption_visualization/render/colors.py) (`deep teal`, `golden amber`, `terracotta`, etc.).
Output paths interpolate `{date}`, `{site_id}`, `{measurement}`, and `{ext}`.

Full example: [docs/example-config.md](docs/example-config.md).
Field contract: [`energy_consumption_visualization/config.py`](energy_consumption_visualization/config.py).

## SVG templates

`template_path` must exist.
Slots are leaf shapes (`rect`, `path`, etc.) with matching `id`s and a positive bounding box.
Groups with children are not supported as slots.

- **Ranking** needs title, chart, and ranking-table slots (`title_slot`, `chart_slot`, `ranking_slot`). An `info` slot is optional. It is filled only when `info_text` is set; a missing slot logs a warning and the rest of the ranking still renders.
- **Compare** needs title, the main chart slot, and one slot per `against` series.

Simple example: [docs/example-template.md](docs/example-template.md).

## Development

Package code lives in `energy_consumption_visualization/`.
Tests live in `test/`.

```bash
uv run pytest test
```

## Funding acknowledgement

<img alt="European Flag" src="https://upload.wikimedia.org/wikipedia/commons/thumb/b/b7/Flag_of_Europe.svg/330px-Flag_of_Europe.svg.png" align="left" style="margin-right: 10px" height="57"/>This development has been supported by the [CELINE] project of the European Union’s research and innovation programme Horizon Europe under the grant agreement No.101160667.

[CELINE]: https://www.celineproject.eu/
