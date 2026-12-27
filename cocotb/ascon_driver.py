"""
================================================================================
Active Driver for Tiny Tapeout Ascon-AEAD128 
================================================================================
Translates high-level cryptographic transactions (Nonce, Key, AD, PT)
into hardware bus cycles via the AsconBFM.
"""

from typing import Iterable, Optional
try:
    from .ascon_bfm import AsconBFM
except (ImportError, ValueError):
    from ascon_bfm import AsconBFM


class AsconDriver:
    """
    Active Driver for Ascon-128 hardware accelerator.
    Drives Nonce, Key, Associated Data, and Plaintext into the core,
    manages the 2-FF write synchronizer protocol, and polls status flags.
    """
    def __init__(self, bfm: AsconBFM):
        self.bfm = bfm

    async def write_byte(self, addr: int, data: int, bank: int = 0):
        """Writes a single byte into the shared buffer (bank=0) or control register (bank=1)."""
        await self.bfm.pulse_write(addr=addr, data=data, bank=bank)

    async def read_byte(self, addr: int, bank: int = 0, read_tag: int = 0) -> int:
        """Reads a single byte from the shared buffer, status register, or core state tag."""
        return await self.bfm.read_byte(addr=addr, bank=bank, read_tag=read_tag)

    async def read_status(self) -> int:
        """Reads the Status Register (bank=1, addr=0)."""
        return await self.read_byte(addr=0, bank=1, read_tag=0)

    async def wait_status_bit(self, mask: int, timeout_cycles: int = 1000) -> int:
        """
        Polls the status register until (status & mask) != 0.
        Raises TimeoutError if the condition is not met within timeout_cycles.
        """
        for _ in range(timeout_cycles):
            status = await self.read_status()
            if status & mask:
                return status
            await self.bfm.wait_clk()
        raise TimeoutError(f"Timeout waiting for status mask 0x{mask:02X} after {timeout_cycles} cycles.")

    async def write_buffer(self, block_16b: bytes | bytearray):
        """Writes 16 bytes into the shared 128-bit buffer (0x00=MSB to 0x0F=LSB)."""
        data = bytes(block_16b).ljust(16, b'\x00')
        for i in range(16):
            await self.write_byte(addr=i, data=data[i], bank=0)

    async def read_buffer(self) -> bytes:
        """Reads 16 bytes from the shared 128-bit buffer (0x00=MSB to 0x0F=LSB)."""
        buf = []
        for i in range(16):
            b = await self.read_byte(addr=i, bank=0, read_tag=0)
            buf.append(b)
        return bytes(buf)

    async def read_tag(self) -> bytes:
        """Reads 16 bytes of the 128-bit Authentication Tag directly from core state (read_tag=1)."""
        tag = []
        for i in range(16):
            b = await self.read_byte(addr=i, bank=0, read_tag=1)
            tag.append(b)
        return bytes(tag)

    # --- High-Level Cryptographic Step Coroutines ---

    async def load_nonce(self, nonce: bytes):
        """Loads 16-byte Nonce and triggers initial loading."""
        await self.wait_status_bit(0x01)  # ready_for_nonce
        await self.write_buffer(nonce)
        await self.write_byte(addr=0, data=0x01, bank=1)  # load = 1

    async def load_key(self, key: bytes):
        """Loads 16-byte Key and triggers 12-round initialization permutation."""
        await self.wait_status_bit(0x02)  # ready_for_key
        await self.write_buffer(key)
        await self.write_byte(addr=0, data=0x01, bank=1)  # load = 1 (triggers 12 init rounds)

    async def absorb_ad(self, ad: bytes, is_last: bool = True, skip_ad: bool = False):
        """
        Absorbs an Associated Data block (up to 16 bytes).
        If skip_ad is True, asserts ad_empty flag (0x40).
        """
        await self.wait_status_bit(0x04)  # ready_for_ad
        if skip_ad:
            # ad_empty = 1 (bit 6)
            await self.write_byte(addr=0, data=0x40, bank=1)
        else:
            length = len(ad)
            padded_block = ad.ljust(16, b'\x00')
            await self.write_buffer(padded_block)
            # ctrl = {ad_empty=0, data_length=length[3:0], last=is_last, load=1}
            ctrl = ((length & 0x0F) << 2) | ((1 if is_last else 0) << 1) | 0x01
            await self.write_byte(addr=0, data=ctrl, bank=1)

    async def encrypt_pt(self, pt: bytes, is_last: bool = True):
        """
        Loads a Plaintext block (up to 16 bytes) and triggers encryption permutation.
        """
        await self.wait_status_bit(0x08)  # ready_for_pt
        length = len(pt)
        padded_block = pt.ljust(16, b'\x00')
        await self.write_buffer(padded_block)
        # ctrl = {data_length=length[3:0], last=is_last, load=1}
        ctrl = ((length & 0x0F) << 2) | ((1 if is_last else 0) << 1) | 0x01
        await self.write_byte(addr=0, data=ctrl, bank=1)

