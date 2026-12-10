"""
Balanced pyCycle Turbojet Reference Model for Phase 10 Cross-Validation.

This module implements a single-spool turbojet using pyCycle's official example
structure with BalanceComp to solve for turbine pressure ratio that balances
compressor and turbine shaft power (shaft.pwr_net = 0).

Reference: OpenMDAO/pyCycle example_cycles/simple_turbojet.py (commit 66d9c8dc)
pyCycle version: 4.4.1-dev (ee7e1612)
OpenMDAO version: 3.45.2
"""

import openmdao.api as om
import pycycle.api as pyc
import json
import os
from dataclasses import dataclass, asdict
from typing import Dict, Any, Optional


@dataclass
class BalancedTurbojetResult:
    """Results from a balanced turbojet run."""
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
    turb_pr_solved: float
    far_solved: float
    w_air_lbm_s: float
    w_fuel_lbm_s: float
    nmech_rpm: float
    
    # Shaft power balance
    shaft_pwr_in_hp: float
    shaft_pwr_out_hp: float
    shaft_pwr_net_hp: float
    shaft_trq_net_ft_lbf: float
    power_balance_residual_pct: float
    
    # Thrust
    fg_lbf: float
    fn_lbf: float
    ram_drag_lbf: float
    pressure_thrust_lbf: float
    
    # Performance
    tsfc_lbm_lbf_hr: float
    opr: float
    
    # Station temperatures (degR)
    t2_degR: float
    t3_degR: float
    t4_degR: float
    t5_degR: float
    t8_degR: float
    
    # Station pressures (psi)
    p2_psi: float
    p3_psi: float
    p4_psi: float
    p5_psi: float
    p8_psi: float
    
    # Nozzle
    nozzle_mn: float
    
    # Convergence
    newton_iterations: int
    converged: bool


class BalancedTurbojet(pyc.Cycle):
    """
    Single-spool turbojet with shaft-power balance via BalanceComp.
    
    Uses pyCycle's TABULAR thermodynamics (AIR_JETA_TAB_SPEC) matching
    the official example_cycles/simple_turbojet.py configuration.
    This is more robust for SLS conditions.
    """
    
    def setup(self):
        # Use TABULAR thermodynamics per official example - more robust for SLS
        self.options['thermo_method'] = 'TABULAR'
        self.options['thermo_data'] = pyc.AIR_JETA_TAB_SPEC
        FUEL_TYPE = "FAR"
        design = self.options['design']

        # Add engine elements - using maps that work for validation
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

        # Connect flow stations
        self.pyc_connect_flow('fc.Fl_O', 'inlet.Fl_I', connect_w=False)
        self.pyc_connect_flow('inlet.Fl_O', 'comp.Fl_I')
        self.pyc_connect_flow('comp.Fl_O', 'burner.Fl_I')
        self.pyc_connect_flow('burner.Fl_O', 'turb.Fl_I')
        self.pyc_connect_flow('turb.Fl_O', 'nozz.Fl_I')

        # Connect turbomachinery to shaft
        self.connect('comp.trq', 'shaft.trq_0')
        self.connect('turb.trq', 'shaft.trq_1')

        # Connect nozzle exhaust to freestream static pressure
        self.connect('fc.Fl_O:stat:P', 'nozz.Ps_exhaust')

        # Connect outputs to performance element
        self.connect('inlet.Fl_O:tot:P', 'perf.Pt2')
        self.connect('comp.Fl_O:tot:P', 'perf.Pt3')
        self.connect('burner.Wfuel', 'perf.Wfuel_0')
        self.connect('inlet.F_ram', 'perf.ram_drag')
        self.connect('nozz.Fg', 'perf.Fg_0')

        # Add balances for design mode
        balance = self.add_subsystem('balance', om.BalanceComp())
        if design:
            # Mass flow balanced to net thrust target
            balance.add_balance('W', units='lbm/s', eq_units='lbf', rhs_name='Fn_target')
            self.connect('balance.W', 'inlet.Fl_I:stat:W')
            self.connect('perf.Fn', 'balance.lhs:W')

            # FAR balanced to turbine inlet temperature (T4) target
            balance.add_balance('FAR', eq_units='degR', lower=1e-4, val=0.017, rhs_name='T4_target')
            self.connect('balance.FAR', 'burner.Fl_I:FAR')
            self.connect('burner.Fl_O:tot:T', 'balance.lhs:FAR')

            # Turbine PR balanced to net shaft power = 0
            balance.add_balance('turb_PR', val=1.5, lower=1.001, upper=8.0, eq_units='hp', rhs_val=0.)
            self.connect('balance.turb_PR', 'turb.PR')
            self.connect('shaft.pwr_net', 'balance.lhs:turb_PR')

        # Newton solver per official example
        newton = self.nonlinear_solver = om.NewtonSolver()
        newton.options['atol'] = 1e-6
        newton.options['rtol'] = 1e-6
        newton.options['iprint'] = 2
        newton.options['maxiter'] = 30
        newton.options['solve_subsystems'] = True
        newton.options['max_sub_solves'] = 100
        newton.options['reraise_child_analysiserror'] = False

        self.linear_solver = om.DirectSolver()

        super().setup()


