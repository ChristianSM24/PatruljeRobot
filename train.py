#!/usr/bin/env python3

import argparse
import json
import pathlib
import random
import time

import numpy as np
import tensorflow as tf
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from sklearn.metrics import (  # noqa: E402
    ConfusionMatrixDisplay,
    classification_report,
    confusion_matrix,
)

keras = tf.keras
AUTOTUNE = tf.data.AUTOTUNE
IMG_EXT = {".jpg", ".jpeg", ".png"}


#data
def list_images(data_dir, classes=None):
    data_dir = pathlib.Path(data_dir)
    if classes is None:
        classes = sorted(d.name for d in data_dir.iterdir() if d.is_dir())
    items = []
    for idx, c in enumerate(classes):
        folder = data_dir / c
        if not folder.is_dir():
            raise SystemExit(f"Missing class folder: {folder}")
        paths = sorted(p for p in folder.iterdir() if p.suffix.lower() in IMG_EXT)
        if not paths:
            raise SystemExit(f"No images in {folder}")
        items += [(str(p), idx) for p in paths]
    return classes, items


def stratified_split(items, n_classes, fractions, seed):
    """Split per class so every split has the same class balance."""
    rng = random.Random(seed)
    splits = [[] for _ in fractions]
    for c in range(n_classes):
        cls = [it for it in items if it[1] == c]
        rng.shuffle(cls)
        start = 0
        for i, f in enumerate(fractions):
            end = len(cls) if i == len(fractions) - 1 else start + round(f * len(cls))
            splits[i] += cls[start:end]
            start = end
    return splits


def load_image(path, label, size):
    img = tf.io.read_file(path)
    img = tf.io.decode_image(img, channels=3, expand_animations=False)
    img = tf.image.resize(img, (size, size), antialias=True)  # matches cv2.INTER_AREA on the Pi
    return img, label


def augment(img, label):

    img = tf.image.random_flip_left_right(img)
    img = tf.image.random_brightness(img, 40.0)
    img = tf.image.random_contrast(img, 0.75, 1.25)
    img = tf.image.random_saturation(img, 0.8, 1.2)
    size = tf.shape(img)[0]
    crop = tf.cast(tf.cast(size, tf.float32) * tf.random.uniform([], 0.85, 1.0), tf.int32)
    img = tf.image.random_crop(img, [crop, crop, 3])
    img = tf.image.resize(img, (size, size))
    return tf.clip_by_value(img, 0.0, 255.0), label


def make_dataset(items, size, batch, training, seed):
    paths = [p for p, _ in items]
    labels = [l for _, l in items]
    ds = tf.data.Dataset.from_tensor_slices((paths, labels))
    if training:
        ds = ds.shuffle(len(paths), seed=seed, reshuffle_each_iteration=True)
    ds = ds.map(lambda p, l: load_image(p, l, size), num_parallel_calls=AUTOTUNE)
    if training:
        ds = ds.map(augment, num_parallel_calls=AUTOTUNE)
    return ds.batch(batch).prefetch(AUTOTUNE)


#model
def build_model(n_classes, size, alpha, weights):
    base = keras.applications.MobileNetV2(
        input_shape=(size, size, 3), include_top=False, weights=weights, alpha=alpha
    )

    base.trainable = weights is None
    inputs = keras.Input((size, size, 3))  # raw pixels 0..255, RGB
    x = keras.layers.Rescaling(1 / 127.5, offset=-1)(inputs)  # MobileNetV2 expects -1..1
    x = base(x, training=False if weights is not None else None)
    x = keras.layers.GlobalAveragePooling2D()(x)
    x = keras.layers.Dropout(0.2)(x)
    outputs = keras.layers.Dense(n_classes, activation="softmax")(x)
    return keras.Model(inputs, outputs), base


def class_weights(items, n_classes):
    counts = np.bincount([l for _, l in items], minlength=n_classes)
    total = counts.sum()
    return {i: total / (n_classes * c) for i, c in enumerate(counts) if c > 0}


