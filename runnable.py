
import ai_vision
import streamlit as st
import os
import json
import csv
import io
import hashlib
import socket
import re

from collections import defaultdict
from datetime import datetime, date
from PIL import Image, ImageOps
from pathlib import Path

import db
import qr_tools
import print_labels


# -----------------------------
# Local helper functions
# -----------------------------

def safe_filename(value):
    """Create a safe filename from a tray title."""
    return re.sub(r"[^A-Za-z0-9_-]", "_", str(value))


def tray_title_exists(tray_title):
    """Check whether a tray title already exists."""
    return db.get_tray_dict(tray_title) is not None


def get_json_export(tray_title):
    """Return a JSON export as text."""
    result = db.export_tray_json(tray_title)

    if result is None:
        return None

    if isinstance(result, Path):
        return result.read_text(encoding="utf-8")

    return result


def display_saved_field(value):
    """Display saved fields, including JSON-encoded lists."""

    if value is None or value == "" or value == []:
        return "—"

    if isinstance(value, list):
        return ", ".join(map(str, value)) or "—"

    if isinstance(value, str):
        try:
            decoded = json.loads(value)

            if isinstance(decoded, list):
                return ", ".join(map(str, decoded)) or "—"

            if isinstance(decoded, dict):
                return json.dumps(decoded, ensure_ascii=False)

        except (ValueError, TypeError):
            pass

    return value


def format_location(row_value, column_value, tray_value, fallback=""):
    """Build a readable location from the three structured location fields."""
    parts = []
    if str(row_value or "").strip():
        parts.append(f"Row: {str(row_value).strip()}")
    if str(column_value or "").strip():
        parts.append(f"Column: {str(column_value).strip()}")
    if str(tray_value or "").strip():
        parts.append(f"Tray: {str(tray_value).strip()}")
    return " | ".join(parts) if parts else (fallback or "")


def display_location(saved):
    """Show structured location fields, falling back to older location text."""
    return format_location(
        saved.get("row"),
        saved.get("column"),
        saved.get("tray"),
        saved.get("current_location", ""),
    ) or "—"


def flatten_assessment(assessment):
    """Convert nested assessment fields into database column names."""

    flattened = {}

    for section, fields in db.ASSESSMENT_FIELDS.items():

        section_values = assessment.get(section, {})

        if not isinstance(section_values, dict):
            section_values = {}

        for field in fields:
            flattened[f"{section}__{field}"] = section_values.get(field)

    return flattened


# -----------------------------
# CSV export helpers
# -----------------------------

def records_to_csv(record_ids):
    """Export one tray per row with inventory and assessment columns."""

    records = []

    for record_id in record_ids:
        saved_record = db.get_tray_dict(record_id)

        if saved_record:
            records.append(saved_record)

    if not records:
        return b""

    fieldnames = list(dict.fromkeys(
        db.INVENTORY_COLUMNS + db.ASSESSMENT_COLUMNS
    ))

    output = io.StringIO(newline="")

    writer = csv.DictWriter(
        output,
        fieldnames=fieldnames,
        extrasaction="ignore",
    )

    writer.writeheader()

    for record in records:

        row = {}

        for field in fieldnames:

            value = record.get(field)

            if isinstance(value, list):
                value = "; ".join(str(item) for item in value)

            elif isinstance(value, dict):
                value = json.dumps(value, ensure_ascii=False)

            elif isinstance(value, str) and field in db.ASSESSMENT_COLUMNS:
                try:
                    parsed = json.loads(value)

                    if isinstance(parsed, list):
                        value = "; ".join(str(item) for item in parsed)

                except (TypeError, ValueError):
                    pass

            row[field] = "" if value is None else value

        writer.writerow(row)

    return output.getvalue().encode("utf-8-sig")


# -----------------------------
# Initialization
# -----------------------------

st.set_page_config(
    page_title="Herbarium Twin: Main Herbarium Version 1.0",
    layout="wide",
)

db.db_init()


# -----------------------------
# Display saved record
# -----------------------------

