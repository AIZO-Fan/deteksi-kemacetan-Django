"""
Views Django untuk Sistem Deteksi Kemacetan Lalu Lintas.
"""
from pathlib import Path

from django.http import FileResponse, Http404, JsonResponse
from django.shortcuts import render
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_POST

import config
from . import ml_service


def index(request):
    """Halaman utama sistem deteksi kemacetan lalu lintas."""
    metadata = ml_service.get_metadata()
    model_ready = ml_service.MODEL is not None
    selected_model_name = (
        metadata.get("selected_model_name", "Belum Tersedia") if metadata else "Belum Tersedia"
    )
    return render(
        request,
        "index.html",
        {
            "model_ready": model_ready,
            "model_name": selected_model_name,
            "class_colors": config.CLASS_COLORS,
        },
    )


@csrf_exempt
@require_POST
def predict(request):
    """
    Endpoint inferensi gambar:
    Menerima file gambar (multipart form-data), mengekstrak fitur,
    memprediksi tingkat kemacetan, dan mengembalikan JSON lengkap.
    """
    if not ml_service.ensure_model_loaded():
        return JsonResponse(
            {
                "success": False,
                "error": "Model Machine Learning belum dilatih. Silakan jalankan 'python train.py' di terminal terlebih dahulu.",
            },
            status=503,
        )

    if "image" not in request.FILES:
        return JsonResponse(
            {
                "success": False,
                "error": "Permintaan tidak valid: File gambar tidak ditemukan dalam form (field 'image').",
            },
            status=400,
        )

    uploaded_file = request.FILES["image"]
    if not uploaded_file.name:
        return JsonResponse(
            {
                "success": False,
                "error": "Nama file kosong. Silakan pilih gambar yang valid.",
            },
            status=400,
        )

    file_ext = Path(uploaded_file.name).suffix.lower()
    if file_ext not in config.SUPPORTED_EXTENSIONS and file_ext != ".blob":
        return JsonResponse(
            {
                "success": False,
                "error": f"Format file '{file_ext}' tidak didukung. Gunakan format JPG, JPEG, PNG, atau BMP.",
            },
            status=400,
        )

    try:
        file_bytes = uploaded_file.read()
        if len(file_bytes) == 0:
            return JsonResponse(
                {"success": False, "error": "File gambar kosong atau korup."},
                status=400,
            )

        status_code, payload = ml_service.predict_from_bytes(file_bytes)
        return JsonResponse(payload, status=status_code)
    except Exception as exc:
        return JsonResponse(
            {
                "success": False,
                "error": f"Terjadi kesalahan saat memproses gambar: {str(exc)}",
            },
            status=500,
        )


@require_GET
def model_info(request):
    """Endpoint informasi model, metrik evaluasi, dan konfigurasi sistem."""
    metadata = ml_service.get_metadata()
    if metadata is None:
        return JsonResponse(
            {
                "success": False,
                "message": "Metadata model belum tersedia. Jalankan 'python train.py'.",
            },
            status=404,
        )

    comparison_table = []
    if config.MODEL_COMPARISON_CSV.exists():
        import pandas as pd

        df = pd.read_csv(config.MODEL_COMPARISON_CSV)
        comparison_table = df.to_dict(orient="records")

    return JsonResponse(
        {
            "success": True,
            "metadata": metadata,
            "comparison_table": comparison_table,
        }
    )


@require_GET
def serve_output(request, filename: str):
    """
    Melayani file grafik evaluasi (confusion matrix, feature importance, dll)
    dari direktori outputs/.
    """
    outputs_root = config.OUTPUTS_DIR.resolve()
    target_path = (outputs_root / filename).resolve()

    if outputs_root not in target_path.parents or not target_path.is_file():
        raise Http404("File output tidak ditemukan.")

    return FileResponse(open(target_path, "rb"))
