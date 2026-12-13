import io
import json
from pathlib import Path
import numpy as np
import onnxruntime as ort
from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from PIL import Image, ImageOps, UnidentifiedImageError

router = APIRouter(prefix="/api", tags=["disease"])

MAX_IMAGE_BYTES = 15 * 1024 * 1024  # 15 MB

# 1. PlantVillage 38-class disease model
PV_DIR = Path(__file__).resolve().parent.parent.parent / "models" / "plant_disease"
PV_MODEL_PATH = PV_DIR / "model.onnx"
PV_CONFIG_PATH = PV_DIR / "config.json"

_pv_session = None
_pv_id2label: dict[int, str] = {}
if PV_MODEL_PATH.exists() and PV_CONFIG_PATH.exists():
    _pv_session = ort.InferenceSession(str(PV_MODEL_PATH), providers=["CPUExecutionProvider"])
    cfg = json.loads(PV_CONFIG_PATH.read_text(encoding="utf-8"))
    _pv_id2label = {int(k): v for k, v in cfg.get("id2label", {}).items()}

# 2. CLIP ViT-B/32 zero-shot plant/tree & condition model (28 Indian & global plants/trees)
CLIP_DIR = Path(__file__).resolve().parent.parent.parent / "models" / "clip_plant"
CLIP_VISION_PATH = CLIP_DIR / "vision_model_quantized.onnx"
CLIP_PROMPTS_PATH = CLIP_DIR / "clip_prompts.npz"

_clip_session = None
_plant_names: list[str] = []
_plant_vecs: np.ndarray | None = None
_cond_names: list[str] = []
_cond_vecs: np.ndarray | None = None

if CLIP_VISION_PATH.exists() and CLIP_PROMPTS_PATH.exists():
    _clip_session = ort.InferenceSession(str(CLIP_VISION_PATH), providers=["CPUExecutionProvider"])
    npz = np.load(CLIP_PROMPTS_PATH, allow_pickle=False)
    _plant_names = [str(x) for x in npz["plant_names"]]
    _plant_vecs = npz["plant_vecs"]
    _cond_names = [str(x) for x in npz["cond_names"]]
    _cond_vecs = npz["cond_vecs"]


def _validate_image(raw: bytes) -> Image.Image:
    if not raw:
        raise HTTPException(400, "The uploaded image is empty.")
    if len(raw) > MAX_IMAGE_BYTES:
        raise HTTPException(413, "Image too large. Maximum size is 15 MB.")
    try:
        im = Image.open(io.BytesIO(raw))
        im = ImageOps.exif_transpose(im)
        return im.convert("RGB")
    except (UnidentifiedImageError, OSError, ValueError):
        raise HTTPException(400, "Could not read image. Please upload a valid JPG, PNG, or WEBP photo.")


def _preprocess(img: Image.Image, shortest_edge: int, mean: tuple[float, ...], std: tuple[float, ...], bicubic: bool = False) -> np.ndarray:
    w, h = img.size
    if w < h:
        new_w = shortest_edge
        new_h = max(224, int(round(h * (shortest_edge / max(w, 1)))))
    else:
        new_h = shortest_edge
        new_w = max(224, int(round(w * (shortest_edge / max(h, 1)))))
    resample = Image.Resampling.BICUBIC if bicubic else Image.Resampling.BILINEAR
    img = img.resize((new_w, new_h), resample)

    left = (new_w - 224) // 2
    top = (new_h - 224) // 2
    img = img.crop((left, top, left + 224, top + 224))

    arr = np.asarray(img, dtype=np.float32) / 255.0
    arr = (arr - np.array(mean, dtype=np.float32)) / np.array(std, dtype=np.float32)
    arr = np.transpose(arr, (2, 0, 1))
    return np.expand_dims(arr, axis=0)


def _softmax(logits: np.ndarray, temp: float = 1.0) -> np.ndarray:
    scaled = logits * temp
    exp = np.exp(scaled - np.max(scaled))
    return exp / np.sum(exp)


