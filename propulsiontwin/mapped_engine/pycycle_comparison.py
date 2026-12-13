"""Predictive pyCycle cross-validation for Phase 11.

Performs design-point matching and predictive off-design comparison
between PropulsionTwin's mapped-cycle model and pyCycle's reference
implementation.

Follows the pyCycle design/off-design architecture:
- Design mode: establishes engine flow areas and map scalars
- Off-design mode: holds those fixed and predicts operating point

Off-design runs WITHOUT a thrust target: FAR follows the T4 schedule,
Nmech balances shaft power, W matches the frozen design nozzle throat
area. Thrust, mass flow and station states are predictions.

Does NOT tune outputs to force agreement. Documents all remaining
differences in thermodynamic properties, component models, and conventions.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional
from pathlib import Path

import pycycle.api as pyc

from .design_point import DesignPointResult, DesignPointEngine
from .off_design import OffDesignEngine, OffDesignResult, T4Schedule
from .envelope import PerformanceEnvelope
from .atmosphere import FlightConditions, ISAAtmosphere
from .corrected_vars import corrected_flow, corrected_speed
from .map_data import MapProvenance


# ---------------------------------------------------------------------------
# Conversion factors
# ---------------------------------------------------------------------------

LBF_TO_N = 4.4482216152605
KG_S_TO_LBM_S = 2.20462262185
N_TO_LBF = 1.0 / LBF_TO_N
LBM_S_TO_KG_S = 1.0 / KG_S_TO_LBM_S
HP_TO_W = 745.699872
DEGR_TO_K = 5.0 / 9.0
K_TO_DEGR = 9.0 / 5.0
PA_TO_PSI = 1.0 / 6894.757293168
PSI_TO_PA = 6894.757293168
TSFC_ENG_TO_SI = 0.45359237 / (4.4482216152605 * 3600.0)  # lbm/lbf/hr -> kg/(N*s)


@dataclass
class PyCycleDesignResult:
    """pyCycle design-point result (from BalanceComp design mode)."""

    # Conditions
    mach: float
    alt_ft: float
    alt_m: float

    # Design parameters
    comp_pr: float
    comp_eff: float
    turb_eff: float
    t4_target_degR: float
    fn_target_lbf: float

    # Solved balances
    turb_pr: float
    far: float
    w_air_lbm_s: float
    w_fuel_lbm_s: float
    nmech_rpm: float

    # Shaft power
    shaft_pwr_in_hp: float
    shaft_pwr_out_hp: float
    shaft_pwr_net_hp: float

    # Thrust
    fg_lbf: float
    fn_lbf: float
    ram_drag_lbf: float

    # Performance
    tsfc_lbm_lbf_hr: float
    opr: float

    # Stations (degR, psi)
    t2_degR: float
    t3_degR: float
    t4_degR: float
    t5_degR: float
    t8_degR: float

    p2_psi: float
    p3_psi: float
    p4_psi: float
    p5_psi: float
    p8_psi: float

    # Nozzle throat area (from design, used for off-design)
    nozzle_throat_area_in2: Optional[float] = None

    # Map scalars calibrated by the design run (consumed by off-design)
    comp_s_Wc: float = 0.0
    comp_s_PR: float = 0.0
    comp_s_eff: float = 0.0
    comp_s_Nc: float = 0.0
    turb_s_Wp: float = 0.0
    turb_s_PR: float = 0.0
    turb_s_eff: float = 0.0
    turb_s_Np: float = 0.0

    converged: bool = False


@dataclass
class PyCycleOffDesignResult:
    """pyCycle off-design result (frozen geometry, predicted thrust)."""

    # Conditions
    mach: float
    alt_ft: float
    alt_m: float

    # T4 schedule (same as design)
    t4_target_degR: float

    # Solved balances (off-design: FAR for T4, Nmech for shaft, W for area)
    far: float
    nmech_rpm: float
    w_air_lbm_s: float

    # Shaft power
    shaft_pwr_in_hp: float = 0.0
    shaft_pwr_net_hp: float = 0.0

    # Thrust (PREDICTION)
    fg_lbf: float = 0.0
    fn_lbf: float = 0.0
    ram_drag_lbf: float = 0.0

    # Performance
    tsfc_lbm_lbf_hr: float = 0.0
    opr: float = 0.0

    # Stations
    t2_degR: float = 0.0
    t3_degR: float = 0.0
    t4_degR: float = 0.0
    t5_degR: float = 0.0
    t8_degR: float = 0.0

    p2_psi: float = 0.0
    p3_psi: float = 0.0
    p4_psi: float = 0.0
    p5_psi: float = 0.0
    p8_psi: float = 0.0

    # Component pressure ratios
    comp_pr: float = 0.0
    turb_pr: float = 0.0

    # Corrected quantities at the compressor face
    comp_Wc_lbm_s: float = 0.0
    comp_Nc_rpm: float = 0.0

    converged: bool = False


@dataclass
class CrossValidationComparison:
    """Side-by-side comparison of PropulsionTwin vs pyCycle."""

    case_name: str
    altitude_m: float
    mach: float

    # PropulsionTwin (SI)
    pt: Dict[str, Any] = field(default_factory=dict)

    # pyCycle (converted to SI)
    pyc: Dict[str, Any] = field(default_factory=dict)

    # Relative differences
    rel_diff: Dict[str, float] = field(default_factory=dict)

    def as_dict(self) -> Dict[str, Any]:
        return {
            'case_name': self.case_name,
            'altitude_m': self.altitude_m,
            'mach': self.mach,
            'propulsiontwin': self.pt,
            'pycycle': self.pyc,
            'rel_diff_percent': self.rel_diff,
        }


# ---------------------------------------------------------------------------
# pyCycle design/off-design model
# ---------------------------------------------------------------------------

class PyCycleTurbojet(pyc.Cycle):
    """pyCycle turbojet with design/off-design support.

    Follows the official example_cycles/simple_turbojet.py architecture.
    """

    def initialize(self):
        super().initialize()
        self.options.declare('nmech_upper', default=1e6,
                             desc='Upper bound for the off-design Nmech balance '
                                  '(keeps NcMap inside the compressor map domain)')

    def setup(self):
        import openmdao.api as om

        self.options['thermo_method'] = 'TABULAR'
        self.options['thermo_data'] = pyc.AIR_JETA_TAB_SPEC
        FUEL_TYPE = "FAR"
        design = self.options['design']

        self.add_subsystem('fc', pyc.FlightConditions())
        self.add_subsystem('inlet', pyc.Inlet())
        self.add_subsystem('comp', pyc.Compressor(map_data=pyc.NCP01, design=design),
                           promotes_inputs=['Nmech'])
        self.add_subsystem('burner', pyc.Combustor(fuel_type=FUEL_TYPE))
        self.add_subsystem('turb', pyc.Turbine(map_data=pyc.LPT2269, design=design),
                           promotes_inputs=['Nmech'])
        self.add_subsystem('nozz', pyc.Nozzle(nozzType='CV', lossCoef='Cv'))
        self.add_subsystem('shaft', pyc.Shaft(num_ports=2), promotes_inputs=['Nmech'])
        self.add_subsystem('perf', pyc.Performance(num_nozzles=1, num_burners=1))

        self.pyc_connect_flow('fc.Fl_O', 'inlet.Fl_I', connect_w=False)
        self.pyc_connect_flow('inlet.Fl_O', 'comp.Fl_I')
        self.pyc_connect_flow('comp.Fl_O', 'burner.Fl_I')
        self.pyc_connect_flow('burner.Fl_O', 'turb.Fl_I')
        self.pyc_connect_flow('turb.Fl_O', 'nozz.Fl_I')

        self.connect('comp.trq', 'shaft.trq_0')
        self.connect('turb.trq', 'shaft.trq_1')

        self.connect('fc.Fl_O:stat:P', 'nozz.Ps_exhaust')

        self.connect('inlet.Fl_O:tot:P', 'perf.Pt2')
        self.connect('comp.Fl_O:tot:P', 'perf.Pt3')
        self.connect('burner.Wfuel', 'perf.Wfuel_0')
        self.connect('inlet.F_ram', 'perf.ram_drag')
        self.connect('nozz.Fg', 'perf.Fg_0')

        balance = self.add_subsystem('balance', om.BalanceComp())
        if design:
            balance.add_balance('W', units='lbm/s', eq_units='lbf', rhs_name='Fn_target')
            self.connect('balance.W', 'inlet.Fl_I:stat:W')
            self.connect('perf.Fn', 'balance.lhs:W')

            balance.add_balance('FAR', eq_units='degR', lower=1e-4, val=0.017, rhs_name='T4_target')
            self.connect('balance.FAR', 'burner.Fl_I:FAR')
            self.connect('burner.Fl_O:tot:T', 'balance.lhs:FAR')

            balance.add_balance('turb_PR', val=1.5, lower=1.001, upper=8.0, eq_units='hp', rhs_val=0.)
            self.connect('balance.turb_PR', 'turb.PR')
            self.connect('shaft.pwr_net', 'balance.lhs:turb_PR')
        else:
            # Predictive off-design: no thrust target. FAR follows the T4
            # schedule, Nmech balances shaft power, W matches the frozen
            # design nozzle throat area (set via balance.rhs:W).
            balance.add_balance('FAR', eq_units='degR', lower=1e-4, val=0.017, rhs_name='T4_target')
            self.connect('balance.FAR', 'burner.Fl_I:FAR')
            self.connect('burner.Fl_O:tot:T', 'balance.lhs:FAR')

            balance.add_balance('Nmech', val=1.5, units='rpm', lower=500.,
                                upper=self.options['nmech_upper'],
                                eq_units='hp', rhs_val=0.)
            self.connect('balance.Nmech', 'Nmech')
            self.connect('shaft.pwr_net', 'balance.lhs:Nmech')

            balance.add_balance('W', val=168.0, units='lbm/s', eq_units='inch**2')
            self.connect('balance.W', 'inlet.Fl_I:stat:W')
            self.connect('nozz.Throat:stat:area', 'balance.lhs:W')

        newton = self.nonlinear_solver = om.NewtonSolver()
        newton.options['atol'] = 1e-6
        newton.options['rtol'] = 1e-6
        newton.options['iprint'] = -1
        newton.options['maxiter'] = 30
        newton.options['solve_subsystems'] = True
        newton.options['max_sub_solves'] = 100
        newton.options['reraise_child_analysiserror'] = False
        # Damped steps per pyCycle's own off-design tests: keeps the map
        # inputs inside their interpolation domains during iteration.
        newton.linesearch = om.BoundsEnforceLS()
        newton.linesearch.options['bound_enforcement'] = 'scalar'
        newton.linesearch.options['iprint'] = -1

        self.linear_solver = om.DirectSolver()

        super().setup()


# ---------------------------------------------------------------------------
# pyCycle design runner
# ---------------------------------------------------------------------------

def run_pycycle_design(
    mach: float,
    alt_ft: float,
    comp_pr: float,
    comp_eff: float,
    turb_eff: float,
    t4_target_degR: float,
    fn_target_lbf: float,
    w_guess_lbm_s: float = 62.0,
    turb_pr_guess: float = 4.5,
    nmech_guess_rpm: float = 10000.0,
    far_guess: float = 0.02,
) -> PyCycleDesignResult:
    """Run pyCycle in design mode (BalanceComp shaft balance).

    Returns
    -------
    PyCycleDesignResult
        Design-point result with solved turbine PR, mass flow, etc.
    """
    import openmdao.api as om
    prob = om.Problem()
    prob.model = PyCycleTurbojet()
    prob.model.options['design'] = True

    prob.setup(check=False)

    prob.set_val('fc.MN', mach)
    prob.set_val('fc.alt', alt_ft, units='ft')
    prob.set_val('comp.PR', comp_pr)
    prob.set_val('comp.eff', comp_eff)
    prob.set_val('turb.eff', turb_eff)
    prob.set_val('balance.Fn_target', fn_target_lbf, units='lbf')
    prob.set_val('balance.T4_target', t4_target_degR, units='degR')

    prob.set_val('balance.FAR', far_guess)
    prob.set_val('balance.W', w_guess_lbm_s, units='lbm/s')
    prob.set_val('balance.turb_PR', turb_pr_guess)
    prob.set_val('comp.Nmech', nmech_guess_rpm, units='rpm')

    prob.set_solver_print(level=-1)
    prob.run_model()

    def gv(path, units=None):
        v = prob.get_val(path, units=units)
        return float(v[0]) if hasattr(v, '__len__') else float(v)

    pwr_in = gv('shaft.pwr_in', 'hp')
    pwr_out = gv('shaft.pwr_out', 'hp')
    pwr_net = gv('shaft.pwr_net', 'hp')

    fg = gv('nozz.Fg', 'lbf')
    fn = gv('perf.Fn', 'lbf')
    ram_drag = gv('inlet.F_ram', 'lbf')
    tsfc = gv('perf.TSFC')
    opr = gv('perf.OPR')

    t2 = gv('inlet.Fl_O:tot:T', 'degR')
    t3 = gv('comp.Fl_O:tot:T', 'degR')
    t4 = gv('burner.Fl_O:tot:T', 'degR')
    t5 = gv('turb.Fl_O:tot:T', 'degR')
    t8 = gv('nozz.Fl_O:tot:T', 'degR')

    p2 = gv('inlet.Fl_O:tot:P', 'psi')
    p3 = gv('comp.Fl_O:tot:P', 'psi')
    p4 = gv('burner.Fl_O:tot:P', 'psi')
    p5 = gv('turb.Fl_O:tot:P', 'psi')
    p8 = gv('nozz.Fl_O:tot:P', 'psi')

    turb_pr = gv('balance.turb_PR')
    far = gv('balance.FAR')
    w_air = gv('inlet.calcs_inlet.W_in', 'lbm/s')
    w_fuel = gv('burner.Wfuel', 'lbm/s')
    nmech = gv('comp.Nmech', 'rpm')
    nozzle_mn = gv('nozz.Fl_O:stat:MN')
    nozzle_area_in2 = gv('nozz.Throat:stat:area', 'inch**2')

    comp_s_Wc = gv('comp.s_Wc')
    comp_s_PR = gv('comp.s_PR')
    comp_s_eff = gv('comp.s_eff')
    comp_s_Nc = gv('comp.s_Nc')
    turb_s_Wp = gv('turb.s_Wp')
    turb_s_PR = gv('turb.s_PR')
    turb_s_eff = gv('turb.s_eff')
    turb_s_Np = gv('turb.s_Np')

    result = PyCycleDesignResult(
        mach=mach,
        alt_ft=alt_ft,
        alt_m=alt_ft * 0.3048,
        comp_pr=comp_pr,
        comp_eff=comp_eff,
        turb_eff=turb_eff,
        t4_target_degR=t4_target_degR,
        fn_target_lbf=fn_target_lbf,
        turb_pr=turb_pr,
        far=far,
        w_air_lbm_s=w_air,
        w_fuel_lbm_s=w_fuel,
        nmech_rpm=nmech,
        shaft_pwr_in_hp=pwr_in,
        shaft_pwr_out_hp=pwr_out,
        shaft_pwr_net_hp=pwr_net,
        fg_lbf=fg,
        fn_lbf=fn,
        ram_drag_lbf=ram_drag,
        tsfc_lbm_lbf_hr=tsfc,
        opr=opr,
        t2_degR=t2,
        t3_degR=t3,
        t4_degR=t4,
        t5_degR=t5,
        t8_degR=t8,
        p2_psi=p2,
        p3_psi=p3,
        p4_psi=p4,
        p5_psi=p5,
        p8_psi=p8,
        nozzle_throat_area_in2=nozzle_area_in2,
        comp_s_Wc=comp_s_Wc,
        comp_s_PR=comp_s_PR,
        comp_s_eff=comp_s_eff,
        comp_s_Nc=comp_s_Nc,
        turb_s_Wp=turb_s_Wp,
        turb_s_PR=turb_s_PR,
        turb_s_eff=turb_s_eff,
        turb_s_Np=turb_s_Np,
        converged=abs(pwr_net) < 1.0,
    )
    return result


# ---------------------------------------------------------------------------
# pyCycle off-design runner (predictive)
# ---------------------------------------------------------------------------

def run_pycycle_off_design(
    design_result: PyCycleDesignResult,
    mach: float,
    alt_ft: float,
    t4_target_degR: float,
    nmech_guess_rpm: float = 10000.0,
    w_guess_lbm_s: float = 44.0,
    far_guess: float = 0.02,
) -> PyCycleOffDesignResult:
    """Run pyCycle in predictive off-design mode (no thrust target).

    Frozen from the design run: nozzle throat area and calibrated map
    scalars (comp s_Wc/s_PR/s_eff/s_Nc, turb s_Wp/s_PR/s_eff/s_Np).
    Balances:
      - FAR   -> T4 schedule (throttle), NOT a thrust target
      - Nmech -> shaft power = 0
      - W     -> frozen design nozzle throat area (balance.rhs:W)
    Mass flow, speed and thrust are predictions.
    """
    import openmdao.api as om
    """Run pyCycle in predictive off-design mode (no thrust target).

    Frozen from the design run: nozzle throat area and calibrated map
    scalars (comp s_Wc/s_PR/s_eff/s_Nc, turb s_Wp/s_PR/s_eff/s_Np).
    Balances:
      - FAR   -> T4 schedule (throttle), NOT a thrust target
      - Nmech -> shaft power = 0
      - W     -> frozen design nozzle throat area (balance.rhs:W)
    Mass flow, speed and thrust are predictions.
    """
    if design_result.nozzle_throat_area_in2 is None:
        raise ValueError('design result lacks nozzle throat area; run design first')

    # Nmech upper bound keeps corrected speed inside the compressor map:
    # NcMap = Nmech/(sqrt(theta)*s_Nc) <= 1.14 of the map's 1.15 limit.
    atm = ISAAtmosphere(alt_ft * 0.3048)
    Tt_degR = (atm.temperature * (1.0 + 0.2 * mach * mach)) * K_TO_DEGR
    nmech_upper = 1.14 * design_result.comp_s_Nc * math.sqrt(Tt_degR / 518.67)

    prob = om.Problem()
    prob.model = PyCycleTurbojet()
    prob.model.options['design'] = False
    prob.model.options['nmech_upper'] = nmech_upper
    prob.setup(check=False)

    prob.set_val('fc.MN', mach)
    prob.set_val('fc.alt', alt_ft, units='ft')
    prob.set_val('balance.T4_target', t4_target_degR, units='degR')
    prob.set_val('balance.rhs:W', design_result.nozzle_throat_area_in2, units='inch**2')

    # Frozen map scalars from the design calibration
    prob.set_val('comp.s_Wc', design_result.comp_s_Wc)
    prob.set_val('comp.s_PR', design_result.comp_s_PR)
    prob.set_val('comp.s_eff', design_result.comp_s_eff)
    prob.set_val('comp.s_Nc', design_result.comp_s_Nc)
    prob.set_val('turb.s_Wp', design_result.turb_s_Wp)
    prob.set_val('turb.s_PR', design_result.turb_s_PR)
    prob.set_val('turb.s_eff', design_result.turb_s_eff)
    prob.set_val('turb.s_Np', design_result.turb_s_Np)

    # Initial guesses
    prob.set_val('balance.FAR', far_guess)
    prob.set_val('balance.Nmech', nmech_guess_rpm, units='rpm')
    prob.set_val('balance.W', w_guess_lbm_s, units='lbm/s')

    prob.set_solver_print(level=-1)
    prob.run_model()

    def gv(path, units=None):
        v = prob.get_val(path, units=units)
        return float(v[0]) if hasattr(v, '__len__') else float(v)

    far = gv('balance.FAR')
    nmech = gv('balance.Nmech')
    w_air = gv('inlet.calcs_inlet.W_in', 'lbm/s')
    pwr_in = gv('shaft.pwr_in', 'hp')
    pwr_net = gv('shaft.pwr_net', 'hp')
    comp_wc = gv('comp.Wc', 'lbm/s')
    comp_nc = gv('comp.Nc', 'rpm')

    fg = gv('nozz.Fg', 'lbf')
    fn = gv('perf.Fn', 'lbf')
    ram_drag = gv('inlet.F_ram', 'lbf')
    tsfc = gv('perf.TSFC')
    opr = gv('perf.OPR')

    t2 = gv('inlet.Fl_O:tot:T', 'degR')
    t3 = gv('comp.Fl_O:tot:T', 'degR')
    t4 = gv('burner.Fl_O:tot:T', 'degR')
    t5 = gv('turb.Fl_O:tot:T', 'degR')
    t8 = gv('nozz.Fl_O:tot:T', 'degR')

    p2 = gv('inlet.Fl_O:tot:P', 'psi')
    p3 = gv('comp.Fl_O:tot:P', 'psi')
    p4 = gv('burner.Fl_O:tot:P', 'psi')
    p5 = gv('turb.Fl_O:tot:P', 'psi')
    p8 = gv('nozz.Fl_O:tot:P', 'psi')

    comp_pr = gv('comp.PR')
    turb_pr = gv('turb.PR')

    result = PyCycleOffDesignResult(
        mach=mach,
        alt_ft=alt_ft,
        alt_m=alt_ft * 0.3048,
        t4_target_degR=t4_target_degR,
        far=far,
        nmech_rpm=nmech,
        w_air_lbm_s=w_air,
        shaft_pwr_in_hp=pwr_in,
        shaft_pwr_net_hp=pwr_net,
        fg_lbf=fg,
        fn_lbf=fn,
        ram_drag_lbf=ram_drag,
        tsfc_lbm_lbf_hr=tsfc,
        opr=opr,
        t2_degR=t2,
        t3_degR=t3,
        t4_degR=t4,
        t5_degR=t5,
        t8_degR=t8,
        p2_psi=p2,
        p3_psi=p3,
        p4_psi=p4,
        p5_psi=p5,
        p8_psi=p8,
        comp_pr=comp_pr,
        turb_pr=turb_pr,
        comp_Wc_lbm_s=comp_wc,
        comp_Nc_rpm=comp_nc,
        converged=abs(pwr_net) < 1.0,
    )
    return result


# ---------------------------------------------------------------------------
# Cross-validation: PropulsionTwin vs pyCycle
# ---------------------------------------------------------------------------

def _rel_diff(pt_val: float, pyc_val: float) -> float:
    """Percent relative difference |pt-pyc|/|pyc|*100 (0 if both ~0)."""
    denom = abs(pyc_val)
    if denom < 1e-12:
        return 0.0 if abs(pt_val) < 1e-12 else float('inf')
    return abs(pt_val - pyc_val) / denom * 100.0


def compare_design_point(
    pt_result: DesignPointResult,
    pyc_result: PyCycleDesignResult,
) -> CrossValidationComparison:
    """Compare PropulsionTwin design-point result with pyCycle design-point result.

    Converts pyCycle English units to SI for comparison.
    """
    case_name = f"design_M{pyc_result.mach}_alt{pyc_result.alt_m:.0f}m"

    pt = {
        'W_air_kg_s': pt_result.W_air_kg_s,
        'W_fuel_kg_s': pt_result.W_fuel_kg_s,
        'FAR': pt_result.FAR,
        'N_rpm': pt_result.N_design_rpm,
        'pr_compressor': pt_result.compressor_design.PR,
        'pr_turbine': pt_result.pr_turbine,
        'F_gross_N': pt_result.F_gross_N + pt_result.F_pressure_N,
        'F_ram_drag_N': pt_result.F_ram_drag_N,
        'F_net_N': pt_result.F_net_N,
        'TSFC_kg_N_s': pt_result.TSFC_kg_N_s,
        # Station mapping: PT 1/2/3/4 = inlet/comp-exit/burner-exit/turb-exit
        # == pyCycle 2/3/4/5.
        'T_inlet_exit_K': pt_result.T1_K,
        'T_comp_exit_K': pt_result.T2_K,
        'T_burner_exit_K': pt_result.T3_K,
        'T_turb_exit_K': pt_result.T4_K,
        'P_inlet_exit_Pa': pt_result.P1_Pa,
        'P_comp_exit_Pa': pt_result.P2_Pa,
        'P_burner_exit_Pa': pt_result.P3_Pa,
        'P_turb_exit_Pa': pt_result.P4_Pa,
    }

    pyc = {
        'W_air_kg_s': pyc_result.w_air_lbm_s * LBM_S_TO_KG_S,
        'W_fuel_kg_s': pyc_result.w_fuel_lbm_s * LBM_S_TO_KG_S,
        'FAR': pyc_result.far,
        'N_rpm': pyc_result.nmech_rpm,
        'pr_compressor': pyc_result.comp_pr,
        'pr_turbine': pyc_result.turb_pr,
        'F_gross_N': pyc_result.fg_lbf * LBF_TO_N,
        'F_ram_drag_N': pyc_result.ram_drag_lbf * LBF_TO_N,
        'F_net_N': pyc_result.fn_lbf * LBF_TO_N,
        'TSFC_kg_N_s': pyc_result.tsfc_lbm_lbf_hr * TSFC_ENG_TO_SI,
        'T_inlet_exit_K': pyc_result.t2_degR * DEGR_TO_K,
        'T_comp_exit_K': pyc_result.t3_degR * DEGR_TO_K,
        'T_burner_exit_K': pyc_result.t4_degR * DEGR_TO_K,
        'T_turb_exit_K': pyc_result.t5_degR * DEGR_TO_K,
        'P_inlet_exit_Pa': pyc_result.p2_psi * PSI_TO_PA,
        'P_comp_exit_Pa': pyc_result.p3_psi * PSI_TO_PA,
        'P_burner_exit_Pa': pyc_result.p4_psi * PSI_TO_PA,
        'P_turb_exit_Pa': pyc_result.p5_psi * PSI_TO_PA,
    }

    rel = {k: _rel_diff(pt[k], pyc[k]) for k in pt}

    return CrossValidationComparison(
        case_name=case_name,
        altitude_m=pyc_result.alt_m,
        mach=pyc_result.mach,
        pt=pt,
        pyc=pyc,
        rel_diff=rel,
    )


def compare_off_design(
    pt_result: OffDesignResult,
    pyc_result: PyCycleOffDesignResult,
) -> CrossValidationComparison:
    """Compare predicted off-design operating points (equivalent quantities only).

    Station mapping: PT stations 1/2/3/4 (inlet/comp-exit/burner-exit/
    turb-exit) correspond to pyCycle stations 2/3/4/5. Gross thrust is
    compared as PT (F_gross + F_pressure) vs pyCycle Fg (momentum +
    pressure). Compressor shaft power is PT W_comp vs pyCycle pwr_in.
    """
    case_name = f"offdesign_M{pyc_result.mach}_alt{pyc_result.alt_m:.0f}m"

    pt = {
        'W_air_kg_s': pt_result.W_air_kg_s,
        'W_fuel_kg_s': pt_result.W_fuel_kg_s,
        'FAR': pt_result.FAR,
        'N_rpm': pt_result.N_rpm,
        'Wc_kg_s': corrected_flow(pt_result.W_air_kg_s, pt_result.T1_K, pt_result.P1_Pa),
        'Nc_rpm': corrected_speed(pt_result.N_rpm, pt_result.T1_K),
        'pr_compressor': pt_result.compressor_off_design.PR,
        'pr_turbine': pt_result.pr_turbine,
        'F_gross_N': pt_result.F_gross_N + pt_result.F_pressure_N,
        'F_ram_drag_N': pt_result.F_ram_drag_N,
        'F_net_N': pt_result.F_net_N,
        'TSFC_kg_N_s': pt_result.TSFC_kg_N_s,
        'T_comp_exit_K': pt_result.T2_K,
        'T_burner_exit_K': pt_result.T3_K,
        'T_turb_exit_K': pt_result.T4_K_out,
        'P_comp_exit_Pa': pt_result.P2_Pa,
        'P_burner_exit_Pa': pt_result.P3_Pa,
        'P_turb_exit_Pa': pt_result.P4_Pa,
        'comp_shaft_power_W': pt_result.W_compressor_W,
    }

    pyc = {
        'W_air_kg_s': pyc_result.w_air_lbm_s * LBM_S_TO_KG_S,
        'W_fuel_kg_s': pyc_result.far * pyc_result.w_air_lbm_s * LBM_S_TO_KG_S,
        'FAR': pyc_result.far,
        'N_rpm': pyc_result.nmech_rpm,
        'Wc_kg_s': pyc_result.comp_Wc_lbm_s * LBM_S_TO_KG_S,
        'Nc_rpm': pyc_result.comp_Nc_rpm,
        'pr_compressor': pyc_result.comp_pr,
        'pr_turbine': pyc_result.turb_pr,
        'F_gross_N': pyc_result.fg_lbf * LBF_TO_N,
        'F_ram_drag_N': pyc_result.ram_drag_lbf * LBF_TO_N,
        'F_net_N': pyc_result.fn_lbf * LBF_TO_N,
        'TSFC_kg_N_s': pyc_result.tsfc_lbm_lbf_hr * TSFC_ENG_TO_SI,
        'T_comp_exit_K': pyc_result.t3_degR * DEGR_TO_K,
        'T_burner_exit_K': pyc_result.t4_degR * DEGR_TO_K,
        'T_turb_exit_K': pyc_result.t5_degR * DEGR_TO_K,
        'P_comp_exit_Pa': pyc_result.p3_psi * PSI_TO_PA,
        'P_burner_exit_Pa': pyc_result.p4_psi * PSI_TO_PA,
        'P_turb_exit_Pa': pyc_result.p5_psi * PSI_TO_PA,
        'comp_shaft_power_W': pyc_result.shaft_pwr_in_hp * HP_TO_W,
    }

    rel = {k: _rel_diff(pt[k], pyc[k]) for k in pt}

    return CrossValidationComparison(
        case_name=case_name,
        altitude_m=pyc_result.alt_m,
        mach=pyc_result.mach,
        pt=pt,
        pyc=pyc,
        rel_diff=rel,
    )


def save_comparison(comparison: CrossValidationComparison, path: str | Path) -> None:
    """Save a single comparison to JSON."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(comparison.as_dict(), f, indent=2)


def save_comparisons(comparisons: List[CrossValidationComparison], path: str | Path) -> None:
    """Save a list of comparisons to JSON."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, 'w', encoding='utf-8') as f:
        json.dump([c.as_dict() for c in comparisons], f, indent=2)
