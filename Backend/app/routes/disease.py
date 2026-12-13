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


_LOCALIZED_GUIDANCE = {
    "healthy": {
        "en-IN": ("Healthy Leaf (No Disease)", "Low", "No pesticide needed. Continue regular irrigation and balanced nutrition.", "Keep monitoring leaves weekly for early signs of spots or pests."),
        "bn-IN": ("সুস্থ পাতা (কোনো রোগ নেই)", "কম", "কোনো কীটনাশকের প্রয়োজন নেই। নিয়মিত সেচ ও সুষম সার চালিয়ে যান।", "দাগ বা পোকার প্রাথমিক লক্ষণের জন্য প্রতি সপ্তাহে পাতা পরীক্ষা করুন।"),
        "or-IN": ("ସୁସ୍ଥ ପତ୍ର (କୌଣସି ରୋଗ ନାହିଁ)", "କମ୍", "କୌଣସି କୀଟନାଶକ ଦରକାର ନାହିଁ। ନିୟମିତ ଜଳସେଚନ ଓ ସନ୍ତୁଳିତ ସାର ଜାରି ରଖନ୍ତୁ।", "ଦାଗ କିମ୍ବା ପୋକର ପ୍ରାଥମିକ ଲକ୍ଷଣ ପାଇଁ ପ୍ରତି ସପ୍ତାହରେ ପତ୍ର ଯାଞ୍ଚ କରନ୍ତୁ।"),
        "hi-IN": ("स्वस्थ पत्ती (कोई रोग नहीं)", "कम", "किसी कीटनाशक की आवश्यकता नहीं है। नियमित सिंचाई और संतुलित पोषण जारी रखें।", "धब्बों या कीटों के शुरुआती लक्षणों के लिए हर सप्ताह पत्तियों की जांच करते रहें।"),
        "te-IN": ("ఆరోగ్యకరమైన ఆకు (వ్యాధి లేదు)", "తక్కువ", "పురుగుమందు అవసరం లేదు. సాధారణ నీటిపారుదల మరియు సమతుల్య పోషణ కొనసాగించండి.", "మచ్చలు లేదా తెగుళ్ల కోసం ప్రతి వారం ఆకులను గమనించండి."),
        "mr-IN": ("निरोगी पान (कोणताही रोग नाही)", "कमी", "कीटकनाशकाची गरज नाही. नियमित पाणी व संतुलित खत देणे सुरू ठेवा.", "ठिपके किंवा किडींच्या लक्षणांसाठी दर आठवड्याला पाने तपासा."),
    },
    "powdery": {
        "en-IN": ("Powdery Mildew", "Medium", "Remove heavily coated leaves and consult your Agriculture Officer for Wettable Sulphur or approved fungicide.", "Improve air circulation and avoid excessive shade or overhead watering."),
        "bn-IN": ("পাউডারি মিলডিউ (সাদা গুঁড়ো রোগ)", "মাঝারি", "বেশি আক্রান্ত পাতা সরিয়ে ফেলুন এবং ওয়েটেবল সালফার বা অনুমোদিত ছত্রাকনাশকের জন্য কৃষি আধিকারিকের পরামর্শ নিন।", "বাতাস চলাচল বাড়ান এবং অতিরিক্ত ছায়া বা উপর থেকে জল দেওয়া এড়িয়ে চলুন।"),
        "or-IN": ("ପାଉଡରି ମିଲଡିଉ (ଧଳା ଗୁଣ୍ଡ ରୋଗ)", "ମଧ୍ୟମ", "ଅଧିକ ଆକ୍ରାନ୍ତ ପତ୍ର ବାହାର କରିଦିଅନ୍ତୁ ଏବଂ ୱେଟେବଲ୍ ସଲଫର୍ କିମ୍ବା ଅନୁମୋଦିତ କବକନାଶକ ପାଇଁ କୃଷି ଅଧିକାରୀଙ୍କ ପରାମର୍ଶ ନିଅନ୍ତୁ।", "ବାୟୁ ଚଳାଚଳ ବଢ଼ାନ୍ତୁ ଏବଂ ଅତ୍ୟଧିକ ଛାଇ କିମ୍ବା ଉପରୁ ପାଣି ଦେବା ଏଡ଼ାନ୍ତୁ।"),
        "hi-IN": ("पाउडरी मिल्ड्यू (चूर्णिल आसिता)", "मध्यम", "अधिक प्रभावित पत्तियों को हटा दें और वेटेबल सल्फर या अनुमोदित फफूंदनाशी के लिए कृषि अधिकारी से सलाह लें।", "हवा का प्रवाह बढ़ाएं और अत्यधिक छाया या ऊपर से सिंचाई से बचें।"),
        "te-IN": ("బూడిద తెగులు (పౌడరీ మిల్డ్యూ)", "మధ్యస్థం", "ఎక్కువగా సోకిన ఆకులను తొలగించి, తడి సల్ఫర్ లేదా ఆమోదించిన శిలీంద్రనాశకం కోసం వ్యవసాయ అధికారిని సంప్రదించండి.", "గాలి ప్రసరణను మెరుగుపరచండి మరియు పైనుంచి నీరు పోయడం తగ్గించండి."),
        "mr-IN": ("भुरी रोग (पावडरी मिल्ड्यू)", "मध्यम", "जास्त बाधित पाने काढून टाका आणि गंधक किंवा शिफारस केलेल्या बुरशीनाशकासाठी कृषी अधिकाऱ्यांचा सल्ला घ्या.", "हवा खेळती ठेवा आणि वरून पाणी देणे टाळा."),
    },
    "bacterial": {
        "en-IN": ("Bacterial Leaf Spot / Blight", "High", "Remove severely infected leaves/twigs; consult your Agriculture Officer for approved bactericide/copper spray.", "Use disease-free certified planting material and sanitize pruning tools."),
        "bn-IN": ("ব্যাকটেরিয়াল পাতার দাগ / ব্লাইট", "বেশি", "বেশি আক্রান্ত পাতা ও ডাল কেটে ফেলুন; অনুমোদিত ব্যাকটেরিয়ানাশক বা কপার স্প্রের জন্য কৃষি আধিকারিকের পরামর্শ নিন।", "রোগমুক্ত সার্টিফায়েড চারা ব্যবহার করুন এবং ছাঁটাইয়ের যন্ত্র জীবাণুমুক্ত রাখুন।"),
        "or-IN": ("ବ୍ୟାକ୍ଟେରିଆଲ୍ ପତ୍ର ଦାଗ / ବ୍ଲାଇଟ୍", "ଅଧିକ", "ଅଧିକ ଆକ୍ରାନ୍ତ ପତ୍ର ଓ ଡାଳ କାଟି ଦିଅନ୍ତୁ; ଅନୁମୋଦିତ କପର୍ ସ୍ପ୍ରେ କିମ୍ବା ବ୍ୟାକ୍ଟେରିଆନାଶକ ପାଇଁ କୃଷି ଅଧିକାରୀଙ୍କ ପରାମର୍ଶ ନିଅନ୍ତୁ।", "ରୋଗମୁକ୍ତ ପ୍ରମାଣିତ ଚାରା ବ୍ୟବହାର କରନ୍ତୁ ଏବଂ କାଟିବା ଯନ୍ତ୍ର ସଫା ରଖନ୍ତୁ।"),
        "hi-IN": ("जीवाणु पत्ती धब्बा / झुलसा रोग", "अधिक", "गंभीर रूप से संक्रमित पत्तियां/टहनियां हटा दें; अनुमोदित कॉपर स्प्रे के लिए कृषि अधिकारी से संपर्क करें।", "रोग-मुक्त प्रमाणित बीज/पौध का उपयोग करें और छंटाई के औजार साफ रखें।"),
        "te-IN": ("బాక్టీరియల్ ఆకు మచ్చ / ఎండు తెగులు", "ఎక్కువ", "బాగా సోకిన ఆకులను తొలగించి, కాపర్ స్ప్రే లేదా మందుల కోసం వ్యవసాయ అధికారిని సంప్రదించండి.", "వ్యాధి లేని విత్తనాలను వాడండి మరియు పనిముట్లను శుభ్రంగా ఉంచండి."),
        "mr-IN": ("जिवाणूजन्य पानांवरील ठिपके / करपा", "जास्त", "जास्त बाधित पाने काढून टाका आणि कॉपर फवारणीसाठी कृषी अधिकाऱ्यांचा सल्ला घ्या.", "रोगमुक्त बियाणे वापरा आणि छाटणीची साधने स्वच्छ ठेवा."),
    },
    "curl": {
        "en-IN": ("Leaf Curl / Viral / Pest Stress", "High", "Inspect leaf undersides for aphids/whiteflies/mites; apply neem oil or consult KVK before spraying.", "Use yellow sticky traps, clean seedlings, and resistant varieties."),
        "bn-IN": ("পাতা কোঁকড়ানো / ভাইরাস / পোকার আক্রমণ", "বেশি", "পাতার নিচে সাদা মাছি বা জাবপোকা পরীক্ষা করুন; নিম তেল প্রয়োগ করুন বা স্প্রের আগে KVK-র পরামর্শ নিন।", "হলুদ আঠালো ফাঁদ, সুস্থ চারা এবং রোগ-প্রতিরোধী জাত ব্যবহার করুন।"),
        "or-IN": ("ପତ୍ର ମୋଡ଼ି ହେବା / ଭାଇରସ୍ / ପୋକ ଆକ୍ରମଣ", "ଅଧିକ", "ପତ୍ର ତଳେ ଧଳା ମାଛି କିମ୍ବା ଜଉପୋକ ଯାଞ୍ଚ କରନ୍ତୁ; ନିମ୍ବ ତେଲ ବ୍ୟବହାର କରନ୍ତୁ କିମ୍ବା KVK ର ପରାମର୍ଶ ନିଅନ୍ତୁ।", "ହଳଦିଆ ଅଠା ଯନ୍ତା, ସୁସ୍ଥ ଚାରା ଏବଂ ରୋଗ ପ୍ରତିରୋଧକ କିସମ ବ୍ୟବହାର କରନ୍ତୁ।"),
        "hi-IN": ("पत्ती मरोड़ / वायरस / कीट प्रकोप", "अधिक", "पत्ती के नीचे सफेद मक्खी या माहू की जांच करें; नीम का तेल लगाएं या KVK से सलाह लें।", "पीले चिपचिपे ट्रैप, स्वस्थ पौध और रोग-प्रतिरोधी किस्मों का उपयोग करें।"),
        "te-IN": ("ఆకు ముడత / వైరస్ / తెగులు", "ఎక్కువ", "ఆకుల కింద తెల్లదోమ లేదా పేనుబంక ఉందేమో చూడండి; వేప నూనె వాడండి లేదా KVK సలహా తీసుకోండి.", "పసుపు జిగురు అట్టలు మరియు వ్యాధి నిరోధక రకాలను వాడండి."),
        "mr-IN": ("पान मुरडणे / विषाणू / कीड प्रादुर्भाव", "जास्त", "पानांच्या खाली पांढरी माशी किंवा मावा तपासा; कडुलिंबाचे तेल वापरा किंवा KVK चा सल्ला घ्या.", "पिवळे चिकट सापळे आणि रोगप्रतिकारक वाण वापरा."),
    },
    "yellow": {
        "en-IN": ("Yellowing / Rust / Chlorosis", "Medium", "Check for nitrogen/iron deficiency or fungal rust; consult KVK / Agriculture Officer before applying nutrients or fungicide.", "Maintain balanced NPK + micronutrients and proper field drainage."),
        "bn-IN": ("পাতা হলুদ হওয়া / মরিচা রোগ / ক্লোরোসিস", "মাঝারি", "নাইট্রোজেন/আয়রনের ঘাটতি বা ছত্রাকজনিত মরিচা রোগ পরীক্ষা করুন; সার বা ওষুধ দেওয়ার আগে KVK-র পরামর্শ নিন।", "সুষম NPK ও অনুখাদ্য বজায় রাখুন এবং জমিতে জল নিকাশের ব্যবস্থা রাখুন।"),
        "or-IN": ("ପତ୍ର ହଳଦିଆ ହେବା / କଳଙ୍କି ରୋଗ", "ମଧ୍ୟମ", "ନାଇଟ୍ରୋଜେନ୍/ଆଇରନ୍ ଅଭାବ କିମ୍ବା କବକ ରୋଗ ଯାଞ୍ଚ କରନ୍ତୁ; ସାର କିମ୍ବା ଔଷଧ ଦେବା ପୂର୍ବରୁ KVK ର ପରାମର୍ଶ ନିଅନ୍ତୁ।", "ସନ୍ତୁଳିତ NPK ଓ ସୂକ୍ଷ୍ମ ପୋଷକ ତତ୍ତ୍ୱ ଦିଅନ୍ତୁ ଏବଂ ଜମିରେ ଜଳ ନିଷ୍କାସନ ଠିକ୍ ରଖନ୍ତୁ।"),
        "hi-IN": ("पीलापन / रतुआ रोग / क्लोरोसिस", "मध्यम", "नाइट्रोजन/आयरन की कमी या रतुआ रोग की जांच करें; पोषक तत्व या दवा डालने से पहले KVK से सलाह लें।", "संतुलित NPK और सूक्ष्म पोषक तत्व दें तथा खेत में जल निकासी ठीक रखें।"),
        "te-IN": ("ఆకు పసుపుపచ్చగా మారడం / తుప్పు తెగులు", "మధ్యస్థం", "నత్రజని/ఇనుము లోపం లేదా తుప్పు తెగులును తనిఖీ చేసి KVK అధికారిని సంప్రదించండి.", "సమతుల్య NPK మరియు సూక్ష్మపోషకాలను అందించి నీటి నిల్వ లేకుండా చూడండి."),
        "mr-IN": ("पाने पिवळी पडणे / तांबेरा रोग", "मध्यम", "नत्र/लोह कमतरता किंवा तांबेरा रोगाची तपासणी करा; खत किंवा बुरशीनाशक वापरण्यापूर्वी KVK चा सल्ला घ्या.", "संतुलित NPK व सूक्ष्म अन्नद्रव्ये द्या आणि पाण्याचा निचरा योग्य ठेवा."),
    },
    "blight": {
        "en-IN": ("Leaf Spot / Fungal Blight", "High", "Prune affected leaves, avoid overhead watering, and consult your local KVK / Agriculture Officer for the right fungicide.", "Ensure proper plant spacing, air circulation, crop rotation, and resistant varieties."),
        "bn-IN": ("পাতার দাগ / ছত্রাকজনিত ব্লাইট", "বেশি", "আক্রান্ত পাতা ছেঁটে ফেলুন, উপর থেকে জল দেওয়া এড়িয়ে চলুন এবং সঠিক ছত্রাকনাশকের জন্য KVK বা কৃষি আধিকারিকের পরামর্শ নিন।", "গাছের সঠিক দূরত্ব, বাতাস চলাচল ও শস্য পর্যায়ক্রম বজায় রাখুন।"),
        "or-IN": ("ପତ୍ର ଦାଗ / କବକଜନିତ ବ୍ଲାଇଟ୍", "ଅଧିକ", "ଆକ୍ରାନ୍ତ ପତ୍ର କାଟି ଦିଅନ୍ତୁ, ଉପରୁ ପାଣି ଦେବା ବନ୍ଦ କରନ୍ତୁ ଏବଂ ସଠିକ୍ କବକନାଶକ ପାଇଁ KVK କିମ୍ବା କୃଷି ଅଧିକାରୀଙ୍କ ପରାମର୍ଶ ନିଅନ୍ତୁ।", "ଗଛ ମଧ୍ୟରେ ସଠିକ୍ ଦୂରତା, ବାୟୁ ଚଳାଚଳ ଓ ଫସଲ ପର୍ଯ୍ୟାୟ ବଜାୟ ରଖନ୍ତୁ।"),
        "hi-IN": ("पत्ती धब्बा / फफूंद झुलसा रोग", "अधिक", "प्रभावित पत्तियों को हटा दें, ऊपर से सिंचाई से बचें और सही फफूंदनाशी के लिए KVK / कृषि अधिकारी से सलाह लें।", "पौधों के बीच उचित दूरी, हवा का प्रवाह और फसल चक्र बनाए रखें।"),
        "te-IN": ("ఆకు మచ్చ / శిలీంద్ర ఎండు తెగులు", "ఎక్కువ", "సోకిన ఆకులను కత్తిరించి, సరైన శిలీంద్రనాశకం కోసం స్థానిక KVK అధికారిని సంప్రదించండి.", "మొక్కల మధ్య సరైన దూరం, గాలి ప్రసరణ మరియు పంట మార్పిడి పాటించండి."),
        "mr-IN": ("पानांवरील ठिपके / बुरशीजन्य करपा", "जास्त", "बाधित पाने काढून टाका, वरून पाणी देणे टाळा आणि योग्य बुरशीनाशकासाठी KVK चा सल्ला घ्या.", "झाडांमध्ये योग्य अंतर, हवा खेळती ठेवा आणि पीक फेरपालट करा."),
    },
}

