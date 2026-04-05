import sys
from PySide6.QtCore import Qt, QPropertyAnimation, QPoint, QEasingCurve, QObject, Signal, Property, Slot
from PySide6.QtGui import QPainter, QColor, QBrush
from PySide6.QtWidgets import QWidget, QApplication

class GlowingOrb(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        # Frameless, stay on top, transparent background, tool (hides from taskbar)
        self.setWindowFlags(Qt.WindowStaysOnTopHint | Qt.FramelessWindowHint | Qt.Tool)
        self.setAttribute(Qt.WA_TranslucentBackground)
        
        # CRITICAL: Allow clicks to pass straight through the window!
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        
        # Fixed size for the widget
        self.resize(200, 150)
        
        self._radius = 30.0
        self._opacity = 50
        self._color = QColor(100, 130, 150) # Idle gray/blue
        
        # Core animations
        self.anim_radius = QPropertyAnimation(self, b"radius")
        self.anim_radius.setLoopCount(-1) # Infinite loop
        
        self.anim_opacity = QPropertyAnimation(self, b"opacity")
        self.anim_opacity.setLoopCount(-1)
        
        # Color transition animation (only plays once per state change)
        self.anim_color = QPropertyAnimation(self, b"color")
        self.anim_color.setDuration(600)
        self.anim_color.setEasingCurve(QEasingCurve.InOutSine)
        
        self.set_state("idle")

    def showEvent(self, event):
        # Center bottom of the primary screen
        screen = QApplication.primaryScreen().geometry()
        x = (screen.width() - self.width()) // 2
        y = screen.height() - self.height() - 80 # 80px margin from bottom
        self.move(x, y)
        super().showEvent(event)

    @Slot(str)
    def set_state(self, state):
        if state == "idle":
            # Idle: small, slow pulsing gray/blue
            self._apply_animations(
                rad_start=25, rad_end=35,
                op_start=30, op_end=70,
                duration=3000,
                target_color=QColor(100, 130, 150)
            )
        elif state == "listening":
            # Listening: larger, faster pulsing bright Siri blue/purple
            self._apply_animations(
                rad_start=60, rad_end=90,
                op_start=120, op_end=220,
                duration=1000,
                target_color=QColor(80, 160, 255)
            )
        elif state == "speaking":
            # Speaking: medium, energetic pulsing pink/purple
            self._apply_animations(
                rad_start=45, rad_end=70,
                op_start=150, op_end=255,
                duration=500,
                target_color=QColor(255, 100, 200)
            )

    def _apply_animations(self, rad_start, rad_end, op_start, op_end, duration, target_color):
        self.anim_radius.stop()
        self.anim_opacity.stop()
        self.anim_color.stop()
        
        self.anim_radius.setDuration(duration)
        self.anim_radius.setStartValue(float(rad_start))
        self.anim_radius.setEndValue(float(rad_end))
        self.anim_radius.setEasingCurve(QEasingCurve.InOutSine)
        
        self.anim_opacity.setDuration(duration)
        self.anim_opacity.setStartValue(op_start)
        self.anim_opacity.setEndValue(op_end)
        self.anim_opacity.setEasingCurve(QEasingCurve.InOutSine)
        
        self.anim_color.setStartValue(self._color)
        self.anim_color.setEndValue(target_color)
        
        self.anim_radius.start()
        self.anim_opacity.start()
        self.anim_color.start()

    # Note: Properties MUST match the name in QPropertyAnimation exactly
    def get_radius(self):
        return self._radius

    def set_radius(self, r):
        self._radius = r
        self.update()

    radius = Property(float, get_radius, set_radius)

    def get_opacity(self):
        return self._opacity

    def set_opacity(self, o):
        self._opacity = o
        self.update()

    opacity = Property(int, get_opacity, set_opacity)

    def get_color(self):
        return self._color

    def set_color(self, c):
        self._color = c
        self.update()

    color = Property(QColor, get_color, set_color)
        
    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        
        center_x = self.width() / 2.0
        center_y = self.height() / 2.0
        
        c = self._color
        
        # Inner solid Siri-like orb
        color_inner = QColor(c.red(), c.green(), c.blue(), self._opacity)
        painter.setPen(Qt.NoPen)
        painter.setBrush(QBrush(color_inner))
        painter.drawEllipse(QPoint(int(center_x), int(center_y)), int(self._radius * 0.7), int(self._radius * 0.7))
        
        # Outer soft glow
        color_outer = QColor(c.red(), c.green(), c.blue(), int(self._opacity * 0.4))
        painter.setBrush(QBrush(color_outer))
        painter.drawEllipse(QPoint(int(center_x), int(center_y)), int(self._radius), int(self._radius))
        
        painter.end()


class JarvisUISignals(QObject):
    """Signals to safely communicate from the background Audio thread to the Main UI thread."""
    set_state = Signal(str)