def _analyze_leaf_pixels(img: Image.Image) -> dict:
    small = img.resize((96, 96))
    pixels = list(small.getdata())
    healthy_green = yellow_chlorosis = brown_necrotic = tan_lesion = leaf_pixels = 0

    for r, g, b in pixels:
        if (r > 230 and g > 230 and b > 230) or (r < 15 and g < 15 and b < 15):
            continue
        leaf_pixels += 1
        if g > r + 8 and g > b + 10 and g > 50:
            healthy_green += 1
        elif r > 125 and g > 105 and b < 105 and r >= g - 15:
            yellow_chlorosis += 1
        elif (r >= g and g >= b - 10 and r > 55 and g < 115 and b < 85) or (r < 75 and g < 65 and b < 55):
            brown_necrotic += 1
        elif r > 110 and g > 95 and b > 75 and abs(r - g) < 28 and (r - b) >= 12:
            tan_lesion += 1

    denom = max(leaf_pixels, 1)
    return {
        "green_pct": round((healthy_green / denom) * 100, 1),
        "yellow_pct": round((yellow_chlorosis / denom) * 100, 1),
        "brown_spot_pct": round(((brown_necrotic + tan_lesion) / denom) * 100, 1),
    }


def _guidance_for_condition(disease: str, is_healthy: bool) -> tuple[str, str, str]:
    if is_healthy:
        return (
            "Low",
            "No pesticide needed. Continue regular irrigation and balanced nutrition.",
            "Keep monitoring leaves weekly for early signs of spots or pests.",
        )
    d = disease.lower()
    if "powdery" in d or "mildew" in d:
        return (
            "Medium",
            "Remove heavily coated leaves and consult your Agriculture Officer for Wettable Sulphur or approved fungicide.",
            "Improve air circulation and avoid excessive shade or overhead watering.",
        )
    if "bacterial" in d or "greening" in d:
        return (
            "High",
            "Remove severely infected leaves/twigs; consult your Agriculture Officer for approved bactericide/copper spray.",
            "Use disease-free certified planting material and sanitize pruning tools.",
        )
    if "curl" in d or "virus" in d or "mosaic" in d or "pest" in d:
        return (
            "High",
            "Inspect leaf undersides for aphids/whiteflies/mites; apply neem oil or consult KVK before spraying.",
            "Use yellow sticky traps, clean seedlings, and resistant varieties.",
        )
    if "yellow" in d or "rust" in d or "chlorosis" in d:
        return (
            "Medium",
            "Check for nitrogen/iron deficiency or fungal rust; consult KVK / Agriculture Officer before applying nutrients or fungicide.",
            "Maintain balanced NPK + micronutrients and proper field drainage.",
        )
    return (
        "High",
        "Prune affected leaves, avoid overhead watering, and consult your local KVK / Agriculture Officer for the right fungicide.",
        "Ensure proper plant spacing, air circulation, crop rotation, and resistant varieties.",
    )


