#!/usr/bin/env python3

import argparse
import pathlib
import time
from datetime import datetime

import cv2

from infer_pi import Camera


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--label", required=True, help="class name, e.g. normal, objekt, person")
    ap.add_argument("--count", type=int, default=30, help="number of images in this burst")
    ap.add_argument("--interval", type=float, default=0.7, help="seconds between images")
    ap.add_argument("--session", default="s1", help="short note on place/light, kept in the file name")
    ap.add_argument("--out", default="dataset")
    ap.add_argument("--delay", type=float, default=3, help="countdown before the first image")
    args = ap.parse_args()

    folder = pathlib.Path(args.out) / args.label
    folder.mkdir(parents=True, exist_ok=True)
    cam = Camera()
    try:
        for s in range(int(args.delay), 0, -1):
            print(f"Starting in {s}...")
            time.sleep(1)
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        for i in range(args.count):
            path = folder / f"{args.label}_{args.session}_{stamp}_{i:03d}.jpg"
            cv2.imwrite(str(path), cam.capture_bgr(), [cv2.IMWRITE_JPEG_QUALITY, 92])
            print(f"[{i + 1}/{args.count}] {path}")
            time.sleep(args.interval)
    finally:
        cam.close()
    total = len(list(folder.glob("*.jpg")))
    print(f"Done. {folder} now has {total} images.")


if __name__ == "__main__":
    main()
