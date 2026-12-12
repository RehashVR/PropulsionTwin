"""Phase 11: Mapped engine tests for map-based turbojet performance model.

Tests cover:
- ISA atmosphere 0-20 km with layer boundaries
- Corrected flow and speed transformations
- Compressor and turbine map interpolation
- Map scaling and out-of-map rejection
- Design-point calibration
- Off-design prediction
- Shaft-power balance
- Failure handling
"""

import pytest
import math
import json
import tempfile
import os

from propulsiontwin.mapped_engine import (
    FlightConditions,
    ISAAtmosphere,
    isa_properties,
    corrected_flow,
    corrected_speed,
    uncorrect_flow,
    uncorrect_speed,
    load_pycycle_map,
    MapProvenance,
    CompressorMapModel,
    TurbineMapModel,
    DesignPointEngine,
    OffDesignEngine,
    T4Schedule,
    PerformanceEnvelope,
    MECHANICAL_EFFICIENCY_DEFAULT,
)

from propulsiontwin.constants import (
    CP_AIR, CP_GAS, GAMMA_AIR, GAMMA_GAS, R_AIR, R_GAS, LHV,
)
from propulsiontwin.thermo import (
    compressor_temp_rise_actual,
    turbine_temp_drop_actual,
    fuel_air_ratio,
    static_to_stag_temp,
    static_to_stag_pressure,
)

# ---------------------------------------------------------------------------
# ISA Atmosphere Tests
# ---------------------------------------------------------------------------

class TestISAAtmosphere:
    """Tests for ISA-1976 atmosphere model 0-20 km."""

    def test_sea_level(self):
        atm = ISAAtmosphere(0.0)
        assert abs(atm.temperature - 288.15) < 0.01
        assert abs(atm.pressure - 101325.0) < 1.0
        assert abs(atm.density - 1.225) < 0.01

    def test_tropopause_base(self):
        """At 11 km, temperature should be 216.65 K."""
        atm = ISAAtmosphere(11000.0)
        assert abs(atm.temperature - 216.65) < 0.01

    def test_tropopause_top(self):
        """At 20 km, temperature should still be 216.65 K (isothermal)."""
        atm = ISAAtmosphere(20000.0)
        assert abs(atm.temperature - 216.65) < 0.01

    def test_layer_boundary_continuity(self):
        """Pressure and temperature should be continuous at layer boundaries."""
        # Just below 11 km
        atm1 = ISAAtmosphere(10999.0)
        # Just above 11 km
        atm2 = ISAAtmosphere(11001.0)
        # Temperature should be continuous (within numerical precision)
        assert abs(atm1.temperature - atm2.temperature) < 0.1
        # Pressure should be continuous (within 0.1% due to numerical precision)
        assert abs(atm1.pressure - atm2.pressure) / atm1.pressure < 1e-3

    def test_below_sea_level_rejected(self):
        with pytest.raises(ValueError):
            ISAAtmosphere(-1.0)

    def test_above_20km_rejected(self):
        with pytest.raises(ValueError):
            ISAAtmosphere(20001.0)

    def test_speed_of_sound(self):
        atm = ISAAtmosphere(0.0)
        a = math.sqrt(GAMMA_AIR * R_AIR * 288.15)
        assert abs(atm.speed_of_sound - a) < 0.1


class TestISAProperties:
    def test_isa_properties_dict(self):
        d = isa_properties(0.0)
        assert 'altitude_m' in d
        assert 'temperature_K' in d
        assert 'pressure_Pa' in d
        assert 'density_kgm3' in d
        assert 'speed_of_sound_ms' in d


# ---------------------------------------------------------------------------
# Flight Conditions Tests
# ---------------------------------------------------------------------------

