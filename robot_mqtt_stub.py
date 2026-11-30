
import time
import uuid

_callback = None


def connect():
    print("[mqtt-stub] connect()")


def disconnect():
    print("[mqtt-stub] disconnect()")


def publish_status(state, checkpoint, battery=None):
    print(f"[mqtt-stub] status  state={state} checkpoint={checkpoint} battery={battery}")


def publish_event(checkpoint, cls, confidence, image=None):
    event_id = uuid.uuid4().hex[:12]
    shape = None if image is None else getattr(image, "shape", "?")
    print(f"[mqtt-stub] event   id={event_id} checkpoint={checkpoint} class={cls} "
          f"confidence={confidence:.2f} image={shape}")
    if cls == "person":
        print(f"[mqtt-stub] alarm   id={event_id} checkpoint={checkpoint}")
    return event_id


def on_command(callback):
    global _callback
    _callback = callback
    print("[mqtt-stub] on_command() registered")


def fake_command(cmd):
    """Only in the stub: pretend a command arrived, to test the state machine."""
    print(f"[mqtt-stub] fake command: {cmd}")
    if _callback:
        _callback(cmd)


if __name__ == "__main__":
    connect()
    publish_status("DRIVE", 1, 87)
    publish_event(2, "objekt", 0.93)
    on_command(lambda c: print("callback got", c))
    fake_command("stop")
    time.sleep(0.1)
    disconnect()
