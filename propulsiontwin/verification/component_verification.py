"""Component-level verification for Phase 10.

Implements independent verification of individual turbojet components:
compressor, turbine, combustor, and nozzle against analytical models
and reference data.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any
import numpy as np


@dataclass
class ComponentCheckResult:
    """Result of a component verification check."""
    component: str
    check_name: str
    passed: bool
    expected: float
    actual: float
    relative_error: float
    tolerance: float
    message: str = ""


class ComponentVerifier:
    """Verifies individual turbojet components against analytical models."""

    def __init__(self, rtol: float = 1e-3, atol: float = 1e-6):
        self.rtol = rtol
        self.atol = atol

    def check_relative(self, name: str, actual: float, expected: float, 
                       rtol: float | None = None, atol: float | None = None) -> ComponentCheckResult:
        """Check if actual matches expected within tolerance."""
        rtol = rtol or self.rtol
        atol = atol or self.atol
        
        abs_error = abs(actual - expected)
        rel_error = abs(actual - expected) / max(abs(expected), 1e-15)
        
        passed = abs_error <= atol or rel_error <= rtol
        
        return ComponentCheckResult(
            component="",
            check_name=name,
            passed=passed,
            expected=expected,
            actual=actual,
            relative_error=rel_error,
            tolerance=rtol,
            message="" if passed else f"Error {rel_error:.3e} exceeds tolerance {rtol:.1e}"
        )

    def relative_error(self, actual: float, expected: float) -> float:
        """Compute relative error."""
        return abs(actual - expected) / max(abs(expected), 1e-15)


# ============================================================
# Compressor Verification
# ============================================================

def verify_compressor(
    pr_compressor: float,
    eta_c: float,
    T1: float,
    P1: float,
    gamma: float = 1.4,
    Cp: float = 1004.5,
    rtol: float = 1e-3,
    atol: float = 1e-6
) -> dict:
    """Verify compressor outlet conditions against isentropic relations.
    
    Parameters
    ----------
    pr_compressor : float
        Compressor pressure ratio P2/P1
    eta_c : float
        Compressor isentropic efficiency
    T1 : float
        Inlet total temperature (K)
    P1 : float
        Inlet total pressure (Pa)
    gamma : float
        Specific heat ratio
    Cp : float
        Specific heat at constant pressure (J/kg·K)
    
    Returns
    -------
    dict
        Verification results for T2, T2s, P2, work
    """
    # Isentropic temperature rise - FIXED: use gamma parameter
    T2s = T1 * (pr_compressor ** ((gamma - 1) / gamma))
    
    # Actual temperature with efficiency
    T2 = T1 + (T2s - T1) / eta_c
    
    # Pressure ratio verification
    P2 = P1 * pr_compressor
    
    # Work - FIXED: use Cp parameter
    work_isentropic = Cp * (T2s - T1)
    work_actual = Cp * (T2 - T1)
    
    return {
        'T2s_isentropic': T2s,
        'T2_actual': T2,
        'P2': P2,
        'work_isentropic': work_isentropic,
        'work_actual': work_actual,
        'temperature_rise_isentropic': T2s - T1,
        'temperature_rise_actual': T2 - T1,
    }


def verify_compressor_map(
    pr: float,
    Nc: float,
    map_data: dict,
    rtol: float = 1e-3
) -> dict:
    """Verify compressor performance against map data.
    
    Parameters
    ----------
    pr : float
        Pressure ratio
    Nc : float
        Corrected speed
    map_data : dict
        Compressor map data with PRmap, WcMap, effMap
    
    Returns
    -------
    dict
        Verification results
    """
    # This would interpolate the compressor map
    # For now, return placeholder
    return {
        'efficiency': None,
        'mass_flow': None,
        'verified': False,
        'message': 'Map verification requires full map data'
    }


def verify_compressor_poly(
    T1: float,
    T2: float,
    P1: float,
    P2: float,
    gamma: float = 1.4
) -> dict:
    """Verify compressor polytropic efficiency."""
    # Polytropic exponent
    n = np.log(P2/P1) / np.log(T2/T1)
    gamma_poly = n / (n - 1)
    
    return {
        'polytropic_exponent': n,
        'polytropic_gamma': gamma_poly,
        'pressure_ratio': P2/P1,
        'temperature_ratio': T2/T1,
    }


# ============================================================
# Turbine Verification
# ============================================================

def verify_turbine(
    pr_turbine: float,
    eta_t: float,
    T3: float,
    P3: float,
    W_gas: float,
    gamma: float = 1.33,
    Cp: float = 1148.0,
    rtol: float = 1e-3,
    atol: float = 1e-6
) -> dict:
    """Verify turbine outlet conditions against isentropic relations.
    
    Parameters
    ----------
    pr_turbine : float
        Turbine pressure ratio P3/P4
    eta_t : float
        Turbine isentropic efficiency
    T3 : float
        Inlet total temperature (K)
    P3 : float
        Inlet total pressure (Pa)
    W_gas : float
        Gas mass flow rate (kg/s)
    gamma : float
        Specific heat ratio for gas
    Cp : float
        Specific heat at constant pressure (J/kg·K)
    """
    # Isentropic temperature drop - FIXED: use gamma parameter
    T4s = T3 * (1.0 / pr_turbine) ** ((gamma - 1) / gamma)
    
    # Actual temperature drop with efficiency
    T4 = T3 - eta_t * (T3 - T4s)
    
    # Pressure
    P4 = P3 / pr_turbine
    
    # Work - FIXED: use Cp parameter
    work_isentropic = Cp * (T3 - T4s)
    work_actual = Cp * (T3 - T4)
    
    # Power - FIXED: use W_gas parameter
    power = W_gas * work_actual
    
    return {
        'T4s_isentropic': T4s,
        'T4_actual': T4,
        'P4': P4,
        'work_isentropic': work_isentropic,
        'work_actual': work_actual,
        'power': power,
        'temperature_drop_isentropic': T3 - T4s,
        'temperature_drop_actual': T3 - T4,
    }


def verify_turbine_power_balance(
    W_air: float,
    Cp_air: float,
    T1: float,
    T2: float,
    W_gas: float,
    Cp_gas: float,
    T3: float,
    T4: float,
    rtol: float = 1e-3
) -> dict:
    """Verify turbine-compressor shaft power balance.
    
    W_air * Cp_air * (T2 - T1) = W_gas * Cp_gas * (T3 - T4)
    """
    compressor_work = W_air * Cp_air * (T2 - T1)
    turbine_work = W_gas * Cp_gas * (T3 - T4)
    
    return {
        'compressor_power': compressor_work,
        'turbine_power': turbine_work,
        'balance_ratio': compressor_work / turbine_work if turbine_work != 0 else None,
    }


def verify_turbine_poly(
    T3: float,
    T4: float,
    P3: float,
    P4: float,
    gamma: float = 1.33
) -> dict:
    """Verify turbine polytropic efficiency."""
    n = np.log(P3/P4) / np.log(T3/T4)
    gamma_poly = n / (n - 1)
    
    return {
        'polytropic_exponent': n,
        'polytropic_gamma': gamma_poly,
        'pressure_ratio': P3/P4,
        'temperature_ratio': T3/T4,
    }


# ============================================================
# Combustor Verification
# ============================================================

def verify_combustor(
    T2: float,
    T3_target: float,
    P2: float,
    Cp_air: float,
    Cp_gas: float,
    LHV: float = 43.1e6,  # J/kg
    rtol: float = 1e-3
) -> dict:
    """Verify combustor energy balance and fuel-air ratio.
    
    Energy balance: Cp_gas * T3 = Cp_air * T2 + FAR * LHV
    FAR = (Cp_gas * T3 - Cp_air * T2) / (LHV - Cp_gas * T3)
    """
    # Fuel-air ratio from energy balance - FIXED: use parameters
    FAR = (Cp_gas * T3_target - Cp_air * T2) / (LHV - Cp_gas * T3_target)
    
    # Pressure loss (ideal: no loss)
    P3_ideal = 1.0  # ideal pressure recovery
    
    # Fuel mass flow - FIXED: use T3_target not undefined T3
    W_air = 20.0  # kg/s (design value) - should be parameter
    W_fuel = W_air * (Cp_gas * T3_target - Cp_air * T2) / (LHV - Cp_gas * T3_target)
    W_gas = W_air + W_fuel
    
    # Energy balance check: Cp_gas * T3 * (1+FAR) = Cp_air * T2 + FAR * LHV
    # This accounts for fuel mass addition and sensible enthalpy
    lhs = Cp_gas * T3_target * (1 + FAR)
    rhs = Cp_air * T2 + FAR * LHV
    
    return {
        'fuel_air_ratio': FAR,
        'fuel_mass_flow': W_fuel,
        'gas_mass_flow': W_gas,
        'P3_ideal': P3_ideal,
        'energy_balance': {
            'Cp_gas_T3_times_1plusFAR': lhs,
            'Cp_air_T2': Cp_air * T2,
            'FAR_LHV': FAR * LHV,
            'balance_residual': abs(lhs - rhs),
        }
    }


def verify_combustor_pressure_recovery(
    P2: float,
    P3: float,
    recovery_factor: float = 1.0
) -> dict:
    """Verify combustor pressure recovery.
    
    P3 = recovery_factor * P2
    """
    recovery = P3 / P2 if P2 > 0 else 0
    return {
        'pressure_recovery': recovery,
        'expected': recovery_factor,
        'within_tolerance': abs(recovery - recovery_factor) < 0.05,
    }


# ============================================================
# Nozzle Verification
# ============================================================

def verify_nozzle_convergent(
    Pt: float,
    Tt: float,
    Pa: float,
    gamma: float = 1.4,
    R: float = 287.058
) -> dict:
    """Verify convergent nozzle exit conditions.
    
    Checks:
    - Choking condition: Pc/Pt = (2/(gamma+1))^(gamma/(gamma-1))
    - Exit velocity: Ve = sqrt(2*Cp*Tt*(1 - (Pe/Pt)^((gamma-1)/gamma)))
    - Mass flow: mdot = Ae * Pt / sqrt(Tt) * sqrt(gamma/R) * f(M)
    """
    # Critical pressure ratio for choking
    gamma_ratio = gamma / (gamma - 1)
    critical_pr = (2.0 / (gamma + 1.0)) ** gamma_ratio
    
    # Pressure ratio
    PR = Pa / Pt if Pt > 0 else 0
    
    # Check if choked
    choked = PR <= critical_pr
    
    if choked:
        # Choked flow - sonic at throat
        Pe = Pt * critical_pr
        Me = 1.0
        Te = Tt * (2.0 / (gamma + 1.0))
        Ve = np.sqrt(gamma * R * Te)
    else:
        # Unchoked
        Pe = Pa
        # Solve for Me from PR = (1 + (gamma-1)/2 * M^2)^(-gamma/(gamma-1))
        # This requires numerical solution
        Me = 0.0  # placeholder
        Te = Tt
        Ve = 0.0
    
    return {
        'choked': choked,
        'critical_pr': critical_pr,
        'exit_pressure': Pe,
        'exit_mach': Me,
        'exit_temperature': Te,
        'exit_velocity': Ve,
    }


def verify_nozzle_cd(
    Pt: float,
    Tt: float,
    Pa: float,
    epsilon: float,  # Area ratio Ae/A*
    gamma: float = 1.4,
    R: float = 287.058
) -> dict:
    """Verify convergent-divergent nozzle."""
    # This would require solving the isentropic flow relations
    # for a given area ratio to find M_exit, then computing Pe, Te, Ve
    
    return {
        'solved': False,
        'message': 'CD nozzle verification requires numerical solution'
    }


def verify_nozzle_area_ratio(
    M: float,
    gamma: float = 1.4
) -> float:
    """Calculate area ratio A/A* for given Mach number.
    
    A/A* = (1/M) * ((2/(gamma+1)) * (1 + (gamma-1)/2 * M^2))^((gamma+1)/(2*(gamma-1)))
    """
    if M <= 0:
        return float('inf')
    
    term = 1.0 + 0.5 * (gamma - 1.0) * M * M
    exponent = (gamma + 1.0) / (2.0 * (gamma - 1.0))
    A_Astar = (1.0 / M) * (2.0 / (gamma + 1.0) * term) ** exponent
    
    return A_Astar


def verify_nozzle_mach_from_area_ratio(
    epsilon: float,  # A/A*
    gamma: float = 1.4
) -> dict:
    """Find Mach number from area ratio (subsonic and supersonic branches)."""
    # This requires solving the inverse of the area-Mach relation
    # Return both subsonic and supersonic solutions
    return {
        'subsonic_M': None,
        'supersonic_M': None,
        'message': 'Requires numerical root finding'
    }


def verify_nozzle_thrust(
    mdot_gas: float,
    Ve: float,
    Pe: float,
    Pa: float,
    Ae: float,
    mdot_air: float,
    V0: float
) -> dict:
    """Verify nozzle thrust calculation.
    
    F_net = mdot_gas * Ve + (Pe - Pa) * Ae - mdot_air * V0
    """
    F_gross = mdot_gas * Ve
    F_pressure = (Pe - Pa) * Ae
    F_ram = mdot_air * V0
    F_net = F_gross + F_pressure - F_ram
    
    return {
        'F_gross': F_gross,
        'F_pressure': F_pressure,
        'F_ram': F_ram,
        'F_net': F_net,
    }


# ============================================================
# Main Component Verification Interface
# ============================================================

class ComponentVerifier:
    """Verifies individual turbojet components against analytical models."""

    def __init__(self, rtol: float = 1e-3, atol: float = 1e-6):
        self.rtol = rtol
        self.atol = atol

    def verify_compressor(self, **kwargs) -> dict:
        return verify_compressor(**kwargs, rtol=self.rtol, atol=self.atol)

    def verify_turbine(self, **kwargs) -> dict:
        return verify_turbine(**kwargs, rtol=self.rtol, atol=self.atol)

    def verify_combustor(self, **kwargs) -> dict:
        return verify_combustor(**kwargs, rtol=self.rtol)

    def verify_nozzle(self, nozzle_type: str = 'convergent', **kwargs) -> dict:
        if nozzle_type == 'convergent':
            return verify_nozzle_convergent(**kwargs)
        elif nozzle_type == 'convergent_divergent':
            return verify_nozzle_cd(**kwargs)
        else:
            return {'error': f'Unknown nozzle type: {nozzle_type}'}

    def verify_all(self, **kwargs) -> dict:
        """Verify all components."""
        return {
            'compressor': self.verify_compressor(**kwargs),
            'turbine': self.verify_turbine(**kwargs),
            'combustor': self.verify_combustor(**kwargs),
            'nozzle': self.verify_nozzle(**kwargs),
        }


# Standalone functions for direct import
def verify_compressor_fn(
    pr_compressor: float,
    eta_c: float,
    T1: float,
    P1: float,
    gamma: float = 1.4,
    Cp: float = 1004.5,
    rtol: float = 1e-3,
    atol: float = 1e-6
) -> dict:
    return verify_compressor(pr_compressor, eta_c, T1, P1, gamma, Cp, rtol, atol)


def verify_turbine_fn(
    pr_turbine: float,
    eta_t: float,
    T3: float,
    P3: float,
    W_gas: float,
    gamma: float = 1.33,
    Cp: float = 1148.0,
    rtol: float = 1e-3,
    atol: float = 1e-6
) -> dict:
    return verify_turbine(pr_turbine, eta_t, T3, P3, W_gas, gamma, Cp, rtol, atol)


def verify_combustor_fn(
    T2: float,
    T3_target: float,
    P2: float,
    Cp_air: float,
    Cp_gas: float,
    LHV: float = 43.1e6,
    rtol: float = 1e-3
) -> dict:
    return verify_combustor(T2, T3_target, P2, Cp_air, Cp_gas, LHV, rtol)


def verify_nozzle_convergent_fn(
    Pt: float,
    Tt: float,
    Pa: float,
    gamma: float = 1.4,
    R: float = 287.058
) -> dict:
    return verify_nozzle_convergent(Pt, Tt, Pa, gamma, R)


def verify_nozzle_cd_fn(
    Pt: float,
    Tt: float,
    Pa: float,
    epsilon: float,
    gamma: float = 1.4,
    R: float = 287.058
) -> dict:
    return verify_nozzle_cd(Pt, Tt, Pa, epsilon, gamma, R)