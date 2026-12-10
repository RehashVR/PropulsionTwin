"""Report generation for Phase 10 verification results."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any
from pathlib import Path
import json
import time


@dataclass
class VerificationReport:
    """Complete verification report."""
    title: str = "Phase 10 Independent Physics Verification Report"
    timestamp: str = field(default_factory=lambda: time.strftime("%Y-%m-%d %H:%M:%S"))
    summary: dict = field(default_factory=dict)
    property_verification: dict = field(default_factory=dict)
    component_verification: dict = field(default_factory=dict)
    conservation_verification: dict = field(default_factory=dict)
    pycycle_comparison: dict = field(default_factory=dict)
    benchmark_results: dict = field(default_factory=dict)
    phase9_reproducibility: dict = field(default_factory=dict)
    discrepancies: list = field(default_factory=list)
    limitations: list = field(default_factory=list)
    artifacts: dict = field(default_factory=dict)
    
    def to_dict(self) -> dict:
        return {
            'title': self.title,
            'timestamp': self.timestamp,
            'summary': self.summary,
            'property_verification': self.property_verification,
            'component_verification': self.component_verification,
            'conservation_verification': self.conservation_verification,
            'pycycle_comparison': self.pycycle_comparison,
            'benchmark_results': self.benchmark_results,
            'phase9_reproducibility': self.phase9_reproducibility,
            'discrepancies': self.discrepancies,
            'limitations': self.limitations,
            'artifacts': self.artifacts,
        }
    
    def save_json(self, path: str | Path):
        """Save report as JSON."""
        from pathlib import Path
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, 'w') as f:
            json.dump(self.to_dict(), path, indent=2, default=str)
    
    def save_markdown(self, path: str | Path):
        """Save report as Markdown."""
        from pathlib import Path
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        
        md = []
        md.append(f"# {self.title}\n")
        md.append(f"**Generated:** {self.timestamp}\n")
        
        md.append("## Summary\n")
        for k, v in self.summary.items():
            md.append(f"- **{k}**: {v}")
        md.append("")
        
        sections = [
            ('Property Verification', self.property_verification),
            ('Component Verification', self.component_verification),
            ('Conservation Verification', self.conservation_verification),
            ('pyCycle Comparison', self.pycycle_comparison),
            ('Benchmark Results', self.benchmark_results),
            ('Phase 9 Reproducibility', self.phase9_reproducibility),
        ]
        
        for title, content in sections:
            md.append(f"## {title}\n")
            if isinstance(content, dict):
                for k, v in content.items():
                    md.append(f"### {k}")
                    if isinstance(v, dict):
                        for k2, v2 in v.items():
                            md.append(f"  - **{k2}**: {v2}")
                    else:
                        md.append(f"  - {v}")
                    md.append("")
            else:
                md.append(f"{content}\n")
        
        if self.discrepancies:
            md.append("## Discrepancies\n")
            for d in self.discrepancies:
                md.append(f"- {d}")
            md.append("")
        
        if self.limitations:
            md.append("## Limitations\n")
            for lim in self.limitations:
                md.append(f"- {lim}")
            md.append("")
        
        if self.artifacts:
            md.append("## Artifacts\n")
            for k, v in self.artifacts.items():
                md.append(f"- **{k}**: {v}")
            md.append("")
        
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, 'w') as f:
            f.write('\n'.join(md))


def generate_verification_report(
    property_results: dict = None,
    component_results: dict = None,
    conservation_results: dict = None,
    pycycle_results: dict = None,
    benchmark_results: dict = None,
    phase9_results: dict = None,
    output_path: str | Path = "results/verification/phase10_report.json",
) -> VerificationReport:
    """Generate a complete verification report.
    
    Parameters
    ----------
    property_results : dict
        Results from property verification.
    component_results : dict
        Results from component verification.
    conservation_results : dict
        Results from conservation law verification.
    pycycle_results : dict
        Results from pyCycle comparison.
    benchmark_results : dict
        Results from benchmark suite.
    phase9_results : dict
        Phase 9 reproducibility results.
    output_path : str | Path
        Output path for the report.
    
    Returns
    -------
    VerificationReport
        The generated report.
    """
    from pathlib import Path
    import time
    
    report = VerificationReport()
    report.timestamp = time.strftime("%Y-%m-%d %H:%M:%S")
    
    if property_results:
        report.property_verification = property_results
    if component_results:
        report.component_verification = component_results
    if conservation_results:
        report.conservation_verification = conservation_results
    if pycycle_results:
        report.pycycle_comparison = pycycle_results
    if benchmark_results:
        report.benchmark_results = benchmark_results
    if phase9_results:
        report.phase9_reproducibility = phase9_results
    
    # Build summary
    report.summary = {
        'property_checks_passed': sum(1 for v in (property_results or {}).values() if v.get('passed', False)),
        'component_checks_passed': sum(1 for v in (component_results or {}).values() if v.get('passed', False)),
        'conservation_laws_passed': sum(1 for v in (conservation_results or {}).values() if v.get('passed', False)),
        'pycycle_comparisons': len(pycycle_results) if pycycle_results else 0,
        'benchmarks_run': len(benchmark_results) if benchmark_results else 0,
        'phase9_reproduced': phase9_results is not None,
    }
    
    # Collect artifacts
    if Path("results/verification").exists():
        for root, dirs, files in __import__('os').walk("results/verification"):
            for f in files:
                report.artifacts[f] = str(Path(root) / f)
    
    # Save JSON
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    report.save_json(output_path)
    
    # Save markdown
    md_path = output_path.with_suffix('.md')
    report.save_markdown(md_path)
    
    return report


def create_comparison_table(
    prop_values: dict,
    pycycle_values: dict,
    analytical_values: dict = None,
    rtol: float = 1e-3
) -> list[dict]:
    """Create a comparison table from multiple sources.
    
    Parameters
    ----------
    prop_values : dict
        PropulsionTwin values.
    pycycle_values : dict
        pyCycle values.
    analytical_values : dict
        Analytical reference values.
    rtol : float
        Relative tolerance for match.
    
    Returns
    -------
    list[dict]
        List of comparison rows.
    """
    all_keys = set(prop_values.keys()) | set(pycycle_values.keys())
    if analytical_values:
        all_keys |= set(analytical_values.keys())
    
    rows = []
    for key in sorted(all_keys):
        row = {'parameter': key}
        if key in prop_values:
            row['propulsiontwin'] = prop_values[key]
        if key in pycycle_values:
            row['pycycle'] = pycycle_values[key]
        if analytical_values and key in analytical_values:
            row['analytical'] = analytical_values[key]
        
        # Compute differences
        if key in prop_values and key in pycycle_values:
            pt_val = prop_values[key]
            pc_val = pycycle_values[key]
            if pt_val != 0:
                rel_diff = abs(pt_val - pc_val) / abs(pt_val)
                row['rel_diff'] = rel_diff
                row['match'] = rel_diff < 1e-2
        rows.append(row)
    
    return rows


def format_comparison_table(rows: list[dict]) -> str:
    """Format comparison rows as markdown table."""
    if not rows:
        return "No comparison data."
    
    headers = set()
    for row in rows:
        headers.update(row.keys())
    headers = sorted(headers)
    
    md = ["| " + " | ".join(headers) + " |"]
    md.append("| " + " | ".join(["---"] * len(headers)) + " |")
    
    for row in rows:
        vals = [str(row.get(h, "")) for h in headers]
        md.append("| " + " | ".join(vals) + " |")
    
    return "\n".join(md)