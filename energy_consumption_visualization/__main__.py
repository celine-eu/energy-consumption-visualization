import click
import pathlib
import pyrdp_commons.cli
import threading

from .channel import Channel
from .config import ChannelConfig
from .history import HistoryProvider
from .logger import LOGGER
from .util import load_redis_connection_pool


def run_service(config: dict, one_shot: bool = False, end: str = 'now') -> None:
    """
    Run the service. This is the main entry point for the service.

    In one-shot mode, end is 'now' (wall clock) or 'tip' (newest stream valid_time).
    """
    # Load the Redis connection pool.
    redis_pool = load_redis_connection_pool(redis_config=config['redis'])
    # Load the channel configurations.
    channel_configs = ChannelConfig.load_channel_configs(config['channels'])
    # Create the history provider.
    history_provider = HistoryProvider(config['timescale'])
    # Create the stop event.
    stop_event = threading.Event()
    # Create the channels.
    channels = [
        Channel(
            config=channel_config,
            redis_pool=redis_pool,
            history_provider=history_provider,
            stop_event=stop_event,
        )
        for channel_config in channel_configs
    ]

    if one_shot:
        LOGGER.info(
            f'Starting {len(channels)} channels in one-shot mode (end={end}) ...'
        )
    else:
        LOGGER.info(f'Starting {len(channels)} channels in service mode ...')

    for channel in channels:
        if one_shot:
            try:
                if end == 'tip':
                    channel.process_once_at_stream()
                else:
                    channel.process_once()
            except Exception as exc:
                LOGGER.exception(f'Processing failed for {channel.name}: {exc}')
        else:
            # Start the channel (service mode)
            channel.start()

    if one_shot:
        LOGGER.info('One-shot mode finished')
        return

    try:
        while not stop_event.is_set():
            stop_event.wait(1)
    except KeyboardInterrupt:
        LOGGER.info('Stopping dashboard service ...')
    finally:
        stop_event.set()
        for channel in channels:
            channel.join(timeout=10)
        LOGGER.info('Dashboard service stopped')


@click.command()
@click.option('-c', '--config', default='config.yml', help='config file path')
@click.option(
    '--one-shot',
    is_flag=True,
    help='Process each channel once and exit',
)
@click.option(
    '--end',
    type=click.Choice(['now', 'tip']),
    default=None,
    help='Window end for --one-shot: now (wall clock, default) or tip (latest stream valid_time)',
)
def main(config, one_shot, end):
    if end is not None and not one_shot:
        raise click.UsageError('--end requires --one-shot')
    if end is None:
        end = 'now'
    config_file_path = pathlib.Path(config).resolve(strict=True)
    config = pyrdp_commons.cli.setup_app(config_file=str(config_file_path), env_file=None)
    run_service(config, one_shot=one_shot, end=end)


if __name__ == '__main__':
    main()
