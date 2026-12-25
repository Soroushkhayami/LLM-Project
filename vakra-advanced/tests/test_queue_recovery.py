import asyncio
import aiosqlite

from app.db import queue


async def expire_job(job_id):
    """Simulate a worker lease that has expired."""
    async with aiosqlite.connect(queue.DB_PATH) as db:
        await db.execute(
            """
            UPDATE jobs
            SET lease_expires_at = ?
            WHERE id = ?
            """,
            ("2000-01-01T00:00:00+00:00", job_id),
        )
        await db.commit()


def test_reclaim_and_stale_token(tmp_path, monkeypatch):
    monkeypatch.setattr(queue, "DB_PATH", tmp_path / "jobs.db")

    async def scenario():
        await queue.init_db()

        created = await queue.add_job("Recovery test")
        first = await queue.claim_job()

        assert first["id"] == created["id"]
        assert first["attempts"] == 1

        # Simulate Colab disconnecting.
        await expire_job(created["id"])

        # A new worker claims the expired job.
        second = await queue.claim_job()

        assert second["id"] == created["id"]
        assert second["attempts"] == 2
        assert second["claim_token"] != first["claim_token"]

        # The old worker must not complete the job.
        stale = await queue.complete_job(
            created["id"], "Old result", first["claim_token"]
        )
        assert stale is None

        # The new worker can complete the job.
        completed = await queue.complete_job(
            created["id"], "Correct result", second["claim_token"]
        )

        assert completed["status"] == "completed"

        stored = await queue.get_job(created["id"])
        assert stored["result"] == "Correct result"

    asyncio.run(scenario())


def test_maximum_retries(tmp_path, monkeypatch):
    monkeypatch.setattr(queue, "DB_PATH", tmp_path / "jobs.db")

    async def scenario():
        await queue.init_db()

        created = await queue.add_job("Retry test")

        for attempt in range(1, 4):
            claimed = await queue.claim_job()

            assert claimed["id"] == created["id"]
            assert claimed["attempts"] == attempt

            await expire_job(created["id"])

        # Three expired attempts: no fourth claim.
        fourth = await queue.claim_job()
        assert fourth is None

        stored = await queue.get_job(created["id"])
        assert stored["status"] == "failed"
        assert stored["attempts"] == 3

    asyncio.run(scenario())
