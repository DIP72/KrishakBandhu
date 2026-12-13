from pathlib import Path
import numpy as np
import onnxruntime as ort
from tokenizers import Tokenizer

CLIP_DIR = Path(__file__).resolve().parent.parent / "models" / "clip_plant"

# Symmetric templates avoid biasing CLIP toward any single species via generic leaf adjectives
PLANTS = [
    ("Mango Tree", "mango tree", "Mangifera indica"),
    ("Banana Plant", "banana plant", "Musa"),
    ("Rice / Paddy", "rice paddy", "Oryza sativa"),
    ("Wheat", "wheat", "Triticum aestivum"),
    ("Coconut Palm", "coconut palm", "Cocos nucifera"),
    ("Neem Tree", "neem tree", "Azadirachta indica"),
    ("Guava Tree", "guava tree", "Psidium guajava"),
    ("Papaya Tree", "papaya tree", "Carica papaya"),
    ("Lemon / Citrus / Orange Tree", "citrus lemon or orange tree", "Citrus"),
    ("Banyan Tree", "banyan tree", "Ficus benghalensis"),
    ("Peepal Tree", "peepal tree", "Ficus religiosa"),
    ("Tulsi (Holy Basil)", "tulsi holy basil", "Ocimum tenuiflorum"),
    ("Rose Plant", "rose plant", "Rosa"),
    ("Tomato Plant", "tomato plant", "Solanum lycopersicum"),
    ("Potato Plant", "potato plant", "Solanum tuberosum"),
    ("Brinjal / Eggplant", "brinjal eggplant", "Solanum melongena"),
    ("Chilli / Bell Pepper", "chilli pepper", "Capsicum annuum"),
    ("Okra (Bhindi)", "okra", "Abelmoschus esculentus"),
    ("Corn / Maize", "corn maize", "Zea mays"),
    ("Cotton Plant", "cotton plant", "Gossypium"),
    ("Sugarcane", "sugarcane", "Saccharum officinarum"),
    ("Groundnut / Peanut", "groundnut peanut", "Arachis hypogaea"),
    ("Mustard Plant", "mustard plant", "Brassica juncea"),
    ("Pumpkin / Gourd / Squash", "pumpkin squash gourd", "Cucurbita"),
    ("Apple Tree", "apple tree", "Malus domestica"),
    ("Grape Vine", "grape vine", "Vitis vinifera"),
    ("Peach Tree", "peach tree", "Prunus persica"),
    ("Strawberry Plant", "strawberry plant", "Fragaria"),
]

CONDITIONS = [
    ("Healthy Leaf (No Disease)", [
        "a photo of a healthy green leaf",
        "a clean fresh green plant leaf with no spots",
    ]),
    ("Leaf Spot / Fungal Blight", [
        "a photo of a leaf with brown spots or blight",
        "a diseased plant leaf with dark necrotic lesions",
    ]),
    ("Yellowing / Rust / Chlorosis", [
        "a photo of a yellowing leaf with chlorosis or rust",
        "a diseased plant leaf turning yellow or orange",
    ]),
    ("Powdery Mildew", [
        "a photo of a leaf with white powdery mildew",
        "a diseased plant leaf with white fungal powder",
    ]),
    ("Leaf Curl / Viral / Pest Damage", [
        "a photo of a curled or insect-damaged leaf",
        "a deformed plant leaf with leaf curl or pest bites",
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
    plant_vecs = np.stack([
        encode_texts(sess, tokenizer, [
            f"a photo of a {p[1]} leaf",
            f"a close-up photo of {p[1]} leaves",
            f"{p[2]} leaf",
        ])
        for p in PLANTS
    ])

    cond_names = [c[0] for c in CONDITIONS]
    cond_vecs = np.stack([encode_texts(sess, tokenizer, c[1]) for c in CONDITIONS])

    leaf_gate_vecs = np.stack([
        encode_texts(sess, tokenizer, [
            "a close-up photo of a plant leaf or tree foliage",
            "a crop leaf held in hand or growing on a plant",
        ]),
        encode_texts(sess, tokenizer, [
            "a photo of a person, face, building, car, animal, indoor room, or text screenshot with no plant leaf",
            "a non-plant object, electronics, paper document, or empty wall",
        ]),
    ])

    np.savez(
        CLIP_DIR / "clip_prompts.npz",
        plant_names=np.array(plant_names),
        plant_vecs=plant_vecs,
        cond_names=np.array(cond_names),
        cond_vecs=cond_vecs,
        leaf_gate_vecs=leaf_gate_vecs,
    )
    print(f"Saved balanced clip_prompts.npz: {len(plant_names)} plants, {len(cond_names)} conditions")


if __name__ == "__main__":
    main()
