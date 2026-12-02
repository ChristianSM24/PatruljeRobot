#!/usr/bin/env python3
"""Patrol robot: drives the route, classifies at checkpoints, reports over MQTT.

    python patrol.py                    # wait for a "start" command over MQTT
    python patrol.py --autostart        # start driving straight away
    python patrol.py --autostart --laps 5   # stop after 5 laps (lap test for the report)
    python patrol.py --simulate --autostart --laps 2   # no robot: fake track, fake camera

States:  IDLE -> DRIVE -> CHECKPOINT -> LEAVE -> DRIVE ...
         DRIVE -> OBSTACLE -> DRIVE        (something closer than OBSTACLE_CM)
         DRIVE -> SEARCH -> DRIVE / LOST   (3 IR sensors only: line lost, turn to find it;
                                            LOST waits for a "start" command)
         any   -> STOPPED                  ("stop" command; "start" resumes)
         "return": drive on without classifying until checkpoint 1, then IDLE.

Every checkpoint, obstacle and command is logged to logs/patrol_<date>.csv,
with the image saved under logs/images/ (evidence for the report).
"""
import argparse
import csv
import pathlib
import queue
import time
from datetime import datetime

import config
from comms import mqtt


class StubClassifier:
    """Used when there is no model yet: always 'normal'."""
    labels = ["normal"]

    def classify(self, rgb):
        return "normal", 1.0, [1.0]


class SimCamera:
    def capture_bgr(self):
        import numpy as np
        return np.full((480, 640, 3), 128, np.uint8)

    def close(self):
        pass


class SimClassifier:
    """Checkpoint 1 normal, 2 objekt, 3 person, so every path gets exercised."""
    def __init__(self, patrol):
        self.patrol = patrol

    def classify(self, rgb):
        cp = self.patrol.checkpoint
        if self.patrol.state == "OBSTACLE":
            return "objekt", 0.88, None
        return {1: ("normal", 0.97), 2: ("objekt", 0.91), 3: ("person", 0.86)}.get(cp, ("normal", 0.9)) + (None,)


