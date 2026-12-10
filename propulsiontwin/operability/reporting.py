"""Human-readable operability reporting."""

from __future__ import annotations

from typing import Dict, List

from .envelope import OperabilityEnvelope


def format_operability_summary(envelope: OperabilityEnvelope) -> str:
    """One-line-per-condition summary of the envelope."""
    lines = [
        'Phase 12 Operability Envelope Summary',
        '=' * 52,
        f"design: W_air={envelope.design.W_air_kg_s:.3f} kg/s, "
        f"N={envelope.design.N_design_rpm:.0f} rpm, "
        f"Fn={envelope.design.F_net_N:.1f} N",
        f"grid: {len(envelope.altitudes_m)} altitudes x "
        f"{len(envelope.machs)} machs x {len(envelope.throttles)} throttles "
        f"= {envelope.n_points} points",
        f"feasible: {envelope.n_feasible}, "
        f"infeasible: {envelope.n_infeasible}",
        '',
        'Max feasible thrust by flight condition:',
    ]
    by_condition: Dict[tuple, List] = {}
    for p in envelope.points:
        if not p.feasible:
            continue
        by_condition.setdefault((p.altitude_m, p.mach), []).append(p)
    for (alt, mach) in sorted(by_condition):
        pts = by_condition[(alt, mach)]
        max_p = max(pts, key=lambda x: x.result.F_net_N)
        ths = [x.throttle for x in pts]
        lines.append(
            f"  alt={alt:7.0f} m, M={mach:4.1f}: "
            f"max Fn={max_p.result.F_net_N:9.1f} N "
            f"(throttle {min(ths):.2f}-{max(ths):.2f}, best at {max_p.throttle:.2f})"
        )
    lines.append('')
    lines.append(
        'Surge/choke margins: NOT certified - the map has no explicit '
        'surge line or choke boundary.'
    )
    return '\n'.join(lines)


def format_constraint_report(report) -> str:
    """Format a single ConstraintReport."""
    lines = [
        f"constraints all_ok={report.all_ok}",
        f"violated ({len(report.violated)}): "
        f"{', '.join(report.violated) if report.violated else 'none'}",
        f"margin_available: {report.margin_available}",
    ]
    return '\n'.join(lines)
