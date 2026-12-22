"""US04 / US05. Only fields the browser may supply. Never accept identity or object keys."""
import re

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, ValidationError, field_validator
from typing import Literal


class ReportInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    report_type: Literal["lost", "found"]
    category_code: str = Field(min_length=1, max_length=40, pattern=r"^[a-z0-9_-]+$")
    event_start: AwareDatetime
    event_end: AwareDatetime | None = None
    description: str | None = Field(default=None, max_length=2000)
    location_kind: Literal["known", "approximate", "unknown"]
    location_label: str | None = Field(default=None, max_length=200)
    private_clues: str | None = Field(default=None, max_length=1000)

    @field_validator("event_start", "event_end", mode="before")
    @classmethod
    def iso_time(cls, value):
        if value is not None and (not isinstance(value, str) or not re.match(r"^\d{4}-\d\d-\d\dT", value)):
            raise ValueError("Use an ISO date and time with an offset")
        return value

    def errors_for(self, has_photo):
        fields = {}
        if not self.description and not has_photo:
            fields["description"] = "text_or_photo"
        if self.event_end and self.event_end < self.event_start:
            fields["event_end"] = "before_start"
        if self.location_kind == "unknown":
            if self.report_type == "found":
                fields["location_kind"] = "place_required"
            if self.location_label:
                fields["location_label"] = "unexpected"
        elif not self.location_label:
            fields["location_label"] = "required"
        if self.report_type == "lost" and self.private_clues:
            fields["private_clues"] = "found_only"
        return fields

    def params(self):
        return {"p_" + k: v or None for k, v in self.model_dump(mode="json").items()}


def parse_fields(raw, has_photo):
    try:
        data = ReportInput.model_validate_json(raw)
    except ValidationError as exc:
        fields = {}
        for error in exc.errors(include_input=False, include_url=False):
            key = next(iter(error["loc"]), "data")
            fields[key if key in ReportInput.model_fields else "data"] = "invalid"
        return None, fields
    return data, data.errors_for(has_photo)
