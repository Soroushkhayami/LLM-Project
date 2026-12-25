import asyncio
import aiosqlite

from app.db import queue


def test_heartbeat_renews_lease(tmp_path, monkeypatch):
    monkeypatch.setattr(
        queue, "DB_PATH", tmp_path / "jobs.db"
    )

    async def scenario():
        await queue.init_db()

        created = await queue.add_job("Heartbeat test")
        claimed = await queue.claim_job()

        renewed = await queue.heartbeat_job(
            created["id"],
            claimed["claim_token"]
        )

        assert renewed is not None
        assert renewed["status"] == "processing"
        assert (
            renewed["lease_expires_at"]
            >= claimed["lease_expires_at"]
        )

        invalid = await queue.heartbeat_job(
            created["id"],
            "invalid-token"
        )

        assert invalid is None

        # Simulate lease expiration.
        async with aiosqlite.connect(queue.DB_PATH) as db:
            await db.execute(
                """
                UPDATE jobs
                SET lease_expires_at = ?
                WHERE id = ?
                """,
                (
                    "2000-01-01T00:00:00+00:00",
                    created["id"]
                )
            )
            await db.commit()

        expired = await queue.heartbeat_job(
            created["id"],
            claimed["claim_token"]
        )

        assert expired is None

    asyncio.run(scenario())
