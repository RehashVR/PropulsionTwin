"""Reporting and visualization for transient simulation."""

from __future__ import annotations

from typing import Any, Dict, List, Optional
from pathlib import Path
import json

import numpy as np
import plotly.graph_objects as go
from plotly.subplots import make_subplots

from propulsiontwin.mapped_engine import DesignPointResult
from propulsiontwin.transient.simulation import SimulationResult


def format_transient_summary(result: Any) -> str:
    """Format a human-readable transient simulation summary."""
    
    lines = []
    lines.append("=" * 70)
    lines.append("TRANSIENT SIMULATION SUMMARY")
    lines.append("=" * 70)
    
    config = result.config
    sim = config.simulation
    
    lines.append(f"\nConfiguration: {config.name}")
    lines.append(f"Description: {config.description}")
    lines.append(f"Flight: {sim.flight_conditions.altitude_m:.0f} m, Mach {sim.flight_conditions.mach}")
    lines.append(f"Time: {sim.t_start_s:.1f} - {sim.t_end_s:.1f} s")
    lines.append(f"Method: {sim.method}, dt_max={sim.dt_max_s:.3f} s")
    
    lines.append(f"\nSpool: J={sim.spool.J_kg_m2:.3f} kg·m² ({sim.spool.J_provenance})")
    lines.append(f"Actuator: tau={sim.actuator.tau_s:.2f} s, rate_limit={sim.actuator.dw_fuel_dt_max_kg_s2:.1f} kg/s²")
    
    throttle_cmd = config.simulation.throttle_command
    lines.append(f"\nThrottle: {throttle_cmd.command_type.value}")
    for k, v in throttle_cmd.parameters.items():
        if not callable(v):
            lines.append(f"  {k}: {v}")
    
    if result.integration:
        integ = result.integration
        lines.append(f"\nIntegration: {'SUCCESS' if integ.success else 'FAILED'}")
        lines.append(f"  Steps: {integ.n_steps}, Function evals: {integ.n_function_evals}")
        if integ.events:
            lines.append(f"  Events: {len(integ.events)}")
            for e in integ.events:
                lines.append(f"    {e.t_s:.2f}s: {e.event_type} - {e.description}")
    
    if result.response_metrics:
        m = result.response_metrics
        lines.append(f"\nResponse Metrics:")
        if m.thrust_rise_time_10_90_s:
            lines.append(f"  Thrust 10-90% rise time: {m.thrust_rise_time_10_90_s:.3f} s")
        if m.thrust_settling_time_s:
            lines.append(f"  Thrust settling time (2%): {m.thrust_settling_time_s:.3f} s")
        if m.thrust_overshoot_pct is not None:
            lines.append(f"  Thrust overshoot: {m.thrust_overshoot_pct:.1f}%")
        lines.append(f"  Thrust peak: {m.thrust_peak_N:.1f} N, Final: {m.thrust_final_N:.1f} N")
        if m.shaft_speed_rise_time_s:
            lines.append(f"  Shaft 10-90% rise time: {m.shaft_speed_rise_time_s:.3f} s")
        if m.shaft_speed_overshoot_pct is not None:
            lines.append(f"  Shaft overshoot: {m.shaft_speed_overshoot_pct:.1f}%")
        lines.append(f"  Max angular acceleration: {m.max_angular_acceleration_rad_s2:.1f} rad/s²")
        lines.append(f"  Total fuel consumed: {m.total_fuel_consumed_kg:.4f} kg")
    
    if result.energy_balance:
        eb = result.energy_balance
        lines.append(f"\nEnergy Balance:")
        lines.append(f"  Integrated net power: {eb.E_integrated_J:.1f} J")
        lines.append(f"  Rotor energy change: {eb.E_rotor_change_J:.1f} J")
        lines.append(f"  Residual: {eb.residual_J:.1f} J ({eb.residual_rel*100:.2f}%)")
    
    if result.constraint_events:
        lines.append(f"\nConstraint Events: {len(result.constraint_events)}")
        for e in result.constraint_events:
            lines.append(f"  {e.t_s:.2f}s: {e.event_type} - {e.constraint_name}")
    
    lines.append("\n" + "=" * 70)
    
    return "\n".join(lines)


