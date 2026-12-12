"""Off-design turbojet solver with component performance maps.

Predicts engine performance at off-design conditions without a thrust target.
The design-point engine configuration (geometry, map scalars, nozzle area)
is frozen. The solver determines the new operating state by solving the
coupled mass-flow, shaft-power, map and nozzle compatibility relationships.

Throttle control: configurable turbine-inlet-temperature (T4) schedule.
Default: use the design-point T4 limit.

All units SI.
"""

from __future__ import annotations

import math
import numpy as np
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, Optional, List
from scipy.optimize import brentq

from propulsiontwin.constants import (
    CP_AIR, CP_GAS, GAMMA_AIR, GAMMA_GAS, R_AIR, R_GAS, LHV,
)
from propulsiontwin.thermo import (
    compressor_temp_rise_actual,
    turbine_temp_drop_actual,
)

from .atmosphere import FlightConditions
from .corrected_vars import corrected_flow, corrected_speed
from .map_data import MapDataSource, load_pycycle_map
from .compressor_map import CompressorMapModel, CompressorOffDesignResult
from .turbine_map import TurbineMapModel, TurbineOffDesignResult
from .nozzle_compat import NozzleCompatModel, NozzleOffDesignResult
from .design_point import DesignPointResult, MECHANICAL_EFFICIENCY_DEFAULT


# ---------------------------------------------------------------------------
# T4 schedule
# ---------------------------------------------------------------------------

class T4Schedule:
    """Turbine-inlet-temperature schedule for off-design throttle control."""

    def __init__(self, t4_design_K: float, t4_override: Optional[Callable] = None):
        self.t4_design_K = float(t4_design_K)
        self.t4_override = t4_override

    def __call__(self, altitude_m: float, mach: float) -> float:
        if self.t4_override is not None:
            return float(self.t4_override(altitude_m, mach))
        return self.t4_design_K


# ---------------------------------------------------------------------------
# Off-design result
# ---------------------------------------------------------------------------

@dataclass
class OffDesignResult:
    """Result from an off-design engine calculation."""

    altitude_m: float
    mach: float
    t4_K: float
    W_air_kg_s: float
    N_rpm: float
    FAR: float
    W_fuel_kg_s: float
    W_gas_kg_s: float
    T1_K: float
    P1_Pa: float
    T2_K: float
    P2_Pa: float
    T3_K: float
    P3_Pa: float
    T4_K_out: float
    P4_Pa: float
    T_exit_K: float
    P_exit_Pa: float
    V_exit_ms: float
    M_exit: float
    compressor_off_design: CompressorOffDesignResult = field(repr=False)
    turbine_off_design: TurbineOffDesignResult = field(repr=False)
    pr_turbine: float
    W_compressor_W: float
    W_turbine_W: float
    shaft_power_residual_W: float
    shaft_power_residual_pct: float
    nozzle_off_design: NozzleOffDesignResult = field(repr=False)
    F_gross_N: float
    F_ram_drag_N: float
    F_pressure_N: float
    F_net_N: float
    TSFC_kg_N_s: float
    specific_thrust_N_kg_s: float
    converged: bool
    iterations: int
    map_boundary_status: str
    warnings: List[str] = field(default_factory=list)

    def as_dict(self) -> Dict[str, Any]:
        return {
            'altitude_m': self.altitude_m,
            'mach': self.mach,
            't4_K': self.t4_K,
            'W_air_kg_s': self.W_air_kg_s,
            'N_rpm': self.N_rpm,
            'FAR': self.FAR,
            'W_fuel_kg_s': self.W_fuel_kg_s,
            'W_gas_kg_s': self.W_gas_kg_s,
            'T1_K': self.T1_K,
            'P1_Pa': self.P1_Pa,
            'T2_K': self.T2_K,
            'P2_Pa': self.P2_Pa,
            'T3_K': self.T3_K,
            'P3_Pa': self.P3_Pa,
            'T4_K_out': self.T4_K_out,
            'P4_Pa': self.P4_Pa,
            'T_exit_K': self.T_exit_K,
            'P_exit_Pa': self.P_exit_Pa,
            'V_exit_ms': self.V_exit_ms,
            'M_exit': self.M_exit,
            'pr_turbine': self.pr_turbine,
            'W_compressor_W': self.W_compressor_W,
            'W_turbine_W': self.W_turbine_W,
            'shaft_power_residual_W': self.shaft_power_residual_W,
            'shaft_power_residual_pct': self.shaft_power_residual_pct,
            'F_gross_N': self.F_gross_N,
            'F_ram_drag_N': self.F_ram_drag_N,
            'F_pressure_N': self.F_pressure_N,
            'F_net_N': self.F_net_N,
            'TSFC_kg_N_s': self.TSFC_kg_N_s,
            'specific_thrust_N_kg_s': self.specific_thrust_N_kg_s,
            'converged': self.converged,
            'iterations': self.iterations,
            'map_boundary_status': self.map_boundary_status,
            'warnings': self.warnings,
            'compressor_off_design': self.compressor_off_design.as_dict(),
            'turbine_off_design': self.turbine_off_design.as_dict(),
            'nozzle_off_design': self.nozzle_off_design.as_dict(),
        }


