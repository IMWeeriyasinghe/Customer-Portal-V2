from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_scope
from app.core.db import get_db
from app.models.client import Client
from app.models.employee import Employee
from app.models.user import User
from app.schemas.me import ClientRelationshipOut, MeOut
from app.services.scope import Scope

router = APIRouter(prefix="/me", tags=["me"])


@router.get("", response_model=MeOut)
def read_me(
    current_user: User = Depends(get_current_user),
    scope: Scope = Depends(get_scope),
    db: Session = Depends(get_db),
) -> MeOut:
    if scope.is_portal_admin:
        # compute_scope() deliberately leaves visible_client_ids/
        # visible_employee_ids empty for Portal Admin (unbounded access is
        # represented by is_portal_admin=True, not by a populated set) -
        # for a real dashboard total, an admin's counts must reflect every
        # active client/employee, not the literal (empty) scope set.
        visible_client_count = db.query(Client).filter(Client.is_active.is_(True)).count()
        visible_employee_count = db.query(Employee).count()
    else:
        visible_client_count = len(scope.visible_client_ids)
        visible_employee_count = len(scope.visible_employee_ids)

    return MeOut(
        user_id=current_user.id,
        email=current_user.email,
        display_name=current_user.display_name,
        is_portal_admin=current_user.is_portal_admin,
        client_relationships=[
            ClientRelationshipOut(
                client_id=r.client_id, assignment_type=r.assignment_type, manager_scope=r.manager_scope
            )
            for r in scope.client_relationships
        ],
        visible_client_count=visible_client_count,
        visible_employee_count=visible_employee_count,
    )
