
import config

if config.USE_STUB_MQTT:
    import robot_mqtt_stub as mqtt
else:
    import robot_mqtt as mqtt

__all__ = ["mqtt"]
