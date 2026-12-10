"""Plotly visualizations for optimization results."""

from __future__ import annotations

from typing import Any
from pathlib import Path

import plotly.graph_objects as go
from plotly.subplots import make_subplots
import numpy as np

from propulsiontwin.optimization.optimizer import (
    OptimizationResult,
    Candidate,
)
from propulsiontwin.optimization.verification import VerificationResult


def create_all_visualizations(
    result: OptimizationResult,
    verification_results: list | None = None,
    output_dir: str | Path = "results/optimization/plots",
) -> dict[str, Path]:
    """Generate all required Plotly visualizations.

    Parameters
    ----------
    result : OptimizationResult
        Complete optimization results.
    verification_results : list[VerificationResult], optional
        Physics verification results.
    output_dir : str | Path
        Output directory for HTML files.

    Returns
    -------
    dict[str, Path]
        Mapping of visualization names to file paths.
    """
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    saved = {}

    # 1. Surrogate-predicted Pareto frontier
    saved['pareto_surrogate'] = plot_surrogate_pareto(result, output_dir)

    # 2. Physics-verified Pareto frontier
    if verification_results:
        saved['pareto_physics'] = plot_physics_pareto(verification_results, output_dir)

    # 3. Net thrust vs TSFC (all candidates)
    saved['thrust_vs_tsfc'] = plot_thrust_vs_tsfc(result, output_dir)

    # 4. Surrogate prediction vs physics result
    if verification_results:
        saved['pred_vs_actual'] = plot_pred_vs_actual(verification_results, output_dir)

    # 5. Candidate uncertainty distribution
    saved['uncertainty'] = plot_uncertainty(result, output_dir)

    # 6. Design variable distribution
    saved['design_vars'] = plot_design_variables(result, output_dir)

    # 7. Baseline vs optimized comparison
    if verification_results:
        saved['baseline_comparison'] = plot_baseline_comparison(verification_results, output_dir)

    # 8. Feasibility and rejection analysis
    saved['feasibility'] = plot_feasibility(result, output_dir)

    return saved


def plot_surrogate_pareto(
    result: OptimizationResult,
    output_dir: Path,
) -> Path:
    """Plot surrogate-predicted Pareto frontier."""
    fig = go.Figure()

    # All feasible candidates
    feasible = [c for c in result.candidates if c.is_feasible()]
    if feasible:
        fig.add_trace(go.Scatter(
            x=[c.objectives.tsfc for c in feasible],
            y=[c.objectives.thrust for c in feasible],
            mode='markers',
            name='Feasible candidates',
            marker=dict(color='lightblue', size=6, opacity=0.6),
            hovertemplate=(
                'TSFC: %{x:.6f} kg/(N·s)<br>'
                'Thrust: %{y:.1f} N<br>'
                'Trial: %{customdata}<extra></extra>'
            ),
            customdata=[c.trial_number for c in feasible],
        ))

    # Pareto frontier
    pareto = result.pareto_candidates
    if pareto:
        pareto_sorted = sorted(pareto, key=lambda c: c.objectives.tsfc)
        fig.add_trace(go.Scatter(
            x=[c.objectives.tsfc for c in pareto_sorted],
            y=[c.objectives.thrust for c in pareto_sorted],
            mode='lines+markers',
            name='Surrogate Pareto frontier',
            line=dict(color='blue', width=3),
            marker=dict(size=10, color='blue'),
            hovertemplate=(
                'TSFC: %{x:.6f} kg/(N·s)<br>'
                'Thrust: %{y:.1f} N<br>'
                'Trial: %{customdata}<extra></extra>'
            ),
            customdata=[c.trial_number for c in pareto_sorted],
        ))

    fig.update_layout(
        title='Surrogate-Predicted Pareto Frontier: Net Thrust vs TSFC',
        xaxis_title='TSFC (kg/(N·s))',
        yaxis_title='Net Thrust (N)',
        template='plotly_white',
        width=800,
        height=600,
        legend=dict(x=0.02, y=0.98),
    )

    filepath = output_dir / '1_surrogate_pareto_frontier.html'
    fig.write_html(str(filepath))
    return filepath


