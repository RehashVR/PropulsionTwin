"""Thermodynamic station state definitions for turbojet engine.

Every station is explicitly defined with a unique identifier.
Each station carries both static and stagnation property pairs.

Stations convention:
- Static properties: T, P, rho, V, Mach, etc.
- Stagnation (total) properties: T0, P0, etc.
- Subscript '0' denotes stagnation/isolation condition.
- Station indices follow standard turbojet notation.
"""

# Turbojet engine station numbering (standard notation):
#
#   0   inlet freestream (far field)
#   1   inlet exit / compressor inlet
#   2   compressor exit
#   3   combustor exit / turbine inlet
#   4   turbine exit
#   5   nozzle inlet
#   exit   nozzle exit

# Station naming: {index}_{property}_{static|stagnation}
# Example: station_1_T static temperature at station 1
#          station_1_T0 stagnation temperature at station 1

# -- Inlet / Freestream Station --
# Station 0: Freestream / inlet free-stream
# Properties: Mach number, altitude, temperature, pressure, density, velocity

STATION_0 = "0"
# Static properties at station 0
T_0_static = "T0"  # static temperature [K] - actually this is freestream static
P_0_static = "P0"  # static pressure [Pa]
rho_0_static = "rho0"  # static density [kg/m3]
V_0 = "V0"  # velocity [m/s]
M_0 = "M0"  # Mach number [-]

# Stagnation (total) properties at station 0 freestream
T_0_stag = "T0"  # stagnation temperature [K] 
P_0_stag = "P0"  # stagnation pressure [Pa]
# Note: station 0 static and stagnation are the same at M=0, differ at M>0

# -- Compressor Inlet Station --
# Station 1: Compressor inlet (after inlet)
STATION_1 = "1"
# Static properties at station 1
T_1 = "T1"  # static temperature [K]
P_1 = "P1"  # static pressure [Pa]
rho_1 = "rho1"  # static density [kg/m3]
V_1 = "V1"  # velocity [m/s]
M_1 = "M1"  # Mach number [-]

# Stagnation properties at station 1
T_1_0 = "T1_0"  # stagnation temperature [K]
P_1_0 = "P1_0"  # stagnation pressure [Pa]

# -- Compressor Exit Station --
# Station 2: Compressor exit
STATION_2 = "2"
# Static properties at station 2
T_2 = "T2"  # static temperature [K]
P_2 = "P2"  # static pressure [Pa]
rho_2 = "rho2"  # static density [kg/m3]
V_2 = "V2"  # velocity [m/s]
M_2 = "M2"  # Mach number [-]

# Stagnation properties at station 2
T_2_0 = "T2_0"  # stagnation temperature [K]
P_2_0 = "P2_0"  # stagnation pressure [Pa]

# -- Turbine Inlet / Combustor Exit Station --
# Station 3: Combustor exit / turbine inlet
STATION_3 = "3"
# Static properties at station 3
T_3 = "T3"  # static temperature [K]
P_3 = "P3"  # static pressure [Pa]
rho_3 = "rho3"  # static density [kg/m3]
V_3 = "V3"  # velocity [m/s]
M_3 = "M3"  # Mach number [-]

# Stagnation properties at station 3
T_3_0 = "T3_0"  # stagnation temperature [K]
P_3_0 = "P3_0"  # stagnation pressure [Pa]

# -- Turbine Exit Station --
# Station 4: Turbine exit
STATION_4 = "4"
# Static properties at station 4
T_4 = "T4"  # static temperature [K]
P_4 = "P4"  # static pressure [Pa]
rho_4 = "rho4"  # static density [kg/m3]
V_4 = "V4"  # velocity [m/s]
M_4 = "M4"  # Mach number [-]

# Stagnation properties at station 4
T_4_0 = "T4_0"  # stagnation temperature [K]
P_4_0 = "P4_0"  # stagnation pressure [Pa]

