import time

import config


def _clamp(v):
    return max(-1.0, min(1.0, v))


class RealHardware:
    def __init__(self):
        from gpiozero import DigitalInputDevice, DistanceSensor, Motor

        self.left = Motor(forward=config.LEFT_FORWARD, backward=config.LEFT_BACKWARD,
                          enable=config.LEFT_ENABLE, pwm=True)
        self.right = Motor(forward=config.RIGHT_FORWARD, backward=config.RIGHT_BACKWARD,
                           enable=config.RIGHT_ENABLE, pwm=True)
        self.ir_left = DigitalInputDevice(config.IR_LEFT, pull_up=False)
        self.ir_right = DigitalInputDevice(config.IR_RIGHT, pull_up=False)
        self.sonar = DistanceSensor(echo=config.US_ECHO, trigger=config.US_TRIGGER,
                                    max_distance=2.0, queue_len=3)

    def set_motors(self, left, right):
        """left/right speed from -1 (full back) to 1 (full forward)."""
        for motor, speed, invert in ((self.left, left, config.LEFT_INVERT),
                                     (self.right, right, config.RIGHT_INVERT)):
            speed = _clamp(-speed if invert else speed)
            if speed > 0:
                motor.forward(speed)
            elif speed < 0:
                motor.backward(-speed)
            else:
                motor.stop()

    def stop(self):
        self.left.stop()
        self.right.stop()

    def line(self):
        """(left_on_black, right_on_black)"""
        return (self.ir_left.value == config.IR_BLACK_VALUE,
                self.ir_right.value == config.IR_BLACK_VALUE)

    def distance_cm(self):
        """Distance ahead in cm (200 = nothing within range)."""
        return self.sonar.distance * 100

    def close(self):
        self.stop()
        for dev in (self.left, self.right, self.ir_left, self.ir_right, self.sonar):
            dev.close()


class SimHardware:
    """A fake track for testing the logic without a robot.

    Each lap: wobbles left and right, a cross-line at every checkpoint, and an
    obstacle on the way to checkpoint 2 on the first lap.
    """

    SEGMENT = 60   

    def __init__(self):
        self.moving = False
        self.pos = 0       # driving loops so far
        self.obstacle_until = None
        self.obstacle_done = False
        self.log = []

    def set_motors(self, left, right):
        self.moving = abs(left) + abs(right) > 0
        self.log.append((round(left, 2), round(right, 2)))

    def stop(self):
        self.moving = False

    def line(self):
        if self.moving:
            self.pos += 1
        p = self.pos % self.SEGMENT
        if p in (0, 1, 2, 3, 4):              # cross-line
            return True, True
        if 15 <= p < 20:
            return True, False                 # drifted right: line under the left sensor
        if 35 <= p < 40:
            return False, True
        return False, False

    def distance_cm(self):
        # an obstacle appears once, half-way to checkpoint 2 on the first lap, for 1.5 s
        if not self.obstacle_done and self.pos == self.SEGMENT + 30 and self.obstacle_until is None:
            self.obstacle_until = time.time() + 1.5
        if self.obstacle_until is not None:
            if time.time() < self.obstacle_until:
                return 12.0
            self.obstacle_until = None
            self.obstacle_done = True
        return 150.0

    def close(self):
        pass