def plot_physics_pareto(
    verification_results: list,
    output_dir: Path,
) -> Path:
    """Plot physics-verified Pareto frontier."""
    fig = go.Figure()

    # All verified candidates
    valid = [r for r in verification_results if r.is_valid]
    if valid:
        fig.add_trace(go.Scatter(
            x=[r.actual_tsfc for r in valid],
            y=[r.actual_thrust for r in valid],
            mode='markers',
            name='Verified candidates',
            marker=dict(color='lightgreen', size=8, opacity=0.7),
            hovertemplate=(
                'Actual TSFC: %{x:.6f} kg/(N·s)<br>'
                'Actual Thrust: %{y:.1f} N<br>'
                'Trial: %{customdata}<extra></extra>'
            ),
            customdata=[r.candidate.trial_number for r in valid],
        ))

    # Physics-verified Pareto
    from propulsiontwin.optimization.pareto import pareto_frontier
    physics_valid = [r.candidate for r in verification_results if r.is_valid]
    physics_pareto = pareto_frontier(physics_valid)

    if physics_pareto:
        pareto_sorted = sorted(physics_pareto, key=lambda c: c.objectives.tsfc)
        fig.add_trace(go.Scatter(
            x=[c.objectives.tsfc for c in pareto_sorted],
            y=[c.objectives.thrust for c in pareto_sorted],
            mode='lines+markers',
            name='Physics-verified Pareto',
            line=dict(color='green', width=3),
            marker=dict(size=12, color='green'),
            hovertemplate=(
                'TSFC: %{x:.6f} kg/(N·s)<br>'
                'Thrust: %{y:.1f} N<br>'
                'Trial: %{customdata}<extra></extra>'
            ),
            customdata=[c.trial_number for c in pareto_sorted],
        ))

    fig.update_layout(
        title='Physics-Verified Pareto Frontier: Net Thrust vs TSFC',
        xaxis_title='TSFC (kg/(N·s))',
        yaxis_title='Net Thrust (N)',
        template='plotly_white',
        width=800,
        height=600,
        legend=dict(x=0.02, y=0.98),
    )

    filepath = output_dir / '2_physics_verified_pareto.html'
    fig.write_html(str(filepath))
    return filepath


def plot_thrust_vs_tsfc(
    result: OptimizationResult,
    output_dir: Path,
) -> Path:
    """Plot all candidates: thrust vs TSFC colored by feasibility."""
    fig = go.Figure()

    feasible = [c for c in result.candidates if c.is_feasible()]
    infeasible = [c for c in result.candidates if not c.constraints.is_feasible and not c.ood.is_ood]
    ood = [c for c in result.candidates if c.ood.is_ood]

    if feasible:
        fig.add_trace(go.Scatter(
            x=[c.objectives.tsfc for c in feasible],
            y=[c.objectives.thrust for c in feasible],
            mode='markers',
            name='Feasible',
            marker=dict(color='blue', size=6, opacity=0.6),
        ))

    if infeasible:
        fig.add_trace(go.Scatter(
            x=[c.objectives.tsfc if c.objectives.tsfc else 0 for c in infeasible],
            y=[c.objectives.thrust if c.objectives.thrust else 0 for c in infeasible],
            mode='markers',
            name='Infeasible (constraints)',
            marker=dict(color='orange', size=6, opacity=0.6, symbol='x'),
        ))

    if ood:
        fig.add_trace(go.Scatter(
            x=[c.objectives.tsfc if c.objectives.tsfc else 0 for c in ood],
            y=[c.objectives.thrust if c.objectives.thrust else 0 for c in ood],
            mode='markers',
            name='Out-of-distribution',
            marker=dict(color='red', size=6, opacity=0.6, symbol='x'),
        ))

    fig.update_layout(
        title='All Optimization Candidates: Net Thrust vs TSFC',
        xaxis_title='TSFC (kg/(N·s))',
        yaxis_title='Net Thrust (N)',
        template='plotly_white',
        width=800,
        height=600,
        legend=dict(x=0.02, y=0.98),
    )

    filepath = output_dir / '3_thrust_vs_tsfc_all.html'
    fig.write_html(str(filepath))
    return filepath


