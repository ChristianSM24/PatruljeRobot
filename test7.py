import paho.mqtt.client as p, time, config
def tryit(name, host=config.MQTT_HOST, port=config.MQTT_PORT, tls=True, pw=config.MQTT_PASSWORD):
    r = {}
    c = p.Client(p.CallbackAPIVersion.VERSION2)
    c.username_pw_set(config.MQTT_USERNAME, pw)
    if tls: c.tls_set(ca_certs=config.MQTT_TLS_CA)
    c.on_connect = lambda cl, u, f, rc, pr: r.setdefault("rc", rc)
    try:
        c.connect(host, port, keepalive=10); c.loop_start()
        for _ in range(80):
            if "rc" in r: break
            time.sleep(0.1)
        res = r.get("rc", "no answer / connection closed")
    except Exception as e:
        res = f"connection failed: {e}"
    c.loop_stop(); c.disconnect()
    print(f"{name:<32} -> {res}")
tryit("7a wrong password", pw="forkert")
tryit("7b port 1883", port=1883)
tryit("7c no TLS on 8883", tls=False)
tryit("7d IP instead of name", host="9.205.94.40")
tryit("control: correct settings")
