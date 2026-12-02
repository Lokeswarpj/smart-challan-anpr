"""
ROADGUARD Statutory Violation Catalog
Defines Central Motor Vehicles Rules (CMVR) & MV Act 1988/2019 Violations:
- Type 1: 'document' -> Automated Document Violations (Verified directly against central RTO database records)
- Type 2: 'roadside' -> Officer-Observed Physical/On-Spot Violations (Manual selection in field)

Vehicle Types:
- '2W': Two-Wheelers (Motorcycles, Scooters, Mopeds)
- '4W': Four-Wheelers (Motor Cars, LMV, Sedans, SUVs, Cabs)
- '3W': Three-Wheelers (Auto Rickshaws)
- 'COMMERCIAL': Heavy Goods Vehicles, Trucks, Buses (HGV/HMV)
- 'ALL': Applicable across all vehicle classes
"""

from typing import List, Dict, Any, Optional

VIOLATION_CATALOG: List[Dict[str, Any]] = [
    # =========================================================================
    # TYPE 1: AUTOMATED DOCUMENT VIOLATIONS (DATABASE-AUDITED)
    # Automatically added to challan when corresponding document is expired/pending
    # =========================================================================
    {
        "code": "VIO-INS-EXP",
        "title": "Driving Uninsured Vehicle (No Valid Insurance)",
        "section": "Section 196 Motor Vehicles Act, 1988",
        "fine": 2000,
        "type": "document",
        "document_key": "insurance",
        "applicable_to": ["ALL"],
        "description": "Operating vehicle without an active mandatory third-party or comprehensive motor insurance policy."
    },
    {
        "code": "VIO-PUC-EXP",
        "title": "Expired Pollution Under Control (PUC) Certificate",
        "section": "Section 190(2) Motor Vehicles Act, 1988",
        "fine": 2000,
        "type": "document",
        "document_key": "puc",
        "applicable_to": ["ALL"],
        "description": "Vehicle operating with an expired emission certificate or failing statutory smoke emission standards."
    },
    {
        "code": "VIO-RC-EXP",
        "title": "Operating Vehicle Without Valid Registration (Expired RC / Fitness)",
        "section": "Section 192 Motor Vehicles Act, 1988",
        "fine": 5000,
        "type": "document",
        "document_key": "rc",
        "applicable_to": ["ALL"],
        "description": "Driving an unregistered vehicle, expired Registration Certificate (RC), or expired commercial fitness."
    },
    {
        "code": "VIO-TAX-PENDING",
        "title": "Failure to Pay Motor Vehicle / Road Tax (Tax Defaulter)",
        "section": "Section 177 / Motor Vehicles Taxation Act",
        "fine": 3000,
        "type": "document",
        "document_key": "road_tax",
        "applicable_to": ["ALL"],
        "description": "Vehicle road tax / motor vehicle taxation is overdue or pending in central RTO records."
    },

    # =========================================================================
    # TYPE 2: OFFICER-OBSERVED ROADSIDE VIOLATIONS (ON-SPOT MANUAL SELECTION)
    # Selected by the traffic officer based on real-time roadside observation
    # =========================================================================
    
    # --- Two-Wheeler Specific (2W only) ---
    {
        "code": "VIO-NO-HELMET",
        "title": "Riding Two-Wheeler Without Protective Headgear (Helmet)",
        "section": "Section 194D Motor Vehicles Act, 1988",
        "fine": 1000,
        "type": "roadside",
        "applicable_to": ["2W"],
        "description": "Riding or driving a two-wheeled motorcycle without wearing a BIS-certified protective helmet."
    },
    {
        "code": "VIO-TRIPLE-RIDE",
        "title": "Pillion Overloading / Triple Riding on Two-Wheeler",
        "section": "Section 194C Motor Vehicles Act, 1988",
        "fine": 1000,
        "type": "roadside",
        "applicable_to": ["2W"],
        "description": "Carrying more than one pillion rider on a two-wheeled motorcycle in violation of safety limits."
    },

    # --- Four-Wheeler & Heavy Vehicle Specific (4W / Commercial only - NOT 2W) ---
    {
        "code": "VIO-NO-SEATBELT",
        "title": "Driving Without Fastened Safety Seatbelt",
        "section": "Section 194B Motor Vehicles Act, 1988",
        "fine": 1000,
        "type": "roadside",
        "applicable_to": ["4W", "COMMERCIAL"],
        "description": "Driver or front/rear cabin occupant travelling in motor car or commercial vehicle without wearing seatbelt."
    },
    {
        "code": "VIO-TINTED-GLASS",
        "title": "Dark / Tinted Film on Windows Exceeding Permissible Limit",
        "section": "Rule 100 CMVR / Section 177 MV Act",
        "fine": 1000,
        "type": "roadside",
        "applicable_to": ["4W", "COMMERCIAL"],
        "description": "Application of non-transparent black films on car windscreens or side windows violating visual transmission rules."
    },

    # --- General Roadside Violations (Applicable to All Vehicles) ---
    {
        "code": "VIO-NO-DL",
        "title": "Driving Without Valid Driving Licence (No DL)",
        "section": "Section 181 Motor Vehicles Act, 1988",
        "fine": 5000,
        "type": "roadside",
        "applicable_to": ["ALL"],
        "description": "Operating a motor vehicle without holding an active driving license authorizing the vehicle class."
    },
    {
        "code": "VIO-WRONG-WAY",
        "title": "Driving Against One-Way / Dangerous Wrong-Side Driving",
        "section": "Section 184 Motor Vehicles Act, 1988",
        "fine": 1500,
        "type": "roadside",
        "applicable_to": ["ALL"],
        "description": "Operating vehicle contrary to marked traffic direction, driving on wrong side of divided road, or violating one-way entry."
    },
    {
        "code": "VIO-SIGNAL-JUMP",
        "title": "Violation of Mandatory Traffic Signals (Signal Jumping)",
        "section": "Section 119/177 Motor Vehicles Act, 1988",
        "fine": 1000,
        "type": "roadside",
        "applicable_to": ["ALL"],
        "description": "Passing across stop line or entering junction during red traffic signal phase."
    },
    {
        "code": "VIO-PHONE-DRIVE",
        "title": "Use of Handheld Mobile Phone While Driving",
        "section": "Section 184(c) Motor Vehicles Act, 1988",
        "fine": 1500,
        "type": "roadside",
        "applicable_to": ["ALL"],
        "description": "Holding or communicating with a mobile telephone or digital handheld device while operating vehicle."
    },
    {
        "code": "VIO-OVERSPEED",
        "title": "Exceeding Prescribed Speed Limit (Over-speeding)",
        "section": "Section 112/183 Motor Vehicles Act, 1988",
        "fine": 1500,
        "type": "roadside",
        "applicable_to": ["ALL"],
        "description": "Driving vehicle in excess of the maximum speed limit specified by state traffic authority."
    },
    {
        "code": "VIO-DANGEROUS-DRIVE",
        "title": "Dangerous, Rash, or Reckless Driving",
        "section": "Section 184 Motor Vehicles Act, 1988",
        "fine": 1500,
        "type": "roadside",
        "applicable_to": ["ALL"],
        "description": "Driving in a dangerous manner that alarms or jeopardizes other road users, pedestrians, or property."
    },
    {
        "code": "VIO-DRUNK-DRIVE",
        "title": "Driving Under Influence of Alcohol or Drugs (DUI)",
        "section": "Section 185 Motor Vehicles Act, 1988",
        "fine": 10000,
        "type": "roadside",
        "applicable_to": ["ALL"],
        "description": "Operating motor vehicle with blood alcohol level exceeding 30mg/100ml as confirmed by breathalyzer."
    },
    {
        "code": "VIO-FANCY-PLATE",
        "title": "Defective, Obscured, or Non-Standard Number Plate",
        "section": "Section 177 MV Act / Rule 50 CMVR",
        "fine": 1000,
        "type": "roadside",
        "applicable_to": ["ALL"],
        "description": "License plate characters obscured, stylish font, illegible, or non-conforming to High Security Registration Plate (HSRP) norms."
    },
    {
        "code": "VIO-OVERLOADING",
        "title": "Overloading Passengers or Cargo in Excess of Certified Capacity",
        "section": "Section 194A Motor Vehicles Act, 1988",
        "fine": 2000,
        "type": "roadside",
        "applicable_to": ["3W", "4W", "COMMERCIAL"],
        "description": "Carrying passengers or goods exceeding the authorized seating or gross vehicle weight capacity."
    }
]

