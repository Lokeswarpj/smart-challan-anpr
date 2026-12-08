import io
import uuid
import qrcode
import requests
from datetime import datetime, date, timedelta
from typing import List, Optional, Tuple
from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.orm import Session, joinedload
from app.core.config import settings, format_ist_timestamp
from app.db.session import get_db
from app.db.models import Challan, Vehicle, Officer, AuditLog
from app.schemas.challan import (
    ChallanCreateRequest, ChallanResponse, ChallanStatusUpdateRequest,
    DispatchRequest, DispatchResponse
)
from app.api.dependencies import get_current_officer
from app.services.pdf_generator import generate_challan_pdf
from app.services.violation_catalog import VIOLATION_CATALOG, get_violations_for_vehicle

router = APIRouter(prefix="/challans", tags=["Digital Challans"])

@router.get("/violations")
def get_violations(
    category: Optional[str] = Query(None, description="2W, 4W, 3W, COMMERCIAL, or ALL")
):
    """
    Returns statutory CMVR violation catalog categorized into:
    - 'document': automated database-audited document violations
    - 'roadside': officer-observed on-spot traffic violations
    Optionally filtered by vehicle category (2W, 4W, 3W, COMMERCIAL).
    """
    if category:
        return get_violations_for_vehicle(category)
    return VIOLATION_CATALOG

def build_challan_response(c: Challan) -> ChallanResponse:
    owner_name = c.vehicle.owner_name if c.vehicle else "N/A"
    owner_phone = c.vehicle.owner_phone if c.vehicle else "N/A"
    maker_model = c.vehicle.maker_model if c.vehicle else "N/A"
    officer_badge = c.officer.badge_number if c.officer else "OFFICER"

    return ChallanResponse(
        id=c.id,
        challan_number=c.challan_number,
        registration_number=c.registration_number,
        officer_id=c.officer_id,
        officer_badge=officer_badge,
        violation_code=c.violation_code,
        violation_title=c.violation_title,
        rule_section=c.rule_section,
        fine_amount=c.fine_amount,
        location=c.location,
        issued_at=format_ist_timestamp(c.issued_at),
        due_date=c.due_date.isoformat() if c.due_date else "",
        payment_status=c.payment_status,
        dispatch_status=c.dispatch_status,
        pdf_receipt_path=c.pdf_receipt_path,
        owner_name=owner_name,
        owner_phone=owner_phone,
        maker_model=maker_model,
        is_mock=False
    )

def _authorize_challan_access(challan: Challan, officer: Officer) -> None:
    """Restrict challan visibility and mutations to the issuing officer (or admin)."""
    if (officer.role or "").lower() != "admin" and challan.officer_id != officer.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access restricted to the issuing officer or an administrator."
        )


@router.get("", response_model=List[ChallanResponse])
def get_challans(
    registration_number: Optional[str] = Query(None),
    status: Optional[str] = Query(None),
    scope: str = Query("my", description="'my' for logged-in officer citations, 'all' for admin view"),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
    officer: Officer = Depends(get_current_officer)
):
    q = db.query(Challan)
    scope_val = scope.lower() if isinstance(scope, str) else "my"
    if (officer.role or "").lower() != "admin" or scope_val != "all":
        q = q.filter(Challan.officer_id == officer.id)
    if registration_number:
        clean = registration_number.replace(" ", "").replace("-", "").upper()
        q = q.filter(Challan.registration_number.ilike(f"%{clean}%"))
    if status and status.lower() != "all":
        q = q.filter(Challan.payment_status == status.lower())

    challans = (
        q.options(joinedload(Challan.vehicle), joinedload(Challan.officer))
        .order_by(Challan.issued_at.desc())
        .offset(offset)
        .limit(limit)
        .all()
    )
    return [build_challan_response(c) for c in challans]