def plot_pred_vs_actual(
    verification_results: list,
    output_dir: Path,
) -> Path:
    """Plot surrogate prediction vs physics result."""
    fig = make_subplots(
        rows=1, cols=2,
        subplot_titles=('Net Thrust', 'TSFC'),
        horizontal_spacing=0.1,
    )

    valid = [r for r in verification_results if r.is_valid]

    # Thrust
    if valid:
        pred_thrust = [r.candidate.objectives.thrust for r in valid]
        actual_thrust = [r.actual_thrust for r in valid]

        fig.add_trace(go.Scatter(
            x=pred_thrust, y=actual_thrust,
            mode='markers',
            name='Thrust',
            marker=dict(color='blue', size=8),
            hovertemplate=(
                'Predicted: %{x:.1f} N<br>'
                'Actual: %{y:.1f} N<br>'
                'Error: %{customdata:.1f} N<extra></extra>'
            ),
            customdata=[a - p for p, a in zip(pred_thrust, actual_thrust)],
        ), row=1, col=1)

        # Perfect prediction line
        min_val = min(min(pred_thrust), min(actual_thrust))
        max_val = max(max(pred_thrust), max(actual_thrust))
        fig.add_trace(go.Scatter(
            x=[min_val, max_val], y=[min_val, max_val],
            mode='lines',
            name='Perfect prediction',
            line=dict(color='red', width=2, dash='dash'),
            showlegend=False,
        ), row=1, col=1)

        # TSFC
        pred_tsfc = [r.candidate.objectives.tsfc for r in valid]
        actual_tsfc = [r.actual_tsfc for r in valid]

        fig.add_trace(go.Scatter(
            x=pred_tsfc, y=actual_tsfc,
            mode='markers',
            name='TSFC',
            marker=dict(color='green', size=8),
            hovertemplate=(
                'Predicted: %{x:.6f} kg/(N·s)<br>'
                'Actual: %{y:.6f} kg/(N·s)<br>'
                'Error: %{customdata:.6f} kg/(N·s)<extra></extra>'
            ),
            customdata=[a - p for p, a in zip(pred_tsfc, actual_tsfc)],
        ), row=1, col=2)

        min_val = min(min(pred_tsfc), min(actual_tsfc))
        max_val = max(max(pred_tsfc), max(actual_tsfc))
        fig.add_trace(go.Scatter(
            x=[min_val, max_val], y=[min_val, max_val],
            mode='lines',
            name='Perfect prediction',
            line=dict(color='red', width=2, dash='dash'),
            showlegend=False,
        ), row=1, col=2)

    fig.update_xaxes(title_text='Surrogate Prediction', row=1, col=1)
    fig.update_yaxes(title_text='Physics Simulation', row=1, col=1)
    fig.update_xaxes(title_text='Surrogate Prediction', row=1, col=2)
    fig.update_yaxes(title_text='Physics Simulation', row=1, col=2)

    fig.update_layout(
        title='Surrogate Prediction vs Physics Verification',
        template='plotly_white',
        width=1000,
        height=500,
    )

    filepath = output_dir / '4_prediction_vs_actual.html'
    fig.write_html(str(filepath))
    return filepath


