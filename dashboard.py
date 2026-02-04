import sys, math, datetime, time
import psutil
import numpy as np

from PyQt6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QLabel, QPushButton, QTableWidget, QTableWidgetItem, QMessageBox
)
from PyQt6.QtCore import QTimer

import pyqtgraph as pg
import pyqtgraph.opengl as gl
from pyqtgraph.opengl import (
    GLViewWidget, MeshData, GLMeshItem, GLGridItem, GLScatterPlotItem
)

# -------------------------------------------------------------
# SAFE AUTO-RECOVERY (no system commands)
# -------------------------------------------------------------
def auto_recovery_stub():
    return "Auto-Recovery OK (SAFE MODE)."


# -------------------------------------------------------------
# Cube mesh builder if MeshData.cube() missing
# -------------------------------------------------------------
def make_cube_mesh(size=1.0):
    s = size/2
    verts = np.array([
        [-s,-s,-s],[ s,-s,-s],[ s, s,-s],[-s, s,-s],
        [-s,-s, s],[ s,-s, s],[ s, s, s],[-s, s, s]
    ], dtype=float)
    faces = np.array([
        [0,1,2],[0,2,3],
        [4,5,6],[4,6,7],
        [0,1,5],[0,5,4],
        [2,3,7],[2,7,6],
        [1,2,6],[1,6,5],
        [3,0,4],[3,4,7]
    ], dtype=int)
    return MeshData(vertexes=verts, faces=faces)


def get_cube_mesh(size=1.0):
    try:
        if hasattr(MeshData, "cube"):
            return MeshData.cube()
    except:
        pass
    return make_cube_mesh(size)


# -------------------------------------------------------------
# 3D INDICATOR (spin + pulse + glow + flash)
# -------------------------------------------------------------
class Indicator3D:
    def __init__(self, view):
        self.view = view

        # Grid
        grid = GLGridItem()
        self.view.addItem(grid)

        md = get_cube_mesh()

        # Main cube (blue)
        self.box = GLMeshItem(meshdata=md, color=(0.2,0.6,0.9,1), smooth=False)
        self.box.scale(3,3,3)
        self.view.addItem(self.box)

        # Glow cube
        self.glow = GLMeshItem(meshdata=md, color=(0.2,0.6,0.9,0.2), smooth=False)
        self.glow.scale(3.6,3.6,3.6)
        self.view.addItem(self.glow)

        # Warning light
        self.light = GLScatterPlotItem(
            pos=np.array([[0,0,4]]),
            size=20,
            color=(1,0.4,0.0,0.0)
        )
        self.view.addItem(self.light)

        # Animation state
        self.spin_speed = 0.8
        self.normal_spin = 0.8
        self.crash_spin = 7.0

        self.pulse_phase = 0
        self.normal_pulse = 0.02
        self.crash_pulse = 0.25

        self.is_crash = False
        self.last_crash_time = 0

    def set_crash(self, val=True):
        self.is_crash = val
        if val:
            self.last_crash_time = time.time()
            self.spin_speed = self.crash_spin
        else:
            self.spin_speed = self.normal_spin

    def tick(self):
        # Spin
        self.box.rotate(self.spin_speed, 0,1,0)
        self.glow.rotate(self.spin_speed * 0.8, 0,1,0)

        # Pulse
        self.pulse_phase += 0.12
        amp = self.crash_pulse if self.is_crash else self.normal_pulse
        scale = 1 + math.sin(self.pulse_phase) * amp

        self.box.resetTransform()
        self.glow.resetTransform()

        self.box.scale(3*scale,3*scale,3*scale)
        self.glow.scale(3.6*scale,3.6*scale,3.6*scale)

        # Flash
        now = time.time()
        if self.is_crash and (now - self.last_crash_time) < 3.5:
            alpha = 0.8 * (0.5 + 0.5*math.sin(self.pulse_phase*3))
        else:
            alpha = 0.05 * (0.5 + 0.5*math.sin(self.pulse_phase))
            if self.is_crash and (now - self.last_crash_time >= 3.5):
                self.is_crash = False
                self.spin_speed = self.normal_spin

        self.light.setData(
            pos=np.array([[0,0,4]]),
            size=20 + 40*alpha,
            color=(1,0.4,0.0,float(alpha))
        )