def show_record(tray_title):

    saved = db.get_tray_dict(tray_title)

    if not saved:
        st.error("Tray record not found.")
        return

    st.title(f"Herbarium Tray: Main Herbarium {tray_title}")

    st.subheader("Current Location")
    st.write("Location:", display_location(saved))

    st.subheader("Saved assessment fields")

    for section, fields in db.ASSESSMENT_FIELDS.items():

        section_title = (
            "General Tray Information"
            if section == "general_tray"
            else section.replace("_", " ").title()
        )

        st.markdown(f"**{section_title}**")

        for field in fields:

            value = saved.get(f"{section}__{field}")

            st.write(
                f"{field.replace('_', ' ').title()}:",
                display_saved_field(value),
            )

    st.write(
        "Short AI Summary:",
        saved.get("short_ai_summary") or ""
    )

    st.write(
        "AI Confidence Notes:",
        saved.get("ai_confidence_notes") or ""
    )

    st.write(
        "Human Notes:",
        saved.get("human_notes") or ""
    )

    # Display associated images.
    image_paths = saved.get("image_paths") or ""

    for item in image_paths.split(","):

        if not item.strip():
            continue

        image_file = (
            Path(__file__).resolve().parent
            / "captured_images"
            / Path(item.strip().replace("\\", "/")).name
        )

        if image_file.is_file():

            with Image.open(image_file) as im:
                st.image(
                    ImageOps.exif_transpose(im),
                    width="stretch",
                )

    # JSON download.
    json_data = get_json_export(tray_title)

    if json_data:

        st.download_button(
            "Download JSON",
            data=json_data,
            file_name=f"{safe_filename(tray_title)}.json",
            mime="application/json",
        )


# -----------------------------
# QR scan handling
# -----------------------------

scanned_tray_title = (
    st.query_params.get("tray_title")
    or st.query_params.get("tray")
)

if scanned_tray_title:

    show_record(scanned_tray_title)
    st.stop()


# -----------------------------
# Main application
# -----------------------------

st.title("Herbarium Twin: Main Herbarium Version 1.0")

st.write("AI-assisted herbarium inventory system for finalized trays")


# -----------------------------
# Network URL detection
# -----------------------------

def detect_network_url():
    """Best-effort local-network address on Windows, macOS, and Linux."""

    try:

        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:

            sock.connect(("8.8.8.8", 80))

            ip = sock.getsockname()[0]

        if ip and not ip.startswith("127."):
            return f"http://{ip}:8501"

    except OSError:
        pass

    return ""


st.subheader("Access Herbarium Twin: Main Herbarium on mobile phone")

app_url = st.text_input(
    "Local Network URL",
    value=os.getenv("HERBARIUM_APP_URL", "") or detect_network_url(),
    placeholder="http://192.168.1.42:8501",
    help="Use the Network URL shown in the Streamlit terminal on your computer.",
)

app_url = app_url.strip()

if not app_url.startswith(("http://", "https://")):

    st.caption(
        "Enter your computer's Streamlit Network URL to access the app on your phone."
    )

st.caption(
    "Your phone must be able to reach the computer running Streamlit "
    "on the same network or hotspot."
)


# -----------------------------
# Tabs
# -----------------------------

tab1, tab2 = st.tabs(
    [
        ":package: New Inventory",
        ":mag_right: Existing Collection",
    ]
)


# ==================================================
# TAB 1: NEW INVENTORY
# ==================================================

