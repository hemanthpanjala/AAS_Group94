"""Schemas (the contract) for the Silver profile record and the catalogues."""
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, model_validator


class JDRef(BaseModel):
    jd_id: str
    version: Optional[int] = None      # a missing version is caught by rule Q002, not by the schema


class RubricRef(BaseModel):
    rubric_id: str
    version: Optional[int] = None


class ProfileRecord(BaseModel):
    """One employee profile as it is stored in Silver (after parsing, before or after gates)."""
    model_config = ConfigDict(extra="allow")

    record_id: str
    run_id: str
    employee_id: str = Field(pattern=r"^E\d{4}$")
    case_type: Literal["new_hire", "promotion", "poc"]
    manager_id: str = Field(min_length=1)
    jd_ref: JDRef
    rubric_ref: RubricRef
    skills_current: list[str] = Field(min_length=1)

    display_name: Optional[str] = None
    experience_years: Optional[int] = None
    target_jd_ref: Optional[JDRef] = None
    interview_feedback: Optional[dict] = None
    appraisals: Optional[list[dict]] = None
    feedback_360: Optional[list[dict]] = None
    delivery_history: Optional[list[dict]] = None
    committee_inputs: Optional[dict] = None
    week1_notes: Optional[list[dict]] = None
    poc_brief: Optional[dict] = None
    schedule: Optional[dict] = None
    free_text: Optional[dict] = None
    provenance: Optional[list[dict]] = None

    @model_validator(mode="after")
    def sections_needed_for_case(self):
        needed = {
            "new_hire": ["interview_feedback", "week1_notes"],
            "promotion": ["target_jd_ref", "appraisals"],
            "poc": ["poc_brief"],
        }[self.case_type]
        missing = [n for n in needed if not getattr(self, n)]
        if missing:
            raise ValueError(f"missing sections for {self.case_type}: {', '.join(missing)}")
        return self


class JD(BaseModel):
    jd_id: str
    version: int
    role: str
    level: str
    status: Literal["current", "superseded"]
    effective_date: str
    required_skills: list[str] = Field(min_length=1)
    responsibilities: list[str]


class Module(BaseModel):
    module_id: str
    title: str
    prerequisites: list[str]
    skills: list[str]
    est_hours: int = Field(gt=0)
    rubric_id: str


class Criterion(BaseModel):
    name: str
    weight: float


class Rubric(BaseModel):
    rubric_id: str
    version: int
    status: Literal["current", "superseded"]
    task_type: str
    criteria: list[Criterion] = Field(min_length=1)
    pass_threshold: float = Field(gt=0, le=1)
    reviewer_role: str

    @model_validator(mode="after")
    def weights_add_up(self):
        total = round(sum(c.weight for c in self.criteria), 6)
        if total != 1.0:
            raise ValueError(f"criteria weights add up to {total}, expected 1.0")
        return self


def error_fields(exc):
    """Turn a pydantic ValidationError into [(field, message)]."""
    out = []
    for e in exc.errors():
        loc = ".".join(str(p) for p in e["loc"]) or "record"
        out.append((loc, e["msg"]))
    return out
