from datetime import date

from pydantic import BaseModel


class LeaveBalanceOut(BaseModel):
    leave_type_name: str
    as_of_date: date
    balance: float
    used_year_to_date: float
    units: str


class LeaveRequestOut(BaseModel):
    leave_type_name: str
    bamboo_request_id: str
    status: str
    start_date: date
    end_date: date
    amount: float
    units: str
