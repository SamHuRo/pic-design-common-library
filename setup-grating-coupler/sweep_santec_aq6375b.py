"""
Santec TSL-710 + Yokogawa AQ6375B synchronized sweep
----------------------------------------------------
Windows 11; TSL-710 over USB virtual COM port; AQ6375B over Ethernet/VXI-11.

IMPORTANT: Before running:
1) Connect TSL-710 Trigger Output (rear BNC) to AQ6375B External Trigger Input.
2) On the TSL-710 front panel configure Output Trigger Mode = Step and set
   its Trigger Step interval equal to WAVELENGTH_STEP_NM below.
3) On the AQ6375B front panel configure SYSTEM > MORE > REMOTE INTERFACE >
   TRIG INPUT MODE = SMPL TRIG. Configure a single trace (TRA), wavelength
   start/stop equal to the Santec range, and number of samples equal to the
   number of trigger pulses expected.
4) Do not connect the TSL GPIB port directly to the AQ6375B GPIB port as a
   substitute for the BNC trigger. The AQ6375B is controlled here via Ethernet.

The script does NOT configure the OSA's sample-trigger mode or sample count;
those settings must be confirmed on the OSA before the first experiment.
"""

from __future__ import annotations

import csv
import math
import time
from datetime import datetime
from pathlib import Path
from typing import List, Tuple

import serial
import pyvisa


# ---------------------------- USER SETTINGS ----------------------------

# Santec TSL-710 USB virtual COM port (Windows Device Manager > Ports).
SANTEC_COM_PORT = "COM5"
SANTEC_BAUDRATE = 9600       # USB VCP; retained as a serial-driver setting.
SANTEC_TIMEOUT_S = 3.0

# AQ6375B Ethernet address. VXI-11 resource is normally TCPIP0::<IP>::inst0::INSTR.
OSA_IP_ADDRESS = "192.168.1.100"  # CHANGE to the AQ6375B's actual IP address.
OSA_RESOURCE = f"TCPIP0::{OSA_IP_ADDRESS}::inst0::INSTR"
OSA_TIMEOUT_MS = 60000

# Laser sweep settings.
START_WAVELENGTH_NM = 1500.0
STOP_WAVELENGTH_NM = 1600.0
WAVELENGTH_STEP_NM = 0.1
STEP_DWELL_S = 0.20          # Time at each step; increase if OSA misses triggers.
NUMBER_OF_SWEEPS = 1

# OSA trace to retrieve.
OSA_TRACE = "TRA"

# Data folder.
OUTPUT_DIRECTORY = Path("measurement_data")


# ---------------------------- SANTEC DRIVER ----------------------------

class SantecTSL710:
    """Minimal TSL-710 Command Set 2 driver over USB virtual COM."""

    def __init__(self, port: str, baudrate: int, timeout: float):
        self.ser = serial.Serial(
            port=port,
            baudrate=baudrate,
            bytesize=serial.EIGHTBITS,
            parity=serial.PARITY_NONE,
            stopbits=serial.STOPBITS_ONE,
            timeout=timeout,
            write_timeout=timeout,
        )
        # TSL-710 command delimiter for this script is CR.
        self.ser.reset_input_buffer()
        self.ser.reset_output_buffer()

    def close(self):
        if self.ser and self.ser.is_open:
            self.ser.close()

    def _write(self, command: str):
        self.ser.write(command.encode("ascii") + b"\r")
        self.ser.flush()

    def _read_cr_response(self) -> str:
        raw = self.ser.read_until(b"\r")
        if not raw:
            raise TimeoutError("No response from TSL-710. Check COM port, USB driver and delimiter.")
        return raw.decode("ascii", errors="replace").strip()

    def query(self, command: str) -> str:
        self._write(command)
        return self._read_cr_response()

    def set_value(self, command: str, value) -> str:
        # TSL-710 setter commands return the set value; consume that response.
        return self.query(f"{command}{value}")

    def write_no_reply(self, command: str):
        # Commands such as SG, SP and SQ do not return a response.
        self._write(command)

    def identify(self) -> str:
        return self.query("*IDN?")

    def configure_step_sweep(self):
        if STOP_WAVELENGTH_NM <= START_WAVELENGTH_NM:
            raise ValueError("STOP_WAVELENGTH_NM must be greater than START_WAVELENGTH_NM.")
        if WAVELENGTH_STEP_NM <= 0:
            raise ValueError("WAVELENGTH_STEP_NM must be positive.")
        if NUMBER_OF_SWEEPS < 1:
            raise ValueError("NUMBER_OF_SWEEPS must be at least 1.")

        # Command Set 2; SM=3 is step, one-way sweep.
        self.set_value("SS", f"{START_WAVELENGTH_NM:.4f}")
        self.set_value("SE", f"{STOP_WAVELENGTH_NM:.4f}")
        self.set_value("SM", "3")
        self.set_value("WW", f"{WAVELENGTH_STEP_NM:.4f}")
        self.set_value("SB", f"{STEP_DWELL_S:.4f}")
        self.set_value("SZ", str(NUMBER_OF_SWEEPS))

    def start_sweep(self):
        self.write_no_reply("SG")

    def status(self) -> str:
        return self.query("SK")

    def wait_until_stopped(self, timeout_s: float):
        start = time.monotonic()
        last_status = None
        while time.monotonic() - start < timeout_s:
            last_status = self.status().strip()
            # TSL status: 0=stop, 1=executing, 2=pause, 3=waiting trigger,
            # 4=setting to sweep start wavelength.
            if last_status == "0":
                return
            time.sleep(0.1)
        raise TimeoutError(f"TSL sweep did not finish in time; last status={last_status!r}")

    def read_wavelength_log(self) -> List[float]:
        count_text = self.query("TN").strip()
        count = int(count_text)
        if count <= 0:
            raise RuntimeError(
                "TSL-710 returned zero wavelength-log points. Confirm that "
                "Output Trigger Mode=Step was configured before the sweep."
            )
        if count > 65535:
            raise RuntimeError("TSL-710 wavelength log is limited to 65535 points.")

        wavelengths = []
        for _ in range(count):
            wavelengths.append(float(self.query("TD").strip()))
        return wavelengths


