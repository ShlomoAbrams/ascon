"""
================================================================================
Verification Environment for Ascon-128 AEAD Accelerator
================================================================================
Aggregates the BFM, Driver, Monitor, Scoreboard, and Coverage into a single
unified testbench handle, mirroring standard UVM environment architecture.
"""

import cocotb
try:
    from .ascon_bfm import AsconBFM
    from .ascon_driver import AsconDriver
    from .ascon_monitor import AsconMonitor
    from .ascon_scoreboard import AsconScoreboard
    from .ascon_coverage import AsconCoverage
except (ImportError, ValueError):
    from ascon_bfm import AsconBFM
    from ascon_driver import AsconDriver
    from ascon_monitor import AsconMonitor
    from ascon_scoreboard import AsconScoreboard
    from ascon_coverage import AsconCoverage


class AsconEnv:
    """
    Standard Cocotb verification environment for Ascon-128 accelerator.
    Connects active driver and passive monitor to scoreboard and coverage collector.
    """
    def __init__(self, dut, enable_coverage: bool = True):
        self.dut = dut
        self.bfm = AsconBFM(dut)
        self.driver = AsconDriver(self.bfm)
        self.monitor = AsconMonitor(dut)
        self.scoreboard = AsconScoreboard(dut._log)
        self.coverage = AsconCoverage(dut._log) if enable_coverage else None

        # Wire passive monitor callbacks to coverage collector
        if self.coverage:
            self.monitor.add_state_callback(self.coverage.sample_fsm)

    async def start(self, clock_period_ns: float = 20.0):
        """Starts system clock and launches background monitoring coroutines."""
        self.bfm.start_clock(period_ns=clock_period_ns)
        cocotb.start_soon(self.monitor.run())

    async def reset(self, cycles: int = 5):
        """Asserts asynchronous hardware reset and re-establishes clean bus state."""
        await self.bfm.reset(cycles=cycles)

    @staticmethod
    def _split_blocks(data: bytes) -> list[tuple[bytes, bool]]:
        """
        Splits arbitrary-length data into 16-byte non-final blocks (is_last=False)
        followed by a final 0..15-byte block (is_last=True), matching the hardware's
        4-bit data_length (0..15) NIST SP 800-232 padding protocol.
        """
        blocks: list[tuple[bytes, bool]] = []
        offset = 0
        while len(data) - offset >= 16:
            blocks.append((data[offset : offset + 16], False))
            offset += 16
        blocks.append((data[offset:], True))
        return blocks

    async def encrypt_and_verify(self, name: str, key: bytes, nonce: bytes, ad: bytes, pt: bytes, skip_ad: bool = False):
        """
        Executes a complete end-to-end AEAD encryption transaction:
        1. Drives Nonce, Key, AD (any length), and PT (any length) through AsconDriver.
        2. Predicts golden expected results using AsconScoreboard (NIST SP 800-232 model).
        3. Waits for hardware completion flags and reads actual Ciphertext and Tag.
        4. Verifies byte-for-byte fidelity with the Scoreboard.
        5. Samples functional coverage.
        """
        # Step 1: Compute golden expected results
        expected_ct, expected_tag = self.scoreboard.predict(key=key, nonce=nonce, ad=ad, pt=pt)

        # Step 2: Drive Nonce & Key
        await self.driver.load_nonce(nonce)
        await self.driver.load_key(key)

        # Step 3: Absorb Associated Data (supports empty, partial, exact 16B, and multi-block AD)
        should_skip = skip_ad or (len(ad) == 0)
        if should_skip:
            await self.driver.absorb_ad(ad=b"", is_last=True, skip_ad=True)
        else:
            for ad_blk, is_last in self._split_blocks(ad):
                await self.driver.absorb_ad(ad=ad_blk, is_last=is_last, skip_ad=False)

        # Step 4: Encrypt Plaintext & collect Ciphertext blocks (supports 0B, partial, exact 16B, and multi-block PT)
        actual_ct_buf = bytearray()
        for pt_blk, is_last in self._split_blocks(pt):
            await self.driver.encrypt_pt(pt=pt_blk, is_last=is_last)
            if len(pt_blk) > 0:
                await self.driver.wait_status_bit(0x10)  # ct_ready
                ct_full = await self.driver.read_buffer()
                actual_ct_buf.extend(ct_full[:len(pt_blk)])
        actual_ct = bytes(actual_ct_buf)

        # Step 5: Wait for Finalization and read Authentication Tag
        await self.driver.wait_status_bit(0x20)  # finish_reg
        actual_tag = await self.driver.read_tag()

        # Step 6: Verify in Scoreboard
        self.scoreboard.verify_transaction(
            name=name,
            actual_ct=actual_ct,
            expected_ct=expected_ct,
            actual_tag=actual_tag,
            expected_tag=expected_tag
        )

        # Step 7: Sample coverage
        if self.coverage:
            self.coverage.sample_packet(ad_len=len(ad), pt_len=len(pt))

