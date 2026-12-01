
# =====================================
# TSL-710 EXPERIMENT CONFIGURATION
# =====================================

# USB communication
USB_PORT = "COM5"
BAUDRATE = 9600

# Wavelength configuration (nm)
START_WAVELENGTH = 1500.0
STOP_WAVELENGTH = 1600.0

# Optical power (dBm)
POWER_DBM = 0.0

# Sweep configuration
SWEEP_SPEED = 10.0       # nm/s
NUMBER_OF_CYCLES = 5
SWEEP_DELAY = 1.0        # seconds

# Sweep modes:
# 1 = Continuous one-way
# 2 = Continuous two-way
# 3 = Step one-way
# 4 = Step two-way

SWEEP_MODE = 1

# Step configuration (only for step mode)
STEP_SIZE = 0.1          # nm
DWELL_TIME = 0.5         # seconds

# Laser output
ENABLE_LASER = True
