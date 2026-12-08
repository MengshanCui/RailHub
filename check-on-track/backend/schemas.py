from pydantic import BaseModel

class GenerationRequest(BaseModel):
    prompt: str
    max_retries: int = 3

class ValidationResult(BaseModel):
    is_valid: bool
    issues: list[str]
    score: float

class CorrectionRequest(BaseModel):
    content: str
    issues: list[str]