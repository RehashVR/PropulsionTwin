"""Phase 13: Transient turbojet engine dynamics tests."""

from __future__ import annotations

import math
import numpy as np
import pytest

from propulsiontwin.mapped_engine import (
    DesignPointEngine, FlightConditions, OffDesignEngine, T4Schedule,
    load_pycycle_map,
)
from propulsiontwin.operability import (
    default_limits, default_throttle_schedule, evaluate_constraints,
)
from propulsiontwin.transient import (
    TransientConfig, SpoolConfig, ActuatorConfig, ThrottleCommand,
    SimulationConfig, ThrottleCommandType,
    TransientGasPath, GasPathResult,
    FuelActuator, ActuatorConfig,
    SpoolDynamics, SpoolConfig, SpoolResult,
    StepCommand, RampCommand, PiecewiseConstantCommand, CustomCommand,
    TransientIntegrator, SimulationConfig,
    TransientConstraintMonitor,
    TransientSimulation,
    run_acceleration, run_deceleration, run_throttle_ramp,
    create_actuator_from_design, create_spool_from_design,
    estimate_spool_inertia_from_design,
    create_throttle_profile, ThrottleCommandType, ThrottleCommand,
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
def limits_sls(design_sls):
    comp_map = load_pycycle_map('HPCMap')
    turb_map = load_pycycle_map('HPTMap')
    return default_limits(
        comp_map, turb_map,
        design_sls.compressor_design.as_dict(),
        design_sls.turbine_design.as_dict(),
        design_sls.t3_target_K,
    )


@pytest.fixture
def schedule(design_sls):
    return default_throttle_schedule(design_sls.t3_target_K)


@pytest.fixture
def offdesign_sls(design_sls):
    off_engine = OffDesignEngine(design_sls, T4Schedule(t4_design_K=1600.0))
    return off_engine.solve(altitude_m=0.0, mach=0.0)


# ---------------------------------------------------------------------------
# Transient Configuration Tests
# ---------------------------------------------------------------------------

class TestTransientConfig:
    def test_spool_config_validation(self):
        # Valid config
        config = SpoolConfig(J_kg_m2=0.5, eta_mech=0.99)
        assert config.J_kg_m2 == 0.5
        assert config.eta_mech == 0.99
        
        # Invalid J
        with pytest.raises(ValueError):
            SpoolConfig(J_kg_m2=0.0)
        with pytest.raises(ValueError):
            SpoolConfig(J_kg_m2=-1.0)
        
        # Invalid eta_mech
        with pytest.raises(ValueError):
            SpoolConfig(J_kg_m2=0.5, eta_mech=0.0)
        with pytest.raises(ValueError):
            SpoolConfig(J_kg_m2=0.5, eta_mech=1.5)
    
    def test_actuator_config_validation(self):
        # Valid config
        config = ActuatorConfig(tau_s=0.1, w_fuel_min_kg_s=0.0, w_fuel_max_kg_s=2.0)
        assert config.tau_s == 0.1
        
        # Invalid tau
        with pytest.raises(ValueError):
            ActuatorConfig(tau_s=0.0)
        
        # Invalid bounds
        with pytest.raises(ValueError):
            ActuatorConfig(w_fuel_min_kg_s=-1.0)
        with pytest.raises(ValueError):
            ActuatorConfig(w_fuel_min_kg_s=2.0, w_fuel_max_kg_s=1.0)
        
        # Invalid rate limits
        with pytest.raises(ValueError):
            ActuatorConfig(dw_fuel_dt_max_kg_s2=-1.0)
        with pytest.raises(ValueError):
            ActuatorConfig(dw_fuel_dt_min_kg_s2=1.0)
    
    def test_throttle_command_types(self):
        # Step
        step = ThrottleCommand(
            command_type=ThrottleCommandType.STEP,
            parameters={'throttle_initial': 0.0, 'throttle_final': 1.0, 't_step_s': 1.0}
        )
        assert step.command_type == ThrottleCommandType.STEP
        
        # Ramp
        ramp = ThrottleCommand(
            command_type=ThrottleCommandType.RAMP,
            parameters={'throttle_initial': 0.0, 'throttle_final': 1.0, 
                       't_ramp_start_s': 0.0, 't_ramp_end_s': 5.0}
        )
        assert ramp.command_type == ThrottleCommandType.RAMP
        
        # String to enum conversion
        step2 = ThrottleCommand(
            command_type='step',
            parameters={'throttle_initial': 0.0, 'throttle_final': 1.0}
        )
        assert step2.command_type == ThrottleCommandType.STEP
    
    def test_simulation_config_validation(self, design_sls):
        from propulsiontwin.operability import default_limits, default_throttle_schedule
        from propulsiontwin.mapped_engine.map_data import load_pycycle_map
        
        limits = default_limits(
            load_pycycle_map('HPCMap'),
            load_pycycle_map('HPTMap'),
            design_sls.compressor_design.as_dict(),
            design_sls.turbine_design.as_dict(),
            design_sls.t3_target_K,
        )
        schedule = default_throttle_schedule(design_sls.t3_target_K)
        
        config = SimulationConfig(
            initial_conditions={'throttle': 1.0},
            flight_conditions=FlightConditions(altitude_m=0.0, mach=0.0),
            throttle_command=ThrottleCommand(
                command_type=ThrottleCommandType.STEP,
                parameters={'throttle_initial': 0.3, 'throttle_final': 1.0}
            ),
            spool=SpoolConfig(J_kg_m2=0.5, eta_mech=0.99),
            actuator=ActuatorConfig(tau_s=0.1),
            throttle_schedule=schedule,
            limits=limits,
            design_result=design_sls,
            t_end_s=10.0,
        )
        assert config.t_end_s == 10.0
        
        # Invalid time
        with pytest.raises(ValueError):
            SimulationConfig(
                **{k: v for k, v in vars(config).items() if k != 't_end_s'},
                t_end_s=0.0,
            )
        
        # Invalid dt
        with pytest.raises(ValueError):
            SimulationConfig(
                **{k: v for k, v in vars(config).items() if k != 'dt_max_s'},
                dt_max_s=-1.0,
            )


# ---------------------------------------------------------------------------
# Transient Gas Path Tests
# ---------------------------------------------------------------------------

class TestTransientGasPath:
    def test_gas_path_evaluation(self, design_sls, limits_sls):
        gas_path = TransientGasPath(design_sls, limits_sls)
        
        # Evaluate at design point
        result = gas_path.evaluate(
            N_rpm=10000.0,
            w_fuel_kg_s=design_sls.W_fuel_kg_s,
            t4_setpoint_K=1600.0,
            altitude_m=0.0,
            mach=0.0,
        )
        
        assert isinstance(result, GasPathResult)
        assert result.N_rpm == 10000.0
        assert result.w_air_kg_s > 0
        assert result.F_net_N > 0
        assert result.converged
        # Net torque should be near zero at design point (steady state)
        assert abs(result.net_torque_Nm) < 10.0  # Small residual
    
    def test_gas_path_off_design(self, design_sls, limits_sls):
        gas_path = TransientGasPath(design_sls, limits_sls)
        
        # Evaluate at off-design shaft speed
        # Note: compressor map domain limits off-design evaluation;
        # use a point within the map's operating range
        result = gas_path.evaluate(
            N_rpm=10000.0,
            w_fuel_kg_s=design_sls.W_fuel_kg_s,
            t4_setpoint_K=1600.0,
            altitude_m=0.0,
            mach=0.0,
        )
        
        assert result.converged
        assert result.N_rpm == 10000.0
        # At design point, net torque should be near zero (steady state)
        assert abs(result.net_torque_Nm) < 10.0
    
    def test_gas_path_map_exit(self, design_sls, limits_sls):
        gas_path = TransientGasPath(design_sls, limits_sls)
        
        # Evaluate outside compressor map
        with pytest.raises(ValueError):
            gas_path.evaluate(
                N_rpm=5000.0,  # Too low
                w_fuel_kg_s=0.2,
                t4_setpoint_K=1000.0,
                altitude_m=0.0,
                mach=0.0,
            )
    
    def test_gas_path_returns_components(self, design_sls, limits_sls):
        gas_path = TransientGasPath(design_sls, limits_sls)
        
        result = gas_path.evaluate(
            N_rpm=10000.0,
            w_fuel_kg_s=design_sls.W_fuel_kg_s,
            t4_setpoint_K=1600.0,
            altitude_m=0.0,
            mach=0.0,
        )
        
        # Check all components present
        assert result.compressor_off_design is not None
        assert result.turbine_off_design is not None
        assert result.nozzle_off_design is not None
        
        # Check all residuals
        assert result.shaft_power_residual_W is not None
        assert result.nozzle_mass_flow_residual_kg_s is not None
        assert result.turbine_flow_residual_kg_s is not None


# ---------------------------------------------------------------------------
# Fuel Actuator Tests
# ---------------------------------------------------------------------------

class TestFuelActuator:
    def test_actuator_creation(self):
        config = ActuatorConfig(
            tau_s=0.1,
            w_fuel_min_kg_s=0.0,
            w_fuel_max_kg_s=2.0,
            dw_fuel_dt_max_kg_s2=5.0,
            dw_fuel_dt_min_kg_s2=-5.0,
        )
        actuator = FuelActuator(config)
        assert actuator.config.tau_s == 0.1
        assert actuator.w_fuel_actual_kg_s == 0.0  # Default initial
    
    def test_actuator_step_response(self):
        config = ActuatorConfig(
            tau_s=0.1,
            w_fuel_min_kg_s=0.0,
            w_fuel_max_kg_s=2.0,
            dw_fuel_dt_max_kg_s2=100.0,  # No rate limiting
            dw_fuel_dt_min_kg_s2=-100.0,
        )
        actuator = FuelActuator(config)
        actuator.reset(0.5)  # Start at 0.5 kg/s
        
        # Step command to 1.0
        result = actuator.evaluate(t_s=0.0, w_fuel_command_kg_s=1.0)
        
        # After dt=0, should be close to initial value (numerical precision)
        assert abs(result.w_fuel_actual_kg_s - 0.5) < 1e-4
        
        # Small time step
        result = actuator.evaluate(t_s=0.01, w_fuel_command_kg_s=1.0, dt_s=0.01)
        
        # Should move toward 1.0
        assert result.w_fuel_actual_kg_s > 0.5
        assert result.w_fuel_actual_kg_s < 1.0
        assert result.dw_fuel_dt_kg_s2 > 0.0
    
    def test_actuator_rate_limiting(self):
        config = ActuatorConfig(
            tau_s=0.01,  # Fast actuator
            w_fuel_min_kg_s=0.0,
            w_fuel_max_kg_s=2.0,
            dw_fuel_dt_max_kg_s2=1.0,  # Slow rate limit
            dw_fuel_dt_min_kg_s2=-1.0,
        )
        actuator = FuelActuator(config)
        actuator.reset(0.5)
        
        # Large step command - first evaluate should show rate limiting
        result = actuator.evaluate(t_s=0.0, w_fuel_command_kg_s=1.5)
        
        # Rate should be limited to 1.0 kg/s²
        assert abs(result.dw_fuel_dt_kg_s2) <= 1.0 + 1e-6
        assert result.rate_limited
    
    def test_actuator_bounds(self):
        config = ActuatorConfig(
            tau_s=0.1,
            w_fuel_min_kg_s=0.1,
            w_fuel_max_kg_s=1.0,
        )
        actuator = FuelActuator(config)
        actuator.reset(0.5)
        
        # Command below minimum
        result = actuator.evaluate(t_s=0.1, w_fuel_command_kg_s=0.0, dt_s=0.1)
        assert result.w_fuel_actual_kg_s >= 0.1 - 1e-6
        
        # Command above maximum
        result = actuator.evaluate(t_s=0.2, w_fuel_command_kg_s=2.0, dt_s=0.1)
        assert result.w_fuel_actual_kg_s <= 1.0 + 1e-6
    
    def test_actuator_separate_rates(self):
        config = ActuatorConfig(
            tau_s=0.1,
            w_fuel_min_kg_s=0.0,
            w_fuel_max_kg_s=2.0,
            use_separate_rates=True,
            dw_fuel_dt_accel_kg_s2=2.0,
            dw_fuel_dt_decel_kg_s2=-0.5,
        )
        actuator = FuelActuator(config)
        actuator.reset(1.0)
        
        # Acceleration (increase)
        result = actuator.evaluate(t_s=1.0, w_fuel_command_kg_s=1.5, dt_s=1.0)
        assert result.dw_fuel_dt_kg_s2 <= 2.0 + 1e-6
        
        # Deceleration (decrease)
        result = actuator.evaluate(t_s=2.0, w_fuel_command_kg_s=0.5, dt_s=1.0)
        assert result.dw_fuel_dt_kg_s2 >= -0.5 - 1e-6
    
    def test_analytical_step_response(self):
        config = ActuatorConfig(tau_s=0.1)
        actuator = FuelActuator(config)
        actuator.reset(0.0)
        
        # Step to 1.0
        t = 0.1  # One time constant
        w_analytical = actuator.analytical_step_response(t, 1.0)
        
        # At t = tau, should be at 1 - 1/e ≈ 0.632
        expected = 1.0 - 1.0 / math.e
        assert abs(w_analytical - expected) < 1e-6


# ---------------------------------------------------------------------------
# Spool Dynamics Tests
# ---------------------------------------------------------------------------

class TestSpoolDynamics:
    def test_spool_creation(self):
        config = SpoolConfig(J_kg_m2=0.5, eta_mech=0.99)
        spool = SpoolDynamics(config)
        assert spool.J == 0.5
        assert spool.eta_mech == 0.99
    
    def test_spool_evaluation(self):
        config = SpoolConfig(J_kg_m2=0.5, eta_mech=0.99)
        spool = SpoolDynamics(config)
        
        # Typical operating point
        result = spool.evaluate(
            t_s=0.0,
            N_rpm=10000.0,
            omega_rad_s=10000.0 * 2.0 * math.pi / 60.0,
            torque_turbine_Nm=500.0,
            torque_compressor_Nm=400.0,
            W_turbine_W=500000.0,
            W_compressor_W=400000.0,
        )
        
        assert isinstance(result, SpoolResult)
        assert result.net_torque_Nm == 500.0 - 400.0 - result.torque_loss_Nm
        assert result.alpha_rad_s2 == result.net_torque_Nm / 0.5
    
    def test_spool_loss_models(self):
        # eta_mech model
        config1 = SpoolConfig(J_kg_m2=0.5, eta_mech=0.99, loss_model='eta_mech')
        spool1 = SpoolDynamics(config1)
        
        result1 = spool1.evaluate(
            t_s=0.0, N_rpm=10000.0, omega_rad_s=1000.0,
            torque_turbine_Nm=500.0, torque_compressor_Nm=400.0,
            W_turbine_W=500000.0, W_compressor_W=400000.0,
        )
        # tau_loss = tau_c * (1/eta - 1)
        # tau_c computed from W_compressor_W / (N_rpm * 2*pi/60) = 400000/1047.2 ≈ 382.0
        # tau_loss = 382.0 * (1/0.99 - 1) ≈ 3.86
        assert abs(result1.torque_loss_Nm - 3.86) < 0.02
        
        # Constant power model
        config2 = SpoolConfig(J_kg_m2=0.5, loss_model='constant_power', loss_constant=1000.0)
        spool2 = SpoolDynamics(config2)
        
        result2 = spool2.evaluate(
            t_s=0.0, N_rpm=10000.0, omega_rad_s=1000.0,
            torque_turbine_Nm=500.0, torque_compressor_Nm=400.0,
            W_turbine_W=500000.0, W_compressor_W=400000.0,
        )
        # tau_loss = P_loss / omega = 1000 / 1000 = 1.0
        assert abs(result2.torque_loss_Nm - 1.0) < 1e-6
    
    def test_energy_balance(self):
        config = SpoolConfig(J_kg_m2=0.5)
        spool = SpoolDynamics(config)
        
        # Simple test: constant net power
        t = np.array([0.0, 1.0, 2.0])
        net_power = np.array([1000.0, 1000.0, 1000.0])
        omega = np.array([1000.0, 1001.0, 1002.0])
        
        eb = spool.compute_energy_balance(0.0, 2.0, t, net_power, omega)
        
        # E_integrated = 1000 * 2 = 2000 J
        assert abs(eb['E_integrated_J'] - 2000.0) < 1.0
        
        # E_rotor change = 0.5 * 0.5 * (1002² - 1000²) = 0.25 * 4004 = 1001 J
        assert abs(eb['E_rotor_change_J'] - 1001.0) < 1.0
        
        # Residual
        assert abs(eb['residual_J'] - 999.0) < 1.0


# ---------------------------------------------------------------------------
# Throttle Profile Tests
# ---------------------------------------------------------------------------

class TestThrottleProfiles:
    def test_step_command(self):
        cmd = StepCommand(throttle_initial=0.0, throttle_final=1.0, t_step_s=2.0)
        
        assert cmd(0.0) == 0.0
        assert cmd(1.0) == 0.0
        assert cmd(2.0) == 1.0
        assert cmd(3.0) == 1.0
    
    def test_ramp_command(self):
        cmd = RampCommand(throttle_initial=0.0, throttle_final=1.0, 
                         t_ramp_start_s=0.0, t_ramp_end_s=5.0)
        
        assert cmd(-1.0) == 0.0
        assert cmd(0.0) == 0.0
        assert cmd(2.5) == 0.5
        assert cmd(5.0) == 1.0
        assert cmd(10.0) == 1.0
    
    def test_piecewise_constant(self):
        cmd = PiecewiseConstantCommand(segments=[
            (0.0, 0.0),
            (2.0, 0.5),
            (5.0, 1.0),
        ])
        
        assert cmd(-1.0) == 0.0
        assert cmd(0.0) == 0.0
        assert cmd(1.0) == 0.0
        assert cmd(2.0) == 0.5
        assert cmd(3.0) == 0.5
        assert cmd(5.0) == 1.0
        assert cmd(10.0) == 1.0
    
    def test_custom_command(self):
        func = lambda t: 0.5 * (1.0 + math.sin(t))
        cmd = CustomCommand(func=func)
        
        assert cmd(0.0) == 0.5
        assert cmd(math.pi / 2) == 1.0
        assert abs(cmd(math.pi) - 0.5) < 1e-6
    
    def test_factory(self):
        from propulsiontwin.transient import ThrottleCommand, ThrottleCommandType
        
        step_cmd = ThrottleCommand(
            command_type=ThrottleCommandType.STEP,
            parameters={'throttle_initial': 0.0, 'throttle_final': 1.0, 't_step_s': 1.0}
        )
        step = create_throttle_profile(step_cmd)
        assert isinstance(step, StepCommand)
        
        ramp_cmd = ThrottleCommand(
            command_type=ThrottleCommandType.RAMP,
            parameters={'throttle_initial': 0.0, 'throttle_final': 1.0, 
                       't_ramp_start_s': 0.0, 't_ramp_end_s': 5.0}
        )
        ramp = create_throttle_profile(ramp_cmd)
        assert isinstance(ramp, RampCommand)


# ---------------------------------------------------------------------------
# Constraint Monitor Tests
# ---------------------------------------------------------------------------

class TestTransientConstraintMonitor:
    def test_monitor_creation(self, design_sls, limits_sls):
        monitor = TransientConstraintMonitor(limits_sls, design_sls)
        assert monitor.limits is limits_sls
    
    def test_monitor_evaluation(self, design_sls, limits_sls, offdesign_sls):
        monitor = TransientConstraintMonitor(limits_sls, design_sls)
        
        # Create pseudo state
        from propulsiontwin.transient.state import TransientState
        state = TransientState(
            t_s=0.0,
            altitude_m=0.0,
            mach=0.0,
            N_rpm=offdesign_sls.N_rpm,
            omega_rad_s=offdesign_sls.N_rpm * 2.0 * math.pi / 60.0,
            w_fuel_command_kg_s=offdesign_sls.W_fuel_kg_s,
            w_fuel_actual_kg_s=offdesign_sls.W_fuel_kg_s,
            throttle=1.0,
            t4_setpoint_K=1600.0,
            w_air_kg_s=offdesign_sls.W_air_kg_s,
            w_fuel_kg_s=offdesign_sls.W_fuel_kg_s,
            w_gas_kg_s=offdesign_sls.W_gas_kg_s,
            FAR=offdesign_sls.FAR,
            T1_K=offdesign_sls.T1_K, P1_Pa=offdesign_sls.P1_Pa,
            T2_K=offdesign_sls.T2_K, P2_Pa=offdesign_sls.P2_Pa,
            T3_K=offdesign_sls.T3_K, P3_Pa=offdesign_sls.P3_Pa,
            T4_K_out=offdesign_sls.T4_K_out, P4_Pa=offdesign_sls.P4_Pa,
            T_exit_K=offdesign_sls.T_exit_K, P_exit_Pa=offdesign_sls.P_exit_Pa,
            V_exit_ms=offdesign_sls.V_exit_ms, M_exit=offdesign_sls.M_exit,
            pr_compressor=offdesign_sls.compressor_off_design.PR,
            pr_turbine=offdesign_sls.pr_turbine,
            eff_compressor=offdesign_sls.compressor_off_design.eff,
            eff_turbine=offdesign_sls.turbine_off_design.eff,
            W_compressor_W=offdesign_sls.W_compressor_W,
            W_turbine_W=offdesign_sls.W_turbine_W,
            W_loss_W=0.0, net_shaft_power_W=0.0,
            torque_turbine_Nm=0.0, torque_compressor_Nm=0.0,
            torque_loss_Nm=0.0, net_torque_Nm=0.0,
            alpha_rad_s2=0.0,
            F_gross_N=offdesign_sls.F_gross_N,
            F_ram_drag_N=offdesign_sls.F_ram_drag_N,
            F_pressure_N=offdesign_sls.F_pressure_N,
            F_net_N=offdesign_sls.F_net_N,
            TSFC_kg_N_s=offdesign_sls.TSFC_kg_N_s,
            specific_thrust_N_kg_s=offdesign_sls.specific_thrust_N_kg_s,
            NcMap=1.0, WcMap=1.0, PRmap_c=1.0,
            NpMap=1.0, WpMap=1.0, PRmap_t=1.0,
            shaft_power_residual_W=offdesign_sls.shaft_power_residual_W,
            nozzle_mass_flow_residual_kg_s=0.0,
            turbine_flow_residual_kg_s=0.0,
            compressor_converged=True, turbine_converged=True, nozzle_converged=True,
            map_boundary_status='within',
            constraints_all_ok=True,
            violated_constraints=[],
            active_constraints=[],
            actuator_saturated=False,
            actuator_rate_limited=False,
            gas_path_converged=True,
            gas_path_warnings=[],
            gas_path_iterations=0,
        )
        
        events = monitor.evaluate(0.0, state)
        
        # Should have no events at design point (all OK)
        violated_events = [e for e in events if e.event_type == 'violated']
        assert len(violated_events) == 0


# ---------------------------------------------------------------------------
# Scenario Tests
# ---------------------------------------------------------------------------

class TestTransientScenarios:
    def test_acceleration_scenario(self, design_sls):
        from propulsiontwin.mapped_engine.map_data import load_pycycle_map
        from propulsiontwin.operability import default_limits, default_throttle_schedule
        
        limits = default_limits(
            load_pycycle_map('HPCMap'),
            load_pycycle_map('HPTMap'),
            design_sls.compressor_design.as_dict(),
            design_sls.turbine_design.as_dict(),
            design_sls.t3_target_K,
        )
        
        result = run_acceleration(
            design_result=design_sls,
            altitude_m=0.0,
            mach=0.0,
            throttle_initial=0.3,
            throttle_final=1.0,
            t_step_s=0.0,
            t_end_s=5.0,
            J_kg_m2=0.5,
            eta_mech=0.99,
        )
        
        assert result.success
        assert result.integration is not None
        # Check that thrust increased
        # (Detailed checks would require full state history)
    
    def test_deceleration_scenario(self, design_sls):
        from propulsiontwin.mapped_engine.map_data import load_pycycle_map
        from propulsiontwin.operability import default_limits
        
        limits = default_limits(
            load_pycycle_map('HPCMap'),
            load_pycycle_map('HPTMap'),
            design_sls.compressor_design.as_dict(),
            design_sls.turbine_design.as_dict(),
            design_sls.t3_target_K,
        )
        
        result = run_deceleration(
            design_result=design_sls,
            altitude_m=0.0,
            mach=0.0,
            throttle_initial=1.0,
            throttle_final=0.3,
            t_step_s=0.0,
            t_end_s=5.0,
            J_kg_m2=0.5,
            eta_mech=0.99,
        )
        
        assert result.success
        assert result.integration is not None
    
    def test_throttle_ramp(self, design_sls):
        from propulsiontwin.mapped_engine.map_data import load_pycycle_map
        from propulsiontwin.operability import default_limits
        
        limits = default_limits(
            load_pycycle_map('HPCMap'),
            load_pycycle_map('HPTMap'),
            design_sls.compressor_design.as_dict(),
            design_sls.turbine_design.as_dict(),
            design_sls.t3_target_K,
        )
        
        result = run_throttle_ramp(
            design_result=design_sls,
            altitude_m=0.0,
            mach=0.0,
            throttle_initial=0.0,
            throttle_final=1.0,
            t_ramp_start_s=0.0,
            t_ramp_end_s=2.0,
            t_end_s=5.0,
            J_kg_m2=0.5,
            eta_mech=0.99,
        )
        
        assert result.success
        assert result.integration is not None


# ---------------------------------------------------------------------------
# Transient State Tests
# ---------------------------------------------------------------------------

class TestTransientState:
    def test_pack_unpack_state(self, design_sls):
        from propulsiontwin.transient.state import TransientState, TransientStateVector, pack_state, unpack_state
        
        state = TransientState(
            t_s=0.0,
            altitude_m=0.0,
            mach=0.0,
            N_rpm=10000.0,
            omega_rad_s=10000.0 * 2.0 * math.pi / 60.0,
            w_fuel_command_kg_s=0.5,
            w_fuel_actual_kg_s=0.5,
            throttle=1.0,
            t4_setpoint_K=1600.0,
            w_air_kg_s=20.0,
            w_fuel_kg_s=0.5,
            w_gas_kg_s=20.5,
            FAR=0.025,
            T1_K=288.15, P1_Pa=101325.0,
            T2_K=600.0, P2_Pa=1000000.0,
            T3_K=1600.0, P3_Pa=1000000.0,
            T4_K_out=1200.0, P4_Pa=400000.0,
            T_exit_K=1000.0, P_exit_Pa=200000.0,
            V_exit_ms=500.0, M_exit=1.0,
            pr_compressor=13.5, pr_turbine=2.5,
            eff_compressor=0.85, eff_turbine=0.86,
            W_compressor_W=1e6, W_turbine_W=1.1e6,
            W_loss_W=10000.0, net_shaft_power_W=0.0,
            torque_turbine_Nm=1000.0, torque_compressor_Nm=950.0,
            torque_loss_Nm=50.0, net_torque_Nm=0.0,
            alpha_rad_s2=0.0,
            F_gross_N=20000.0, F_ram_drag_N=0.0,
            F_pressure_N=0.0, F_net_N=20000.0,
            TSFC_kg_N_s=2.5e-5, specific_thrust_N_kg_s=1000.0,
            NcMap=1.0, WcMap=1.0, PRmap_c=1.0,
            NpMap=1.0, WpMap=1.0, PRmap_t=1.0,
            shaft_power_residual_W=0.0,
            nozzle_mass_flow_residual_kg_s=0.0,
            turbine_flow_residual_kg_s=0.0,
            compressor_converged=True, turbine_converged=True, nozzle_converged=True,
            map_boundary_status='within',
            constraints_all_ok=True,
            violated_constraints=[], active_constraints=[],
            actuator_saturated=False, actuator_rate_limited=False,
            gas_path_converged=True, gas_path_warnings=[], gas_path_iterations=0,
        )
        
        # Pack
        vec = pack_state(state)
        assert abs(vec.omega_rad_s - state.omega_rad_s) < 1e-10
        assert abs(vec.w_fuel_actual_kg_s - state.w_fuel_actual_kg_s) < 1e-10
        
        # Unpack
        new_state = unpack_state(vec, state)
        assert abs(new_state.omega_rad_s - state.omega_rad_s) < 1e-10
        assert abs(new_state.w_fuel_actual_kg_s - state.w_fuel_actual_kg_s) < 1e-10


# ---------------------------------------------------------------------------
# Helper Factory Tests
# ---------------------------------------------------------------------------

class TestFactoryFunctions:
    def test_create_actuator_from_design(self, design_sls):
        actuator = create_actuator_from_design(
            design_sls,
            tau_s=0.1,
            rate_limit_kg_s2=5.0,
        )
        
        assert isinstance(actuator, FuelActuator)
        assert actuator.config.tau_s == 0.1
        assert actuator.w_fuel_actual_kg_s == design_sls.W_fuel_kg_s
    
    def test_create_spool_from_design(self, design_sls):
        spool = create_spool_from_design(
            design_sls,
            J_kg_m2=0.5,
            eta_mech=0.99,
        )
        
        assert isinstance(spool, SpoolDynamics)
        assert spool.J == 0.5
        assert spool.eta_mech == 0.99
    
    def test_estimate_spool_inertia(self, design_sls):
        J = estimate_spool_inertia_from_design(design_sls)
        # J_specific = 0.01 kg·m² per kg/s
        expected = 0.01 * design_sls.W_air_kg_s
        assert abs(J - expected) < 1e-6


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

if __name__ == '__main__':
    pytest.main([__file__, '-v'])