with tab1:

    st.header("Create Herbarium Tray Record")

    # -----------------------------
    # Basic information
    # -----------------------------

    entry_version = st.session_state.get(
        "new_entry_version", 0
    )

    if "next_tray_title_value" not in st.session_state:
        st.session_state["next_tray_title_value"] = "Main Herbarium"

    tray_title = st.text_input(
        "Tray Title",
        value=st.session_state["next_tray_title_value"],
        key=f"tray_title_{entry_version}",
    ).strip()

    inventory_date_value = st.date_input(
        "Inventory Date",
        value=date.today(),
        key=f"inventory_date_input_{entry_version}",
    )

    inventoried_by = st.text_input(
        "Inventoried By",
        key="inventoried_by",
    )

    # Location fields intentionally use stable session keys. Their values
    # carry over to the next tray entry and remain individually editable.
    st.subheader("Current Location")
    location_col1, location_col2, location_col3 = st.columns(3)

    with location_col1:
        row_value = st.text_input(
            "Row",
            placeholder="Enter row number",
            key="location_row",
        )

    with location_col2:
        column_value = st.text_input(
            "Column",
            placeholder="Enter column number",
            key="location_column",
        )

    with location_col3:
        tray_value = st.text_input(
            "Tray",
            placeholder="Enter tray number",
            key="location_tray",
        )

    location = format_location(row_value, column_value, tray_value)

  

    # -----------------------------
    # Image upload
    # -----------------------------

    st.subheader("Upload Images")

    uploaded_files = st.file_uploader(
        "Upload herbarium tray photos",
        type=["jpg", "jpeg", "png"],
        accept_multiple_files=True,
        key=f"uploaded_files_{entry_version}",
    )

    image_paths = []

    if uploaded_files:

        image_dir = (
            Path(__file__).resolve().parent
            / "captured_images"
        )

        image_dir.mkdir(
            parents=True,
            exist_ok=True,
        )

        for i, file in enumerate(uploaded_files):

            with Image.open(file) as source:

                img = ImageOps.exif_transpose(
                    source
                ).convert("RGB")

                export_stem = safe_filename(
                    tray_title or "untitled"
                )

                temp_path = (
                    image_dir
                    / f"{export_stem}_{i + 1}.jpg"
                )

                img.save(temp_path)

            image_paths.append(str(temp_path))

            st.image(
                img,
                caption=file.name,
                width=250,
            )

    # -----------------------------
    # AI upload tracking
    # -----------------------------

    upload_signature = (
        tray_title,
        tuple(
            (
                f.name,
                hashlib.sha256(f.getvalue()).hexdigest()
            )
            for f in uploaded_files or []
        ),
    )

    if st.session_state.get("ai_upload_signature") != upload_signature:

        st.session_state.ai_upload_signature = upload_signature
        st.session_state.ai_results = {}

        st.session_state.ai_edit_version = (
            st.session_state.get("ai_edit_version", 0) + 1
        )

    # -----------------------------
    # AI analysis
    # -----------------------------

    if image_paths and st.button(
        "Analyze images with AI",
        type="primary",
    ):

        with st.spinner("AI analyzing herbarium images..."):

            try:

                result = ai_vision.analyze_tray_images(
                    image_paths
                )

                st.session_state.ai_results = result

                st.session_state.ai_edit_version = (
                    st.session_state.get("ai_edit_version", 0) + 1
                )

            except Exception as error:

                st.error(f"AI failed: {error}")

    # -----------------------------
    # Editable AI assessment
    # -----------------------------

    st.subheader("AI-generated assessment (editable)")

    st.caption(
        "Review and correct the AI's responses before saving. "
        "List fields accept one entry per line."
    )

    assessment_schema = db.ASSESSMENT_FIELDS

    list_fields = {
        "packaging_condition": {
            "packaging",
            "actions_needed",
        },
        "labels_documentation": {
            "data_located_on",
            "other_documentation",
        },
        "geographic_information": {
            "regions",
            "countries",
            "subregions",
            "localities",
        },
        "identification_curation": {
            "genera_list",
            "determination_details",
        },
    }

    ai = st.session_state.get("ai_results", {})

    version = st.session_state.get("ai_edit_version", 0)

    edited_assessment = {}

    for section, fields in assessment_schema.items():

        section_title = (
            "General Tray Information"
            if section == "general_tray"
            else section.replace("_", " ").title()
        )

        with st.expander(section_title, expanded=True):

            section_values = ai.get(section, {})

            if not isinstance(section_values, dict):
                section_values = {}

            edited_assessment[section] = {}

            for field in fields:

                is_list = (
                    field in list_fields.get(section, set())
                )

                initial = section_values.get(
                    field,
                    [] if is_list else "",
                )

                if is_list:

                    if not isinstance(initial, list):
                        initial = [str(initial)] if initial else []

                    initial_text = "\n".join(
                        str(value) for value in initial
                    )

                else:

                    initial_text = (
                        str(initial)
                        if initial is not None
                        else ""
                    )

                field_label = field.replace(
                    "_", " "
                ).title()

                if section == "packaging_condition" and field == "packaging":

                    field_help = (
                        "Enter packaging types, one per line. "
                        "Options include Archival packets, Folders/sheets, "
                        "Incomplete, Herbarium Sheet, and Unpackaged."
                    )

                elif section == "packaging_condition" and field == "actions_needed":

                    field_help = (
                        "Enter curation actions, one per line. "
                        "For example: Gluing needed."
                    )

                elif section == "geographic_information" and field == "regions":

                    field_help = (
                        "Enter filing regions, one per line. "
                        "These represent museum filing categories, "
                        "not necessarily specimen collection locations."
                    )

                elif section == "identification_curation" and field == "genera_list":

                    field_help = (
                        "Enter all legible genus names, one per line."
                    )

                else:
                    field_help = None

                edited_text = st.text_area(
                    field_label,
                    value=initial_text,
                    key=f"assessment_{version}_{section}_{field}",
                    height=75,
                    help=field_help,
                )

                if is_list:

                    edited_assessment[section][field] = [
                        line.strip()
                        for line in edited_text.splitlines()
                        if line.strip()
                    ]

                else:

                    edited_assessment[section][field] = (
                        edited_text.strip()
                    )

    # -----------------------------
    # AI summary and notes
    # -----------------------------

    short_ai_summary = st.text_area(
        "Short AI Summary",
        value=str(ai.get("short_ai_summary", "")),
        key=f"assessment_{version}_short_summary",
        height=100,
    )

    confidence = st.text_area(
        "AI Confidence Notes",
        value=str(ai.get("ai_confidence_notes", "")),
        key=f"assessment_{version}_confidence",
    )

    human_notes = st.text_area(
        "Human Notes",
        key=f"human_notes_{entry_version}_{tray_title}",
    )

    # -----------------------------
    # Save record
    # -----------------------------

    if st.button(":floppy_disk: Save Herbarium Tray"):

        if not tray_title:

            st.error("Tray Title is required.")

        elif not any(value.strip() for value in (row_value, column_value, tray_value)):

            st.error("Enter at least one Current Location field: Row, Column, or Tray.")

        elif tray_title_exists(tray_title):

            st.error("Tray Title already exists.")

        else:

            record = {
                "tray_title": tray_title,
                "inventory_date": inventory_date_value.isoformat(),
                "current_location": location,
                "row": row_value.strip(),
                "column": column_value.strip(),
                "tray": tray_value.strip(),
                "inventoried_by": inventoried_by,
                "image_paths": ",".join(image_paths),
                "human_notes": human_notes,
                "short_ai_summary": short_ai_summary,
                "ai_confidence_notes": confidence,
            }

            # Add assessment fields in the format expected by db.py.
            record.update(flatten_assessment(edited_assessment))

            try:

                db.save_tray(record)

                if not tray_title_exists(tray_title):
                    raise RuntimeError(
                        "The saved tray could not be found in the database."
                    )

            except Exception as error:

                st.error(
                    f"Database save failed: {error}"
                )

                st.stop()

            st.success(
                f"Saved {tray_title} to the database. "
                "Your assessment is preserved above."
            )

            # -----------------------------
            # JSON download
            # -----------------------------

            try:

                json_data = get_json_export(tray_title)

            except Exception as error:

                json_data = None

                st.warning(
                    f"Tray saved, but JSON export failed: {error}"
                )

            # -----------------------------
            # QR generation
            # -----------------------------

            qr_url = (
                app_url
                if app_url.startswith(("http://", "https://"))
                else "http://localhost:8501"
            )

            try:

                qr_path = Path(
                    qr_tools.generate_tray_qr(
                        tray_title,
                        location,
                        base_url=qr_url,
                        short_ai_summary=short_ai_summary,
                    )
                )

                st.image(
                    str(qr_path),
                    caption=f"Saved QR label — {tray_title}",
                    width=150,
                )

                st.download_button(
                    "Download Tray QR Code (.jpg)",
                    data=qr_path.read_bytes(),
                    file_name=qr_path.name,
                    mime="image/jpeg",
                    key=f"new_qr_{tray_title}",
                )

                if qr_url == "http://localhost:8501":

                    st.warning(
                        "QR created, but its link uses localhost and "
                        "will not open on another device. Enter this "
                        "computer's Network URL before saving future trays."
                    )

            except Exception as error:

                st.error(
                    f"Tray saved, but QR label generation failed: {error}"
                )

            # -----------------------------
            # JSON download button
            # -----------------------------

            if json_data is not None:

                st.download_button(
                    "Download Tray JSON",
                    data=json_data,
                    file_name=f"{safe_filename(tray_title)}.json",
                    mime="application/json",
                    key=f"new_json_{tray_title}",
                )


