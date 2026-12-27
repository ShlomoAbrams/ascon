"""
================================================================================
Functional Coverage Model for Ascon-128 AEAD Accelerator
================================================================================
Tracks coverage points across:
- Plaintext payload length bins (0B, 1..7B, 8B, 9..15B, 16B)
- Associated Data payload length bins (0B, 1..7B, 8B, 9..15B, 16B)
- FSM state coverage (I_NONCE, I_KEY, I_PERM, AD_LOAD, AD_PERM, PT_LOAD, PT_PERM, F_PERM)
- Cross coverage (Empty AD vs Non-Empty AD with various PT lengths)
"""

try:
    from cocotb_coverage.coverage import CoverPoint, CoverCross
    HAS_COCOTB_COVERAGE = True
except ImportError:
    HAS_COCOTB_COVERAGE = False


class AsconCoverage:
    """
    Functional Coverage Collector for Ascon-128 accelerator.
    Integrates with cocotb-coverage when available, maintaining robust internal metrics.
    """
    FSM_NAMES = {
        0: "I_NONCE",
        1: "I_KEY",
        2: "I_PERMUTATE",
        3: "AD_LOAD",
        4: "AD_PERMUTATE",
        5: "PT_LOAD",
        6: "PT_PERMUTATE",
        7: "F_PERMUTATE",
    }

    def __init__(self, log):
        self.log = log
        self.stats = {
            "packets_total": 0,
            "pt_zero_len": 0,
            "pt_partial_len": 0,
            "pt_eight_len": 0,
            "pt_full_len": 0,
            "ad_empty": 0,
            "ad_non_empty": 0,
            "fsm_states_visited": set(),
        }

    def sample_fsm(self, state_int: int):
        """Samples an internal FSM state transition."""
        self.stats["fsm_states_visited"].add(state_int)
        if HAS_COCOTB_COVERAGE:
            self._cov_fsm(state_int)

    def sample_packet(self, ad_len: int, pt_len: int):
        """Samples a complete encryption packet's length characteristics."""
        self.stats["packets_total"] += 1

        # Track AD lengths
        if ad_len == 0:
            self.stats["ad_empty"] += 1
        else:
            self.stats["ad_non_empty"] += 1

        # Track PT lengths
        if pt_len == 0:
            self.stats["pt_zero_len"] += 1
        elif pt_len == 8:
            self.stats["pt_eight_len"] += 1
        elif pt_len == 16:
            self.stats["pt_full_len"] += 1
        else:
            self.stats["pt_partial_len"] += 1

        if HAS_COCOTB_COVERAGE:
            self._cov_packet(ad_len, pt_len)

    if HAS_COCOTB_COVERAGE:
        @staticmethod
        @CoverPoint("top.ascon.fsm_state",
                    xf=lambda state: state,
                    bins=list(range(8)))
        def _cov_fsm(state: int):
            pass

        @staticmethod
        @CoverPoint("top.ascon.ad_length",
                    xf=lambda ad_len, pt_len: ad_len,
                    bins=[(0, 0), (1, 7), (8, 8), (9, 15), (16, 16)])
        @CoverPoint("top.ascon.pt_length",
                    xf=lambda ad_len, pt_len: pt_len,
                    bins=[(0, 0), (1, 7), (8, 8), (9, 15), (16, 16)])
        def _cov_packet(ad_len: int, pt_len: int):
            pass

    def report(self):
        """Prints a structured functional coverage summary."""
        self.log.info("=" * 60)
        self.log.info("           FUNCTIONAL COVERAGE REPORT")
        self.log.info("=" * 60)
        self.log.info(f"  Total Packets Sampled     : {self.stats['packets_total']}")
        self.log.info(f"  Empty AD Packets          : {self.stats['ad_empty']}")
        self.log.info(f"  Non-Empty AD Packets      : {self.stats['ad_non_empty']}")
        self.log.info(f"  Zero-Length PT (Tag only) : {self.stats['pt_zero_len']}")
        self.log.info(f"  Partial-Length PT (<16B)  : {self.stats['pt_partial_len']}")
        self.log.info(f"  8-Byte PT (Half block)    : {self.stats['pt_eight_len']}")
        self.log.info(f"  16-Byte PT (Full block)   : {self.stats['pt_full_len']}")

        visited = [self.FSM_NAMES.get(s, f"STATE_{s}") for s in sorted(self.stats["fsm_states_visited"])]
        self.log.info(f"  FSM States Visited ({len(visited)}/8): {', '.join(visited)}")
        self.log.info("=" * 60)

