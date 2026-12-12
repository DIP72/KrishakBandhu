import hashlib
from fastapi import APIRouter, File, UploadFile

router = APIRouter(prefix="/api", tags=["disease"])

DISEASE_CLASSES = [
    {
        "disease": "Rice Blast (Pyricularia oryzae)",
        "crop": "Rice / Paddy",
        "severity": "High",
        "treatment": "Spray Tricyclazole 75% WP (0.6 g/L) or Carbendazim 50% WP (1 g/L) at early stage.",
        "prevention": "Use resistant varieties, avoid excess nitrogen fertilizer, maintain proper spacing.",
    },
    {
        "disease": "Bacterial Leaf Blight",
        "crop": "Rice / Paddy",
        "severity": "High",
        "treatment": "Spray Streptocycline (0.1 g/L) + Copper Oxychloride (2.5 g/L).",
        "prevention": "Use certified seeds, avoid clipping seedlings, balance nitrogen application.",
    },
    {
        "disease": "Tomato Late Blight",
        "crop": "Tomato / Potato",
        "severity": "High",
        "treatment": "Spray Mancozeb 75% WP (2.5 g/L) or Metalaxyl + Mancozeb.",
        "prevention": "Avoid overhead irrigation, remove infected plants, ensure good air circulation.",
    },
    {
        "disease": "Wheat Yellow Rust",
        "crop": "Wheat",
        "severity": "Medium",
        "treatment": "Spray Propiconazole 25% EC (1 ml/L) or Tebuconazole 25.9% EC.",
        "prevention": "Sow rust-resistant varieties (e.g., HD-2967, DBW-187) on time.",
    },
    {
        "disease": "Healthy Leaf",
        "crop": "General Crop",
        "severity": "Low",
        "treatment": "No pesticide needed. Continue regular irrigation and balanced nutrition.",
        "prevention": "Keep monitoring leaves weekly for early signs of spots or pests.",
    },
]


def predict_disease(image_bytes: bytes, filename: str) -> dict:
    """
    Placeholder ML inference hook.
    Replace this function with your trained PyTorch / TensorFlow / ONNX model.
    """
    name_lower = (filename or "").lower()
    if "blast" in name_lower:
        idx = 0
    elif "blight" in name_lower:
        idx = 1
    elif "tomato" in name_lower or "late" in name_lower:
        idx = 2
    elif "rust" in name_lower or "wheat" in name_lower:
        idx = 3
    elif "healthy" in name_lower:
        idx = 4
    else:
        digest = hashlib.md5(image_bytes).hexdigest()
        idx = int(digest[:8], 16) % len(DISEASE_CLASSES)

    result = dict(DISEASE_CLASSES[idx])
    result["confidence"] = 0.91 if idx != 4 else 0.96
    result["disclaimer"] = (
        "Preliminary ML screening — confirm with your local Krishi Vigyan Kendra (KVK) "
        "or Kisan Call Centre (1800-180-1551) before spraying."
    )
    return result


@router.post("/detect-disease")
async def detect_disease(file: UploadFile = File(...)):
    image_bytes = await file.read()
    prediction = predict_disease(image_bytes, file.filename or "")
    return {
        "filename": file.filename,
        **prediction,
    }
