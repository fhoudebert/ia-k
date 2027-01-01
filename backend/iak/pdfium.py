"""PDF and images read with pypdfium2 and Pillow, for the skill package: the
same units as extract.py makes with PyMuPDF, without word boxes (they only
serve the highlighting in the application).
"""
from __future__ import annotations

import io
from pathlib import Path

from . import ocr as tess
from .extract import MIN_NATIVE_CHARS, OCR_DPI, Extraction, ExtractError, Options, Unit


def _ocr(image, opts: Options) -> Unit:
    png = io.BytesIO()
    image.save(png, "PNG")
    res = tess.ocr_image_bytes(png.getvalue(), opts.langs, opts.tesseract)
    return Unit(label="", locator={}, text=res.text, source="ocr", ocr_conf=res.conf)


def _native_text(page) -> str:
    textpage = page.get_textpage()
    text = textpage.get_text_range()
    textpage.close()
    # PDFium marks a word cut at a line end and drops the break: join it
    text = text.replace("\ufffe", "").replace("\x02", "")
    return text.replace("\r\n", "\n").replace("\r", "\n").strip()


def extract_pdf(path: Path, opts: Options) -> Extraction:
    try:
        import pypdfium2
    except ImportError as exc:
        raise ExtractError("pypdfium2 is not installed (pip install pypdfium2)") from exc
    try:
        doc = pypdfium2.PdfDocument(path)
    except pypdfium2.PdfiumError as exc:  # damaged or password-protected
        raise ExtractError(f"cannot open PDF: {exc}") from exc
    try:
        meta = {"pages": len(doc)}
        out = Extraction(meta=meta)
        for i in range(len(doc)):
            page = doc[i]
            text = _native_text(page)
            if len(text) >= MIN_NATIVE_CHARS or not opts.ocr:
                unit = Unit(label="", locator={}, text=text)
            else:
                try:
                    unit = _ocr(page.render(scale=OCR_DPI / 72).to_pil(), opts)
                except tess.OcrError as exc:
                    if not meta.get("warnings"):
                        meta["warnings"] = [f"OCR unavailable: {exc}"]
                    unit = Unit(label="", locator={}, text=text, source="ocr")
            unit.label = f"p. {doc.get_page_label(i) or i + 1}"
            unit.locator = {"page": i + 1}
            unit.width, unit.height = (round(v, 1) for v in page.get_size())
            out.units.append(unit)
            page.close()
        return out
    finally:
        doc.close()


def extract_image(path: Path, opts: Options) -> Extraction:
    try:
        from PIL import Image, ImageOps
    except ImportError as exc:
        raise ExtractError("Pillow is not installed (pip install pillow)") from exc
    if not opts.ocr:
        raise ExtractError("images need OCR, which is turned off")
    try:
        source = Image.open(path)
    except OSError as exc:
        raise ExtractError(f"cannot open image: {exc}") from exc
    with source:
        count = getattr(source, "n_frames", 1)  # multi-page TIFF
        out = Extraction(meta={"pages": count})
        for i in range(count):
            source.seek(i)
            # upright, and transparent screenshots on white
            frame = ImageOps.exif_transpose(source).convert("RGBA")
            image = Image.alpha_composite(Image.new("RGBA", frame.size, "white"),
                                          frame).convert("RGB")
            width, height = image.size
            if max(width, height) < 2000:  # small screen text reads better enlarged
                image = image.resize((width * 2, height * 2), Image.Resampling.LANCZOS)
            unit = _ocr(image, opts)
            unit.label = f"p. {i + 1}" if count > 1 else "image"
            unit.locator = {"page": i + 1}
            unit.width, unit.height = width, height
            out.units.append(unit)
    return out
