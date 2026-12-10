"""Phase 12: Engine operability, fuel control, and thrust-scheduling tests."""

from __future__ import annotations

import json
import math
import os
import tempfile

import numpy as np
import pytest

from propulsiontwin.mapped_engine import (
    DesignPointEngine, FlightConditions, OffDesignEngine, T4Schedule,
    corrected_flow, corrected_speed, load_pycycle_map,
)
from propulsiontwin.mapped_engine.corrected_vars import (
    T_STD_K, P_STD_PA, uncorrect_flow, uncorrect_speed,
)
from propulsiontwin.operability import (
    default_limits, evaluate_constraints, default_throttle_schedule,
    map_throttle_to_t4, ThrottleSchedule, track_requested_thrust,
    SelectionPolicy, select_operating_point,
    generate_operability_envelope, save_operability_results,
    format_operability_summary,
)
from propulsiontwin.operability.limits import (
    LimitSource, LimitType, OperatingLimits,
)


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
def design_sls():
    fc = FlightConditions(altitude_m=0.0, mach=0.0)
    return DesignPointEngine(
        flight_conditions=fc,
        pr_compressor=13.5,
        t3_target_K=1600.0,
        eta_c=0.85,
        eta_t=0.86,
        eta_mech=0.99,
        nozzle_type='convergent',
        W_air_guess_kg_s=20.0,
        N_guess_rpm=10000.0,
    ).solve()


@pytest.fixture
def offdesign_sls(design_sls):
    off_engine = OffDesignEngine(design_sls, T4Schedule(t4_design_K=1600.0))
    return off_engine.solve(altitude_m=0.0, mach=0.0)


@pytest.fixture
def limits_sls(design_sls):
    comp_map = load_pycycle_map('HPCMap')
    turb_map = load_pycycle_map('HPTMap')
    return default_limits(
        comp_map, turb_map,
        design_sls.compressor_design.as_dict(),
        design_sls.turbine_design.as_dict(),
        design_sls.t3_target_K,
    )


# ---------------------------------------------------------------------------
# Corrected-flow unit verification
# ---------------------------------------------------------------------------

class TestCorrectedFlowUnits:
    def test_theta_delta_definitions(self):
        theta = 300.0 / T_STD_K
        delta = 110000.0 / P_STD_PA
        assert abs(theta - 300.0 / 288.15) < 1e-12
        assert abs(delta - 110000.0 / 101325.0) < 1e-12

    def test_corrected_flow_independent(self):
        W, Tt, Pt = 20.0, 288.15, 101325.0
        assert abs(corrected_flow(W, Tt, Pt) - 20.0) < 1e-12
        theta = 300.0 / T_STD_K
        delta = 110000.0 / P_STD_PA
        expected = 18.0 * math.sqrt(theta) / delta
        assert abs(corrected_flow(18.0, 300.0, 110000.0) - expected) < 1e-12

    def test_corrected_speed_independent(self):
        assert abs(corrected_speed(10000.0, 288.15) - 10000.0) < 1e-12
        theta = 225.0 / T_STD_K
        assert abs(corrected_speed(9000.0, 225.0) - 9000.0 / math.sqrt(theta)) < 1e-12

    def test_corrected_vars_roundtrip_exact(self):
        for W, Tt, Pt in [(20.0, 288.15, 101325.0), (15.0, 260.0, 60000.0)]:
            wc = corrected_flow(W, Tt, Pt)
            assert abs(uncorrect_flow(wc, Tt, Pt) - W) < 1e-9
        for N, Tt in [(10000.0, 288.15), (9000.0, 225.0)]:
            nc = corrected_speed(N, Tt)
            assert abs(uncorrect_speed(nc, Tt) - N) < 1e-9

    def test_ncp01_units_lbm_s(self):
        comp_map = load_pycycle_map('HPCMap')
        assert comp_map.output_units['WcMap'] == 'lbm/s'
        wc_max = float(np.max(comp_map.output_arrays['WcMap']))
        # NCP01 WcMap max in lbm/s (map data max corrected-flow value)
        assert abs(wc_max - 60.987) < 0.01

    def test_design_point_scaling_exact(self, design_sls):
        cd = design_sls.compressor_design
        td = design_sls.turbine_design
        assert abs(cd.s_Wc - cd.Wc / cd.WcMap) < 1e-12
        assert abs(cd.s_Nc - cd.Nc / cd.NcMap) < 1e-12
        assert abs(cd.s_PR - (cd.PR - 1.0) / (cd.PRmap - 1.0)) < 1e-12
        assert abs(td.s_Wp - td.Wp / td.WpMap) < 1e-12
        assert abs(td.s_Np - td.Np / td.NpMap) < 1e-12

    def test_uncorrect_import(self):
        from propulsiontwin.mapped_engine.corrected_vars import (
            uncorrect_flow, uncorrect_speed,
        )
        assert callable(uncorrect_flow)
        assert callable(uncorrect_speed)


# ---------------------------------------------------------------------------
# Operating limits
# ---------------------------------------------------------------------------

