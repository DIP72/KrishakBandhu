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


_DISEASE_I18N = {
    "not_sure": {
        "en-IN": ("Uncertain", "Do not spray based on this screen alone. Show the leaf to your local KVK or call Kisan Call Centre (1800-180-1551).", "Monitor nearby plants and take a clear daylight close-up of both leaf top and underside for an expert."),
        "or-IN": ("ଅନିଶ୍ଚିତ", "କେବଳ ଏହି ସ୍କ୍ରିନ୍ ଦେଖି କୌଣସି ଔଷଧ ସିଞ୍ଚନ କରନ୍ତୁ ନାହିଁ। ସ୍ଥାନୀୟ KVK କିମ୍ବା କିଷାନ କଲ୍ ସେଣ୍ଟର (1800-180-1551) ସହ ଯୋଗାଯୋଗ କରନ୍ତୁ।", "ନିକଟସ୍ଥ ଗଛଗୁଡ଼ିକୁ ଯାଞ୍ଚ କରନ୍ତୁ ଏବଂ ବିଶେଷଜ୍ଞଙ୍କ ପାଇଁ ସଫା ଆଲୋକରେ ପତ୍ରର ଫଟୋ ନିଅନ୍ତୁ।"),
        "bn-IN": ("অনিশ্চিত", "শুধুমাত্র এই স্ক্রিন দেখে কোনো ওষুধ স্প্রে করবেন না। স্থানীয় KVK বা কিষাণ কল সেন্টার (1800-180-1551)-এ যোগাযোগ করুন।", "আশেপাশের গাছ পরীক্ষা করুন এবং বিশেষজ্ঞের জন্য পরিষ্কার আলোয় পাতার ছবি তুলুন।"),
        "hi-IN": ("अनिश्चित", "केवल इस स्क्रीन के आधार पर छिड़काव न करें। अपने स्थानीय KVK या किसान कॉल सेंटर (1800-180-1551) से संपर्क करें।", "आस-पास के पौधों की जांच करें और विशेषज्ञ के लिए दिन की रोशनी में साफ फोटो लें।"),
        "te-IN": ("అనిశ్చితం", "ఈ స్క్రీన్ ఆధారంగా మాత్రమే పిచికారీ చేయవద్దు. స్థానిక KVK లేదా కిసాన్ కాల్ సెంటర్ (1800-180-1551) ను సంప్రదించండి.", "చుట్టుపక్కల మొక్కలను గమనించి పగటి వెలుతురులో స్పష్టమైన ఫోటో తీయండి."),
        "mr-IN": ("अनिश्चित", "केवळ या स्क्रीनवर आधारित फवारणी करू नका. स्थानिक KVK किंवा किसान कॉल सेंटर (1800-180-1551) शी संपर्क साधा.", "जवळच्या झाडांची तपासणी करा आणि तज्ञांसाठी दिवसाच्या प्रकाशात पानाचा स्पष्ट फोटो घ्या."),
    },
    "healthy": {
        "en-IN": ("Low", "No immediate treatment suggested, but confirm manually if you still see spots or curling.", "Continue regular irrigation and weekly leaf checks."),
        "or-IN": ("କମ୍", "ତୁରନ୍ତ କୌଣସି ଚିକିତ୍ସା ଦରକାର ନାହିଁ, କିନ୍ତୁ ଦାଗ କିମ୍ବା ମୋଡ଼ି ହେବା ଦେଖିଲେ ଯାଞ୍ଚ କରନ୍ତୁ।", "ନିୟମିତ ଜଳସେଚନ ଓ ସାପ୍ତାହିକ ପତ୍ର ପରୀକ୍ଷା ଜାରି ରଖନ୍ତୁ।"),
        "bn-IN": ("কম", "তাৎক্ষণিক কোনো চিকিৎসার প্রয়োজন নেই, তবে দাগ বা কুঁকড়ানো দেখলে যাচাই করুন।", "নিয়মিত সেচ এবং সাপ্তাহিক পাতা পরীক্ষা চালিয়ে যান।"),
        "hi-IN": ("कम", "तुरंत किसी उपचार की आवश्यकता नहीं है, लेकिन धब्बे या मुड़ना दिखे तो जांच करें।", "नियमित सिंचाई और साप्ताहिक पत्ती जांच जारी रखें।"),
        "te-IN": ("తక్కువ", "వెంటనే చికిత్స అవసరం లేదు, కానీ మచ్చలు కనిపిస్తే తనిఖీ చేయండి.", "క్రమం తప్పకుండా నీరు పెట్టడం మరియు వారపు ఆకు తనిఖీలు కొనసాగించండి."),
        "mr-IN": ("कमी", "तात्काळ उपचारांची गरज नाही, परंतु ठिपके दिसल्यास तपासणी करा.", "नियमित पाणी देणे आणि साप्ताहिक पान तपासणी सुरू ठेवा."),
    },
    "powdery": {
        "en-IN": ("Possible Medium", "Remove heavily coated leaves and confirm fungicide choice with your local KVK / Agriculture Officer (follow label; no guessed doses).", "Improve air circulation and avoid overhead watering."),
        "or-IN": ("ସମ୍ଭାବ୍ୟ ମଧ୍ୟମ", "ଅଧିକ ଆକ୍ରାନ୍ତ ପତ୍ର ବାହାର କରନ୍ତୁ ଏବଂ ସ୍ଥାନୀୟ KVK / କୃଷି ଅଧିକାରୀଙ୍କ ସହ କବକନାଶକ ବିଷୟରେ ପରାମର୍ଶ କରନ୍ତୁ।", "ବାୟୁ ଚଳାଚଳ ବଢ଼ାନ୍ତୁ ଏବଂ ଉପରୁ ପାଣି ଦେବା ଏଡ଼ାନ୍ତୁ।"),
        "bn-IN": ("সম্ভাব্য মাঝারি", "বেশি আক্রান্ত পাতা সরিয়ে ফেলুন এবং স্থানীয় KVK / কৃষি আধিকারিকের সাথে ছত্রাকনাশক নিয়ে পরামর্শ করুন।", "বাতাস চলাচল বাড়ান এবং উপর থেকে জল দেওয়া এড়িয়ে চলুন।"),
        "hi-IN": ("संभावित मध्यम", "अधिक प्रभावित पत्तियों को हटा दें और स्थानीय KVK / कृषि अधिकारी से फफूंदनाशी की पुष्टि करें।", "हवा का प्रवाह बढ़ाएं और ऊपर से सिंचाई से बचें।"),
        "te-IN": ("సాధ్యమైన మధ్యస్థం", "ఎక్కువగా సోకిన ఆకులను తొలగించి, స్థానిక KVK అధికారిని సంప్రదించండి.", "గాలి ప్రసరణను మెరుగుపరచండి మరియు పైనుంచి నీరు పోయడం తగ్గించండి."),
        "mr-IN": ("संभाव्य मध्यम", "जास्त बाधित पाने काढून टाका आणि स्थानिक KVK / कृषी अधिकाऱ्यांचा सल्ला घ्या.", "हवा खेळती ठेवा आणि वरून पाणी देणे टाळा."),
    },
    "bacterial": {
        "en-IN": ("Possible High", "Remove severely affected leaves/twigs and confirm bactericide/copper spray with your Agriculture Officer.", "Use disease-free planting material and sanitize pruning tools."),
        "or-IN": ("ସମ୍ଭାବ୍ୟ ଅଧିକ", "ଅଧିକ ଆକ୍ରାନ୍ତ ପତ୍ର ଓ ଡାଳ କାଟି ଦିଅନ୍ତୁ ଏବଂ କୃଷି ଅଧିକାରୀଙ୍କ ସହ କପର୍ ସ୍ପ୍ରେ ବିଷୟରେ ପରାମର୍ଶ କରନ୍ତୁ।", "ରୋଗମୁକ୍ତ ଚାରା ବ୍ୟବହାର କରନ୍ତୁ ଏବଂ କାଟିବା ଯନ୍ତ୍ର ସଫା ରଖନ୍ତୁ।"),
        "bn-IN": ("সম্ভাব্য বেশি", "বেশি আক্রান্ত পাতা ও ডাল কেটে ফেলুন এবং কৃষি আধিকারিকের সাথে কপার স্প্রে নিয়ে পরামর্শ করুন।", "রোগমুক্ত চারা ব্যবহার করুন এবং ছাঁটাইয়ের যন্ত্র পরিষ্কার রাখুন।"),
        "hi-IN": ("संभावित अधिक", "गंभीर रूप से प्रभावित पत्तियां/टहनियां हटा दें और कृषि अधिकारी से कॉपर स्प्रे की पुष्टि करें।", "रोग-मुक्त पौध का उपयोग करें और छंटाई के औजार साफ रखें।"),
        "te-IN": ("సాధ్యమైన ఎక్కువ", "బాగా సోకిన ఆకులను తొలగించి, వ్యవసాయ అధికారితో కాపర్ స్ప్రే గురించి సంప్రదించండి.", "వ్యాధి లేని విత్తనాలను వాడండి మరియు పనిముట్లను శుభ్రంగా ఉంచండి."),
        "mr-IN": ("संभाव्य जास्त", "जास्त बाधित पाने काढून टाका आणि कृषी अधिकाऱ्यांकडून कॉपर फवारणीची खात्री करा.", "रोगमुक्त बियाणे वापरा आणि छाटणीची साधने स्वच्छ ठेवा."),
    },
    "curl": {
        "en-IN": ("Possible High", "Inspect leaf undersides for whiteflies/aphids/mites and consult KVK before spraying.", "Use yellow sticky traps and clean seedlings."),
        "or-IN": ("ସମ୍ଭାବ୍ୟ ଅଧିକ", "ପତ୍ର ତଳେ ଧଳା ମାଛି କିମ୍ବା ଜଉପୋକ ଯାଞ୍ଚ କରନ୍ତୁ ଏବଂ ସ୍ପ୍ରେ ପୂର୍ବରୁ KVK ସହ ପରାମର୍ଶ କରନ୍ତୁ।", "ହଳଦିଆ ଅଠା ଯନ୍ତା ଏବଂ ସୁସ୍ଥ ଚାରା ବ୍ୟବହାର କରନ୍ତୁ।"),
        "bn-IN": ("সম্ভাব্য বেশি", "পাতার নিচে সাদা মাছি বা জাবপোকা পরীক্ষা করুন এবং স্প্রে করার আগে KVK-র পরামর্শ নিন।", "হলুদ আঠালো ফাঁদ এবং সুস্থ চারা ব্যবহার করুন।"),
        "hi-IN": ("संभावित अधिक", "पत्ती के नीचे सफेद मक्खी या माहू की जांच करें और छिड़काव से पहले KVK से सलाह लें।", "पीले चिपचिपे ट्रैप और स्वस्थ पौध का उपयोग करें।"),
        "te-IN": ("సాధ్యమైన ఎక్కువ", "ఆకుల కింద తెల్లదోమ లేదా పేనుబంక ఉందేమో చూసి KVK ని సంప్రదించండి.", "పసుపు జిగురు అట్టలు మరియు శుభ్రమైన మొక్కలను వాడండి."),
        "mr-IN": ("संभाव्य जास्त", "पानांच्या खाली पांढरी माशी किंवा मावा तपासा आणि फवारणीपूर्वी KVK चा सल्ला घ्या.", "पिवळे चिकट सापळे आणि निरोगी रोपे वापरा."),
    },
    "blight": {
        "en-IN": ("Possible High", "Prune affected leaves, avoid overhead watering, and confirm the right fungicide with your local KVK / Agriculture Officer.", "Ensure proper plant spacing, air circulation, and crop rotation."),
        "or-IN": ("ସମ୍ଭାବ୍ୟ ଅଧିକ", "ଆକ୍ରାନ୍ତ ପତ୍ର କାଟି ଦିଅନ୍ତୁ, ଉପରୁ ପାଣି ଦେବା ବନ୍ଦ କରନ୍ତୁ ଏବଂ KVK / କୃଷି ଅଧିକାରୀଙ୍କ ସହ ପରାମର୍ଶ କରନ୍ତୁ।", "ଗଛ ମଧ୍ୟରେ ସଠିକ୍ ଦୂରତା, ବାୟୁ ଚଳାଚଳ ଓ ଫସଲ ପର୍ଯ୍ୟାୟ ବଜାୟ ରଖନ୍ତୁ।"),
        "bn-IN": ("সম্ভাব্য বেশি", "আক্রান্ত পাতা ছেঁটে ফেলুন, উপর থেকে জল দেওয়া এড়িয়ে চলুন এবং KVK / কৃষি আধিকারিকের পরামর্শ নিন।", "গাছের সঠিক দূরত্ব, বাতাস চলাচল ও শস্য পর্যায়ক্রম বজায় রাখুন।"),
        "hi-IN": ("संभावित अधिक", "प्रभावित पत्तियों को हटा दें, ऊपर से सिंचाई से बचें और स्थानीय KVK / कृषि अधिकारी से सलाह लें।", "पौधों के बीच उचित दूरी, हवा का प्रवाह और फसल चक्र बनाए रखें।"),
        "te-IN": ("సాధ్యమైన ఎక్కువ", "సోకిన ఆకులను కత్తిరించి, సరైన మందు కోసం స్థానిక KVK అధికారిని సంప్రదించండి.", "మొక్కల మధ్య సరైన దూరం, గాలి ప్రసరణ మరియు పంట మార్పిడి పాటించండి."),
        "mr-IN": ("संभाव्य जास्त", "बाधित पाने काढून टाका, वरून पाणी देणे टाळा आणि स्थानिक KVK चा सल्ला घ्या.", "झाडांमध्ये योग्य अंतर, हवा खेळती ठेवा आणि पीक फेरपालट करा."),
    },
}

