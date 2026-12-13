# pip install fastapi uvicorn python-multipart anthropic pillow
# export ANTHROPIC_API_KEY=your_key ; uvicorn app:app
# Needs tensorflow, best_model.keras and class_names.json in this folder.
import base64, io, json, os
import anthropic
from PIL import Image, ImageOps
from fastapi import FastAPI, UploadFile, Form, HTTPException
from fastapi.responses import FileResponse

client = anthropic.Anthropic()
app = FastAPI()
import threading
import numpy as np, tensorflow as tf

MAX_BYTES = 8 * 1024 * 1024
Image.MAX_IMAGE_PIXELS = 25_000_000
CONF = float(os.getenv("CONF", "0.70"))
BLUR_MIN = float(os.getenv("BLUR_MIN", "30"))
STRICT = os.getenv("STRICT") == "1"   # 1 = hide advice until an expert verifies it

model = tf.keras.models.load_model("best_model.keras")
classes = json.load(open("class_names.json"))
if model.output_shape[-1] != len(classes) or len(set(classes)) != len(classes) \
        or not all("___" in c for c in classes):
    raise RuntimeError("class_names.json does not match the model")
PLANTS = sorted({c.split("___")[0] for c in classes})
T = json.load(open("calibration.json"))["temperature"] if os.path.exists("calibration.json") else 1.0
DB, db_lock = "knowledge.json", threading.Lock()

LANGS = {"English": "English", "Odia": "ଓଡ଼ିଆ", "Hindi": "हिन्दी", "Bengali": "বাংলা",
         "Telugu": "తెలుగు", "Tamil": "தமிழ்", "Marathi": "मराठी", "Urdu": "اردو",
         "Santali": "ᱥᱟᱱᱛᱟᱲᱤ"}
UI = {"title": "Check your crop leaf", "choose": "Take or choose a clear photo of one leaf",
      "wait": "Checking the leaf…", "fail": "Something went wrong. Please try again.",
      "type": "Type", "confidence": "Confidence", "causes": "Causes",
      "ai_only": "Identified by AI from the photo",
      "bad_file": "Please upload a JPG or PNG photo.", "small": "The photo is too small.",
      "light": "The photo is too dark or too bright.", "blurry": "The photo is blurry. Please retake it.", "symptoms": "Symptoms",
      "solution": "Solution", "prevention": "Prevention",
      "large": "The photo file is too large.", "not_leaf": "Please upload a photo of a plant leaf.",
      "unsure": "I am not sure. Retake the photo or ask your KVK before treating.",
      "unverified": "This advice has not yet been checked by an agriculture expert.",
      "note": "This is AI advice. Before spraying, confirm with your KVK or call the Kisan Call Centre on 1800-180-1551."}
cache = {"English": UI}

@app.get("/languages")
def languages():
    return LANGS

@app.get("/ui")
def ui(lang: str = "English"):
    if lang not in LANGS:
        lang = "English"
    if lang not in cache:
        try:
            msg = client.messages.create(model="claude-sonnet-5-5", max_tokens=2000, messages=[{
                "role": "user", "content": f"Translate the values of this JSON into simple {lang} for farmers. "
                "Keep keys and phone numbers unchanged. Reply with JSON only.\n" + json.dumps(UI)}])
            text = "".join(b.text for b in msg.content if b.type == "text")
            cache[lang] = {**UI, **json.loads(text[text.index("{"):text.rindex("}") + 1])}
        except Exception as e:
            print("Translation failed:", e)
            return UI
    return cache[lang]

@app.get("/")
def home():
    return FileResponse("index.html")

FIELDS = ["plant", "disease", "type", "symptoms", "causes", "treatment", "prevention"]
RULES = ("Reply with only a JSON object with these string keys: " + ", ".join(FIELDS) + ". "
         "Do not give chemical doses; say to follow the label and ask the local KVK.")

