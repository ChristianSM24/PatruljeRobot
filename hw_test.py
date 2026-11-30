#!/usr/bin/env python3
import argparse
import time

import config


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--ir", action="store_true")
    mode.add_argument("--distance", action="store_true")
    mode.add_argument("--motors", action="store_true")
    mode.add_argument("--camera", action="store_true")
    args = ap.parse_args()

    if args.camera:
        import cv2
        from infer_pi import Camera
        cam = Camera(config.CAMERA_SIZE)
        cv2.imwrite("test.jpg", cam.capture_bgr())
        cam.close()
        print("saved test.jpg: check the angle and that colours look right")
        return

    from hardware import RealHardware
    hw = RealHardware()
    try:
        if args.ir:
            print(f"raw values (black should read {config.IR_BLACK_VALUE}); Ctrl+C to stop")
            while True:
                l, r = hw.ir_left.value, hw.ir_right.value
                lb, rb = hw.line()
                print(f"\rleft={l} right={r}   on black: left={lb!s:5} right={rb!s:5}", end="")
                time.sleep(0.1)
        elif args.distance:
            while True:
                print(f"\rdistance: {hw.distance_cm():6.1f} cm   ", end="")
                time.sleep(0.2)
        elif args.motors:
            s = config.BASE_SPEED
            for name, l, r in (("forward", s, s), ("backward", -s, -s),
                               ("turn left", config.TURN_INNER, config.TURN_OUTER),
                               ("turn right", config.TURN_OUTER, config.TURN_INNER)):
                print(name)
                hw.set_motors(l, r)
                time.sleep(1)
                hw.stop()
                time.sleep(0.5)
            print("If a wheel turned the wrong way, set LEFT_INVERT / RIGHT_INVERT in config.py")
    except KeyboardInterrupt:
        print()
    finally:
        hw.close()


if __name__ == "__main__":
    main()