# -- Nozzle Inlet Station --
# Station 5: Nozzle inlet
STATION_5 = "5"
# Static properties at station 5
T_5 = "T5"  # static temperature [K]
P_5 = "P5"  # static pressure [Pa]
rho_5 = "rho5"  # static density [kg/m3]
V_5 = "V5"  # velocity [m/s]
M_5 = "M5"  # Mach number [-]

# Stagnation properties at station 5
T_5_0 = "T5_0"  # stagnation temperature [K]
P_5_0 = "P5_0"  # stagnation pressure [Pa]

# -- Nozzle Exit Station --
# Station exit: Nozzle exit
STATION_EXIT = "exit"
# Static properties at nozzle exit
T_exit = "Te"  # static temperature [K]
P_exit = "Pe"  # static pressure [Pa]
rho_exit = "rhoe"  # static density [kg/m3]
V_exit = "Ve"  # exit velocity [m/s]
M_exit = "Me"  # exit Mach number [-]
F_exit = "Fe"  # exit pressure thrust [N]

# Fuel station (combustor fuel inlet)
STATION_FUEL = "fuel"
# Fuel mass flow rate [kg/s]
Wfuel = "Wfuel"


# ---------------------------------------------------------------------------
# Station property accessors
# ---------------------------------------------------------------------------

def station_temp(station, stagnation=False):
    """Return temperature label for given station.

    Parameters
    ----------
    station : str
        Station index string (e.g. '1', '2', '3').
    stagnation : bool
        If True, return stagnation temperature label.

    Returns
    -------
    str
        Property label name.
    """
    key = station if not stagnation else f"{station}_0"
    return f"T_{key}"


def station_pressure(station, stagnation=False):
    """Return pressure label for given station.

    Parameters
    ----------
    station : str
        Station index string.
    stagnation : bool
        If True, return stagnation pressure label.
    """
    key = station if not stagnation else f"{station}_0"
    return f"P_{key}"


def station_density(station, stagnation=False):
    """Return density label for given station.

    Parameters
    ----------
    station : str
        Station index string.
    stagnation : bool
        If True, return stagnation density label.
    """
    key = station if not stagnation else f"{station}_0"
    return f"rho_{key}"


def station_velocity(station):
    """Return velocity label for given station.

    Parameters
    ----------
    station : str
        Station index string.
    """
    return f"V_{station}"


def station_mach(station):
    """Return Mach number label for given station.

    Parameters
    ----------
    station : str
        Station index string.
    """
    return f"M_{station}"


# ---------------------------------------------------------------------------
# Helpful station pairing for property relations
# ---------------------------------------------------------------------------

# Inlet: relates freestation static to stagnation via flight Mach
INLET_PROPERTIES = {
    "station": STATION_0,
    "mach_key": "M0",
    "temp_static": "T0",  # freestream static temperature
    "temp_stagnation": "T0",  # freestream stagnation temperature
    "pressure_static": "P0",  # freestream static pressure
    "pressure_stagnation": "P0",  # freestream stagnation pressure
}

# Compressor entry: Mach 1 -> stagnation temp rise
COMPRESSOR_PROPERTIES = {
    "station": STATION_1,
    "inlet_mach": "M1",
    "temp_static": "T1",
    "temp_stagnation": "T1_0",
    "pressure_static": "P1",
    "pressure_stagnation": "P1_0",
}

# Turbine inlet: combustion adds heat, fuel mass added
TURBINE_INLET_PROPERTIES = {
    "station": STATION_3,
    "inlet_mach": "M3",
    "temp_static": "T3",
    "temp_stagnation": "T3_0",
    "pressure_static": "P3",
    "pressure_stagnation": "P3_0",
}

# Nozzle: choking check based at station 5 / exit
NOZZLE_PROPERTIES = {
    "station": STATION_5,
    "inlet_mach": "M5",
    "temp_static": "T5",
    "temp_stagnation": "T5_0",
    "pressure_static": "P5",
    "pressure_stagnation": "P5_0",
}