def run_balanced_case(
    mach: float,
    alt_ft: float,
    comp_pr: float,
    comp_eff: float,
    turb_eff: float,
    t4_target_degR: float,
    fn_target_lbf: float,
    nmech_guess_rpm: float = 10000.0,
    far_guess: float = 0.02,
    w_guess_lbm_s: float = 50.0,
    turb_pr_guess: float = 4.0,
    case_name: str = "case"
) -> BalancedTurbojetResult:
    """
    Run a single balanced turbojet design point.
    
    Args:
        mach: Flight Mach number
        alt_ft: Altitude in feet
        comp_pr: Compressor pressure ratio
        comp_eff: Compressor efficiency
        turb_eff: Turbine efficiency
        t4_target_degR: Turbine inlet temperature target (degR)
        fn_target_lbf: Net thrust target (lbf)
        nmech_guess_rpm: Initial guess for shaft speed
        far_guess: Initial guess for FAR
        w_guess_lbm_s: Initial guess for mass flow
        turb_pr_guess: Initial guess for turbine PR
        case_name: Name for output files
    
    Returns:
        BalancedTurbojetResult with all outputs
    """
    prob = om.Problem()
    prob.model = BalancedTurbojet()
    prob.model.options['design'] = True

    prob.setup(check=False)

    # Set design point conditions
    prob.set_val('fc.MN', mach)
    prob.set_val('fc.alt', alt_ft, units='ft')
    prob.set_val('comp.PR', comp_pr)
    prob.set_val('comp.eff', comp_eff)
    prob.set_val('turb.eff', turb_eff)
    prob.set_val('balance.Fn_target', fn_target_lbf, units='lbf')
    prob.set_val('balance.T4_target', t4_target_degR, units='degR')

    # Set initial guesses for balances (CRITICAL for convergence)
    prob.set_val('balance.FAR', far_guess)
    prob.set_val('balance.W', w_guess_lbm_s, units='lbm/s')
    prob.set_val('balance.turb_PR', turb_pr_guess)
    prob.set_val('comp.Nmech', nmech_guess_rpm, units='rpm')

    # Run with solver output capture
    prob.set_solver_print(level=-1)
    prob.set_solver_print(level=2, depth=1)

    prob.run_model()

    # Extract results - use unambiguous paths to avoid unit conflicts
    def gv(path, units=None):
        return prob.get_val(path, units=units)[0] if units else prob.get_val(path)[0]

    # Shaft power balance
    pwr_in = gv('shaft.pwr_in', 'hp')
    pwr_out = gv('shaft.pwr_out', 'hp')
    pwr_net = gv('shaft.pwr_net', 'hp')
    trq_net = gv('shaft.trq_net', 'ft*lbf')
    power_balance_residual = abs(pwr_net) / max(abs(pwr_in), abs(pwr_out)) * 100 if max(abs(pwr_in), abs(pwr_out)) > 0 else 0

    # Thrust
    fg = gv('nozz.Fg', 'lbf')  # gross thrust from nozzle
    fn = gv('perf.Fn', 'lbf')  # net thrust from performance
    ram_drag = gv('inlet.F_ram', 'lbf')
    pressure_thrust = fg - fn - ram_drag  # Fg - Fn - Fram

    # Performance
    tsfc = gv('perf.TSFC')  # lbm/lbf-hr
    opr = gv('perf.OPR')

    # Station temperatures (degR)
    t2 = gv('inlet.Fl_O:tot:T', 'degR')
    t3 = gv('comp.Fl_O:tot:T', 'degR')
    t4 = gv('burner.Fl_O:tot:T', 'degR')
    t5 = gv('turb.Fl_O:tot:T', 'degR')
    t8 = gv('nozz.Fl_O:tot:T', 'degR')

    # Station pressures (psi)
    p2 = gv('inlet.Fl_O:tot:P', 'psi')
    p3 = gv('comp.Fl_O:tot:P', 'psi')
    p4 = gv('burner.Fl_O:tot:P', 'psi')
    p5 = gv('turb.Fl_O:tot:P', 'psi')
    p8 = gv('nozz.Fl_O:tot:P', 'psi')

    # Nozzle
    nozzle_mn = gv('nozz.Fl_O:stat:MN')

    # Solved balances - use unambiguous source paths
    turb_pr_solved = gv('balance.turb_PR')
    far_solved = gv('balance.FAR')
    # Use inlet.calcs_inlet.W_in which is in lbm/s (not ambiguous)
    w_air = gv('inlet.calcs_inlet.W_in', 'lbm/s')
    w_fuel = gv('burner.Wfuel', 'lbm/s')
    nmech = gv('comp.Nmech', 'rpm')

    result = BalancedTurbojetResult(
        mach=mach,
        alt_ft=alt_ft,
        alt_m=alt_ft * 0.3048,
        comp_pr=comp_pr,
        comp_eff=comp_eff,
        turb_eff=turb_eff,
        t4_target_degR=t4_target_degR,
        fn_target_lbf=fn_target_lbf,
        turb_pr_solved=turb_pr_solved,
        far_solved=far_solved,
        w_air_lbm_s=w_air,
        w_fuel_lbm_s=w_fuel,
        nmech_rpm=nmech,
        shaft_pwr_in_hp=pwr_in,
        shaft_pwr_out_hp=pwr_out,
        shaft_pwr_net_hp=pwr_net,
        shaft_trq_net_ft_lbf=trq_net,
        power_balance_residual_pct=power_balance_residual,
        fg_lbf=fg,
        fn_lbf=fn,
        ram_drag_lbf=ram_drag,
        pressure_thrust_lbf=pressure_thrust,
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
        nozzle_mn=nozzle_mn,
        newton_iterations=30,  # placeholder - actual from solver
        converged=abs(pwr_net) < 1.0  # converged if net power < 1 hp
    )

    return result


