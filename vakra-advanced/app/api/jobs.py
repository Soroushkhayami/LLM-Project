from fastapi import APIRouter, Depends, HTTPException
from app.core.config import PREFIX
from app.core.dependencies import get_queue
from app.core.security import require_client_auth
from app.schemas.jobs import JobRequest

router = APIRouter(dependencies=[Depends(require_client_auth)])


@router.post("/jobs", status_code=201)
async def create_job(request: JobRequest, queue=Depends(get_queue)):
    if request.prompt.startswith(PREFIX):
        raise HTTPException(422, "Reserved internal chat envelope; use /v1/chat/completions")
    return await queue.add_job(request.prompt)


@router.get("/jobs/{job_id}")
async def read_job(job_id: str, queue=Depends(get_queue)):
    job = await queue.get_job(job_id)
    if job is None:
        raise HTTPException(404, "Job not found")
    return job
