
import json
import os
import mimetypes
import traceback

from google import genai
from google.genai import types


# --------------------------------------------------
# Gemini API configuration
# --------------------------------------------------

def get_gemini_client():
    """Create Gemini client with a validated API key."""

    api_key = os.getenv("GEMINI_API_KEY")

    if not api_key:
        raise ValueError(
            "GEMINI_API_KEY is missing. "
            "Check your environment variables."
        )

    # Remove accidental whitespace.
    api_key = api_key.strip()

    # Remove accidental surrounding quotation marks.
    api_key = api_key.strip("\"'\u201c\u201d")

    # API keys should contain ASCII characters only.
    try:
        api_key.encode("ascii")
    except UnicodeEncodeError:
        raise ValueError(
            "GEMINI_API_KEY contains non-ASCII characters. "
            "Copy the key again from Google AI Studio."
        )

    return genai.Client(api_key=api_key)


# --------------------------------------------------
# Image loading
# --------------------------------------------------

def load_image_bytes(image_path):
    """Read raw image bytes from disk."""

    with open(image_path, "rb") as image_file:
        return image_file.read()


# --------------------------------------------------
# AI image analysis
# --------------------------------------------------

def analyze_tray_images(image_paths):
    """
    Analyze herbarium tray images using Gemini.

    Returns:
        Dictionary of AI-generated metadata.
    """

    if not image_paths:
        raise ValueError(
            "No images were provided for analysis."
        )

    image_parts = []

    for path in image_paths:

        image_bytes = load_image_bytes(path)

        mime_type, _ = mimetypes.guess_type(path)

        if mime_type not in [
            "image/jpeg",
            "image/png",
            "image/webp",
            "image/heic",
            "image/heif",
        ]:
            raise ValueError(
                f"Unsupported image type: {path}"
            )

        image_parts.append(
            types.Part.from_bytes(
                data=image_bytes,
                mime_type=mime_type,
            )
        )

    # --------------------------------------------------
    # Herbarium assessment prompt
    # --------------------------------------------------

    prompt = """
You are assisting researchers at a natural history museum with the rapid assessment of a herbarium backlog.
Analyze the provided photographs of a herbarium backlog unit and return ONLY valid JSON matching this exact structure:

{
  "general_tray": {
    "unit_type": "Single specimen/packet",
    "count_type": "Packets",
    "estimated_count": "1-9",
    "exact_count": ""
  },
  "packaging_condition": {
    "packaging": ["Archival packets"],
    "actions_needed": ["Gluing needed"]
  },
  "labels_documentation": {
    "label_present": "Yes",
    "sample_barcode_present": "No",
    "data_located_on": ["Printed label"],
    "collector": "Present",
    "collector_number": "Present",
    "collection_date": "Complete",
    "other_documentation": []
  },
  "geographic_information": {
    "geographic_data": "Detailed",
    "coverage": "Multiple localities",
    "regions": ["North America", "Europe"],
    "countries": ["United States", "France"],
    "subregions": ["Illinois", "Normandy"],
    "localities": []
  },
  "identification_curation": {
    "identification": "Species",
    "genera_list": [],
    "determination_details": [],
    "identifiers": "Neither",
    "type_material_present": "Maybe"
  },
  "short_ai_summary": "Genera: [genus names]. [Additional concise information about species and family identifications, collector names, collection geography, and estimated specimen quantity.]",
  "ai_confidence_notes": "All sections successfully parsed."
}

GENERAL:
- Fill in the JSON fields based on visible evidence in the photographs.
- Do not invent, infer, or guess information that is not supported by visible evidence.
- If information is not visible or legible, use safe defaults such as "Uncertain", "Absent", or empty lists [], as appropriate.
- Return ONLY raw JSON with no markdown block formatting.

TRAYS:
- Estimate the number of specimens or packets based on visible evidence.
- Distinguish packets from individual specimens whenever possible.
- Use a visually supported approximate count or range. Do not imply that obscured material was counted exactly.
- Use exact_count only when the quantity can be confidently determined.

PACKAGING AND ACTIONS:
- Under packaging, select all applicable visible packaging types from:
  "Archival packets", "Folders/sheets", "Incomplete", "Herbarium Sheet", "Unpackaged".
- Use an array of applicable packaging labels.
- Select "Incomplete" when packaging appears incomplete, damaged, or missing necessary components.
- Do not infer packaging that is not visible.
- Under actions_needed, list clearly visible or necessary curation actions, including "Gluing needed" when applicable.
- Use an array of action labels. If no action is evident, return [].
- Do not include a general condition rating.

LABELS AND DOCUMENTATION:
- For "sample_barcode_present", return "yes" or "no" or leave blank
- Assess whether a label is present and whether collector information, collector number, and collection date are visible and legible.
- Use data_located_on to identify where information appears, such as "Printed label", "Handwritten label", or other visible documentation.
- Do not transcribe uncertain names or dates as fact.

GEOGRAPHIC INFORMATION:
- Distinguish between filing regions and collection geography. These are separate concepts and must not be confused.

FILING REGIONS:
- The regions field identifies the geographic filing categories used to organize the physical herbarium collection.
- Identify all applicable filing regions from visible tray labels, filing colors, and other supporting evidence.
- A single tray may contain specimens filed under multiple geographic regions.
- The regions field must be an array containing all applicable region names from the following list:
  - "North America" (Beige)
  - "Mexico and Central America" (Red)
  - "South America" (Orange)
  - "West Indies" (Light Green)
  - "Australia and Pacific Ocean Islands" (Yellow)
  - "Europe" (Dark Green)
  - "Asia" (Purple)
  - "Subantarctic-Antarctica" (Light Gray)
  - "Africa" (Blue)
- Return only region names, never filing colors.
- Filing colors may be used as supporting visual evidence when identifying a filing region. Do not rely on color alone when the evidence is unclear or contradictory.
- Do not assume that all specimens in a tray were collected in the filing region.
- If no filing region can be confidently identified, return [].

COLLECTION GEOGRAPHY:
- Collection geography refers to the actual geographic locations where specimens were collected in the field.
- Determine collection geography from specimen labels and associated documentation, not from the tray's filing color or filing region.
- The countries field should list all identifiable countries where specimens were collected.
- The subregions field should list identifiable geographic subdivisions, such as states, provinces, territories, or other relevant subregional designations.
- The localities field should list identifiable collection localities, such as cities, counties, parks, mountains, bodies of water, or named collection sites.
- Include multiple countries, subregions, and localities when supported by the visible evidence.
- Do not assume that specimens in the same tray originated from the same country or locality.
- Preserve geographic names as written on labels whenever legible.
- Do not infer a country, subregion, or locality from a filing color.
- If geographic information is not visible or legible, return empty lists [] for the applicable fields.
- Use geographic_data to describe the amount of collection-location information available, such as "Detailed", "Partial", "Minimal", or "Uncertain".
- Use coverage to describe the geographic extent represented, such as "Single locality", "Multiple localities", or "Uncertain".

IDENTIFICATION AND CURATION:
- The genera_list field must include all legible genus names listed on the tray.
- Transcribe genus names as written, preserving scientific spelling and capitalization.
- Include multiple genera when visible. Do not limit the list to the primary or most prominent genus.
- Do not infer genera from illegible text, species epithets, or contextual clues.
- Use identification to describe the level of taxonomic identification visible, such as "Family", "Genus", "Species", or "Uncertain".
- Include visible species names, family names, and other taxonomic determination details in determination_details.
- Do not infer a family from a genus or guess illegible scientific names.
- For identifiers, indicate whether determinations were made by the collector, another identifier, both, or neither, based on visible evidence.
- For type_material_present, return exactly "Yes", "No", or "Maybe".
- Use "Yes" only with clear evidence of type status, "No" only when clearly ruled out, and otherwise "Maybe".

SHORT AI SUMMARY:
- Write 1-3 concise, factual sentences suitable for printing on a 15 cm × 8.8 cm QR label.
- List the genera_list first, using the format "Genera: Genus1, Genus2, Genus3."
- After the genera list, prioritize the following information:
  1. Species identifications and family names, when legible.
  2. Collector name(s), transcribed from legible labels.
  3. Collection geography, including country, subregion, locality, or coordinates when available.
  4. Estimated quantity of specimens or packets.
- Preserve scientific spelling as shown on labels.
- Include all four categories when evidence is available. If a category is not visible or legible, omit it rather than inventing information.
- Distinguish packets from individual specimens whenever possible.
- Do not describe a filing region as a specimen's collection location.
- Keep the summary compact and avoid repetitive packaging descriptions unless relevant.

CONFIDENCE NOTES:
- Briefly identify any fields that were difficult to read, uncertain, obscured, or not visible.
- Do not state that all sections were successfully parsed if important information was illegible or unavailable.
"""

    # --------------------------------------------------
    # Gemini request
    # --------------------------------------------------

    try:

        client = get_gemini_client()

        response = client.models.generate_content(
            model="gemini-3.5-flash-lite",
            contents=[prompt, *image_parts],
            config=types.GenerateContentConfig(
                response_mime_type="application/json"
            ),
        )

        if not response.text:
            raise ValueError(
                "Gemini returned an empty response."
            )

        result_text = response.text.strip()

    except Exception as error:

        print(
            "Gemini analysis failed:",
            repr(error)
        )

        traceback.print_exc()

        raise RuntimeError(
            f"Gemini analysis failed: {error}"
        ) from error

    # --------------------------------------------------
    # Parse JSON response
    # --------------------------------------------------

    try:

        result = json.loads(result_text)

        if not isinstance(result, dict):
            raise ValueError(
                "Gemini returned JSON that is not an object."
            )

    except (json.JSONDecodeError, ValueError) as error:
        raise ValueError(
            "AI response was not valid JSON. Please retry analysis."
        ) from error

    # --------------------------------------------------
    # Validate JSON structure
    # --------------------------------------------------

    expected = {
        "general_tray",
        "packaging_condition",
        "labels_documentation",
        "geographic_information",
        "identification_curation",
        "short_ai_summary",
        "ai_confidence_notes",
    }

    missing = expected - result.keys()

    section_fields = {
        "general_tray": [
            "unit_type", "count_type", "estimated_count", "exact_count"
        ],
        "packaging_condition": [
            "packaging", "actions_needed"
        ],
        "labels_documentation": [
            "label_present", "sample_barcode_present", "data_located_on",
            "collector", "collector_number", "collection_date",
            "other_documentation"
        ],
        "geographic_information": [
            "geographic_data", "coverage", "regions", "countries",
            "subregions", "localities"
        ],
        "identification_curation": [
            "identification", "genera_list", "determination_details",
            "identifiers", "type_material_present"
        ],
    }

    problems = []

    for section, fields in section_fields.items():

        section_data = result.get(section)

        if not isinstance(section_data, dict):
            problems.append(
                f"{section} is missing or is not an object"
            )
            continue

        for field in fields:
            if field not in section_data:
                problems.append(
                    f"{section}.{field} is missing"
                )

    if missing:
        problems.append(
            f"Missing top-level fields: {sorted(missing)}"
        )

    if not isinstance(result.get("short_ai_summary"), str):
        problems.append(
            "short_ai_summary must be text"
        )

    if not isinstance(result.get("ai_confidence_notes"), str):
        problems.append(
            "ai_confidence_notes must be text"
        )

    if problems:
        raise ValueError(
            "AI response does not match the requested assessment structure: "
            + "; ".join(problems)
        )

    return result
