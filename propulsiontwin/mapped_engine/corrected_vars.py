"""Corrected flow and speed transformations for turbojet map-based modeling.

Implements standard corrected variable relationships used in gas turbine
performance maps:

    theta = Tt / T_std          (temperature ratio)
    delta = Pt / P_std          (pressure ratio)
    Wc    = W * sqrt(theta) / delta   (corrected mass flow)
    Nc    = N / sqrt(theta)           (corrected shaft speed)

Reference conditions follow pyCycle convention:
- T_std = 518.67 degR = 288.15 K (sea-level standard temperature)
- P_std = 14.696 psi = 101325 Pa (sea-level standard pressure)

All units SI: temperature [K], pressure [Pa], mass flow [kg/s], speed [rpm].
"""

from __future__ import annotations

import math

# Standard reference conditions (sea level standard, SI)
T_STD_K = 288.15      # Standard temperature [K] (= 518.67 degR)
P_STD_PA = 101325.0   # Standard pressure [Pa] (= 14.696 psi)


def corrected_flow(W_kg_s: float, Tt_K: float, Pt_Pa: float) -> float:
    """Compute corrected mass flow.

    Parameters
    ----------
    W_kg_s : float
        Mass flow rate [kg/s].
    Tt_K : float
        Inlet total temperature [K].
    Pt_Pa : float
        Inlet total pressure [Pa].

    Returns
    -------
    float
        Corrected mass flow [kg/s].

    Notes
    -----
    Wc = W * sqrt(theta) / delta
    where theta = Tt/T_std, delta = Pt/P_std.
    """
    if W_kg_s < 0:
        raise ValueError(f"Mass flow must be non-negative, got {W_kg_s}")
    if Tt_K <= 0:
        raise ValueError(f"Total temperature must be positive, got {Tt_K}")
    if Pt_Pa <= 0:
        raise ValueError(f"Total pressure must be positive, got {Pt_Pa}")

    theta = Tt_K / T_STD_K
    delta = Pt_Pa / P_STD_PA
    return W_kg_s * math.sqrt(theta) / delta


def corrected_speed(N_rpm: float, Tt_K: float) -> float:
    """Compute corrected shaft speed.

    Parameters
    ----------
    N_rpm : float
        Shaft speed [rpm].
    Tt_K : float
        Inlet total temperature [K].

    Returns
    -------
    float
        Corrected shaft speed [rpm].

    Notes
    -----
    Nc = N / sqrt(theta)
    where theta = Tt/T_std.
    """
    if N_rpm < 0:
        raise ValueError(f"Shaft speed must be non-negative, got {N_rpm}")
    if Tt_K <= 0:
        raise ValueError(f"Total temperature must be positive, got {Tt_K}")

    theta = Tt_K / T_STD_K
    return N_rpm / math.sqrt(theta)


def uncorrect_flow(Wc_kg_s: float, Tt_K: float, Pt_Pa: float) -> float:
    """Compute actual mass flow from corrected mass flow.

    Parameters
    ----------
    Wc_kg_s : float
        Corrected mass flow [kg/s].
    Tt_K : float
        Inlet total temperature [K].
    Pt_Pa : float
        Inlet total pressure [Pa].

    Returns
    -------
    float
        Actual mass flow [kg/s].
    """
    if Wc_kg_s < 0:
        raise ValueError(f"Corrected mass flow must be non-negative, got {Wc_kg_s}")
    if Tt_K <= 0:
        raise ValueError(f"Total temperature must be positive, got {Tt_K}")
    if Pt_Pa <= 0:
        raise ValueError(f"Total pressure must be positive, got {Pt_Pa}")

    theta = Tt_K / T_STD_K
    delta = Pt_Pa / P_STD_PA
    return Wc_kg_s * delta / math.sqrt(theta)


def uncorrect_speed(Nc_rpm: float, Tt_K: float) -> float:
    """Compute actual shaft speed from corrected shaft speed.

    Parameters
    ----------
    Nc_rpm : float
        Corrected shaft speed [rpm].
    Tt_K : float
        Inlet total temperature [K].

    Returns
    -------
    float
        Actual shaft speed [rpm].
    """
    if Nc_rpm < 0:
        raise ValueError(f"Corrected shaft speed must be non-negative, got {Nc_rpm}")
    if Tt_K <= 0:
        raise ValueError(f"Total temperature must be positive, got {Tt_K}")

    theta = Tt_K / T_STD_K
    return Nc_rpm * math.sqrt(theta)


def theta_ratio(Tt_K: float) -> float:
    """Temperature ratio theta = Tt / T_std."""
    if Tt_K <= 0:
        raise ValueError(f"Total temperature must be positive, got {Tt_K}")
    return Tt_K / T_STD_K


def delta_ratio(Pt_Pa: float) -> float:
    """Pressure ratio delta = Pt / P_std."""
    if Pt_Pa <= 0:
        raise ValueError(f"Total pressure must be positive, got {Pt_Pa}")
    return Pt_Pa / P_STD_PA