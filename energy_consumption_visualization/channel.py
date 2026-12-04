"""
Worker thread: wait for regularize samples on all site streams, then fetch
Timescale history and run per-site postprocess.
"""
from __future__ import annotations

import datetime
import logging
import threading

import redis

from .config import ChannelConfig
from .history import HistoryProvider, fetch_channel_histories, fetch_histories
from .io import MultiStreamSource
from .postprocess import compare, ranking


class Channel(threading.Thread):
    """
    Barriers Redis arrivals across all configured site_ids for one measurement,
    then loads Timescale history and post-processes per site.
    """

    def __init__(
            self,
            config: ChannelConfig,
            redis_pool: redis.ConnectionPool,
            history_provider: HistoryProvider,
            stop_event: threading.Event,
        ):
        super().__init__(name=f'channel-{config.name}', daemon=True)
        self._config = config
        self._history_provider = history_provider
        self._stop_event = stop_event
        self._logger = logging.getLogger(f'energy_consumption_visualization.{config.name}')

        # Create the stream source for all site IDs for this channel.
        client = redis.Redis(connection_pool=redis_pool)
        streams_by_site = {
            site_id: config.stream_for(site_id) for site_id in config.site_ids
        }
        self._source = MultiStreamSource(
            client=client, streams_by_site=streams_by_site, logger=self._logger
        )
        self._site_ids = set(config.site_ids)

    def run(self) -> None:
        """
        Run the channel. This is the main loop that waits for samples on all
        site streams, then fetches the history and post-processes per site.
        """
        streams = [self._config.stream_for(s) for s in self._config.site_ids]
        self._logger.info(
            f'Channel started for {self._config.name}: waiting on {streams}'
        )

        # Set of site IDs that have arrived for the current round.
        arrived: set[str] = set()
        # Latest sample timestamp for the current round.
        round_latest: datetime.datetime | None = None

        # Main loop that waits for samples on all site streams, then fetches
        # the history and post-processes per site.
        while not self._stop_event.is_set():
            try:
                # Read samples from all site streams.
                by_site = self._source.read_blocking(block_ms=30000)
            except Exception as exc:
                self._logger.exception(f'Redis read failed: {exc}')
                self._stop_event.wait(5)
                continue

            # If no samples were read, continue to the next iteration.
            if not by_site:
                continue

            for site_id, samples in by_site.items():
                if not samples:
                    continue
                # Add the site ID to the set of arrived sites.
                arrived.add(site_id)
                # Find the latest sample timestamp for the current site.
                site_max = max(s.timestamp for s in samples)
                # Update the latest sample timestamp for the current round if it's greater than the current latest.
                if round_latest is None or site_max > round_latest:
                    round_latest = site_max

            # Check if all sites have arrived for the current round.
            missing = self._site_ids - arrived
            # If not all sites have arrived, continue to the next iteration.
            if missing:
                self._logger.debug(
                    f'Barrier pending for {self._config.name}: '
                    f'arrived={sorted(arrived)}, missing={sorted(missing)}'
                )
                continue

            try:
                # If all sites have arrived, process the current round.
                self._process_round(round_latest)
            except Exception as exc:
                self._logger.exception(f'Processing failed for {self._config.name}: {exc}')

            # Clear the set of arrived sites and the latest sample timestamp for the next round.
            arrived.clear()
            round_latest = None

        self._logger.info('Channel stopped')

    def process_once(self) -> None:
        """
        Process a single round of samples.
        """
        self._process_round(datetime.datetime.now())

    def process_once_at_stream(self) -> None:
        """
        Process one round ending at the newest valid_time on the stream tips.

        Every configured site must have a parseable tip. A partial set is not
        a barrier, so the channel is skipped.
        """
        by_site = self._source.read_tips()
        present = {site_id for site_id, samples in by_site.items() if samples}
        missing = self._site_ids - present
        if missing:
            self._logger.error(
                f'No stream tip for {self._config.name}: '
                f'missing={sorted(missing)}; skipping round'
            )
            return

        end: datetime.datetime | None = None
        for samples in by_site.values():
            site_max = max(sample.timestamp for sample in samples)
            if end is None or site_max > end:
                end = site_max
        self._process_round(end)

    def _process_round(self, end: datetime.datetime | None) -> None:
        """
        Process a round of samples. This is called when all sites have arrived for the current round.
        """
        if end is None:
            # If no end timestamp is provided, log a warning and return.
            self._logger.warning(
                f'No sample timestamps for {self._config.name}; skipping round'
            )
            return

        self._logger.info(f'All sites arrived for {self._config.name} at {end.strftime("%Y-%m-%d %H:%M:%S")} - processing at {datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")}')

        # Fetch the history for the current round.
        histories = fetch_channel_histories(
            self._config, self._history_provider, end, logger=self._logger
        )

        # Process the ranking for the current round.
        if self._config.ranking_config:
            ranking(self._config.name, histories, self._config.ranking_config, end)

        # Process the comparison for the current round.
        if self._config.compare_config:
            for site_id, samples in histories.items():
                # Get the comparison configuration for the current site.
                compare_config = self._config.compare_config

                # Fetch the histories for the extra data for the current site.
                extra_histories = fetch_histories(
                    site_id,
                    self._history_provider,
                    [cc.history_provider for cc in compare_config.compare_against],
                    end,
                    self._config.history_window,
                    logger=self._logger,
                )

                # Compare the samples for the current site with the extra data.
                compare(self._config.name, site_id, samples, extra_histories, self._config.compare_config, end)
