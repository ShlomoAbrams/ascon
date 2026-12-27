"""
================================================================================
Python Test Runner for Ascon-128 Cocotb Verification Suite
================================================================================
Supports Cocotb 2.0+ runner API across Icarus Verilog, ModelSim, and QuestaSim.
Usage:
  python ascon_run_sim.py
  SIM=modelsim python ascon_run_sim.py
  TESTCASE=test_nist_golden_vector python ascon_run_sim.py
"""

import os
from pathlib import Path


def run_ascon_tests():
    try:
        from cocotb_tools.runner import get_runner
    except ImportError:
        try:
            from cocotb.runner import get_runner
        except ImportError:
            print("[ERROR] cocotb / cocotb_tools is not installed in this Python environment.")
            print("Install it with: pip install cocotb pytest")
            return

    sim = os.getenv("SIM", "icarus")
    proj_dir = Path(__file__).resolve().parent
    rtl_dir = proj_dir.parent / "rtl"

    sources = [
        rtl_dir / "ascon_round.v",
        rtl_dir / "ascon_core.v",
        rtl_dir / "tt_um_ascon.v",
        proj_dir / "tb.v",
    ]

    print(f"Building Ascon-128 simulation with simulator: {sim}...")
    runner = get_runner(sim)
    runner.build(
        sources=sources,
        hdl_toplevel="tb",
        always=True,
    )

    testcase = os.getenv("TESTCASE", None)
    print(f"Running Ascon-128 Cocotb test suite (filter: {testcase})...")
    runner.test(
        hdl_toplevel="tb",
        test_module="ascon_tests",
        testcase=testcase,
    )


if __name__ == "__main__":
    run_ascon_tests()