def format_response_metrics(metrics: Any) -> str:
    """Format response metrics for display."""
    m = metrics
    lines = []
    lines.append("TRANSIENT RESPONSE METRICS")
    lines.append("-" * 40)
    if m.thrust_rise_time_10_90_s:
        lines.append(f"Thrust 10-90% rise time: {m.thrust_rise_time_10_90_s:.3f} s")
    if m.thrust_settling_time_s:
        lines.append(f"Thrust settling time (2%): {m.thrust_settling_time_s:.3f} s")
    if m.thrust_overshoot_pct is not None:
        lines.append(f"Thrust overshoot: {m.thrust_overshoot_pct:.1f}%")
    lines.append(f"Thrust: initial={m.thrust_initial_N:.1f} N, peak={m.thrust_peak_N:.1f} N, final={m.thrust_final_N:.1f} N")
    if m.shaft_speed_rise_time_s:
        lines.append(f"Shaft 10-90% rise time: {m.shaft_speed_rise_time_s:.3f} s")
    if m.shaft_speed_overshoot_pct is not None:
        lines.append(f"Shaft overshoot: {m.shaft_speed_overshoot_pct:.1f}%")
    lines.append(f"Shaft speed: initial={m.shaft_speed_initial_rpm:.0f} rpm, peak={m.shaft_speed_peak_rpm:.0f} rpm, final={m.shaft_speed_final_rpm:.0f} rpm")
    lines.append(f"T4 peak: {m.T4_peak_K:.1f} K, overshoot: {m.T4_overshoot_K:.1f} K")
    lines.append(f"Max fuel flow: {m.w_fuel_peak_kg_s:.4f} kg/s")
    lines.append(f"Max fuel rate: {m.w_fuel_max_rate_kg_s2:.2f} kg/s²")
    lines.append(f"Max angular acceleration: {m.max_angular_acceleration_rad_s2:.1f} rad/s²")
    lines.append(f"Total fuel consumed: {m.total_fuel_consumed_kg:.4f} kg")
    return "\n".join(lines)


