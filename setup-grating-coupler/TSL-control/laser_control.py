
import serial
import time


class TSL710:

    def __init__(self, port="COM5", baudrate=9600):
        self.port = port
        self.baudrate = baudrate
        self.connection = None

    def connect(self):
        self.connection = serial.Serial(
            port=self.port,
            baudrate=self.baudrate,
            bytesize=serial.EIGHTBITS,
            parity=serial.PARITY_NONE,
            stopbits=serial.STOPBITS_ONE,
            timeout=2
        )

        time.sleep(1)
        print("Connected to Santec TSL-710")

        print("Identification:", self.query("*IDN?"))

    def disconnect(self):
        if self.connection and self.connection.is_open:
            self.connection.close()
            print("USB disconnected")

    def send(self, command):
        if not self.connection or not self.connection.is_open:
            raise RuntimeError("Laser not connected")

        self.connection.reset_input_buffer()
        self.connection.write((command + "\r").encode("ascii"))
        self.connection.flush()

    def query(self, command):
        if not self.connection or not self.connection.is_open:
            raise RuntimeError("Laser not connected")

        self.connection.reset_input_buffer()
        self.connection.write((command + "\r").encode("ascii"))
        self.connection.flush()

        response = self.connection.read_until(b"\r")
        return response.decode("ascii", errors="replace").strip()

    # Laser output

    def laser_on(self):
        self.send("LO")
        time.sleep(2)

    def laser_off(self):
        self.send("LF")

    # Optical power

    def set_power(self, power_dbm):
        self.send(f"OP{power_dbm}")

    def get_power(self):
        return self.query("OP")

    # Sweep configuration

    def set_sweep_start(self, wavelength):
        self.send(f"SS{wavelength}")

    def set_sweep_stop(self, wavelength):
        self.send(f"SE{wavelength}")

    def set_sweep_speed(self, speed):
        self.send(f"SN{speed}")

    def set_cycles(self, cycles):
        self.send(f"SZ{cycles}")

    def set_delay(self, delay):
        self.send(f"SA{delay}")

    def set_sweep_mode(self, mode):
        self.send(f"SM{mode}")

    # Sweep execution

    def start_sweep(self):
        self.send("SG")

    def stop_sweep(self):
        self.send("SQ")

    def pause_sweep(self):
        self.send("SP")

    def resume_sweep(self):
        self.send("SR")

    def get_sweep_status(self):
        return self.query("SK")

    def get_completed_sweeps(self):
        return self.query("SX")

    def get_wavelength(self):
        return self.query("WA")