def predict_disease(
    image_bytes: bytes,
    filename: str,
    content_type: str | None = None,
    crop_hint: str = "auto",
) -> dict:
    img = _validate_image(image_bytes)
    metrics = _analyze_leaf_pixels(img)

    # Stage 1: CLIP ViT-B/32 Plant / Tree Identification
    detected_plant = "Plant Leaf"
    top_predictions = []
    clip_disease = None
    clip_disease_conf = 0.0

    if _clip_session is not None and _plant_vecs is not None and _cond_vecs is not None:
        clip_tensor = _preprocess(
            img,
            shortest_edge=224,
            mean=(0.48145466, 0.4578275, 0.40821073),
            std=(0.26862954, 0.26130258, 0.27577711),
            bicubic=True,
        )
        img_vec = _clip_session.run(["image_embeds"], {"pixel_values": clip_tensor})[0][0]
        img_vec = img_vec / max(np.linalg.norm(img_vec), 1e-8)

        plant_logits = _plant_vecs @ img_vec
        plant_probs = _softmax(plant_logits, temp=35.0)
        top_p_idx = np.argsort(plant_probs)[::-1][:3]
        detected_plant = _plant_names[int(top_p_idx[0])]
        plant_conf = round(float(plant_probs[int(top_p_idx[0])]), 3)
        top_predictions = [
            {"label": _plant_names[int(i)], "confidence": round(float(plant_probs[int(i)]), 3)}
            for i in top_p_idx
        ]

        cond_logits = _cond_vecs @ img_vec
        cond_probs = _softmax(cond_logits, temp=30.0)
        best_c_idx = int(np.argmax(cond_probs))
        clip_disease = _cond_names[best_c_idx]
        clip_disease_conf = round(float(cond_probs[best_c_idx]), 3)
    else:
        plant_conf = 0.5

    # Stage 2: Check PlantVillage 38-class model for specific crop diseases if applicable
    pv_label = ""
    pv_conf = 0.0
    if _pv_session is not None and _pv_id2label:
        pv_tensor = _preprocess(img, shortest_edge=256, mean=(0.5, 0.5, 0.5), std=(0.5, 0.5, 0.5), bicubic=False)
        pv_logits = _pv_session.run(["logits"], {"pixel_values": pv_tensor})[0][0]
        pv_probs = _softmax(pv_logits, temp=1.0)
        pv_idx = int(np.argmax(pv_probs))
        pv_label = _pv_id2label.get(pv_idx, "")
        pv_conf = round(float(pv_probs[pv_idx]), 3)

    # Respect manual crop/tree override if selected
    user_crop = (crop_hint or "auto").strip()
    plant = detected_plant if user_crop.lower() == "auto" else user_crop

    # Combine CLIP + PlantVillage + pixel tissue scan for disease decision
    pv_matches_plant = any(w in pv_label.lower() for w in plant.lower().split() if len(w) > 3)
    if pv_matches_plant and pv_conf >= 0.55:
        disease = "Healthy Leaf (No Disease)" if "healthy" in pv_label.lower() else pv_label
        final_conf = pv_conf
    elif clip_disease is not None:
        disease = clip_disease
        final_conf = round(max(plant_conf, clip_disease_conf), 3)
        # Safety check: if leaf has minimal spots & high green, don't false-alarm; if spotted, flag blight
        if "healthy" in disease.lower() and (metrics["brown_spot_pct"] >= 6.0 or metrics["yellow_pct"] >= 10.0):
            disease = "Yellowing / Rust / Chlorosis" if metrics["yellow_pct"] > metrics["brown_spot_pct"] else "Leaf Spot / Fungal Blight"
    else:
        disease = "Healthy Leaf (No Disease)" if metrics["brown_spot_pct"] < 3.5 and metrics["yellow_pct"] < 5.0 else "Leaf Spot / Fungal Blight"
        final_conf = 0.72

    is_healthy = "healthy" in disease.lower()
    severity, treatment, prevention = _guidance_for_condition(disease, is_healthy)

    return {
        "plant_or_tree": plant,
        "crop": plant,
        "disease": disease,
        "confidence": final_conf,
        "severity": severity,
        "treatment": treatment,
        "prevention": prevention,
        "image_metrics": metrics,
        "top_predictions": top_predictions,
        "model": "CLIP ViT-B/32 (28 Indian Plants & Trees) + PlantVillage",
        "disclaimer": (
            "Preliminary AI plant & leaf screening — confirm with your local "
            "Krishi Vigyan Kendra (KVK) or Kisan Call Centre (1800-180-1551) before spraying."
        ),
    }


@router.post("/detect-disease")
async def detect_disease(
    file: UploadFile = File(...),
    crop: str = Form("auto"),
):
    image_bytes = await file.read()
    prediction = predict_disease(image_bytes, file.filename or "", file.content_type, crop_hint=crop)
    return {
        "filename": file.filename,
        **prediction,
    }