_LOCALIZED_DISCLAIMER = {
    "en-IN": "Preliminary AI plant & leaf screening — confirm with your local Krishi Vigyan Kendra (KVK) or Kisan Call Centre (1800-180-1551) before spraying.",
    "bn-IN": "এটি প্রাথমিক AI পাতা পরীক্ষা — স্প্রে করার আগে আপনার স্থানীয় কৃষি বিজ্ঞান কেন্দ্র (KVK) বা কিষাণ কল সেন্টার (1800-180-1551)-এ যাচাই করুন।",
    "or-IN": "ଏହା ପ୍ରାଥମିକ AI ପତ୍ର ପରୀକ୍ଷା — କୌଣସି ଔଷଧ ସିଞ୍ଚନ ପୂର୍ବରୁ ସ୍ଥାନୀୟ KVK କିମ୍ବା କିଷାନ କଲ୍ ସେଣ୍ଟର (1800-180-1551) ସହ ପରାମର୍ଶ କରନ୍ତୁ।",
    "hi-IN": "यह प्रारंभिक AI पत्ती जांच है — छिड़काव से पहले अपने स्थानीय कृषि विज्ञान केंद्र (KVK) या किसान कॉल सेंटर (1800-180-1551) से पुष्टि करें।",
    "te-IN": "ఇది ప్రాథమిక AI ఆకు పరీక్ష — మందులు పిచికారీ చేసే ముందు స్థానిక KVK లేదా కిసాన్ కాల్ సెంటర్ (1800-180-1551) ను సంప్రదించండి.",
    "mr-IN": "ही प्राथमिक AI पान तपासणी आहे — फवारणीपूर्वी तुमच्या स्थानिक KVK किंवा किसान कॉल सेंटर (1800-180-1551) कडून खात्री करा.",
}


