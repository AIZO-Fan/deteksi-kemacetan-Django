"""
Layanan Machine Learning untuk Sistem Deteksi Kemacetan Lalu Lintas (Django).
Memuat model terbaik sekali saat startup dan menyediakan fungsi inferensi.
"""
import base64
import json
from typing import Any, Dict, List, Optional, Tuple

import cv2
import joblib
import numpy as np

import config
import features

MODEL: Optional[Any] = None
METADATA: Optional[Dict[str, Any]] = None
CLASSES: List[str] = []


def load_model_and_metadata() -> None:
    """
    Memuat model terbaik dan metadata sekali saat startup server.
    Jika belum ada file model, server tetap berjalan tanpa crash.
    """
    global MODEL, METADATA, CLASSES

    if not config.BEST_MODEL_PATH.exists():
        print("=" * 60)
        print("[PERINGATAN] File model 'models/best_model.joblib' belum ditemukan!")
        print("Silakan jalankan 'python train.py' terlebih dahulu untuk melatih model.")
        print("Web server Django tetap berjalan dalam mode siaga.")
        print("=" * 60)
        return

    try:
        MODEL = joblib.load(config.BEST_MODEL_PATH)
        print(f"[INFO] Berhasil memuat model: {config.BEST_MODEL_PATH}")
        CLASSES = list(MODEL.classes_)

        if config.METADATA_PATH.exists():
            with open(config.METADATA_PATH, "r", encoding="utf-8") as f:
                METADATA = json.load(f)
                CLASSES = METADATA.get("class_names", CLASSES)
            print(f"[INFO] Berhasil memuat metadata model: {METADATA.get('selected_model_name')}")
        print(f"[INFO] Urutan kelas model: {CLASSES}")
    except Exception as exc:
        print(f"[ERROR] Gagal memuat model: {exc}")
        MODEL = None
        METADATA = None


def ensure_model_loaded() -> bool:
    """Memastikan model sudah dimuat; mencoba memuat ulang jika belum."""
    if MODEL is None:
        load_model_and_metadata()
    return MODEL is not None


def get_metadata() -> Optional[Dict[str, Any]]:
    """Mengambil metadata model dari memori atau file."""
    global METADATA
    if METADATA is None and config.METADATA_PATH.exists():
        with open(config.METADATA_PATH, "r", encoding="utf-8") as f:
            METADATA = json.load(f)
    return METADATA


def draw_roi_and_prediction(image_bgr: np.ndarray, label: str, confidence: float) -> str:
    """
    Menggambar kotak Region of Interest (ROI) dan label prediksi pada gambar,
    lalu mengonversinya menjadi string Data URL base64 JPEG untuk ditampilkan di browser.
    """
    vis = image_bgr.copy()
    h, w = vis.shape[:2]
    top_y = int(h * config.ROI_TOP_CROP)

    # 1. Overlay area yang diabaikan (langit) dengan transparansi
    overlay = vis.copy()
    cv2.rectangle(overlay, (0, 0), (w, top_y), (40, 40, 40), -1)
    cv2.addWeighted(overlay, 0.45, vis, 0.55, 0, vis)

    # 2. Garis batas ROI jalan
    color_hex = config.CLASS_COLORS.get(label, "#10b981").lstrip("#")
    b = int(color_hex[4:6], 16)
    g = int(color_hex[2:4], 16)
    r = int(color_hex[0:2], 16)
    box_color = (b, g, r)

    cv2.line(vis, (0, top_y), (w, top_y), box_color, 2, cv2.LINE_AA)
    cv2.rectangle(vis, (0, top_y), (w, h), box_color, 2, cv2.LINE_AA)

    # 3. Label teks di sudut ROI
    tag_text = f"ROI ANALISIS: {label.upper()} ({confidence:.1f}%)"
    cv2.putText(
        vis, tag_text, (10, max(24, top_y + 25)),
        cv2.FONT_HERSHEY_SIMPLEX, 0.65, (0, 0, 0), 3, cv2.LINE_AA
    )
    cv2.putText(
        vis, tag_text, (10, max(24, top_y + 25)),
        cv2.FONT_HERSHEY_SIMPLEX, 0.65, (255, 255, 255), 1, cv2.LINE_AA
    )

    success, buffer = cv2.imencode(".jpg", vis, [int(cv2.IMWRITE_JPEG_QUALITY), 85])
    if not success:
        return ""
    b64_str = base64.b64encode(buffer).decode("utf-8")
    return f"data:image/jpeg;base64,{b64_str}"


def predict_from_bytes(file_bytes: bytes) -> Tuple[int, Dict[str, Any]]:
    """
    Melakukan inferensi dari byte gambar dan mengembalikan (http_status, payload_dict).
    """
    nparr = np.frombuffer(file_bytes, np.uint8)
    img_bgr = cv2.imdecode(nparr, cv2.IMREAD_COLOR)

    if img_bgr is None:
        return 400, {
            "success": False,
            "error": "Gagal mendekode gambar. Pastikan file adalah gambar valid dan tidak rusak."
        }

    features_vec = features.extract_features(img_bgr).reshape(1, -1)
    pred_label = MODEL.predict(features_vec)[0]
    probs = MODEL.predict_proba(features_vec)[0]

    prob_dict = {
        cls_name: round(float(probs[idx]) * 100.0, 2)
        for idx, cls_name in enumerate(CLASSES)
    }

    conf = float(np.max(probs)) * 100.0
    color = config.CLASS_COLORS.get(pred_label, "#10b981")
    annotated_b64 = draw_roi_and_prediction(img_bgr, pred_label, conf)

    h, w = img_bgr.shape[:2]
    top_y = int(h * config.ROI_TOP_CROP)

    return 200, {
        "success": True,
        "label": pred_label,
        "confidence": round(conf, 2),
        "probabilities": prob_dict,
        "color": color,
        "roi_box": {
            "x": 0,
            "y": top_y,
            "width": w,
            "height": h - top_y,
            "crop_ratio": config.ROI_TOP_CROP,
        },
        "annotated_image": annotated_b64,
    }
