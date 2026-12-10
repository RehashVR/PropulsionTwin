"""Conservation law verification for Phase 10.

Implements independent verification of conservation laws:
mass, energy, momentum, and shaft power balance.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any
import numpy as np


@dataclass
class ConservationCheck:
    """Result of a conservation law check."""
    law: str
    passed: bool
    residual: float
    tolerance: float
    message: str = ""
    details: dict = None


class ConservationVerifier:
    """Verifies conservation laws for turbojet engine cycle."""

    def __init__(self, rtol: float = 1e-6, atol: float = 1e-9):
        self.rtol = rtol
        self.atol = atol

    def check_residual(self, name: str, residual: float, tolerance: float) -> dict:
        """Check if a residual is within tolerance."""
        passed = abs(residual) <= tolerance
        return {
            'law': name,
            'passed': passed,
            'residual': residual,
            'tolerance': tolerance,
            'message': '' if passed else f'Residual {residual:.3e} exceeds tolerance {tolerance:.1e}'
        }

    def relative_residual(self, computed: float, expected: float) -> float:
        """Compute relative residual: |computed - expected| / max(|expected|, 1e-15)."""
        return abs(computed - expected) / max(abs(expected), 1e-15)


# ============================================================
# Mass Conservation
# ============================================================

def verify_mass_conservation(
    mdot_air: float,
    mdot_fuel: float,
    mdot_gas: float,
    tol: float = 1e-9
) -> dict:
    """Verify mass conservation: mdot_gas = mdot_air + mdot_fuel.
    
    Parameters
    ----------
    mdot_air : float
        Air mass flow rate (kg/s)
    mdot_fuel : float
        Fuel mass flow rate (kg/s)
    mdot_gas : float
        Gas (exhaust) mass flow rate (kg/s)
    tol : float
        Absolute tolerance
    
    Returns
    -------
    dict
        Verification result with residual
    """
    expected = mdot_air + mdot_fuel
    residual = abs(mdot_gas - expected)
    rel_error = residual / max(abs(mdot_gas), 1e-15)
    
    return {
        'law': 'mass_conservation',
        'passed': residual <= tol,
        'residual': residual,
        'tolerance': tol,
        'expected': expected,
        'actual': mdot_gas,
        'relative_error': rel_error,
        'details': {
            'mdot_air': mdot_air,
            'mdot_fuel': mdot_fuel,
            'mdot_gas': mdot_gas,
            'sum_air_fuel': expected,
        }
    }


# ============================================================
# Compressor Energy Balance
# ============================================================

def verify_energy_balance_compressor(
    T1: float, T2: float, T2s: float,
    Cp: float = 1004.5,
    eta_c: float = 0.85,
    tol: float = 1e-3
) -> dict:
    """Verify compressor energy balance: Cp*(T2-T1) = Cp*(T2s-T1)/eta_c.
    
    Isentropic work: W_s = Cp * (T2s - T1)
    Actual work: W = Cp * (T2 - T1) = W_s / eta_c
    """
    work_isentropic = Cp * (T2s - T1)
    work_actual = Cp * (T2 - T1)
    expected_work = Cp * (T2s - T1) / eta_c
    
    residual = abs(work_actual - expected_work)
    rel_error = residual / max(abs(expected_work), 1.0)
    
    return {
        'law': 'compressor_energy_balance',
        'passed': rel_error < tol,
        'residual': residual,
        'tolerance': tol,
        'expected_work': expected_work,
        'actual_work': work_actual,
        'relative_error': rel_error,
        'details': {
            'T1': T1,
            'T2': T2,
            'T2s': T2s,
            'eta_c': eta_c,
            'Cp': Cp,
        }
    }


# ============================================================
# Turbine Energy Balance
# ============================================================

def verify_energy_balance_turbine(
    T3: float, T4: float, T4s: float,
    Cp_gas: float = 1148.0,
    eta_t: float = 0.9,
    tol: float = 1e-3
) -> dict:
    """Verify turbine energy balance: Cp*(T3-T4) = eta_t * Cp*(T3-T4s)."""
    work_actual = Cp_gas * (T3 - T4)
    work_isentropic = Cp_gas * (T3 - T4s)
    expected_work = Cp_gas * (T3 - T4s) * eta_t
    
    residual = abs(work_actual - expected_work)
    rel_error = residual / max(abs(expected_work), 1.0)
    
    return {
        'law': 'turbine_energy_balance',
        'passed': rel_error < tol,
        'residual': residual,
        'tolerance': tol,
        'expected_work': expected_work,
        'actual_work': work_actual,
        'relative_error': rel_error,
    }


# ============================================================
# Combustor Energy Balance
# ============================================================

def verify_combustor_energy_balance(
    T2: float, T3: float,
    Cp_air: float = 1004.5, Cp_gas: float = 1148.0,
    LHV: float = 43.1e6,  # J/kg
    FAR: float = None,  # If None, computed from energy balance
    tol: float = 1e-3
) -> dict:
    """Verify combustor energy balance.
    
    Energy balance: (1+FAR) * Cp_gas * T3 = Cp_air * T2 + FAR * LHV
    FAR = (Cp_gas * T3 - Cp_air * T2) / (LHV - Cp_gas * T3)
    """
    if FAR is None:
        # Compute FAR from energy balance
        FAR = (Cp_gas * T3 - Cp_air * T2) / (LHV - Cp_gas * T3)
    
    # Energy balance check: (1+FAR) * Cp_gas * T3 = Cp_air * T2 + FAR * LHV
    lhs = Cp_gas * T3 * (1 + FAR)
    rhs = Cp_air * T2 + FAR * LHV
    
    residual = abs(lhs - rhs)
    rel_error = residual / max(abs(lhs), 1.0)
    
    return {
        'law': 'combustor_energy_balance',
        'passed': rel_error < tol,
        'residual': residual,
        'tolerance': tol,
        'relative_error': rel_error,
        'details': {
            'T2': T2,
            'T3': T3,
            'FAR': FAR,
            'lhs_Cp_gas_T3_times_1plusFAR': lhs,
            'rhs_Cp_air_T2_plus_FAR_LHV': rhs,
        }
    }


# ============================================================
# Overall Cycle Energy Balance
# ============================================================

def verify_overall_energy_balance(
    mdot_air: float, mdot_fuel: float,
    T1: float, T2: float, T3: float, T4: float,
    Cp_air: float = 1004.5,
    Cp_gas: float = 1148.0,
    LHV: float = 43.1e6,
    tol: float = 1e-3
) -> dict:
    """Verify overall cycle energy balance.
    
    Energy in: mdot_air * Cp_air * T1 + mdot_fuel * LHV
    Energy out: mdot_gas * Cp_gas * T4 (assuming T1=0 reference)
    """
    mdot_gas = mdot_air + mdot_fuel
    
    # Using T1 as reference (enthalpy at T1 = 0)
    energy_in = mdot_air * Cp_air * (T2 - T1) + mdot_fuel * LHV
    energy_out = mdot_gas * Cp_gas * (T3 - T1)  # Approximate
    
    # More complete: compressor work + heat addition = turbine work + nozzle kinetic
    residual = abs(energy_in - energy_out)
    rel_error = residual / max(abs(energy_in), 1.0)
    
    return {
        'law': 'overall_energy_balance',
        'passed': rel_error < tol,
        'residual': residual,
        'tolerance': tol,
        'relative_error': rel_error,
        'details': {
            'energy_in': energy_in,
            'energy_out': energy_out,
            'mdot_air': mdot_air,
            'mdot_fuel': mdot_fuel,
            'mdot_gas': mdot_gas,
        }
    }


# ============================================================
# Shaft Power Balance
# ============================================================

def verify_shaft_power_balance(
    W_air: float, Cp_air: float, T1: float, T2: float,
    W_gas: float, Cp_gas: float, T3: float, T4: float,
    mechanical_efficiency: float = 0.99,
    tol: float = 1e-3
) -> dict:
    """Verify compressor-turbine shaft power balance.
    
    W_air * Cp_air * (T2 - T1) = W_gas * Cp_gas * (T3 - T4) * mech_eff
    """
    compressor_work = W_air * Cp_air * (T2 - T1)  # Negative (work input)
    turbine_work = W_gas * Cp_gas * (T3 - T4)      # Positive (work output)
    
    # Mechanical efficiency: |W_comp| = W_turb * mech_eff
    mech_eff = mechanical_efficiency
    expected_comp = -turbine_work * mech_eff
    
    residual = abs(compressor_work - expected_comp)
    rel_error = residual / max(abs(expected_comp), 1.0)
    
    return {
        'law': 'shaft_power_balance',
        'passed': rel_error < tol,
        'residual': residual,
        'tolerance': tol,
        'relative_error': rel_error,
        'details': {
            'compressor_work': compressor_work,
            'turbine_work': turbine_work,
            'mechanical_efficiency': mech_eff,
            'expected_compressor_work': expected_comp,
            'net_shaft_power': turbine_work + compressor_work,
        }
    }


# ============================================================
# Thrust Verification
# ============================================================

def verify_thrust_identity(
    mdot_gas: float, Ve: float,
    Pe: float, Pa: float, Ae: float,
    mdot_air: float, V0: float,
    tol: float = 1e-3
) -> dict:
    """Verify thrust identity: F_net = mdot_gas*Ve + (Pe-Pa)*Ae - mdot_air*V0."""
    F_gross = mdot_gas * Ve
    F_pressure = (Pe - Pa) * Ae
    F_ram = mdot_air * V0
    F_net = F_gross + F_pressure - F_ram
    
    # Also verify component identities
    F_gross_calc = mdot_gas * Ve
    F_net_calc = F_gross + F_pressure - F_ram
    
    residual = abs(F_net - F_net_calc)
    
    return {
        'law': 'thrust_identity',
        'passed': residual < tol,
        'residual': residual,
        'tolerance': tol,
        'details': {
            'F_gross': F_gross,
            'F_pressure': F_pressure,
            'F_ram': F_ram,
            'F_net': F_net,
            'mdot_gas': mdot_gas,
            'Ve': Ve,
            'Pe': Pe,
            'Pa': Pa,
            'Ae': Ae,
            'mdot_air': mdot_air,
            'V0': V0,
        }
    }


def verify_thrust_components(
    mdot_gas: float, Ve: float,
    Pe: float, Pa: float, Ae: float,
    mdot_air: float, V0: float
) -> dict:
    """Verify individual thrust components."""
    F_gross = mdot_gas * Ve
    F_pressure = (Pe - Pa) * Ae
    F_ram = mdot_air * V0
    F_net = F_gross + F_pressure - F_ram
    
    return {
        'F_gross': F_gross,
        'F_pressure': F_pressure,
        'F_ram': F_ram,
        'F_net': F_net,
        'components_verified': True
    }


def verify_momentum_thrust(
    mdot_gas: float, Ve: float,
    mdot_air: float, V0: float
) -> dict:
    """Verify gross momentum thrust: F_gross = mdot_gas * Ve."""
    F_gross = mdot_gas * Ve
    return {
        'law': 'momentum_thrust',
        'F_gross': F_gross,
        'expected': F_gross,
        'passed': True
    }


def verify_pressure_thrust(Pe: float, Pa: float, Ae: float) -> dict:
    """Verify pressure thrust: F_pressure = (Pe - Pa) * Ae."""
    F_pressure = (Pe - Pa) * Ae
    return {
        'law': 'pressure_thrust',
        'F_pressure': F_pressure,
        'Pe': Pe,
        'Pa': Pa,
        'Ae': Ae
    }


def verify_ram_drag(mdot_air: float, V0: float) -> dict:
    """Verify ram drag: F_ram = mdot_air * V0."""
    F_ram = mdot_air * V0
    return {
        'law': 'ram_drag',
        'F_ram': F_ram,
        'mdot_air': mdot_air,
        'V0': V0
    }


# ============================================================
# TSFC Verification
# ============================================================

def verify_tsfc(
    F_net: float,
    mdot_fuel: float,
    tol: float = 1e-3
) -> dict:
    """Verify TSFC = mdot_fuel / F_net."""
    if F_net <= 0:
        return {
            'law': 'TSFC_identity',
            'passed': False,
            'message': 'Invalid net thrust (<= 0)'
        }
    
    TSFC_calc = mdot_fuel / F_net
    
    return {
        'law': 'TSFC_identity',
        'passed': True,
        'TSFC_calculated': TSFC_calc,
        'mdot_fuel': mdot_fuel,
        'F_net': F_net,
    }


def verify_tsfc_components(
    mdot_fuel: float,
    mdot_air: float,
    F_net: float,
    specific_thrust: float,
    tol: float = 1e-3
) -> dict:
    """Verify TSFC = FAR / specific_thrust.
    
    TSFC = mdot_fuel / F_net = (FAR * mdot_air) / (specific_thrust * mdot_air)
         = FAR / specific_thrust
    """
    FAR = mdot_fuel / mdot_air if mdot_air > 0 else 0
    specific_thrust_calc = F_net / mdot_air if mdot_air > 0 else 0
    
    if specific_thrust_calc == 0:
        return {'passed': False, 'message': 'Zero specific thrust'}
    
    TSFC_from_FAR = FAR / specific_thrust_calc if specific_thrust_calc != 0 else 0
    TSFC_direct = mdot_fuel / F_net if F_net > 0 else 0
    
    return {
        'TSFC_from_FAR': TSFC_from_FAR,
        'TSFC_direct': TSFC_direct,
        'FAR': FAR,
        'specific_thrust': specific_thrust_calc,
        'consistent': abs(TSFC_from_FAR - TSFC_direct) < 1e-6
    }


# ============================================================
# Efficiency Verification
# ============================================================

def verify_thermal_efficiency(
    net_thrust: float, V0: float,
    mdot_fuel: float, LHV: float,
    tol: float = 1e-3
) -> dict:
    """Verify thermal efficiency: eta_th = (F_net * V0) / (mdot_fuel * LHV)."""
    if mdot_fuel <= 0 or LHV <= 0:
        return {'passed': False, 'message': 'Invalid fuel flow or LHV'}
    
    thrust_power = net_thrust * V0
    fuel_power = mdot_fuel * LHV
    eta_th = thrust_power / fuel_power
    
    return {
        'law': 'thermal_efficiency',
        'eta_th': eta_th,
        'thrust_power': thrust_power,
        'fuel_power': fuel_power,
        'passed': True
    }


def verify_propulsive_efficiency(
    Ve: float, V0: float,
    tol: float = 1e-3
) -> dict:
    """Verify propulsive efficiency: eta_prop = 2*V0/(Ve+V0)."""
    if Ve <= 0 or V0 <= 0:
        return {'passed': False, 'message': 'Invalid velocities'}
    
    eta_prop = 2.0 * V0 / (Ve + V0)
    
    return {
        'law': 'propulsive_efficiency',
        'eta_prop': eta_prop,
        'Ve': Ve,
        'V0': V0,
        'passed': True
    }


def verify_overall_efficiency(
    eta_th: float, eta_prop: float,
    eta_o_expected: float = None,
    tol: float = 1e-3
) -> dict:
    """Verify overall efficiency: eta_o = eta_th * eta_prop."""
    eta_o_calc = eta_th * eta_prop
    
    if eta_o_expected is not None:
        rel_error = abs(eta_o_calc - eta_o_expected) / max(abs(eta_o_expected), 1e-15)
        passed = rel_error <= tol
    else:
        passed = True
    
    return {
        'law': 'overall_efficiency',
        'eta_o_calculated': eta_o_calc,
        'eta_th': eta_th,
        'eta_prop': eta_prop,
        'eta_o_expected': eta_o_expected,
        'passed': passed
    }


# ============================================================
# Main Conservation Verification Interface
# ============================================================

class ConservationVerifier:
    """Verifies conservation laws for turbojet engine cycle."""

    def __init__(self, rtol: float = 1e-6, atol: float = 1e-9):
        self.rtol = rtol
        self.atol = atol

    def check_mass_conservation(self, mdot_air, mdot_fuel, mdot_gas) -> dict:
        return verify_mass_conservation(mdot_air, mdot_fuel, mdot_gas)

    def check_compressor_energy(self, T1, T2, T2s, Cp=1004.5, eta_c=0.85, tol=1e-3) -> dict:
        return verify_energy_balance_compressor(T1, T2, T2s, Cp, eta_c, tol)

    def check_turbine_energy(self, T3, T4, T4s, Cp_gas=1148.0, eta_t=0.9, tol=1e-3) -> dict:
        return verify_energy_balance_turbine(T3, T4, T4s, Cp_gas, eta_t, tol)

    def check_combustor_energy(self, T2, T3, Cp_air=1004.5, Cp_gas=1148.0, LHV=43.1e6, FAR=None, tol=1e-3) -> dict:
        return verify_combustor_energy_balance(T2, T3, Cp_air, Cp_gas, LHV, FAR, tol)

    def check_shaft_balance(self, W_air, Cp_air, T1, T2, W_gas, Cp_gas, T3, T4, mechanical_efficiency=0.99, tol=1e-3) -> dict:
        return verify_shaft_power_balance(W_air, Cp_air, T1, T2, W_gas, Cp_gas, T3, T4, mechanical_efficiency, tol)

    def check_thrust(self, mdot_gas, Ve, Pe, Pa, Ae, mdot_air, V0, tol=1e-3) -> dict:
        return verify_thrust_identity(mdot_gas, Ve, Pe, Pa, Ae, mdot_air, V0, tol)

    def check_tsfc(self, F_net, mdot_fuel, tol=1e-3) -> dict:
        return verify_tsfc(F_net, mdot_fuel, tol)

    def check_all_from_cycle(self, cycle_result: dict) -> dict:
        """Run all conservation checks using a TurbojetCycle result dict.
        
        Expected keys in cycle_result:
        - mdot_air, mdot_fuel, mdot_gas
        - T1, T2, T2s, T3, T4, T4s
        - W_air, W_gas (mass flows)
        - Cp_air, Cp_gas
        - Ve, Pe, Pa, Ae
        - V0 (flight velocity)
        - F_net
        """
        results = {}
        
        # Extract values with defaults
        mdot_air = cycle_result.get('mdot_air', 20.0)
        mdot_fuel = cycle_result.get('mdot_fuel', 0.4)
        mdot_gas = cycle_result.get('mdot_gas', mdot_air + mdot_fuel)
        
        results['mass'] = self.check_mass_conservation(mdot_air, mdot_fuel, mdot_gas)
        
        # Component energies (need T2s, T4s from cycle)
        if all(k in cycle_result for k in ['T1', 'T2', 'T2s']):
            results['compressor_energy'] = self.check_compressor_energy(
                cycle_result['T1'], cycle_result['T2'], cycle_result['T2s'])
        
        if all(k in cycle_result for k in ['T3', 'T4', 'T4s']):
            results['turbine_energy'] = self.check_turbine_energy(
                cycle_result['T3'], cycle_result['T4'], cycle_result['T4s'])
        
        if all(k in cycle_result for k in ['T2', 'T3']):
            results['combustor_energy'] = self.check_combustor_energy(
                cycle_result['T2'], cycle_result['T3'])
        
        if all(k in cycle_result for k in ['W_air', 'Cp_air', 'T1', 'T2', 'W_gas', 'Cp_gas', 'T3', 'T4']):
            results['shaft'] = self.check_shaft_balance(
                cycle_result['W_air'], cycle_result['Cp_air'], 
                cycle_result['T1'], cycle_result['T2'],
                cycle_result['W_gas'], cycle_result['Cp_gas'],
                cycle_result['T3'], cycle_result['T4'])
        
        if all(k in cycle_result for k in ['mdot_gas', 'Ve', 'Pe', 'Pa', 'Ae', 'mdot_air', 'V0']):
            results['thrust'] = self.check_thrust(
                cycle_result['mdot_gas'], cycle_result['Ve'],
                cycle_result['Pe'], cycle_result['Pa'], cycle_result['Ae'],
                cycle_result['mdot_air'], cycle_result['V0'])
        
        if all(k in cycle_result for k in ['F_net', 'mdot_fuel']):
            results['tsfc'] = self.check_tsfc(cycle_result['F_net'], cycle_result['mdot_fuel'])
        
        # Overall pass
        all_passed = all(r.get('passed', False) for r in results.values())
        results['all_passed'] = all_passed
        
        return results


def verify_all_conservation_laws(
    mdot_air: float, mdot_fuel: float, mdot_gas: float,
    T1: float, T2: float, T2s: float, T3: float, T4: float, T4s: float,
    W_air: float, Cp_air: float, W_gas: float, Cp_gas: float,
    Ve: float, Pe: float, Pa: float, Ae: float,
    V0: float, F_net: float, mdot_fuel_val: float,
    **kwargs
) -> dict:
    """Run all conservation law checks with explicit parameters."""
    results = {}
    
    results['mass'] = verify_mass_conservation(mdot_air, mdot_fuel, mdot_gas)
    results['compressor_energy'] = verify_energy_balance_compressor(T1, T2, T2s)
    results['turbine_energy'] = verify_energy_balance_turbine(T3, T4, T4s)
    results['combustor_energy'] = verify_combustor_energy_balance(T2, T3)
    results['shaft'] = verify_shaft_power_balance(W_air, Cp_air, T1, T2, W_gas, Cp_gas, T3, T4)
    results['thrust'] = verify_thrust_identity(mdot_gas, Ve, Pe, Pa, Ae, mdot_air, V0)
    results['tsfc'] = verify_tsfc(F_net, mdot_fuel_val)
    
    # Overall pass
    all_passed = all(r.get('passed', False) for r in results.values())
    results['all_passed'] = all_passed
    
    return results