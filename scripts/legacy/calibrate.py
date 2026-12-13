# python calibrate.py merged/val   (validation photos only, never test)
import json, sys
import numpy as np, tensorflow as tf

model = tf.keras.models.load_model("best_model.keras")
ds = tf.keras.utils.image_dataset_from_directory(
    sys.argv[1], image_size=model.input_shape[1:3], batch_size=32, shuffle=False)
assert ds.class_names == json.load(open("class_names.json")), "class order differs"
y = np.concatenate([l.numpy() for _, l in ds])
logp = np.log(model.predict(ds) + 1e-9)

def nll(t):
    z = logp / t
    z -= z.max(1, keepdims=True)
    return float(np.mean(np.log(np.exp(z).sum(1)) - z[np.arange(len(y)), y]))

best = min(np.arange(0.5, 5.01, 0.05), key=nll)
print(f"temperature {best:.2f}, loss {nll(1):.4f} -> {nll(best):.4f}")
json.dump({"temperature": float(best)}, open("calibration.json", "w"))
