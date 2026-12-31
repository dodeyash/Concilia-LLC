from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator


class AllocationTargetInput(BaseModel):
    participant_id: str = Field(min_length=1, max_length=100)
    percentage: Decimal | None = Field(default=None, gt=0, le=100)

    @field_validator("participant_id")
    @classmethod
    def normalize_participant_id(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("participant_id cannot be blank")
        return normalized


class AllocationPreviewRequest(BaseModel):
    amount_minor: int = Field(ge=-1_000_000_000_000, le=1_000_000_000_000)
    currency: str = Field(default="USD", min_length=3, max_length=3)
    method: Literal["equal", "percentage"]
    targets: list[AllocationTargetInput] = Field(min_length=1, max_length=100)

    @field_validator("currency")
    @classmethod
    def normalize_currency(cls, value: str) -> str:
        normalized = value.upper()
        if not normalized.isalpha():
            raise ValueError("currency must be a three-letter ISO 4217 code")
        return normalized

    @model_validator(mode="after")
    def validate_targets(self) -> "AllocationPreviewRequest":
        participant_ids = [target.participant_id for target in self.targets]
        if len(set(participant_ids)) != len(participant_ids):
            raise ValueError("participant_id values must be unique")

        if self.method == "equal":
            if any(target.percentage is not None for target in self.targets):
                raise ValueError("equal splits must not include percentages")
            return self

        percentages = [target.percentage for target in self.targets]
        if any(percentage is None for percentage in percentages):
            raise ValueError("percentage splits require a percentage for every target")
        if sum(percentages, start=Decimal()) != Decimal(100):
            raise ValueError("percentage values must total exactly 100")
        return self


class AllocationShareResponse(BaseModel):
    participant_id: str
    exact_minor: str
    base_minor: int
    remainder: str
    remainder_rank: int
    received_remainder_minor: bool
    final_minor: int


class AllocationPreviewResponse(BaseModel):
    amount_minor: int
    allocated_minor: int
    currency: str
    method: Literal["equal", "percentage"]
    shares: list[AllocationShareResponse]
