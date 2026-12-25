from fastapi import APIRouter, Depends, HTTPException
from app.core.dependencies import get_queue
from app.core.security import require_worker_auth
from app.schemas.jobs import JobCompletion, HeartbeatRequest

router = APIRouter(prefix="/worker", dependencies=[Depends(require_worker_auth)])


@router.post("/claim")
async def worker_claim(queue=Depends(get_queue)):
    return {"job": await queue.claim_job()}


@router.post("/jobs/{job_id}/complete")
async def worker_complete(job_id: str, request: JobCompletion, queue=Depends(get_queue)):
    job = await queue.complete_job(job_id, request.result, request.claim_token)
    if job is None:
        raise HTTPException(409, "Invalid claim, expired lease, or job not processing")
    return {"job": job}


@router.post("/jobs/{job_id}/heartbeat")
async def worker_heartbeat(job_id: str, request: HeartbeatRequest, queue=Depends(get_queue)):
    job = await queue.heartbeat_job(job_id, request.claim_token)
    if job is None:
        raise HTTPException(409, "Invalid token or expired lease")
    return {"job": job}
