Patruljerobot

Robotten følger en rute af sort tape, stopper ved checkpoints (tværgående tape), klassificerer scenen (normal / objekt / person) med sin egen trænede model og rapporterer fund sikkert over MQTT til et cloudbaseret dashboard.

Cloud-delen (broker, ingest, dashboard, overvågning og Terraform) ligger i mappen cloud/ og har sin egen README.

Filer
Fil	Kører på	Hvad
config.py	Pi	Alle indstillinger: pins, hastigheder, tærskler, broker. Lokale ændringer og passwords skrives i config_local.py
hw_test.py	Pi	Tester hver del for sig: IR, afstand, motorer, kamera
patrol.py	Pi	Selve robotten: tilstandsmaskine, linjefølgning, checkpoints, forhindringer, ML og MQTT
hardware.py	Pi	Motorer, IR og ultralyd (gpiozero), plus en simuleret bane
robot_mqtt.py	Pi	MQTT til cloud: status, fund, billeder, alarmer og kommandoer med replay-beskyttelse
robot_mqtt_stub.py, comms.py	Pi	Stub, der printer i stedet for at sende. USE_STUB_MQTT vælger hvilken
test_interfaces.py	Pi/laptop	Tester robot_mqtt.py mod brokeren (18 tjek)
test7.py	Pi/laptop	Tjekker at brokeren afviser forkert password, port 1883 og forbindelse uden TLS
capture.py	Pi	Tager datasætbilleder med robottens kamera
train.py	Laptop	Træner modellen (MobileNetV2, transfer learning) og eksporterer model.tflite + labels.txt
infer_pi.py	Pi	Kamera og klassifikation, plus --benchmark
field_eval.py	Laptop	Laver en confusion matrix ud fra robottens egen log (felttest)
Installation på Pi'en
bash
sudo apt install -y python3-picamera2 python3-opencv python3-gpiozero
pip install paho-mqtt ai-edge-litert --break-system-packages   # eller tflite-runtime
Arbejdsgang
Pins: tjek config.py mod ledningerne. Pin-navne: "GPIO23" = BCM 23, "BOARD29" = fysisk pin 29.
IR: python3 hw_test.py --ir. Med tapen mellem sensorerne skal begge vise False. Når tapen er under én sensor, skal den vise True. Er det omvendt, så byt IR_BLACK_VALUE (0 eller 1). Polariteten afhænger af potentiometeret og underlaget, så tjek den før hver kørsel.
Afstand: python3 hw_test.py --distance. Tjek mod en lineal ved 20 cm.
Motorer: python3 hw_test.py --motors. Se robotten bagfra. Drejer et hjul forkert, så sæt LEFT_INVERT / RIGHT_INVERT.
Kamera: python3 hw_test.py --camera. Tjek test.jpg.
Kørsel: python3 patrol.py --autostart --laps 1. Uden model tæller alle checkpoints som "normal". Justér hastighederne, hvis den slingrer eller mister linjen (se tabellen nedenfor).
Datasæt og model: capture.py ved checkpoints, train.py på laptoppen. Kopiér model.tflite og labels.txt ind ved siden af patrol.py.
Broker: skriv netværksholdets adresse, login og ca.crt i config_local.py, sæt USE_STUB_MQTT = False, kør python3 test_interfaces.py --mqtt, og derefter patrol.py.

Uden robot: python3 patrol.py --simulate --autostart --laps 2 kører hele tilstandsmaskinen på en simuleret bane.

Uden --autostart venter robotten på en start-kommando fra dashboardet og kører, indtil den får stop eller return.

Strømforsyning

Motorerne skal have deres egen strømkilde. Et 9V-batteri kan ikke levere strøm nok, så motorerne bliver svage og ustabile. Vi bruger 2× Li-ion (7,4 V) ført direkte til L298N's +12V-indgang. Find motorernes stall-grænse (laveste hastighed, hvor begge hjul kører) og sæt alle hastigheder over den.

Tuning (i config.py)
Problem	Ændring
Motorerne brummer, men kører ikke	Hastigheden er under stall-grænsen. Hæv BASE_SPEED, CHECKPOINT_SPEED og TURN_INNER
Kører skævt på lige strækninger	Justér LEFT_TRIM / RIGHT_TRIM i trin af 0,05
Slingrer meget	Sænk TURN_OUTER, eller hæv TURN_INNER
Mister linjen i sving	Sænk BASE_SPEED, eller sænk TURN_INNER (negativ = indre hjul bakker)
Falske checkpoints på lige strækninger	Flyt sensorerne lidt længere ud fra tapen, og hæv CHECKPOINT_CONFIRM
Flere checkpoints lige efter hinanden	Hæv CHECKPOINT_MIN_GAP_S
Checkpoint i skarpe sving	Brug bløde sving (radius ≥ 20 cm) og placér checkpoints på lige strækninger
Misser checkpoints	Sænk CHECKPOINT_CONFIRM, og gør checkpoint-firkanten bredere end afstanden mellem sensorerne
Uskarpe checkpoint-billeder	Hæv SETTLE_S
Stopper uden grund	Sænk OBSTACLE_CM
Dokumentation til rapporten

Hver kørsel skriver logs/patrol_<dato>.csv med tid, omgang, checkpoint, hændelse, klasse, sikkerhed, inferenstid, om fundet blev sendt, og det gemte billede. --laps N giver en ren omgangstest.

Felttest af modellen: python3 field_eval.py prepare logs/patrol_<dato>.csv, udfyld kolonnen actual ud fra billederne, og kør python3 field_eval.py score eval.csv.

Logs, billeder og datasæt ligger kun lokalt og bliver ikke lagt på GitHub, fordi de indeholder billeder af personer.

Tilstande

IDLE → DRIVE → CHECKPOINT → LEAVE → DRIVE … · DRIVE → OBSTACLE → DRIVE · enhver tilstand → STOPPED ved stop, tilbage til DRIVE ved start · return kører uden at klassificere til checkpoint 1 og går i IDLE.

Med en tredje IR-sensor i midten (IR_CENTER) kan robotten også opdage, at den har mistet linjen: SEARCH drejer mod den side, linjen forsvandt til, og LOST stopper robotten, hvis linjen ikke findes igen.
