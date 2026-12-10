"""Design-point turbojet solver with component performance maps.

Establishes the engine configuration at a design point using:
- ISA-1976 atmospheric conditions
- Map-based compressor and turbine (NCP01 / LPT2269 from pyCycle)
- Shaft-power balance to solve for turbine pressure ratio (not prescribed)
- Nozzle throat area derived from design mass flow
- Corrected component-map scaling factors frozen for off-design use

All units SI.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, Optional

from scipy.optimize import brentq

from propulsiontwin.constants import (
    CP_AIR, CP_GAS, GAMMA_AIR, GAMMA_GAS, R_AIR, R_GAS, LHV,
)
from propulsiontwin.thermo import (
    compressor_temp_rise_actual,
    turbine_temp_drop_actual,
    fuel_air_ratio,
)

from .atmosphere import FlightConditions
from .corrected_vars import corrected_flow, corrected_speed
from .map_data import load_pycycle_map, MapDataSource, MapProvenance
from .compressor_map import CompressorMapModel, CompressorDesignResult
from .turbine_map import TurbineMapModel, TurbineDesignResult
from .nozzle_compat import NozzleCompatModel, NozzleDesignResult


# ---------------------------------------------------------------------------
# Mechanical / accessory loss model
# ---------------------------------------------------------------------------

MECHANICAL_EFFICIENCY_DEFAULT = 0.99  # Shaft mechanical efficiency (1% loss)


@dataclass
class DesignPointResult:
    """Complete design-point engine configuration."""

    # Flight condition
    flight_conditions: FlightConditions = field(repr=False)

    # Design inputs
    pr_compressor: float
    t3_target_K: float          # Turbine inlet temperature [K]
    eta_c: float                # Compressor isentropic efficiency
    eta_t: float                # Turbine isentropic efficiency
    eta_comb: float             # Combustor efficiency
    eta_mech: float             # Shaft mechanical efficiency
    nozzle_type: str            # 'convergent' or 'convergent_divergent'

    # Design mass flow and shaft speed
    W_air_kg_s: float           # Design air mass flow [kg/s]
    N_design_rpm: float         # Design shaft speed [rpm]

    # Station states
    T0_K: float                 # Freestream static temperature [K]
    P0_Pa: float                # Freestream static pressure [Pa]
    T1_K: float                 # Compressor inlet total temperature [K]
    P1_Pa: float                # Compressor inlet total pressure [Pa]
    T2_K: float                 # Compressor exit static temperature [K]
    P2_Pa: float                # Compressor exit static pressure [Pa]
    T3_K: float                 # Combustor exit / turbine inlet temperature [K]
    P3_Pa: float                # Combustor exit pressure [Pa]
    T4_K: float                 # Turbine exit static temperature [K]
    P4_Pa: float                # Turbine exit pressure [Pa]
    T5_K: float                 # Nozzle inlet temperature [K]
    P5_Pa: float                # Nozzle inlet pressure [Pa]
    T_exit_K: float             # Nozzle exit static temperature [K]
    P_exit_Pa: float            # Nozzle exit static pressure [Pa]
    V_exit_ms: float            # Nozzle exit velocity [m/s]
    M_exit: float               # Nozzle exit Mach [-]

    # Combustor
    FAR: float                  # Fuel-air ratio [-]
    W_fuel_kg_s: float          # Fuel mass flow [kg/s]
    W_gas_kg_s: float           # Gas mass flow [kg/s]

    # Map design results
    compressor_design: CompressorDesignResult = field(repr=False)
    turbine_design: TurbineDesignResult = field(repr=False)

    # Turbine pressure ratio (from shaft balance)
    pr_turbine: float

    # Shaft power
    W_compressor_W: float       # Compressor power [W]
    W_turbine_W: float          # Turbine power [W]
    shaft_power_residual_W: float  # W_turbine * eta_mech - W_compressor

    # Nozzle design result
    nozzle_design: NozzleDesignResult = field(repr=False)

    # Thrust
    F_gross_N: float
    F_ram_drag_N: float
    F_pressure_N: float
    F_net_N: float

    # Performance
    TSFC_kg_N_s: float
    specific_thrust_N_kg_s: float

    def as_dict(self) -> Dict[str, Any]:
        return {
            'flight_conditions': self.flight_conditions.as_dict(),
            'pr_compressor': self.pr_compressor,
            't3_target_K': self.t3_target_K,
            'eta_c': self.eta_c,
            'eta_t': self.eta_t,
            'eta_comb': self.eta_comb,
            'eta_mech': self.eta_mech,
            'nozzle_type': self.nozzle_type,
            'W_air_kg_s': self.W_air_kg_s,
            'N_design_rpm': self.N_design_rpm,
            'T0_K': self.T0_K,
            'P0_Pa': self.P0_Pa,
            'T1_K': self.T1_K,
            'P1_Pa': self.P1_Pa,
            'T2_K': self.T2_K,
            'P2_Pa': self.P2_Pa,
            'T3_K': self.T3_K,
            'P3_Pa': self.P3_Pa,
            'T4_K': self.T4_K,
            'P4_Pa': self.P4_Pa,
            'T5_K': self.T5_K,
            'P5_Pa': self.P5_Pa,
            'T_exit_K': self.T_exit_K,
            'P_exit_Pa': self.P_exit_Pa,
            'V_exit_ms': self.V_exit_ms,
            'M_exit': self.M_exit,
            'FAR': self.FAR,
            'W_fuel_kg_s': self.W_fuel_kg_s,
            'W_gas_kg_s': self.W_gas_kg_s,
            'pr_turbine': self.pr_turbine,
            'W_compressor_W': self.W_compressor_W,
            'W_turbine_W': self.W_turbine_W,
            'shaft_power_residual_W': self.shaft_power_residual_W,
            'F_gross_N': self.F_gross_N,
            'F_ram_drag_N': self.F_ram_drag_N,
            'F_pressure_N': self.F_pressure_N,
            'F_net_N': self.F_net_N,
            'TSFC_kg_N_s': self.TSFC_kg_N_s,
            'specific_thrust_N_kg_s': self.specific_thrust_N_kg_s,
            'compressor_design': self.compressor_design.as_dict(),
            'turbine_design': self.turbine_design.as_dict(),
            'nozzle_design': self.nozzle_design.as_dict(),
        }


class DesignPointEngine:
    """Design-point turbojet solver with component maps.

    Establishes the engine configuration at a design point using
    map-based components and shaft-power balance.

    Parameters
    ----------
    flight_conditions : FlightConditions
        Flight and inlet conditions at the design point.
    pr_compressor : float
        Design compressor pressure ratio [-].
    t3_target_K : float
        Design turbine inlet temperature [K].
    eta_c : float
        Compressor isentropic efficiency [-].
    eta_t : float
        Turbine isentropic efficiency [-].
    eta_comb : float
        Combustor efficiency [-].
    eta_mech : float
        Shaft mechanical efficiency [-] (accounts for accessory losses).
    nozzle_type : str
        'convergent' or 'convergent_divergent'.
    W_air_guess_kg_s : float
        Initial guess for design air mass flow [kg/s].
    N_guess_rpm : float
        Initial guess for design shaft speed [rpm].
    """

    def __init__(
        self,
        flight_conditions: FlightConditions,
        pr_compressor: float = 13.5,
        t3_target_K: float = 1600.0,
        eta_c: float = 0.85,
        eta_t: float = 0.86,
        eta_comb: float = 1.0,
        eta_mech: float = MECHANICAL_EFFICIENCY_DEFAULT,
        nozzle_type: str = 'convergent',
        W_air_guess_kg_s: float = 20.0,
        N_guess_rpm: float = 10000.0,
    ):
        self.fc = flight_conditions
        self.pr_compressor = pr_compressor
        self.t3_target_K = t3_target_K
        self.eta_c = eta_c
        self.eta_t = eta_t
        self.eta_comb = eta_comb
        self.eta_mech = eta_mech
        self.nozzle_type = nozzle_type
        self.W_air_guess = W_air_guess_kg_s
        self.N_guess = N_guess_rpm

        # Load maps - HPCMap/HPTMap are properly sized for our ~20 kg/s engine
        # NCP01/LPT2269 are for much larger engines and caused off-design map overflow
        self.comp_map_source: MapDataSource = load_pycycle_map('HPCMap')
        self.turb_map_source: MapDataSource = load_pycycle_map('HPTMap')

        self.comp_map = CompressorMapModel(self.comp_map_source)
        self.turb_map = TurbineMapModel(self.turb_map_source)

        self.nozzle = NozzleCompatModel(
            nozzle_type=nozzle_type,
            gamma=GAMMA_GAS,
            R=R_GAS,
            epsilon=4.0 if nozzle_type == 'convergent_divergent' else 1.0,
        )

        self.result: Optional[DesignPointResult] = None

    # ------------------------------------------------------------------
    # Station calculations
    # ------------------------------------------------------------------

    def _compressor(self, W_air: float, N_rpm: float):
        """Station 1 -> 2: compressor using map design mode.

        Returns (T2, P2, comp_design_result).
        """
        T1 = self.fc.T1
        P1 = self.fc.Pt1

        # Corrected variables at compressor inlet
        Wc = corrected_flow(W_air, T1, P1)
        Nc = corrected_speed(N_rpm, T1)

        # Compressor map design mode
        comp_design = self.comp_map.design(
            Nc=Nc,
            Wc=Wc,
            PR=self.pr_compressor,
            eff=self.eta_c,
        )

        # Actual temperature rise
        T2 = compressor_temp_rise_actual(T1, self.pr_compressor, self.eta_c, GAMMA_AIR)
        P2 = P1 * self.pr_compressor

        return T2, P2, comp_design

    def _combustor(self, T2: float, P2: float, W_air: float):
        """Station 2 -> 3: combustor energy balance.

        Solves for FAR given T3_target, then computes T3, P3.

        Returns (T3, P3, FAR, W_fuel, W_gas).
        """
        # Effective heat release with combustor efficiency
        LHV_eff = self.eta_comb * LHV

        # Solve for FAR: FAR = (T3 * CP_GAS - CP_AIR * T2) / (LHV_eff - T3 * CP_GAS)
        FAR = (self.t3_target_K * CP_GAS - CP_AIR * T2) / (LHV_eff - self.t3_target_K * CP_GAS)

        if FAR <= 0 or FAR > 0.1:
            raise ValueError(
                f"Combustor: computed FAR={FAR:.6f} outside valid range (0, 0.1]. "
                f"Check T3_target={self.t3_target_K} K, T2={T2:.1f} K."
            )

        W_fuel = FAR * W_air
        W_gas = W_air * (1.0 + FAR)

        T3 = self.t3_target_K
        P3 = P2  # Ideal pressure recovery

        return T3, P3, FAR, W_fuel, W_gas

    def _turbine(self, T3: float, P3: float, W_gas: float, W_air: float, T1: float, T2: float):
        """Station 3 -> 4: turbine with shaft-power balance.

        Solves for turbine pressure ratio from shaft balance:
            W_turbine * eta_mech = W_compressor

        Returns (T4, P4, pr_turbine, turb_design_result, W_comp, W_turb).
        """
        # Compressor power demand
        delta_T_comp = T2 - T1
        W_comp = W_air * CP_AIR * delta_T_comp

        # Required turbine power (accounting for mechanical efficiency)
        W_turb_required = W_comp / self.eta_mech

        # Solve for turbine PR from shaft balance
        def shaft_residual(pr_t: float) -> float:
            if pr_t <= 1.0 + 1e-6:
                return -W_turb_required  # W_turb ≈ 0 at PR=1, so residual = -required
            T4 = turbine_temp_drop_actual(T3, pr_t, self.eta_t, GAMMA_GAS)
            W_turb = W_gas * CP_GAS * (T3 - T4)
            return W_turb - W_turb_required

        # Bracket PR_t
        pr_lo = 1.0 + 1e-4
        pr_hi = 8.0

        f_lo = shaft_residual(pr_lo)
        f_hi = shaft_residual(pr_hi)

        if f_lo * f_hi > 0:
            pr_hi = 15.0
            f_hi = shaft_residual(pr_hi)
            if f_lo * f_hi > 0:
                raise ValueError(
                    f"Turbine shaft balance: cannot find PR_t in [{pr_lo}, {pr_hi}]. "
                    f"Residuals: f_lo={f_lo:.3e}, f_hi={f_hi:.3e}. "
                    f"W_comp={W_comp:.1f} W, W_turb_required={W_turb_required:.1f} W."
                )

        pr_t_solved = brentq(shaft_residual, pr_lo, pr_hi, xtol=1e-8, rtol=1e-10, maxiter=100)

        # Compute final T4, P4
        T4 = turbine_temp_drop_actual(T3, pr_t_solved, self.eta_t, GAMMA_GAS)
        P4 = P3 / pr_t_solved

        # Turbine map design mode (compute scalars for off-design)
        Tt3 = T3
        Pt3 = P3
        Wc_turb = corrected_flow(W_gas, Tt3, Pt3)
        Nc_turb = corrected_speed(self.N_guess, Tt3)

        turb_design = self.turb_map.design(
            Np=Nc_turb,
            Wp=Wc_turb,
            PR=pr_t_solved,
            eff=self.eta_t,
        )

        W_turb = W_gas * CP_GAS * (T3 - T4)

        return T4, P4, pr_t_solved, turb_design, W_comp, W_turb

    def _nozzle(self, T4: float, P4: float, W_gas: float):
        """Station 4 -> exit: nozzle.

        Returns (T_exit, P_exit, V_exit, M_exit, nozzle_design_result).
        """
        P_ambient = self.fc.P_ambient

        nozzle_result = self.nozzle.design(
            P5_0_Pa=P4,
            T5_0_K=T4,
            m_dot_gas_kg_s=W_gas,
            P_ambient_Pa=P_ambient,
        )

        return (
            nozzle_result.T_exit_K,
            nozzle_result.P_exit_Pa,
            nozzle_result.V_exit_ms,
            nozzle_result.M_exit,
            nozzle_result,
        )

    # ------------------------------------------------------------------
    # Main solve
    # ------------------------------------------------------------------

    def solve(self) -> DesignPointResult:
        """Run the design-point calculation.

        Returns
        -------
        DesignPointResult
            Complete design-point engine configuration.
        """
        fc = self.fc
        T1 = fc.T1
        P1 = fc.Pt1
        T_ambient = fc.T_ambient
        P_ambient = fc.P_ambient

        # Design mass flow and shaft speed (fixed at design point)
        W_air = self.W_air_guess
        N_rpm = self.N_guess

        # --- Compressor (station 1 -> 2) ---
        T2, P2, comp_design = self._compressor(W_air, N_rpm)

        # --- Combustor (station 2 -> 3) ---
        T3, P3, FAR, W_fuel, W_gas = self._combustor(T2, P2, W_air)

        # --- Turbine (station 3 -> 4) with shaft balance ---
        T4, P4, pr_turbine, turb_design, W_comp, W_turb = self._turbine(
            T3, P3, W_gas, W_air, T1, T2
        )

        # --- Nozzle (station 4 -> exit) ---
        T_exit, P_exit, V_exit, M_exit, nozzle_design = self._nozzle(
            T4, P4, W_gas
        )

        # --- Thrust ---
        F_gross = W_gas * V_exit
        F_ram_drag = W_air * fc.V_flight
        F_pressure = (P_exit - P_ambient) * nozzle_design.A_exit_m2
        F_net = F_gross + F_pressure - F_ram_drag

        # --- Performance metrics ---
        specific_thrust = F_net / W_air if W_air > 0 else 0.0
        TSFC = W_fuel / F_net if F_net > 0 else 0.0

        # Shaft power residual
        shaft_residual = W_turb * self.eta_mech - W_comp

        result = DesignPointResult(
            flight_conditions=fc,
            pr_compressor=self.pr_compressor,
            t3_target_K=self.t3_target_K,
            eta_c=self.eta_c,
            eta_t=self.eta_t,
            eta_comb=self.eta_comb,
            eta_mech=self.eta_mech,
            nozzle_type=self.nozzle_type,
            W_air_kg_s=W_air,
            N_design_rpm=N_rpm,
            T0_K=T_ambient,
            P0_Pa=P_ambient,
            T1_K=T1,
            P1_Pa=P1,
            T2_K=T2,
            P2_Pa=P2,
            T3_K=T3,
            P3_Pa=P3,
            T4_K=T4,
            P4_Pa=P4,
            T5_K=T4,
            P5_Pa=P4,
            T_exit_K=T_exit,
            P_exit_Pa=P_exit,
            V_exit_ms=V_exit,
            M_exit=M_exit,
            FAR=FAR,
            W_fuel_kg_s=W_fuel,
            W_gas_kg_s=W_gas,
            compressor_design=comp_design,
            turbine_design=turb_design,
            pr_turbine=pr_turbine,
            W_compressor_W=W_comp,
            W_turbine_W=W_turb,
            shaft_power_residual_W=shaft_residual,
            nozzle_design=nozzle_design,
            F_gross_N=F_gross,
            F_ram_drag_N=F_ram_drag,
            F_pressure_N=F_pressure,
            F_net_N=F_net,
            TSFC_kg_N_s=TSFC,
            specific_thrust_N_kg_s=specific_thrust,
        )

        self.result = result
        return result