import asyncio
import os

import nats
from nats.js.api import (
    AckPolicy,
    ConsumerConfig,
    DeliverPolicy,
    DiscardPolicy,
    ReplayPolicy,
    RetentionPolicy,
    StorageType,
    StreamConfig,
)
from nats.js.client import JetStreamContext
from nats.js.errors import NotFoundError

MIB = 1024**2
DAY = 24 * 60 * 60


def make_stream_config(
    name: str,
    subjects: list[str],
    retention: RetentionPolicy,
    max_bytes: int,
    max_age: float = 0.0,
) -> StreamConfig:
    return StreamConfig(
        name=name,
        subjects=subjects,
        retention=retention,
        storage=StorageType.FILE,
        discard=DiscardPolicy.NEW,
        num_replicas=1,
        max_bytes=max_bytes,
        max_age=max_age,
        max_msgs=-1,
        max_msgs_per_subject=-1,
        no_ack=False,
    )


STREAM_CONFIGS = (
    make_stream_config(
        name="ORDERFLOW_COMMANDS",
        subjects=["orderflow.cmd.>"],
        retention=RetentionPolicy.WORK_QUEUE,
        max_bytes=512 * MIB,
    ),
    make_stream_config(
        name="ORDERFLOW_EVENTS",
        subjects=["orderflow.evt.>"],
        retention=RetentionPolicy.LIMITS,
        max_bytes=1024 * MIB,
        max_age=7 * DAY,
    ),
    make_stream_config(
        name="ORDERFLOW_DLQ",
        subjects=[
            "orderflow.dlq.*",
            "$JS.EVENT.ADVISORY.CONSUMER.MAX_DELIVERIES.ORDERFLOW_COMMANDS.*",
            "$JS.EVENT.ADVISORY.CONSUMER.MAX_DELIVERIES.ORDERFLOW_EVENTS.*",
        ],
        retention=RetentionPolicy.LIMITS,
        max_bytes=512 * MIB,
    ),
)


def make_consumer_config(
    name: str,
    filter_subject: str | None = None,
    filter_subjects: list[str] | None = None,
) -> ConsumerConfig:
    return ConsumerConfig(
        name=name,
        durable_name=name,
        filter_subject=filter_subject,
        filter_subjects=filter_subjects,
        ack_policy=AckPolicy.EXPLICIT,
        deliver_policy=DeliverPolicy.ALL,
        replay_policy=ReplayPolicy.INSTANT,
        ack_wait=30.0,
        max_deliver=5,
        max_ack_pending=32,
    )


CONSUMER_CONFIGS = (
    (
        "ORDERFLOW_COMMANDS",
        make_consumer_config(
            name="inventory-commands",
            filter_subject="orderflow.cmd.inventory.*.v1",
        ),
    ),
    (
        "ORDERFLOW_COMMANDS",
        make_consumer_config(
            name="payment-commands",
            filter_subject="orderflow.cmd.payment.*.v1",
        ),
    ),
    (
        "ORDERFLOW_EVENTS",
        make_consumer_config(
            name="order-inventory-events",
            filter_subject="orderflow.evt.inventory.*.v1",
        ),
    ),
    (
        "ORDERFLOW_EVENTS",
        make_consumer_config(
            name="order-payment-events",
            filter_subject="orderflow.evt.payment.*.v1",
        ),
    ),
    (
        "ORDERFLOW_DLQ",
        make_consumer_config(
            name="dlq-max-deliveries",
            filter_subjects=[
                "$JS.EVENT.ADVISORY.CONSUMER.MAX_DELIVERIES.ORDERFLOW_COMMANDS.*",
                "$JS.EVENT.ADVISORY.CONSUMER.MAX_DELIVERIES.ORDERFLOW_EVENTS.*",
            ],
        ),
    ),
)


def validate_stream(
    expected: StreamConfig,
    actual: StreamConfig,
) -> None:
    fields = (
        "retention",
        "storage",
        "discard",
        "num_replicas",
        "max_bytes",
        "max_age",
        "max_msgs",
        "max_msgs_per_subject",
        "no_ack",
        "discard_new_per_subject",
    )

    differences: list[str] = []

    for field in fields:
        expected_value = getattr(expected, field)
        actual_value = getattr(actual, field)

        if expected_value != actual_value:
            differences.append(f"{field}: expected={expected_value}, actual={actual_value}")

    if set(expected.subjects or []) != set(actual.subjects or []):
        differences.append(f"subjects: expected={expected.subjects}, actual={actual.subjects}")

    if differences:
        raise RuntimeError(f"Stream {expected.name} configuration drift: " + "; ".join(differences))


def validate_consumer(
    expected: ConsumerConfig,
    actual: ConsumerConfig,
) -> None:
    fields = (
        "durable_name",
        "ack_policy",
        "deliver_policy",
        "replay_policy",
        "ack_wait",
        "max_deliver",
        "max_ack_pending",
    )

    differences: list[str] = []

    for field in fields:
        expected_value = getattr(expected, field)
        actual_value = getattr(actual, field)

        if expected_value != actual_value:
            differences.append(f"{field}: expected={expected_value}, actual={actual_value}")

    if (expected.filter_subject or "") != (actual.filter_subject or ""):
        differences.append("filter_subject mismatch")

    if set(expected.filter_subjects or []) != set(actual.filter_subjects or []):
        differences.append("filter_subjects mismatch")

    if actual.deliver_subject:
        differences.append("Expected pull consumer, found push consumer")

    if actual.backoff:
        differences.append("Unexpected backoff configuration")

    if actual.inactive_threshold:
        differences.append("Unexpected inactivity threshold")

    if differences:
        raise RuntimeError(f"Consumer {expected.durable_name} configuration drift: " + "; ".join(differences))


async def ensure_consumer(
    js: JetStreamContext,
    stream: str,
    config: ConsumerConfig,
) -> None:
    if config.durable_name is None:
        raise ValueError("Durable consumer name is required")

    try:
        info = await js.consumer_info(stream, config.durable_name)
    except NotFoundError:
        info = await js.add_consumer(stream, config=config)
        validate_consumer(config, info.config)
        print(f"Created consumer: {config.durable_name}")
    else:
        validate_consumer(config, info.config)
        print(f"Verified consumer: {config.durable_name}")


async def ensure_stream(
    js: JetStreamContext,
    config: StreamConfig,
) -> None:
    if config.name is None:
        raise ValueError("Stream name is required")

    try:
        info = await js.stream_info(config.name)
    except NotFoundError:
        info = await js.add_stream(config=config)
        validate_stream(config, info.config)
        print(f"Created stream: {config.name}")
    else:
        validate_stream(config, info.config)
        print(f"Verified stream: {config.name}")


async def main() -> None:
    nc = await nats.connect(
        servers=[os.environ["NATS_URL"]],
        connect_timeout=3,
        allow_reconnect=False,
    )

    try:
        js = nc.jetstream(timeout=5)

        for stream_config in STREAM_CONFIGS:
            await ensure_stream(js, stream_config)

        for stream_name, consumer_config in CONSUMER_CONFIGS:
            await ensure_consumer(js, stream_name, consumer_config)

    finally:
        await nc.close()


if __name__ == "__main__":
    asyncio.run(main())