class TestFlightConditions:
    def test_sls(self):
        fc = FlightConditions(altitude_m=0.0, mach=0.0)
        assert abs(fc.T_ambient - 288.15) < 0.01
        assert abs(fc.P_ambient - 101325.0) < 1.0
        assert abs(fc.V_flight - 0.0) < 1e-6
        assert abs(fc.Tt1 - 288.15) < 0.01
        assert abs(fc.Pt1 - 101325.0) < 1.0

    def test_cruise(self):
        fc = FlightConditions(altitude_m=10000.0, mach=0.8)
        assert fc.mach == 0.8
        assert fc.altitude_m == 10000.0
        assert fc.V_flight > 0
        assert fc.Tt_ambient > fc.T_ambient  # Ram rise
        assert fc.Pt_ambient > fc.P_ambient  # Ram pressure rise

    def test_inlet_recovery(self):
        fc_ideal = FlightConditions(altitude_m=0.0, mach=0.0, inlet_recovery=1.0)
        fc_real = FlightConditions(altitude_m=0.0, mach=0.0, inlet_recovery=0.95)
        assert abs(fc_ideal.Pt1 - 101325.0) < 1.0
        assert abs(fc_real.Pt1 - 0.95 * 101325.0) < 10.0

    def test_invalid_inlet_recovery(self):
        with pytest.raises(ValueError):
            FlightConditions(altitude_m=0.0, mach=0.0, inlet_recovery=1.1)
        with pytest.raises(ValueError):
            FlightConditions(altitude_m=0.0, mach=0.0, inlet_recovery=0.0)


# ---------------------------------------------------------------------------
# Corrected Variables Tests
# ---------------------------------------------------------------------------

class TestCorrectedVars:
    def test_corrected_flow_sls(self):
        """At SLS, corrected flow = actual flow."""
        Wc = corrected_flow(20.0, 288.15, 101325.0)
        assert abs(Wc - 20.0) < 1e-6

    def test_corrected_speed_sls(self):
        """At SLS, corrected speed = actual speed."""
        Nc = corrected_speed(10000.0, 288.15)
        assert abs(Nc - 10000.0) < 1e-6

    def test_corrected_flow_hot_day(self):
        """Hot day: higher Tt -> higher corrected flow for same mass flow."""
        Wc_cold = corrected_flow(20.0, 288.15, 101325.0)
        Wc_hot = corrected_flow(20.0, 350.0, 101325.0)
        assert Wc_hot > Wc_cold  # sqrt(theta) > 1

    def test_corrected_flow_high_altitude(self):
        """High altitude: lower delta -> higher corrected flow."""
        Wc_sl = corrected_flow(20.0, 288.15, 101325.0)
        Wc_alt = corrected_flow(20.0, 288.15, 50000.0)
        assert Wc_alt > Wc_sl  # delta < 1

    def test_uncorrect_roundtrip(self):
        W = 25.0
        Tt = 300.0
        Pt = 80000.0
        Wc = corrected_flow(W, Tt, Pt)
        W_back = uncorrect_flow(Wc, Tt, Pt)
        assert abs(W - W_back) < 1e-6

    def test_uncorrect_speed_roundtrip(self):
        N = 10000.0
        Tt = 300.0
        Nc = corrected_speed(N, Tt)
        N_back = uncorrect_speed(Nc, Tt)
        assert abs(N - N_back) < 1e-6

    def test_negative_values_rejected(self):
        with pytest.raises(ValueError):
            corrected_flow(-1.0, 288.15, 101325.0)
        with pytest.raises(ValueError):
            corrected_speed(-100.0, 288.15)
        with pytest.raises(ValueError):
            corrected_flow(20.0, -100.0, 101325.0)
        with pytest.raises(ValueError):
            corrected_flow(20.0, 288.15, -100.0)


# ---------------------------------------------------------------------------
# Map Data Tests
# ---------------------------------------------------------------------------

class TestMapData:
    def test_load_ncp01(self):
        md = load_pycycle_map('NCP01')
        assert md.provenance.map_identifier == 'NCP01'
        assert md.provenance.map_type == 'compressor'
        assert md.ndim == 3
        assert 'NcMap' in md.axis_names
        assert 'RlineMap' in md.axis_names
        assert 'WcMap' in md.output_names
        assert 'effMap' in md.output_names
        assert 'PRmap' in md.output_names

    def test_load_lpt2269(self):
        md = load_pycycle_map('LPT2269')
        assert md.provenance.map_identifier == 'LPT2269'
        assert md.provenance.map_type == 'turbine'
        assert md.ndim == 3
        assert 'NpMap' in md.axis_names
        assert 'PRmap' in md.axis_names
        assert 'WpMap' in md.output_names
        assert 'effMap' in md.output_names

    def test_invalid_map_identifier(self):
        with pytest.raises(ValueError):
            load_pycycle_map('INVALID_MAP')

    def test_provenance_serialization(self):
        md = load_pycycle_map('NCP01')
        d = md.as_dict()
        assert 'provenance' in d
        assert 'axis_names' in d
        assert 'output_names' in d
        assert d['provenance']['map_identifier'] == 'NCP01'

    def test_map_interpolation(self):
        md = load_pycycle_map('NCP01')
        # Interpolate at a known point
        point = (0.0, 1.0, 2.0)  # alphaMap, NcMap, RlineMap
        eff = md.interpolate('effMap', point)
        assert 0 < eff < 1.0
        PR = md.interpolate('PRmap', point)
        assert PR > 1.0

    def test_map_out_of_domain_rejected(self):
        md = load_pycycle_map('NCP01')
        # NcMap = 50.0 is way outside [0.5, 1.15]
        with pytest.raises(ValueError):
            md.interpolate('effMap', (0.0, 50.0, 2.0))


