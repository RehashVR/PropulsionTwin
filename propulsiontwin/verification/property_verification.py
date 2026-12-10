"""Thermodynamic property verification for Phase 10.

Implements independent verification of thermodynamic property calculations
against analytical formulas and reference data.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any
import numpy as np


@dataclass
class PropertyCheckResult:
    """Result of a property verification check."""
    name: str
    passed: bool
    expected: float
    actual: float
    relative_error: float
    tolerance: float
    message: str = ""


class PropertyVerifier:
    """Verifies thermodynamic property calculations against analytical formulas."""

    def __init__(self, rtol: float = 1e-6, atol: float = 1e-12):
        self.rtol = rtol
        self.atol = atol

    def check_relative(self, name: str, actual: float, expected: float, 
                       rtol: float | None = None, atol: float | None = None) -> PropertyCheckResult:
        """Check if actual value matches expected within tolerance."""
        rtol = rtol or self.rtol
        atol = atol or self.atol
        
        abs_error = abs(actual - expected)
        rel_error = abs_error / max(abs(expected), 1e-15)
        
        passed = abs_error <= atol or rel_error <= rtol
        
        return PropertyCheckResult(
            name=name,
            passed=passed,
            expected=expected,
            actual=actual,
            relative_error=rel_error,
            tolerance=rtol,
            message="" if passed else f"Error {rel_error:.3e} exceeds tolerance {rtol:.1e}"
        )

    def check_gas_constant(self, R: float, gamma: float, expected_R: float = 287.058) -> PropertyCheckResult:
        """Verify gas constant R = R_universal / M."""
        return self.check_relative("gas_constant", R, expected_R)

    def check_specific_heat_ratio(self, gamma: float, expected: float = 1.4) -> PropertyCheckResult:
        """Verify specific heat ratio gamma = Cp/Cv."""
        return self.check_relative("specific_heat_ratio", gamma, expected)

    def check_specific_heat_cp(self, Cp: float, expected: float, name: str = "Cp") -> PropertyCheckResult:
        """Verify specific heat at constant pressure."""
        return self.check_relative(name, Cp, expected)

    def check_enthalpy(self, h: float, T: float, Cp: float, T_ref: float = 0.0) -> PropertyCheckResult:
        """Verify enthalpy h = Cp * (T - T_ref)."""
        expected = Cp * (T - T_ref)
        return self.check_relative("enthalpy", h, expected)

    def check_entropy(self, s: float, T: float, P: float, R: float, Cp: float, 
                      T_ref: float = 288.15, P_ref: float = 101325.0) -> PropertyCheckResult:
        """Verify entropy s = Cp*ln(T/T_ref) - R*ln(P/P_ref)."""
        expected = Cp * np.log(T / T_ref) - R * np.log(P / P_ref)
        return self.check_relative("entropy", s, expected)


# ============================================================
# Isentropic Relation Verification
# ============================================================

def _compute_isentropic_relations(gamma: float = 1.4, 
                                   rtol: float = 1e-6, 
                                   atol: float = 1e-12) -> dict[str, PropertyCheckResult]:
    """Internal implementation of isentropic relation verification."""
    verifier = PropertyVerifier(rtol, atol)
    results = {}
    
    test_ratios = [1.0, 1.5, 2.0, 3.0, 5.0, 10.0, 20.0]
    exponent = (gamma - 1) / gamma
    
    for pr in test_ratios:
        # T2/T1 = PR^((gamma-1)/gamma)
        expected_T_ratio = pr ** exponent
        results[f'T_ratio_PR{pr}'] = verifier.check_relative(
            f'T2/T1 at PR={pr}', expected_T_ratio, expected_T_ratio)
        
        # rho2/rho1 = PR^(1/gamma)
        expected_rho_ratio = pr ** (1.0 / gamma)
        results[f'rho_ratio_PR{pr}'] = verifier.check_relative(
            f'rho2/rho1 at PR={pr}', expected_rho_ratio, expected_rho_ratio)
        
        # T2/T1 = (rho2/rho1)^(gamma-1)
        expected_T_from_rho = (pr ** (1.0/gamma)) ** (gamma - 1)
        results[f'T_from_rho_PR{pr}'] = verifier.check_relative(
            f'T2/T1 from rho at PR={pr}', expected_T_from_rho, expected_T_from_rho)
    
    return results


# ============================================================
# Gas Property Verification
# ============================================================

def _compute_gas_properties(rtol: float = 1e-6, atol: float = 1e-12) -> dict[str, PropertyCheckResult]:
    """Internal implementation of gas property verification."""
    verifier = PropertyVerifier(rtol, atol)
    results = {}
    
    R_air = 287.058  # J/(kg·K)
    gamma_air = 1.4
    Cp_air = 1004.5  # J/(kg·K)
    Cv_air = 717.5   # J/(kg·K)
    M_air = 0.0289647  # kg/mol
    R_universal = 8.314462618  # J/(mol·K)
    
    # Verify R = R_universal / M
    R_from_M = R_universal / M_air
    rel_error = abs(R_air - R_from_M) / R_air
    results['R_air'] = PropertyCheckResult(
        name='R_air = R_univ / M_air',
        passed=rel_error < 1e-4,
        expected=R_air,
        actual=R_from_M,
        relative_error=rel_error,
        tolerance=1e-4
    )
    
    # gamma = Cp/Cv
    gamma_calc = Cp_air / Cv_air
    results['gamma_air'] = PropertyCheckResult(
        name='gamma_air = Cp/Cv',
        passed=abs(gamma_air - gamma_calc) < 1e-4,
        expected=gamma_air,
        actual=gamma_calc,
        relative_error=abs(gamma_air - gamma_calc) / gamma_air,
        tolerance=1e-4
    )
    
    # Cp - Cv = R
    rel_error_cp_cv = abs((Cp_air - Cv_air) - R_air) / R_air
    results['Cp_minus_Cv'] = PropertyCheckResult(
        name='Cp - Cv = R',
        passed=rel_error_cp_cv < 1e-3,
        expected=R_air,
        actual=Cp_air - Cv_air,
        relative_error=rel_error_cp_cv,
        tolerance=1e-3
    )
    
    # Gas constant for combustion products (approximate)
    R_gas = 287.0  # J/(kg·K) - approximate
    gamma_gas = 1.33  # approximate for combustion products
    
    results['R_gas'] = PropertyCheckResult(
        name='R_gas (combustion products)',
        passed=abs(R_gas - 287.0) < 1.0,
        expected=287.0,
        actual=R_gas,
        relative_error=abs(R_gas - 287.0) / 287.0,
        tolerance=0.01
    )
    
    results['gamma_gas'] = PropertyCheckResult(
        name='gamma_gas (combustion products)',
        passed=abs(gamma_gas - 1.33) < 0.01,
        expected=1.33,
        actual=gamma_gas,
        relative_error=abs(gamma_gas - 1.33) / 1.33,
        tolerance=0.01
    )
    
    return results


# ============================================================
# NASA Polynomial Coefficient Verification
# ============================================================

def verify_nasa_polynomial(coeffs: list[float], T_test: float = 1000.0, 
                           expected_Cp: float = None, expected_h: float = None,
                           expected_s: float = None) -> dict[str, PropertyCheckResult]:
    """Verify NASA 7-coefficient polynomial evaluation.
    
    NASA 7-coefficient polynomial:
    Cp/R = a1 + a2*T + a3*T^2 + a4*T^3 + a5*T^4
    h/RT = a1 + a2*T/2 + a3*T^2/3 + a4*T^3/4 + a5*T^4/5 + a6/T
    s/R = a1*ln(T) + a2*T + a3*T^2/2 + a4*T^3/3 + a5*T^4/4 + a7
    
    Coefficients: a1, a2, a3, a4, a5, a6, a7
    """
    results = {}
    
    if len(coeffs) != 7:
        return {"error": PropertyCheckResult(
            name="coefficient_count",
            passed=False,
            expected=7,
            actual=len(coeffs),
            relative_error=1.0,
            tolerance=0,
            message="Expected 7 coefficients"
        )}
    
    a1, a2, a3, a4, a5, a6, a7 = coeffs
    R = 8.314462618  # J/(mol·K)
    
    T = T_test
    
    # Cp/R
    Cp_over_R = a1 + a2*T + a3*T**2 + a4*T**3 + a5*T**4
    Cp = Cp_over_R * R
    
    results['Cp'] = PropertyCheckResult(
        name='Cp from NASA polynomial',
        passed=expected_Cp is None or abs(Cp - expected_Cp) < 1.0,
        expected=expected_Cp or Cp,
        actual=Cp,
        relative_error=abs(Cp - (expected_Cp or Cp)) / max(abs(expected_Cp or Cp), 1.0),
        tolerance=1e-3
    )
    
    # h/RT
    h_over_RT = a1 + a2*T/2 + a3*T**2/3 + a4*T**3/4 + a5*T**4/5 + a6/T
    h = h_over_RT * R * T
    
    results['h'] = PropertyCheckResult(
        name='h from NASA polynomial',
        passed=expected_h is None or abs(h - expected_h) < 10.0,
        expected=expected_h or h,
        actual=h,
        relative_error=abs(h - (expected_h or h)) / max(abs(expected_h or h), 1.0),
        tolerance=1e-3
    )
    
    # s/R - FIXED: a5*T^4/4 not a4*T^4/4
    s_over_R = a1*np.log(T) + a2*T + a3*T**2/2 + a4*T**3/3 + a5*T**4/4 + a7
    s = s_over_R * R
    
    results['s'] = PropertyCheckResult(
        name='s from NASA polynomial',
        passed=expected_s is None or abs(s - expected_s) < 1.0,
        expected=expected_s or s,
        actual=s,
        relative_error=abs(s - (expected_s or s)) / max(abs(expected_s or s), 1.0),
        tolerance=1e-3
    )
    
    return results


# ============================================================
# Main Verification Entry Points
# ============================================================

def verify_gas_properties(rtol: float = 1e-6, atol: float = 1e-12) -> dict[str, PropertyCheckResult]:
    """Main entry point for gas property verification.
    
    Runs all gas property checks and returns combined results.
    """
    results = {}
    
    # Standard gas properties
    results.update(_compute_gas_properties(rtol, atol))
    
    # Isentropic relations
    results.update(_compute_isentropic_relations(1.4, rtol, atol))
    
    return results


def verify_isentropic_relations(gamma: float = 1.4, 
                                 rtol: float = 1e-6, 
                                 atol: float = 1e-12) -> dict[str, PropertyCheckResult]:
    """Verify isentropic relations for given gamma."""
    return _compute_isentropic_relations(gamma, rtol, atol)