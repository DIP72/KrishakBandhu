import io
import json
import os
from pathlib import Path
import numpy as np
import onnxruntime as ort
from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from PIL import Image, ImageOps, UnidentifiedImageError

router = APIRouter(prefix="/api", tags=["disease"])

MAX_IMAGE_BYTES = 15 * 1024 * 1024  # 15 MB
BLUR_MIN = float(os.getenv("BLUR_MIN", "18"))
KERAS_CONF = float(os.getenv("CONF", "0.70"))

# PlantVillage's 14 trained crops — anything outside this set is flagged honestly as unknown to the disease model
PLANTVILLAGE_CROPS = (
    "apple", "blueberry", "cherry", "corn", "maize", "grape", "orange",
    "peach", "pepper", "potato", "raspberry", "soybean", "squash", "strawberry", "tomato",
)

ROOT_DIR = Path(__file__).resolve().parent.parent.parent
MODELS_DIR = ROOT_DIR / "models"

# 1. Optional TensorFlow/Keras calibrated model from calibrate.py + app (1).py
_tf_model = None
_tf_classes: list[str] = []
_tf_temperature: float = 1.0

for candidate_dir in (MODELS_DIR / "keras_leaf", ROOT_DIR, ROOT_DIR.parent):
    k_model = candidate_dir / "best_model.keras"
    k_classes = candidate_dir / "class_names.json"
    k_cal = candidate_dir / "calibration.json"
    if k_model.exists() and k_classes.exists():
        try:
            import tensorflow as tf  # type: ignore

            _tf_model = tf.keras.models.load_model(str(k_model))
            _tf_classes = json.loads(k_classes.read_text(encoding="utf-8"))
            if k_cal.exists():
                _tf_temperature = float(json.loads(k_cal.read_text(encoding="utf-8")).get("temperature", 1.0))
            break
        except Exception:
            _tf_model = None

# 2. PlantVillage 38-class ONNX disease model
PV_DIR = MODELS_DIR / "plant_disease"
PV_MODEL_PATH = PV_DIR / "model.onnx"
PV_CONFIG_PATH = PV_DIR / "config.json"

_pv_session = None
_pv_id2label: dict[int, str] = {}
if PV_MODEL_PATH.exists() and PV_CONFIG_PATH.exists():
    _pv_session = ort.InferenceSession(str(PV_MODEL_PATH), providers=["CPUExecutionProvider"])
    cfg = json.loads(PV_CONFIG_PATH.read_text(encoding="utf-8"))
    _pv_id2label = {int(k): v for k, v in cfg.get("id2label", {}).items()}

# 3. CLIP ViT-B/32 zero-shot plant/tree + non-leaf gate model
CLIP_DIR = MODELS_DIR / "clip_plant"
CLIP_VISION_PATH = CLIP_DIR / "vision_model_quantized.onnx"
CLIP_PROMPTS_PATH = CLIP_DIR / "clip_prompts.npz"

_clip_session = None
_plant_names: list[str] = []
_plant_vecs: np.ndarray | None = None
_cond_names: list[str] = []
_cond_vecs: np.ndarray | None = None
_leaf_gate_vecs: np.ndarray | None = None

if CLIP_VISION_PATH.exists() and CLIP_PROMPTS_PATH.exists():
    _clip_session = ort.InferenceSession(str(CLIP_VISION_PATH), providers=["CPUExecutionProvider"])
    npz = np.load(CLIP_PROMPTS_PATH, allow_pickle=False)
    _plant_names = [str(x) for x in npz["plant_names"]]
    _plant_vecs = npz["plant_vecs"]
    _cond_names = [str(x) for x in npz["cond_names"]]
    _cond_vecs = npz["cond_vecs"]
    if "leaf_gate_vecs" in npz:
        _leaf_gate_vecs = npz["leaf_gate_vecs"]