def plot_uncertainty(
    result: OptimizationResult,
    output_dir: Path,
) -> Path:
    """Plot predictive uncertainty distribution for Pareto candidates."""
    fig = go.Figure()

    pareto = result.pareto_candidates
    if not pareto:
        fig.update_layout(title='No Pareto candidates to plot')
        filepath = output_dir / '5_uncertainty_distribution.html'
        fig.write_html(str(filepath))
        return filepath

    thrust_unc = [c.objectives.thrust_uncertainty for c in pareto if c.objectives.thrust_uncertainty]
    tsfc_unc = [c.objectives.tsfc_uncertainty for c in pareto if c.objectives.tsfc_uncertainty]

    fig.add_trace(go.Histogram(
        x=thrust_unc,
        name='Thrust uncertainty (N)',
        marker_color='blue',
        opacity=0.7,
        nbinsx=20,
    ))

    fig.add_trace(go.Histogram(
        x=tsfc_unc,
        name='TSFC uncertainty (kg/(N·s))',
        marker_color='green',
        opacity=0.7,
        nbinsx=20,
        xaxis='x2',
        yaxis='y2',
    ))

    fig.update_layout(
        title='Predictive Uncertainty Distribution (Pareto Candidates)',
        xaxis_title='Thrust Uncertainty (N)',
        yaxis_title='Count',
        xaxis2=dict(title='TSFC Uncertainty (kg/(N·s))', overlaying='x', side='top'),
        yaxis2=dict(title='Count', overlaying='y', side='right'),
        template='plotly_white',
        width=800,
        height=500,
        barmode='overlay',
        legend=dict(x=0.7, y=0.98),
    )

    filepath = output_dir / '5_uncertainty_distribution.html'
    fig.write_html(str(filepath))
    return filepath