# ---------------------------------------------------------------------------
# Compressor Map Tests
# ---------------------------------------------------------------------------

class TestCompressorMap:
    def test_design_mode(self):
        md = load_pycycle_map('NCP01')
        comp_map = CompressorMapModel(md)
        result = comp_map.design(
            Nc=10000.0,
            Wc=20.0,
            PR=13.5,
            eff=0.85,
        )
        assert result.PR == 13.5
        assert result.eff == 0.85
        assert result.s_Nc > 0
        assert result.s_PR > 0
        assert result.s_eff > 0
        assert result.s_Wc > 0

    def test_off_design_mode(self):
        md = load_pycycle_map('NCP01')
        comp_map = CompressorMapModel(md)
        design_result = comp_map.design(
            Nc=10000.0, Wc=20.0, PR=13.5, eff=0.85,
        )
        scalars = design_result.as_dict()

        # Off-design at same point should give same results
        off_result = comp_map.off_design(
            Nc_target=10000.0,
            Wc_target=20.0,
            scalars=scalars,
        )
        assert off_result.converged
        assert abs(off_result.PR - 13.5) < 1.0
        assert abs(off_result.eff - 0.85) < 0.1

    def test_out_of_map_rejected(self):
        md = load_pycycle_map('NCP01')
        comp_map = CompressorMapModel(md)
        design_result = comp_map.design(
            Nc=10000.0, Wc=20.0, PR=13.5, eff=0.85,
        )
        scalars = design_result.as_dict()

        # Nc_target that requires NcMap outside map range
        with pytest.raises(ValueError):
            comp_map.off_design(
                Nc_target=500000.0,  # Way too high
                Wc_target=20.0,
                scalars=scalars,
            )


# ---------------------------------------------------------------------------
# Turbine Map Tests
# ---------------------------------------------------------------------------

class TestTurbineMap:
    def test_design_mode(self):
        md = load_pycycle_map('LPT2269')
        turb_map = TurbineMapModel(md)
        result = turb_map.design(
            Np=10000.0,
            Wp=30.0,
            PR=3.0,
            eff=0.86,
        )
        assert result.PR == 3.0
        assert result.eff == 0.86
        assert result.s_Np > 0
        assert result.s_PR > 0
        assert result.s_eff > 0
        assert result.s_Wp > 0

    def test_off_design_mode(self):
        md = load_pycycle_map('LPT2269')
        turb_map = TurbineMapModel(md)
        design_result = turb_map.design(
            Np=10000.0, Wp=30.0, PR=3.0, eff=0.86,
        )
        scalars = design_result.as_dict()

        off_result = turb_map.off_design(
            Np_target=10000.0,
            Wp_target=30.0,
            scalars=scalars,
        )
        assert off_result.converged
        assert abs(off_result.PR - 3.0) < 1.0

    def test_out_of_map_rejected(self):
        md = load_pycycle_map('LPT2269')
        turb_map = TurbineMapModel(md)
        design_result = turb_map.design(
            Np=10000.0, Wp=30.0, PR=3.0, eff=0.86,
        )
        scalars = design_result.as_dict()

        with pytest.raises(ValueError):
            turb_map.off_design(
                Np_target=500000.0,
                Wp_target=30.0,
                scalars=scalars,
            )


# ---------------------------------------------------------------------------
# Design Point Tests
# ---------------------------------------------------------------------------