# ---------------------------------------------------------------------------
# Off-design engine solver
# ---------------------------------------------------------------------------

class OffDesignEngine:
    """Off-design turbojet prediction solver."""

    def __init__(
        self,
        design_result: DesignPointResult,
        t4_schedule: T4Schedule,
        eta_mech: float = MECHANICAL_EFFICIENCY_DEFAULT,
    ):
        self.design = design_result
        self.t4_schedule = t4_schedule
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
            's_PR': comp_d['s_PR'],
            's_eff': comp_d['s_eff'],
            's_Wc': comp_d['s_Wc'],
        }
        self.turb_scalars = {
            's_Np': turb_d['s_Np'],
            's_PR': turb_d['s_PR'],
            's_eff': turb_d['s_eff'],
            's_Wp': turb_d['s_Wp'],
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

        self._crit_factor = (
            (2.0 / (GAMMA_GAS + 1.0)) ** ((GAMMA_GAS + 1.0) / (2.0 * (GAMMA_GAS - 1.0)))
        )

    # ------------------------------------------------------------------
    # Single off-design evaluation
    # ------------------------------------------------------------------

    def solve(
        self,
        altitude_m: float,
        mach: float,
        W_air_guess_kg_s: Optional[float] = None,
        N_guess_rpm: Optional[float] = None,
    ) -> OffDesignResult:
        """Solve the off-design operating point."""

        fc = FlightConditions(altitude_m=altitude_m, mach=mach)
        t4_K = self.t4_schedule(altitude_m, mach)
        T1 = fc.T1
        P1 = fc.Pt1
        P_ambient = fc.P_ambient
        V_flight = fc.V_flight
        theta = T1 / 288.15
        delta = P1 / 101325.0

        warnings: List[str] = []

        W_air_design = self.design.W_air_kg_s
        N_design = self.design.N_design_rpm

        W_air_guess = W_air_guess_kg_s if W_air_guess_kg_s is not None else W_air_design
        N_guess = N_guess_rpm if N_guess_rpm is not None else N_design

        # ------------------------------------------------------------------
        # Coupled off-design solve.
        #
        # Unknowns: (W_air, N). Residuals:
        #   S = shaft-power imbalance [W]  (PR_t follows from turbine-map
        #       flow compatibility, so the turbine map is fully enforced)
        #   Z = nozzle mass-flow compatibility [kg/s]
        # Nested 1-D root finds:
        #   inner: S(W_air) = 0 along the compressor speed line at fixed N
        #   outer: Z(N) = 0 over the permissible speed range
        # ------------------------------------------------------------------

        n_evals = 0

        # N bounds: intersection of compressor NcMap and turbine NpMap domains
        nc_vals = self.comp_map.map.axis_values[self.comp_map.map.axis_names.index('NcMap')]
        np_vals_t = self.turb_map.map.axis_values[self.turb_map._axis_index['NpMap']]
        s_Np = self.turb_scalars['s_Np']
        sqrt_theta_t4 = math.sqrt(t4_K / 288.15)
        N_lo = max(
            float(np.min(nc_vals)) * self.comp_scalars['s_Nc'] * math.sqrt(theta),
            float(np.min(np_vals_t)) * s_Np * sqrt_theta_t4,
        )
        N_hi = min(
            float(np.max(nc_vals)) * self.comp_scalars['s_Nc'] * math.sqrt(theta),
            float(np.max(np_vals_t)) * s_Np * sqrt_theta_t4,
        )
        if N_lo >= N_hi:
            raise ValueError(
                f"Off-design at altitude={altitude_m} m, Mach={mach}: compressor NcMap "
                f"and turbine NpMap speed domains do not overlap "
                f"(["
                f"{float(np.min(nc_vals)) * self.comp_scalars['s_Nc'] * math.sqrt(theta):.0f}, "
                f"{float(np.max(nc_vals)) * self.comp_scalars['s_Nc'] * math.sqrt(theta):.0f}"
                f"] vs ["
                f"{float(np.min(np_vals_t)) * s_Np * sqrt_theta_t4:.0f}, "
                f"{float(np.max(np_vals_t)) * s_Np * sqrt_theta_t4:.0f}] rpm)"
            )

        def _try_evaluate(W_air: float, N_val: float):
            nonlocal n_evals
            n_evals += 1
            try:
                return self._evaluate(W_air, N_val, fc, t4_K), None
            except ValueError as e:
                return None, str(e)

        def flow_root_at_N(N_val: float, use_adaptive: bool = True):
            """Solve turbine-flow compatibility along the speed line at fixed N.

            The turbine map is choked (constant WpMap per speed line), so the
            gas-path corrected flow reaching the turbine must equal the map's
            choked level: R_flow(W_air) = Wc_turb - WpMap(NpMap)*s_Wp = 0.
            PR_t is solved internally from shaft-power balance.

            Args:
                N_val: Shaft speed [rpm]
                use_adaptive: If True, run adaptive fine scan when fast path
                    fails. Set False for outer scan bracket finding to avoid
                    expensive fine scans at map edges.

            Returns (W_air, ev, None) on success, or (None, None, reason).
            """
            Nc_val = corrected_speed(N_val, T1)
            NcMap_val = Nc_val / self.comp_scalars['s_Nc']

            # Feasible W_air window on this speed line: the compressor can
            # match any Wc between the line's min and max WcMap (map arrays,
            # interpolated between NcMap grid points). No coarse probing.
            window = self._comp_line_window(NcMap_val, delta, math.sqrt(theta))
            if window is None:
                return None, None, (
                    f'NcMap={NcMap_val:.4f} outside compressor map speed domain'
                )
            w_lo, w_hi = window

            # ------------------------------------------------------------------
            # Fast path: 13-point uniform scan (preserves original evaluation
            # order and infeasible entries as None).
            # ------------------------------------------------------------------
            fast_path_evals = []
            for w in np.linspace(w_lo, w_hi, 13):
                ev_s, err = _try_evaluate(w, N_val)
                if ev_s is not None:
                    fast_path_evals.append((float(w), float(ev_s.turbine_flow_residual)))
                else:
                    fast_path_evals.append((float(w), None))

            # Check for sign change in the fast path (adjacent feasible entries only)
            w_root = None
            for (w1, s1), (w2, s2) in zip(fast_path_evals, fast_path_evals[1:]):
                if s1 is not None and s2 is not None and s1 * s2 <= 0:
                    if s1 == 0.0:
                        w_root = w1
                    elif s2 == 0.0:
                        w_root = w2
                    else:
                        def _s(ww):
                            ev_s, _ = _try_evaluate(ww, N_val)
                            if ev_s is None:
                                raise ValueError('flow evaluation failed during refinement')
                            return ev_s.turbine_flow_residual
                        try:
                            w_root = brentq(_s, w1, w2, xtol=1e-7, rtol=1e-12, maxiter=60)
                        except ValueError:
                            continue
                    break

            if w_root is not None:
                ev_s, err = _try_evaluate(w_root, N_val)
                if ev_s is not None:
                    return float(w_root), ev_s, None

            # ------------------------------------------------------------------
            # Adaptive refinement: only run when explicitly requested.
            # Fine scan at 0.001 kg/s resolution. Preserves all evaluations in
            # original order including infeasible entries (None). Never
            # constructs brackets across infeasible samples. Uses brentq only
            # on actual feasible sign-changing brackets. Re-evaluates every
            # accepted root and validates its residual.
            # ------------------------------------------------------------------
            if use_adaptive:
                w_samples = np.arange(w_lo, w_hi + 1e-9, 0.001)
                fine_evals = []

                for w in w_samples:
                    ev_s, err = _try_evaluate(float(w), N_val)
                    if ev_s is not None:
                        fine_evals.append((float(w), float(ev_s.turbine_flow_residual)))
                    else:
                        fine_evals.append((float(w), None))

                # Check for sign change within connected feasible intervals
                # (never bridge infeasible samples)
                for (w1, s1), (w2, s2) in zip(fine_evals, fine_evals[1:]):
                    if s1 is not None and s2 is not None and s1 * s2 <= 0:
                        if s1 == 0.0:
                            w_root = w1
                        elif s2 == 0.0:
                            w_root = w2
                        else:
                            def _s(ww):
                                ev_s, _ = _try_evaluate(ww, N_val)
                                if ev_s is None:
                                    raise ValueError('flow evaluation failed during refinement')
                                return ev_s.turbine_flow_residual
                            try:
                                w_root = brentq(_s, w1, w2, xtol=1e-7, rtol=1e-12, maxiter=60)
                            except ValueError:
                                continue
                        break

                if w_root is not None:
                    ev_s, err = _try_evaluate(w_root, N_val)
                    if ev_s is not None:
                        return float(w_root), ev_s, None

            # ------------------------------------------------------------------
            # No sign change found anywhere. Report using the fast-path range
            # for consistency with original behavior.
            # ------------------------------------------------------------------
            feasible_fast = [s for _, s in fast_path_evals if s is not None]
            if feasible_fast:
                return None, None, (
                    f'turbine flow never matches the choked map flow on this speed line '
                    f'(R from {feasible_fast[0]:+.3e} to {feasible_fast[-1]:+.3e} kg/s)'
                )
            return None, None, 'turbine/nozzle evaluation failed across the speed line'

        def nozzle_residual_at_N(N_val: float, use_adaptive: bool = True):
            w, ev_s, reason = flow_root_at_N(N_val, use_adaptive=use_adaptive)
            if ev_s is None:
                return None, None, None, reason
            return ev_s.nozzle_mass_flow_residual, w, ev_s, None

        # Outer scan: N where the nozzle residual changes sign
        # Use fast path only (no adaptive refinement) for bracket finding
        scan = []
        failed = []
        for N_val in np.linspace(N_lo, N_hi, 25):
            z, w, ev_s, reason = nozzle_residual_at_N(float(N_val), use_adaptive=False)
            if z is None:
                failed.append((float(N_val), reason))
            else:
                scan.append((float(N_val), z, w, ev_s))

        N_solved = None
        W_air_solved = None
        ev_final = None

        for N_val, z, w, ev_s in scan:
            if z == 0.0:
                N_solved, W_air_solved, ev_final = N_val, w, ev_s
                break

        if N_solved is None:
            for (N1, z1, _, _), (N2, z2, _, _) in zip(scan, scan[1:]):
                if z1 * z2 < 0:
                    # Prefer brentq for full precision when the residual
                    # function is defined and continuous throughout the
                    # bracket. Fall back to feasibility-aware interval
                    # refinement only if brentq hits an infeasible
                    # intermediate speed (platform-dependent numerical
                    # noise can make some shaft speeds infeasible).
                    try:
                        def _z(NN):
                            zz, _, _, reason_z = nozzle_residual_at_N(NN, use_adaptive=True)
                            if zz is None:
                                raise ValueError(
                                    f'nozzle solve failed at N={NN:.1f}: {reason_z}'
                                )
                            return zz
                        N_solved = brentq(_z, N1, N2, xtol=1e-3, rtol=1e-10, maxiter=40)
                    except ValueError:
                        # Platform-dependent numerical noise can make some
                        # intermediate shaft speeds infeasible. Identify
                        # connected feasible intervals within [N1, N2] by
                        # scanning at fine resolution, then apply brentq
                        # only within the sub-interval that has a sign
                        # change using actual residuals.
                        fine_N = np.arange(N1, N2 + 0.05, 0.1)
                        fine_scan = []

                        for NN in fine_N:
                            NN = float(NN)
                            zz, _, _, _ = nozzle_residual_at_N(NN, use_adaptive=True)

                            if zz is None or not np.isfinite(zz):
                                fine_scan.append((NN, None))
                            else:
                                fine_scan.append((NN, float(zz)))

                        N_sub_solved = None

                        # Only inspect adjacent points in the original scan.
                        # Never bridge a sampled infeasible shaft speed.
                        for (Na, za), (Nb, zb) in zip(
                            fine_scan, fine_scan[1:]
                        ):
                            if za is None or zb is None:
                                continue

                            if za * zb >= 0:
                                continue

                            def _z_sub(NN):
                                zz_sub, _, _, reason_sub = nozzle_residual_at_N(NN, use_adaptive=True)

                                if zz_sub is None or not np.isfinite(zz_sub):
                                    raise ValueError(
                                        f"Infeasible shaft speed N={NN:.4f}: "
                                        f"{reason_sub}"
                                    )

                                return float(zz_sub)

                            try:
                                N_sub_solved = brentq(
                                    _z_sub,
                                    Na,
                                    Nb,
                                    xtol=1e-3,
                                    rtol=1e-10,
                                    maxiter=40,
                                )
                                break

                            except ValueError:
                                continue

                        if N_sub_solved is not None:
                            N_solved = N_sub_solved
                        else:
                            # No feasible sign-changing sub-interval found;
                            # try next bracket from the coarse scan.
                            continue
                    break

        if N_solved is not None and ev_final is None:
            z, W_air_solved, ev_final, reason = nozzle_residual_at_N(float(N_solved), use_adaptive=True)
            if ev_final is None:
                N_solved = None

        if N_solved is None:
            lines = []
            for N_val, z, w, ev_s in scan:
                lines.append(
                    f'    N={N_val:8.1f} rpm: W_air={w:7.3f} kg/s, '
                    f'flow_res={ev_s.turbine_flow_residual:+9.4f} kg/s, '
                    f'shaft_res={ev_s.shaft_power_residual_W:+9.1f} W, '
                    f'nozzle_res={z:+9.4f} kg/s, Fn={ev_s.F_net_N:8.1f} N'
                )
            for N_val, reason in failed:
                lines.append(f'    N={N_val:8.1f} rpm: {reason}')
            msg = (
                f"Off-design at altitude={altitude_m} m, Mach={mach}: nozzle mass-flow "
                f"compatibility cannot be satisfied within component maps."
            )
            if scan:
                best = min(scan, key=lambda t: abs(t[1]))
                msg += f" Closest point N={best[0]:.1f} rpm: nozzle_res={best[1]:+.4f} kg/s."
            raise ValueError(msg + '\n  Speed-line scan:\n' + '\n'.join(lines))

        ev = ev_final

        converged = (
            abs(ev.turbine_flow_residual) < 0.01
            and abs(ev.shaft_power_residual_W) < 10.0
            and abs(ev.nozzle_mass_flow_residual) < 0.01
        )

        if not converged:
            warnings.append(
                f'Search did not fully converge: flow res={ev.turbine_flow_residual:.4f} kg/s, '
                f'shaft res={ev.shaft_power_residual_W:.1f} W, '
                f'nozzle res={ev.nozzle_mass_flow_residual:.3f} kg/s'
            )

        map_boundary_status = 'within'
        if not ev.compressor_off_design.converged:
            warnings.append('Compressor map off-design did not converge.')
            map_boundary_status = 'outside_map'
        if not ev.turbine_off_design.converged:
            warnings.append('Turbine map off-design did not converge.')
            map_boundary_status = 'outside_map'

        return OffDesignResult(
            altitude_m=altitude_m,
            mach=mach,
            t4_K=t4_K,
            W_air_kg_s=ev.W_air_kg_s,
            N_rpm=ev.N_rpm,
            FAR=ev.FAR,
            W_fuel_kg_s=ev.W_fuel_kg_s,
            W_gas_kg_s=ev.W_gas_kg_s,
            T1_K=ev.T1_K,
            P1_Pa=ev.P1_Pa,
            T2_K=ev.T2_K,
            P2_Pa=ev.P2_Pa,
            T3_K=ev.T3_K,
            P3_Pa=ev.P3_Pa,
            T4_K_out=ev.T4_K_out,
            P4_Pa=ev.P4_Pa,
            T_exit_K=ev.T_exit_K,
            P_exit_Pa=ev.P_exit_Pa,
            V_exit_ms=ev.V_exit_ms,
            M_exit=ev.M_exit,
            compressor_off_design=ev.compressor_off_design,
            turbine_off_design=ev.turbine_off_design,
            pr_turbine=ev.pr_turbine,
            W_compressor_W=ev.W_compressor_W,
            W_turbine_W=ev.W_turbine_W,
            shaft_power_residual_W=ev.shaft_power_residual_W,
            shaft_power_residual_pct=ev.shaft_power_residual_pct,
            nozzle_off_design=ev.nozzle_off_design,
            F_gross_N=ev.F_gross_N,
            F_ram_drag_N=ev.F_ram_drag_N,
            F_pressure_N=ev.F_pressure_N,
            F_net_N=ev.F_net_N,
            TSFC_kg_N_s=ev.TSFC_kg_N_s,
            specific_thrust_N_kg_s=ev.specific_thrust_N_kg_s,
            converged=converged,
            iterations=n_evals,
            map_boundary_status=map_boundary_status,
            warnings=warnings,
        )

    # ------------------------------------------------------------------
    # Internal evaluation
    # ------------------------------------------------------------------

    def _evaluate(
        self,
        W_air: float,
        N_rpm: float,
        fc: FlightConditions,
        t4_K: float,
    ):
        """Evaluate engine at given W_air and N."""
        T1 = fc.T1
        P1 = fc.Pt1
        P_ambient = fc.P_ambient
        V_flight = fc.V_flight

        warnings: List[str] = []

        # Compressor (station 1 -> 2)
        Wc_in = corrected_flow(W_air, T1, P1)
        Nc_in = corrected_speed(N_rpm, T1)

        try:
            comp_off = self.comp_map.off_design(
                Nc_target=Nc_in,
                Wc_target=Wc_in,
                scalars=self.comp_scalars,
            )
        except ValueError as e:
            warnings.append(f'Compressor map: {e}')
            raise

        PR_c = comp_off.PR
        eff_c = comp_off.eff

        T2 = compressor_temp_rise_actual(T1, PR_c, eff_c, GAMMA_AIR)
        P2 = P1 * PR_c

        # Combustor (station 2 -> 3)
        T3 = t4_K
        LHV_eff = self.design.eta_comb * LHV
        FAR = (T3 * CP_GAS - CP_AIR * T2) / (LHV_eff - T3 * CP_GAS)

        if FAR <= 0 or FAR > 0.1:
            warnings.append(f'FAR={FAR:.6f} outside valid range (0, 0.1].')
            FAR = max(0.001, min(FAR, 0.1))

        W_fuel = FAR * W_air
        W_gas = W_air * (1.0 + FAR)
        P3 = P2

        # Compressor power
        W_comp = W_air * CP_AIR * (T2 - T1)

        # Turbine (station 3 -> 4)
        Wc_turb = corrected_flow(W_gas, T3, P3)
        Nc_turb = corrected_speed(N_rpm, T3)

        s_Np = self.turb_scalars['s_Np']
        NpMap = Nc_turb / s_Np

        np_vals = self.turb_map.map.axis_values[self.turb_map._axis_index['NpMap']]
        np_min = float(np.min(np_vals))
        np_max = float(np.max(np_vals))
        if NpMap < np_min or NpMap > np_max:
            warnings.append(
                f'Turbine map: required NpMap={NpMap:.3f} rpm outside '
                f'map domain [{np_min:.3f}, {np_max:.3f}]'
            )
            raise ValueError(
                f'Turbine map: NpMap={NpMap:.3f} outside domain [{np_min:.3f}, {np_max:.3f}]'
            )

        # Turbine (station 3 -> 4). The turbine map is choked: WpMap is
        # constant along each speed line, so PR_t follows from shaft-power
        # balance and turbine flow compatibility is an outer residual of
        # the coupled solve (see solve()).
        pr_map_vals_t = self.turb_map.map.axis_values[self.turb_map._axis_index['PRmap']]
        pr_map_min_t = float(np.min(pr_map_vals_t))
        pr_map_max_t = float(np.max(pr_map_vals_t))
        pr_t_min = (pr_map_min_t - 1.0) * self.turb_scalars['s_PR'] + 1.0
        pr_t_max = (pr_map_max_t - 1.0) * self.turb_scalars['s_PR'] + 1.0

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
            W_turb = W_gas * CP_GAS * (T3 - T4)
            return W_turb * self.eta_mech - W_comp

        f_lo = shaft_residual(pr_t_min)
        f_hi = shaft_residual(pr_t_max)

        if f_lo == 0.0:
            PR_t = pr_t_min
        elif f_hi == 0.0:
            PR_t = pr_t_max
        elif f_lo * f_hi < 0:
            PR_t = brentq(shaft_residual, pr_t_min, pr_t_max, xtol=1e-8, rtol=1e-10, maxiter=100)
        else:
            raise ValueError(
                f'Turbine shaft balance: cannot find PR_t in valid range '
                f'[{pr_t_min:.3f}, {pr_t_max:.3f}] '
                f'(residuals f_lo={f_lo:.3e} W, f_hi={f_hi:.3e} W)'
            )

        prmap_solved = (PR_t - 1.0) / self.turb_scalars['s_PR'] + 1.0
        eff_t = self.turb_map.get_eff_at(NpMap, prmap_solved) * self.turb_scalars['s_eff']
        Wp_map = self.turb_map.get_wp_map_at(NpMap, prmap_solved)
        T4 = turbine_temp_drop_actual(T3, PR_t, eff_t, GAMMA_GAS)
        P4 = P3 / PR_t

        W_turb = W_gas * CP_GAS * (T3 - T4)
        shaft_residual_W = W_turb * self.eta_mech - W_comp
        shaft_residual_pct = shaft_residual_W / abs(W_comp) * 100.0 if abs(W_comp) > 0 else 0.0
        turbine_flow_residual = Wc_turb - Wp_map * self.turb_scalars['s_Wp']

        turb_off = TurbineOffDesignResult(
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
        )

        # Nozzle
        try:
            nozzle_off = self.nozzle.off_design(
                P5_0_Pa=P4,
                T5_0_K=T4,
                m_dot_gas_kg_s=W_gas,
                P_ambient_Pa=P_ambient,
            )
        except ValueError as e:
            warnings.append(f'Nozzle: {e}')
            raise

        m_dot_capacity = (
            self.A_throat_m2
            * P4
            * math.sqrt(GAMMA_GAS / (R_GAS * T4))
            * self._crit_factor
        )
        nozzle_mass_flow_residual = W_gas - m_dot_capacity

        F_gross = W_gas * nozzle_off.V_exit_ms
        F_ram_drag = W_air * V_flight
        F_pressure = (nozzle_off.P_exit_Pa - P_ambient) * self.A_exit_m2
        F_net = F_gross + F_pressure - F_ram_drag

        specific_thrust = F_net / W_air if W_air > 0 else 0.0
        TSFC = W_fuel / F_net if F_net > 0 else 0.0

        class _Eval:
            pass

        ev = _Eval()
        ev.W_air_kg_s = W_air
        ev.N_rpm = N_rpm
        ev.FAR = FAR
        ev.W_fuel_kg_s = W_fuel
        ev.W_gas_kg_s = W_gas
        ev.T1_K = T1
        ev.P1_Pa = P1
        ev.T2_K = T2
        ev.P2_Pa = P2
        ev.T3_K = T3
        ev.P3_Pa = P3
        ev.T4_K_out = T4
        ev.P4_Pa = P4
        ev.T_exit_K = nozzle_off.T_exit_K
        ev.P_exit_Pa = nozzle_off.P_exit_Pa
        ev.V_exit_ms = nozzle_off.V_exit_ms
        ev.M_exit = nozzle_off.M_exit
        ev.compressor_off_design = comp_off
        ev.turbine_off_design = turb_off
        ev.pr_turbine = PR_t
        ev.W_compressor_W = W_comp
        ev.W_turbine_W = W_turb
        ev.shaft_power_residual_W = shaft_residual_W
        ev.shaft_power_residual_pct = shaft_residual_pct
        ev.nozzle_off_design = nozzle_off
        ev.F_gross_N = F_gross
        ev.F_ram_drag_N = F_ram_drag
        ev.F_pressure_N = F_pressure
        ev.F_net_N = F_net
        ev.TSFC_kg_N_s = TSFC
        ev.specific_thrust_N_kg_s = specific_thrust
        ev.warnings = warnings
        ev.nozzle_mass_flow_residual = nozzle_mass_flow_residual
        ev.turbine_flow_residual = turbine_flow_residual

        return ev

    def _comp_line_window(self, NcMap_val: float, delta: float, sqrt_theta: float):
        """Engine W_air window matchable on the compressor speed line.

        The compressor can match any corrected flow between the minimum and
        maximum WcMap along the constant-NcMap line (interpolated between
        NcMap grid points at the default alpha). Returns (w_lo, w_hi) in
        kg/s of engine air flow, or None if NcMap is outside the map speed
        domain or the line is degenerate.
        """
        md = self.comp_map.map
        ax = md.axis_names
        wc_arr = np.asarray(md.output_arrays['WcMap'], dtype=float)  # lbm/s
        a_i = ax.index('alphaMap')
        n_i = ax.index('NcMap')
        r_i = ax.index('RlineMap')
        nc_grid = np.asarray(md.axis_values[n_i], dtype=float)
        if NcMap_val < float(nc_grid[0]) or NcMap_val > float(nc_grid[-1]):
            return None
        wc_min = wc_arr.min(axis=r_i)  # shape: all axes except Rline
        wc_max = wc_arr.max(axis=r_i)
        a_pos = a_i if a_i < r_i else a_i - 1
        wc_min0 = np.take(wc_min, 0, axis=a_pos)  # default alpha slice -> Nc grid
        wc_max0 = np.take(wc_max, 0, axis=a_pos)
        wc_lo_kg = float(np.interp(NcMap_val, nc_grid, wc_min0)) * 0.45359237
        wc_hi_kg = float(np.interp(NcMap_val, nc_grid, wc_max0)) * 0.45359237
        s_Wc = self.comp_scalars['s_Wc']
        w_lo = wc_lo_kg * s_Wc * delta / sqrt_theta
        w_hi = wc_hi_kg * s_Wc * delta / sqrt_theta
        if w_hi <= w_lo:
            return None
        return (w_lo, w_hi)