@router.post("", response_model=ChallanResponse, status_code=status.HTTP_201_CREATED)
def create_challan(
    req: ChallanCreateRequest,
    db: Session = Depends(get_db),
    officer: Officer = Depends(get_current_officer)
):
    clean_plate = req.registration_number.replace(" ", "").replace("-", "").upper()
    vehicle = (
        db.query(Vehicle)
        .options(
            joinedload(Vehicle.rc_record),
            joinedload(Vehicle.insurance_record),
            joinedload(Vehicle.puc_record),
            joinedload(Vehicle.tax_record)
        )
        .filter(Vehicle.registration_number == clean_plate)
        .first()
    )
    
    if not vehicle:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Cannot issue challan: Vehicle '{clean_plate}' is not registered in the system."
        )

    # Generate sequential unique challan number
    timestamp_prefix = datetime.now().strftime("%Y%m")
    plate_part = clean_plate[:4] if len(clean_plate) >= 4 else "CHAL"
    unique_suffix = uuid.uuid4().hex[:4].upper()
    challan_num = f"CH-{timestamp_prefix}-{plate_part}-{unique_suffix}"

    # Determine title / section if using violation_type
    violation_title = req.violation_title or req.violation_type or "Traffic Non-Compliance"
    violation_code = req.violation_code or "SEC-177"
    rule_section = req.rule_section

    # Default rule_section if not provided by caller
    if not rule_section:
        if "insurance" in violation_title.lower() or violation_code == "VIO-INS-EXP":
            rule_section = "Sec 196 Motor Vehicles Act, 1988 (Uninsured Driving)"
            violation_code = "SEC-196"
        elif "puc" in violation_title.lower() or "emission" in violation_title.lower() or "pollution" in violation_title.lower() or violation_code == "VIO-PUC-EXP":
            rule_section = "Sec 190(2) Motor Vehicles Act, 1988 (Air Pollution)"
            violation_code = "SEC-190-2"
        elif "rc" in violation_title.lower() or "registration" in violation_title.lower() or violation_code == "VIO-RC-EXP":
            rule_section = "Sec 192 Motor Vehicles Act, 1988 (Unregistered Vehicle)"
            violation_code = "SEC-192"
        elif "road tax" in violation_title.lower() or "tax" in violation_title.lower() or violation_code in ("VIO-TAX-PENDING", "VIO-TAX-DEF"):
            rule_section = "Motor Vehicles Taxation Act (Unpaid Road Tax)"
            violation_code = "SEC-ROAD-TAX"
        else:
            rule_section = "Sec 177 Motor Vehicles Act, 1988"

    # --- STATUTORY DOCUMENT AUDIT ENFORCEMENT ---
    # Strictly forbid issuing non-compliance citations against vehicles whose documents are valid in central records
    today = date.today()

    # 1. Pollution Under Control (PUC)
    if (
        violation_code in ("SEC-190-2", "VIO-PUC-EXP")
        or "VIO-PUC-EXP" in violation_code
        or "puc" in violation_title.lower()
        or "pollution" in violation_title.lower()
        or "emission" in violation_title.lower()
    ):
        if vehicle.puc_record and vehicle.puc_record.status.lower() == "valid" and vehicle.puc_record.expiry_date >= today:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Statutory Audit Error: Vehicle '{clean_plate}' has a VALID Pollution Under Control (PUC) certificate in central RTO records until {vehicle.puc_record.expiry_date}. Cannot issue false citation."
            )

    # 2. Vehicle Insurance
    if (
        violation_code in ("SEC-196", "VIO-INS-EXP")
        or "VIO-INS-EXP" in violation_code
        or "insurance" in violation_title.lower()
        or "uninsured" in violation_title.lower()
    ):
        if vehicle.insurance_record and vehicle.insurance_record.status.lower() == "valid" and vehicle.insurance_record.expiry_date >= today:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Statutory Audit Error: Vehicle '{clean_plate}' has a VALID Insurance policy in central RTO records until {vehicle.insurance_record.expiry_date}. Cannot issue false citation."
            )

    # 3. Registration Certificate (RC)
    if (
        violation_code in ("SEC-192", "VIO-RC-EXP")
        or "VIO-RC-EXP" in violation_code
        or "unregistered" in violation_title.lower()
        or ("registration" in violation_title.lower() and "expired" in violation_title.lower())
    ):
        if vehicle.rc_record and vehicle.rc_record.status.lower() == "valid" and vehicle.rc_record.expiry_date >= today:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Statutory Audit Error: Vehicle '{clean_plate}' has a VALID Registration Certificate (RC) in central RTO records until {vehicle.rc_record.expiry_date}. Cannot issue false citation."
            )

    # 4. Road Tax
    if (
        violation_code in ("SEC-ROAD-TAX", "VIO-TAX-PENDING", "VIO-TAX-DEF")
        or "VIO-TAX-PENDING" in violation_code
        or "road tax" in violation_title.lower()
        or "taxation" in violation_title.lower()
    ):
        if vehicle.tax_record and vehicle.tax_record.status.lower() == "paid" and vehicle.tax_record.valid_until >= today:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Statutory Audit Error: Vehicle '{clean_plate}' has Road Tax PAID in central RTO records until {vehicle.tax_record.valid_until}. Cannot issue false citation."
            )

    # Bound string lengths safely for database storage
    violation_title = violation_title[:295]
    rule_section = rule_section[:195]
    violation_code = violation_code[:95]

    # Idempotency & Rapid Double-Submission Debounce (60-second window)
    recent_duplicate = (
        db.query(Challan)
        .options(joinedload(Challan.vehicle), joinedload(Challan.officer))
        .filter(
            Challan.registration_number == clean_plate,
            Challan.violation_code == violation_code,
            Challan.officer_id == officer.id,
            Challan.issued_at >= datetime.utcnow() - timedelta(seconds=60)
        )
        .first()
    )
    if recent_duplicate:
        return build_challan_response(recent_duplicate)

    due_days = req.due_days or 15
    due_date = date.today() + timedelta(days=due_days)

    challan = Challan(
        id=str(uuid.uuid4()),
        challan_number=challan_num,
        registration_number=clean_plate,
        officer_id=officer.id,
        violation_code=violation_code,
        violation_title=violation_title,
        rule_section=rule_section,
        fine_amount=float(req.fine_amount),
        location=req.location or officer.station,
        issued_at=datetime.utcnow(),
        due_date=due_date,
        payment_status="unpaid",
        dispatch_status="sent_both"
    )

    db.add(challan)
    
    # Log Audit in single atomic transaction
    try:
        audit = AuditLog(
            officer_id=officer.id,
            officer_badge=officer.badge_number,
            action="issue_challan",
            registration_queried=clean_plate,
            timestamp=datetime.utcnow(),
            details=f"Challan {challan.challan_number} issued for INR {challan.fine_amount:.2f} ({violation_title})."
        )
        db.add(audit)
    except Exception:
        pass

    db.commit()
    db.refresh(challan)
    return build_challan_response(challan)

