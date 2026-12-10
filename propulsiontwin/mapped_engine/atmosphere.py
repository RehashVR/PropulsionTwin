"""Extended ISA-1976 atmosphere model for 0-20 km altitude.

Implements the U.S. Standard Atmosphere 1976 with all atmospheric layers
up to 20 km:

- Troposphere: 0 - 11 km, lapse rate -6.5 K/km
- Tropopause: 11 - 20 km, isothermal at 216.65 K

Provides ambient static temperature, pressure, density, speed of sound,
and flight-condition derived quantities (stagnation temperature/pressure,
flight velocity).

All units SI: altitude [m], temperature [K], pressure [Pa],
density [kg/m^3], velocity [m/s].

Reference: U.S. Standard Atmosphere, 1976 (NOAA/NASA/USAF).
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from propulsiontwin.constants import G, R_AIR, T_STANDARD, P_STANDARD, GAMMA_AIR


# ---------------------------------------------------------------------------
# ISA-1976 layer definitions (geopotential altitude in meters)
# ---------------------------------------------------------------------------

# Layer base geopotential altitude [m], base temperature [K],
# base pressure [Pa], lapse rate [K/m]
ISA_LAYERS = [
    # h0 [m], T0 [K], P0 [Pa], L [K/m]
    (0.0,       288.15, 101325.0,  -0.0065),  # Troposphere: 0-11 km
    (11000.0,   216.65, 22632.06,   0.0),      # Tropopause: 11-20 km
    (20000.0,   216.65, 5474.89,    0.0010),   # Stratosphere: 20-32 km (not used)
]


@dataclass
class ISAAtmosphere:
    """ISA-1976 atmospheric properties at a given geometric altitude.

    Parameters
    ----------
    altitude_m : float
        Geometric altitude [m]. Must be within [0, 20000] for this model.

    Raises
    ------
    ValueError
        If altitude is outside the valid range [0, 20000] m.
    """

    MAX_ALTITUDE_M = 20000.0

    def __init__(self, altitude_m: float):
        if altitude_m < 0.0:
            raise ValueError(
                f"Altitude {altitude_m} m is below sea level (0 m). "
                f"ISA model valid for 0 to {self.MAX_ALTITUDE_M} m."
            )
        if altitude_m > self.MAX_ALTITUDE_M:
            raise ValueError(
                f"Altitude {altitude_m} m is above {self.MAX_ALTITUDE_M} m. "
                f"ISA model valid for 0 to {self.MAX_ALTITUDE_M} m."
            )
        self.altitude_m = float(altitude_m)
        self._compute()

    def _compute(self):
        """Compute temperature, pressure, density at the altitude using
        the ISA-1976 layer-by-layer integration."""
        h = self.altitude_m
        g0 = G
        R = R_AIR

        # Find the layer containing h
        T = None
        P = None

        for i, (h0, T0, P0, L) in enumerate(ISA_LAYERS):
            h1 = ISA_LAYERS[i + 1][0] if i + 1 < len(ISA_LAYERS) else float('inf')

            if h <= h1:
                if abs(L) < 1e-12:
                    # Isothermal layer
                    T = T0
                    exponent = -g0 * (h - h0) / (R * T0)
                    P = P0 * math.exp(exponent)
                else:
                    # Lapse-rate layer
                    T = T0 + L * (h - h0)
                    exponent = -g0 / (R * L)
                    P = P0 * (T / T0) ** exponent
                break

        # Density
        rho = P / (R * T)

        # Speed of sound
        a = math.sqrt(GAMMA_AIR * R * T)

        self.temperature = T          # [K]
        self.pressure = P             # [Pa]
        self.density = rho            # [kg/m^3]
        self.speed_of_sound = a       # [m/s]

        # Layer index for diagnostics
        self._layer_index = i

    def as_dict(self) -> dict:
        """Return atmospheric properties as a dictionary."""
        return {
            'altitude_m': self.altitude_m,
            'temperature_K': self.temperature,
            'pressure_Pa': self.pressure,
            'density_kgm3': self.density,
            'speed_of_sound_ms': self.speed_of_sound,
        }

    def __repr__(self):
        return (
            f"ISAAtmosphere(altitude_m={self.altitude_m}, "
            f"temperature_K={self.temperature:.2f}, "
            f"pressure_Pa={self.pressure:.1f}, "
            f"density_kgm3={self.density:.4f})"
        )


def isa_properties(altitude_m: float) -> dict:
    """Compute ISA atmospheric properties at a given altitude.

    Convenience wrapper around ISAAtmosphere.

    Parameters
    ----------
    altitude_m : float
        Geometric altitude [m]. Must be within [0, 20000].

    Returns
    -------
    dict
        {
            'altitude_m': float,
            'temperature_K': float,
            'pressure_Pa': float,
            'density_kgm3': float,
            'speed_of_sound_ms': float,
        }

    Raises
    ------
    ValueError
        If altitude is outside the valid range.
    """
    atm = ISAAtmosphere(altitude_m)
    return atm.as_dict()


# ---------------------------------------------------------------------------
# Flight conditions
# ---------------------------------------------------------------------------

@dataclass
class FlightConditions:
    """Flight and inlet conditions for a turbojet operating point.

    Computes ambient and flight-total conditions from altitude and Mach
    using the ISA-1976 atmosphere model.

    Parameters
    ----------
    altitude_m : float
        Geometric altitude [m].
    mach : float
        Flight Mach number [-].
    inlet_recovery : float
        Inlet pressure recovery factor Pt_inlet/Pt_ambient (1.0 = ideal).
        Default 1.0 (idealized assumption, clearly labeled).
    """

    def __init__(
        self,
        altitude_m: float,
        mach: float,
        inlet_recovery: float = 1.0,
    ):
        if altitude_m < 0:
            raise ValueError(f"Altitude must be non-negative, got {altitude_m}")
        if mach < 0:
            raise ValueError(f"Mach must be non-negative, got {mach}")
        if not (0.0 < inlet_recovery <= 1.0):
            raise ValueError(
                f"Inlet recovery must be in (0, 1], got {inlet_recovery}"
            )

        self.altitude_m = float(altitude_m)
        self.mach = float(mach)
        self.inlet_recovery = float(inlet_recovery)

        # Ambient conditions from ISA
        atm = ISAAtmosphere(altitude_m)
        self.T_ambient = atm.temperature       # [K] static
        self.P_ambient = atm.pressure          # [Pa] static
        self.rho_ambient = atm.density         # [kg/m^3] static
        self.a_ambient = atm.speed_of_sound    # [m/s]

        # Flight velocity
        self.V_flight = mach * self.a_ambient  # [m/s]

        # Ambient stagnation (total) conditions
        if mach > 0:
            self.Tt_ambient = self.T_ambient * (1.0 + (GAMMA_AIR - 1.0) / 2.0 * mach ** 2)
            self.Pt_ambient = self.P_ambient * (1.0 + (GAMMA_AIR - 1.0) / 2.0 * mach ** 2) ** (
                GAMMA_AIR / (GAMMA_AIR - 1.0)
            )
        else:
            self.Tt_ambient = self.T_ambient
            self.Pt_ambient = self.P_ambient

        # Inlet conditions (station 1) with pressure recovery
        # Inlet total pressure: Pt1 = inlet_recovery * Pt_ambient
        # Inlet total temperature: Tt1 = Tt_ambient (adiabatic inlet)
        self.Tt1 = self.Tt_ambient
        self.Pt1 = inlet_recovery * self.Pt_ambient

        # Inlet static conditions (from total, using flight Mach)
        if mach > 0:
            self.T1 = self.Tt1 / (1.0 + (GAMMA_AIR - 1.0) / 2.0 * mach ** 2)
            self.P1 = self.Pt1 / (1.0 + (GAMMA_AIR - 1.0) / 2.0 * mach ** 2) ** (
                GAMMA_AIR / (GAMMA_AIR - 1.0)
            )
        else:
            self.T1 = self.Tt1
            self.P1 = self.Pt1

        self.rho1 = self.P1 / (R_AIR * self.T1)

    def as_dict(self) -> dict:
        """Return flight conditions as a dictionary."""
        return {
            'altitude_m': self.altitude_m,
            'mach': self.mach,
            'inlet_recovery': self.inlet_recovery,
            # Ambient static
            'T_ambient_K': self.T_ambient,
            'P_ambient_Pa': self.P_ambient,
            'rho_ambient_kgm3': self.rho_ambient,
            'a_ambient_ms': self.a_ambient,
            # Flight
            'V_flight_ms': self.V_flight,
            # Ambient total
            'Tt_ambient_K': self.Tt_ambient,
            'Pt_ambient_Pa': self.Pt_ambient,
            # Inlet (station 1) total
            'Tt1_K': self.Tt1,
            'Pt1_Pa': self.Pt1,
            # Inlet static
            'T1_K': self.T1,
            'P1_Pa': self.P1,
            'rho1_kgm3': self.rho1,
        }