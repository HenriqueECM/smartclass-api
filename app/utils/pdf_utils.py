import base64
import io
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from pdf2image import convert_from_path
from pypdf import PdfReader, PdfWriter


DEFAULT_PDF_DPI = 150
DEFAULT_MAX_PDF_PAGES_PER_PART = 100


def image_to_base64(img):
    buffer = io.BytesIO()
    img.save(buffer, format="PNG", optimize=True)
    return base64.b64encode(buffer.getvalue()).decode("utf-8")


def pdf_to_images_base64(
    pdf_path: str | Path,
    dpi: int = DEFAULT_PDF_DPI,
) -> list[str]:
    images = convert_from_path(
        pdf_path,
        dpi=dpi,
    )
    with ThreadPoolExecutor() as executor:
        return list(executor.map(image_to_base64, images))


def split_pdf_bytes_by_pages(
    pdf_path: str | Path,
    max_pages_per_part: int = DEFAULT_MAX_PDF_PAGES_PER_PART,
) -> list[tuple[str, bytes]]:
    source_path = Path(pdf_path)
    reader = PdfReader(str(source_path))
    total_pages = len(reader.pages)

    pdf_parts: list[tuple[str, bytes]] = []
    for start_page in range(0, total_pages, max_pages_per_part):
        writer = PdfWriter()
        end_page = min(start_page + max_pages_per_part, total_pages)
        for page_idx in range(start_page, end_page):
            writer.add_page(reader.pages[page_idx])

        buffer = io.BytesIO()
        writer.write(buffer)
        buffer.seek(0)

        part_number = (start_page // max_pages_per_part) + 1
        part_name = f"{source_path.stem}_part_{part_number}.pdf"
        pdf_parts.append((part_name, buffer.getvalue()))

    return pdf_parts
