# src/routes.py
# Endpoint: POST /extract-pdf

import os
import uuid
import aiofiles
from fastapi import APIRouter, File, Form, UploadFile, HTTPException
from fastapi.responses import JSONResponse

from .extractor import PDFExtractor
from .ocr_providers import get_ocr_provider, BaseOCRProvider

router = APIRouter()

# Inisialisasi sekali saat startup — tidak dibuat ulang tiap request
_extractor = PDFExtractor()
_ocr_provider: BaseOCRProvider = get_ocr_provider()

TEMP_DIR = "ocr_temp"
os.makedirs(TEMP_DIR, exist_ok=True)

ALLOWED_EXTENSIONS = {".pdf"}


@router.get("/health")
async def health():
    return {
        "status": "ok",
        "ocr_provider": _ocr_provider.name,
    }


@router.post("/extract-pdf")
async def extract_pdf(
    file: UploadFile = File(...),
    mode: str = Form(default=os.getenv("PDF_EXTRACT_MODE", "page")),
):
    """
    Terima file PDF, ekstrak teks, dan kembalikan hasilnya.

    - mode=page    : ekstrak per halaman (default)
    - mode=section : ekstrak per heading/section (untuk dokumen terstruktur)

    Response:
    {
        "cleaned_text": "...",
        "metadata": {
            "filename": "...",
            "total_pages": 5,
            "total_sections": 5,
            "is_scanned": false,
            "extraction_mode": "page",
            "warnings": []
        }
    }
    """
    # Validasi ekstensi
    ext = os.path.splitext(file.filename or "")[-1].lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=400,
            detail=f"Format tidak didukung: '{ext}'. Hanya PDF yang diterima."
        )

    # Validasi mode
    if mode not in ("page", "section"):
        raise HTTPException(
            status_code=400,
            detail="Parameter 'mode' harus 'page' atau 'section'."
        )

    # Simpan file sementara dengan nama unik
    temp_filename = f"{uuid.uuid4()}{ext}"
    temp_path = os.path.join(TEMP_DIR, temp_filename)

    try:
        async with aiofiles.open(temp_path, "wb") as out:
            content = await file.read()
            await out.write(content)

        print(f"\n[/extract-pdf] File: {file.filename} | Mode: {mode} | Provider: {_ocr_provider.name}")

        # Jalankan ekstraksi (blocking — background task tidak diperlukan
        # karena caller (doku-dify) sudah handle async di sisinya)
        result = _extractor.extract(
            file_path=temp_path,
            mode=mode,
            ocr_fallback_fn=_ocr_provider.extract,
        )

        if not result.cleaned_text:
            raise HTTPException(
                status_code=422,
                detail={
                    "message": "Tidak ada teks yang berhasil diekstrak.",
                    "is_scanned": result.is_scanned,
                    "warnings": result.warnings,
                }
            )

        return JSONResponse(content={
            "cleaned_text": result.cleaned_text,
            "metadata": {
                "filename": file.filename,
                "total_pages": result.total_pages,
                "total_sections": result.total_sections,
                "is_scanned": result.is_scanned,
                "extraction_mode": result.extraction_mode,
                "warnings": result.warnings,
            }
        })

    except HTTPException:
        raise
    except Exception as e:
        print(f"[/extract-pdf] ❌ Error: {e}")
        raise HTTPException(status_code=500, detail=f"Internal error: {str(e)}")

    finally:
        # Selalu bersihkan file temp
        if os.path.exists(temp_path):
            os.remove(temp_path)
