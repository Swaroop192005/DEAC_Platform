"""
DEAC Platform — Mock Dashboard API Server
Implements all 8 API contracts for development before real Oracle APIs are available.
Run on port 8001. Backend connects to this server.
"""

import random
from datetime import datetime, timedelta
from typing import Optional

from fastapi import FastAPI, Query
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

app = FastAPI(title="RWORKS Mock Dashboard API", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# ─────────────────────────────────────────────────────────────────────────────
# Static fixtures
# ─────────────────────────────────────────────────────────────────────────────

NAVIGATION_TREE = {
    "domains": [
        {
            "id": "MTO",
            "name": "MTO",
            "children": [
                {
                    "id": "ELECTRICAL",
                    "name": "Electrical",
                    "children": [
                        {"id": "ELECTRICAL_BULK_MTO", "name": "Electrical Bulk MTO", "type": "REPORT"},
                        {"id": "ELECTRICAL_TAG", "name": "Electrical Tag", "type": "REPORT"},
                    ],
                },
                {
                    "id": "CIVIL",
                    "name": "Civil",
                    "children": [
                        {"id": "CIVIL_BULK_MTO", "name": "Civil Bulk MTO", "type": "REPORT"},
                        {"id": "CIVIL_STRUCTURAL", "name": "Civil Structural", "type": "REPORT"},
                    ],
                },
                {
                    "id": "INSTRUMENTATION",
                    "name": "Instrumentation",
                    "children": [
                        {"id": "INSTR_BULK_MTO", "name": "Instrumentation Bulk MTO", "type": "REPORT"},
                        {"id": "INSTR_TAG_LIST", "name": "Instrumentation Tag List", "type": "REPORT"},
                    ],
                },
                {
                    "id": "PIPING",
                    "name": "Piping",
                    "children": [
                        {"id": "PIPING_BULK_MTO", "name": "Piping Bulk MTO", "type": "REPORT"},
                    ],
                },
            ],
        },
        {
            "id": "RSR",
            "name": "Resource Status Report",
            "children": [
                {
                    "id": "RSR_MANPOWER",
                    "name": "Manpower",
                    "children": [
                        {"id": "RSR_MANPOWER_DAILY", "name": "Daily Manpower Report", "type": "REPORT"},
                        {"id": "RSR_MANPOWER_MONTHLY", "name": "Monthly Manpower Summary", "type": "REPORT"},
                    ],
                },
                {
                    "id": "RSR_EQUIPMENT",
                    "name": "Equipment",
                    "children": [
                        {"id": "RSR_EQUIPMENT_STATUS", "name": "Equipment Status Report", "type": "REPORT"},
                    ],
                },
            ],
        },
        {
            "id": "PROGRESS",
            "name": "Progress",
            "children": [
                {"id": "PROGRESS_WEEKLY", "name": "Weekly Progress Report", "type": "REPORT"},
                {"id": "PROGRESS_MILESTONE", "name": "Milestone Tracker", "type": "REPORT"},
            ],
        },
    ]
}

METADATA = {
    "ELECTRICAL_BULK_MTO": {
        "reportId": "ELECTRICAL_BULK_MTO",
        "reportName": "Electrical Bulk MTO",
        "description": "Electrical Bulk Material Take Off — tracks quantities of electrical materials by unit and discipline.",
        "columns": [
            {"name": "JOB_IDENTIFIER", "type": "STRING"},
            {"name": "UNIT", "type": "STRING"},
            {"name": "DISCIPLINE", "type": "STRING"},
            {"name": "MATERIAL_CODE", "type": "STRING"},
            {"name": "MATERIAL_DESCRIPTION", "type": "STRING"},
            {"name": "QUANTITY", "type": "NUMBER"},
            {"name": "UOM", "type": "STRING"},
            {"name": "STATUS", "type": "STRING"},
            {"name": "AREA", "type": "STRING"},
            {"name": "REVISION", "type": "STRING"},
        ],
    },
    "ELECTRICAL_TAG": {
        "reportId": "ELECTRICAL_TAG",
        "reportName": "Electrical Tag",
        "description": "Electrical tag list with equipment details.",
        "columns": [
            {"name": "TAG_NUMBER", "type": "STRING"},
            {"name": "DESCRIPTION", "type": "STRING"},
            {"name": "UNIT", "type": "STRING"},
            {"name": "DISCIPLINE", "type": "STRING"},
            {"name": "VOLTAGE", "type": "NUMBER"},
            {"name": "POWER_KW", "type": "NUMBER"},
            {"name": "STATUS", "type": "STRING"},
            {"name": "AREA", "type": "STRING"},
        ],
    },
    "CIVIL_BULK_MTO": {
        "reportId": "CIVIL_BULK_MTO",
        "reportName": "Civil Bulk MTO",
        "description": "Civil bulk material quantities for construction.",
        "columns": [
            {"name": "JOB_IDENTIFIER", "type": "STRING"},
            {"name": "UNIT", "type": "STRING"},
            {"name": "MATERIAL_TYPE", "type": "STRING"},
            {"name": "VOLUME_M3", "type": "NUMBER"},
            {"name": "WEIGHT_MT", "type": "NUMBER"},
            {"name": "STATUS", "type": "STRING"},
            {"name": "AREA", "type": "STRING"},
        ],
    },
    "RSR_MANPOWER_DAILY": {
        "reportId": "RSR_MANPOWER_DAILY",
        "reportName": "Daily Manpower Report",
        "description": "Daily headcount by contractor and trade.",
        "columns": [
            {"name": "DATE", "type": "DATE"},
            {"name": "CONTRACTOR", "type": "STRING"},
            {"name": "TRADE", "type": "STRING"},
            {"name": "HEADCOUNT", "type": "NUMBER"},
            {"name": "AREA", "type": "STRING"},
        ],
    },
    "PROGRESS_WEEKLY": {
        "reportId": "PROGRESS_WEEKLY",
        "reportName": "Weekly Progress Report",
        "description": "Weekly physical progress by discipline.",
        "columns": [
            {"name": "WEEK_ENDING", "type": "DATE"},
            {"name": "DISCIPLINE", "type": "STRING"},
            {"name": "PLANNED_PCT", "type": "NUMBER"},
            {"name": "ACTUAL_PCT", "type": "NUMBER"},
            {"name": "VARIANCE_PCT", "type": "NUMBER"},
            {"name": "AREA", "type": "STRING"},
        ],
    },
}

SUGGESTIONS = {
    "ELECTRICAL_BULK_MTO": [
        "Show top 10 units by total quantity",
        "Count records by discipline",
        "Show discipline distribution",
        "Find missing values in QUANTITY column",
        "Show total quantity for discipline E",
        "List all unique units",
        "Show quantity summary by area",
    ],
    "ELECTRICAL_TAG": [
        "Show all tags with power above 100 kW",
        "Count tags by status",
        "Show power distribution by unit",
        "List tags with missing voltage",
    ],
    "CIVIL_BULK_MTO": [
        "Show total volume by material type",
        "Find heaviest materials",
        "Show status distribution",
    ],
    "RSR_MANPOWER_DAILY": [
        "Show headcount trend over time",
        "Top 5 contractors by headcount",
        "Show trade distribution",
    ],
    "PROGRESS_WEEKLY": [
        "Show progress variance by discipline",
        "Which disciplines are behind plan?",
        "Show trend of actual progress over weeks",
    ],
}

GLOSSARY = {
    "terms": [
        {"term": "MTO", "meaning": "Material Take Off — a list of materials required for construction"},
        {"term": "RSR", "meaning": "Resource Status Report — tracks manpower and equipment"},
        {"term": "UOM", "meaning": "Unit of Measure (e.g., EA, M, KG, M3)"},
        {"term": "TAG", "meaning": "Unique identifier for a piece of equipment"},
        {"term": "DISCIPLINE", "meaning": "Engineering discipline (E=Electrical, C=Civil, I=Instrumentation, P=Piping)"},
        {"term": "UNIT", "meaning": "Process unit or plant area code"},
        {"term": "JOB_IDENTIFIER", "meaning": "Unique project job reference number"},
        {"term": "KW", "meaning": "Kilowatt — unit of electrical power"},
        {"term": "MT", "meaning": "Metric Ton — unit of weight"},
        {"term": "M3", "meaning": "Cubic meter — unit of volume"},
    ]
}

USER_PERMISSIONS = {
    "userId": "demo_user",
    "role": "Consultant",
    "allowedReports": [
        "ELECTRICAL_BULK_MTO", "ELECTRICAL_TAG", "CIVIL_BULK_MTO",
        "CIVIL_STRUCTURAL", "INSTR_BULK_MTO", "INSTR_TAG_LIST",
        "RSR_MANPOWER_DAILY", "RSR_MANPOWER_MONTHLY", "PROGRESS_WEEKLY",
        "PROGRESS_MILESTONE", "PIPING_BULK_MTO",
    ],
}


# ─────────────────────────────────────────────────────────────────────────────
# Data generators
# ─────────────────────────────────────────────────────────────────────────────

DISCIPLINES = ["E", "E", "E", "C", "I", "P"]
UNITS = [f"Z{i}" for i in range(400, 450)]
AREAS = ["NORTH", "SOUTH", "EAST", "WEST", "CENTRAL"]
STATUSES = ["ISSUED", "ISSUED", "ISSUED", "IN REVIEW", "DRAFT", "CANCELLED"]
MATERIAL_CODES = [f"MAT{i:04d}" for i in range(1, 200)]
MATERIAL_DESCS = [
    "Cable 4Cx95mm2", "Cable 3Cx50mm2", "Junction Box IP65",
    "Panel MCC Type", "Conduit 25mm GI", "Tray 200x50 SS",
    "Cable 2Cx10mm2", "Switch Gear 11kV", "Transformer 2MVA",
    "Motor Control Center", "Distribution Board", "Earth Bus Bar",
]
REVISIONS = ["A", "B", "C", "D"]

def _generate_electrical_bulk_mto_row(i: int) -> dict:
    return {
        "JOB_IDENTIFIER": f"J{17600 + (i % 500)}",
        "UNIT": random.choice(UNITS),
        "DISCIPLINE": random.choice(DISCIPLINES),
        "MATERIAL_CODE": random.choice(MATERIAL_CODES),
        "MATERIAL_DESCRIPTION": random.choice(MATERIAL_DESCS),
        "QUANTITY": round(random.uniform(1, 5000), 2),
        "UOM": random.choice(["M", "EA", "KG", "SET"]),
        "STATUS": random.choice(STATUSES),
        "AREA": random.choice(AREAS),
        "REVISION": random.choice(REVISIONS),
    }

def _generate_progress_row(i: int) -> dict:
    base_date = datetime(2024, 1, 7)
    week_date = base_date + timedelta(weeks=i % 52)
    planned = round(random.uniform(10, 95), 1)
    variance = round(random.uniform(-15, 5), 1)
    return {
        "WEEK_ENDING": week_date.strftime("%Y-%m-%d"),
        "DISCIPLINE": random.choice(["Electrical", "Civil", "Instrumentation", "Piping"]),
        "PLANNED_PCT": planned,
        "ACTUAL_PCT": round(max(0, min(100, planned + variance)), 1),
        "VARIANCE_PCT": variance,
        "AREA": random.choice(AREAS),
    }

def _generate_manpower_row(i: int) -> dict:
    base_date = datetime(2024, 1, 1)
    date = base_date + timedelta(days=i % 365)
    return {
        "DATE": date.strftime("%Y-%m-%d"),
        "CONTRACTOR": random.choice(["L&T", "TATA Projects", "KEC", "Siemens", "ABB India"]),
        "TRADE": random.choice(["Electrician", "Civil Engineer", "Instrumentation Tech", "Supervisor"]),
        "HEADCOUNT": random.randint(5, 200),
        "AREA": random.choice(AREAS),
    }

GENERATORS = {
    "ELECTRICAL_BULK_MTO": (_generate_electrical_bulk_mto_row, 45359),
    "ELECTRICAL_TAG": (lambda i: {
        "TAG_NUMBER": f"TAG-{i:05d}",
        "DESCRIPTION": random.choice(MATERIAL_DESCS),
        "UNIT": random.choice(UNITS),
        "DISCIPLINE": "E",
        "VOLTAGE": random.choice([240, 415, 6600, 11000]),
        "POWER_KW": round(random.uniform(0.5, 5000), 1),
        "STATUS": random.choice(STATUSES),
        "AREA": random.choice(AREAS),
    }, 3200),
    "CIVIL_BULK_MTO": (lambda i: {
        "JOB_IDENTIFIER": f"J{17600 + (i % 300)}",
        "UNIT": random.choice(UNITS),
        "MATERIAL_TYPE": random.choice(["Concrete", "Reinforcement Steel", "Piling", "Masonry"]),
        "VOLUME_M3": round(random.uniform(1, 10000), 2),
        "WEIGHT_MT": round(random.uniform(1, 500), 2),
        "STATUS": random.choice(STATUSES),
        "AREA": random.choice(AREAS),
    }, 8000),
    "RSR_MANPOWER_DAILY": (_generate_manpower_row, 5000),
    "PROGRESS_WEEKLY": (_generate_progress_row, 2080),
}


# ─────────────────────────────────────────────────────────────────────────────
# API Endpoints
# ─────────────────────────────────────────────────────────────────────────────

@app.get("/api/navigation")
def get_navigation():
    return NAVIGATION_TREE


@app.get("/api/reports/{report_id}/metadata")
def get_metadata(report_id: str):
    if report_id not in METADATA:
        return {"reportId": report_id, "reportName": report_id.replace("_", " ").title(), "columns": []}
    return METADATA[report_id]


@app.get("/api/reports/{report_id}/data")
def get_data(
    report_id: str,
    page: int = Query(1, ge=1),
    pageSize: int = Query(100, ge=1, le=1000),
):
    generator_fn, total = GENERATORS.get(report_id, (lambda i: {}, 0))
    if total == 0:
        return {"page": page, "pageSize": pageSize, "totalRecords": 0, "rows": []}

    # Seed for reproducible pages
    random.seed(report_id + str(page))
    start = (page - 1) * pageSize
    if start >= total:
        return {"page": page, "pageSize": pageSize, "totalRecords": total, "rows": []}

    count = min(pageSize, total - start)
    rows = [generator_fn(start + i) for i in range(count)]
    return {
        "page": page,
        "pageSize": pageSize,
        "totalRecords": total,
        "rows": rows,
    }


def _flatten_navigation(nodes: list, parent_path: list = None) -> list:
    """Recursively flatten navigation tree into list of report nodes."""
    parent_path = parent_path or []
    flat = []
    for node in nodes:
        current_path = parent_path + [node["name"]]
        if node.get("type") == "REPORT":
            flat.append({
                "reportId": node["id"],
                "name": node["name"],
                "path": " › ".join(parent_path) if parent_path else "",
            })
        elif "children" in node:
            flat.extend(_flatten_navigation(node["children"], current_path))
    return flat


@app.get("/api/reports/search")
def search_reports(q: str = ""):
    q_lower = q.lower().strip()
    all_reports = _flatten_navigation(NAVIGATION_TREE["domains"])
    if not q_lower:
        return {"reports": all_reports}
    results = [
        r for r in all_reports
        if q_lower in r["name"].lower() or q_lower in r["reportId"].lower()
    ]
    return {"reports": results}


@app.get("/api/reports/{report_id}/suggestions")
def get_suggestions(report_id: str):
    questions = SUGGESTIONS.get(report_id, [
        "Show top 10 records",
        "Count all records",
        "Show data distribution",
        "Find missing values",
    ])
    return {"questions": questions}


@app.get("/api/glossary")
def get_glossary():
    return GLOSSARY


@app.get("/api/user/permissions")
def get_permissions():
    return USER_PERMISSIONS


@app.post("/api/export")
def export(body: dict):
    fmt = body.get("format", "pdf")
    session_id = body.get("sessionId", "unknown")
    return {"fileUrl": f"/exports/report_{session_id[:8]}.{fmt}"}


@app.get("/api/health")
def health():
    return {"status": "ok", "service": "RWORKS Mock Dashboard API"}


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8001, log_level="info")
