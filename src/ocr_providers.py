# src/ocr_providers.py
# Provider OCR untuk scanned PDF fallback.
# Pilih via ENV: OCR_PROVIDER=gemini | ollama

import os
import base64
import mimetypes
import tempfile
import shutil
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Optional

OCR_PROMPT = """Transcribe the text from this image with high accuracy.
Rules:
1. Fix broken lines: If a sentence is broken across multiple lines, join them into a single continuous line.
2. Preserve structure: Keep paragraphs and numbered lists on separate lines.
3. Return clean text only. No markdown code blocks.
"""


# ── Base ──────────────────────────────────────────────────────────

class BaseOCRProvider(ABC):
    @abstractmethod
    def extract(self, file_path: str) -> str:
        """Ekstrak teks dari file PDF atau gambar. Return string teks."""
        pass

    @property
    @abstractmethod
    def name(self) -> str:
        pass


# ── Gemini ────────────────────────────────────────────────────────

class GeminiOCR(BaseOCRProvider):
    def __init__(self, api_key: str, model: str):
        self.api_key = api_key
        self.model = model

    @property
    def name(self) -> str:
        return f"Gemini ({self.model})"

    def extract(self, file_path: str) -> str:
        import google.generativeai as genai

        print(f"  [GeminiOCR] Mengekstrak: {Path(file_path).name}")

        with open(file_path, "rb") as f:
            data = base64.b64encode(f.read()).decode("utf-8")

        mime_type, _ = mimetypes.guess_type(file_path)
        if not mime_type:
            mime_type = "application/pdf" if file_path.endswith(".pdf") else "image/png"

        try:
            genai.configure(api_key=self.api_key)
            model = genai.GenerativeModel(self.model)
            safety = [
                {"category": c, "threshold": "BLOCK_NONE"}
                for c in [
                    "HARM_CATEGORY_HARASSMENT",
                    "HARM_CATEGORY_HATE_SPEECH",
                    "HARM_CATEGORY_SEXUALLY_EXPLICIT",
                    "HARM_CATEGORY_DANGEROUS_CONTENT",
                ]
            ]
            response = model.generate_content(
                [OCR_PROMPT, {"mime_type": mime_type, "data": data}],
                generation_config={"temperature": 0.0},
                safety_settings=safety,
            )
            print(f"  [GeminiOCR] ✅ Selesai.")
            return response.text.strip()
        except Exception as e:
            print(f"  [GeminiOCR] ❌ Error: {e}")
            return ""


# ── Ollama ────────────────────────────────────────────────────────

class OllamaOCR(BaseOCRProvider):
    """
    OCR via Ollama vision model (misal: qwen2.5vl, llava).
    PDF → render tiap halaman ke PNG → kirim per halaman → gabungkan.
    Gambar → kirim langsung.
    """

    def __init__(self, model: str, host: str = "http://localhost:11434", dpi: int = 150):
        self.model = model
        self.host = host
        self.dpi = dpi

    @property
    def name(self) -> str:
        return f"Ollama ({self.model} @ {self.host})"

    def _render_pdf_to_images(self, pdf_path: str) -> tuple[str, list[str]]:
        """Render semua halaman PDF ke PNG. Return (temp_dir, [image_paths])."""
        import fitz

        temp_dir = tempfile.mkdtemp(prefix="ollama_ocr_")
        doc = fitz.open(pdf_path)
        matrix = fitz.Matrix(self.dpi / 72, self.dpi / 72)
        image_paths = []

        for num, page in enumerate(doc, start=1):
            pixmap = page.get_pixmap(matrix=matrix, alpha=False)
            path = os.path.join(temp_dir, f"page_{num:04d}.png")
            pixmap.save(path)
            image_paths.append(path)
            print(f"    Render hal. {num}/{len(doc)}")

        doc.close()
        return temp_dir, image_paths

    def _call_ollama(self, image_path: str) -> str:
        import ollama

        try:
            client = ollama.Client(host=self.host)
            resp = client.chat(
                model=self.model,
                messages=[{
                    "role": "user",
                    "content": OCR_PROMPT,
                    "images": [image_path],
                }],
                options={"temperature": 0},
            )
            return resp["message"]["content"].strip()
        except Exception as e:
            print(f"    [OllamaOCR] ❌ Error pada {Path(image_path).name}: {e}")
            return ""

    def extract(self, file_path: str) -> str:
        print(f"  [OllamaOCR] Mengekstrak: {Path(file_path).name} (model: {self.model})")
        ext = Path(file_path).suffix.lower()

        if ext == ".pdf":
            print(f"  [OllamaOCR] Render PDF → images (DPI: {self.dpi})...")
            temp_dir, image_paths = self._render_pdf_to_images(file_path)
            all_texts = []

            try:
                for i, img_path in enumerate(image_paths, start=1):
                    print(f"  [OllamaOCR] Halaman {i}/{len(image_paths)}...")
                    text = self._call_ollama(img_path)
                    if text:
                        all_texts.append(f"=== Halaman {i} ===\n{text}")
            finally:
                shutil.rmtree(temp_dir, ignore_errors=True)

            print(f"  [OllamaOCR] ✅ {len(all_texts)}/{len(image_paths)} halaman berhasil.")
            return "\n\n".join(all_texts)

        else:
            # Gambar langsung
            text = self._call_ollama(file_path)
            if text:
                print(f"  [OllamaOCR] ✅ Selesai.")
            return text


# ── Factory ───────────────────────────────────────────────────────

def get_ocr_provider() -> BaseOCRProvider:
    """
    Buat provider berdasarkan ENV OCR_PROVIDER.

    OCR_PROVIDER=gemini (default):
        GEMINI_API_KEY=...
        GEMINI_MODEL=gemini-2.5-flash-lite

    OCR_PROVIDER=ollama:
        OLLAMA_HOST=http://localhost:11434
        OLLAMA_VISION_MODEL=qwen2.5vl:7b
        OLLAMA_OCR_DPI=150
    """
    provider = os.getenv("OCR_PROVIDER", "gemini").lower().strip()

    if provider == "ollama":
        model = os.getenv("OLLAMA_VISION_MODEL", "").strip()
        if not model:
            raise RuntimeError(
                "OCR_PROVIDER=ollama tapi OLLAMA_VISION_MODEL tidak di-set di .env"
            )
        host = os.getenv("OLLAMA_HOST", "http://localhost:11434")
        dpi = int(os.getenv("OLLAMA_OCR_DPI", "150"))
        ocr = OllamaOCR(model=model, host=host, dpi=dpi)

    else:
        # Default: Gemini
        api_key = os.getenv("GEMINI_API_KEY", "").strip()
        if not api_key:
            raise RuntimeError(
                "OCR_PROVIDER=gemini tapi GEMINI_API_KEY tidak di-set di .env"
            )
        model = os.getenv("GEMINI_MODEL", "gemini-2.5-flash-lite")
        ocr = GeminiOCR(api_key=api_key, model=model)

    print(f"[OCR Provider] ✅ Aktif: {ocr.name}")
    return ocr