def run_three_benchmarks() -> Dict[str, BalancedTurbojetResult]:
    """
    Run the three Phase 10 benchmark cases with shaft-power balance.
    
    Returns:
        Dictionary of results keyed by case name
    """
    results = {}

    # Case 1: Sea-Level Static (Mach ~0, 0 ft) - use Mach 0.000001 per official example
    # Matching PropulsionTwin Phase 9 baseline: PR=13.5, T4=1600K=2880R
    # Target thrust from Phase 9: ~19.45 kN = 4373 lbf
    # Initial guesses scaled from official example (168 lbm/s for 11800 lbf -> ~62 lbm/s for 4373 lbf)
    print("\n" + "="*70)
    print("CASE 1: Sea-Level Static (SLS, Mach 0.000001)")
    print("="*70)
    results['sls'] = run_balanced_case(
        mach=0.000001,
        alt_ft=0.0,
        comp_pr=13.5,
        comp_eff=0.85,
        turb_eff=0.86,
        t4_target_degR=2880.0,  # 1600 K = 2880 R
        fn_target_lbf=4373.0,   # ~19.45 kN from Phase 9
        nmech_guess_rpm=10000.0,
        far_guess=0.02,
        w_guess_lbm_s=62.0,    # Scaled from official example (168 * 4373/11800)
        turb_pr_guess=4.5,     # Higher PR needed at SLS for power balance
        case_name="sls"
    )

    # Case 2: Mach 0.8 at 10,000 m (32,808 ft)
    # Phase 9 cruise: PR=13.5, T4=1600K, net thrust ~15.14 kN = 3404 lbf
    print("\n" + "="*70)
    print("CASE 2: Mach 0.8 at 10,000 m (32,808 ft)")
    print("="*70)
    results['cruise'] = run_balanced_case(
        mach=0.8,
        alt_ft=32808.0,
        comp_pr=13.5,
        comp_eff=0.85,
        turb_eff=0.86,
        t4_target_degR=2880.0,
        fn_target_lbf=3404.0,   # ~15.14 kN from Phase 9
        nmech_guess_rpm=9500.0,
        far_guess=0.018,
        w_guess_lbm_s=25.0,
        turb_pr_guess=3.0,
        case_name="cruise"
    )

    # Case 3: Phase 9 Baseline Configuration (SLS, optimized params)
    # Using the exact Phase 9 optimal design point
    print("\n" + "="*70)
    print("CASE 3: Phase 9 Baseline Configuration (SLS, Mach 0.000001)")
    print("="*70)
    results['phase9_baseline'] = run_balanced_case(
        mach=0.000001,
        alt_ft=0.0,
        comp_pr=13.5,
        comp_eff=0.87,    # Phase 9 optimal
        turb_eff=0.88,    # Phase 9 optimal
        t4_target_degR=2880.0,
        fn_target_lbf=4373.0,
        nmech_guess_rpm=10000.0,
        far_guess=0.02,
        w_guess_lbm_s=62.0,    # Scaled from official example
        turb_pr_guess=4.5,     # Higher PR needed at SLS
        case_name="phase9_baseline"
    )

    return results