# -------------------------------------------------------------
# MAIN DASHBOARD WINDOW
# -------------------------------------------------------------
class Dashboard(QMainWindow):
    def __init__(self):
        super().__init__()

        self.setWindowTitle("Crash Dashboard - Safe Version")
        self.resize(1400,900)

        central = QWidget()
        self.setCentralWidget(central)
        layout = QVBoxLayout(central)

        # Status Row
        top = QHBoxLayout()
        self.status_label = QLabel("STATUS: OK")
        self.count_label = QLabel("Total Events: 0")
        top.addWidget(self.status_label)
        top.addWidget(self.count_label)
        layout.addLayout(top)

        # Table
        self.table = QTableWidget()
        self.table.setColumnCount(4)
        self.table.setHorizontalHeaderLabels(["Time","Source","Message","Status"])
        layout.addWidget(self.table)

        # Graphs
        graph_row = QHBoxLayout()
        self.cpu_plot = pg.PlotWidget(title="CPU (%)")
        self.mem_plot = pg.PlotWidget(title="Memory (%)")
        graph_row.addWidget(self.cpu_plot)
        graph_row.addWidget(self.mem_plot)
        layout.addLayout(graph_row)

        # 3D View
        self.view = GLViewWidget()
        self.view.setMinimumHeight(300)
        self.view.opts["distance"] = 30
        layout.addWidget(self.view)

        self.indicator = Indicator3D(self.view)

        # Buttons
        btn_row = QHBoxLayout()
        btn_sim = QPushButton("Simulate Crash")
        btn_clear = QPushButton("Clear History")
        btn_row.addWidget(btn_sim)
        btn_row.addWidget(btn_clear)
        layout.addLayout(btn_row)

        btn_sim.clicked.connect(self.simulate_crash)
        btn_clear.clicked.connect(self.clear_history)

        # Buffers
        self.cpu_data = []
        self.mem_data = []
        self.history = []

        self.cpu_high_since = None

        # Timers
        self.metric_timer = QTimer()
        self.metric_timer.timeout.connect(self.metric_tick)
        self.metric_timer.start(1000)

        self.anim_timer = QTimer()
        self.anim_timer.timeout.connect(self.anim_tick)
        self.anim_timer.start(50)

    # ---------------------------------------------------------
    def metric_tick(self):
        cpu = psutil.cpu_percent()
        mem = psutil.virtual_memory().percent

        # Update buffers
        self.cpu_data.append(cpu)
        self.mem_data.append(mem)
        if len(self.cpu_data) > 60:
            self.cpu_data.pop(0)
            self.mem_data.pop(0)

        # Plot
        self.cpu_plot.clear()
        self.cpu_plot.plot(self.cpu_data, pen='r')

        self.mem_plot.clear()
        self.mem_plot.plot(self.mem_data, pen='b')

        # Crash detection
        now = datetime.datetime.now()

        if cpu >= 90:
            self.record_crash("CPU", f"Spike {cpu:.1f}%")
            return

        if cpu >= 80:
            if self.cpu_high_since is None:
                self.cpu_high_since = now
            elif (now - self.cpu_high_since).total_seconds() >= 3:
                self.record_crash("CPU", f"Sustained {cpu:.1f}%")
                self.cpu_high_since = None
        else:
            self.cpu_high_since = None

        if mem >= 85:
            self.record_crash("Memory", f"High {mem:.1f}%")
            return

        self.status_label.setText("STATUS: OK")

    # ---------------------------------------------------------
    def anim_tick(self):
        self.indicator.tick()

        if not self.indicator.is_crash:
            self.indicator.box.setColor((0.2,0.6,0.9,1))

    # ---------------------------------------------------------
    def record_crash(self, source, msg):
        t = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        entry = {
            "time": t,
            "source": source,
            "message": msg + " | " + auto_recovery_stub(),
            "status": "CRASH"
        }
        self.history.append(entry)

        self.refresh_table()

        self.status_label.setText("STATUS: CRASH")
        self.indicator.set_crash(True)

        # Red cube
        self.indicator.box.setColor((1,0.2,0.2,1))

        QMessageBox.warning(self, "Crash Detected", f"{source}: {msg}")

    # ---------------------------------------------------------
    def refresh_table(self):
        self.table.setRowCount(len(self.history))

        for i, r in enumerate(reversed(self.history)):
            self.table.setItem(i,0, QTableWidgetItem(r["time"]))
            self.table.setItem(i,1, QTableWidgetItem(r["source"]))
            self.table.setItem(i,2, QTableWidgetItem(r["message"]))
            self.table.setItem(i,3, QTableWidgetItem("CRASH"))

        # Update total events
        self.count_label.setText(f"Total Events: {len(self.history)}")

    # ---------------------------------------------------------
    def simulate_crash(self):
        self.record_crash("SIMULATED", "Manual Crash")

    # ---------------------------------------------------------
    def clear_history(self):
        self.history = []
        self.refresh_table()
        self.status_label.setText("STATUS: OK")
        self.indicator.set_crash(False)
        self.indicator.box.setColor((0.2,0.6,0.9,1))


# -------------------------------------------------------------
if __name__ == "__main__":
    app = QApplication(sys.argv)
    win = Dashboard()
    win.show()
    sys.exit(app.exec())