def ask(content, keys, model_id="claude-sonnet-5-5"):
    msg = client.messages.create(model=model_id, max_tokens=4000,
                                 messages=[{"role": "user", "content": content}])
    text = "".join(b.text for b in msg.content if b.type == "text")
    data = json.loads(text[text.index("{"):text.rindex("}") + 1])
    if not all(isinstance(data.get(k), str) for k in keys):
        raise ValueError("reply is missing fields")
    return {k: data[k] for k in keys}

def preprocess(upload):
    raw = upload.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise HTTPException(413, "large")
    try:
        img = ImageOps.exif_transpose(Image.open(io.BytesIO(raw))).convert("RGB")
    except Exception:
        raise HTTPException(400, "bad_file")
    if min(img.size) < 224:
        raise HTTPException(400, "small")
    g = np.array(img.convert("L").resize((256, 256)), dtype="float32")
    if not 40 <= g.mean() <= 220:
        raise HTTPException(400, "light")
    lap = g[:-2, 1:-1] + g[2:, 1:-1] + g[1:-1, :-2] + g[1:-1, 2:] - 4 * g[1:-1, 1:-1]
    if lap.var() < BLUR_MIN:
        raise HTTPException(400, "blurry")
    return img

def classify(img):
    # Same resize as image_dataset_from_directory in training; values stay 0-255
    x = tf.image.resize(np.array(img), model.input_shape[1:3], method="bilinear")
    p = np.asarray(model(x[None], training=False))[0]
    z = np.log(p + 1e-9) / T            # temperature scaling
    p = np.exp(z - z.max()); p /= p.sum()
    return classes[int(p.argmax())], float(p.max())

def lookup(label, lang):
    key = f"{label}|{lang}"
    with db_lock:   # one server process only
        db = json.load(open(DB, encoding="utf-8")) if os.path.exists(DB) else {}
        if key not in db:
            db[key] = {**ask(f"Crop diagnosis label: {label} (Plant___Disease). Information for farmers "
                             f"in Odisha, values written in {lang}. {RULES}", FIELDS),
                       "verified": False, "source": ""}
            with open(DB + ".tmp", "w", encoding="utf-8") as out:
                json.dump(db, out, ensure_ascii=False, indent=1)
            os.replace(DB + ".tmp", DB)
        return dict(db[key])

def finish(result):
    result["verified"] = result.get("verified") is True and bool(result.get("source"))
    if STRICT and not result["verified"]:
        result["treatment"] = result["prevention"] = ""
    return result

@app.post("/predict")
def predict(file: UploadFile, lang: str = Form("English")):
    if lang not in LANGS:
        lang = "English"
    img = preprocess(file.file)
    try:
        small = img.copy(); small.thumbnail((1200, 1200))
        buf = io.BytesIO(); small.save(buf, "JPEG", quality=85)
        photo = {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg",
                                             "data": base64.b64encode(buf.getvalue()).decode()}}
        gate = ask([photo, {"type": "text", "text": "Reply with only JSON: {\"leaf\": \"yes\" or \"no\" (is this "
                    f"a plant leaf?), \"plant\": one of {PLANTS} or \"other\"}}"}],
                   ["leaf", "plant"], "claude-haiku-5-5")
        if gate["leaf"] != "yes":
            raise HTTPException(400, "not_leaf")
        label, confidence = classify(img)
        if confidence >= CONF and gate["plant"] == label.split("___")[0]:
            return finish({**lookup(label, lang), "confidence": confidence})
        out = ask([photo, {"type": "text", "text": f"Identify the plant and disease for a farmer in Odisha, values "
                  f"in {lang}. {RULES} Also add key certainty: high, medium or low (in English)."}],
                  FIELDS + ["certainty"])
        out["confidence"] = None
        out["unsure"] = out["certainty"] not in ("high", "medium")
        if out["unsure"]:
            out["treatment"] = out["prevention"] = ""
        return finish(out)
    except HTTPException:
        raise
    except Exception as e:
        print("Diagnosis failed:", e)
        raise HTTPException(502, "fail")
