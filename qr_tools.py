"""Print-ready 15 x 8.8 cm Herbarium Twin tray labels at 300 DPI."""

import os
import re
from pathlib import Path
from urllib.parse import urlencode

import qrcode
from PIL import Image, ImageDraw, ImageFont


QR_FOLDER = Path(__file__).resolve().parent / "qr_codes"

DPI = 300
WIDTH = round(15 / 2.54 * DPI)
HEIGHT = round(8.8 / 2.54 * DPI)


def create_qr_folder():
    """Create the QR code output folder if it does not exist."""
    QR_FOLDER.mkdir(parents=True, exist_ok=True)


def _font(size, bold=False):
    """Load a font that works across macOS, Windows, and Linux."""

    paths = ([
        "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
        "C:/Windows/Fonts/arialbd.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    ] if bold else [
        "/System/Library/Fonts/Supplemental/Arial.ttf",
        "C:/Windows/Fonts/arial.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    ])

    for path in paths:
        if Path(path).is_file():
            return ImageFont.truetype(path, size)

    return ImageFont.load_default()


def _fit_single_line(draw, text, width, size, bold=False):
    """Reduce font size until text fits on one line."""

    for pt in range(size, 13, -1):
        font = _font(pt, bold)

        if draw.textbbox((0, 0), text, font=font)[2] <= width:
            return font, text

    font = _font(14, bold)

    while text and draw.textbbox(
        (0, 0), text + "…", font=font
    )[2] > width:
        text = text[:-1]

    return font, text + ("…" if text else "")


def _wrap(draw, text, font, width):
    """Wrap summary text to fit within the available label width."""

    lines = []

    for paragraph in str(text).splitlines():
        if not paragraph.strip():
            lines.append("")
            continue

        current = ""

        for word in paragraph.split():
            candidate = f"{current} {word}".strip()

            if draw.textbbox(
                (0, 0), candidate, font=font
            )[2] <= width:
                current = candidate
            else:
                if current:
                    lines.append(current)
                    current = ""

                # Break unusually long words to prevent overflow.
                for character in word:
                    if current and draw.textbbox(
                        (0, 0), current + character, font=font
                    )[2] > width:
                        lines.append(current)
                        current = character
                    else:
                        current += character

        if current:
            lines.append(current)

    return lines


def generate_tray_qr(
    tray_title,
    location=None,
    base_url=None,
    barcode_identifier=None,
    short_ai_summary="",
):
    """
    Generate a 15 x 8.8 cm landscape tray label.

    The QR code is on the left. The full text body is on the right:
    tray title, current location subtitle, and AI summary.

    barcode_identifier is retained as an optional argument for
    compatibility with older calls, but it is not printed.
    Labels already on disk are not overwritten.

    The QR destination points to the live Streamlit tray record.
    """

    base_url = (
        base_url or os.getenv("HERBARIUM_APP_URL", "")
    ).strip().rstrip("/")

    if not base_url.startswith(("http://", "https://")):
        raise ValueError(
            "Set an app URL starting with http:// or https://"
        )

    title = str(tray_title or "").strip()
    subtitle = str(location or "").strip()

    safe_id = re.sub(
        r"[^A-Za-z0-9_-]", "_", title
    )

    create_qr_folder()

    output = (
        QR_FOLDER
        / f"{safe_id}_QR_15x8p8cm.jpg"
    )

    if output.exists():
        return str(output)

    # QR code opens the corresponding tray record in Streamlit.
    url = (
        f"{base_url}/?"
        f"{urlencode({'tray_title': title})}"
    )

    qr = qrcode.QRCode(
        error_correction=qrcode.constants.ERROR_CORRECT_M,
        box_size=12,
        border=4,
    )

    qr.add_data(url)
    qr.make(fit=True)

    code = qr.make_image(
        fill_color="black",
        back_color="white",
    ).convert("RGB")

    # Create the print-ready landscape label.
    label = Image.new(
        "RGB",
        (WIDTH, HEIGHT),
        "white",
    )
    draw = ImageDraw.Draw(label)

    margin = 55

    # Keep the QR code on the left and place all text on the right.
    qr_area_width = 735
    qr_max = 685
    right_x = 835
    right_width = WIDTH - right_x - margin

    # QR code: vertically and horizontally centered in the left area.
    code = code.resize(
        (qr_max, qr_max),
        Image.Resampling.NEAREST,
    )

    qr_top = (HEIGHT - qr_max) // 2

    label.paste(
        code,
        (
            margin + (qr_area_width - qr_max) // 2,
            qr_top,
        ),
    )

    # Main title: Tray Title. Align its visible top edge with the QR code.
    title_font, shown_title = _fit_single_line(
        draw,
        title,
        right_width,
        55,
        bold=True,
    )

    title_bbox = draw.textbbox(
        (0, 0),
        shown_title,
        font=title_font,
    )
    title_height = title_bbox[3] - title_bbox[1]

    title_y = qr_top - title_bbox[1]

    draw.text(
        (right_x, title_y),
        shown_title,
        font=title_font,
        fill="black",
    )

    # Subtitle: Current Location, followed by the AI summary.
    subtitle_y = title_y + title_bbox[3] + 25

    if subtitle:
        subtitle_font, shown_subtitle = _fit_single_line(
            draw,
            subtitle,
            right_width,
            32,
        )

        draw.text(
            (right_x, subtitle_y),
            shown_subtitle,
            font=subtitle_font,
            fill="black",
        )

        subtitle_bbox = draw.textbbox(
            (0, 0),
            shown_subtitle,
            font=subtitle_font,
        )
        subtitle_height = subtitle_bbox[3] - subtitle_bbox[1]
        summary_y = subtitle_y + subtitle_height + 45
    else:
        summary_y = subtitle_y + 35

    # AI summary, below the title and location on the right.
    summary = str(short_ai_summary or "").strip()

    bottom_margin = 60
    available_height = HEIGHT - summary_y - bottom_margin

    if summary and available_height > 0:
        chosen_font = None
        lines = []
        line_height = 0

        for size in range(38, 13, -1):
            candidate_font = _font(size)
            candidate_lines = _wrap(
                draw,
                summary,
                candidate_font,
                right_width,
            )
            candidate_line_height = int(size * 1.38)

            if (
                len(candidate_lines) * candidate_line_height
                <= available_height
            ):
                chosen_font = candidate_font
                lines = candidate_lines
                line_height = candidate_line_height
                break

        if chosen_font is None:
            chosen_font = _font(14)
            lines = _wrap(
                draw,
                summary,
                chosen_font,
                right_width,
            )
            line_height = 21

        max_lines = max(1, available_height // line_height)

        if len(lines) > max_lines:
            lines = lines[:max_lines]
            last = lines[-1]

            while last and draw.textbbox(
                (0, 0), last + "…", font=chosen_font
            )[2] > right_width:
                last = last[:-1]

            lines[-1] = last + "…"

        y = summary_y

        for line in lines:
            draw.text(
                (right_x, y),
                line,
                font=chosen_font,
                fill="black",
            )
            y += line_height

    elif not summary:
        draw.text(
            (right_x, summary_y),
            "—",
            font=_font(34),
            fill="#777777",
        )

    # Save label.
    label.save(
        output,
        "JPEG",
        quality=100,
        subsampling=0,
        dpi=(DPI, DPI),
    )

    return str(output)
