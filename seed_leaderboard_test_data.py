"""Create disposable accounts for testing the class-based challenge leaderboards."""

import argparse
import asyncio
import secrets

from sqlalchemy import select

from database import AsyncSessionLocal, engine, init_db
from models import Account
from security import hash_password

TEST_CLASSES = ("Testklasse A", "Testklasse B")
TEST_ACCOUNTS = tuple(
    {
        "username": f"lbtest_{number:02d}",
        "klasse": TEST_CLASSES[0] if number <= 15 else TEST_CLASSES[1],
        "record_time": 60_000 + ((number * 17) % 30) * 2_500,
    }
    for number in range(1, 31)
)


async def seed_test_accounts() -> None:
    """Insert 30 leaderboard-only accounts without overwriting existing users."""
    await init_db()
    usernames = [account["username"] for account in TEST_ACCOUNTS]
    password_hash = hash_password(secrets.token_urlsafe(32))

    async with AsyncSessionLocal() as session, session.begin():
        result = await session.execute(
            select(Account.username).where(Account.username.in_(usernames))
        )
        existing_usernames = result.scalars().all()
        if existing_usernames:
            names = ", ".join(sorted(existing_usernames))
            raise ValueError(
                "Refusing to overwrite existing test account usernames: " + names
            )

        session.add_all(
            [
                Account(
                    username=account["username"],
                    password_hash=password_hash,
                    klasse=account["klasse"],
                    record_time=account["record_time"],
                )
                for account in TEST_ACCOUNTS
            ]
        )


async def main(apply: bool) -> None:
    """Require explicit opt-in before writing to the configured database."""
    try:
        if not apply:
            print(
                "Dry run: this will create 30 leaderboard test accounts "
                "in the database configured by DATABASE_URL. "
                "Pass --apply to continue."
            )
            return

        await seed_test_accounts()
        print(
            f"Created {len(TEST_ACCOUNTS)} test accounts "
            f"across {len(TEST_CLASSES)} classes with unique challenge times."
        )
    finally:
        await engine.dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--apply",
        action="store_true",
        help="Create the test accounts in the configured database.",
    )
    arguments = parser.parse_args()
    asyncio.run(main(arguments.apply))