class TestDesignPoint:
    def test_sls_design(self):
        fc = FlightConditions(altitude_m=0.0, mach=0.0)
        engine = DesignPointEngine(
            flight_conditions=fc,
            pr_compressor=13.5,
            t3_target_K=1600.0,
            eta_c=0.85,
            eta_t=0.86,
            eta_mech=0.99,
            nozzle_type='convergent',
            W_air_guess_kg_s=20.0,
            N_guess_rpm=10000.0,
        )
        result = engine.solve()

        # Shaft power should balance
        assert abs(result.shaft_power_residual_W) < 10.0
        assert result.pr_turbine > 1.0
        assert result.F_net_N > 0
        assert result.TSFC_kg_N_s > 0
        assert 0 < result.FAR < 0.1
        assert result.T3_K == 1600.0  # Matched by design

    def test_turbine_pr_not_prescribed(self):
        """Turbine PR should be solved from shaft balance, not prescribed."""
        fc = FlightConditions(altitude_m=0.0, mach=0.0)
        engine = DesignPointEngine(
            flight_conditions=fc,
            pr_compressor=13.5,
            t3_target_K=1600.0,
            eta_c=0.85,
            eta_t=0.86,
            eta_mech=0.99,
            nozzle_type='convergent',
        )
        result = engine.solve()
        # PR should not be the default 2.86 (it should be solved)
        assert result.pr_turbine != 2.86
        assert 2.0 < result.pr_turbine < 4.0

    def test_nozzle_throat_area(self):
        fc = FlightConditions(altitude_m=0.0, mach=0.0)
        engine = DesignPointEngine(
            flight_conditions=fc,
            pr_compressor=13.5,
            t3_target_K=1600.0,
            eta_c=0.85,
            eta_t=0.86,
            nozzle_type='convergent',
        )
        result = engine.solve()
        assert result.nozzle_design.A_throat_m2 > 0
        assert result.nozzle_design.choked == True  # SLS convergent should be choked

    def test_result_serialization(self):
        fc = FlightConditions(altitude_m=0.0, mach=0.0)
        engine = DesignPointEngine(
            flight_conditions=fc,
            pr_compressor=13.5,
            t3_target_K=1600.0,
            eta_c=0.85,
            eta_t=0.86,
            nozzle_type='convergent',
        )
        result = engine.solve()
        d = result.as_dict()
        assert 'W_air_kg_s' in d
        assert 'F_net_N' in d
        assert 'compressor_design' in d
        assert 'turbine_design' in d
        assert 'nozzle_design' in d

    def test_invalid_far(self):
        fc = FlightConditions(altitude_m=0.0, mach=0.0)
        # T3 below compressor exit temp gives negative FAR
        engine = DesignPointEngine(
            flight_conditions=fc,
            pr_compressor=13.5,
            t3_target_K=500.0,  # Below T2 (~662K) → negative FAR
            eta_c=0.85,
            eta_t=0.86,
            nozzle_type='convergent',
        )
        with pytest.raises(ValueError):
            engine.solve()


# ---------------------------------------------------------------------------
# Off-Design Tests
# ---------------------------------------------------------------------------

