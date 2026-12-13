import json
from pathlib import Path
import numpy as np
import onnxruntime as ort
from tokenizers import Tokenizer

CLIP_DIR = Path(__file__).resolve().parent.parent / "models" / "clip_plant"

PLANTS = [
    ("Mango Tree", ["a photo of a mango tree leaf", "a close-up of long lance-shaped mango leaves"]),
    ("Banana Plant", ["a photo of a large broad banana plant leaf", "a close-up of a banana tree leaf"]),
    ("Rice / Paddy", ["a photo of a rice paddy plant leaf", "a close-up of narrow green paddy leaves in a field"]),
    ("Wheat", ["a photo of a wheat plant leaf", "a close-up of green wheat crop leaves"]),
    ("Coconut Palm", ["a photo of coconut palm tree leaves", "a close-up of pinnate coconut fronds"]),
    ("Neem Tree", ["a photo of neem tree leaves with serrated leaflets", "a close-up of Azadirachta indica neem leaves"]),
    ("Guava Tree", ["a photo of a guava tree leaf with prominent veins", "a close-up of oval green guava leaves"]),
    ("Papaya Tree", ["a photo of a deeply lobed papaya tree leaf", "a close-up of a palmate papaya leaf"]),
    ("Lemon / Citrus / Orange Tree", ["a photo of a citrus lemon or orange tree leaf", "a close-up of glossy green citrus leaves"]),
    ("Banyan Tree", ["a photo of a banyan tree leaf", "a close-up of thick oval ficus banyan leaves"]),
    ("Peepal Tree", ["a photo of a heart-shaped peepal tree leaf with pointed tip", "a close-up of ficus religiosa peepal leaves"]),
    ("Tulsi (Holy Basil)", ["a photo of tulsi holy basil plant leaves", "a close-up of small serrated green basil leaves"]),
    ("Rose Plant", ["a photo of rose plant leaves with serrated edges", "a close-up of compound green rose leaves"]),
    ("Tomato Plant", ["a photo of a tomato plant leaf", "a close-up of lobed compound tomato leaves"]),
    ("Potato Plant", ["a photo of a potato plant leaf", "a close-up of compound potato crop leaves"]),
    ("Brinjal / Eggplant", ["a photo of a brinjal eggplant leaf", "a close-up of broad fuzzy eggplant leaves"]),
    ("Chilli / Bell Pepper", ["a photo of a chilli or bell pepper plant leaf", "a close-up of smooth pointed pepper leaves"]),
    ("Okra (Bhindi)", ["a photo of an okra bhindi plant leaf", "a close-up of lobed palmate okra leaves"]),
    ("Corn / Maize", ["a photo of a corn maize plant leaf", "a close-up of long broad maize leaves"]),
    ("Cotton Plant", ["a photo of a cotton plant leaf", "a close-up of lobed cotton crop leaves"]),
    ("Sugarcane", ["a photo of long sugarcane plant leaves", "a close-up of tall green sugarcane blades"]),
    ("Groundnut / Peanut", ["a photo of a groundnut peanut plant leaf", "a close-up of four-leaflet peanut leaves"]),
    ("Mustard Plant", ["a photo of a mustard crop leaf", "a close-up of lobed green mustard leaves"]),
    ("Pumpkin / Gourd / Squash", ["a photo of a pumpkin squash or gourd plant leaf", "a close-up of large broad cucurbit leaves"]),
    ("Apple Tree", ["a photo of an apple tree leaf", "a close-up of serrated oval apple leaves"]),
    ("Grape Vine", ["a photo of a grape vine leaf", "a close-up of palmately lobed grape leaves"]),
    ("Peach Tree", ["a photo of a peach tree leaf", "a close-up of slender lance-shaped peach leaves"]),
    ("Strawberry Plant", ["a photo of a strawberry plant leaf", "a close-up of trifoliate serrated strawberry leaves"]),
]

CONDITIONS = [
    ("Healthy Leaf (No Disease)", [
        "a healthy green plant leaf with no spots or disease",
        "a fresh clean vibrant green leaf",
    ]),
    ("Leaf Spot / Fungal Blight", [
        "a diseased plant leaf with brown spots, dark lesions, or fungal blight",
        "a plant leaf showing necrotic brown blight patches",
    ]),
    ("Yellowing / Rust / Chlorosis", [
        "a diseased yellowing plant leaf with chlorosis or orange rust pustules",
        "a plant leaf turning yellow with nutrient deficiency or rust",
    ]),
    ("Powdery Mildew", [
        "a diseased plant leaf covered with white powdery mildew fungus",
        "a leaf with white dusty fungal coating",
    ]),
    ("Leaf Curl / Viral / Pest Damage", [
        "a curled, crinkled, or insect-chewed plant leaf with mosaic virus",
        "a deformed plant leaf damaged by pests or leaf curl virus",
    ]),
]


def encode_texts(sess: ort.InferenceSession, tokenizer: Tokenizer, prompts: list[str]) -> np.ndarray:
    embeds = []
    for p in prompts:
        enc = tokenizer.encode(p)
        ids = np.array([enc.ids], dtype=np.int64)
        vec = sess.run(["text_embeds"], {"input_ids": ids})[0][0]
        vec = vec / max(np.linalg.norm(vec), 1e-8)
        embeds.append(vec)
    mean_vec = np.mean(embeds, axis=0)
    return (mean_vec / max(np.linalg.norm(mean_vec), 1e-8)).astype(np.float32)


def main():
    tokenizer = Tokenizer.from_file(str(CLIP_DIR / "tokenizer.json"))
    sess = ort.InferenceSession(str(CLIP_DIR / "text_model_quantized.onnx"), providers=["CPUExecutionProvider"])

    plant_names = [p[0] for p in PLANTS]
    plant_vecs = np.stack([encode_texts(sess, tokenizer, p[1]) for p in PLANTS])

    cond_names = [c[0] for c in CONDITIONS]
    cond_vecs = np.stack([encode_texts(sess, tokenizer, c[1]) for c in CONDITIONS])

    np.savez(
        CLIP_DIR / "clip_prompts.npz",
        plant_names=np.array(plant_names),
        plant_vecs=plant_vecs,
        cond_names=np.array(cond_names),
        cond_vecs=cond_vecs,
    )
    print(f"Saved clip_prompts.npz: {len(plant_names)} plants, {len(cond_names)} conditions")


if __name__ == "__main__":
    main()
