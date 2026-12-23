"""Typed contracts for requests, graph state, tools and model responses."""
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, field_validator

Kind = Literal["study","proposal","calculation","translation","action_plan","note","general","unsupported"]
Status = Literal["queued","running","awaiting_approval","completed","needs_input","needs_revision","rejected","failed"]
Mode = Literal["demo","llm"]

class RunRequest(BaseModel):
    goal: str = Field(min_length=3,max_length=1000)
    mode: Mode = "demo"
    approval: bool = True
    use_memory: bool = True
    @field_validator("goal")
    @classmethod
    def clean(cls,v):
        v=v.strip()
        if len(v)<3: raise ValueError("Describe your goal in at least 3 characters.")
        return v

class Credentials(BaseModel):
    email: str = Field(min_length=5,max_length=254)
    password: str = Field(min_length=8,max_length=128)
    @field_validator("email")
    @classmethod
    def email_format(cls,v):
        import re
        v=v.strip().lower()
        if not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+",v): raise ValueError("Enter a valid email address.")
        return v

class Approval(BaseModel):
    decision: Literal["approve","reject"]
    feedback: str = Field(default="",max_length=500)

class MemoryInput(BaseModel):
    text: str = Field(min_length=3,max_length=500)
    @field_validator("text")
    @classmethod
    def clean(cls,v):
        if len(v.strip())<3: raise ValueError("Enter a memory.")
        return v.strip()

class AgentStep(BaseModel):
    agent: str
    title: str
    content: str
    duration_ms: int = 0
    items: list[str] = Field(default_factory=list)
    attempt: int = 0

class Plan(BaseModel):
    model_config=ConfigDict(extra="forbid")
    kind: Kind
    steps: list[str] = Field(min_length=1,max_length=8)
    @field_validator("steps")
    @classmethod
    def nonempty(cls, values):
        if any(not x.strip() or len(x)>360 for x in values): raise ValueError("Invalid steps")
        return [x.strip() for x in values]

class ToolResult(BaseModel):
    tool: str
    ok: bool
    output: dict = Field(default_factory=dict)
    error: str = ""
    duration_ms: int = 0

class Draft(BaseModel):
    model_config=ConfigDict(extra="forbid")
    title: str = Field(min_length=1,max_length=180)
    sections: dict[str,str] = Field(min_length=1,max_length=12)
    @field_validator("title")
    @classmethod
    def title_nonblank(cls,v):
        if not v.strip(): raise ValueError("Empty title")
        return v.strip()
    @field_validator("sections")
    @classmethod
    def meaningful(cls,v):
        if any(not k.strip() or len(k)>100 or not x.strip() or len(x)>12000 for k,x in v.items()):
            raise ValueError("Every draft section must have a heading and content.")
        if sum(map(len,v.values()))>24000: raise ValueError("Draft too large")
        return {k.strip():x.strip() for k,x in v.items()}
    def render(self):
        return self.title+"\n\n"+"\n\n".join(f"{k}\n{v}" for k,v in self.sections.items())

class Review(BaseModel):
    model_config=ConfigDict(extra="forbid")
    passed: bool
    issues: list[str] = Field(default_factory=list,max_length=8)
    summary: str = Field(min_length=1,max_length=1200)
    @field_validator("issues")
    @classmethod
    def bounded(cls,v):
        if any(not x.strip() or len(x)>400 for x in v): raise ValueError("Invalid review issue")
        return v

class WorkflowState(BaseModel):
    goal: str
    mode: Mode = "demo"
    requested_mode: Mode = "demo"
    status: Status = "queued"
    approval_required: bool = True
    use_memory: bool = True
    approved: bool = False
    feedback: str = ""
    resume: bool = False
    kind: Kind = "unsupported"
    plan: list[str] = Field(default_factory=list)
    selected_tools: list[str] = Field(default_factory=list)
    memory: list[str] = Field(default_factory=list)
    tool_results: list[ToolResult] = Field(default_factory=list)
    draft: Draft | None = None
    review: Review | None = None
    final_answer: str = ""
    note: str = ""
    steps: list[AgentStep] = Field(default_factory=list)
    revision: int = 0
    llm_calls: int = 0
    tokens: int = 0
    artifact_text: str = ""
