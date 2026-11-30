# Patrol robot

Drives a line route, stops at checkpoints (cross-lines), classifies the scene
(normal / objekt / person) and reports findings over MQTT.

| File | Runs on | What |
|---|---|---|
| `config.py` | Pi | **All settings:** pins, speeds, thresholds, broker. Local changes go in `config_local.py` |
| `hw_test.py` | Pi | Tests each part on its own: IR, distance, motors, camera |
| `patrol.py` | Pi | The robot: state machine, line following, checkpoints, obstacles, ML, MQTT |
| `hardware.py` | Pi | Motors, IR and ultrasonic (gpiozero), plus a simulated track |
| `robot_mqtt.py` | Pi | MQTT to the cloud: status, events, images, alarms, commands with replay protection |
| `robot_mqtt_stub.py`, `comms.py` | Pi | Stub that prints instead of sending; `USE_STUB_MQTT` picks which |
| `test_interfaces.py` | Pi/laptop | Checks `robot_mqtt.py` against the broker (20 checks) |
| `capture.py` | Pi | Takes dataset images with the robot's camera |
| `train.py` | Laptop | Trains the model and exports `model.tflite` + `labels.txt` |
| `infer_pi.py` | Pi | Camera and classifier, plus `--benchmark` |

## Install on the Pi

```bash
sudo apt install -y python3-picamera2 python3-opencv python3-gpiozero
pip install paho-mqtt ai-edge-litert --break-system-packages   # or tflite-runtime
```

## Order of work

1. **Pins:** check `config.py` against your wiring. Pin names: `"GPIO23"` = BCM 23, `"BOARD29"` = physical pin 29.
2. **IR:** `python hw_test.py --ir`. Hold each sensor over the tape and the floor. Set `IR_BLACK_VALUE` to what it reads over black.
3. **Distance:** `python hw_test.py --distance`. Check it against a ruler at 20 cm.
4. **Motors (robot lifted):** `python hw_test.py --motors`. If a wheel turns the wrong way, set `LEFT_INVERT` / `RIGHT_INVERT`.
5. **Camera:** `python hw_test.py --camera`. Check `test.jpg`.
6. **Drive:** `python patrol.py --autostart --laps 1`. With no model yet, every checkpoint counts as "normal". Tune the speeds if it wobbles or loses the line.
7. **Dataset and model:** `capture.py` at the checkpoints, `train.py` on the laptop. Copy `model.tflite` and `labels.txt` next to `patrol.py`.
8. **Broker:** put the network team's address, login and `ca.crt` in `config_local.py`, set `USE_STUB_MQTT = False`, run `python test_interfaces.py --mqtt`, then `patrol.py`.

Without a robot: `python patrol.py --simulate --autostart --laps 2` runs the whole state machine on a fake track.

## Tuning (in `config.py`)

| Problem | Change |
|---|---|
| Wobbles a lot | Lower `BASE_SPEED` and `TURN_OUTER`; make `TURN_INNER` closer to 0 |
| Loses the line in curves | Lower `BASE_SPEED`; make `TURN_INNER` more negative |
| Misses checkpoints | Lower `CHECKPOINT_CONFIRM` to 2, or `CHECKPOINT_SPEED` |
| Counts a checkpoint twice | Raise `LEAVE_S` |
| Blurry checkpoint images | Raise `SETTLE_S` |
| Stops for nothing | Lower `OBSTACLE_CM` |

## Evidence for the report

Every run writes `logs/patrol_<date>.csv`: time, lap, checkpoint, event, label, confidence, inference time, whether it was reported, and the saved image. `--laps N` gives a clean lap test. Count missed or double checkpoints by watching the run and comparing with the log.

## States

`IDLE` → `DRIVE` → `CHECKPOINT` → `LEAVE` → `DRIVE` … · `DRIVE` → `OBSTACLE` → `DRIVE` · any → `STOPPED` on "stop", back to `DRIVE` on "start" · "return" drives without classifying to checkpoint 1, then `IDLE`.
