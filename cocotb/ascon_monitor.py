"""
================================================================================
Passive Monitor for Tiny Tapeout Ascon-128 AEAD Accelerator
================================================================================
Passively observes core execution on rising clock edges:
- Detects Ciphertext validity (`ct_valid`) and samples 128-bit ciphertext
- Detects Finalization (`finish`) and samples 128-bit authentication tag
- Dispatches observed transactions to registered Scoreboard and Coverage callbacks
"""

from typing import Callable, List, Optional
import cocotb
from cocotb.triggers import RisingEdge


class AsconMonitor:
    """
    Passive Monitor for Ascon-128 hardware accelerator.
    Runs concurrently with simulation, observing internal core handshakes and output registers.
    """
    def __init__(self, dut):
        self.dut = dut
        self.ct_callbacks: List[Callable[[bytes], None]] = []
        self.tag_callbacks: List[Callable[[bytes], None]] = []
        self.state_callbacks: List[Callable[[int], None]] = []

    def add_ct_callback(self, cb: Callable[[bytes], None]):
        """Registers a callback invoked when a valid Ciphertext block is produced."""
        self.ct_callbacks.append(cb)

    def add_tag_callback(self, cb: Callable[[bytes], None]):
        """Registers a callback invoked when the 128-bit Authentication Tag is finalized."""
        self.tag_callbacks.append(cb)

    def add_state_callback(self, cb: Callable[[int], None]):
        """Registers a callback invoked on FSM state transitions."""
        self.state_callbacks.append(cb)

    async def run(self):
        """Main passive monitoring loop synchronized to rising clock edges."""
        last_fsm = -1

        while True:
            await RisingEdge(self.dut.clk)

            # Skip monitoring if asynchronous reset is active
            if int(self.dut.rst_n.value) == 0:
                last_fsm = -1
                continue

            # 1. Monitor FSM State Transitions
            try:
                core = getattr(self.dut, 'u_ascon_core', getattr(self.dut, 'u_encryption', None))
                if core is not None:
                    current_fsm = int(core.fsm.value)
                    if current_fsm != last_fsm:
                        last_fsm = current_fsm
                        for cb in self.state_callbacks:
                            cb(current_fsm)
            except AttributeError:
                pass

            # 2. Monitor Ciphertext Valid Strobe
            try:
                core = getattr(self.dut, 'u_ascon_core', getattr(self.dut, 'u_encryption', None))
                if core is not None:
                    ct_valid = int(core.ct_valid.value)
                    if ct_valid == 1:
                        ct_int = int(core.ct.value)
                        ct_bytes = ct_int.to_bytes(16, byteorder='big')
                        for cb in self.ct_callbacks:
                            cb(ct_bytes)
            except AttributeError:
                pass

            # 3. Monitor Finish / Tag Ready Strobe
            try:
                core = getattr(self.dut, 'u_ascon_core', getattr(self.dut, 'u_encryption', None))
                if core is not None:
                    finish = int(core.finish.value)
                    if finish == 1:
                        tag_int = int(core.t.value)
                        tag_bytes = tag_int.to_bytes(16, byteorder='big')
                        for cb in self.tag_callbacks:
                            cb(tag_bytes)
            except AttributeError:
                pass

