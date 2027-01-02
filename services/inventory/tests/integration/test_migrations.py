import asyncio
import uuid
from collections.abc import AsyncIterator, Iterator
from datetime import UTC, datetime
from pathlib import Path

import pytest
import pytest_asyncio
from alembic import command
from alembic.config import Config
from pydantic import SecretStr
from sqlalchemy import Connection, insert, inspect
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncConnection, create_async_engine
from testcontainers.community.postgres import PostgresContainer

from src.infrastructure.core.config import DatabaseSettings
from src.infrastructure.database.models import Product, StockItem


@pytest.fixture(scope="module")
def database_settings() -> Iterator[DatabaseSettings]:
    with PostgresContainer("postgres:17", username="postgres", password="test-admin", dbname="inventory_db") as db:
        result = db.exec(
            [
                "psql",
                "-U",
                "postgres",
                "-d",
                "inventory_db",
                "-v",
                "ON_ERROR_STOP=1",
                "-c",
                "CREATE ROLE inventory_user LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE PASSWORD 'test-inventory'",
                "-c",
                "ALTER DATABASE inventory_db OWNER TO inventory_user",
            ]
        )
        assert result.exit_code == 0, result.output.decode()

        yield DatabaseSettings(
            host=db.get_container_host_ip(),
            port=db.get_exposed_port(5432),
            name="inventory_db",
            user="inventory_user",
            password=SecretStr("test-inventory"),
        )


@pytest.fixture
def alembic_config(database_settings: DatabaseSettings) -> Config:
    config = Config(Path(__file__).resolve().parents[2] / "alembic.ini")
    config.attributes["database_settings"] = database_settings
    return config


def primary_keys(connection: Connection) -> dict[str, list[str]]:
    inspector = inspect(connection)
    return {
        table: inspector.get_pk_constraint(table)["constrained_columns"]
        for table in inspector.get_table_names()
        if table != "alembic_version"
    }


async def read_primary_keys(database_settings: DatabaseSettings) -> dict[str, list[str]]:
    engine = create_async_engine(database_settings.sqlalchemy_url)
    try:
        async with engine.connect() as connection:
            return await connection.run_sync(primary_keys)
    finally:
        await engine.dispose()


def test_initial_migration_round_trip(alembic_config: Config, database_settings: DatabaseSettings) -> None:
    expected = {"product": ["id"], "stock_item": ["product_id"]}

    assert asyncio.run(read_primary_keys(database_settings)) == {}
    command.upgrade(alembic_config, "head")
    command.check(alembic_config)
    assert asyncio.run(read_primary_keys(database_settings)) == expected

    command.downgrade(alembic_config, "base")
    assert asyncio.run(read_primary_keys(database_settings)) == {}

    command.upgrade(alembic_config, "head")
    command.check(alembic_config)
    assert asyncio.run(read_primary_keys(database_settings)) == expected
    command.downgrade(alembic_config, "base")


@pytest.fixture
def migrated_database(alembic_config: Config) -> Iterator[None]:
    command.upgrade(alembic_config, "head")
    yield
    command.downgrade(alembic_config, "base")


@pytest_asyncio.fixture
async def connection(database_settings: DatabaseSettings, migrated_database: None) -> AsyncIterator[AsyncConnection]:
    engine = create_async_engine(database_settings.sqlalchemy_url)
    try:
        async with engine.connect() as connection:
            yield connection
    finally:
        await engine.dispose()


async def insert_product(connection: AsyncConnection, price: int = 100) -> uuid.UUID:
    product_id = await connection.scalar(
        insert(Product)
        .values(name="Widget", price=price, is_active=True, created_at=datetime.now(UTC))
        .returning(Product.id)
    )
    assert product_id is not None
    return product_id


@pytest.mark.asyncio
async def test_valid_price_and_stock_bounds(connection: AsyncConnection) -> None:
    zero_stock_product_id = await insert_product(connection, price=1)
    reserved_stock_product_id = await insert_product(connection, price=2**63 - 1)
    assert zero_stock_product_id.version == 4

    await connection.execute(
        insert(StockItem),
        [
            {"product_id": zero_stock_product_id, "on_hand": 0, "reserved": 0, "updated_at": datetime.now(UTC)},
            {"product_id": reserved_stock_product_id, "on_hand": 1, "reserved": 1, "updated_at": datetime.now(UTC)},
        ],
    )
    await connection.commit()


@pytest.mark.asyncio
@pytest.mark.parametrize("price", [0, -1])
async def test_price_must_be_positive(connection: AsyncConnection, price: int) -> None:
    with pytest.raises(IntegrityError, match="ck_product_price_positive"):
        await insert_product(connection, price=price)


@pytest.mark.asyncio
@pytest.mark.parametrize(("on_hand", "reserved"), [(1, -1), (0, 1), (-1, 0)])
async def test_reserved_must_be_between_zero_and_on_hand(
    connection: AsyncConnection, on_hand: int, reserved: int
) -> None:
    product_id = await insert_product(connection)

    with pytest.raises(IntegrityError, match="ck_stock_item_reserved_bounds"):
        await connection.execute(
            insert(StockItem).values(
                product_id=product_id, on_hand=on_hand, reserved=reserved, updated_at=datetime.now(UTC)
            )
        )


@pytest.mark.asyncio
async def test_stock_item_requires_a_product(connection: AsyncConnection) -> None:
    with pytest.raises(IntegrityError, match="stock_item_product_id_fkey") as error:
        await connection.execute(
            insert(StockItem).values(product_id=uuid.uuid4(), on_hand=0, reserved=0, updated_at=datetime.now(UTC))
        )

    assert getattr(error.value.orig, "sqlstate", None) == "23503"


@pytest.mark.asyncio
async def test_product_can_have_only_one_stock_item(connection: AsyncConnection) -> None:
    product_id = await insert_product(connection)
    stock_item = insert(StockItem).values(product_id=product_id, on_hand=0, reserved=0, updated_at=datetime.now(UTC))
    await connection.execute(stock_item)

    with pytest.raises(IntegrityError, match="stock_item_pkey") as error:
        await connection.execute(stock_item)

    assert getattr(error.value.orig, "sqlstate", None) == "23505"
