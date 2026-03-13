# main.py — OCR Microservice
# Hit: POST /extract-pdf → return { cleaned_text, metadata }

# PENTING: load_dotenv() HARUS dipanggil paling atas,
# sebelum import router — karena routes.py memanggil get_ocr_provider()
# saat module di-load, dan butuh ENV sudah tersedia.
from dotenv import load_dotenv
load_dotenv()

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from src.routes import router

app = FastAPI(
    title="OCR Microservice",
    description="Ekstraksi teks dari PDF menggunakan algoritma senior + Gemini/Ollama Vision fallback.",
    version="1.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(router)