@router.get("/{challan_id}", response_model=ChallanResponse)
def get_single_challan(
    challan_id: str,
    db: Session = Depends(get_db),
    officer: Officer = Depends(get_current_officer)
):
    challan = db.query(Challan).filter((Challan.id == challan_id) | (Challan.challan_number == challan_id)).first()
    if not challan:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Challan '{challan_id}' not found."
        )
    _authorize_challan_access(challan, officer)
    return build_challan_response(challan)

@router.patch("/{challan_id}/status")
def update_challan_status(
    challan_id: str,
    req: ChallanStatusUpdateRequest,
    db: Session = Depends(get_db),
    officer: Officer = Depends(get_current_officer)
):
    challan = db.query(Challan).filter((Challan.id == challan_id) | (Challan.challan_number == challan_id)).first()
    if not challan:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Challan '{challan_id}' not found."
        )
    _authorize_challan_access(challan, officer)

    challan.payment_status = req.payment_status.lower()
    try:
        db.add(AuditLog(
            officer_id=officer.id,
            officer_badge=officer.badge_number,
            action="settle_challan" if challan.payment_status == "paid" else "update_challan_status",
            registration_queried=challan.registration_number,
            timestamp=datetime.utcnow(),
            details=f"Challan {challan.challan_number} marked {challan.payment_status.upper()}."
        ))
    except Exception:
        pass
    db.commit()
    return {"success": True, "challan_id": challan.id, "payment_status": challan.payment_status}