def create_transient_plots(result: Any, output_dir: Optional[str] = None) -> Dict[str, Any]:
    """Create interactive Plotly visualizations from simulation results.
    
    Returns:
        Dictionary of Plotly figures.
    """
    if not result.state_history:
        return {}
    
    states = result.state_history
    
    # Extract time series
    t = [s.t_s for s in result.state_history]
    N_rpm = [s.N_rpm for s in result.state_history]
    omega = [s.omega_rad_s for s in result.state_history]
    w_fuel_cmd = [s.w_fuel_command_kg_s for s in result.state_history]
    w_fuel_act = [s.w_fuel_actual_kg_s for s in result.state_history]
    T4 = [s.T4_K_out for s in result.state_history]
    F_net = [s.F_net_N for s in result.state_history]
    tau_t = [s.torque_turbine_Nm for s in result.state_history]
    tau_c = [s.torque_compressor_Nm for s in result.state_history]
    tau_net = [s.net_torque_Nm for s in result.state_history]
    W_t = [s.W_turbine_W for s in result.state_history]
    W_c = [s.W_compressor_W for s in result.state_history]
    alpha = [s.alpha_rad_s2 for s in result.state_history]
    NcMap = [s.NcMap for s in result.state_history]
    WcMap = [s.WcMap for s in result.state_history]
    NpMap = [s.NpMap for s in result.state_history]
    WpMap = [s.WpMap for s in result.state_history]
    
    figures = {}
    
    # 1. Shaft speed vs time
    fig1 = go.Figure()
    fig1.add_trace(go.Scatter(x=t, y=N_rpm, name='N (rpm)', line=dict(color='blue')))
    fig1.update_layout(
        title='Shaft Speed vs Time',
        xaxis_title='Time [s]',
        yaxis_title='Shaft Speed [rpm]',
        template='plotly_white'
    )
    figures['shaft_speed'] = fig1
    
    # 2. Fuel flow command vs actual
    fig2 = go.Figure()
    fig2.add_trace(go.Scatter(x=t, y=w_fuel_cmd, name='Commanded', line=dict(color='red', dash='dash')))
    fig2.add_trace(go.Scatter(x=t, y=w_fuel_act, name='Actual', line=dict(color='green')))
    fig2.update_layout(
        title='Fuel Flow: Commanded vs Actual',
        xaxis_title='Time [s]',
        yaxis_title='Fuel Flow [kg/s]',
        template='plotly_white'
    )
    figures['fuel_flow'] = fig2
    
    # 3. T4 vs time
    fig3 = go.Figure()
    fig3.add_trace(go.Scatter(x=t, y=[s.T4_K_out for s in result.state_history], name='T4', line=dict(color='orange')))
    fig3.update_layout(
        title='Turbine Inlet Temperature (T4) vs Time',
        xaxis_title='Time [s]',
        yaxis_title='T4 [K]',
        template='plotly_white'
    )
    figures['T4'] = fig3
    
    # 4. Net thrust vs time
    fig4 = go.Figure()
    fig4.add_trace(go.Scatter(x=t, y=[s.F_net_N for s in result.state_history], name='F_net', line=dict(color='purple')))
    fig4.update_layout(
        title='Net Thrust vs Time',
        xaxis_title='Time [s]',
        yaxis_title='Net Thrust [N]',
        template='plotly_white'
    )
    figures['thrust'] = fig4
    
    # 5. Torques vs time
    fig5 = go.Figure()
    fig5.add_trace(go.Scatter(x=t, y=[s.torque_turbine_Nm for s in result.state_history], name='Turbine Torque', line=dict(color='red')))
    fig5.add_trace(go.Scatter(x=t, y=[s.torque_compressor_Nm for s in result.state_history], name='Compressor Torque', line=dict(color='blue')))
    fig5.add_trace(go.Scatter(x=t, y=[s.net_torque_Nm for s in result.state_history], name='Net Torque', line=dict(color='black', dash='dash')))
    fig5.update_layout(
        title='Turbine, Compressor, and Net Torque vs Time',
        xaxis_title='Time [s]',
        yaxis_title='Torque [N·m]',
        template='plotly_white'
    )
    figures['torques'] = fig5
    
    # 6. Power vs time
    fig6 = go.Figure()
    fig6.add_trace(go.Scatter(x=t, y=[s.W_turbine_W/1e6 for s in result.state_history], name='Turbine Power', line=dict(color='red')))
    fig6.add_trace(go.Scatter(x=t, y=[s.W_compressor_W/1e6 for s in result.state_history], name='Compressor Power', line=dict(color='blue')))
    fig6.add_trace(go.Scatter(x=t, y=[s.net_shaft_power_W/1e6 for s in result.state_history], name='Net Power', line=dict(color='black', dash='dash')))
    fig6.update_layout(
        title='Turbine, Compressor, and Net Shaft Power vs Time',
        xaxis_title='Time [s]',
        yaxis_title='Power [MW]',
        template='plotly_white'
    )
    figures['powers'] = fig6
    
    # 7. Angular acceleration
    fig7 = go.Figure()
    fig7.add_trace(go.Scatter(x=t, y=[s.alpha_rad_s2 for s in result.state_history], name='Alpha', line=dict(color='brown')))
    fig7.update_layout(
        title='Angular Acceleration vs Time',
        xaxis_title='Time [s]',
        yaxis_title='Angular Acceleration [rad/s²]',
        template='plotly_white'
    )
    figures['angular_acceleration'] = fig7
    
    # 8. Corrected speed and flow trajectories
    fig8 = make_subplots(rows=1, cols=2, subplot_titles=('Compressor Map', 'Turbine Map'))
    
    # Compressor: NcMap vs WcMap
    fig8.add_trace(go.Scatter(
        x=[s.WcMap for s in result.state_history],
        y=[s.NcMap for s in result.state_history],
        mode='lines+markers',
        name='Trajectory',
        line=dict(color='blue')
    ), row=1, col=1)
    fig8.update_xaxes(title_text='WcMap [kg/s]', row=1, col=1)
    fig8.update_yaxes(title_text='NcMap [rpm]', row=1, col=1)
    
    # Turbine: NpMap vs WpMap
    fig8.add_trace(go.Scatter(
        x=[s.WpMap for s in result.state_history],
        y=[s.NpMap for s in result.state_history],
        mode='lines+markers',
        name='Trajectory',
        line=dict(color='red')
    ), row=1, col=2)
    fig8.update_xaxes(title_text='WpMap [kg/s]', row=1, col=2)
    fig8.update_yaxes(title_text='NpMap [rpm]', row=1, col=2)
    
    fig8.update_layout(
        title='Corrected Speed-Flow Trajectories on Component Maps',
        template='plotly_white',
        showlegend=False
    )
    figures['map_trajectories'] = fig8
    
    # 9. Rotor kinetic energy and energy balance
    fig9 = go.Figure()
    J = 1.0  # Would need from spool config
    E_rotor = [0.5 * J * (s.omega_rad_s ** 2) for s in result.state_history]
    fig9.add_trace(go.Scatter(x=t, y=[E/1000 for E in E_rotor], name='Rotor Kinetic Energy', line=dict(color='green')))
    fig9.update_layout(
        title='Rotor Kinetic Energy vs Time',
        xaxis_title='Time [s]',
        yaxis_title='Energy [kJ]',
        template='plotly_white'
    )
    figures['rotor_energy'] = fig9
    
    # 10. Constraint history
    if result.constraint_events:
        fig10 = go.Figure()
        for event in result.constraint_events:
            color = 'red' if event.event_type == 'violated' else ('orange' if event.event_type == 'activated' else 'green')
            fig10.add_trace(go.Scatter(
                x=[event.t_s], y=[event.constraint_name],
                mode='markers',
                marker=dict(size=10, color=color, symbol='diamond' if event.event_type=='violated' else 'circle'),
                name=event.event_type,
                showlegend=False
            ))
        fig10.update_layout(
            title='Constraint Activation/Violation History',
            xaxis_title='Time [s]',
            yaxis_title='Constraint',
            template='plotly_white'
        )
        figures['constraints'] = fig10
    
    # Save to HTML if output directory provided
    if output_dir:
        output_path = Path(output_dir)
        output_path.mkdir(parents=True, exist_ok=True)
        for name, fig in figures.items():
            fig.write_html(output_path / f"transient_{name}.html")
    
    return figures


