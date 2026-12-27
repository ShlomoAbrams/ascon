"""
================================================================================
Comprehensive Cocotb Test Suite for Ascon-128 AEAD Accelerator
================================================================================
Executes automated functional verification across:
1. Power-on reset and buffer loopback sanity test
2. Official NIST SP 800-232 Golden Test Vector (8B AD, 5B PT)
3. Empty Associated Data corner case (ad_empty=1)
4. Zero-length Plaintext corner case (MAC generation only)
5. Exact block boundary stress tests (8B and 16B blocks)
6. Randomized multi-packet verification suite with Scoreboard & Coverage reports
"""

import os
import random
import cocotb
from cocotb.triggers import Timer

try:
    from .ascon_env import AsconEnv
except (ImportError, ValueError):
    from ascon_env import AsconEnv


# ==============================================================================
# TEST 1: Sanity & Bus Loopback Test
# ==============================================================================
@cocotb.test()
async def test_sanity(dut):
    """Verifies power-on reset, status register, and 128-bit buffer read/write integrity."""
    env = AsconEnv(dut)
    await env.start()
    await env.reset()

    dut._log.info("--- [TEST 1] Power-On Status & Buffer Loopback Sanity ---")

    # 1. Check Power-On Status (Must be ready_for_nonce = 1)
    status = await env.driver.read_status()
    dut._log.info(f"Power-on status: 0x{status:02X}")
    assert (status & 0x01) == 0x01, f"Expected ready_for_nonce (bit 0), got 0x{status:02X}"

    # 2. Check 128-bit Shared Buffer Loopback
    test_pattern = bytes([0x20 + i for i in range(16)])
    await env.driver.write_buffer(test_pattern)
    read_back = await env.driver.read_buffer()

    assert read_back == test_pattern, (
        f"Buffer loopback mismatch! Wrote {test_pattern.hex()}, read {read_back.hex()}"
    )
    dut._log.info("[PASS] Test 1: Buffer loopback and power-on status verified.")


# ==============================================================================
# TEST 2: Official NIST SP 800-232 Golden Test Vector
# ==============================================================================
@cocotb.test()
async def test_nist_golden_vector(dut):
    """Verifies encryption against official NIST SP 800-232 golden vector (8B AD, 5B PT)."""
    env = AsconEnv(dut)
    await env.start()
    await env.reset()

    dut._log.info("--- [TEST 2] NIST SP 800-232 Golden Vector (8B AD, 5B PT) ---")

    key   = bytes.fromhex("000102030405060708090a0b0c0d0e0f")
    nonce = bytes.fromhex("000102030405060708090a0b0c0d0e0f")
    ad    = bytes.fromhex("a0a1a2a3a4a5a6a7")
    pt    = bytes.fromhex("b0b1b2b3b4")

    await env.encrypt_and_verify(
        name="NIST Golden Vector",
        key=key,
        nonce=nonce,
        ad=ad,
        pt=pt,
        skip_ad=False
    )
    dut._log.info("[PASS] Test 2: NIST golden test vector matched 100%.")


# ==============================================================================
# TEST 3: Empty Associated Data (ad_empty = 1)
# ==============================================================================
@cocotb.test()
async def test_empty_ad(dut):
    """Verifies encryption when Associated Data is absent (ad_empty=1)."""
    env = AsconEnv(dut)
    await env.start()
    await env.reset()

    dut._log.info("--- [TEST 3] Empty Associated Data (ad_empty=1) ---")

    key   = bytes.fromhex("202122232425262728292a2b2c2d2e2f")
    nonce = bytes.fromhex("303132333435363738393a3b3c3d3e3f")
    ad    = b""
    pt    = bytes.fromhex("c0c1c2c3c4c5c6c7")

    await env.encrypt_and_verify(
        name="Empty AD Packet",
        key=key,
        nonce=nonce,
        ad=ad,
        pt=pt,
        skip_ad=True
    )
    dut._log.info("[PASS] Test 3: Empty Associated Data path verified.")


