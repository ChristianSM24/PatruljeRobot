"""MQTT-forbindelsen dashboardet bruger til at sende kommandoer (som operator)."""
import os
import uuid


class Publisher:
    def __init__(self, host, port, username, password, ca):
        import paho.mqtt.client as paho
        self._paho = paho
        self._client = paho.Client(paho.CallbackAPIVersion.VERSION2,
                                   client_id=f"dashboard-{uuid.uuid4().hex[:6]}")
        self._client.username_pw_set(username, password)
        self._client.tls_set(ca_certs=ca)
        self._client.reconnect_delay_set(min_delay=1, max_delay=30)
        self._client.connect_async(host, port, keepalive=30)
        self._client.loop_start()

    @classmethod
    def from_env(cls):
        with open(os.environ["MQTT_PASSWORD_FILE"]) as f:
            password = f.read().strip()
        return cls(os.environ.get("MQTT_HOST", "mosquitto"), int(os.environ.get("MQTT_PORT", "8883")),
                   os.environ["MQTT_USERNAME"], password, os.environ["MQTT_CA"])

    def connected(self):
        return self._client.is_connected()

    def publish(self, topic, payload):
        # QoS 1 og retain=False: kommandoen skal frem, men den må ikke
        # ligge på brokeren og blive udført igen når robotten forbinder senere
        info = self._client.publish(topic, payload, qos=1, retain=False)
        try:
            info.wait_for_publish(timeout=3)
        except (RuntimeError, ValueError):
            return False
        return info.is_published()