# ---------------------------- OSA DRIVER ----------------------------

class AQ6375B:
    """AQ6375B remote driver over Ethernet using PyVISA VXI-11."""

    def __init__(self, resource_name: str, timeout_ms: int):
        self.rm = pyvisa.ResourceManager()
        self.inst = self.rm.open_resource(resource_name)
        self.inst.timeout = timeout_ms
        self.inst.write_termination = "\n"
        self.inst.read_termination = "\n"
        self.inst.chunk_size = 1024 * 1024
        self.inst.clear()

    def close(self):
        try:
            self.inst.close()
        finally:
            self.rm.close()

    def identify(self) -> str:
        return self.inst.query("*IDN?").strip()

    def write(self, command: str):
        self.inst.write(command)

    def query(self, command: str) -> str:
        return self.inst.query(command).strip()

    def prepare_single_sample_trigger_sweep(self):
        # Keep trace data transfer in ASCII so it can be parsed reliably.
        self.write(":FORMat:DATA ASCii")
        self.write(":INITiate:SMODe SINGle")
        # The wavelength axis must match the laser sweep.
        self.write(f":SENSe:WAVelength:STARt {START_WAVELENGTH_NM:.6f}NM")
        self.write(f":SENSe:WAVelength:STOP {STOP_WAVELENGTH_NM:.6f}NM")
        # The AQ6375B must already be set to SMPL TRIG on its front panel.
        # INITiate arms/starts the measurement; sample trigger pulses advance it.
        self.write(":INITiate")

    def sampled_points(self) -> int:
        return int(float(self.query(f":TRACe:DATA:SNUMber? {OSA_TRACE}")))

    def wait_for_points(self, expected: int, timeout_s: float):
        start = time.monotonic()
        last_count = 0
        while time.monotonic() - start < timeout_s:
            try:
                last_count = self.sampled_points()
            except Exception:
                # Some firmware versions may not answer while the acquisition
                # is still armed; retry until the timeout.
                pass
            if last_count >= expected:
                return last_count
            time.sleep(0.2)
        raise TimeoutError(
            f"OSA received {last_count}/{expected} expected sample triggers. "
            "Check SMPL TRIG mode, BNC wiring, trigger polarity/level, and dwell time."
        )

    @staticmethod
    def _parse_ascii_values(response: str) -> List[float]:
        # Yokogawa trace responses are comma-separated ASCII numeric values.
        return [float(item) for item in response.replace("\n", "").split(",") if item.strip()]

    def read_trace(self) -> Tuple[List[float], List[float]]:
        x_m = self._parse_ascii_values(self.query(f":TRACe:DATA:X? {OSA_TRACE}"))
        y_dbm = self._parse_ascii_values(self.query(f":TRACe:DATA:Y? {OSA_TRACE}"))
        x_nm = [value * 1e9 for value in x_m]
        return x_nm, y_dbm