@router.get("/{challan_id}/qr")
def get_challan_upi_qr(
    challan_id: str,
    db: Session = Depends(get_db)
):
    """Generates a scannable UPI payment QR code PNG for the specified challan."""
    challan = db.query(Challan).filter((Challan.id == challan_id) | (Challan.challan_number == challan_id)).first()
    if not challan:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Challan '{challan_id}' not found."
        )

    upi_uri = (
        f"upi://pay?pa=echallan.gov@sbi&pn=ROADGUARD"
        f"&am={challan.fine_amount:.2f}&cu=INR&tn={challan.challan_number}"
    )
    qr = qrcode.QRCode(version=1, box_size=8, border=2)
    qr.add_data(upi_uri)
    qr.make(fit=True)
    img = qr.make_image(fill_color="#171E19", back_color="#FFFFFF")
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return Response(content=buf.getvalue(), media_type="image/png")

@router.get("/{challan_id}/receipt")
def download_challan_receipt(
    challan_id: str,
    db: Session = Depends(get_db)
):
    challan = db.query(Challan).filter((Challan.id == challan_id) | (Challan.challan_number == challan_id)).first()
    if not challan:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Challan '{challan_id}' not found."
        )

    receipt_data = {
        "challan_number": challan.challan_number,
        "registration_number": challan.registration_number,
        "issued_at": format_ist_timestamp(challan.issued_at, default="Now"),
        "due_date": challan.due_date.isoformat() if challan.due_date else "15 Days",
        "location": challan.location,
        "officer_badge": challan.officer.badge_number if challan.officer else "OP-01",
        "violation_title": challan.violation_title,
        "rule_section": challan.rule_section,
        "fine_amount": challan.fine_amount,
        "owner_name": challan.vehicle.owner_name if challan.vehicle else "Registered Owner",
        "owner_phone": challan.vehicle.owner_phone if challan.vehicle else "N/A",
        "maker_model": challan.vehicle.maker_model if challan.vehicle else "Motor Vehicle",
        "fuel_type": challan.vehicle.fuel_type if challan.vehicle else "Petrol"
    }

    pdf_bytes = generate_challan_pdf(receipt_data)

    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f"attachment; filename=RoadGuard_Challan_{challan.challan_number}.pdf"
        }
    )

def _normalize_indian_phone(phone_number: str) -> Optional[str]:
    """Extracts a 10-digit Indian mobile number or returns None if invalid."""
    clean_digits = "".join(c for c in (phone_number or "") if c.isdigit())
    if len(clean_digits) > 10:
        clean_digits = clean_digits[-10:]
    return clean_digits if len(clean_digits) == 10 else None


def _send_via_traccar(clean_digits: str, message: str) -> Tuple[bool, str]:
    """Dispatches SMS via Traccar SMS Gateway (Play Store app Local Service or Cloud Relay)."""
    url = settings.TRACCAR_SMS_URL.strip()
    payload = {
        "to": f"+91{clean_digits}",
        "message": message,
    }
    headers = {"Content-Type": "application/json"}
    if settings.TRACCAR_SMS_TOKEN.strip():
        headers["Authorization"] = settings.TRACCAR_SMS_TOKEN.strip()

    try:
        r = requests.post(url, json=payload, headers=headers, timeout=10)
        if 200 <= r.status_code < 300:
            return True, f"Real SMS delivered to +91 {clean_digits} via Traccar SMS Gateway."
        err_detail = r.text.strip() if r.text else f"HTTP {r.status_code}"
        return False, f"Traccar Gateway notice ({r.status_code}): {err_detail}"
    except Exception as e:
        return False, f"Traccar Gateway unreachable at {url}: {str(e)}"


def send_carrier_sms(phone_number: str, message: str) -> Tuple[bool, str]:
    """
    Sends real carrier SMS using Traccar SMS Gateway (Play Store app).
    """
    clean_digits = _normalize_indian_phone(phone_number)
    if not clean_digits:
        return False, f"Invalid 10-digit Indian phone number: '{phone_number}'"

    if settings.TRACCAR_SMS_URL.strip():
        return _send_via_traccar(clean_digits, message)

    return False, "No SMS gateway configured. Set TRACCAR_SMS_URL and TRACCAR_SMS_TOKEN in backend/.env."

