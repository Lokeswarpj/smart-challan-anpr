export const MOCK_CHALLANS = [
  {
    id: "CH-202611-KA05-1049",
    registration_number: "KA05NB3321",
    owner_name: "Kiran Gowda",
    violation_code: "VIO-NO-HELMET",
    violation_title: "Riding Two-Wheeler Without Protective Headgear (Helmet)",
    rule_section: "Section 194D Motor Vehicles Act",
    fine_amount: 1000,
    location: "Jayanagar 4th Block Signal, Bengaluru",
    issued_at: "2026-10-12 11:30 AM",
    due_date: "2026-11-11",
    payment_status: "unpaid",
    dispatch_status: "sent_both",
    officer_name: "Sub-Inspector Ramesh Kumar",
    officer_badge: "KA-POL-1001"
  },
  {
    id: "CH-202610-KA53-4412",
    registration_number: "KA53Z9000",
    owner_name: "Deepak Choudhury",
    violation_code: "VIO-SIGNAL-JUMP",
    violation_title: "Violation of Mandatory Traffic Signals (Signal Jumping)",
    rule_section: "Section 119/177 Motor Vehicles Act",
    fine_amount: 1000,
    location: "Tin Factory Junction, KR Puram, Bengaluru",
    issued_at: "2026-10-20 04:15 PM",
    due_date: "2026-11-19",
    payment_status: "unpaid",
    dispatch_status: "sent_sms",
    officer_name: "Head Constable Lokesh Gowda",
    officer_badge: "KA-POL-1002"
  },
  {
    id: "CH-202609-DL04-8921",
    registration_number: "DL04CC9999",
    owner_name: "Vikram Malhotra",
    violation_code: "VIO-OVERSPEED",
    violation_title: "Exceeding Prescribed Speed Limit (Over-speeding)",
    rule_section: "Section 112/183 Motor Vehicles Act",
    fine_amount: 1500,
    location: "Outer Ring Road, West Delhi",
    issued_at: "2026-09-14 02:45 PM",
    due_date: "2026-10-14",
    payment_status: "paid",
    dispatch_status: "sent_both",
    officer_name: "Sub-Inspector Ramesh Kumar",
    officer_badge: "KA-POL-1001"
  },
  {
    id: "CH-202604-MH02-9901",
    registration_number: "MH02CB5555",
    owner_name: "Metro Transport Logistics",
    violation_code: "VIO-RC-EXP",
    violation_title: "Operating Vehicle Without Valid Registration (Expired Fitness)",
    rule_section: "Section 192 Motor Vehicles Act",
    fine_amount: 5000,
    location: "Western Express Highway Checkpoint, Mumbai",
    issued_at: "2026-04-12 09:20 AM",
    due_date: "2026-05-12",
    payment_status: "unpaid",
    dispatch_status: "sent_email",
    officer_name: "Assistant Commissioner Anand Patil",
    officer_badge: "KA-POL-ADMIN"
  },
  {
    id: "CH-202611-KA01-3320",
    registration_number: "KA01AB1234",
    owner_name: "Rahul Sharma",
    violation_code: "VIO-NO-SEATBELT",
    violation_title: "Driving Without Fastened Safety Seatbelt",
    rule_section: "Section 194B Motor Vehicles Act",
    fine_amount: 1000,
    location: "Koramangala 80ft Road, Bengaluru",
    issued_at: "2026-07-08 05:10 PM",
    due_date: "2026-08-07",
    payment_status: "paid",
    dispatch_status: "sent_both",
    officer_name: "Sub-Inspector Ramesh Kumar",
    officer_badge: "KA-POL-1001"
  }
];

