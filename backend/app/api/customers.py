"""Customer Management API endpoints (API_DESIGN.md). No prediction endpoints here."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy.orm import Session

from backend.app.api.deps import get_client_ip, get_current_user, pagination_params, require_roles
from backend.app.database.session import get_db
from backend.app.models.entities import Customer, Prediction, User
from backend.app.schemas.customer import (
    CustomerCreateRequest,
    CustomerDetailResponse,
    CustomerListItem,
    CustomerSortLiteral,
    CustomerUpdateRequest,
    FinancialProfileInput,
    FinancialProfileResponse,
    LatestPredictionSummary,
    PaginatedCustomersResponse,
)
from backend.app.services import customer_service

router = APIRouter(prefix="/customers", tags=["customers"])


def _to_detail_response(customer: Customer, latest_pred: Prediction | None) -> CustomerDetailResponse:
    pred_summary = (
        LatestPredictionSummary(
            id=latest_pred.id,
            probability=latest_pred.probability,
            risk_category=latest_pred.risk_category,
            model_version_id=latest_pred.model_version_id,
            created_at=latest_pred.created_at,
        )
        if latest_pred is not None
        else None
    )
    return CustomerDetailResponse(
        id=customer.id,
        customer_ref=customer.customer_ref,
        full_name=customer.full_name,
        is_active=customer.is_active,
        created_by=customer.created_by,
        created_at=customer.created_at,
        updated_at=customer.updated_at,
        financial_profile=FinancialProfileResponse.model_validate(customer.financial_profile),
        latest_prediction=pred_summary,
    )


@router.post("", response_model=CustomerDetailResponse, status_code=status.HTTP_201_CREATED)
def create_customer(
    payload: CustomerCreateRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CustomerDetailResponse:
    customer = customer_service.create_customer_with_profile(
        db,
        actor=current_user,
        customer_ref=payload.customer_ref,
        full_name=payload.full_name,
        profile_in=payload.financial_profile,
        ip_address=get_client_ip(request),
    )
    return _to_detail_response(customer, None)


@router.get("", response_model=PaginatedCustomersResponse)
def list_customers(
    search: str | None = Query(default=None, max_length=255),
    is_active: bool | None = Query(default=True),
    sort: CustomerSortLiteral = Query(default="created_at"),
    pagination: tuple[int, int] = Depends(pagination_params),
    _current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> PaginatedCustomersResponse:
    page, page_size = pagination
    rows, total = customer_service.list_customers(
        db,
        search=search,
        is_active=is_active,
        sort=sort,
        page=page,
        page_size=page_size,
    )
    items = [
        CustomerListItem(
            id=cust.id,
            customer_ref=cust.customer_ref,
            full_name=cust.full_name,
            is_active=cust.is_active,
            latest_risk_category=latest_risk,
            created_at=cust.created_at,
            updated_at=cust.updated_at,
        )
        for cust, latest_risk in rows
    ]
    return PaginatedCustomersResponse(items=items, page=page, page_size=page_size, total=total)


@router.get("/{customer_id}", response_model=CustomerDetailResponse)
def get_customer(
    customer_id: int,
    _current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CustomerDetailResponse:
    customer, latest_pred = customer_service.get_customer_detail(db, customer_id)
    return _to_detail_response(customer, latest_pred)


@router.patch("/{customer_id}", response_model=CustomerDetailResponse)
def update_customer(
    customer_id: int,
    payload: CustomerUpdateRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CustomerDetailResponse:
    customer, latest_pred = customer_service.update_customer_name(
        db,
        actor=current_user,
        customer_id=customer_id,
        full_name=payload.full_name,
        ip_address=get_client_ip(request),
    )
    return _to_detail_response(customer, latest_pred)


@router.put("/{customer_id}/financial-profile", response_model=FinancialProfileResponse)
def replace_financial_profile(
    customer_id: int,
    payload: FinancialProfileInput,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> FinancialProfileResponse:
    profile = customer_service.replace_financial_profile(
        db,
        actor=current_user,
        customer_id=customer_id,
        profile_in=payload,
        ip_address=get_client_ip(request),
    )
    return FinancialProfileResponse.model_validate(profile)


@router.post("/{customer_id}/deactivate", response_model=CustomerDetailResponse)
def deactivate_customer(
    customer_id: int,
    request: Request,
    admin: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
) -> CustomerDetailResponse:
    customer, latest_pred = customer_service.set_customer_active_status(
        db,
        admin=admin,
        customer_id=customer_id,
        is_active=False,
        ip_address=get_client_ip(request),
    )
    return _to_detail_response(customer, latest_pred)


@router.post("/{customer_id}/reactivate", response_model=CustomerDetailResponse)
def reactivate_customer(
    customer_id: int,
    request: Request,
    admin: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
) -> CustomerDetailResponse:
    customer, latest_pred = customer_service.set_customer_active_status(
        db,
        admin=admin,
        customer_id=customer_id,
        is_active=True,
        ip_address=get_client_ip(request),
    )
    return _to_detail_response(customer, latest_pred)
