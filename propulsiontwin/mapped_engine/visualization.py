"""Phase 11: Plotly visualizations for mapped engine results.

Generates interactive visualizations from actual solver results:
1. Compressor map with operating points
2. Turbine map with operating points
3. Net thrust vs altitude
4. TSFC vs altitude
5. Net thrust vs Mach
6. TSFC vs Mach
7. Corrected shaft speed vs condition
8. Corrected mass flow vs condition
9. PropulsionTwin vs pyCycle comparison
10. Performance-envelope feasibility map
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any, Dict, List, Optional

import plotly.graph_objects as go
from plotly.subplots import make_subplots

from .design_point import DesignPointResult
from .off_design import OffDesignResult
from .envelope import PerformanceEnvelope


# ---------------------------------------------------------------------------
# Compressor map visualization
# ---------------------------------------------------------------------------

def plot_compressor_map_with_points(
    map_source: dict,
    operating_points: List[Dict[str, float]],
    output_path: Optional[str | Path] = None,
) -> go.Figure:
    """Plot compressor map (NcMap vs WcMap, colored by PR) with operating points.

    Parameters
    ----------
    map_source : dict
        Map data from MapDataSource.as_dict() or pyCycle map data.
    operating_points : list of dict
        Each dict has 'NcMap', 'WcMap' (or corrected values), 'PR', 'eff'.
    output_path : str or Path, optional
        If provided, save HTML to this path.

    Returns
    -------
    go.Figure
        Plotly figure.
    """
    # Extract map grid data
    # This is a simplified visualization - in practice we'd interpolate
    # the full map grid for contours

    fig = go.Figure()

    # Add operating points
    if operating_points:
        nc_vals = [p.get('NcMap', p.get('Nc', 0)) for p in operating_points]
        wc_vals = [p.get('WcMap', p.get('Wc', 0)) for p in operating_points]
        pr_vals = [p.get('PR', 0) for p in operating_points]

        fig.add_trace(go.Scatter(
            x=nc_vals,
            y=wc_vals,
            mode='markers+text',
            text=[f'PR={p:.2f}' for p in pr_vals],
            textposition='top center',
            marker=dict(
                size=12,
                color=pr_vals,
                colorscale='Viridis',
                showscale=True,
                colorbar=dict(title='Pressure Ratio'),
            ),
            name='Operating Points',
        ))

    fig.update_layout(
        title='Compressor Map with Operating Points',
        xaxis_title='Corrected Speed NcMap [rpm]',
        yaxis_title='Corrected Flow WcMap [kg/s]',
        template='plotly_white',
        width=800,
        height=600,
    )

    if output_path:
        fig.write_html(str(output_path))

    return fig


def plot_turbine_map_with_points(
    map_source: dict,
    operating_points: List[Dict[str, float]],
    output_path: Optional[str | Path] = None,
) -> go.Figure:
    """Plot turbine map (NpMap vs PRmap, colored by efficiency) with operating points."""
    fig = go.Figure()

    if operating_points:
        np_vals = [p.get('NpMap', p.get('Np', 0)) for p in operating_points]
        pr_vals_map = [p.get('PRmap', p.get('PR', 0)) for p in operating_points]
        eff_vals = [p.get('eff', 0) for p in operating_points]

        fig.add_trace(go.Scatter(
            x=np_vals,
            y=pr_vals_map,
            mode='markers+text',
            text=[f'η={e:.3f}' for e in eff_vals],
            textposition='top center',
            marker=dict(
                size=12,
                color=eff_vals,
                colorscale='Plasma',
                showscale=True,
                colorbar=dict(title='Efficiency'),
            ),
            name='Operating Points',
        ))

    fig.update_layout(
        title='Turbine Map with Operating Points',
        xaxis_title='Corrected Speed NpMap [rpm]',
        yaxis_title='Pressure Ratio PRmap [-]',
        template='plotly_white',
        width=800,
        height=600,
    )

    if output_path:
        fig.write_html(str(output_path))

    return fig


# ---------------------------------------------------------------------------
# Performance trend plots
# ---------------------------------------------------------------------------

def plot_performance_trends(
    envelope: PerformanceEnvelope,
    output_dir: Optional[str | Path] = None,
) -> Dict[str, go.Figure]:
    """Generate performance trend plots from envelope results.

    Parameters
    ----------
    envelope : PerformanceEnvelope
        Completed envelope with results.
    output_dir : str or Path, optional
        Directory to save HTML files.

    Returns
    -------
    dict of str -> go.Figure
        Named figures.
    """
    figures = {}

    # Collect feasible points
    feasible = envelope.feasible_points

    if not feasible:
        # Create empty figures with message
        for name in ['thrust_vs_altitude', 'tsfc_vs_altitude',
                     'thrust_vs_mach', 'tsfc_vs_mach',
                     'speed_vs_condition', 'flow_vs_condition']:
            fig = go.Figure()
            fig.add_annotation(
                text='No feasible points (outside map domain)',
                xref='paper', yref='paper',
                x=0.5, y=0.5, showarrow=False,
                font=dict(size=16),
            )
            fig.update_layout(title=name.replace('_', ' ').title(),
                              template='plotly_white')
            figures[name] = fig
        return figures

    # Extract data
    altitudes = [p.altitude_m for p in feasible]
    machs = [p.mach for p in feasible]
    fn_vals = [p.F_net_N for p in feasible]
    tsfc_vals = [p.TSFC_kg_N_s for p in feasible]
    n_vals = [p.N_rpm for p in feasible]
    w_vals = [p.W_air_kg_s for p in feasible]

    # Thrust vs Altitude (for each Mach)
    fig = go.Figure()
    for m in sorted(set(machs)):
        m_pts = [p for p in feasible if abs(p.mach - m) < 1e-6]
        if m_pts:
            m_pts.sort(key=lambda p: p.altitude_m)
            fig.add_trace(go.Scatter(
                x=[p.altitude_m / 1000.0 for p in m_pts],
                y=[p.F_net_N for p in m_pts],
                mode='lines+markers',
                name=f'M={m}',
            ))
    fig.update_layout(
        title='Net Thrust vs Altitude',
        xaxis_title='Altitude [km]',
        yaxis_title='Net Thrust [N]',
        template='plotly_white',
    )
    figures['thrust_vs_altitude'] = fig

    # TSFC vs Altitude
    fig = go.Figure()
    for m in sorted(set(machs)):
        m_pts = [p for p in feasible if abs(p.mach - m) < 1e-6]
        if m_pts:
            m_pts.sort(key=lambda p: p.altitude_m)
            fig.add_trace(go.Scatter(
                x=[p.altitude_m / 1000.0 for p in m_pts],
                y=[p.TSFC_kg_N_s for p in m_pts],
                mode='lines+markers',
                name=f'M={m}',
            ))
    fig.update_layout(
        title='TSFC vs Altitude',
        xaxis_title='Altitude [km]',
        yaxis_title='TSFC [kg/N·s]',
        template='plotly_white',
    )
    figures['tsfc_vs_altitude'] = fig

    # Thrust vs Mach
    fig = go.Figure()
    for a in sorted(set(altitudes)):
        a_pts = [p for p in feasible if abs(p.altitude_m - a) < 1e-6]
        if a_pts:
            a_pts.sort(key=lambda p: p.mach)
            fig.add_trace(go.Scatter(
                x=[p.mach for p in a_pts],
                y=[p.F_net_N for p in a_pts],
                mode='lines+markers',
                name=f'Alt={a/1000:.0f} km',
            ))
    fig.update_layout(
        title='Net Thrust vs Mach',
        xaxis_title='Mach Number',
        yaxis_title='Net Thrust [N]',
        template='plotly_white',
    )
    figures['thrust_vs_mach'] = fig

    # TSFC vs Mach
    fig = go.Figure()
    for a in sorted(set(altitudes)):
        a_pts = [p for p in feasible if abs(p.altitude_m - a) < 1e-6]
        if a_pts:
            a_pts.sort(key=lambda p: p.mach)
            fig.add_trace(go.Scatter(
                x=[p.mach for p in a_pts],
                y=[p.TSFC_kg_N_s for p in a_pts],
                mode='lines+markers',
                name=f'Alt={a/1000:.0f} km',
            ))
    fig.update_layout(
        title='TSFC vs Mach',
        xaxis_title='Mach Number',
        yaxis_title='TSFC [kg/N·s]',
        template='plotly_white',
    )
    figures['tsfc_vs_mach'] = fig

    # Corrected speed vs condition
    fig = go.Figure()
    fig.add_trace(go.Scatter(
        x=list(range(len(feasible))),
        y=n_vals,
        mode='lines+markers',
        name='Corrected Speed [rpm]',
    ))
    fig.update_layout(
        title='Corrected Shaft Speed vs Operating Condition',
        xaxis_title='Condition Index',
        yaxis_title='Shaft Speed [rpm]',
        template='plotly_white',
    )
    figures['speed_vs_condition'] = fig

    # Corrected mass flow vs condition
    fig = go.Figure()
    fig.add_trace(go.Scatter(
        x=list(range(len(feasible))),
        y=w_vals,
        mode='lines+markers',
        name='Mass Flow [kg/s]',
    ))
    fig.update_layout(
        title='Mass Flow vs Operating Condition',
        xaxis_title='Condition Index',
        yaxis_title='Air Mass Flow [kg/s]',
        template='plotly_white',
    )
    figures['flow_vs_condition'] = fig

    if output_dir:
        output_dir = Path(output_dir)
        output_dir.mkdir(parents=True, exist_ok=True)
        for name, fig in figures.items():
            fig.write_html(str(output_dir / f'{name}.html'))

    return figures


# ---------------------------------------------------------------------------
# Feasibility map
# ---------------------------------------------------------------------------

def plot_feasibility_map(
    envelope: PerformanceEnvelope,
    output_path: Optional[str | Path] = None,
) -> go.Figure:
    """Plot performance-envelope feasibility map (Mach vs Altitude).

    Parameters
    ----------
    envelope : PerformanceEnvelope
        Completed envelope.
    output_path : str or Path, optional

    Returns
    -------
    go.Figure
    """
    # Separate feasible and infeasible
    feas_alt = [p.altitude_m / 1000.0 for p in envelope.feasible_points]
    feas_mach = [p.mach for p in envelope.feasible_points]
    infeas_alt = [p.altitude_m / 1000.0 for p in envelope.infeasible_points]
    infeas_mach = [p.mach for p in envelope.infeasible_points]

    fig = go.Figure()

    if infeas_mach:
        fig.add_trace(go.Scatter(
            x=infeas_mach,
            y=infeas_alt,
            mode='markers',
            marker=dict(symbol='x', color='red', size=10),
            name='Infeasible (outside map)',
        ))
    if feas_mach:
        fig.add_trace(go.Scatter(
            x=feas_mach,
            y=feas_alt,
            mode='markers',
            marker=dict(symbol='circle', color='green', size=12),
            name='Feasible',
        ))

    fig.update_layout(
        title='Performance-Envelope Feasibility Map',
        xaxis_title='Mach Number',
        yaxis_title='Altitude [km]',
        template='plotly_white',
        width=800,
        height=500,
    )

    if output_path:
        fig.write_html(str(output_path))

    return fig


# ---------------------------------------------------------------------------
# pyCycle comparison plot
# ---------------------------------------------------------------------------

def plot_pycycle_comparison(
    comparisons: List[Dict[str, Any]],
    output_path: Optional[str | Path] = None,
) -> go.Figure:
    """Plot PropulsionTwin vs pyCycle comparison.

    Parameters
    ----------
    comparisons : list of dict
        Cross-validation comparison data.
    output_path : str or Path, optional

    Returns
    -------
    go.Figure
    """
    # Extract quantities for comparison
    quantities = ['fn_N', 'tsfc_kg_N_s', 'far', 'w_air_kg_s', 'turb_pr',
                  't2_K', 't3_K', 't4_K', 't5_K', 'p3_Pa', 'p5_Pa']

    cases = []
    pt_vals = []
    pyc_vals = []
    diffs = []

    for comp in comparisons:
        case = comp['case_name']
        for q in quantities:
            if q in comp['propulsiontwin'] and q in comp['pycycle']:
                cases.append(f'{case}\\n{q}')
                pt_vals.append(comp['propulsiontwin'][q])
                pyc_vals.append(comp['pycycle'][q])
                diffs.append(comp['rel_diff_percent'].get(q, 0.0))

    fig = make_subplots(
        rows=2, cols=1,
        subplot_titles=('PropulsionTwin vs pyCycle Values', 'Relative Difference [%]'),
        vertical_spacing=0.1,
    )

    fig.add_trace(
        go.Bar(x=cases, y=pt_vals, name='PropulsionTwin', marker_color='blue'),
        row=1, col=1,
    )
    fig.add_trace(
        go.Bar(x=cases, y=pyc_vals, name='pyCycle', marker_color='red'),
        row=1, col=1,
    )
    fig.add_trace(
        go.Bar(x=cases, y=diffs, name='Diff %', marker_color='green'),
        row=2, col=1,
    )

    fig.update_layout(
        title='pyCycle Cross-Validation Comparison',
        template='plotly_white',
        height=800,
        showlegend=True,
    )
    fig.update_xaxes(tickangle=45)

    if output_path:
        fig.write_html(str(output_path))

    return fig