def save_transient_plots_json(
    result: Any,
    path: str,
) -> None:
    """Save plot data to JSON for external visualization."""
    
    if not result.state_history:
        return
    
    data = {
        't': [s.t_s for s in result.state_history],
        'N_rpm': [s.N_rpm for s in result.state_history],
        'omega_rad_s': [s.omega_rad_s for s in result.state_history],
        'w_fuel_command_kg_s': [s.w_fuel_command_kg_s for s in result.state_history],
        'w_fuel_actual_kg_s': [s.w_fuel_actual_kg_s for s in result.state_history],
        'T4_K_out': [s.T4_K_out for s in result.state_history],
        'F_net_N': [s.F_net_N for s in result.state_history],
        'torque_turbine_Nm': [s.torque_turbine_Nm for s in result.state_history],
        'torque_compressor_Nm': [s.torque_compressor_Nm for s in result.state_history],
        'net_torque_Nm': [s.net_torque_Nm for s in result.state_history],
        'W_turbine_W': [s.W_turbine_W for s in result.state_history],
        'W_compressor_W': [s.W_compressor_W for s in result.state_history],
        'alpha_rad_s2': [s.alpha_rad_s2 for s in result.state_history],
        'NcMap': [s.NcMap for s in result.state_history],
        'WcMap': [s.WcMap for s in result.state_history],
        'PRmap_c': [s.PRmap_c for s in result.state_history],
        'NpMap': [s.NpMap for s in result.state_history],
        'WpMap': [s.WpMap for s in result.state_history],
        'PRmap_t': [s.PRmap_t for s in result.state_history],
        'F_gross_N': [s.F_gross_N for s in result.state_history],
        'F_ram_drag_N': [s.F_ram_drag_N for s in result.state_history],
        'F_pressure_N': [s.F_pressure_N for s in result.state_history],
        'TSFC_kg_N_s': [s.TSFC_kg_N_s for s in result.state_history],
        'specific_thrust_N_kg_s': [s.specific_thrust_N_kg_s for s in result.state_history],
    }
    
    with open(path, 'w') as f:
        json.dump(data, f, indent=2)