@router.post("/{challan_id}/dispatch", response_model=DispatchResponse)
def dispatch_challan(
    challan_id: str,
    req: DispatchRequest,
    db: Session = Depends(get_db),
    officer: Officer = Depends(get_current_officer)
):
    challan = db.query(Challan).filter((Challan.id == challan_id) | (Challan.challan_number == challan_id)).first()
    if not challan:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Challan '{challan_id}' not found."
        )
    _authorize_challan_access(challan, officer)

    channel = req.channel.lower()
    if channel == "email":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Email dispatch is disabled; use SMS dispatch."
        )
    new_status = "sent_sms"
    challan.dispatch_status = new_status

    target_phone = req.phone_number or (challan.vehicle.owner_phone if challan.vehicle else "")
    dispatch_msg = ""
    is_success = True

    if target_phone:
        issued_str = format_ist_timestamp(challan.issued_at, default="Now")
        notice_sms = (
            f"GOVT OF INDIA - E-CHALLAN NOTICE: #{challan.challan_number} of INR {challan.fine_amount:.0f} "
            f"issued to vehicle {challan.registration_number} for {challan.violation_title} at {challan.location} ({issued_str})."
        )
        if challan.payment_status == "paid":
            paid_sms = (
                f"GOVT OF INDIA - PAYMENT RECEIPT: Challan #{challan.challan_number} of INR {challan.fine_amount:.0f} "
                f"for {challan.registration_number} is PAID IN FULL (Spot Settlement). Thank you."
            )
            if req.include_notice:
                sent1, detail1 = send_carrier_sms(target_phone, notice_sms)
                if sent1:
                    sent2, detail2 = send_carrier_sms(target_phone, paid_sms)
                    is_success = sent2
                    dispatch_msg = (
                        f"Both Challan Notice & PAID Receipt SMS delivered to +91 {target_phone[-10:]} via Traccar SMS Gateway."
                        if sent2
                        else f"Challan SMS sent, but Paid SMS failed: {detail2}"
                    )
                else:
                    is_success = False
                    dispatch_msg = f"{detail1} (Set TRACCAR_SMS_URL & TRACCAR_SMS_TOKEN in backend/.env using the Traccar SMS Gateway Play Store app for free SIM delivery.)"
            else:
                sent, detail = send_carrier_sms(target_phone, paid_sms)
                is_success = sent
                dispatch_msg = detail if sent else f"{detail} (Set TRACCAR_SMS_URL & TRACCAR_SMS_TOKEN in backend/.env using the Traccar SMS Gateway Play Store app for free SIM delivery.)"
        else:
            sms_body = f"{notice_sms} Due date: {challan.due_date}. Pay online: https://echallan.parivahan.gov.in"
            sent, detail = send_carrier_sms(target_phone, sms_body)
            is_success = sent
            if sent:
                dispatch_msg = detail
            else:
                dispatch_msg = f"{detail} (Set TRACCAR_SMS_URL & TRACCAR_SMS_TOKEN in backend/.env using the Traccar SMS Gateway Play Store app for free SIM delivery.)"
    else:
        is_success = False
        dispatch_msg = "No registered mobile number found for this vehicle. Please enter a 10-digit recipient phone number."

    # Log to official Audit Trail
    try:
        audit = AuditLog(
            officer_id=officer.id,
            officer_badge=officer.badge_number,
            action="dispatch_sms" if channel == "sms" else "dispatch_notice",
            registration_queried=challan.registration_number,
            timestamp=datetime.utcnow(),
            details=f"Dispatched {channel.upper()} notice for challan {challan.challan_number} to {target_phone or 'N/A'}. Result: {dispatch_msg}"
        )
        db.add(audit)
    except Exception:
        pass

    db.commit()

    return DispatchResponse(
        success=is_success,
        message=dispatch_msg,
        dispatch_status=new_status
    )