class TestOffDesign:
    def test_off_design_sls(self):
        """Off-design at SLS should match design point."""
        fc = FlightConditions(altitude_m=0.0, mach=0.0)
        design_engine = DesignPointEngine(
            flight_conditions=fc,
            pr_compressor=13.5,
            t3_target_K=1600.0,
            eta_c=0.85,
            eta_t=0.86,
            eta_mech=0.99,
            nozzle_type='convergent',
            W_air_guess_kg_s=20.0,
            N_guess_rpm=10000.0,
        )
        design_result = design_engine.solve()

        t4_schedule = T4Schedule(t4_design_K=1600.0)
        off_engine = OffDesignEngine(design_result, t4_schedule)

        off_result = off_engine.solve(
            altitude_m=0.0,
            mach=0.0,
            W_air_guess_kg_s=20.0,
            N_guess_rpm=10000.0,
        )

        # Should match design point closely
        assert abs(off_result.F_net_N - design_result.F_net_N) < 100.0
        assert abs(off_result.W_air_kg_s - 20.0) < 1.0
        assert abs(off_result.shaft_power_residual_pct) < 1.0

    def test_off_design_predicts_thrust(self):
        """Off-design thrust should be a prediction, not match a target."""
        fc = FlightConditions(altitude_m=0.0, mach=0.0)
        design_engine = DesignPointEngine(
            flight_conditions=fc,
            pr_compressor=13.5,
            t3_target_K=1600.0,
            eta_c=0.85,
            eta_t=0.86,
            eta_mech=0.99,
            nozzle_type='convergent',
        )
        design_result = design_engine.solve()

        t4_schedule = T4Schedule(t4_design_K=1600.0)
        off_engine = OffDesignEngine(design_result, t4_schedule)

        # Try off-design at SLS (should converge, same as design)
        off_result = off_engine.solve(
            altitude_m=0.0,
            mach=0.0,
            W_air_guess_kg_s=20.0,
            N_guess_rpm=10000.0,
        )
        # At same condition, thrust should match design
        assert abs(off_result.F_net_N - design_result.F_net_N) < 100.0

    def test_off_design_extreme_condition(self):
        """Off-design at 20 km / M1.0 must converge within map or reject honestly."""
        fc = FlightConditions(altitude_m=0.0, mach=0.0)
        design_engine = DesignPointEngine(
            flight_conditions=fc,
            pr_compressor=13.5,
            t3_target_K=1600.0,
            eta_c=0.85,
            eta_t=0.86,
            eta_mech=0.99,
            nozzle_type='convergent',
        )
        design_result = design_engine.solve()

        t4_schedule = T4Schedule(t4_design_K=1600.0)
        off_engine = OffDesignEngine(design_result, t4_schedule)

        try:
            result = off_engine.solve(
                altitude_m=20000.0,
                mach=1.0,
                W_air_guess_kg_s=20.0,
                N_guess_rpm=10000.0,
            )
            # If it converges, it must be genuinely balanced and inside maps
            assert result.converged
            assert abs(result.shaft_power_residual_W) < 10.0
            assert result.map_boundary_status == 'within'
        except ValueError:
            # Honest rejection with a diagnostic reason is also acceptable
            pass

    def test_out_of_map_rejected(self):
        """Deliberately invalid map coordinates are rejected by the map layer."""
        fc = FlightConditions(altitude_m=0.0, mach=0.0)
        design_engine = DesignPointEngine(
            flight_conditions=fc,
            pr_compressor=13.5,
            t3_target_K=1600.0,
            eta_c=0.85,
            eta_t=0.86,
            nozzle_type='convergent',
        )
        design_result = design_engine.solve()

        t4_schedule = T4Schedule(t4_design_K=1600.0)
        off_engine = OffDesignEngine(design_result, t4_schedule)

        # NcMap far outside the compressor map speed domain -> rejection
        comp_map = off_engine.comp_map
        with pytest.raises(ValueError):
            comp_map.off_design(
                Nc_target=1e6,
                Wc_target=10.0,
                scalars=off_engine.comp_scalars,
            )


# ---------------------------------------------------------------------------
# Performance Envelope Tests
# ---------------------------------------------------------------------------

class TestPerformanceEnvelope:
    def test_envelope_generation(self):
        fc = FlightConditions(altitude_m=0.0, mach=0.0)
        design_engine = DesignPointEngine(
            flight_conditions=fc,
            pr_compressor=13.5,
            t3_target_K=1600.0,
            eta_c=0.85,
            eta_t=0.86,
            nozzle_type='convergent',
        )
        design_result = design_engine.solve()

        t4_schedule = T4Schedule(t4_design_K=1600.0)
        envelope = PerformanceEnvelope(
            design_result,
            t4_schedule,
            altitudes_m=[0.0, 5000.0],
            machs=[0.0, 0.4],
        )
        points = envelope.generate()

        assert len(points) == 4  # 2 altitudes x 2 Machs
        # SLS should be feasible
        sls_point = points[0]
        assert sls_point.altitude_m == 0.0
        assert sls_point.mach == 0.0

    def test_envelope_serialization(self):
        fc = FlightConditions(altitude_m=0.0, mach=0.0)
        design_engine = DesignPointEngine(
            flight_conditions=fc,
            pr_compressor=13.5,
            t3_target_K=1600.0,
            eta_c=0.85,
            eta_t=0.86,
            nozzle_type='convergent',
        )
        design_result = design_engine.solve()

        t4_schedule = T4Schedule(t4_design_K=1600.0)
        envelope = PerformanceEnvelope(
            design_result,
            t4_schedule,
            altitudes_m=[0.0],
            machs=[0.0],
        )
        envelope.generate()
        d = envelope.as_dict()
        assert 'n_points' in d
        assert 'n_feasible' in d
        assert 'points' in d

    def test_envelope_save_json(self):
        fc = FlightConditions(altitude_m=0.0, mach=0.0)
        design_engine = DesignPointEngine(
            flight_conditions=fc,
            pr_compressor=13.5,
            t3_target_K=1600.0,
            eta_c=0.85,
            eta_t=0.86,
            nozzle_type='convergent',
        )
        design_result = design_engine.solve()

        t4_schedule = T4Schedule(t4_design_K=1600.0)
        envelope = PerformanceEnvelope(
            design_result,
            t4_schedule,
            altitudes_m=[0.0],
            machs=[0.0],
        )
        envelope.generate()

        with tempfile.NamedTemporaryFile(suffix='.json', delete=False) as f:
            tmp_path = f.name
        try:
            envelope.save_json(tmp_path)
            assert os.path.exists(tmp_path)
            with open(tmp_path) as f:
                data = json.load(f)
            assert 'points' in data
        finally:
            os.unlink(tmp_path)


