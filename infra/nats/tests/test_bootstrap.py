from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from nats.js.client import JetStreamContext
from nats.js.errors import NotFoundError

from bootstrap import (
    CONSUMER_CONFIGS,
    STREAM_CONFIGS,
    ensure_consumer,
    ensure_stream,
)


@pytest.mark.asyncio
async def test_missing_stream_is_created() -> None:
    config = STREAM_CONFIGS[0]
    js = AsyncMock(spec=JetStreamContext)

    js.stream_info.side_effect = NotFoundError()
    js.add_stream.return_value = SimpleNamespace(config=config)

    await ensure_stream(js, config)

    js.add_stream.assert_awaited_once_with(config=config)


@pytest.mark.asyncio
async def test_existing_stream_is_preserved() -> None:
    config = STREAM_CONFIGS[0]
    js = AsyncMock(spec=JetStreamContext)

    js.stream_info.return_value = SimpleNamespace(config=config)

    await ensure_stream(js, config)

    js.add_stream.assert_not_awaited()


@pytest.mark.asyncio
async def test_stream_drift_is_rejected() -> None:
    config = STREAM_CONFIGS[0]
    js = AsyncMock(spec=JetStreamContext)

    actual = replace(config, max_bytes=1024)
    js.stream_info.return_value = SimpleNamespace(config=actual)

    with pytest.raises(RuntimeError, match="max_bytes"):
        await ensure_stream(js, config)

    js.add_stream.assert_not_awaited()


@pytest.mark.asyncio
async def test_missing_consumer_is_created() -> None:
    stream, config = CONSUMER_CONFIGS[0]
    js = AsyncMock(spec=JetStreamContext)

    js.consumer_info.side_effect = NotFoundError()
    js.add_consumer.return_value = SimpleNamespace(config=config)

    await ensure_consumer(js, stream, config)

    js.add_consumer.assert_awaited_once_with(stream, config=config)


@pytest.mark.asyncio
async def test_existing_consumer_is_preserved() -> None:
    stream, config = CONSUMER_CONFIGS[0]
    js = AsyncMock(spec=JetStreamContext)

    js.consumer_info.return_value = SimpleNamespace(config=config)

    await ensure_consumer(js, stream, config)

    js.add_consumer.assert_not_awaited()


@pytest.mark.asyncio
async def test_consumer_drift_is_rejected() -> None:
    stream, config = CONSUMER_CONFIGS[0]
    js = AsyncMock(spec=JetStreamContext)

    actual = replace(config, max_ack_pending=33)
    js.consumer_info.return_value = SimpleNamespace(config=actual)

    with pytest.raises(RuntimeError, match="max_ack_pending"):
        await ensure_consumer(js, stream, config)

    js.add_consumer.assert_not_awaited()
