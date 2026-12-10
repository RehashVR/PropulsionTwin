"""International Standard Atmosphere (ISA-1976) model.

Provides atmospheric properties (temperature, pressure, density) as a
function of geometric altitude for the troposphere (0 to 11 km).

The model uses the standard ISA-1976 tropospheric lapse-rate equations:

    T = T_sl - L * h
    P = P_sl * (T / T_sl) ** (g0 / (R_air * L))
    rho = P / (R_air * T)

where:
    T_sl   = 288.15 K  (sea-level standard temperature)
    P_sl   = 101325 Pa (sea-level standard pressure)
    L      = 0.0065 K/m (temperature lapse rate)
    g0     = 9.80665 m/s^2 (standard gravity)
    R_air  = 287.058 J/(kg·K) (specific gas constant for air)

Altitudes outside the 0–11 km validity range are rejected rather than
silently extrapolated.

All units are SI: altitude [m], temperature [K], pressure [Pa],
density [kg/m^3].
"""

import math

from propulsiontwin.constants import (
    G, R_AIR, T_STANDARD, P_STANDARD,
)

# ---------------------------------------------------------------------------
# ISA-1976 troposphere constants (0 to 11 km)
# ---------------------------------------------------------------------------

ISA_T_SL = T_STANDARD          # Sea-level standard temperature [K]
ISA_P_SL = P_STANDARD          # Sea-level standard pressure [Pa]
ISA_LAPSE_RATE = 0.0065        # Temperature lapse rate [K/m]
ISA_G0 = G                     # Standard gravity [m/s^2]
ISA_R_AIR = R_AIR              # Specific gas constant for air [J/(kg·K)]
ISA_TROPOSPHERE_TOP = 11000.0  # Top of troposphere [m]


class ISAAtmosphere:
    """ISA-1976 atmospheric model for the troposphere (0–11 km).

    Parameters
    ----------
    altitude_m : float
        Geometric altitude [m]. Must be within [0, 11000].

    Raises
    ------
    ValueError
        If altitude is outside the valid range.
    """

    def __init__(self, altitude_m):
        if altitude_m < 0.0:
            raise ValueError(
                f"Altitude {altitude_m} m is below sea level (0 m). "
                f"ISA model valid for 0 to 11000 m."
            )
        if altitude_m > ISA_TROPOSPHERE_TOP:
            raise ValueError(
                f"Altitude {altitude_m} m is above the troposphere "
                f"(11000 m). ISA model valid for 0 to 11000 m."
            )
        self.altitude_m = float(altitude_m)
        self._compute()

    def _compute(self):
        """Compute temperature, pressure, and density at the altitude."""
        h = self.altitude_m

        # Temperature: T = T_sl - L * h
        self.temperature = ISA_T_SL - ISA_LAPSE_RATE * h

        # Pressure: P = P_sl * (T / T_sl) ** (g0 / (R_air * L))
        exponent = ISA_G0 / (ISA_R_AIR * ISA_LAPSE_RATE)
        self.pressure = ISA_P_SL * (self.temperature / ISA_T_SL) ** exponent

        # Density: rho = P / (R_air * T)
        self.density = self.pressure / (ISA_R_AIR * self.temperature)

        # Speed of sound: a = sqrt(gamma * R * T)
        from propulsiontwin.constants import GAMMA_AIR
        self.speed_of_sound = math.sqrt(GAMMA_AIR * ISA_R_AIR * self.temperature)

    def as_dict(self):
        """Return atmospheric properties as a dictionary.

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
        """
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


def isa_properties(altitude_m):
    """Compute ISA atmospheric properties at a given altitude.

    Convenience wrapper around ISAAtmosphere.

    Parameters
    ----------
    altitude_m : float
        Geometric altitude [m]. Must be within [0, 11000].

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


def isa_temperature(altitude_m):
    """Return ISA temperature at altitude [K]."""
    return ISAAtmosphere(altitude_m).temperature


def isa_pressure(altitude_m):
    """Return ISA pressure at altitude [Pa]."""
    return ISAAtmosphere(altitude_m).pressure


def isa_density(altitude_m):
    """Return ISA density at altitude [kg/m^3]."""
    return ISAAtmosphere(altitude_m).density