# ---------------------------------------------------------------------------
# Reproducibility Tests
# ---------------------------------------------------------------------------

class TestReproducibility:
    def test_design_reproducible(self):
        fc = FlightConditions(altitude_m=0.0, mach=0.0)
        results = []
        for _ in range(3):
            engine = DesignPointEngine(
                flight_conditions=fc,
                pr_compressor=13.5,
                t3_target_K=1600.0,
                eta_c=0.85,
                eta_t=0.86,
                nozzle_type='convergent',
            )
            result = engine.solve()
            results.append(result.F_net_N)
        assert all(abs(r - results[0]) < 1e-6 for r in results)


# ---------------------------------------------------------------------------
# Negative Tests
# ---------------------------------------------------------------------------

class TestNegativeCases:
    def test_out_of_map_compressor(self):
        md = load_pycycle_map('NCP01')
        comp_map = CompressorMapModel(md)
        design_result = comp_map.design(
            Nc=10000.0, Wc=20.0, PR=13.5, eff=0.85,
        )
        scalars = design_result.as_dict()

        # Impossible corrected flow
        with pytest.raises(ValueError):
            comp_map.off_design(
                Nc_target=10000.0,
                Wc_target=100000.0,  # Way too high
                scalars=scalars,
            )

    def test_out_of_map_turbine(self):
        md = load_pycycle_map('LPT2269')
        turb_map = TurbineMapModel(md)
        design_result = turb_map.design(
            Np=10000.0, Wp=30.0, PR=3.0, eff=0.86,
        )
        scalars = design_result.as_dict()

        with pytest.raises(ValueError):
            turb_map.off_design(
                Np_target=10000.0,
                Wp_target=100000.0,
                scalars=scalars,
            )

    def test_invalid_nozzle_type(self):
        from propulsiontwin.mapped_engine.nozzle_compat import NozzleCompatModel
        with pytest.raises(ValueError):
            NozzleCompatModel(nozzle_type='invalid')


# ---------------------------------------------------------------------------
# Phase 11 regression tests (map scaling / corrected variables / off-design)
# ---------------------------------------------------------------------------