def plot_design_variables(
    result: OptimizationResult,
    output_dir: Path,
) -> Path:
    """Plot design variable distributions across feasible candidates."""
    feasible = [c for c in result.candidates if c.is_feasible()]
    if not feasible:
        fig = go.Figure()
        fig.update_layout(title='No feasible candidates')
        filepath = output_dir / '6_design_variables.html'
        fig.write_html(str(filepath))
        return filepath

    # Extract design variables
    var_names = list(feasible[0].design_values.keys())
    n_vars = len(var_names)

    fig = make_subplots(
        rows=(n_vars + 1) // 2, cols=2,
        subplot_titles=var_names,
        vertical_spacing=0.1,
    )

    for i, var in enumerate(var_names):
        row = i // 2 + 1
        col = i % 2 + 1
        values = [c.design_values[var] for c in feasible]

        fig.add_trace(go.Histogram(
            x=values,
            name=var,
            marker_color='blue',
            opacity=0.7,
            nbinsx=20,
        ), row=row, col=col)

    fig.update_layout(
        title='Design Variable Distributions (Feasible Candidates)',
        template='plotly_white',
        width=1000,
        height=300 * ((n_vars + 1) // 2),
        showlegend=False,
    )

    filepath = output_dir / '6_design_variables.html'
    fig.write_html(str(filepath))
    return filepath


def plot_baseline_comparison(
    verification_results: list,
    output_dir: Path,
) -> Path:
    """Plot baseline vs optimized engine comparison."""
    # Find the baseline (closest to default design values)
    default_values = {
        'pr_compressor': 13.5,
        't3_target': 1600.0,
        'eta_c': 0.85,
        'eta_t': 0.86,
        'eta_comb': 1.0,
    }

    valid = [r for r in verification_results if r.is_valid]
    if not valid:
        fig = go.Figure()
        fig.update_layout(title='No valid verifications for baseline comparison')
        filepath = output_dir / '7_baseline_comparison.html'
        fig.write_html(str(filepath))
        return filepath

    # Find baseline candidate
    baseline = min(valid, key=lambda r: sum(
        abs(r.candidate.design_values[k] - default_values[k])
        for k in default_values if k in r.candidate.design_values
    ))

    # Best thrust and best TSFC from verified Pareto
    from propulsiontwin.optimization.pareto import pareto_frontier
    physics_valid = [r.candidate for r in verification_results if r.is_valid]
    physics_pareto = pareto_frontier(physics_valid)

    best_thrust = max(physics_valid, key=lambda c: c.objectives.thrust)
    best_tsfc = min(physics_valid, key=lambda c: c.objectives.tsfc)

    fig = go.Figure()

    # Parameters to compare
    params = [
        ('Compressor PR', 'pr_compressor', '-'),
        ('T3 Target (K)', 't3_target', 'K'),
        ('Compressor η', 'eta_c', '-'),
        ('Turbine η', 'eta_t', '-'),
        ('Combustor η', 'eta_comb', '-'),
        ('Net Thrust (N)', 'net_thrust_N', 'N'),
        ('TSFC (kg/N·s)', 'TSFC_kg_per_N_s', 'kg/(N·s)'),
        ('Fuel-Air Ratio', 'fuel_air_ratio', '-'),
        ('Specific Thrust (N/kg/s)', 'specific_net_thrust_N_per_kgs', 'N/(kg/s)'),
    ]

    baseline_vals = []
    best_thrust_vals = []
    best_tsfc_vals = []

    for label, key, unit in params:
        if key in ['net_thrust_N', 'TSFC_kg_per_N_s', 'fuel_air_ratio', 'specific_net_thrust_N_per_kgs']:
            # Get from actual physics outputs
            b_val = baseline.oracle_result.outputs.get(key, 0)
            t_val = best_thrust.oracle_result.outputs.get(key, 0) if hasattr(best_thrust, 'oracle_result') else 0
            s_val = best_tsfc.oracle_result.outputs.get(key, 0) if hasattr(best_tsfc, 'oracle_result') else 0
        else:
            # Design variables
            b_val = baseline.candidate.design_values.get(key, 0)
            t_val = best_thrust.design_values.get(key, 0)
            s_val = best_tsfc.design_values.get(key, 0)

        baseline_vals.append(b_val)
        best_thrust_vals.append(t_val)
        best_tsfc_vals.append(s_val)

    fig.add_trace(go.Bar(
        x=[p[0] for p in params],
        y=baseline_vals,
        name='Baseline',
        marker_color='gray',
        text=[f'{v:.3f}' for v in baseline_vals],
        textposition='auto',
    ))

    fig.add_trace(go.Bar(
        x=[p[0] for p in params],
        y=best_thrust_vals,
        name='Best Thrust (verified)',
        marker_color='blue',
        text=[f'{v:.3f}' for v in best_thrust_vals],
        textposition='auto',
    ))

    fig.add_trace(go.Bar(
        x=[p[0] for p in params],
        y=best_tsfc_vals,
        name='Best TSFC (verified)',
        marker_color='green',
        text=[f'{v:.3f}' for v in best_tsfc_vals],
        textposition='auto',
    ))

    fig.update_layout(
        title='Baseline vs Optimized Engine Comparison (Physics Verified)',
        xaxis_title='Parameter',
        yaxis_title='Value',
        template='plotly_white',
        width=1000,
        height=600,
        barmode='group',
        legend=dict(x=0.02, y=0.98),
    )

    filepath = output_dir / '7_baseline_comparison.html'
    fig.write_html(str(filepath))
    return filepath


def plot_feasibility(
    result: OptimizationResult,
    output_dir: Path,
) -> Path:
    """Plot feasibility and rejection analysis."""
    feasible = [c for c in result.candidates if c.is_feasible()]
    infeasible = [c for c in result.candidates if not c.constraints.is_feasible and not c.ood.is_ood]
    ood = [c for c in result.candidates if c.ood.is_ood]

    fig = go.Figure()

    labels = ['Feasible', 'Constraint Violations', 'Out-of-Distribution']
    values = [len(feasible), len(infeasible), len(ood)]
    colors = ['green', 'orange', 'red']

    fig.add_trace(go.Pie(
        labels=labels,
        values=values,
        marker_colors=colors,
        textinfo='label+percent+value',
        hole=0.4,
    ))

    fig.update_layout(
        title='Candidate Feasibility Analysis',
        template='plotly_white',
        width=600,
        height=500,
    )

    filepath = output_dir / '8_feasibility_analysis.html'
    fig.write_html(str(filepath))
    return filepath