_NOTICE_I18N = {
    "match": {
        "en-IN": "Preliminary match only — confirm with your local KVK or Kisan Call Centre (1800-180-1551) before spraying.",
        "or-IN": "ଏହା ପ୍ରାଥମିକ ସୂଚନା ମାତ୍ର — କୌଣସି ଔଷଧ ସିଞ୍ଚନ ପୂର୍ବରୁ ସ୍ଥାନୀୟ KVK କିମ୍ବା କିଷାନ କଲ୍ ସେଣ୍ଟର (1800-180-1551) ସହ ପରାମର୍ଶ କରନ୍ତୁ।",
        "bn-IN": "এটি প্রাথমিক অনুমান মাত্র — স্প্রে করার আগে স্থানীয় KVK বা কিষাণ কল সেন্টার (1800-180-1551)-এ যাচাই করুন।",
        "hi-IN": "यह प्रारंभिक मिलान है — छिड़काव से पहले अपने स्थानीय KVK या किसान कॉल सेंटर (1800-180-1551) से पुष्टि करें।",
        "te-IN": "ఇది ప్రాథమిక అంచనా మాత్రమే — పిచికారీ చేసే ముందు స్థానిక KVK లేదా కిసాన్ కాల్ సెంటర్ (1800-180-1551) ను సంప్రదించండి.",
        "mr-IN": "ही प्राथमिक तपासणी आहे — फवारणीपूर्वी स्थानिक KVK किंवा किसान कॉल सेंटर (1800-180-1551) कडून खात्री करा.",
    },
    "low": {
        "en-IN": "Phone photos often differ from lab datasets. This match has low certainty — please call the Kisan Call Centre (1800-180-1551) or confirm with an expert.",
        "or-IN": "ଫୋନ୍ ଫଟୋରେ ସଠିକତା କମ୍ ରହିପାରେ। ଦୟାକରି କିଷାନ କଲ୍ ସେଣ୍ଟର (1800-180-1551) କିମ୍ବା କୃଷି ବିଶେଷଜ୍ଞଙ୍କ ସହ ଯୋଗାଯୋଗ କରନ୍ତୁ।",
        "bn-IN": "ফোনের ছবির কারণে নিশ্চিততা কম হতে পারে — অনুগ্রহ করে কিষাণ কল সেন্টার (1800-180-1551) বা কৃষি বিশেষজ্ঞের সাথে কথা বলুন।",
        "hi-IN": "फ़ोन की तस्वीर में स्पष्टता कम हो सकती है — कृपया किसान कॉल सेंटर (1800-180-1551) पर कॉल करें या विशेषज्ञ से पुष्टि करें।",
        "te-IN": "ఫోన్ ఫోటో వల్ల ఖచ్చితత్వం తక్కువగా ఉంది — దయచేసి కిసాన్ కాల్ సెంటర్ (1800-180-1551) కు కాల్ చేయండి.",
        "mr-IN": "फोन फोटोमुळे अचूकता कमी आहे — कृपया किसान कॉल सेंटर (1800-180-1551) वर कॉल करा किंवा तज्ञांचा सल्ला घ्या.",
    },
    "unverified": {
        "en-IN": "This tree/plant isn't one I know well — please call the Kisan Call Centre (1800-180-1551) or show the leaf to your local KVK. Do not skip treatment based on this screen.",
        "or-IN": "ଏହି ଗଛ/ଫସଲ ବିଷୟରେ ମୋର ସଠିକ୍ ତଥ୍ୟ ନାହିଁ — ଦୟାକରି କିଷାନ କଲ୍ ସେଣ୍ଟର (1800-180-1551) କିମ୍ବା ସ୍ଥାନୀୟ KVK କୁ ଦେଖାନ୍ତୁ।",
        "bn-IN": "এই গাছ/ফসল সম্পর্কে আমার নিশ্চিত তথ্য নেই — অনুগ্রহ করে কিষাণ কল সেন্টার (1800-180-1551) বা স্থানীয় KVK-তে পাতাটি দেখান।",
        "hi-IN": "इस पौधे/फसल की मेरे पास पक्की जानकारी नहीं है — कृपया किसान कॉल सेंटर (1800-180-1551) या स्थानीय KVK को दिखाएं।",
        "te-IN": "ఈ మొక్క గురించి నాకు పూర్తి సమాచారం లేదు — దయచేసి కిసాన్ కాల్ సెంటర్ (1800-180-1551) లేదా KVK ని సంప్రదించండి.",
        "mr-IN": "या झाडाची/पिकाची माझ्याकडे अचूक माहिती नाही — कृपया किसान कॉल सेंटर (1800-180-1551) किंवा KVK ला दाखवा.",
    },
}

