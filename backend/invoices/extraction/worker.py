"""Run in a short-lived process. Only structured results go to stdout."""
import json
import logging
import subprocess
import sys
from io import BytesIO

from .parser import parse

MAX_BYTES = 5 * 1024 * 1024
MAX_PAGES = 8


def ocr(data, page):
    image = subprocess.run(
        ["pdftoppm", "-f", str(page), "-l", str(page), "-singlefile",
         "-scale-to", "2200", "-gray", "-"],
        input=data, capture_output=True, timeout=6, check=True).stdout
    result = subprocess.run(
        ["tesseract", "stdin", "stdout", "-l", "deu+eng", "--psm", "6"],
        input=image, capture_output=True, timeout=10, check=True)
    return result.stdout.decode("utf8")


def read_pages(reader, data):
    if reader.is_encrypted:
        return {"error": "encrypted_pdf"}
    if not reader.pages:
        return {"error": "empty_pdf"}
    if len(reader.pages) > MAX_PAGES:
        return {"error": "page_limit"}
    texts, methods = [], set()
    for number, page in enumerate(reader.pages, 1):
        text = page.extract_text() or ""
        if sum(char.isalnum() for char in text) < 24:
            scanned = ocr(data, number)
            methods.add("ocr")
            if scanned.strip():
                text = scanned
            elif text.strip():
                methods.add("pypdf")
        else:
            methods.add("pypdf")
        if len(text) > 32000 or "\x00" in text:
            return {"error": "unsupported_text"}
        texts.append(text)
    if not any(t.strip() for t in texts):
        return {"error": "no_readable_text"}
    method = "mixed" if len(methods) > 1 else methods.pop()
    result = parse(texts)
    if method != "pypdf":
        result["warnings"].append("OCR used: verify transcription")
    return dict(method=method, **result)


def extract(data):
    if len(data) > MAX_BYTES:
        return {"error": "file_limit"}
    try:
        from pypdf import PdfReader
        return read_pages(PdfReader(BytesIO(data), strict=True), data)
    except (ImportError, FileNotFoundError):
        return {"error": "dependency_unavailable"}
    except subprocess.TimeoutExpired:
        return {"error": "timeout"}
    except subprocess.CalledProcessError:
        return {"error": "ocr_failed"}
    except Exception:
        return {"error": "invalid_or_unsupported_pdf"}


if __name__ == "__main__":
    logging.disable(logging.CRITICAL)
    if sys.platform == "linux":
        import resource
        resource.setrlimit(resource.RLIMIT_AS, (768 << 20, 768 << 20))
    print(json.dumps(extract(sys.stdin.buffer.read(MAX_BYTES + 1))))
