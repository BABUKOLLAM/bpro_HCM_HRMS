"""Code 128 barcodes: vector for PDF, PNG for Excel."""
from io import BytesIO

from reportlab.graphics.barcode import code128, createBarcodeDrawing
from reportlab.lib.units import mm

# 0.25 mm module = 10 mil: reliably read by phone cameras and desk
# scanners, and a 15-character reference still fits in ~60 mm.
BAR_WIDTH = 0.25 * mm


def code128_vector(value, bar_height=7 * mm, bar_width=BAR_WIDTH):
    return code128.Code128(value, barHeight=bar_height, barWidth=bar_width,
                           quiet=False, humanReadable=False)


def code128_png(value, bar_height=44, bar_width=1.6):
    """PNG bytes of a Code 128 barcode (for the Excel workbook)."""
    drawing = createBarcodeDrawing(
        "Code128", value=value, barHeight=bar_height, barWidth=bar_width,
        humanReadable=False, quiet=True)
    return drawing.asString("png")


def png_size(png_bytes):
    from PIL import Image
    with Image.open(BytesIO(png_bytes)) as img:
        return img.size
