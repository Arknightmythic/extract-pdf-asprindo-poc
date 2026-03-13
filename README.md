# OCR Microservice

Standalone service untuk ekstraksi teks dari PDF.
Digunakan oleh **doku-dify** via `POST /extract-pdf`.

## Arsitektur

```
doku-dify BE  →  POST /extract-pdf  →  OCR Service
                   (upload PDF)              ↓
                                   { cleaned_text, metadata }
```

## Endpoint

### `POST /extract-pdf`
| Parameter | Tipe | Keterangan |
|---|---|---|
| `file` | File (form-data) | File PDF |
| `mode` | string (form-data) | `page` (default) atau `section` |

**Response sukses:**
```json
{
  "cleaned_text": "DOKUMEN: laporan.pdf\n...",
  "metadata": {
    "filename": "laporan.pdf",
    "total_pages": 10,
    "total_sections": 10,
    "is_scanned": false,
    "extraction_mode": "page",
    "warnings": []
  }
}
```

**Response gagal (tidak ada teks):** `422 Unprocessable Entity`

### `GET /health`
```json
{ "status": "ok", "ocr_provider": "Gemini (gemini-2.5-flash-lite)" }
```

---

## Instalasi & Menjalankan

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt

cp .env.example .env
# Edit .env sesuai kebutuhan

uvicorn main:app --host 0.0.0.0 --port 8100
```

Atau dengan Docker:
```bash
docker build -t ocr-service .
docker run -p 8100:8100 --env-file .env ocr-service
```

---

## Konfigurasi OCR Provider

### Gemini (cloud)
```env
OCR_PROVIDER=gemini
GEMINI_API_KEY=your_key_here
GEMINI_MODEL=gemini-2.5-flash-lite
```

### Ollama / Qwen-VL (local)
```env
OCR_PROVIDER=ollama
OLLAMA_HOST=http://localhost:11434   # atau host.docker.internal jika Docker
OLLAMA_VISION_MODEL=qwen2.5vl:7b
OLLAMA_OCR_DPI=150
```

Pull model dulu:
```bash
ollama pull qwen2.5vl:7b
```

> **Catatan DPI:** 150 sudah cukup untuk dokumen standar. Naikkan ke 200-300 jika PDF punya teks sangat kecil atau gambar low-res.

---

## Cara doku-dify memanggil service ini

```python
import requests

with open("dokumen.pdf", "rb") as f:
    response = requests.post(
        "http://localhost:8100/extract-pdf",
        files={"file": ("dokumen.pdf", f, "application/pdf")},
        data={"mode": "page"}   # opsional, default: page
    )

data = response.json()
cleaned_text = data["cleaned_text"]
```
# extract-pdf-asprindo-poc