class Patrol:
    def __init__(self, hw, camera, classifier, max_laps=None):
        self.hw = hw
        self.camera = camera
        self.classifier = classifier
        self.max_laps = max_laps

        self.state = "IDLE"
        self.checkpoint = 0          # last checkpoint passed (0 = none yet)
        self.lap = 0                 # completed laps
        self.returning = False
        self.commands = queue.Queue()
        self.black_count = 0
        self.leave_until = 0.0
        self.clear_since = None
        self.lost_since = None
        self.search_until = 0.0
        self.last_side = "left"      # where the line was last seen (for searching)
        self.last_status = 0.0
        self.stats = {"checkpoints": 0, "obstacles": 0, "reported": 0}

        log_dir = pathlib.Path(config.LOG_DIR)
        self.img_dir = log_dir / "images"
        self.img_dir.mkdir(parents=True, exist_ok=True)
        self.log_path = log_dir / f"patrol_{datetime.now():%Y%m%d}.csv"
        new = not self.log_path.exists()
        self.log_file = open(self.log_path, "a", newline="")
        self.log = csv.writer(self.log_file)
        if new:
            self.log.writerow(["time", "lap", "checkpoint", "event", "label", "confidence",
                               "inference_ms", "reported", "image"])

    # --- helpers ----------------------------------------------------------------
    def set_state(self, state):
        if state != self.state:
            print(f"[patrol] {self.state} -> {state}")
            self.state = state
            self.send_status()

    def send_status(self):
        self.last_status = time.time()
        try:
            mqtt.publish_status(self.state, self.checkpoint, None)
        except Exception as e:  # noqa: BLE001  never let the network stop the robot
            print(f"[patrol] status not sent: {e}")

    def write_log(self, event, label="", conf="", ms="", reported="", image=""):
        self.log.writerow([datetime.now().isoformat(timespec="seconds"), self.lap, self.checkpoint,
                           event, label, conf if conf == "" else f"{conf:.3f}",
                           ms if ms == "" else f"{ms:.0f}", reported, image])
        self.log_file.flush()

    def on_command(self, cmd):
        """Called from the MQTT thread: hand over to the main loop."""
        self.commands.put(cmd)

    def handle_commands(self):
        while not self.commands.empty():
            cmd = self.commands.get()
            print(f"[patrol] command: {cmd}")
            self.write_log(f"command:{cmd}")
            if cmd == "stop":
                self.hw.stop()
                self.set_state("STOPPED")
            elif cmd == "start":
                self.returning = False
                if self.state in ("IDLE", "STOPPED", "LOST"):
                    self.set_state("DRIVE")
            elif cmd == "return":
                self.returning = True
                if self.state in ("IDLE", "STOPPED", "LOST"):
                    self.set_state("DRIVE")

    def classify_and_report(self, event):
        import cv2

        try:
            frame = self.camera.capture_bgr()
        except Exception as e:  # noqa: BLE001  a camera fault must not stop the patrol
            print(f"[patrol] CAMERA ERROR at cp{self.checkpoint}: {e}")
            self.write_log(f"{event}_camera_error")
            self.stats["camera_errors"] = self.stats.get("camera_errors", 0) + 1
            return
        t = time.perf_counter()
        label, conf, _ = self.classifier.classify(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
        ms = (time.perf_counter() - t) * 1000

        image = ""
        if config.SAVE_IMAGES:
            image = str(self.img_dir / f"{datetime.now():%Y%m%d-%H%M%S}_cp{self.checkpoint}_{event}_{label}.jpg")
            cv2.imwrite(image, frame)

        reported = label != "normal" and conf >= config.MIN_CONFIDENCE
        if reported:
            try:
                mqtt.publish_event(self.checkpoint, label, conf, frame)
                self.stats["reported"] += 1
            except Exception as e:  # noqa: BLE001
                print(f"[patrol] event not sent: {e}")
                reported = "failed"
        print(f"[patrol] {event} at cp{self.checkpoint}: {label} ({conf:.2f}, {ms:.0f} ms)"
              f"{'  -> reported' if reported is True else ''}")
        self.write_log(event, label, conf, ms, reported, image)

    # --- the state machine ------------------------------------------------------
    def at_checkpoint(self):
        self.hw.stop()
        self.last_cp_time = time.time()
        self.checkpoint = self.checkpoint % config.NUM_CHECKPOINTS + 1
        if self.checkpoint == 1 and self.stats["checkpoints"] > 0:
            self.lap += 1
            print(f"[patrol] lap {self.lap} done")
        self.stats["checkpoints"] += 1
        self.set_state("CHECKPOINT")

        if self.max_laps and self.lap >= self.max_laps:
            self.write_log("laps_done")
            self.set_state("IDLE")
            return
        if self.returning and self.checkpoint == 1:
            self.returning = False
            self.write_log("returned")
            self.set_state("IDLE")
            return
        if not self.returning:
            time.sleep(config.SETTLE_S)
            self.classify_and_report("checkpoint")
        self.leave_until = time.time() + config.LEAVE_S
        self.set_state("LEAVE")

    def step(self):
        now = time.time()
        self.handle_commands()
        if now - self.last_status >= config.STATUS_INTERVAL_S:
            self.send_status()

        if self.state in ("IDLE", "STOPPED", "LOST"):
            self.hw.stop()
            return

        if self.state == "SEARCH":           # 3 sensors: the line was lost, turn to find it
            left, center, right = self.hw.line3()
            if left or center or right:
                self.lost_since = None
                self.write_log("line_found")
                self.set_state("DRIVE")
                return
            if now >= self.search_until:
                self.hw.stop()
                self.write_log("line_search_failed")
                self.set_state("LOST")
                return
            s = config.SEARCH_SPEED
            self.hw.set_motors(-s, s) if self.last_side == "left" else self.hw.set_motors(s, -s)
            return

        if self.state == "LEAVE":            # drive straight off the cross-line
            if now < self.leave_until:
                self.hw.set_motors(config.BASE_SPEED, config.BASE_SPEED)
                self.hw.line()                # keeps the simulator moving
                return
            self.set_state("DRIVE")

        if self.state == "OBSTACLE":
            self.hw.stop()
            if self.hw.distance_cm() >= config.OBSTACLE_CLEAR_CM:
                self.clear_since = self.clear_since or now
                if now - self.clear_since >= config.OBSTACLE_CLEAR_S:
                    self.set_state("DRIVE")
            else:
                self.clear_since = None
            return

        # DRIVE
        if self.hw.distance_cm() < config.OBSTACLE_CM:
            self.hw.stop()
            self.stats["obstacles"] += 1
            self.clear_since = None
            self.set_state("OBSTACLE")
            if not self.returning:
                time.sleep(config.SETTLE_S)
                self.classify_and_report("obstacle")
            return

        self.follow_line(now)

    def follow_line(self, now):
        left, center, right = self.hw.line3()
        three = center is not None
        gap = getattr(config, "CHECKPOINT_MIN_GAP_S", 0)
        recent = now - getattr(self, "last_cp_time", 0) < gap
        if left and right and (center or not three) and not recent:   # cross-line under all sensors
            self.black_count += 1
            if self.black_count >= config.CHECKPOINT_CONFIRM:
                self.black_count = 0
                self.at_checkpoint()
            else:
                self.hw.set_motors(config.CHECKPOINT_SPEED, config.CHECKPOINT_SPEED)
            return
        self.black_count = 0
        base, outer, inner = config.BASE_SPEED, config.TURN_OUTER, config.TURN_INNER
        if left and right:                   # both black right after a checkpoint: ignore, drive straight
            self.hw.set_motors(base, base)
            return

        if not three:                        # 2 sensors, one each side of the line
            if left:                         # line under the left sensor: turn left
                self.hw.set_motors(inner, outer)
            elif right:
                self.hw.set_motors(outer, inner)
            else:
                self.hw.set_motors(base, base)
            return

        # 3 sensors: centre over the line, outer ones just outside it
        if not (left or center or right):    # all white: the line is gone
            self.lost_since = self.lost_since or now
            if now - self.lost_since >= config.LOST_LINE_S:
                self.search_until = now + config.SEARCH_S
                self.write_log("line_lost")
                self.set_state("SEARCH")
            return                           # keep the last correction for a moment
        self.lost_since = None
        if left and not center:              # far off to the right: hard left
            self.last_side = "left"
            self.hw.set_motors(inner, outer)
        elif left:                           # a little off: gentle left
            self.last_side = "left"
            self.hw.set_motors(config.SOFT_TURN_INNER, base)
        elif right and not center:
            self.last_side = "right"
            self.hw.set_motors(outer, inner)
        elif right:
            self.last_side = "right"
            self.hw.set_motors(base, config.SOFT_TURN_INNER)
        else:                                # only the centre sees the line: straight on
            self.hw.set_motors(base, base)

    def run(self, autostart):
        if autostart:
            self.set_state("DRIVE")
        else:
            print("[patrol] waiting for a 'start' command (or use --autostart)")
            self.send_status()
        try:
            while True:
                self.step()
                if self.max_laps and self.lap >= self.max_laps and self.state == "IDLE":
                    break
                time.sleep(config.LOOP_DT)
        except KeyboardInterrupt:
            print("\n[patrol] Ctrl+C")
        finally:
            self.hw.stop()
            self.state = "STOPPED"
            self.send_status()
            self.log_file.close()
            print(f"[patrol] laps {self.lap}, checkpoints {self.stats['checkpoints']}, "
                  f"obstacles {self.stats['obstacles']}, reported {self.stats['reported']}")
            print(f"[patrol] log: {self.log_path}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--autostart", action="store_true", help="start driving without a 'start' command")
    ap.add_argument("--laps", type=int, help="stop after this many laps")
    ap.add_argument("--simulate", action="store_true", help="fake track, camera and model (laptop)")
    args = ap.parse_args()

    if args.simulate:
        from hardware import SimHardware
        config.SETTLE_S = 0.05
        config.LEAVE_S = 0.05
        config.OBSTACLE_CLEAR_S = 0.2
        config.LOG_DIR = "logs_sim"
        hw, camera = SimHardware(), SimCamera()
        patrol = Patrol(hw, camera, None, args.laps)
        patrol.classifier = SimClassifier(patrol)
    else:
        from hardware import RealHardware
        from infer_pi import Camera, Classifier
        hw = RealHardware()
        camera = Camera(config.CAMERA_SIZE)
        if pathlib.Path(config.MODEL_PATH).exists():
            classifier = Classifier(config.MODEL_PATH, config.LABELS_PATH)
        else:
            print(f"[patrol] no {config.MODEL_PATH} yet: every checkpoint counts as 'normal'")
            classifier = StubClassifier()
        patrol = Patrol(hw, camera, classifier, args.laps)

    mqtt.connect()
    mqtt.on_command(patrol.on_command)
    try:
        patrol.run(args.autostart)
    finally:
        mqtt.disconnect()
        camera.close()
        hw.close()


if __name__ == "__main__":
    main()