# ==============================================================================
# TEST 4: Zero-Length Plaintext (MAC / Authentication Only)
# ==============================================================================
@cocotb.test()
async def test_zero_length_plaintext(dut):
    """Verifies authentication tag generation when Plaintext length is 0 bytes."""
    env = AsconEnv(dut)
    await env.start()
    await env.reset()

    dut._log.info("--- [TEST 4] Zero-Length Plaintext (MAC Only) ---")

    key   = bytes.fromhex("404142434445464748494a4b4c4d4e4f")
    nonce = bytes.fromhex("505152535455565758595a5b5c5d5e5f")
    ad    = bytes.fromhex("d0d1d2d3d4d5d6d7d8d9dadbdcdddedf")
    pt    = b""

    await env.encrypt_and_verify(
        name="Zero-Length PT",
        key=key,
        nonce=nonce,
        ad=ad,
        pt=pt,
        skip_ad=False
    )
    dut._log.info("[PASS] Test 4: Zero-length Plaintext MAC verified.")


# ==============================================================================
# TEST 5: Exact Block Boundary Tests (8-Byte and 16-Byte Blocks)
# ==============================================================================
@cocotb.test()
async def test_block_boundaries(dut):
    """Verifies padding behavior at exact 8-byte and 16-byte block boundaries."""
    env = AsconEnv(dut)
    await env.start()
    await env.reset()

    dut._log.info("--- [TEST 5] Block Boundaries (8B and 16B full blocks) ---")

    key   = bytes.fromhex("606162636465666768696a6b6c6d6e6f")
    nonce = bytes.fromhex("707172737475767778797a7b7c7d7e7f")

    # Case A: Exactly 16 bytes AD and 16 bytes PT
    ad_16b = bytes([0x80 + i for i in range(16)])
    pt_16b = bytes([0x90 + i for i in range(16)])
    await env.encrypt_and_verify(
        name="16B Full Blocks",
        key=key,
        nonce=nonce,
        ad=ad_16b,
        pt=pt_16b,
        skip_ad=False
    )

    # Case B: Exactly 8 bytes AD and 8 bytes PT
    ad_8b = bytes([0xA0 + i for i in range(8)])
    pt_8b = bytes([0xB0 + i for i in range(8)])
    await env.encrypt_and_verify(
        name="8B Half Blocks",
        key=key,
        nonce=nonce,
        ad=ad_8b,
        pt=pt_8b,
        skip_ad=False
    )
    dut._log.info("[PASS] Test 5: Exact block boundaries verified.")


# ==============================================================================
# TEST 6: Randomized Multi-Packet Verification with Coverage Report
# ==============================================================================
@cocotb.test()
async def test_random_packets(dut):
    """Streams 15 randomized packets with varying lengths, reporting Scoreboard & Coverage."""
    env = AsconEnv(dut)
    await env.start()
    await env.reset()

    dut._log.info("--- [TEST 6] Randomized Multi-Packet Stress Verification ---")
    random.seed(0xABCD1234)

    for pkt_idx in range(15):
        key   = os.urandom(16)
        nonce = os.urandom(16)

        # Vary lengths: 0 to 16 bytes
        ad_len = random.choice([0, 1, 4, 8, 12, 16])
        pt_len = random.choice([0, 1, 3, 5, 8, 11, 16])

        ad = os.urandom(ad_len) if ad_len > 0 else b""
        pt = os.urandom(pt_len) if pt_len > 0 else b""
        skip_ad = (ad_len == 0)

        await env.encrypt_and_verify(
            name=f"Random Packet #{pkt_idx+1} (AD={ad_len}B, PT={pt_len}B)",
            key=key,
            nonce=nonce,
            ad=ad,
            pt=pt,
            skip_ad=skip_ad
        )

    # Final reports
    env.scoreboard.report()
    if env.coverage:
        env.coverage.report()

    dut._log.info("[PASS] Test 6: All 15 randomized packets passed with 100% data fidelity.")

