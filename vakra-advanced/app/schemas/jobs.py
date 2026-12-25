from pydantic import BaseModel, Field


class JobRequest(BaseModel):
    prompt: str = Field(min_length=1, max_length=100000)


class JobCompletion(BaseModel):
    result: str
    claim_token: str


class HeartbeatRequest(BaseModel):
    claim_token: str = Field(min_length=1)
