"""
================================================================================
Bus Functional Model (BFM) for Tiny Tapeout Ascon-AEAD128
================================================================================
Encapsulates clock generation, asynchronous reset sequencing, and atomic
pin packing/sampling for the 24-pin Tiny Tapeout interface:
- ui_in[7:0]   : Write Data Bus
- uo_out[7:0]  : Read Data / Status Bus
- uio_in[7:0]  : Control Bus {unused, write_raw, read_tag, bank, addr[3:0]}
"""

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import RisingEdge, FallingEdge, Timer


class AsconBFM:
    """
    Bus Functional Model for the Ascon-128 Tiny Tapeout module.
    Provides low-level pin driving, clock domain timing, and atomic bus access.
    """
    def __init__(self, dut):
        self.dut = dut
        self.clock_period_ns = 20.0  # 50 MHz default clock
        self._clock_started = False

        # Initialize input pins to safe default states
        self.dut.ui_in.value = 0
        self.dut.uio_in.value = 0
        self.dut.ena.value = 1
        self.dut.rst_n.value = 1

    def start_clock(self, period_ns: float = 20.0):
        """Starts the 50 MHz system clock generator."""
        if not self._clock_started:
            self.clock_period_ns = period_ns
            cocotb.start_soon(Clock(self.dut.clk, period_ns, units="ns").start())
            self._clock_started = True

    async def reset(self, cycles: int = 5):
        """Asserts asynchronous active-low reset for the specified clock cycles."""
        self.dut.rst_n.value = 0
        self.dut.ui_in.value = 0
        self.dut.uio_in.value = 0
        self.dut.ena.value = 1
        for _ in range(cycles):
            await RisingEdge(self.dut.clk)
        await FallingEdge(self.dut.clk)
        self.dut.rst_n.value = 1
        await RisingEdge(self.dut.clk)

    async def wait_clk(self):
        """Waits for the next rising edge of the system clock."""
        await RisingEdge(self.dut.clk)

    async def wait_clk_falling(self):
        """Waits for the next falling edge of the system clock."""
        await FallingEdge(self.dut.clk)

    def pack_uio(self, addr: int, bank: int = 0, read_tag: int = 0, write_raw: int = 0) -> int:
        """
        Packs control signals into uio_in[7:0]:
        - [3:0] : byte_addr (0..15)
        - [4]   : bank (0: Buffer, 1: Control)
        - [5]   : read_tag (1: Read 128-bit Authentication Tag)
        - [6]   : write_raw (Active-high write strobe)
        - [7]   : unused (0)
        """
        val = (
            (addr & 0x0F) |
            ((bank & 1) << 4) |
            ((read_tag & 1) << 5) |
            ((write_raw & 1) << 6)
        )
        return val

    async def pulse_write(self, addr: int, data: int, bank: int = 0):
        """
        Drives data on ui_in, sets address and asserts write_raw.
        Holds for 2 clock cycles to satisfy the internal 2-FF write synchronizer,
        then de-asserts write_raw.
        """
        data_byte = data & 0xFF
        await FallingEdge(self.dut.clk)
        self.dut.ui_in.value = data_byte
        self.dut.uio_in.value = self.pack_uio(addr=addr, bank=bank, read_tag=0, write_raw=1)

        # Hold write_raw high across 2 rising clock edges for 2-FF synchronizer
        await RisingEdge(self.dut.clk)
        await RisingEdge(self.dut.clk)

        # De-assert write_raw
        await FallingEdge(self.dut.clk)
        self.dut.uio_in.value = self.pack_uio(addr=addr, bank=bank, read_tag=0, write_raw=0)
        await RisingEdge(self.dut.clk)

    async def read_byte(self, addr: int, bank: int = 0, read_tag: int = 0) -> int:
        """
        Sets address, bank, and read_tag mux selects, waits for combinational
        read propagation, and samples uo_out.
        """
        await FallingEdge(self.dut.clk)
        self.dut.uio_in.value = self.pack_uio(addr=addr, bank=bank, read_tag=read_tag, write_raw=0)
        await Timer(1, units="ns")  # Allow combinational mux settle
        val = int(self.dut.uo_out.value)
        return val & 0xFF

    def sample_status(self) -> int:
        """Instantaneously samples the uo_out bus (assuming bank=1, addr=0 set)."""
        return int(self.dut.uo_out.value) & 0xFF