class TestOperatingLimits:
    def test_limit_provenance_fields(self, limits_sls):
        lim = limits_sls.limits[0]
        assert lim.source in (LimitSource.MAP_DATA, LimitSource.PHYSICAL, LimitSource.PROVISIONAL)
        assert lim.limit_type in (LimitType.MINIMUM, LimitType.MAXIMUM)
        assert lim.units
        assert lim.explanation

    def test_compressor_map_domain_limits_available(self, limits_sls):
        c = limits_sls.compressor
        assert c.nc_map_min_rpm is not None
        assert c.nc_map_max_rpm is not None
        assert c.wc_map_min_kg_s is not None
        assert c.wc_map_max_kg_s is not None
        assert c.pr_map_min is not None
        assert c.pr_map_max is not None

    def test_turbine_map_domain_limits_available(self, limits_sls):
        t = limits_sls.turbine
        assert t.np_map_min_rpm is not None
        assert t.np_map_max_rpm is not None
        assert t.wp_map_min_kg_s is not None
        assert t.wp_map_max_kg_s is not None
        assert t.pr_map_min is not None
        assert t.pr_map_max is not None

    def test_t4_physical_limit(self, limits_sls):
        assert limits_sls.engine.t4_max_K == 1600.0

    def test_surge_margin_unavailable(self, limits_sls):
        assert limits_sls.compressor.surge_line_available is False
        assert limits_sls.compressor.surge_margin_available is False
        assert limits_sls.compressor.choke_available is False
        surv = [l for l in limits_sls.limits if l.name == 'compressor surge margin']
        assert len(surv) == 1
        assert surv[0].value is None
        assert 'UNAVAILABLE' in surv[0].explanation

    def test_far_limits_unavailable(self, limits_sls):
        assert limits_sls.engine.far_min is None
        assert limits_sls.engine.far_max is None
        far_max = [l for l in limits_sls.limits if l.name == 'fuel-air ratio maximum'][0]
        assert far_max.value is None
        assert 'not a certified limit' in far_max.explanation

    def test_p2_limit_unavailable(self, limits_sls):
        assert limits_sls.engine.p2_max_Pa is None


# ---------------------------------------------------------------------------
# Constraint evaluation
# ---------------------------------------------------------------------------

class TestConstraints:
    def test_sls_all_ok(self, offdesign_sls, limits_sls, design_sls):
        cd = design_sls.compressor_design.as_dict()
        td = design_sls.turbine_design.as_dict()
        report = evaluate_constraints(
            offdesign_sls, limits_sls, design_sls.t3_target_K,
            comp_scalars=cd, turb_scalars=td,
        )
        assert report.all_ok
        assert report.violated == []


# ---------------------------------------------------------------------------
# Fuel scheduling / throttle mapping
# ---------------------------------------------------------------------------

class TestThrottleSchedule:
    def test_throttle_bounds(self):
        schedule = default_throttle_schedule(1600.0)
        with pytest.raises(ValueError):
            schedule(1.5)
        with pytest.raises(ValueError):
            schedule(-0.1)

    def test_idle_and_max(self):
        schedule = default_throttle_schedule(1600.0, t4_idle_K=900.0)
        assert abs(schedule(0.0) - 900.0) < 1e-9
        assert abs(schedule(1.0) - 1600.0) < 1e-9
        assert abs(schedule(0.5) - 1250.0) < 1e-9

    def test_quadratic_curve(self):
        schedule = ThrottleSchedule(t4_idle_K=900.0, t4_max_K=1600.0, curve='quadratic')
        assert abs(schedule(0.5) - 1075.0) < 1e-9

    def test_map_throttle_to_t4_ceiling(self):
        schedule = default_throttle_schedule(1600.0)
        t4 = map_throttle_to_t4(1.0, schedule, t4_max_K=1400.0)
        assert abs(t4 - 1400.0) < 1e-9

    def test_deterministic(self):
        schedule = default_throttle_schedule(1600.0)
        assert schedule(0.37) == schedule(0.37)


# ---------------------------------------------------------------------------
# Requested-thrust tracking
# ---------------------------------------------------------------------------