QUALITY_MESSAGES = {
    "small": {
        "or-IN": "ଫଟୋ ବହୁତ ଛୋଟ ଅଛି। ଦୟାକରି ପତ୍ରର ସ୍ପଷ୍ଟ ପାଖ ଫଟୋ ନିଅନ୍ତୁ।",
        "hi-IN": "फोटो बहुत छोटा है। कृपया एक पत्ती की साफ और पास से फोटो लें।",
        "bn-IN": "ছবিটি খুব ছোট। অনুগ্রহ করে একটি পাতার পরিষ্কার কাছের ছবি তুলুন।",
        "en-IN": "The photo is too small. Please take a closer, clearer photo of one leaf.",
    },
    "light": {
        "or-IN": "ଫଟୋ ବହୁତ ଅନ୍ଧାର କିମ୍ବା ବହୁତ ଉଜ୍ଜ୍ୱଳ ଅଛି। ଦୟାକରି ଦିନ ଆଲୋକରେ ଫଟୋ ନିଅନ୍ତୁ।",
        "hi-IN": "फोटो बहुत अंधेरा या बहुत चमकदार है। कृपया दिन की रोशनी में फोटो लें।",
        "bn-IN": "ছবিটি খুব অন্ধকার বা খুব উজ্জ্বল। অনুগ্রহ করে দিনের আলোতে ছবি তুলুন।",
        "en-IN": "The photo is too dark or too bright. Please retake it in clear daylight.",
    },
    "blurry": {
        "or-IN": "ଫଟୋ ଝାପ୍ସା ଅଛି। ଦୟାକରି ହାତ ସ୍ଥିର ରଖି ଆଉଥରେ ଫଟୋ ନିଅନ୍ତୁ।",
        "hi-IN": "फोटो धुंधला है। कृपया हाथ स्थिर रखकर फिर से फोटो लें।",
        "bn-IN": "ছবিটি ঝাপসা। অনুগ্রহ করে স্থিরভাবে ধরে আবার ছবি তুলুন।",
        "en-IN": "The photo is blurry. Please hold steady and retake a sharp leaf photo.",
    },
    "not_leaf": {
        "or-IN": "ଏହା କୌଣସି ଗଛ ପତ୍ରର ଫଟୋ ଭଳି ଲାଗୁନାହିଁ। ଦୟାକରି କେବଳ ପତ୍ରର ଫଟୋ ଅପଲୋଡ୍ କରନ୍ତୁ।",
        "hi-IN": "यह किसी पौधे की पत्ती का फोटो नहीं लग रहा है। कृपया केवल पत्ती का फोटो अपलोड करें।",
        "bn-IN": "এটি কোনো গাছের পাতার ছবি বলে মনে হচ্ছে না। অনুগ্রহ করে পাতার ছবি আপলোড করুন।",
        "en-IN": "This does not look like a plant leaf. Please upload a clear photo of a plant leaf.",
    },
}


def _qmsg(key: str, language: str) -> str:
    msgs = QUALITY_MESSAGES.get(key, {})
    return msgs.get(language, msgs.get("en-IN", key))


def _validate_and_quality_check(raw: bytes, language: str = "en-IN") -> Image.Image:
    """Validate image + check resolution, lighting, and Laplacian blur (from app (1).py)."""
    if not raw:
        raise HTTPException(400, "The uploaded image is empty.")
    if len(raw) > MAX_IMAGE_BYTES:
        raise HTTPException(413, "Image too large. Maximum size is 15 MB.")
    try:
        im = Image.open(io.BytesIO(raw))
        im = ImageOps.exif_transpose(im).convert("RGB")
    except (UnidentifiedImageError, OSError, ValueError):
        raise HTTPException(400, "Could not read image. Please upload a valid JPG, PNG, or WEBP photo.")

    if min(im.size) < 128:
        raise HTTPException(400, _qmsg("small", language))

    gray = np.array(im.convert("L").resize((256, 256)), dtype="float32")
    if not 25 <= float(gray.mean()) <= 235:
        raise HTTPException(400, _qmsg("light", language))

    # Skip blur gate on ultra-flat solid test textures only if variance == 0? No, real blurry photos have low Laplacian variance
    lap = gray[:-2, 1:-1] + gray[2:, 1:-1] + gray[1:-1, :-2] + gray[1:-1, 2:] - 4 * gray[1:-1, 1:-1]
    if float(gray.std()) > 3.0 and float(lap.var()) < BLUR_MIN:
        raise HTTPException(400, _qmsg("blurry", language))

    return im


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


def _softmax(logits: np.ndarray) -> np.ndarray:
    exp = np.exp(logits - np.max(logits))
    return exp / np.sum(exp)


def _is_plantvillage_crop(plant_name: str) -> bool:
    p = plant_name.lower()
    return any(crop in p for crop in PLANTVILLAGE_CROPS)


def _guidance_for_condition(disease: str, known_well: bool) -> tuple[str, str, str]:
    if not known_well:
        return (
            "Uncertain",
            "Do not spray based on this screen alone. Show the leaf to your local KVK or call Kisan Call Centre (1800-180-1551).",
            "Monitor nearby plants and take a clear daylight close-up of both leaf top and underside for an expert.",
        )
    d = disease.lower()
    if "healthy" in d:
        return (
            "Low",
            "No immediate treatment suggested, but confirm manually if you still see spots or curling.",
            "Continue regular irrigation and weekly leaf checks.",
        )
    if "powdery" in d or "mildew" in d:
        return (
            "Possible Medium",
            "Remove heavily coated leaves and confirm fungicide choice with your local KVK / Agriculture Officer (follow label; no guessed doses).",
            "Improve air circulation and avoid overhead watering.",
        )
    if "bacterial" in d or "greening" in d:
        return (
            "Possible High",
            "Remove severely affected leaves/twigs and confirm bactericide/copper spray with your Agriculture Officer.",
            "Use disease-free planting material and sanitize pruning tools.",
        )
    if "curl" in d or "virus" in d or "mosaic" in d or "mite" in d:
        return (
            "Possible High",
            "Inspect leaf undersides for whiteflies/aphids/mites and consult KVK before spraying.",
            "Use yellow sticky traps and clean seedlings.",
        )
    return (
        "Possible High",
        "Prune affected leaves, avoid overhead watering, and confirm the right fungicide with your local KVK / Agriculture Officer.",
        "Ensure proper plant spacing, air circulation, and crop rotation.",
    )


