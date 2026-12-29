
import sqlite3
import json
from pathlib import Path

# Database file location
DB_NAME = Path(__file__).parent / "herbarium_database_trays.db"


# Fields stored in the inventory table
INVENTORY_COLUMNS = [
    "tray_title",
    "inventory_date",
    "current_location",
    "row",
    "column",
    "tray",
    "inventoried_by",
    "image_paths",
    "human_notes",
    "short_ai_summary",
    "ai_confidence_notes",
]


# Assessment fields returned by AI analysis
ASSESSMENT_FIELDS = {
    "general_tray": [
        "unit_type",
        "count_type",
        "estimated_count",
        "exact_count",
    ],
    "packaging_condition": [
        "packaging",
        "actions_needed",
    ],
    "labels_documentation": [
        "label_present",
        "sample_barcode_present",
        "data_located_on",
        "collector",
        "collector_number",
        "collection_date",
        "other_documentation",
    ],
    "geographic_information": [
        "geographic_data",
        "coverage",
        "regions",
        "countries",
        "subregions",
        "localities",
    ],
    "identification_curation": [
        "identification",
        "genera_list",
        "determination_details",
        "identifiers",
        "type_material_present",
    ],
}


# Flatten assessment fields into database column names
ASSESSMENT_COLUMNS = []

for section, fields in ASSESSMENT_FIELDS.items():
    for field in fields:
        ASSESSMENT_COLUMNS.append(f"{section}__{field}")


SUMMARY_COLUMNS = INVENTORY_COLUMNS + ASSESSMENT_COLUMNS


def get_connection():
    """Create and return a database connection."""
    conn = sqlite3.connect(DB_NAME)
    conn.row_factory = sqlite3.Row
    return conn


def db_init():
    """Create the database and add missing columns to existing tables."""

    columns_sql = [
        "tray_title TEXT PRIMARY KEY",
        "inventory_date TEXT",
        "current_location TEXT",
        '"row" TEXT',
        '"column" TEXT',
        '"tray" TEXT',
        "inventoried_by TEXT",
        "image_paths TEXT",
        "human_notes TEXT",
        "short_ai_summary TEXT",
        "ai_confidence_notes TEXT",
    ]

    for column in ASSESSMENT_COLUMNS:
        columns_sql.append(f'"{column}" TEXT')

    conn = get_connection()

    try:
        conn.execute(
            f"""
            CREATE TABLE IF NOT EXISTS trays (
                {", ".join(columns_sql)}
            )
            """
        )

        # Check which columns already exist in the database.
        existing_columns = {
            row["name"]
            for row in conn.execute("PRAGMA table_info(trays)").fetchall()
        }

        # Add any missing inventory and assessment columns.
        required_columns = {}

        for column in INVENTORY_COLUMNS:
            if column != "tray_title":
                required_columns[column] = "TEXT"

        for column in ASSESSMENT_COLUMNS:
            required_columns[column] = "TEXT"

        for column, column_type in required_columns.items():
            if column not in existing_columns:
                conn.execute(
                    f'ALTER TABLE trays ADD COLUMN "{column}" {column_type}'
                )

        conn.commit()

    finally:
        conn.close()


def save_tray(data):
    """Save a tray record to the database."""

    values = []

    for column in INVENTORY_COLUMNS:
        value = data.get(column)

        if isinstance(value, (list, dict)):
            value = json.dumps(value)

        values.append(value)

    for column in ASSESSMENT_COLUMNS:
        value = data.get(column)

        if isinstance(value, (list, dict)):
            value = json.dumps(value)

        values.append(value)

    columns = INVENTORY_COLUMNS + ASSESSMENT_COLUMNS
    placeholders = ", ".join(["?"] * len(columns))
    column_names = ", ".join(f'"{column}"' for column in columns)

    conn = get_connection()

    try:
        conn.execute(
            f"""
            INSERT OR REPLACE INTO trays ({column_names})
            VALUES ({placeholders})
            """,
            values,
        )
        conn.commit()

    finally:
        conn.close()


def get_tray(tray_title):
    """Retrieve one tray record by its title."""

    conn = get_connection()

    try:
        row = conn.execute(
            "SELECT * FROM trays WHERE tray_title = ?",
            (tray_title,),
        ).fetchone()

        return dict(row) if row else None

    finally:
        conn.close()


def get_tray_dict(tray_title):
    """Alias for retrieving a tray as a dictionary."""
    return get_tray(tray_title)


def get_all_trays():
    """Retrieve all tray records."""

    conn = get_connection()

    try:
        rows = conn.execute(
            "SELECT * FROM trays ORDER BY inventory_date DESC"
        ).fetchall()

        return [dict(row) for row in rows]

    finally:
        conn.close()


def tray_title_exists(tray_title):
    """Check whether a tray title already exists."""
    return get_tray(tray_title) is not None


def export_tray_json(tray_title):
    """Export one tray record as a JSON string."""

    tray_record = get_tray(tray_title)

    if tray_record is None:
        return None

    return json.dumps(tray_record, indent=4, ensure_ascii=False)


def delete_tray(tray_title):
    """Delete a tray record from the database."""

    conn = get_connection()

    try:
        conn.execute(
            "DELETE FROM trays WHERE tray_title = ?",
            (tray_title,),
        )
        conn.commit()

    finally:
        conn.close()


def get_database_columns():
    """Return the column names in the trays table."""

    conn = get_connection()

    try:
        rows = conn.execute("PRAGMA table_info(trays)").fetchall()
        return [row["name"] for row in rows]

    finally:
        conn.close()