#export
def export_tflite(model, train_items, size, out_dir):
    saved = out_dir / "saved_model"
    model.export(str(saved), verbose=False)
    converter = tf.lite.TFLiteConverter.from_saved_model(str(saved))
    converter.optimizations = [tf.lite.Optimize.DEFAULT]

    sample = random.Random(0).sample(train_items, min(150, len(train_items)))

    def representative():
        for path, label in sample:
            img, _ = load_image(path, label, size)
            yield [tf.expand_dims(img, 0)]


    converter.representative_dataset = representative
    tflite = converter.convert()
    path = out_dir / "model.tflite"
    path.write_bytes(tflite)
    return path


def evaluate_tflite(tflite_path, items, size):
    try:
        from ai_edge_litert.interpreter import Interpreter
    except ImportError:
        Interpreter = tf.lite.Interpreter
    interp = Interpreter(model_path=str(tflite_path))
    interp.allocate_tensors()
    inp = interp.get_input_details()[0]
    out = interp.get_output_details()[0]
    preds, times = [], []
    for path, label in items:
        img, _ = load_image(path, label, size)
        interp.set_tensor(inp["index"], np.expand_dims(img.numpy().astype(np.float32), 0))
        t = time.perf_counter()
        interp.invoke()
        times.append(time.perf_counter() - t)
        preds.append(int(np.argmax(interp.get_tensor(out["index"])[0])))
    return np.array(preds), float(np.mean(times) * 1000)


#plots
def plot_history(histories, path):
    acc, val_acc, loss, val_loss = [], [], [], []
    for h in histories:
        acc += h.history["accuracy"]
        val_acc += h.history["val_accuracy"]
        loss += h.history["loss"]
        val_loss += h.history["val_loss"]
    fig, ax = plt.subplots(1, 2, figsize=(11, 4))
    ax[0].plot(acc, label="train")
    ax[0].plot(val_acc, label="validation")
    ax[0].set_title("Accuracy")
    ax[1].plot(loss, label="train")
    ax[1].plot(val_loss, label="validation")
    ax[1].set_title("Loss")
    for a in ax:
        a.set_xlabel("Epoch")
        a.axvline(len(histories[0].history["loss"]) - 0.5, color="grey", ls="--", lw=0.8)
        a.legend()
    fig.tight_layout()
    fig.savefig(path, dpi=150)
    plt.close(fig)


def plot_confusion(y_true, y_pred, classes, path, title):
    cm = confusion_matrix(y_true, y_pred, labels=range(len(classes)))
    disp = ConfusionMatrixDisplay(cm, display_labels=classes)
    disp.plot(cmap="Blues", colorbar=False)
    disp.ax_.set_title(title)
    disp.ax_.set_xlabel("Forudsagt klasse")
    disp.ax_.set_ylabel("Sand klasse")
    plt.tight_layout()
    plt.savefig(path, dpi=150)
    plt.close()
    return cm