# ==================================================
# TAB 2: EXISTING COLLECTION
# ==================================================

with tab2:

    st.header("Inventory Database")

    trays = db.get_all_trays()

    tray_titles = [
        tray["tray_title"]
        for tray in trays
    ]

    # -----------------------------
    # Existing QR labels
    # -----------------------------

    label_dir = (
        Path(__file__).resolve().parent
        / "qr_codes"
    )

    available_labels = {}

    for tray in trays:

        title = str(tray["tray_title"])

        safe_title = safe_filename(title)

        label_file = (
            label_dir
            / f"{safe_title}_QR_15x8p8cm.jpg"
        )

        if label_file.is_file():
            available_labels[title] = label_file

    if available_labels:

        st.subheader("Print QR Labels — 3 per page")

        st.caption(
            "Choose saved labels to print on US Letter paper. "
            "Three 15 × 8.8 cm labels fit per sheet. "
            "Print at Actual Size / 100%."
        )

        selected_labels = st.multiselect(
            "Select trays for printing",
            options=list(available_labels),
            key="print_label_selection",
        )

        if selected_labels:

            try:

                print_pdf = print_labels.make_print_pdf(
                    [
                        available_labels[title]
                        for title in selected_labels
                    ]
                )

                st.download_button(
                    "🖨️ Print QR Labels (PDF)",
                    data=print_pdf,
                    file_name="herbarium_tray_qr_labels_3_per_page.pdf",
                    mime="application/pdf",
                    key="print_three_labels_pdf",
                )

                st.caption(
                    f"{len(selected_labels)} label(s) · "
                    f"{(len(selected_labels) + 2) // 3} sheet(s). "
                    "Open the downloaded PDF and choose Print."
                )

            except (OSError, ValueError) as error:

                st.error(
                    f"Unable to prepare printable labels: {error}"
                )

    elif trays:

        st.caption(
            "No saved 15 × 8.8 cm QR labels are available for printing yet."
        )

    # -----------------------------
    # Entire collection CSV
    # -----------------------------

    if trays:

        st.download_button(
            label="Download Entire Collection (.csv)",
            data=records_to_csv(tray_titles),
            file_name="herbarium_twin_main_collection.csv",
            mime="text/csv",
            key="download_collection_csv",
        )

        st.caption(
            "One row per tray, with individual saved assessment fields as columns."
        )

    # -----------------------------
    # No records
    # -----------------------------

    if not trays:

        st.info("No trays inventoried yet.")

    else:

        # -----------------------------
        # Inventory date helper
        # -----------------------------

        def inventory_date(saved_record):

            if not saved_record:
                return None

            value = saved_record.get("inventory_date")

            if not value:
                return None

            if isinstance(value, datetime):
                return value.date()

            if isinstance(value, date):
                return value

            value = str(value).strip()

            try:

                return datetime.fromisoformat(
                    value.replace("Z", "+00:00")
                ).date()

            except ValueError:
                pass

            for fmt in (
                "%m/%d/%Y",
                "%Y/%m/%d",
                "%B %d, %Y",
                "%b %d, %Y",
            ):

                try:

                    return datetime.strptime(
                        value, fmt
                    ).date()

                except ValueError:
                    continue

            return None

        # -----------------------------
        # Group records by inventory date
        # -----------------------------

        dated_trays = defaultdict(list)

        for tray in trays:

            group_date = inventory_date(tray)

            dated_trays[group_date].append(tray)

        for group_date in sorted(
            dated_trays,
            key=lambda d: (
                d is not None,
                d or date.min,
            ),
            reverse=True,
        ):

            heading = (
                group_date.strftime("%B %d, %Y").replace(" 0", " ")
                if group_date
                else "Date not recorded"
            )

            st.subheader(f":calendar: {heading}")

            date_file_label = (
                group_date.isoformat()
                if group_date
                else "date_not_recorded"
            )

            # -----------------------------
            # Date-specific CSV export
            # -----------------------------

            date_tray_titles = [
                tray["tray_title"]
                for tray in dated_trays[group_date]
            ]

            st.download_button(
                label=f"Download {heading} Inventory (.csv)",
                data=records_to_csv(date_tray_titles),
                file_name=f"herbarium_inventory_{date_file_label}.csv",
                mime="text/csv",
                key=f"download_date_csv_{date_file_label}",
            )

            # -----------------------------
            # Individual tray records
            # -----------------------------

            for tray in dated_trays[group_date]:

                tray_title = tray["tray_title"]

                with st.expander(
                    f":package: {tray_title}"
                ):

                    saved = db.get_tray_dict(tray_title)

                    if not saved:
                        st.warning("Tray record not found.")
                        continue

                    st.subheader("Current Location")
                    st.write("Location:", display_location(saved))

                    # -----------------------------
                    # Assessment fields
                    # -----------------------------

                    st.subheader("Saved assessment fields")

                    for section, fields in db.ASSESSMENT_FIELDS.items():

                        section_title = (
                            "General Tray Information"
                            if section == "general_tray"
                            else section.replace("_", " ").title()
                        )

                        st.markdown(f"**{section_title}**")

                        for field in fields:

                            raw = saved.get(
                                f"{section}__{field}"
                            )

                            st.write(
                                f"{field.replace('_', ' ').title()}:",
                                display_saved_field(raw),
                            )

                    st.write(
                        "Short AI Summary:",
                        saved.get("short_ai_summary") or "",
                    )

                    st.write(
                        "AI Confidence Notes:",
                        saved.get("ai_confidence_notes") or "",
                    )

                    st.write(
                        "Human Notes:",
                        saved.get("human_notes") or "",
                    )

                    # -----------------------------
                    # JSON export
                    # -----------------------------

                    json_data = get_json_export(tray_title)

                    if json_data:

                        st.download_button(
                            "Download JSON",
                            data=json_data,
                            file_name=f"{safe_filename(tray_title)}.json",
                            mime="application/json",
                            key=f"download_json_{tray_title}",
                        )

                    # -----------------------------
                    # Individual tray CSV
                    # -----------------------------

                    st.download_button(
                        label="Download Tray CSV",
                        data=records_to_csv([tray_title]),
                        file_name=f"{safe_filename(tray_title)}_inventory.csv",
                        mime="text/csv",
                        key=f"download_csv_{tray_title}",
                    )

                    # -----------------------------
                    # Existing QR code
                    # -----------------------------

                    st.subheader("Tray QR Code")

                    qr_folder = (
                        Path(__file__).resolve().parent
                        / "qr_codes"
                    )

                    qr_filename = (
                        f"{safe_filename(tray_title)}"
                        "_QR_15x8p8cm.jpg"
                    )

                    qr_path = qr_folder / qr_filename

                    if qr_path.is_file():

                        st.image(
                            str(qr_path),
                            caption=f"QR Code — {tray_title}",
                            width=150,
                        )

                        st.download_button(
                            label="Download QR Code (.jpg)",
                            data=qr_path.read_bytes(),
                            file_name=qr_filename,
                            mime="image/jpeg",
                            key=f"download_qr_{tray_title}",
                        )

                    else:

                        st.info(
                            f"No saved QR code found for {tray_title} in qr_codes."
                        )

                    # -----------------------------
                    # Associated images
                    # -----------------------------

                    if saved.get("image_paths"):

                        image_paths = saved["image_paths"].split(",")

                        columns = st.columns(3)

                        for i, image_path in enumerate(image_paths):

                            image_path = (
                                image_path.strip().replace("\\", "/")
                            )

                            image_filename = Path(
                                image_path
                            ).name

                            full_path = (
                                Path(__file__).resolve().parent
                                / "captured_images"
                                / image_filename
                            )

                            if full_path.exists():

                                with Image.open(full_path) as img:

                                    img = ImageOps.exif_transpose(img)

                                    with columns[i % 3]:

                                        st.image(
                                            img,
                                            width="stretch",
                                        )

                                        st.download_button(
                                            "Download Image (.jpg)",
                                            data=full_path.read_bytes(),
                                            file_name=full_path.name,
                                            mime="image/jpeg",
                                            key=f"download_image_{tray_title}_{i}",
                                        )

                            else:

                                st.warning(
                                    f"Image not found: {image_filename}"
                                )


# -----------------------------
# Refresh page
# -----------------------------

st.divider()

if st.button(
    "🔄 Refresh for next tray entry",
    width="stretch",
):

    st.session_state["new_entry_version"] = (
        st.session_state.get("new_entry_version", 0) + 1
    )

    st.session_state["next_tray_title_value"] = "Main Herbarium"

    st.session_state["ai_results"] = {}

    st.session_state["ai_upload_signature"] = None

    st.session_state["ai_edit_version"] = (
        st.session_state.get("ai_edit_version", 0) + 1
    )

    # Intentionally do not clear the location fields or inventoried_by.
    # They carry over to the next tray and remain editable.

    st.rerun()
