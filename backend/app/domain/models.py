from typing import Literal
from pydantic import BaseModel, Field

class RunInput(BaseModel):
    request: str = Field(min_length=3,max_length=16000)
    context: str = Field(default='',max_length=16000)
    project: str = Field(default='',max_length=120)
    model: str = Field(min_length=1,max_length=150)
    mode: Literal['rapido','profesional','multiagente']='profesional'
    destination: str = Field(default='Genérico',max_length=100)
    agents: list[str] = Field(default_factory=list,max_length=6)

class Plan(BaseModel):
    objective: str
    requirements: list[str]
    missing: list[str]
    agents: list[str] = Field(max_length=6)

class Finding(BaseModel):
    title: str
    description: str
    priority: Literal['critical','high','medium','optional']
    acceptance: str
    certainty: Literal['observed','inferred','proposed']
    evidence: str
    recommendation: str = Field(min_length=1)
    reason: str = Field(min_length=1)

class Report(BaseModel):
    summary: str
    findings: list[Finding] = Field(max_length=5)
    limitations: list[str]

class Draft(BaseModel):
    prompt: str = Field(min_length=20)

class PromptExplanation(BaseModel):
    purpose: str = Field(min_length=1, max_length=500)
    approach: str = Field(min_length=1, max_length=500)
    output: str = Field(min_length=1, max_length=500)

class PromptDraft(Draft):
    title: str = Field(min_length=1, max_length=120)
    explanation: PromptExplanation
    requirements: list[str]
    missing: list[str] = Field(max_length=8)
    recommendations: list[Finding] = Field(max_length=5)

class Audit(BaseModel):
    omissions: list[str]
    warnings: list[str]

class FinalAudit(Audit):
    violations: list[str]

class Decision(BaseModel):
    decision: Literal['approved','rejected','pending']
