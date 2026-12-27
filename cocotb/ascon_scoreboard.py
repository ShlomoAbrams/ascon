"""
================================================================================
Scoreboard and Golden Reference Verifier for Ascon-128 AEAD Accelerator
================================================================================
Uses the official NIST SP 800-232 reference model (ascon.py) to predict
the golden Ciphertext and Authentication Tag, and compares against the DUT.
"""

from typing import Optional
try:
    from .ascon import ascon_encrypt
except (ImportError, ValueError):
    from ascon import ascon_encrypt


class AsconScoreboard:
    """
    Scoreboard for Ascon-128 verification.
    Validates hardware Ciphertext and Authentication Tag against golden NIST predictions.
    """
    def __init__(self, log):
        self.log = log
        self.matches = 0
        self.mismatches = 0
        self.packets_verified = 0

    def predict(self, key: bytes, nonce: bytes, ad: bytes, pt: bytes) -> tuple[bytes, bytes]:
        """
        Uses official NIST SP 800-232 golden software model to predict expected
        Ciphertext and Authentication Tag.
        """
        result = ascon_encrypt(
            key=key,
            nonce=nonce,
            associateddata=ad,
            plaintext=pt,
            variant="Ascon-AEAD128"
        )
        expected_ct = result[:len(pt)]
        expected_tag = result[len(pt):]
        return expected_ct, expected_tag

    def verify_transaction(self, name: str, actual_ct: bytes, expected_ct: bytes, actual_tag: bytes, expected_tag: bytes):
        """Compares observed hardware results against golden expected results."""
        self.packets_verified += 1
        ct_match = (actual_ct == expected_ct)
        tag_match = (actual_tag == expected_tag)

        if ct_match and tag_match:
            self.matches += 1
            self.log.info(
                f"[SCBD PASS] {name} | CT matched ({len(actual_ct)}B): {actual_ct.hex()} | "
                f"Tag matched (16B): {actual_tag.hex()}"
            )
        else:
            self.mismatches += 1
            err_msgs = [f"[SCBD MISMATCH] Failure in {name}!"]
            if not ct_match:
                err_msgs.append(f"  CT Expected: {expected_ct.hex()}")
                err_msgs.append(f"  CT Actual:   {actual_ct.hex()}")
            if not tag_match:
                err_msgs.append(f"  Tag Expected: {expected_tag.hex()}")
                err_msgs.append(f"  Tag Actual:   {actual_tag.hex()}")
            full_err = "\n".join(err_msgs)
            self.log.error(full_err)
            raise AssertionError(full_err)

    def report(self):
        """Prints a comprehensive verification scoreboard summary."""
        self.log.info("=" * 60)
        self.log.info("           ASCON-128 SCOREBOARD SUMMARY")
        self.log.info("=" * 60)
        self.log.info(f"  Total Packets Verified : {self.packets_verified}")
        self.log.info(f"  Total Matches (PASS)   : {self.matches}")
        self.log.info(f"  Total Mismatches (FAIL): {self.mismatches}")
        self.log.info("=" * 60)

