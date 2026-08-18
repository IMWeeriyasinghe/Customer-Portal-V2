import uuid

from pydantic import BaseModel


class StaffListItem(BaseModel):
    employee_id: uuid.UUID
    display_name: str
    job_title: str
    status: str
    client_id: uuid.UUID | None = None
    client_name: str | None = None


class StaffDetail(StaffListItem):
    first_name: str
    last_name: str
    work_email: str
    photo_url: str
    work_pattern: str
    public_holiday_calendar: str
