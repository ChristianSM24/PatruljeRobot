#!/usr/bin/env python3
import argparse
import statistics
import time

import cv2
import numpy as np

try:  #newest package name
    from ai_edge_litert.interpreter import Interpreter
except ImportError:
    try:  #older package name
        from tflite_runtime.interpreter import Interpreter
    except ImportError:  #full TensorFlow (laptop)
        import tensorflow as tf

        Interpreter = tf.lite.Interpreter


class Classifier:
    def __init__(self, model_path="model.tflite", labels_path="labels.txt", threads=4):
        self.interp = Interpreter(model_path=str(model_path), num_threads=threads)
        self.interp.allocate_tensors()
        self.inp = self.interp.get_input_details()[0]
        self.out = self.interp.get_output_details()[0]
        self.height, self.width = self.inp["shape"][1:3]
        with open(labels_path) as f:
            self.labels = [line.strip() for line in f if line.strip()]

    def classify(self, rgb):
        """rgb: HxWx3 uint8 image in RGB order. Returns (label, confidence, probabilities)."""
        img = cv2.resize(rgb, (int(self.width), int(self.height)), interpolation=cv2.INTER_AREA)
        img = img.astype(np.float32)
        if self.inp["dtype"] != np.float32:  # in case the model was exported with int input
            scale, zero = self.inp["quantization"]
            img = np.round(img / scale + zero).astype(self.inp["dtype"])
        self.interp.set_tensor(self.inp["index"], np.expand_dims(img, 0))
        self.interp.invoke()
        probs = self.interp.get_tensor(self.out["index"])[0]
        if self.out["dtype"] != np.float32:
            scale, zero = self.out["quantization"]
            probs = (probs.astype(np.float32) - zero) * scale
        i = int(np.argmax(probs))
        return self.labels[i], float(probs[i]), probs


class Camera:
    """Pi camera via picamera2. Use the same resolution for capture.py and inference."""

    def __init__(self, size=(640, 480)):
        from picamera2 import Picamera2

        self.cam = Picamera2()
        config = self.cam.create_preview_configuration(main={"size": size, "format": "RGB888"})
        self.cam.configure(config)
        self.cam.start()
        try: 
            from libcamera import controls
            self.cam.set_controls({"AFMode": controls.AFModeEnum.Manual,
                                   "LensPosition": 2.5})
        except Exception:
            pass
        time.sleep(2)

    def capture_bgr(self):
        # Note: picamera2's "RGB888" format gives arrays in BGR order (what OpenCV expects).
        return self.cam.capture_array()

    def capture_rgb(self):
        return cv2.cvtColor(self.capture_bgr(), cv2.COLOR_BGR2RGB)

    def close(self):
        self.cam.stop()


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--model", default="model.tflite")
    ap.add_argument("--labels", default="labels.txt")
    ap.add_argument("--threads", type=int, default=4)
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--benchmark", type=int, metavar="N", help="time N inferences on camera frames")
    mode.add_argument("--image", help="classify one image file")
    mode.add_argument("--live", action="store_true", help="classify camera frames continuously")
    args = ap.parse_args()

    clf = Classifier(args.model, args.labels, args.threads)

    if args.image:
        bgr = cv2.imread(args.image)
        if bgr is None:
            raise SystemExit(f"Could not read {args.image}")
        label, conf, probs = clf.classify(cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB))
        print(f"{label} ({conf:.2f})  " + "  ".join(f"{l}={p:.2f}" for l, p in zip(clf.labels, probs)))
        return

    cam = Camera()
    try:
        if args.benchmark:
            clf.classify(cam.capture_rgb())  
            times = []
            for _ in range(args.benchmark):
                frame = cam.capture_rgb()
                t = time.perf_counter()
                clf.classify(frame)
                times.append((time.perf_counter() - t) * 1000)
            print(f"{args.benchmark} inferences: mean {statistics.mean(times):.1f} ms, "
                  f"median {statistics.median(times):.1f} ms, max {max(times):.1f} ms "
                  f"(~{1000 / statistics.mean(times):.1f} per second)")
        else:
            while True:
                t = time.perf_counter()
                label, conf, _ = clf.classify(cam.capture_rgb())
                print(f"{label:8s} {conf:.2f}   {(time.perf_counter() - t) * 1000:.0f} ms")
    except KeyboardInterrupt:
        pass
    finally:
        cam.close()


if __name__ == "__main__":
    main()
