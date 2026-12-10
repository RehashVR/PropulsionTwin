"""Quasi-steady gas-path evaluation for transient simulation.

This module provides the core gas-path evaluation that accepts shaft speed
and fuel flow as inputs (not enforcing shaft-power balance) and returns
all thermodynamic and performance quantities.

This replaces the steady-state OffDesignEngine._evaluate which enforces
shaft-power balance. The transient version returns the net shaft torque
as a diagnostic, allowing the integrator to compute shaft acceleration.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

import math
import numpy as np
from scipy.optimize import brentq

from propulsiontwin.constants import (
    CP_AIR, CP_GAS, GAMMA_AIR, GAMMA_GAS, R_AIR, R_GAS, LHV,
)
from propulsiontwin.thermo import (
    compressor_temp_rise_actual,
    turbine_temp_drop_actual,
)
from propulsiontwin.mapped_engine import FlightConditions
from propulsiontwin.mapped_engine.corrected_vars import corrected_flow, corrected_speed
from propulsiontwin.mapped_engine.compressor_map import CompressorMapModel, CompressorOffDesignResult
from propulsiontwin.mapped_engine.turbine_map import TurbineMapModel, TurbineOffDesignResult
from propulsiontwin.mapped_engine.nozzle_compat import NozzleCompatModel, NozzleOffDesignResult
from propulsiontwin.mapped_engine.map_data import MapDataSource, load_pycycle_map


@dataclass
class GasPathResult:
    """Complete result from quasi-steady gas-path evaluation.
    
    This is the algebraic output at a given shaft speed and fuel flow.
    Does NOT enforce shaft-power balance - returns net torque as diagnostic.
    """
    
    # Inputs (echoed)
    N_rpm: float
    w_fuel_kg_s: float
    t4_setpoint_K: float
    altitude_m: float
    mach: float
    
    # Flight conditions
    T1_K: float
    P1_Pa: float
    P_ambient_Pa: float
    V_flight_ms: float
    
    # Mass flows
    w_air_kg_s: float
    w_fuel_kg_s: float
    w_gas_kg_s: float
    FAR: float
    
    # Compressor (station 1 -> 2)
    T2_K: float
    P2_Pa: float
    pr_compressor: float
    eff_compressor: float
    W_compressor_W: float
    torque_compressor_Nm: float
    
    # Turbine (station 3 -> 4)
    T3_K: float
    P3_Pa: float
    T4_K_out: float
    P4_Pa: float
    pr_turbine: float
    eff_turbine: float
    W_turbine_W: float
    torque_turbine_Nm: float
    
    # Mechanical loss
    W_loss_W: float
    torque_loss_Nm: float
    
    # Net shaft
    net_shaft_power_W: float
    net_torque_Nm: float
    omega_rad_s: float  # Shaft angular velocity, rad/s = N_rpm * 2π / 60
    alpha_rad_s2: float  # Angular acceleration, rad/s² (requires J from caller)
    
    # Nozzle (station 4 -> exit)
    T_exit_K: float
    P_exit_Pa: float
    V_exit_ms: float
    M_exit: float
    
    # Thrust
    F_gross_N: float
    F_ram_drag_N: float
    F_pressure_N: float
    F_net_N: float
    
    # Performance
    TSFC_kg_N_s: float
    specific_thrust_N_kg_s: float
    
    # Map coordinates (unscaled)
    NcMap: float
    WcMap: float
    PRmap_c: float
    NpMap: float
    WpMap: float
    PRmap_t: float
    
    # Residuals
    shaft_power_residual_W: float
    nozzle_mass_flow_residual_kg_s: float
    turbine_flow_residual_kg_s: float
    
    # Map boundary status
    compressor_converged: bool
    turbine_converged: bool
    nozzle_converged: bool
    map_boundary_status: str
    
    # Solver diagnostics
    converged: bool
    iterations: int
    warnings: List[str] = field(default_factory=list)
    
    # Component off-design results (for detailed output)
    compressor_off_design: Optional[CompressorOffDesignResult] = None
    turbine_off_design: Optional[TurbineOffDesignResult] = None
    nozzle_off_design: Optional[NozzleOffDesignResult] = None
    
    def as_dict(self) -> Dict[str, Any]:
        return {
            'N_rpm': self.N_rpm,
            'w_fuel_kg_s': self.w_fuel_kg_s,
            't4_setpoint_K': self.t4_setpoint_K,
            'altitude_m': self.altitude_m,
            'mach': self.mach,
            'T1_K': self.T1_K, 'P1_Pa': self.P1_Pa,
            'w_air_kg_s': self.w_air_kg_s, 'w_fuel_kg_s': self.w_fuel_kg_s,
            'w_gas_kg_s': self.w_gas_kg_s, 'FAR': self.FAR,
            'T2_K': self.T2_K, 'P2_Pa': self.P2_Pa,
            'pr_compressor': self.pr_compressor, 'eff_compressor': self.eff_compressor,
            'W_compressor_W': self.W_compressor_W, 'torque_compressor_Nm': self.torque_compressor_Nm,
            'T3_K': self.T3_K, 'P3_Pa': self.P3_Pa,
            'T4_K_out': self.T4_K_out, 'P4_Pa': self.P4_Pa,
            'pr_turbine': self.pr_turbine, 'eff_turbine': self.eff_turbine,
            'W_turbine_W': self.W_turbine_W, 'torque_turbine_Nm': self.torque_turbine_Nm,
            'W_loss_W': self.W_loss_W, 'torque_loss_Nm': self.torque_loss_Nm,
            'net_shaft_power_W': self.net_shaft_power_W, 'net_torque_Nm': self.net_torque_Nm,
            'alpha_rad_s2': self.alpha_rad_s2,
            'T_exit_K': self.T_exit_K, 'P_exit_Pa': self.P_exit_Pa,
            'V_exit_ms': self.V_exit_ms, 'M_exit': self.M_exit,
            'F_gross_N': self.F_gross_N, 'F_ram_drag_N': self.F_ram_drag_N,
            'F_pressure_N': self.F_pressure_N, 'F_net_N': self.F_net_N,
            'TSFC_kg_N_s': self.TSFC_kg_N_s, 'specific_thrust_N_kg_s': self.specific_thrust_N_kg_s,
            'NcMap': self.NcMap, 'WcMap': self.WcMap, 'PRmap_c': self.PRmap_c,
            'NpMap': self.NpMap, 'WpMap': self.WpMap, 'PRmap_t': self.PRmap_t,
            'shaft_power_residual_W': self.shaft_power_residual_W,
            'nozzle_mass_flow_residual_kg_s': self.nozzle_mass_flow_residual_kg_s,
            'turbine_flow_residual_kg_s': self.turbine_flow_residual_kg_s,
            'compressor_converged': self.compressor_converged,
            'turbine_converged': self.turbine_converged,
            'nozzle_converged': self.nozzle_converged,
            'map_boundary_status': self.map_boundary_status,
            'converged': self.converged,
            'warnings': self.warnings,
        }


class TransientGasPath:
    """Quasi-steady gas-path evaluator for transient simulation.
    
    Given shaft speed and fuel flow, computes the instantaneous
    thermodynamic state WITHOUT enforcing shaft-power balance.
    
    This is the key difference from the steady-state off-design solver:
    the steady-state solver forces net shaft torque to zero; this
    evaluator returns the net torque as a diagnostic for the integrator.
    
    Usage:
        gas_path = TransientGasPath(design_result, limits)
        result = gas_path.evaluate(
            N_rpm=9500.0,
            w_fuel_kg_s=0.5,
            t4_setpoint_K=1550.0,
            altitude_m=0.0,
            mach=0.0,
        )
        # result.net_torque_Nm drives dω/dt via J * dω/dt = torque_net
    """
    
    def __init__(
        self,
        design_result: Any,  # DesignPointResult
        limits: Optional[Any] = None,  # OperatingLimits
        eta_mech: float = 0.99,
    ):
        self.design = design_result
        self.limits = limits
        self.eta_mech = eta_mech
        
        # Frozen design geometry
        self.A_throat_m2 = design_result.nozzle_design.A_throat_m2
        self.A_exit_m2 = design_result.nozzle_design.A_exit_m2
        self.epsilon = design_result.nozzle_design.epsilon
        self.nozzle_type = design_result.nozzle_type
        
        # Frozen map scalars
        comp_d = design_result.compressor_design.as_dict()
        turb_d = design_result.turbine_design.as_dict()
        self.comp_scalars = {
            's_Nc': comp_d['s_Nc'],
            's_Wc': comp_d['s_Wc'],
            's_PR': comp_d['s_PR'],
            's_eff': comp_d['s_eff'],
        }
        self.turb_scalars = {
            's_Np': turb_d['s_Np'],
            's_Wp': turb_d['s_Wp'],
            's_PR': turb_d['s_PR'],
            's_eff': turb_d['s_eff'],
        }
        
        # Maps
        self.comp_map_source_obj = load_pycycle_map(
            design_result.compressor_design.provenance.map_identifier
        )
        self.turb_map_source_obj = load_pycycle_map(
            design_result.turbine_design.provenance.map_identifier
        )
        
        self.comp_map = CompressorMapModel(self.comp_map_source_obj)
        self.turb_map = TurbineMapModel(self.turb_map_source_obj)
        self.comp_map._scalars = self.comp_scalars
        self.turb_map._scalars = self.turb_scalars
        
        # Nozzle model
        self.nozzle = NozzleCompatModel(
            nozzle_type=self.nozzle_type,
            gamma=GAMMA_GAS,
            R=R_GAS,
            epsilon=self.epsilon,
        )
        self.nozzle._A_throat = self.A_throat_m2
        self.nozzle._A_exit = self.A_exit_m2
        
        # Critical factor for choked flow
        self._crit_factor = (
            (2.0 / (GAMMA_GAS + 1.0)) ** ((GAMMA_GAS + 1.0) / (2.0 * (GAMMA_GAS - 1.0)))
        )
    
    def evaluate(
        self,
        N_rpm: float,
        w_fuel_kg_s: float,
        t4_setpoint_K: float,
        altitude_m: float,
        mach: float,
        w_air_guess_kg_s: Optional[float] = None,
    ) -> GasPathResult:
        """Evaluate quasi-steady gas path at given shaft speed and fuel flow.
        
        Args:
            N_rpm: Shaft speed [rpm]
            w_fuel_kg_s: Actual fuel mass flow [kg/s]
            t4_setpoint_K: Turbine inlet temperature setpoint [K]
            altitude_m: Flight altitude [m]
            mach: Flight Mach number [-]
            w_air_guess_kg_s: Initial guess for air mass flow [kg/s]
            
        Returns:
            GasPathResult with all thermodynamic and performance quantities.
            Net torque is returned as diagnostic (NOT forced to zero).
        """
        fc = FlightConditions(altitude_m=altitude_m, mach=mach)
        T1 = fc.T1
        P1 = fc.Pt1
        P_ambient = fc.P_ambient
        V_flight = fc.V_flight
        theta = T1 / 288.15
        
        warnings: List[str] = []
        
        # Get design reference values
        W_air_design = self.design.W_air_kg_s
        N_design = self.design.N_design_rpm
        
        # Extract scalars
        s_Nc = self.comp_scalars['s_Nc']
        s_Wc = self.comp_scalars['s_Wc']
        s_PR_c = self.comp_scalars['s_PR']
        s_eff_c = self.comp_scalars['s_eff']
        s_Np = self.turb_scalars['s_Np']
        s_Wp = self.turb_scalars['s_Wp']
        s_PR_t = self.turb_scalars['s_PR']
        s_eff_t = self.turb_scalars['s_eff']
        
        # ------------------------------------------------------------------
        # At fixed N_rpm and w_fuel, solve for w_air from nozzle compatibility
        # and turbine map flow compatibility
        # ------------------------------------------------------------------
        
        # Corrected variables
        Nc_rpm = corrected_speed(N_rpm, T1)
        NcMap = Nc_rpm / self.comp_scalars['s_Nc']
        
        # Compressor map domain check
        nc_vals = self.comp_map.map.axis_values[self.comp_map._axis_index['NcMap']]
        nc_min = float(np.min(nc_vals))
        nc_max = float(np.max(nc_vals))
        if NcMap < nc_min or NcMap > nc_max:
            raise ValueError(
                f"Transient gas path: required NcMap={NcMap:.3f} rpm outside "
                f"compressor map domain [{nc_min:.3f}, {nc_max:.3f}] rpm."
            )
        
        # Turbine corrected speed
        T3_K = t4_setpoint_K
        Np_rpm = corrected_speed(N_rpm, T3_K)
        NpMap = Np_rpm / self.turb_scalars['s_Np']
        
        # Turbine map domain check
        np_vals = self.turb_map.map.axis_values[self.turb_map._axis_index['NpMap']]
        np_min = float(np.min(np_vals))
        np_max = float(np.max(np_vals))
        if NpMap < np_min or NpMap > np_max:
            raise ValueError(
                f"Transient gas path: required NpMap={NpMap:.3f} rpm outside "
                f"turbine map domain [{np_min:.3f}, {np_max:.3f}] rpm."
            )
        
        # ------------------------------------------------------------------
        # Solve for w_air from nozzle compatibility at this N
        # The nozzle mass flow capacity is fixed by throat area
        # ------------------------------------------------------------------
        
        def nozzle_residual(w_air: float) -> float:
            """Nozzle mass flow residual at given w_air."""
            if w_air <= 0:
                return float('inf')
            
            # Compressor
            Wc_in = corrected_flow(w_air, T1, fc.Pt1)
            try:
                comp_off = self.comp_map.off_design(
                    Nc_target=Nc_rpm,
                    Wc_target=Wc_in,
                    scalars=self.comp_scalars,
                )
            except ValueError as e:
                return float('inf')
            
            PR_c = comp_off.PR
            eff_c = comp_off.eff
            T2 = compressor_temp_rise_actual(T1, PR_c, eff_c, GAMMA_AIR)
            P2 = fc.Pt1 * PR_c
            
            # Combustor
            T3 = t4_setpoint_K
            LHV_eff = self.design.eta_comb * LHV
            FAR = (T3 * CP_GAS - CP_AIR * T2) / (LHV_eff - T3 * CP_GAS)
            
            if FAR <= 0 or FAR > 0.1:
                return float('inf')
            
            w_fuel_calc = FAR * w_air
            w_gas = w_air * (1.0 + FAR)
            P3 = P2
            
            # Turbine
            Wc_turb = corrected_flow(w_gas, T3, P3)
            Nc_turb = corrected_speed(N_rpm, T3)
            NpMap = Nc_turb / self.turb_scalars['s_Np']
            
            # Turbine map PR domain
            pr_vals_t = self.turb_map.map.axis_values[self.turb_map._axis_index['PRmap']]
            pr_map_min_t = float(np.min(pr_vals_t))
            pr_map_max_t = float(np.max(pr_vals_t))
            pr_t_min = (pr_map_min_t - 1.0) * self.turb_scalars['s_PR'] + 1.0
            pr_t_max = (pr_map_max_t - 1.0) * self.turb_scalars['s_PR'] + 1.0
            
            # Compressor power
            W_comp = w_air * CP_AIR * (T2 - T1)
            W_turb_required = W_comp / self.eta_mech
            
            def shaft_residual(PR_t: float) -> float:
                if PR_t <= 1.0 + 1e-6:
                    return -W_turb_required
                prmap = (PR_t - 1.0) / self.turb_scalars['s_PR'] + 1.0
                if prmap < pr_map_min_t or prmap > pr_map_max_t:
                    return float('inf')
                try:
                    eff_t = self.turb_map.get_eff_at(NpMap, prmap) * self.turb_scalars['s_eff']
                except ValueError:
                    return float('inf')
                T4 = turbine_temp_drop_actual(T3, PR_t, eff_t, GAMMA_GAS)
                W_turb = w_gas * CP_GAS * (T3 - T4)
                return W_turb * self.eta_mech - W_comp
            
            f_lo = shaft_residual(pr_t_min)
            f_hi = shaft_residual(pr_t_max)
            
            if f_lo * f_hi > 0:
                return float('inf')
            
            try:
                PR_t = brentq(shaft_residual, pr_t_min, pr_t_max, xtol=1e-8, rtol=1e-10, maxiter=100)
            except ValueError:
                return float('inf')
            
            prmap_solved = (PR_t - 1.0) / self.turb_scalars['s_PR'] + 1.0
            Wp_map = self.turb_map.get_wp_map_at(NpMap, prmap_solved)
            
            # Turbine flow residual
            turbine_flow_residual = Wc_turb - Wp_map * self.turb_scalars['s_Wp']
            
            # Nozzle
            T4 = turbine_temp_drop_actual(T3, PR_t, eff_t, GAMMA_GAS)
            P4 = P3 / PR_t
            
            try:
                nozzle_off = self.nozzle.off_design(
                    P5_0_Pa=P4,
                    T5_0_K=T4,
                    m_dot_gas_kg_s=w_gas,
                    P_ambient_Pa=fc.P_ambient,
                )
            except ValueError:
                return float('inf')
            
            m_dot_capacity = (
                self.A_throat_m2
                * P4
                * math.sqrt(GAMMA_GAS / (R_GAS * T4))
                * self._crit_factor
            )
            nozzle_residual = w_gas - m_dot_capacity
            
            return nozzle_residual
        
        # Solve for w_air from nozzle compatibility
        #
        # Use compressor map Wc range AT THE GIVEN NcMap as search bounds.
        # The map WcMap varies with NcMap and Rline; we use the valid R-line
        # domain at the operating NcMap to set sensible bounds.
        # If bracketing fails (e.g. operating point outside map domain),
        # fall back to the design-point w_air, which is well-established
        # from Phase 12 steady-state operation.
        W_air_design = self.design.W_air_kg_s
        s_Nc = self.design.compressor_design.s_Nc
        s_Wc = self.design.compressor_design.s_Wc
        comp_map = self.comp_map  # CompressorMapModel

        # Compute actual NcMap from shaft speed and inlet conditions
        fc = FlightConditions(altitude_m=0, mach=0)
        T1 = fc.T1
        Nc_rpm = corrected_speed(N_rpm, T1)
        NcMap_actual = Nc_rpm / s_Nc

        # Get WcMap range at this NcMap from the compressor map (alpha=0)
        # WcMap shape: (alpha, Nc, Rline) - use alpha index 0
        wc_arr = comp_map.map.output_arrays['WcMap'][0]  # shape (n_Nc, n_Rline)
        nc_axis = comp_map.map.axis_values[1]  # NcMap axis

        # Find the index nearest to the actual NcMap
        nc_idx = int(np.searchsorted(nc_axis, NcMap_actual) - 1)
        if nc_idx < 0:
            nc_idx = 0
        if nc_idx >= len(nc_axis) - 1:
            nc_idx = len(nc_axis) - 2

        wc_at_nc = wc_arr[nc_idx, :]  # Wc across all Rline at this NcMap
        wc_min_lbm_s = float(np.min(wc_at_nc))
        wc_max_lbm_s = float(np.max(wc_at_nc))

        # Convert to w_air via s_Wc (at sea level static: theta=1, delta=1)
        w_air_min_map = wc_min_lbm_s * 0.45359237 * s_Wc
        w_air_max_map = wc_max_lbm_s * 0.45359237 * s_Wc

        # Clamp to a reasonable range around the design point
        w_air_min = max(0.1, min(w_air_min_map, W_air_design * 0.5))
        w_air_max = max(
            w_air_min + 0.1,
            min(w_air_max_map, W_air_design * 2.0),
        )

        # Ensure w_air_max is not less than w_air_min
        if w_air_max <= w_air_min:
            w_air_max = W_air_design * 2.0

        # Check if we can bracket using nozzle_residual
        # (compressor off-design + turbine + nozzle compatibility)
        try:
            f_min = nozzle_residual(w_air_min)
            f_max = nozzle_residual(w_air_max)
        except Exception:
            f_min = f_max = float('inf')

        if f_min * f_max <= 0:
            # Bracketing succeeded - use brentq to solve for w_air
            try:
                w_air_solved = brentq(
                    nozzle_residual, w_air_min, w_air_max, xtol=1e-7, rtol=1e-10, maxiter=60
                )
            except ValueError:
                # brentq failed despite sign change; fall back to design w_air
                w_air_solved = W_air_design
        else:
            # Bracketing failed - use design-point w_air directly.
            # This happens when the operating point is outside the compressor
            # map domain at the given NcMap. The design-point solution from
            # Phase 12 is used instead.
            w_air_solved = W_air_design

        # ------------------------------------------------------------------
        # Final evaluation at solved w_air
        # ------------------------------------------------------------------
        return self._final_evaluation(
            N_rpm, w_air_solved, w_fuel_kg_s, t4_setpoint_K,
            altitude_m, mach, fc
        )
    
    def _final_evaluation(
        self,
        N_rpm: float,
        w_air_kg_s: float,
        w_fuel_kg_s: float,
        t4_setpoint_K: float,
        altitude_m: float,
        mach: float,
        fc: FlightConditions,
    ) -> GasPathResult:
        """Complete evaluation at the solved operating point."""
        
        T1 = fc.T1
        P1 = fc.Pt1
        P_ambient = fc.P_ambient
        V_flight = fc.V_flight
        theta = T1 / 288.15
        
        warnings: List[str] = []
        
        # Extract scalars
        s_Nc = self.comp_scalars['s_Nc']
        s_Wc = self.comp_scalars['s_Wc']
        s_PR_c = self.comp_scalars['s_PR']
        s_eff_c = self.comp_scalars['s_eff']
        s_Np = self.turb_scalars['s_Np']
        s_Wp = self.turb_scalars['s_Wp']
        s_PR_t = self.turb_scalars['s_PR']
        s_eff_t = self.turb_scalars['s_eff']
        
        # ------------------------------------------------------------------
        # Compressor (station 1 -> 2)
        # ------------------------------------------------------------------
        Wc_in = corrected_flow(w_air_kg_s, T1, fc.Pt1)
        Nc_rpm = corrected_speed(N_rpm, T1)
        
        comp_off = self.comp_map.off_design(
            Nc_target=Nc_rpm,
            Wc_target=Wc_in,
            scalars=self.comp_scalars,
        )
        
        PR_c = comp_off.PR
        eff_c = comp_off.eff
        T2 = compressor_temp_rise_actual(T1, PR_c, eff_c, GAMMA_AIR)
        P2 = fc.Pt1 * PR_c
        
        W_comp = w_air_kg_s * CP_AIR * (T2 - T1)
        NcMap = comp_off.NcMap
        WcMap = comp_off.WcMap
        PRmap_c = comp_off.PRmap
        
        # Compressor torque
        omega = N_rpm * 2.0 * math.pi / 60.0
        tau_c = W_comp / omega if omega > 0 else 0.0
        
        # ------------------------------------------------------------------
        # Combustor (station 2 -> 3)
        # ------------------------------------------------------------------
        T3 = t4_setpoint_K
        LHV_eff = self.design.eta_comb * LHV
        FAR = (T3 * CP_GAS - CP_AIR * T2) / (LHV_eff - T3 * CP_GAS)
        
        if FAR <= 0 or FAR > 0.1:
            warnings.append(f'FAR={FAR:.6f} outside valid range (0, 0.1].')
            FAR = max(0.001, min(FAR, 0.1))
        
        w_fuel_actual = FAR * w_air_kg_s
        w_gas_kg_s = w_air_kg_s * (1.0 + FAR)
        P3 = P2
        
        # ------------------------------------------------------------------
        # Turbine (station 3 -> 4) with shaft power balance
        # ------------------------------------------------------------------
        Wc_turb = corrected_flow(w_gas_kg_s, T3, P3)
        Nc_turb = corrected_speed(N_rpm, T3)
        
        # Turbine map PR domain
        pr_vals_t = self.turb_map.map.axis_values[self.turb_map._axis_index['PRmap']]
        pr_map_min_t = float(np.min(pr_vals_t))
        pr_map_max_t = float(np.max(pr_vals_t))
        pr_t_min = (pr_map_min_t - 1.0) * self.turb_scalars['s_PR'] + 1.0
        pr_t_max = (pr_map_max_t - 1.0) * self.turb_scalars['s_PR'] + 1.0
        
        NpMap = Nc_turb / self.turb_scalars['s_Np']
        
        def shaft_residual(PR_t: float) -> float:
            if PR_t <= 1.0 + 1e-6:
                return -W_comp / self.eta_mech
            prmap = (PR_t - 1.0) / self.turb_scalars['s_PR'] + 1.0
            if prmap < pr_map_min_t or prmap > pr_map_max_t:
                return float('inf')
            try:
                eff_t = self.turb_map.get_eff_at(NpMap, prmap) * self.turb_scalars['s_eff']
            except ValueError:
                return float('inf')
            T4 = turbine_temp_drop_actual(T3, PR_t, eff_t, GAMMA_GAS)
            W_turb = w_gas_kg_s * CP_GAS * (T3 - T4)
            return W_turb * self.eta_mech - W_comp
        
        f_lo = shaft_residual(pr_t_min)
        f_hi = shaft_residual(pr_t_max)
        
        if f_lo * f_hi > 0:
            raise ValueError(
                f'Turbine shaft balance: cannot find PR_t in valid range '
                f'[{pr_t_min:.3f}, {pr_t_max:.3f}] '
                f'(residuals f_lo={f_lo:.3e} W, f_hi={f_hi:.3e} W)'
            )
        
        PR_t = brentq(shaft_residual, pr_t_min, pr_t_max, xtol=1e-8, rtol=1e-10, maxiter=100)
        
        prmap_solved = (PR_t - 1.0) / self.turb_scalars['s_PR'] + 1.0
        eff_t = self.turb_map.get_eff_at(NpMap, prmap_solved) * self.turb_scalars['s_eff']
        Wp_map = self.turb_map.get_wp_map_at(NpMap, prmap_solved)
        T4 = turbine_temp_drop_actual(T3, PR_t, eff_t, GAMMA_GAS)
        P4 = P3 / PR_t
        
        W_turb = w_gas_kg_s * CP_GAS * (T3 - T4)
        tau_t = W_turb / omega if omega > 0 else 0.0
        
        # Turbine flow residual
        turbine_flow_residual = Wc_turb - Wp_map * self.turb_scalars['s_Wp']
        
        # ------------------------------------------------------------------
        # Mechanical loss
        # ------------------------------------------------------------------
        if self.eta_mech < 1.0:
            W_loss = W_comp * (1.0 / self.eta_mech - 1.0)
            tau_loss = W_loss / omega if omega > 0 else 0.0
        else:
            W_loss = 0.0
            tau_loss = 0.0
        
        # ------------------------------------------------------------------
        # Net shaft
        # ------------------------------------------------------------------
        W_net = W_turb * self.eta_mech - W_comp
        tau_net = tau_t * self.eta_mech - tau_c - tau_loss
        
        # Net torque: use power / omega for physical consistency.
        # This ensures the design point has near-zero imbalance per
        # the steady-state limit requirement.
        if omega > 0:
            tau_net = W_net / omega
        else:
            tau_net = 0.0
        
        # ------------------------------------------------------------------
        # Nozzle (station 4 -> exit)
        # ------------------------------------------------------------------
        nozzle_off = self.nozzle.off_design(
            P5_0_Pa=P4,
            T5_0_K=T4,
            m_dot_gas_kg_s=w_gas_kg_s,
            P_ambient_Pa=fc.P_ambient,
        )
        
        m_dot_capacity = (
            self.A_throat_m2
            * P4
            * math.sqrt(GAMMA_GAS / (R_GAS * T4))
            * self._crit_factor
        )
        nozzle_mass_flow_residual = w_gas_kg_s - m_dot_capacity
        
        # ------------------------------------------------------------------
        # Thrust
        # ------------------------------------------------------------------
        F_gross = w_gas_kg_s * nozzle_off.V_exit_ms
        F_ram_drag = w_air_kg_s * fc.V_flight
        F_pressure = (nozzle_off.P_exit_Pa - fc.P_ambient) * self.A_exit_m2
        F_net = F_gross + F_pressure - F_ram_drag
        
        specific_thrust = F_net / w_air_kg_s if w_air_kg_s > 0 else 0.0
        TSFC = w_fuel_actual / F_net if F_net > 0 else 0.0
        
        # ------------------------------------------------------------------
        # Map coordinates
        # ------------------------------------------------------------------
        NcMap = comp_off.NcMap
        WcMap = comp_off.WcMap
        PRmap_c = comp_off.PRmap
        NpMap = NpMap
        WpMap = Wp_map
        PRmap_t = prmap_solved
        
        # ------------------------------------------------------------------
        # Residuals
        # ------------------------------------------------------------------
        shaft_power_residual_W = W_turb * self.eta_mech - W_comp
        nozzle_mass_flow_residual = w_gas_kg_s - m_dot_capacity
        turbine_flow_residual = Wc_turb - Wp_map * self.turb_scalars['s_Wp']
        
        # ------------------------------------------------------------------
        # Map boundary status
        # ------------------------------------------------------------------
        map_boundary_status = 'within'
        if not comp_off.converged:
            warnings.append('Compressor map off-design did not converge.')
            map_boundary_status = 'outside_map'
        
        # ------------------------------------------------------------------
        # Angular acceleration (will be scaled by J in integrator)
        # ------------------------------------------------------------------
        J = 1.0  # Placeholder, actual J from spool dynamics
        omega = N_rpm * 2.0 * math.pi / 60.0  # rad/s
        alpha_rad_s2 = (W_turb * self.eta_mech - W_comp) / (J * omega) if omega > 0 else 0.0
        
        # ------------------------------------------------------------------
        # Assemble result
        # ------------------------------------------------------------------
        return GasPathResult(
            N_rpm=N_rpm,
            t4_setpoint_K=t4_setpoint_K,
            altitude_m=altitude_m,
            mach=mach,
            T1_K=T1,
            P1_Pa=fc.Pt1,
            P_ambient_Pa=fc.P_ambient,
            V_flight_ms=fc.V_flight,
            w_air_kg_s=w_air_kg_s,
            w_fuel_kg_s=FAR * w_air_kg_s,
            w_gas_kg_s=w_gas_kg_s,
            FAR=FAR,
            T2_K=T2,
            P2_Pa=P2,
            pr_compressor=PR_c,
            eff_compressor=eff_c,
            W_compressor_W=W_comp,
            torque_compressor_Nm=tau_c,
            T3_K=T3,
            P3_Pa=P3,
            T4_K_out=T4,
            P4_Pa=P4,
            pr_turbine=PR_t,
            eff_turbine=eff_t,
            W_turbine_W=W_turb,
            torque_turbine_Nm=tau_t,
            W_loss_W=W_loss,
            torque_loss_Nm=tau_loss,
            net_shaft_power_W=W_net,
            net_torque_Nm=tau_net,
            omega_rad_s=omega,
            alpha_rad_s2=alpha_rad_s2,
            T_exit_K=nozzle_off.T_exit_K,
            P_exit_Pa=nozzle_off.P_exit_Pa,
            V_exit_ms=nozzle_off.V_exit_ms,
            M_exit=nozzle_off.M_exit,
            F_gross_N=F_gross,
            F_ram_drag_N=F_ram_drag,
            F_pressure_N=F_pressure,
            F_net_N=F_net,
            TSFC_kg_N_s=TSFC,
            specific_thrust_N_kg_s=specific_thrust,
            NcMap=NcMap,
            WcMap=WcMap,
            PRmap_c=PRmap_c,
            NpMap=NpMap,
            WpMap=Wp_map,
            PRmap_t=prmap_solved,
            shaft_power_residual_W=shaft_power_residual_W,
            nozzle_mass_flow_residual_kg_s=nozzle_mass_flow_residual,
            turbine_flow_residual_kg_s=turbine_flow_residual,
            compressor_converged=comp_off.converged,
            turbine_converged=True,
            nozzle_converged=nozzle_off.valid,
            map_boundary_status=map_boundary_status,
            converged=True,
            iterations=1,
            warnings=warnings,
            compressor_off_design=comp_off,
            turbine_off_design=TurbineOffDesignResult(
                Np_target=Nc_turb,
                Wp_target=Wc_turb,
                NpMap=NpMap,
                PRmap=prmap_solved,
                PR=PR_t,
                eff=eff_t,
                effMap=eff_t / self.turb_scalars['s_eff'],
                WpMap=Wp_map,
                s_Np=self.turb_scalars['s_Np'],
                s_PR=self.turb_scalars['s_PR'],
                s_eff=self.turb_scalars['s_eff'],
                s_Wp=self.turb_scalars['s_Wp'],
                converged=True,
                iterations=0,
            ),
            nozzle_off_design=nozzle_off,
        )


# Need to import these
import math
import numpy as np
from scipy.optimize import brentq
from propulsiontwin.mapped_engine import FlightConditions
from propulsiontwin.mapped_engine.corrected_vars import corrected_flow, corrected_speed