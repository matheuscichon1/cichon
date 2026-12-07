"""Extração de texto e assimilação de anexos multi-formato para aprendizado do agente."""

from __future__ import annotations

import io
import json
import subprocess
from typing import Any
import zipfile

from lxml import etree, html

from app.assimilator import assimilate_erp_nfe_json

IMAGE_EXTS = (".png", ".jpg", ".jpeg", ".webp")
TEXT_EXTS = (".txt", ".md", ".csv", ".log", ".yaml", ".yml", ".json", ".xml")


def _decode_bytes(data: bytes) -> str:
    for enc in ("utf-8", "latin-1"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="ignore")


def _extract_pdf_text(data: bytes) -> str:
    try:
        proc = subprocess.run(
            ["pdftotext", "-", "-"],
            input=data,
            capture_output=True,
            timeout=8,
            check=False,
        )
        if proc.returncode == 0 and proc.stdout:
            return proc.stdout.decode("utf-8", errors="ignore").strip()
    except Exception:
        pass
    return ""


def _extract_docx_text(data: bytes) -> str:
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as zf:
            if "word/document.xml" not in zf.namelist():
                return ""
            xml_bytes = zf.read("word/document.xml")
        root = etree.fromstring(xml_bytes)
        paragraphs: list[str] = []
        for p in root.xpath(".//*[local-name()='p']"):
            texts = [t for t in p.xpath(".//*[local-name()='t']/text()") if t]
            if texts:
                paragraphs.append("".join(texts))
        return "\n".join(paragraphs).strip()
    except Exception:
        return ""


def _extract_xlsx_text(data: bytes) -> str:
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as zf:
            shared: list[str] = []
            if "xl/sharedStrings.xml" in zf.namelist():
                s_root = etree.fromstring(zf.read("xl/sharedStrings.xml"))
                for si in s_root.xpath(".//*[local-name()='si']"):
                    shared.append("".join(si.xpath(".//*[local-name()='t']/text()")))

            lines: list[str] = []
            sheets = sorted(n for n in zf.namelist() if n.startswith("xl/worksheets/sheet") and n.endswith(".xml"))
            for sheet_name in sheets[:3]:
                root = etree.fromstring(zf.read(sheet_name))
                for row in root.xpath(".//*[local-name()='row']")[:80]:
                    vals: list[str] = []
                    for cell in row.xpath("./*[local-name()='c']"):
                        ctype = cell.get("t")
                        v_el = cell.find(".//{*}v")
                        if v_el is None or v_el.text is None:
                            continue
                        raw_v = v_el.text.strip()
                        if ctype == "s" and raw_v.isdigit() and int(raw_v) < len(shared):
                            vals.append(shared[int(raw_v)])
                        else:
                            vals.append(raw_v)
                    if vals:
                        lines.append(" | ".join(vals))
            return "\n".join(lines).strip()
    except Exception:
        return ""


def _extract_html_text(data: bytes) -> str:
    try:
        tree = html.fromstring(data)
        for bad in tree.xpath("//script|//style"):
            bad.drop_tree()
        return " ".join(tree.text_content().split()).strip()
    except Exception:
        return _decode_bytes(data)


def extract_attachment_info(filename: str, content_type: str, content_bytes: bytes) -> dict[str, Any]:
    """Extrai conteúdo legível e classifica o tipo do anexo multi-formato."""
    lower = (filename or "").lower()

    if lower.endswith(IMAGE_EXTS):
        mime = content_type
        if not mime.startswith("image/"):
            ext = lower.rsplit(".", 1)[-1]
            mime = "image/jpeg" if ext == "jpg" else f"image/{ext}"
        return {
            "filename": filename,
            "file_type": "imagem",
            "mime_type": mime,
            "is_image": True,
            "is_xml": False,
            "text": "",
            "erp_batch": None,
        }

    if lower.endswith(".pdf"):
        text = _extract_pdf_text(content_bytes)
        return {
            "filename": filename,
            "file_type": "pdf",
            "mime_type": "application/pdf",
            "is_image": False,
            "is_xml": False,
            "text": text,
            "erp_batch": None,
        }

    if lower.endswith(".docx"):
        return {
            "filename": filename,
            "file_type": "docx",
            "mime_type": content_type,
            "is_image": False,
            "is_xml": False,
            "text": _extract_docx_text(content_bytes),
            "erp_batch": None,
        }

    if lower.endswith(".xlsx"):
        return {
            "filename": filename,
            "file_type": "xlsx",
            "mime_type": content_type,
            "is_image": False,
            "is_xml": False,
            "text": _extract_xlsx_text(content_bytes),
            "erp_batch": None,
        }

    if lower.endswith((".html", ".htm")):
        return {
            "filename": filename,
            "file_type": "html",
            "mime_type": "text/html",
            "is_image": False,
            "is_xml": False,
            "text": _extract_html_text(content_bytes),
            "erp_batch": None,
        }

    if lower.endswith(".json"):
        raw_text = _decode_bytes(content_bytes)
        erp_batch = None
        try:
            payload = json.loads(raw_text)
            if isinstance(payload, dict) and ("items" in payload or "uf_emitente" in payload):
                erp_batch = assimilate_erp_nfe_json(payload, filename=filename)
        except Exception:
            pass
        return {
            "filename": filename,
            "file_type": "json",
            "mime_type": "application/json",
            "is_image": False,
            "is_xml": False,
            "text": raw_text,
            "erp_batch": erp_batch,
        }

    if lower.endswith(".xml"):
        return {
            "filename": filename,
            "file_type": "xml",
            "mime_type": "application/xml",
            "is_image": False,
            "is_xml": True,
            "text": _decode_bytes(content_bytes),
            "erp_batch": None,
        }

    return {
        "filename": filename,
        "file_type": lower.rsplit(".", 1)[-1] if "." in lower else "texto",
        "mime_type": content_type or "text/plain",
        "is_image": False,
        "is_xml": False,
        "text": _decode_bytes(content_bytes),
        "erp_batch": None,
    }