def _guidance_for_condition(disease: str, is_healthy: bool, language: str = "en-IN") -> tuple[str, str, str, str]:
    lang = language if language in _LOCALIZED_DISCLAIMER else "en-IN"
    d = disease.lower()
    if is_healthy:
        key = "healthy"
    elif "powdery" in d or "mildew" in d:
        key = "powdery"
    elif "bacterial" in d or "greening" in d:
        key = "bacterial"
    elif "curl" in d or "virus" in d or "mosaic" in d or "pest" in d:
        key = "curl"
    elif "yellow" in d or "rust" in d or "chlorosis" in d:
        key = "yellow"
    else:
        key = "blight"
    loc_disease, severity, treatment, prevention = _LOCALIZED_GUIDANCE[key].get(lang, _LOCALIZED_GUIDANCE[key]["en-IN"])
    final_disease = loc_disease if lang != "en-IN" else disease
    return final_disease, severity, treatment, prevention


def predict_disease(
    image_bytes: bytes,
    filename: str,
    content_type: str | None = None,
    crop_hint: str = "auto",
    language: str = "en-IN",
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
        plant_probs = _softmax(plant_logits, temp=100.0)
        top_p_idx = np.argsort(plant_probs)[::-1][:3]
        detected_plant = _plant_names[int(top_p_idx[0])]
        plant_conf = round(float(plant_probs[int(top_p_idx[0])]), 3)
        top_predictions = [
            {"label": _plant_names[int(i)], "confidence": round(float(plant_probs[int(i)]), 3)}
            for i in top_p_idx
        ]

        cond_logits = _cond_vecs @ img_vec
        cond_probs = _softmax(cond_logits, temp=100.0)
        best_c_idx = int(np.argmax(cond_probs))
        clip_disease = _cond_names[best_c_idx]
        clip_disease_conf = round(float(cond_probs[best_c_idx]), 3)
    else:
        plant_conf = 0.5

    # Stage 2: Check PlantVillage 38-class model (with center-zoom & direct-224x224 passes for real-world photos)
    pv_label = ""
    pv_conf = 0.0
    pv_top_predictions = []
    if _pv_session is not None and _pv_id2label:
        crops_to_try = [img]
        w, h = img.size
        if min(w, h) >= 120:
            cw, ch = int(w * 0.75), int(h * 0.75)
            left, top = (w - cw) // 2, (h - ch) // 2
            crops_to_try.append(img.crop((left, top, left + cw, top + ch)))

        best_probs = None
        for idx, candidate_img in enumerate(crops_to_try):
            pv_tensor = _preprocess(candidate_img, shortest_edge=256, mean=(0.5, 0.5, 0.5), std=(0.5, 0.5, 0.5), bicubic=False)
            pv_logits = _pv_session.run(["logits"], {"pixel_values": pv_tensor})[0][0]
            probs = _softmax(pv_logits, temp=1.0)
            if best_probs is None or float(np.max(probs)) > float(np.max(best_probs)):
                best_probs = probs

            if idx == 0:
                direct_224 = candidate_img.resize((224, 224), Image.Resampling.BILINEAR)
                arr = np.asarray(direct_224, dtype=np.float32) / 255.0
                arr = (arr - 0.5) / 0.5
                arr = np.expand_dims(np.transpose(arr, (2, 0, 1)), axis=0)
                d_logits = _pv_session.run(["logits"], {"pixel_values": arr})[0][0]
                d_probs = _softmax(d_logits, temp=1.0)
                if float(np.max(d_probs)) > float(np.max(best_probs)):
                    best_probs = d_probs

        pv_top_idx = np.argsort(best_probs)[::-1][:3]
        pv_idx = int(pv_top_idx[0])
        pv_label = _pv_id2label.get(pv_idx, "")
        pv_conf = round(float(best_probs[pv_idx]), 3)
        pv_top_predictions = [
            {"label": _pv_id2label.get(int(i), ""), "confidence": round(float(best_probs[int(i)]), 3)}
            for i in pv_top_idx
        ]

    # Respect manual crop/tree override if selected
    user_crop = (crop_hint or "auto").strip()
    if user_crop.lower() != "auto":
        plant = user_crop
    elif _clip_session is not None:
        plant = detected_plant
    elif pv_label:
        plant = pv_label.replace("Healthy ", "").split(" with ")[0].split(" Scab")[0].split(" Rust")[0].strip() or "Plant Leaf"
    else:
        plant = detected_plant

    if not top_predictions and pv_top_predictions:
        top_predictions = pv_top_predictions

    # Use trained PlantVillage model directly when crop is auto or matches; fall back to calibrated CLIP otherwise
    pv_matches_plant = any(w in pv_label.lower() for w in plant.lower().split() if len(w) > 3)
    if _pv_session is not None and pv_label and ((user_crop.lower() == "auto" and pv_conf >= 0.45) or (pv_matches_plant and pv_conf >= 0.45)):
        disease = "Healthy Leaf (No Disease)" if "healthy" in pv_label.lower() else pv_label
        final_conf = pv_conf
    elif clip_disease is not None:
        disease = clip_disease
        final_conf = round(max(plant_conf, clip_disease_conf), 3)
        if "healthy" in disease.lower() and (metrics["brown_spot_pct"] >= 6.0 or metrics["yellow_pct"] >= 10.0):
            disease = "Yellowing / Rust / Chlorosis" if metrics["yellow_pct"] > metrics["brown_spot_pct"] else "Leaf Spot / Fungal Blight"
    else:
        disease = "Healthy Leaf (No Disease)" if metrics["brown_spot_pct"] < 3.5 and metrics["yellow_pct"] < 5.0 else "Leaf Spot / Fungal Blight"
        final_conf = 0.72

    is_healthy = "healthy" in disease.lower()
    localized_disease, severity, treatment, prevention = _guidance_for_condition(disease, is_healthy, language)
    lang = language if language in _LOCALIZED_DISCLAIMER else "en-IN"

    return {
        "plant_or_tree": plant,
        "crop": plant,
        "disease": localized_disease,
        "confidence": final_conf,
        "severity": severity,
        "treatment": treatment,
        "prevention": prevention,
        "image_metrics": metrics,
        "top_predictions": top_predictions,
        "model": "CLIP ViT-B/32 (28 Indian Plants & Trees) + PlantVillage",
        "disclaimer": _LOCALIZED_DISCLAIMER[lang],
    }


@router.post("/detect-disease")
async def detect_disease(
    file: UploadFile = File(...),
    crop: str = Form("auto"),
    language: str = Form("en-IN"),
):
    image_bytes = await file.read()
    prediction = predict_disease(image_bytes, file.filename or "", file.content_type, crop_hint=crop, language=language)
    return {
        "filename": file.filename,
        **prediction,
    }
