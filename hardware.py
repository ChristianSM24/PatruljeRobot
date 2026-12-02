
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
        self.ir_center = (DigitalInputDevice(config.IR_CENTER, pull_up=False)
                          if config.IR_CENTER else None)
        self.sonar = DistanceSensor(echo=config.US_ECHO, trigger=config.US_TRIGGER,
                                    max_distance=2.0, queue_len=3)

    def set_motors(self, left, right):
        """left/right speed from -1 (full back) to 1 (full forward)."""
        for motor, speed, invert, trim in ((self.left, left, config.LEFT_INVERT, config.LEFT_TRIM),
                                           (self.right, right, config.RIGHT_INVERT, config.RIGHT_TRIM)):
            speed = _clamp((-speed if invert else speed) * trim)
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

    def line3(self):
        """(left, center, right) on black; center is None with only 2 sensors."""
        left, right = self.line()
        center = (self.ir_center.value == config.IR_BLACK_VALUE) if self.ir_center else None
        return left, center, right

    def distance_cm(self):
        """Distance ahead in cm (200 = nothing within range)."""
        return self.sonar.distance * 100

    def close(self):
        self.stop()
        for dev in (self.sonar, self.left, self.right, self.ir_left, self.ir_right, self.ir_center):
            if dev is not None:
                dev.close()


class SimHardware:

    SEGMENT = 60       

    def __init__(self):
        self.moving = False
        self.pos = 0      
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
        if p in (0, 1, 2, 3, 4):             
            return True, True
        if 15 <= p < 20:
            return True, False                
        if 35 <= p < 40:
            return False, True
        return False, False

    def line3(self):
    
        if config.IR_CENTER is None:
            l, r = self.line()
            return l, None, r
        if self.moving:
            self.pos += 1
        if self.pos >= self.SEGMENT + 45 and not getattr(self, "lost_done", False):
            self.lost_until = time.time() + 0.8    # line lost for 0.8 s, once
            self.lost_done = True
        if getattr(self, "lost_until", 0) > time.time():
            return False, False, False
        p = self.pos % self.SEGMENT
        if p in (0, 1, 2, 3, 4):
            return True, True, True            # cross-line
        if 15 <= p < 18:
            return True, True, False           # drifting right, gentle correction
        if 18 <= p < 20:
            return True, False, False          # further off, hard correction
        if 35 <= p < 40:
            return False, True, True
        return False, True, False              # centred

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