# ---------------------------- EXPERIMENT ----------------------------

def expected_laser_points() -> int:
    intervals = (STOP_WAVELENGTH_NM - START_WAVELENGTH_NM) / WAVELENGTH_STEP_NM
    rounded = round(intervals)
    if not math.isclose(intervals, rounded, rel_tol=0, abs_tol=1e-6):
        raise ValueError(
            "The wavelength span must be an integer multiple of WAVELENGTH_STEP_NM."
        )
    return rounded + 1


def save_csv(
    wavelengths_santec: List[float],
    wavelengths_osa: List[float],
    powers_osa_dbm: List[float],
) -> Path:
    OUTPUT_DIRECTORY.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    output_file = OUTPUT_DIRECTORY / f"TSL710_AQ6375B_{stamp}.csv"

    n = max(len(wavelengths_santec), len(wavelengths_osa), len(powers_osa_dbm))
    with output_file.open("w", newline="", encoding="utf-8") as file:
        writer = csv.writer(file)
        writer.writerow([
            "Point",
            "Santec_wavelength_nm",
            "OSA_wavelength_nm",
            "OSA_power_dBm",
            "OSA_minus_Santec_nm",
        ])
        for i in range(n):
            wl_santec = wavelengths_santec[i] if i < len(wavelengths_santec) else ""
            wl_osa = wavelengths_osa[i] if i < len(wavelengths_osa) else ""
            power = powers_osa_dbm[i] if i < len(powers_osa_dbm) else ""
            delta = (
                wl_osa - wl_santec
                if isinstance(wl_osa, float) and isinstance(wl_santec, float)
                else ""
            )
            writer.writerow([i + 1, wl_santec, wl_osa, power, delta])

    return output_file


def main():
    expected_points = expected_laser_points()
    # Conservative timeout: sweep duration plus 2 minutes for instrument overhead.
    sweep_timeout_s = (
        expected_points * STEP_DWELL_S * NUMBER_OF_SWEEPS + 120.0
    )

    santec = None
    osa = None

    try:
        print("Connecting to Santec TSL-710...")
        santec = SantecTSL710(
            SANTEC_COM_PORT, SANTEC_BAUDRATE, SANTEC_TIMEOUT_S
        )
        print("Santec:", santec.identify())

        print("Connecting to Yokogawa AQ6375B over Ethernet...")
        osa = AQ6375B(OSA_RESOURCE, OSA_TIMEOUT_MS)
        print("OSA:", osa.identify())

        print(f"Expected laser/OSA points: {expected_points}")
        print("Configuring Santec step sweep...")
        santec.configure_step_sweep()

        print("Arming/starting OSA acquisition in external sample-trigger mode...")
        osa.prepare_single_sample_trigger_sweep()
        time.sleep(1.0)

        print("Starting Santec sweep. Do not disconnect the trigger cable...")
        santec.start_sweep()
        santec.wait_until_stopped(sweep_timeout_s)
        print("Santec sweep complete.")

        print("Reading Santec wavelength log...")
        wavelengths_santec = santec.read_wavelength_log()
        print(f"Santec logged {len(wavelengths_santec)} wavelength points.")

        print("Waiting for OSA samples...")
        osa_points = osa.wait_for_points(expected_points, sweep_timeout_s)
        print(f"OSA reports {osa_points} sampled points.")

        print("Downloading OSA trace...")
        wavelengths_osa, powers_osa_dbm = osa.read_trace()
        print(
            f"Downloaded {len(wavelengths_osa)} wavelength values and "
            f"{len(powers_osa_dbm)} power values."
        )

        output_file = save_csv(
            wavelengths_santec, wavelengths_osa, powers_osa_dbm
        )
        print(f"\nCSV saved to: {output_file.resolve()}")

        if not (
            len(wavelengths_santec)
            == len(wavelengths_osa)
            == len(powers_osa_dbm)
        ):
            print(
                "\nWARNING: The point counts do not match. Do not assume row-by-row "
                "alignment until the trigger count and OSA sample count are checked."
            )
        else:
            print("Point counts match. Check OSA_minus_Santec_nm before analysis.")

    except KeyboardInterrupt:
        print("\nInterrupted by user.")
        if santec is not None:
            try:
                santec.write_no_reply("SP")
                santec.write_no_reply("SQ")
            except Exception:
                pass
        if osa is not None:
            try:
                osa.write(":ABORt")
            except Exception:
                pass
        raise

    finally:
        if osa is not None:
            osa.close()
        if santec is not None:
            santec.close()


if __name__ == "__main__":
    main()