export const VIOLATION_TYPES = [
  // =========================================================================
  // TYPE 1: AUTOMATED DOCUMENT VIOLATIONS (DATABASE-AUDITED)
  // Automatically loaded into challan when corresponding document is expired/pending
  // =========================================================================
  {
    code: "VIO-INS-EXP",
    title: "Driving Uninsured Vehicle (No Valid Insurance)",
    section: "Section 196 Motor Vehicles Act, 1988",
    fine: 2000,
    type: "document",
    category: "statutory",
    documentKey: "insurance",
    applicable_to: ["ALL"],
    description: "Operating vehicle without an active mandatory third-party or comprehensive motor insurance policy."
  },
  {
    code: "VIO-PUC-EXP",
    title: "Expired Pollution Under Control (PUC) Certificate",
    section: "Section 190(2) Motor Vehicles Act, 1988",
    fine: 2000,
    type: "document",
    category: "statutory",
    documentKey: "puc",
    applicable_to: ["ALL"],
    description: "Vehicle operating with an expired emission certificate or failing statutory smoke emission standards."
  },
  {
    code: "VIO-RC-EXP",
    title: "Operating Vehicle Without Valid Registration (Expired RC / Fitness)",
    section: "Section 192 Motor Vehicles Act, 1988",
    fine: 5000,
    type: "document",
    category: "statutory",
    documentKey: "rc",
    applicable_to: ["ALL"],
    description: "Driving an unregistered vehicle, expired Registration Certificate (RC), or expired commercial fitness."
  },
  {
    code: "VIO-TAX-PENDING",
    title: "Failure to Pay Motor Vehicle / Road Tax (Tax Defaulter)",
    section: "Section 177 / Motor Vehicles Taxation Act",
    fine: 3000,
    type: "document",
    category: "statutory",
    documentKey: "road_tax",
    applicable_to: ["ALL"],
    description: "Vehicle road tax / motor vehicle taxation is overdue or pending in central RTO records."
  },

  // =========================================================================
  // TYPE 2: OFFICER-OBSERVED ROADSIDE VIOLATIONS (ON-SPOT MANUAL SELECTION)
  // Selected by the traffic officer based on physical real-time roadside observation
  // =========================================================================

  // --- Two-Wheeler Specific (2W only) ---
  {
    code: "VIO-NO-HELMET",
    title: "Riding Two-Wheeler Without Protective Headgear (Helmet)",
    section: "Section 194D Motor Vehicles Act, 1988",
    fine: 1000,
    type: "roadside",
    category: "moving",
    applicable_to: ["2W"],
    description: "Riding or driving a two-wheeled motorcycle without wearing a BIS-certified protective helmet."
  },
  {
    code: "VIO-TRIPLE-RIDE",
    title: "Pillion Overloading / Triple Riding on Two-Wheeler",
    section: "Section 194C Motor Vehicles Act, 1988",
    fine: 1000,
    type: "roadside",
    category: "moving",
    applicable_to: ["2W"],
    description: "Carrying more than one pillion rider on a two-wheeled motorcycle in violation of safety limits."
  },

  // --- Four-Wheeler & Heavy Vehicle Specific (4W / Commercial only - NOT 2W) ---
  {
    code: "VIO-NO-SEATBELT",
    title: "Driving Without Fastened Safety Seatbelt",
    section: "Section 194B Motor Vehicles Act, 1988",
    fine: 1000,
    type: "roadside",
    category: "moving",
    applicable_to: ["4W", "COMMERCIAL"],
    description: "Driver or front/rear cabin occupant travelling in motor car or commercial vehicle without wearing seatbelt."
  },
  {
    code: "VIO-TINTED-GLASS",
    title: "Dark / Tinted Film on Windows Exceeding Permissible Limit",
    section: "Rule 100 CMVR / Section 177 MV Act",
    fine: 1000,
    type: "roadside",
    category: "moving",
    applicable_to: ["4W", "COMMERCIAL"],
    description: "Application of non-transparent black films on car windscreens or side windows violating visual transmission rules."
  },

  // --- General Roadside Violations (Applicable to All Vehicles) ---
  {
    code: "VIO-NO-DL",
    title: "Driving Without Valid Driving Licence (No DL)",
    section: "Section 181 Motor Vehicles Act, 1988",
    fine: 5000,
    type: "roadside",
    category: "moving",
    applicable_to: ["ALL"],
    description: "Operating a motor vehicle without holding an active driving license authorizing the vehicle class."
  },
  {
    code: "VIO-WRONG-WAY",
    title: "Driving Against One-Way / Dangerous Wrong-Side Driving",
    section: "Section 184 Motor Vehicles Act, 1988",
    fine: 1500,
    type: "roadside",
    category: "moving",
    applicable_to: ["ALL"],
    description: "Operating vehicle contrary to marked traffic direction, driving on wrong side of divided road, or violating one-way entry."
  },
  {
    code: "VIO-SIGNAL-JUMP",
    title: "Violation of Mandatory Traffic Signals (Signal Jumping)",
    section: "Section 119/177 Motor Vehicles Act, 1988",
    fine: 1000,
    type: "roadside",
    category: "moving",
    applicable_to: ["ALL"],
    description: "Passing across stop line or entering junction during red traffic signal phase."
  },
  {
    code: "VIO-PHONE-DRIVE",
    title: "Use of Handheld Mobile Phone While Driving",
    section: "Section 184(c) Motor Vehicles Act, 1988",
    fine: 1500,
    type: "roadside",
    category: "moving",
    applicable_to: ["ALL"],
    description: "Holding or communicating with a mobile telephone or digital handheld device while operating vehicle."
  },
  {
    code: "VIO-OVERSPEED",
    title: "Exceeding Prescribed Speed Limit (Over-speeding)",
    section: "Section 112/183 Motor Vehicles Act, 1988",
    fine: 1500,
    type: "roadside",
    category: "moving",
    applicable_to: ["ALL"],
    description: "Driving vehicle in excess of the maximum speed limit specified by state traffic authority."
  },
  {
    code: "VIO-DANGEROUS-DRIVE",
    title: "Dangerous, Rash, or Reckless Driving",
    section: "Section 184 Motor Vehicles Act, 1988",
    fine: 1500,
    type: "roadside",
    category: "moving",
    applicable_to: ["ALL"],
    description: "Driving in a dangerous manner that alarms or jeopardizes other road users, pedestrians, or property."
  },
  {
    code: "VIO-DRUNK-DRIVE",
    title: "Driving Under Influence of Alcohol or Drugs (DUI)",
    section: "Section 185 Motor Vehicles Act, 1988",
    fine: 10000,
    type: "roadside",
    category: "moving",
    applicable_to: ["ALL"],
    description: "Operating motor vehicle with blood alcohol level exceeding 30mg/100ml as confirmed by breathalyzer."
  },
  {
    code: "VIO-FANCY-PLATE",
    title: "Defective, Obscured, or Non-Standard Number Plate",
    section: "Section 177 MV Act / Rule 50 CMVR",
    fine: 1000,
    type: "roadside",
    category: "moving",
    applicable_to: ["ALL"],
    description: "License plate characters obscured, stylish font, illegible, or non-conforming to HSRP norms."
  },
  {
    code: "VIO-OVERLOADING",
    title: "Overloading Passengers or Cargo in Excess of Certified Capacity",
    section: "Section 194A Motor Vehicles Act, 1988",
    fine: 2000,
    type: "roadside",
    category: "moving",
    applicable_to: ["3W", "4W", "COMMERCIAL"],
    description: "Carrying passengers or goods exceeding authorized seating or gross vehicle weight capacity."
  }
];