_CONF_LABELS = {
    "high": {"en-IN": "Possible Match", "or-IN": "ସମ୍ଭାବ୍ୟ ମେଳ", "bn-IN": "সম্ভাব্য মিল", "hi-IN": "संभावित मिलान", "te-IN": "సాధ్యమైన సరిపోలిక", "mr-IN": "संभाव्य जुळणी"},
    "low": {"en-IN": "Low Certainty", "or-IN": "କମ୍ ନିଶ୍ଚିତତା", "bn-IN": "কম নিশ্চিততা", "hi-IN": "कम निश्चितता", "te-IN": "తక్కువ ఖచ్చితత్వం", "mr-IN": "कमी खात्री"},
    "unverified": {"en-IN": "Unverified Crop", "or-IN": "ଅଯାଚିତ ଫସଲ", "bn-IN": "অযাচাইকৃত ফসল", "hi-IN": "असत्यापित फसल", "te-IN": "ధృవీకరించని పంట", "mr-IN": "असत्यापित पीक"},
}


def _guidance_for_condition(disease: str, known_well: bool, language: str = "en-IN") -> tuple[str, str, str]:
    lang = language if language in _NOTICE_I18N["match"] else "en-IN"
    if not known_well:
        return _DISEASE_I18N["not_sure"].get(lang, _DISEASE_I18N["not_sure"]["en-IN"])
    d = disease.lower()
    if "healthy" in d:
        key = "healthy"
    elif "powdery" in d or "mildew" in d:
        key = "powdery"
    elif "bacterial" in d or "greening" in d:
        key = "bacterial"
    elif "curl" in d or "virus" in d or "mosaic" in d or "mite" in d:
        key = "curl"
    else:
        key = "blight"
    return _DISEASE_I18N[key].get(lang, _DISEASE_I18N[key]["en-IN"])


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
        lang = language if language in _NOTICE_I18N["match"] else "en-IN"
        primary_condition = f"Possible: {k_cond}" if known_well else f"Possible (low certainty): {k_cond}"
        helpline_notice = _NOTICE_I18N["match"][lang] if known_well else _NOTICE_I18N["low"][lang]
        severity, treatment, prevention = _guidance_for_condition(primary_condition, known_well, lang)
        conf_pct = round(k_prob, 3)
        conf_label = f"{_CONF_LABELS['high'][lang]} ({round(k_prob * 100)}%)" if known_well else f"{_CONF_LABELS['low'][lang]} ({round(k_prob * 100)}%)"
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

    lang = language if language in _NOTICE_I18N["match"] else "en-IN"
    if known_well:
        honest_conf = round(pv_top1_prob, 3)
        conf_label = f"{_CONF_LABELS['high'][lang]} ({round(honest_conf * 100)}%)"
        primary_condition = f"{_CONF_LABELS['high'][lang]}: {pv_top1_label}"
        top_two = [
            {"label": f"#1: {pv_top1_label}"},
            {"label": f"#2: {pv_top2_label}"},
        ]
        helpline_notice = _NOTICE_I18N["match"][lang]
    elif in_pv_classes:
        honest_conf = round(max(pv_top1_prob, detected_plant_conf), 3)
        conf_label = f"{_CONF_LABELS['low'][lang]} ({round(honest_conf * 100)}%)"
        primary_condition = f"{_CONF_LABELS['low'][lang]}: {pv_top1_label or clip_cond}"
        alt_label = pv_top2_label or (f"{second_plant} — {second_cond}" if second_plant else clip_cond)
        top_two = [
            {"label": f"#1: {pv_top1_label or clip_cond}"},
            {"label": f"#2: {alt_label}"},
        ]
        helpline_notice = _NOTICE_I18N["low"][lang]
    else:
        honest_conf = round(detected_plant_conf, 3)
        conf_label = f"{_CONF_LABELS['low'][lang]} ({round(honest_conf * 100)}%) — {_CONF_LABELS['unverified'][lang]}"
        primary_condition = f"{_CONF_LABELS['low'][lang]}: {clip_cond} ({_CONF_LABELS['unverified'][lang]})"
        top_two = [
            {"label": f"#1: {plant} — {clip_cond}"},
            {"label": f"#2: {second_plant or plant} — {second_cond or clip_cond}"},
        ]
        helpline_notice = _NOTICE_I18N["unverified"][lang]

    severity, treatment, prevention = _guidance_for_condition(pv_top1_label or clip_cond, known_well, lang)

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
