
ROBOT_ID = "robot1"

#Motors (L298N)
#IN1-IN4 on physical pins 29, 31, 32, 33.
LEFT_FORWARD = "GPIO6"
LEFT_BACKWARD = "GPIO5"
LEFT_ENABLE = "GPIO12"
RIGHT_FORWARD = "GPIO19"
RIGHT_BACKWARD = "GPIO26"
RIGHT_ENABLE = "GPIO13"
LEFT_INVERT = False
RIGHT_INVERT = False
LEFT_TRIM = 1     
RIGHT_TRIM = 0.9

#IR line sensors (one each side of the line)
IR_LEFT = "GPIO27"
IR_RIGHT = "GPIO17"
IR_BLACK_VALUE = 0          

#Ultrasonic (HC-SR04, ECHO through a 1k/2k voltage divider)
US_TRIGGER = "GPIO23"
US_ECHO = "GPIO24"

#Driving
BASE_SPEED = 0.50           
TURN_OUTER = 0.25           
TURN_INNER = -0.0          
CHECKPOINT_SPEED = 0.30     
LOOP_DT = 0.01              

#Checkpoints
NUM_CHECKPOINTS = 3         
CHECKPOINT_CONFIRM = 8      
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

# --- IR update ---
IR_CENTER = None
SOFT_TURN_INNER = 0.20
LOST_LINE_S = 0.4
SEARCH_SPEED = 0.35
SEARCH_S = 3.0
CHECKPOINT_CONFIRM = 8
CHECKPOINT_MIN_GAP_S = 3.0
BASE_SPEED = 0.40
IR_BLACK_VALUE = 1
BASE_SPEED = 0.60
CHECKPOINT_SPEED = 0.55
TURN_OUTER = 0.65
TURN_INNER = 0.50
# VIN supply, stall limit 0.4
BASE_SPEED = 0.50
CHECKPOINT_SPEED = 0.45
TURN_OUTER = 0.55
TURN_INNER = 0.40
IR_LEFT = "GPIO17"
IR_RIGHT = "GPIO27"
TURN_OUTER = 0.60
TURN_INNER = 0.0
BASE_SPEED = 0.45
TURN_INNER = -0.20
LEFT_TRIM = 1.0

