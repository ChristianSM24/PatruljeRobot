"""All settings in one place.

CHECK THE PINS AGAINST YOUR OWN WIRING before the first run (python hw_test.py).
Pins use gpiozero names: "GPIO23" = BCM 23, "BOARD29" = physical pin 29.
Local changes (passwords, your pins) can go in config_local.py, which overrides
anything below and is never committed.
"""

ROBOT_ID = "robot1"

#Motors (L298N)
#IN1-IN4 on physical pins 29, 31, 32, 33.
LEFT_FORWARD = "BOARD32"    # IN3
LEFT_BACKWARD = "BOARD33"   # IN4
RIGHT_FORWARD = "BOARD29"   # IN1
RIGHT_BACKWARD = "BOARD31"  # IN2
LEFT_ENABLE = None          # ENB pin
RIGHT_ENABLE = None         # ENA pin
LEFT_INVERT = False         # True if the left wheel runs backwards on "forward"
RIGHT_INVERT = False

#IR line sensors (one each side of the line)
IR_LEFT = "GPIO17"
IR_RIGHT = "GPIO27"
IR_BLACK_VALUE = 0          

#Ultrasonic (HC-SR04, ECHO through a 1k/2k voltage divider)
US_TRIGGER = "GPIO23"
US_ECHO = "GPIO24"

#Driving
BASE_SPEED = 0.45           
TURN_OUTER = 0.55           
TURN_INNER = -0.15          
CHECKPOINT_SPEED = 0.30     
LOOP_DT = 0.01              

#Checkpoints
NUM_CHECKPOINTS = 3         
CHECKPOINT_CONFIRM = 3      
SETTLE_S = 0.5              
LEAVE_S = 0.6               

#Obstacles
OBSTACLE_CM = 20            
OBSTACLE_CLEAR_CM = 30      
OBSTACLE_CLEAR_S = 1.0      

#Machine learning
MODEL_PATH = "model.tflite"
LABELS_PATH = "labels.txt"
MIN_CONFIDENCE = 0.60       
CAMERA_SIZE = (640, 480)

#Logging (evidence for the report)
LOG_DIR = "logs"            
SAVE_IMAGES = True          

#MQTT
USE_STUB_MQTT = True       
MQTT_HOST = "localhost"
MQTT_PORT = 1883            # 8883 with TLS
MQTT_USERNAME = None
MQTT_PASSWORD = None
MQTT_TLS_CA = None          # path to ca.crt from the network team, None = no TLS
STATUS_INTERVAL_S = 2.0     # heartbeat
CMD_MAX_AGE_S = 30          # replay protection
IMAGE_SIZE = (320, 240)     # images sent to the cloud
JPEG_QUALITY = 80

try:  
    from config_local import *  
except ImportError:
    pass