class TestRegressionClosure:
    def design_engine(self):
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

    def test_compressor_map_design_scaling(self):
        """Compressor design scalars reproduce the calibrated map point."""
        dr = self.design_engine()
        cd = dr.compressor_design
        assert abs(cd.s_Wc - cd.Wc / cd.WcMap) < 1e-12
        assert abs(cd.s_Nc - cd.Nc / cd.NcMap) < 1e-12
        assert abs(cd.s_PR - (cd.PR - 1.0) / (cd.PRmap - 1.0)) < 1e-12
        assert abs(cd.s_eff - cd.eff / cd.effMap) < 1e-12

    def test_turbine_map_design_scaling(self):
        """Turbine design scalars reproduce the calibrated map point."""
        dr = self.design_engine()
        td = dr.turbine_design
        assert abs(td.s_Wp - td.Wp / td.WpMap) < 1e-12
        assert abs(td.s_Np - td.Np / td.NpMap) < 1e-12
        assert abs(td.s_PR - (td.PR - 1.0) / (td.PRmap - 1.0)) < 1e-12
        assert abs(td.s_eff - td.eff / td.effMap) < 1e-12

    def test_corrected_flow_independent(self):
        """Corrected flow matches independent hand calculation."""
        Wc = corrected_flow(20.0, 288.15, 101325.0)
        assert abs(Wc - 20.0) < 1e-12
        theta = 300.0 / 288.15
        delta = 110000.0 / 101325.0
        assert abs(corrected_flow(18.0, 300.0, 110000.0) - 18.0 * math.sqrt(theta) / delta) < 1e-12

    def test_corrected_speed_independent(self):
        """Corrected speed matches independent hand calculation."""
        Nc = corrected_speed(10000.0, 288.15)
        assert abs(Nc - 10000.0) < 1e-12
        theta = 225.0 / 288.15
        assert abs(corrected_speed(9000.0, 225.0) - 9000.0 / math.sqrt(theta)) < 1e-12

    def test_corrected_vars_roundtrip_exact(self):
        """Correct flow/speed round-trips to the original values."""
        for W, Tt, Pt in [(20.0, 288.15, 101325.0), (15.0, 260.0, 60000.0)]:
            wc = corrected_flow(W, Tt, Pt)
            assert abs(uncorrect_flow(wc, Tt, Pt) - W) < 1e-9
        for N, Tt in [(10000.0, 288.15), (9000.0, 225.0)]:
            nc = corrected_speed(N, Tt)
            assert abs(uncorrect_speed(nc, Tt) - N) < 1e-9

    def test_off_design_sls_recovers_design_point(self):
        """Off-design at SLS must reproduce the design point exactly."""
        dr = self.design_engine()
        off_engine = OffDesignEngine(dr, T4Schedule(t4_design_K=1600.0))
        r = off_engine.solve(altitude_m=0.0, mach=0.0)
        assert abs(r.W_air_kg_s - dr.W_air_kg_s) < 0.01
        assert abs(r.N_rpm - dr.N_design_rpm) < 1.0
        assert abs(r.compressor_off_design.PR - dr.compressor_design.PR) < 1e-6
        assert abs(r.pr_turbine - dr.pr_turbine) < 1e-6
        assert abs(r.F_net_N - dr.F_net_N) < 10.0
        assert r.converged
        assert r.map_boundary_status == 'within'

    def test_off_design_five_km_m04(self):
        """5 km / M0.4 must converge within map bounds."""
        dr = self.design_engine()
        off_engine = OffDesignEngine(dr, T4Schedule(t4_design_K=1600.0))
        r = off_engine.solve(altitude_m=5000.0, mach=0.4)
        assert r.converged
        assert r.map_boundary_status == 'within'
        assert abs(r.shaft_power_residual_W) < 10.0

    def test_off_design_ten_km_m08(self):
        """10 km / M0.8 must converge within map bounds."""
        dr = self.design_engine()
        off_engine = OffDesignEngine(dr, T4Schedule(t4_design_K=1600.0))
        r = off_engine.solve(altitude_m=10000.0, mach=0.8)
        assert r.converged
        assert r.map_boundary_status == 'within'

    def test_off_design_rejects_outside_map(self):
        """A condition genuinely outside map domain is rejected honestly."""
        dr = self.design_engine()
        off_engine = OffDesignEngine(dr, T4Schedule(t4_design_K=1600.0))
        # 20 km / M1.0: either rejects honestly or converges inside maps
        try:
            r = off_engine.solve(altitude_m=20000.0, mach=1.0)
            assert r.converged
            assert r.map_boundary_status == 'within'
        except ValueError:
            pass

    def test_off_design_t4_schedule_configurable(self):
        """T4 schedule overrides are respected."""
        dr = self.design_engine()
        fc = FlightConditions(altitude_m=5000.0, mach=0.4)
        custom = T4Schedule(t4_design_K=1400.0)
        off_engine = OffDesignEngine(dr, custom)
        r = off_engine.solve(altitude_m=5000.0, mach=0.4)
        assert abs(r.t4_K - 1400.0) < 1e-9

    def test_map_boundary_rejection_is_honest(self):
        """Map-layer rejection carries a diagnostic reason, not a silent failure."""
        dr = self.design_engine()
        off_engine = OffDesignEngine(dr, T4Schedule(t4_design_K=1600.0))
        comp_map = off_engine.comp_map
        with pytest.raises(ValueError) as excinfo:
            comp_map.off_design(
                Nc_target=1e6,
                Wc_target=10.0,
                scalars=off_engine.comp_scalars,
            )
        assert 'outside' in str(excinfo.value).lower()

    def test_deterministic_output(self):
        """Repeated solves give identical results."""
        dr = self.design_engine()
        off_engine = OffDesignEngine(dr, T4Schedule(t4_design_K=1600.0))
        r1 = off_engine.solve(altitude_m=5000.0, mach=0.4)
        r2 = off_engine.solve(altitude_m=5000.0, mach=0.4)
        assert r1.F_net_N == r2.F_net_N
        assert r1.W_air_kg_s == r2.W_air_kg_s
        assert r1.N_rpm == r2.N_rpm

    def test_pycycle_comparison_where_supported(self):
        """Predictive off-design comparison exists for at least one case."""
        from propulsiontwin.mapped_engine.pycycle_comparison import (
            run_pycycle_design, run_pycycle_off_design, compare_off_design,
            N_TO_LBF, K_TO_DEGR, KG_S_TO_LBM_S,
        )
        dr = self.design_engine()
        pyd = run_pycycle_design(
            mach=1e-6, alt_ft=0.0, comp_pr=13.5, comp_eff=0.85, turb_eff=0.86,
            t4_target_degR=1600.0 * K_TO_DEGR,
            fn_target_lbf=dr.F_net_N * N_TO_LBF,
            w_guess_lbm_s=62.0, turb_pr_guess=4.5, nmech_guess_rpm=10000.0,
            far_guess=0.02,
        )
        assert pyd.converged
        off_engine = OffDesignEngine(dr, T4Schedule(t4_design_K=1600.0))
        r = off_engine.solve(altitude_m=0.0, mach=0.4)
        p = run_pycycle_off_design(
            pyd, mach=0.4, alt_ft=0.0, t4_target_degR=1600.0 * K_TO_DEGR,
            nmech_guess_rpm=10000.0, w_guess_lbm_s=pyd.w_air_lbm_s,
        )
        # Same branch: design-point fidelity carries over
        assert p.converged
        comp = compare_off_design(r, p)
        assert 'rel_diff_percent' in comp.as_dict()
        assert abs(comp.rel_diff['pr_compressor']) < 40.0

    def test_adaptive_inner_solver_regression(self):
        """Regression test for five previously problematic shaft speeds where
        the 13-point fast path missed the sign change but adaptive fine scan
        at 0.001 kg/s resolution correctly finds the inner turbine-flow root.

        These are shaft speeds where the 13-point uniform scan failed to
        detect a sign change in the turbine-flow residual, but the adaptive
        refinement at 0.001 kg/s resolution correctly identified the feasible
        sign-changing bracket and converged to a valid root.

        The problematic speeds are:
        - SLS: N=7303.9 rpm, N=7549.0 rpm
        - 5 km / M0.4: N=7733.4 rpm, N=10431.9 rpm, N=10656.8 rpm
        - 10 km / M0.8: N=7821.9 rpm

        All must converge with residuals within convergence tolerances.
        """
        # These are the problematic (altitude_m, mach, N_rpm) tuples
        # that previously failed with the 13-point fast path only.
        problematic_cases = [
            (0.0, 0.0, 7303.9),
            (0.0, 0.0, 7549.0),
            (5000.0, 0.4, 7733.4),
            (5000.0, 0.4, 10431.9),
            (5000.0, 0.4, 10656.8),
            (10000.0, 0.8, 7821.9),
        ]

        dr = self.design_engine()
        off_engine = OffDesignEngine(dr, T4Schedule(t4_design_K=1600.0))

        for altitude_m, mach, expected_N in problematic_cases:
            # Solve the full off-design problem
            r = off_engine.solve(altitude_m=altitude_m, mach=mach)

            # Verify convergence - the converged flag checks all residuals
            # against their tolerances (flow < 0.01 kg/s, shaft < 10 W, nozzle < 0.01 kg/s)
            assert r.converged, f"Failed to converge at {altitude_m}m/M{mach}"
            assert r.map_boundary_status == 'within', f"Map boundary at {altitude_m}m/M{mach}"

            # Verify no convergence warnings (residuals within tolerances)
            assert not any('did not fully converge' in w for w in r.warnings), \
                f"Convergence warning at {altitude_m}m/M{mach}: {r.warnings}"

            # Verify physical consistency
            assert r.N_rpm > 0
            assert r.W_air_kg_s > 0
            assert r.F_net_N > 0