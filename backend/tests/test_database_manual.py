import asyncio

from sqlalchemy import text

from app.core.database import (
    engine,
    close_database
)


async def test_database():

    try:

        async with engine.connect() as connection:

            result = await connection.execute(
                text(
                    "SELECT current_database(), "
                    "current_user, version();"
                )
            )

            row = result.one()

            print("PostgreSQL connection successful!")
            print(f"Database: {row[0]}")
            print(f"User: {row[1]}")
            print(f"Version: {row[2]}")

            print("\nDatabase test passed!")

    finally:

        await close_database()


if __name__ == "__main__":

    asyncio.run(test_database())