
import time

from laser_control import TSL710
import experiment as cfg


def run_experiment():

    laser = TSL710(
        port=cfg.USB_PORT,
        baudrate=cfg.BAUDRATE
    )

    try:
        # Connect
        laser.connect()

        print("\nConfiguring TSL-710...")

        # Configure power control in AUTO mode
        laser.send("AF")

        # Configure optical power
        laser.set_power(cfg.POWER_DBM)

        # Configure sweep
        laser.set_sweep_start(cfg.START_WAVELENGTH)
        laser.set_sweep_stop(cfg.STOP_WAVELENGTH)
        laser.set_sweep_mode(cfg.SWEEP_MODE)
        laser.set_cycles(cfg.NUMBER_OF_CYCLES)
        laser.set_delay(cfg.SWEEP_DELAY)

        if cfg.SWEEP_MODE in (1, 2):
            laser.set_sweep_speed(cfg.SWEEP_SPEED)

        elif cfg.SWEEP_MODE in (3, 4):
            laser.send(f"WW{cfg.STEP_SIZE}")
            laser.send(f"SB{cfg.DWELL_TIME}")

        print("Configuration completed!")

        # Verify configuration
        print("Start:", laser.query("SS"))
        print("Stop:", laser.query("SE"))
        print("Power:", laser.get_power())
        print("Mode:", laser.query("SM"))

        if cfg.ENABLE_LASER:

            input("\nConnect the optical fiber and press ENTER to enable LD...")

            laser.laser_on()

            print("Waiting for laser stabilization...")
            time.sleep(120)

            print("\nStarting wavelength sweep...")

            laser.start_sweep()

            while True:

                status = laser.get_sweep_status()
                cycles = laser.get_completed_sweeps()

                print(
                    f"Sweep status: {status} | "
                    f"Completed cycles: {cycles}"
                )

                if status.strip() == "0":
                    break

                time.sleep(1)

            print("\nSweep completed!")

            print("Final wavelength:", laser.get_wavelength())

            # Turn off LD output after experiment
            laser.laser_off()

    except KeyboardInterrupt:

        print("\nExperiment interrupted!")

        try:
            laser.stop_sweep()
            laser.laser_off()
        except Exception:
            pass

    finally:
        laser.disconnect()


if __name__ == "__main__":
    run_experiment()
