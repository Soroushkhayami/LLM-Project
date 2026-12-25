from fastapi import APIRouter, Depends
from app.core.dependencies import get_queue
from app.core.security import require_client_auth
from app.schemas.openai import encode_request
from app.services.inference import chat_completion

router = APIRouter(prefix="/v1", dependencies=[Depends(require_client_auth)])


@router.post("/chat/completions")
async def chat(body: dict, queue=Depends(get_queue)):
    payload, registry = encode_request(body)
    return await chat_completion(queue, payload, registry)