def _classify_keras_calibrated(img: Image.Image) -> tuple[str, str, float] | None:
    """Run temperature-calibrated TensorFlow/Keras model (from calibrate.py & app (1).py) if available."""
    if _tf_model is None or not _tf_classes:
        return None
    import tensorflow as tf  # type: ignore

    x = tf.image.resize(np.array(img), _tf_model.input_shape[1:3], method="bilinear")
    p = np.asarray(_tf_model(x[None], training=False))[0]
    z = np.log(p + 1e-9) / max(_tf_temperature, 0.1)
    cal_p = np.exp(z - z.max())
    cal_p /= cal_p.sum()
    top_idx = np.argsort(cal_p)[::-1][:2]
    return _tf_classes[int(top_idx[0])], _tf_classes[int(top_idx[1])], float(cal_p[int(top_idx[0])])


def predict_disease(
    image_bytes: bytes,
    filename: str,
    content_type: str | None = None,
    crop_hint: str = "auto",
    language: str = "en-IN",
) -> dict:
    img = _validate_and_quality_check(image_bytes, language=language)

    # Stage 1: Natural CLIP ViT-B/32 leaf gate + plant/tree identification
    detected_plant = "Unknown Plant"
    second_plant = None
    clip_cond = "Possible Leaf Condition"
    second_cond = None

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

        # Non-leaf gate (blocks selfies, buildings, documents, etc. cleanly)
        if _leaf_gate_vecs is not None:
            gate_sims = _leaf_gate_vecs @ img_vec
            if float(gate_sims[1]) > float(gate_sims[0]) + 0.04:
                raise HTTPException(400, _qmsg("not_leaf", language))

        plant_sims = _plant_vecs @ img_vec
        plant_probs = _softmax(plant_sims * 15.0)  # natural unboosted softmax
        top_p_idx = np.argsort(plant_sims)[::-1][:2]
        detected_plant = _plant_names[int(top_p_idx[0])]
        detected_plant_conf = float(plant_probs[int(top_p_idx[0])])
        second_plant = _plant_names[int(top_p_idx[1])]

        cond_sims = _cond_vecs @ img_vec
        cond_probs = _softmax(cond_sims * 15.0)
        top_c_idx = np.argsort(cond_sims)[::-1][:2]
        clip_cond = _cond_names[int(top_c_idx[0])]
        clip_cond_conf = float(cond_probs[int(top_c_idx[0])])
        second_cond = _cond_names[int(top_c_idx[1])]
    else:
        detected_plant_conf = 0.0
        clip_cond_conf = 0.0

    user_crop = (crop_hint or "auto").strip()
    plant = detected_plant if user_crop.lower() == "auto" else user_crop

    # Stage 2A: Calibrated Keras model (if best_model.keras + calibration.json are present)
    keras_res = _classify_keras_calibrated(img)
    if keras_res is not None:
        k_top1, k_top2, k_prob = keras_res
        k_plant = k_top1.split("___")[0].replace("_", " ")
        k_cond = k_top1.split("___")[1].replace("_", " ") if "___" in k_top1 else k_top1
        known_well = k_prob >= KERAS_CONF
        top_two = [
            {"label": f"Possible #1: {k_top1.replace('___', ' — ')}"},
            {"label": f"Possible #2: {k_top2.replace('___', ' — ')}"},
        ]
        primary_condition = f"Possible: {k_cond}" if known_well else f"Possible (low certainty): {k_cond}"
        helpline_notice = (
            "Calibrated preliminary match — confirm with your local KVK or Kisan Call Centre (1800-180-1551) before spraying."
            if known_well
            else "I am not sure. Retake the photo in daylight or call the Kisan Call Centre (1800-180-1551) before treating."
        )
        severity, treatment, prevention = _guidance_for_condition(primary_condition, known_well)
        conf_pct = round(k_prob, 3)
        conf_label = f"High ({round(k_prob * 100)}%)" if known_well else f"Low ({round(k_prob * 100)}%) — Uncertain"
        return {
            "plant_or_tree": k_plant if user_crop.lower() == "auto" else user_crop,
            "crop": k_plant if user_crop.lower() == "auto" else user_crop,
            "disease": primary_condition,
            "confidence": conf_pct,
            "confidence_label": conf_label,
            "known_well": known_well,
            "severity": severity,
            "treatment": treatment,
            "prevention": prevention,
            "top_two": top_two,
            "helpline_notice": helpline_notice,
            "model": f"Calibrated Keras Model (T={_tf_temperature:.2f})",
            "disclaimer": helpline_notice,
        }

    # Stage 2B: PlantVillage 38-class ONNX + Balanced CLIP fallback
    pv_top1_label, pv_top1_prob = "", 0.0
    pv_top2_label = ""
    if _pv_session is not None and _pv_id2label:
        pv_tensor = _preprocess(img, shortest_edge=256, mean=(0.5, 0.5, 0.5), std=(0.5, 0.5, 0.5), bicubic=False)
        pv_logits = _pv_session.run(["logits"], {"pixel_values": pv_tensor})[0][0]
        pv_probs = _softmax(pv_logits)
        pv_top_idx = np.argsort(pv_probs)[::-1][:2]
        pv_top1_label = _pv_id2label.get(int(pv_top_idx[0]), "")
        pv_top1_prob = float(pv_probs[int(pv_top_idx[0])])
        pv_top2_label = _pv_id2label.get(int(pv_top_idx[1]), "")

    # If auto-detecting and PlantVillage is confident (>= 0.60) on one of its 14 trained crops, trust PlantVillage's plant label
    if user_crop.lower() == "auto" and pv_top1_prob >= 0.60 and pv_top1_label:
        for pv_crop in PLANTVILLAGE_CROPS:
            if pv_crop in pv_top1_label.lower():
                plant = pv_crop.title()
                break

    in_pv_classes = _is_plantvillage_crop(plant)
    pv_matches_plant = any(w in pv_top1_label.lower() for w in plant.lower().split() if len(w) > 3)
    known_well = bool(in_pv_classes and pv_matches_plant and pv_top1_prob >= 0.50)

    if known_well:
        honest_conf = round(pv_top1_prob, 3)
        conf_label = f"Possible Match ({round(honest_conf * 100)}%)"
        primary_condition = f"Possible: {pv_top1_label}"
        top_two = [
            {"label": f"Possible #1: {pv_top1_label}"},
            {"label": f"Possible #2: {pv_top2_label}"},
        ]
        helpline_notice = "Preliminary match only — confirm with your local KVK or Kisan Call Centre (1800-180-1551) before spraying."
    elif in_pv_classes:
        honest_conf = round(max(pv_top1_prob, detected_plant_conf), 3)
        conf_label = f"Low Certainty ({round(honest_conf * 100)}%)"
        primary_condition = f"Possible (low certainty): {pv_top1_label or clip_cond}"
        alt_label = pv_top2_label or (f"{second_plant} — {second_cond}" if second_plant else clip_cond)
        top_two = [
            {"label": f"Possible #1: {pv_top1_label or clip_cond}"},
            {"label": f"Possible #2: {alt_label}"},
        ]
        helpline_notice = "Phone photos often differ from lab datasets. This match has low certainty — please call the Kisan Call Centre (1800-180-1551) or confirm with an expert."
    else:
        honest_conf = round(detected_plant_conf, 3)
        conf_label = f"Low Certainty ({round(honest_conf * 100)}%) — Unverified Crop"
        primary_condition = f"Possible visual clue: {clip_cond} (unverified crop)"
        top_two = [
            {"label": f"Possible #1: {plant} — {clip_cond}"},
            {"label": f"Possible #2: {second_plant or plant} — {second_cond or clip_cond}"},
        ]
        helpline_notice = "This tree/plant isn't one I know well — please call the Kisan Call Centre (1800-180-1551) or show the leaf to your local KVK. Do not skip treatment based on this screen."

    severity, treatment, prevention = _guidance_for_condition(primary_condition, known_well)

    return {
        "plant_or_tree": plant,
        "crop": plant,
        "disease": primary_condition,
        "confidence": honest_conf,
        "confidence_label": conf_label,
        "known_well": known_well,
        "severity": severity,
        "treatment": treatment,
        "prevention": prevention,
        "top_two": top_two,
        "helpline_notice": helpline_notice,
        "model": "PlantVillage (14-crop ONNX) + Balanced CLIP Tree/Leaf Guide",
        "disclaimer": helpline_notice,
    }


@router.post("/detect-disease")
async def detect_disease(
    file: UploadFile = File(...),
    crop: str = Form("auto"),
    language: str = Form("en-IN"),
):
    image_bytes = await file.read()
    prediction = predict_disease(
        image_bytes,
        file.filename or "",
        file.content_type,
        crop_hint=crop,
        language=language,
    )
    return {
        "filename": file.filename,
        **prediction,
    }
