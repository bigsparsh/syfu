"""Local OCR for Gmail attachments and inline images. No mail content in process arguments."""
import base64
import io
import os
import shutil
import subprocess
import threading
from html.parser import HTMLParser

from fastapi import HTTPException
from PIL import Image, ImageOps

_render_lock = threading.Lock()
_ocr_slots = threading.BoundedSemaphore(2)
FORMATS = {"png", "jpg", "jpeg", "webp", "gif", "tif", "tiff", "bmp"}
_WINDOWS_OCR = r"""
$ErrorActionPreference="Stop"
Add-Type -AssemblyName System.Runtime.WindowsRuntime
[Windows.Media.Ocr.OcrEngine, Windows.Foundation, ContentType=WindowsRuntime] | Out-Null
[Windows.Graphics.Imaging.BitmapDecoder, Windows.Foundation, ContentType=WindowsRuntime] | Out-Null
[Windows.Storage.Streams.InMemoryRandomAccessStream, Windows.Foundation, ContentType=WindowsRuntime] | Out-Null
function Wait-WindowsOperation($op,$type) {
 $method=[System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object { $_.Name -eq "AsTask" -and $_.IsGenericMethod -and $_.GetParameters().Count -eq 1 -and $_.GetGenericArguments().Count -eq 1 } | Select-Object -First 1
 $method.MakeGenericMethod($type).Invoke($null,@($op)).GetAwaiter().GetResult()
}
$bytes=[Convert]::FromBase64String([Console]::In.ReadToEnd())
$stream=[Windows.Storage.Streams.InMemoryRandomAccessStream]::new()
$writer=[Windows.Storage.Streams.DataWriter,Windows.Foundation,ContentType=WindowsRuntime]::new($stream)
$writer.WriteBytes($bytes)
Wait-WindowsOperation $writer.StoreAsync() ([uint32]) | Out-Null
$stream.Seek(0)
$decoder=Wait-WindowsOperation ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder])
$bitmap=Wait-WindowsOperation ($decoder.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])
$ocr=[Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages()
$result=Wait-WindowsOperation ($ocr.RecognizeAsync($bitmap)) ([Windows.Media.Ocr.OcrResult])
[Console]::OutputEncoding=[Text.Encoding]::UTF8
[Console]::Write(($result.Lines | ForEach-Object { $_.Text }) -join "`n")
"""


def recognize(image):
    image = ImageOps.exif_transpose(image).convert("RGBA")
    background = Image.new("RGB", image.size, "white")
    background.paste(image, mask=image.getchannel("A"))
    gray = ImageOps.autocontrast(background.convert("L"))
    if gray.getextrema()[0] == gray.getextrema()[1]:
        return ""
    scale = min(2, 2400 / max(gray.size))
    if scale != 1:
        gray = gray.resize(tuple(max(1, round(d * scale)) for d in gray.size), Image.Resampling.LANCZOS)
    buf = io.BytesIO()
    gray.save(buf, format="PNG")
    data = buf.getvalue()
    if os.name == "nt":
        script = base64.b64encode(_WINDOWS_OCR.encode("utf-16le")).decode()
        command = [os.path.join(os.environ["SystemRoot"], "System32", "WindowsPowerShell",
                                "v1.0", "powershell.exe"), "-NoProfile", "-NonInteractive",
                   "-EncodedCommand", script]
        data = base64.b64encode(data)
    elif shutil.which("tesseract"):
        command = ["tesseract", "stdin", "stdout"]
    else:
        raise HTTPException(503, "Local OCR unavailable. Install Tesseract.")
    try:
        with _ocr_slots:
            result = subprocess.run(command, input=data, capture_output=True, timeout=20,
                                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), check=True)
        return result.stdout.decode("utf-8-sig", "replace").strip()[:18000]
    except (OSError, subprocess.SubprocessError):
        raise HTTPException(503, "Local OCR failed. Check installed recognition languages.") from None


def image_text(data):
    if len(data) > 8_000_000:
        raise HTTPException(413, "Image exceeds 8 MB.")
    with Image.open(io.BytesIO(data), formats=["JPEG", "PNG", "WEBP", "GIF", "TIFF", "BMP"]) as image:
        if image.width * image.height > 16_000_000:
            raise HTTPException(413, "Image exceeds 16 megapixels.")
        return recognize(image)


def pdf_page(data, password, index):
    import pypdfium2 as pdfium
    # PDFium requires serialized calls even across different documents.
    with _render_lock, pdfium.PdfDocument(data, password=password) as doc:
        page = doc[index]
        scale = min(3, 2200 / max(page.get_size()))
        bitmap = page.render(scale=scale)
        image = bitmap.to_pil().copy()
        bitmap.close()
        page.close()
    return recognize(image)


class EmbeddedImages(HTMLParser):
    def __init__(self):
        super().__init__()
        self.images = []
        self.remote = 0

    def handle_starttag(self, tag, attrs):
        if tag != "img":
            return
        src = dict(attrs).get("src") or ""
        if src.startswith(("https://", "http://", "//")):
            self.remote += 1
        elif src.startswith("data:image/") and len(self.images) < 12:
            head, _, encoded = src.partition(",")
            if head.endswith(";base64") and len(encoded) <= 10_700_000:
                self.images.append(dict(filename=f"embedded-{len(self.images)+1}.png",
                                        mimeType="image/png", body=dict(data=encoded)))
