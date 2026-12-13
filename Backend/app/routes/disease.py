import io
import json
from pathlib import Path
import numpy as np
import onnxruntime as ort
from fastapi import APIRouter, File, HTTPException, UploadFile
from PIL import Image, UnidentifiedImageError

router = APIRouter(prefix="/api", tags=["disease"])

MAX_IMAGE_BYTES = 5 * 1024 * 1024  # 5 MB
MODEL_DIR = Path(__file__).resolve().parent.parent.parent / "models" / "plant_disease"
MODEL_PATH = MODEL_DIR / "model.onnx"
CONFIG_PATH = MODEL_DIR / "config.json"

_ort_session = None
_id2label: dict[int, str] = {}

if MODEL_PATH.exists() and CONFIG_PATH.exists():
    _ort_session = ort.InferenceSession(str(MODEL_PATH), providers=["CPUExecutionProvider"])
    cfg = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    _id2label = {int(k): v for k, v in cfg.get("id2label", {}).items()}


def _validate_image(raw: bytes, content_type: str | None) -> Image.Image:
    if not raw:
        raise HTTPException(400, "The uploaded image is empty.")
    if len(raw) > MAX_IMAGE_BYTES:
        raise HTTPException(413, "Image too large. Maximum size is 5 MB.")
    if content_type and content_type not in ("image/jpeg", "image/png", "image/webp"):
        raise HTTPException(415, "Please upload a JPG, PNG, or WEBP leaf photo.")
    try:
        im = Image.open(io.BytesIO(raw))
        if im.format not in ("JPEG", "PNG", "WEBP"):
            raise HTTPException(415, "Unsupported image format.")
        return im.convert("RGB")
    except HTTPException:
        raise
    except (UnidentifiedImageError, OSError, ValueError):
        raise HTTPException(400, "The uploaded file is not a valid image.")


def _preprocess_mobilenet(img: Image.Image) -> np.ndarray:
    """Match Hugging Face MobileNetV2 preprocessor: shortest_edge=256, center_crop=224, mean=0.5, std=0.5."""
    w, h = img.size
    if w < h:
        new_w = 256
        new_h = int(round(h * (256 / w)))
    else:
        new_h = 256
        new_w = int(round(w * (256 / h)))
    img = img.resize((new_w, new_h), Image.Resampling.BILINEAR)

    left = (new_w - 224) // 2
    top = (new_h - 224) // 2
    img = img.crop((left, top, left + 224, top + 224))

    arr = np.asarray(img, dtype=np.float32) / 255.0
    arr = (arr - 0.5) / 0.5
    arr = np.transpose(arr, (2, 0, 1))  # HWC -> CHW
    return np.expand_dims(arr, axis=0)


def _parse_plant_and_disease(label: str) -> tuple[str, str]:
    """Extract plant/tree name and disease name from PlantVillage label."""
    if label.startswith("Healthy "):
        plant = label.replace("Healthy ", "").replace(" Plant", "").strip()
        return plant, "Healthy Leaf (No Disease)"
    if " with " in label:
        plant, cond = label.split(" with ", 1)
        return plant.strip(), cond.strip()
    for plant in ("Apple", "Cedar Apple", "Tomato", "Potato", "Corn (Maize)", "Grape", "Orange", "Peach", "Cherry", "Bell Pepper", "Squash", "Strawberry", "Blueberry", "Raspberry", "Soybean"):
        if plant.lower() in label.lower():
            return ("Apple" if "Apple" in plant else plant), label
    return "Plant Leaf", label


def _guidance_for_condition(disease: str, is_healthy: bool) -> tuple[str, str, str]:
    if is_healthy:
        return (
            "Low",
            "No pesticide needed. Continue regular irrigation and balanced nutrition.",
            "Keep monitoring leaves weekly for early signs of spots or pests.",
        )
    d = disease.lower()
    if "bacterial" in d or "greening" in d:
        return (
            "High",
            "Remove severely infected leaves/twigs; consult your Agriculture Officer for approved bactericide/copper spray.",
            "Use disease-free certified planting material and sanitize pruning tools.",
        )
    if "virus" in d or "curl" in d or "mosaic" in d:
        return (
            "High",
            "No chemical cures plant viruses. Remove infected plants early and manage whitefly/aphid vectors as advised by KVK.",
            "Use virus-resistant varieties, yellow sticky traps, and clean nursery seedlings.",
        )
    if "mite" in d:
        return (
            "Medium",
            "Wash leaf undersides with water spray or apply neem oil / recommended miticide after KVK guidance.",
            "Avoid water stress and dusty conditions around plants.",
        )
    # Fungal diseases: blight, rust, scab, mildew, rot, spot, scorch
    return (
        "High",
        "Prune affected leaves, avoid overhead watering, and consult your local KVK / Agriculture Officer for the right fungicide.",
        "Ensure proper plant spacing, air circulation, crop rotation, and resistant varieties.",
    )


def predict_disease(image_bytes: bytes, filename: str, content_type: str | None = None) -> dict:
    img = _validate_image(image_bytes, content_type)
    if _ort_session is None or not _id2label:
        raise HTTPException(503, "Plant disease ONNX model is not loaded on the server.")

    tensor = _preprocess_mobilenet(img)
    logits = _ort_session.run(["logits"], {"pixel_values": tensor})[0][0]
    exp = np.exp(logits - np.max(logits))
    probs = exp / np.sum(exp)

    top_indices = np.argsort(probs)[::-1][:3]
    top_idx = int(top_indices[0])
    top_label = _id2label.get(top_idx, f"Class {top_idx}")
    top_conf = round(float(probs[top_idx]), 3)

    plant, disease = _parse_plant_and_disease(top_label)
    is_healthy = "healthy" in top_label.lower()
    severity, treatment, prevention = _guidance_for_condition(disease, is_healthy)

    top_predictions = [
        {"label": _id2label.get(int(i), str(i)), "confidence": round(float(probs[int(i)]), 3)}
        for i in top_indices
    ]

    return {
        "plant_or_tree": plant,
        "crop": plant,
        "disease": disease,
        "raw_label": top_label,
        "confidence": top_conf,
        "severity": severity,
        "treatment": treatment,
        "prevention": prevention,
        "top_predictions": top_predictions,
        "model": "MobileNetV2 PlantVillage (ONNX, 38 classes)",
        "disclaimer": (
            "Preliminary AI leaf screening (38-class PlantVillage model) — confirm with your local "
            "Krishi Vigyan Kendra (KVK) or Kisan Call Centre (1800-180-1551) before spraying."
        ),
    }


@router.post("/detect-disease")
async def detect_disease(file: UploadFile = File(...)):
    image_bytes = await file.read()
    prediction = predict_disease(image_bytes, file.filename or "", file.content_type)
    return {
        "filename": file.filename,
        **prediction,
    }