def get_normalized_vehicle_category(vehicle_class: Optional[str]) -> str:
    """
    Normalizes arbitrary RTO vehicle class strings into 4 standard categories:
    - '2W': Two-Wheelers
    - '4W': Four-Wheelers / Cars / LMV
    - '3W': Three-Wheelers / Auto
    - 'COMMERCIAL': Heavy Goods / Transport / Bus
    """
    if not vehicle_class:
        return "4W"
    vc = vehicle_class.lower()
    if any(k in vc for k in ["motorcycle", "two-wheeler", "scooter", "bike", "2-wheeler", "moped"]):
        return "2W"
    elif any(k in vc for k in ["auto", "three-wheeler", "3-wheeler", "rickshaw"]):
        return "3W"
    elif any(k in vc for k in ["commercial goods", "hgv", "hmv", "truck", "bus", "lorry", "heavy"]):
        return "COMMERCIAL"
    else:
        return "4W"

def get_violations_for_vehicle(vehicle_category: str) -> List[Dict[str, Any]]:
    """
    Returns only violations applicable to the specific vehicle category.
    """
    category = vehicle_category.upper()
    filtered = []
    for v in VIOLATION_CATALOG:
        applicable = v.get("applicable_to", ["ALL"])
        if "ALL" in applicable or category in applicable:
            filtered.append(v)
    return filtered