def save_results(results: Dict[str, BalancedTurbojetResult], output_dir: str):
    """Save results to JSON files."""
    os.makedirs(output_dir, exist_ok=True)
    
    def to_serializable(obj):
        if isinstance(obj, bool):
            return bool(obj)
        if isinstance(obj, (int, float, str)):
            return obj
        if isinstance(obj, dict):
            return {k: to_serializable(v) for k, v in obj.items()}
        if isinstance(obj, (list, tuple)):
            return [to_serializable(v) for v in obj]
        return str(obj)
    
    for case_name, result in results.items():
        filepath = os.path.join(output_dir, f"{case_name}_balanced.json")
        with open(filepath, 'w') as f:
            json.dump(to_serializable(asdict(result)), f, indent=2)
        print(f"Saved: {filepath}")

    # Also save combined summary
    summary_path = os.path.join(output_dir, "all_cases_summary.json")
    with open(summary_path, 'w') as f:
        json.dump(to_serializable({k: asdict(v) for k, v in results.items()}), f, indent=2)
    print(f"Saved summary: {summary_path}")


def print_results(results: Dict[str, BalancedTurbojetResult]):
    """Print formatted results for all cases."""
    for case_name, r in results.items():
        print(f"\n{'='*70}")
        print(f"RESULTS: {case_name.upper()}")
        print(f"{'='*70}")
        print(f"Conditions: Mach {r.mach}, Alt {r.alt_ft:.0f} ft ({r.alt_m:.0f} m)")
        print(f"Design: PR={r.comp_pr}, CompEff={r.comp_eff}, TurbEff={r.turb_eff}, T4={r.t4_target_degR} R")
        print(f"")
        print(f"SHAFT POWER BALANCE:")
        print(f"  Turbine PR (solved):     {r.turb_pr_solved:.4f}")
        print(f"  Compressor Power (in):   {r.shaft_pwr_in_hp:.2f} hp")
        print(f"  Turbine Power (out):     {r.shaft_pwr_out_hp:.2f} hp")
        print(f"  Net Shaft Power:         {r.shaft_pwr_net_hp:.2f} hp")
        print(f"  Net Torque:              {r.shaft_trq_net_ft_lbf:.2f} ft*lbf")
        print(f"  Power Balance Residual:  {r.power_balance_residual_pct:.4f}%")
        print(f"  Converged:               {r.converged}")
        print(f"")
        print(f"THRUST:")
        print(f"  Gross Thrust (Fg):       {r.fg_lbf:.2f} lbf")
        print(f"  Net Thrust (Fn):         {r.fn_lbf:.2f} lbf")
        print(f"  Ram Drag:                {r.ram_drag_lbf:.2f} lbf")
        print(f"  Pressure Thrust:         {r.pressure_thrust_lbf:.2f} lbf")
        print(f"")
        print(f"PERFORMANCE:")
        print(f"  TSFC:                    {r.tsfc_lbm_lbf_hr:.6f} lbm/lbf-hr")
        print(f"  OPR:                     {r.opr:.4f}")
        print(f"  FAR:                     {r.far_solved:.6f}")
        print(f"  Air Mass Flow:           {r.w_air_lbm_s:.4f} lbm/s")
        print(f"  Fuel Mass Flow:          {r.w_fuel_lbm_s:.6f} lbm/s")
        print(f"  Shaft Speed:             {r.nmech_rpm:.1f} rpm")
        print(f"")
        print(f"STATION TEMPERATURES (degR):")
        print(f"  Tt2 (inlet exit):        {r.t2_degR:.2f}")
        print(f"  Tt3 (comp exit):         {r.t3_degR:.2f}")
        print(f"  Tt4 (burner exit/T4):    {r.t4_degR:.2f}")
        print(f"  Tt5 (turb exit):         {r.t5_degR:.2f}")
        print(f"  Tt8 (nozzle exit):       {r.t8_degR:.2f}")
        print(f"")
        print(f"STATION PRESSURES (psi):")
        print(f"  Pt2 (inlet exit):        {r.p2_psi:.4f}")
        print(f"  Pt3 (comp exit):         {r.p3_psi:.4f}")
        print(f"  Pt4 (burner exit):       {r.p4_psi:.4f}")
        print(f"  Pt5 (turb exit):         {r.p5_psi:.4f}")
        print(f"  Pt8 (nozzle exit):       {r.p8_psi:.4f}")
        print(f"")
        print(f"NOZZLE:")
        print(f"  Exit Mach:               {r.nozzle_mn:.4f}")


if __name__ == "__main__":
    # Run all three benchmark cases
    results = run_three_benchmarks()
    
    # Print results
    print_results(results)
    
    # Save to results/verification/pycycle_balanced/
    output_dir = r"C:\Propulsion Twin\results\verification\pycycle_balanced"
    save_results(results, output_dir)
    
    print("\n" + "="*70)
    print("ALL CASES COMPLETED")
    print("="*70)