class TestThrustTracking:
    def test_feasible_thrust_achieved(self, design_sls, limits_sls):
        schedule = default_throttle_schedule(design_sls.t3_target_K)
        result = track_requested_thrust(
            0.0, 0.0, 19000.0, design_sls, limits_sls, schedule,
            thrust_tol_N=50.0,
        )
        assert result.feasible
        assert abs(result.achieved_thrust_N - 19000.0) < 50.0
        assert result.t4_setpoint_K is not None
        assert result.t4_setpoint_K <= limits_sls.engine.t4_max_K

    def test_infeasible_thrust_rejected(self, design_sls, limits_sls):
        schedule = default_throttle_schedule(design_sls.t3_target_K)
        result = track_requested_thrust(
            0.0, 0.0, 100000.0, design_sls, limits_sls, schedule,
            thrust_tol_N=50.0,
        )
        assert not result.feasible
        assert result.infeasible_reason is not None
        assert result.max_demonstrated_thrust_N is not None
        assert result.max_demonstrated_thrust_N < 100000.0

    def test_t4_limit_respected(self, design_sls, limits_sls):
        schedule = default_throttle_schedule(design_sls.t3_target_K)
        result = track_requested_thrust(
            0.0, 0.0, 19378.0, design_sls, limits_sls, schedule,
            thrust_tol_N=5.0,
        )
        assert result.t4_setpoint_K <= limits_sls.engine.t4_max_K + 1e-6

    def test_deterministic(self, design_sls, limits_sls):
        schedule = default_throttle_schedule(design_sls.t3_target_K)
        r1 = track_requested_thrust(5000.0, 0.4, 14000.0, design_sls, limits_sls, schedule)
        r2 = track_requested_thrust(5000.0, 0.4, 14000.0, design_sls, limits_sls, schedule)
        assert r1.achieved_thrust_N == r2.achieved_thrust_N
        assert r1.t4_setpoint_K == r2.t4_setpoint_K


# ---------------------------------------------------------------------------
# Operating-point selection
# ---------------------------------------------------------------------------

class TestSelection:
    def _candidate(self, t4, result):
        from propulsiontwin.operability.constraints import ConstraintReport
        report = ConstraintReport()
        report.all_ok = True
        report.violated = []
        report.active = []
        report.margin_available = {'surge': False, 'choke': False}
        return (t4, result, report)

    def test_selection_requested_thrust(self, offdesign_sls):
        sel = select_operating_point(
            [self._candidate(1600.0, offdesign_sls)],
            SelectionPolicy.REQUESTED_THRUST, requested_thrust_N=offdesign_sls.F_net_N,
        )
        assert sel is not None
        assert sel.selected
        assert abs(sel.achieved_thrust_N - offdesign_sls.F_net_N) < 1.0
        assert not sel.surge_choke_certified

    def test_selection_no_candidates(self):
        assert select_operating_point([], SelectionPolicy.MIN_TSFC) is None

    def test_selection_surge_not_certified(self, offdesign_sls):
        sel = select_operating_point(
            [self._candidate(1600.0, offdesign_sls)], SelectionPolicy.MIN_TSFC,
        )
        assert not sel.surge_choke_certified
        assert 'NOT surge/choke certified' in sel.selection_notes


# ---------------------------------------------------------------------------
# Operability envelope
# ---------------------------------------------------------------------------

class TestEnvelope:
    def test_envelope_generation(self, design_sls, limits_sls):
        schedule = default_throttle_schedule(design_sls.t3_target_K)
        env = generate_operability_envelope(
            design_sls, limits_sls,
            altitudes_m=[0.0, 5000.0],
            machs=[0.0, 0.4],
            throttles=[0.0, 0.5, 1.0],
            throttle_schedule=schedule,
        )
        assert env.n_points == 12
        assert env.n_feasible + env.n_infeasible == 12
        assert env.n_feasible > 0

    def test_envelope_records(self, design_sls, limits_sls):
        schedule = default_throttle_schedule(design_sls.t3_target_K)
        env = generate_operability_envelope(
            design_sls, limits_sls,
            altitudes_m=[0.0], machs=[0.0], throttles=[1.0],
            throttle_schedule=schedule,
        )
        p = env.points[0]
        assert p.feasible
        assert p.result.F_net_N > 0
        assert p.constraint_report is not None

    def test_max_thrust_at(self, design_sls, limits_sls):
        schedule = default_throttle_schedule(design_sls.t3_target_K)
        env = generate_operability_envelope(
            design_sls, limits_sls,
            altitudes_m=[0.0, 5000.0], machs=[0.0], throttles=[0.5, 1.0],
            throttle_schedule=schedule,
        )
        max_t = env.max_thrust_at(0.0, 0.0)
        assert max_t is not None
        assert max_t > 0

    def test_envelope_persistence(self, design_sls, limits_sls):
        schedule = default_throttle_schedule(design_sls.t3_target_K)
        env = generate_operability_envelope(
            design_sls, limits_sls,
            altitudes_m=[0.0], machs=[0.0], throttles=[1.0],
            throttle_schedule=schedule,
        )
        with tempfile.TemporaryDirectory() as d:
            jp = os.path.join(d, 'env.json')
            cp = os.path.join(d, 'env.csv')
            save_operability_results(env, jp, cp)
            assert os.path.exists(jp)
            assert os.path.exists(cp)
            data = json.load(open(jp))
            assert data['n_points'] == 1
            assert data['n_feasible'] == 1

    def test_summary_format(self, design_sls, limits_sls):
        schedule = default_throttle_schedule(design_sls.t3_target_K)
        env = generate_operability_envelope(
            design_sls, limits_sls,
            altitudes_m=[0.0], machs=[0.0], throttles=[1.0],
            throttle_schedule=schedule,
        )
        summary = format_operability_summary(env)
        assert 'Operability Envelope Summary' in summary
        assert 'NOT certified' in summary