#main
def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data", required=True, help="dataset folder with one subfolder per class")
    ap.add_argument("--test-data", help="separate test set (recommended); same subfolders")
    ap.add_argument("--out", default="model_out")
    ap.add_argument("--img-size", type=int, default=160, choices=[96, 128, 160, 192, 224])
    ap.add_argument("--alpha", type=float, default=0.5, choices=[0.35, 0.5, 0.75, 1.0],
                    help="MobileNetV2 width; lower = faster on the Pi, slightly less accurate")
    ap.add_argument("--epochs", type=int, default=15, help="epochs with the base frozen")
    ap.add_argument("--fine-tune-epochs", type=int, default=10, help="0 to skip fine-tuning")
    ap.add_argument("--fine-tune-layers", type=int, default=30, help="top layers of the base to unfreeze")
    ap.add_argument("--batch", type=int, default=32)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--weights", default="imagenet", help="'imagenet' or 'none' (no pretrained weights)")
    args = ap.parse_args()

    random.seed(args.seed)
    np.random.seed(args.seed)
    tf.random.set_seed(args.seed)
    out = pathlib.Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    weights = None if args.weights.lower() == "none" else args.weights

    classes, items = list_images(args.data)
    n = len(classes)
    if args.test_data:
        _, test_items = list_images(args.test_data, classes)
        train_items, val_items = stratified_split(items, n, [0.8, 0.2], args.seed)
    else:
        train_items, val_items, test_items = stratified_split(items, n, [0.7, 0.15, 0.15], args.seed)

    def counts(it):
        return {classes[i]: int(c) for i, c in enumerate(np.bincount([l for _, l in it], minlength=n))}

    split_info = {"train": counts(train_items), "val": counts(val_items), "test": counts(test_items)}
    print("Classes:", classes)
    for k, v in split_info.items():
        print(f"  {k:5s}: {v}")

    train_ds = make_dataset(train_items, args.img_size, args.batch, True, args.seed)
    val_ds = make_dataset(val_items, args.img_size, args.batch, False, args.seed)
    test_ds = make_dataset(test_items, args.img_size, args.batch, False, args.seed)

    model, base = build_model(n, args.img_size, args.alpha, weights)
    cw = class_weights(train_items, n)
    stop = keras.callbacks.EarlyStopping(monitor="val_loss", patience=4, restore_best_weights=True)

    # Phase 1: train only the new classification head.
    model.compile(optimizer=keras.optimizers.Adam(1e-3),
                  loss="sparse_categorical_crossentropy", metrics=["accuracy"])
    histories = [model.fit(train_ds, validation_data=val_ds, epochs=args.epochs,
                           class_weight=cw, callbacks=[stop])]

    # Phase 2: unfreeze the top of MobileNetV2 and fine-tune with a low learning rate.
    if args.fine_tune_epochs > 0 and weights is not None:
        base.trainable = True
        for layer in base.layers[:-args.fine_tune_layers]:
            layer.trainable = False
        model.compile(optimizer=keras.optimizers.Adam(1e-5),
                      loss="sparse_categorical_crossentropy", metrics=["accuracy"])
        histories.append(model.fit(train_ds, validation_data=val_ds, epochs=args.fine_tune_epochs,
                                   class_weight=cw, callbacks=[stop]))

    plot_history(histories, out / "training_curves.png")

    # Evaluate the Keras model on the held-out test set.
    y_true = np.array([l for _, l in test_items])
    y_pred = np.argmax(model.predict(test_ds, verbose=0), axis=1)
    cm = plot_confusion(y_true, y_pred, classes, out / "confusion_matrix.png", "Testsæt (Keras-model)")
    report = classification_report(y_true, y_pred, labels=range(n), target_names=classes,
                                   digits=3, zero_division=0)
    print(report)

    # Export and check that quantisation didn't cost accuracy.
    model.save(out / "model.keras")
    (out / "labels.txt").write_text("\n".join(classes) + "\n")
    tflite_path = export_tflite(model, train_items, args.img_size, out)
    tfl_pred, ms = evaluate_tflite(tflite_path, test_items, args.img_size)
    plot_confusion(y_true, tfl_pred, classes, out / "confusion_matrix_tflite.png", "Testsæt (TFLite int8)")

    metrics = {
        "classes": classes,
        "split": split_info,
        "img_size": args.img_size,
        "alpha": args.alpha,
        "separate_test_set": bool(args.test_data),
        "test_accuracy_keras": float((y_pred == y_true).mean()),
        "test_accuracy_tflite": float((tfl_pred == y_true).mean()),
        "confusion_matrix_keras": cm.tolist(),
        "tflite_size_kb": round(tflite_path.stat().st_size / 1024, 1),
        "tflite_ms_per_image_on_this_pc": round(ms, 2),
        "epochs_run": [len(h.history["loss"]) for h in histories],
    }
    (out / "metrics.json").write_text(json.dumps(metrics, indent=2, ensure_ascii=False))
    (out / "classification_report.txt").write_text(report)

    print(f"Keras test accuracy : {metrics['test_accuracy_keras']:.3f}")
    print(f"TFLite test accuracy: {metrics['test_accuracy_tflite']:.3f}")
    print(f"TFLite model: {tflite_path} ({metrics['tflite_size_kb']} KB)")
    print(f"Copy {tflite_path.name} and labels.txt to the Pi.")


if __name__ == "__main__":
    main()
