from fastapi import APIRouter, Depends
from app.core.security import require_client_auth
from app.core.config import MODEL

router = APIRouter(prefix="/v1", dependencies=[Depends(require_client_auth)])


@router.get("/models")
async def list_models():
    return {"object": "list", "data": [
        {"id": MODEL, "object": "model", "created": 0, "owned_by": "local"}
    ]}
