# Option A: Unified NIST SP 800-232 AEAD-128 (Encrypt + Decrypt + Hardware `tag_valid`)

**Goal:** Add full NIST SP 800-232 authenticated decryption and constant-time hardware tag verification to `ascon/rtl/` (and `ascon/rtl2/`) with **0 extra pins**, **0 extra 128-bit buffers**, and **~5% area overhead**, while keeping encryption 100% backward-compatible.

---

## 1. Control & Status Register Map (`bank=1, addr=0x0` → `0x10`)

No pin changes! Uses the currently unused `bit[7]` (write) and `bit[6]` (read):

| Register | Bit(s) | Signal | Behavior |
| :--- | :---: | :--- | :--- |
| **Control (`0x10` W)** | `bit[0]` | `load` | 1-cycle load strobe (unchanged) |
| | `bit[1]` | `last` | Last block of AD/PT/CT (unchanged) |
| | `bit[5:2]` | `data_length` | Partial block length `0..15` bytes (unchanged) |
| | `bit[6]` | `ad_empty` | Skip AD phase (unchanged) |
| | **`bit[7]`** | **`decrypt`** | **`0` = Encrypt, `1` = Decrypt** (latched when `I_NONCE` starts with `load=1`) |
| **Status (`0x10` R)** | `bit[5:0]` | existing flags | `finish_reg, ct_ready, ready_for_pt, ready_for_ad, ready_for_key, ready_for_nonce` |
| | **`bit[6]`** | **`tag_valid`** | **`finish_reg && (t == buffer)`** — constant-time 128-bit hardware tag match |
| | `bit[7]` | `0` | Unused |

*(Optional 2-pass `no_out` mode: if you also want Pass-1 output suppression, set `ui_in[1]` (`last`) during `I_NONCE` as `no_out` — when `decrypt && no_out`, gate `buffer <= ct` and `ct_ready <= 0` during Pass 1.)*

---

## 2. Changes in `ascon_core.v` (~25 lines)

1. **Add 1 input port:** `input wire decrypt` (latched internally as `reg decrypt_mode` during `I_NONCE` when `load == 1`, or driven directly from `tt_um_ascon`).
2. **Add 1 helper function `dec_last_state(state_rate, ct_in, length)`:**
   ```verilog
   function [127:0] dec_last_state;
       input [127:0] s_rate;
       input [127:0] c_in;
       input [3:0]   length;
       integer j;
       begin
           for (j = 0; j < 16; j = j + 1) begin
               if (j[3:0] < length)
                   dec_last_state[8*j +: 8] = c_in[8*j +: 8];            // replace with CT byte
               else if (j[3:0] == length)
                   dec_last_state[8*j +: 8] = s_rate[8*j +: 8] ^ 8'h01;  // XOR NIST 0x01 pad
               else
                   dec_last_state[8*j +: 8] = s_rate[8*j +: 8];          // keep unchanged
           end
       end
   endfunction
   ```
3. **Update `PT_LOAD` state assignment (the ONLY algorithmic change!):**
   ```verilog
   PT_LOAD: begin
       if (load) begin
           if (decrypt_mode)
               state[127:0] <= last ? dec_last_state(state[127:0], data_in, data_length) : data_in;
           else
               state[127:0] <= rate_xored;
           // ... existing last / middle-block transition unchanged ...
       end
   end
   ```
4. **Everything else is 100% unchanged:**
   - `I_NONCE`, `I_KEY`, `I_PERMUTATE`, `AD_LOAD`, `AD_PERMUTATE`, `PT_PERMUTATE`, `F_PERMUTATE`
   - `assign ct = (last) ? truncate(rate_xored, data_length) : rate_xored;` (produces `PT` in decrypt mode!)

---

## 3. Changes in `tt_um_ascon.v` (~10 lines)

1. **Add `reg decrypt;`:** Latch `decrypt <= ui_in[7]` when writing `0x10` with `ui_in[0] && ready_for_nonce` (start of packet).
2. **Pass `.decrypt(decrypt)`** to `u_ascon_core`.
3. **Constant-time hardware tag check:**
   ```verilog
   wire tag_valid = finish_reg && (t == buffer);
   ```
4. **Expose `tag_valid` on status `bit[6]`:**
   ```verilog
   rdata = {1'b0, tag_valid, finish_reg, ct_ready, ready_for_pt, ready_for_ad, ready_for_key, ready_for_nonce};
   ```
5. **Gate `read_tag` in decrypt mode (optional hardening):**
   ```verilog
   wire [127:0] ct_or_tag = read_tag ? (decrypt ? 128'b0 : t) : buffer;
   ```
   *(Prevents leaking computed `T_calc` on output pins during decryption.)*

---

## 4. Host Decryption Sequence

1. Wait `ready_for_nonce` → write `Nonce` to `0x00..0x0F` → write `0x81` (`decrypt=1, load=1`) to `0x10`.
2. Wait `ready_for_key` → write `Key` to `0x00..0x0F` → write `0x01` to `0x10`.
3. Send `AD` blocks (or `ad_empty`) — identical to encryption.
4. For each `CT` block: wait `ready_for_pt` → write `CT` block → trigger `load` (+ `last`/`data_length`) → wait `ct_ready` → read decrypted `PT` block into **untrusted RAM scratch buffer**.
5. Wait `finish_reg` (`bit[5] == 1`) → write received 128-bit tag `T_rx` into `buffer` (`0x00..0x0F`).
6. Read status register `0x10`:
   - **`bit[6] == 1` (`tag_valid`):** Accept decrypted `PT`!
   - **`bit[6] == 0`:** Wipe scratch buffer and reject packet!

---

## 5. Verification Plan

1. **1,089/1,089 NIST SP 800-232 KATs (Encryption):** Confirm zero regression.
2. **1,089/1,089 NIST SP 800-232 KATs (Decryption — Positive):** Feed KAT `(K, N, AD, CT, T)` → verify exact `PT` match AND `tag_valid == 1`.
3. **Negative Tests (Tampered Tag, CT, AD, Nonce):** Flip 1 bit in `T_rx`, `CT`, `AD`, or `N` → verify `tag_valid == 0` every time.
4. **Synthesis / PnR check:** Re-run Sky130 (`3x2`) and GF180 (`3x2`) to verify ~5% area overhead and 0 DRC/LVS.

---

# Option B: Replay-Proof 1-Block Hardware-Buffered Zero-Output Decryption

**Goal:** Guarantee in hardware that **zero unverified plaintext bytes can ever leave `uo_out`** (and with **no Pass-2 replay attack window!**) for single-block messages (≤ 16 bytes), matching Akiva's `basic` decryption security model.

## 1. Core Idea
Instead of overwriting `buffer` with `T_rx` after reading `PT` out, add **one dedicated 128-bit holding register `pt_hold[127:0]`** inside `tt_um_ascon.v`:
- During decryption (`decrypt == 1`), the chip captures the decrypted plaintext block into **`pt_hold`** (NOT `buffer`) and **keeps `uo_out` gated to `8'h00`** until `tag_valid == 1`.
- After `finish_reg == 1`, the host writes the received tag `T_rx` into `buffer[127:0]` (`0x00..0x0F`).
- Hardware evaluates constant-time `tag_valid = finish_reg && (t == buffer)`:
  - If **`tag_valid == 1`**: Reading `0x00..0x0F` (or a dedicated read mode) returns **`pt_hold[byte_addr*8 +: 8]`**!
  - If **`tag_valid == 0`**: Reading `pt_hold` returns **`8'h00`** — not a single bit of unverified plaintext ever leaves the chip!

## 2. Changes Relative to Option A

1. **`ascon_core.v`:** **100% identical to Option A** (same `decrypt` input, `dec_last_state()`, and `PT_LOAD` mux).
2. **`tt_um_ascon.v` (~15 extra lines + 128 FFs):**
   - Add `reg [127:0] pt_hold;` and `reg tag_checked_ok;` (cleared on new `I_NONCE` or reset).
   - On `ct_valid`:
     ```verilog
     if (ct_valid) begin
         if (decrypt) begin
             pt_hold <= ct;      // hold decrypted PT privately inside chip
         end else begin
             buffer   <= ct;     // encrypt mode: capture CT into buffer as usual
             ct_ready <= 1'b1;
         end
     end
     ```
   - Latch verification result (or gate read mux directly on `tag_valid = finish_reg && (t == buffer)`):
     ```verilog
     // In decrypt mode, read_tag=1 (0x20..0x2F) reads verified plaintext ONLY when tag_valid=1!
     // (0x00..0x0F stays writable/readable as buffer for T_rx; T_calc is never exposed.)
     wire [127:0] read_vec = read_tag
         ? (decrypt ? (tag_valid ? pt_hold : 128'b0) : t)
         : buffer;
     ```
   - Clear `pt_hold <= 128'b0` on reset and whenever a new `I_NONCE` starts (prevents stale plaintext leakage).

## 3. Host Decryption Sequence (Option B — 1-Block ≤ 16 Bytes)

1. Wait `ready_for_nonce` → write `Nonce` to `0x00..0x0F` → write `0x81` (`decrypt=1, load=1`) to `0x10`.
2. Wait `ready_for_key` → write `Key` to `0x00..0x0F` → write `0x01` to `0x10`.
3. Send `AD` blocks (any number of AD blocks supported!) — identical to encryption.
4. Send the single `CT` block (`last=1`, `data_length=0..15`) → chip decrypts into private `pt_hold` and starts finalization automatically.
5. Wait `finish_reg` (`bit[5] == 1`) → write received 128-bit tag `T_rx` into `buffer` (`0x00..0x0F`).
6. Read status `0x10`:
   - **`bit[6] == 1` (`tag_valid`):** Read verified `PT` from `0x20..0x2F` (`read_tag=1`).
   - **`bit[6] == 0`:** `0x20..0x2F` returns all `0x00`; reject packet.

---

## Option A vs. Option B Summary

| Feature | **Option A (Single-Pass + `tag_valid`)** | **Option B (`pt_hold` Buffered)** |
| :--- | :--- | :--- |
| **Max message length** | **Unlimited (multi-block)** | 1 block (≤ 16 bytes; unlimited AD) |
| **Extra flip-flops** | **~1–2 FFs** (~5% area) | **+129 FFs** (+~15–20% area) |
| **Zero unverified output on pins?** | Host-enforced (or 2-pass w/ Trusted Replay) | **100% hardware-enforced, replay-proof** |
| **Extra pins needed** | **0** | **0** |
| **Best for** | General MCU co-processor (arbitrary payloads) | High-assurance short IoT/CAN/sensor frames |

---

# Measured Physical-Design Results & VLSI Routing Insight

## 1. Exactly What Hardware Was Added for Decryption (No Hardware `tag_valid`)
Moving from encryption-only to unified **NIST SP 800-232 Encrypt + Decrypt** added only a tiny amount of logic:
1. **2 Flip-Flops:**
   - `reg decrypt` in `tt_um_ascon.v` (latches `ui_in[7]` on `I_NONCE`)
   - `reg decrypt_mode` in `ascon_core.v` (holds mode throughout the packet)
2. **One 128-Bit 2:1 Mux (`last_ct`) in `PT_CT_LOAD`:**
   - Selects between `data_in` (raw ciphertext bytes `< data_length`, or all 16 bytes when `last == 0`) and `rate_xored` (`state[127:0] ^ rate`, which already holds `state[L] ^ 0x01` and untouched `state[L+1..15]`).
   - Reuses the existing `pad()`, `rate_xored` (single 128-bit XOR bank), and `j < data_length` comparator (shared with `truncate()`).
3. **New Routing / Wiring Paths:**
   - A **128-bit bypass bus** fanning out `buffer[127:0]` (`data_in`) directly to the `state[127:0]` input mux (in addition to its existing path into `pad()`).
   - High-fanout control nets (`decrypt_mode` and the 16 byte-select signals `j < data_length`) routed across all 128 bits of `state[127:0]`.

## 2. Measured Apples-to-Apples ASIC Overhead (Same NIST SP 800-232 RTL & LibreLane Flow)

### GF180MCU — `tt-ascon-gf` (`rtl/`, `3×2` = 6 tiles, 25 MHz)
| Metric | **Encrypt-Only (`5ec2ebb`)** | **Encrypt + Decrypt (`3e654bf`)** | Exact Delta |
| :--- | :---: | :---: | :---: |
| **Cell Area** | 142,071 µm² | **142,989 µm²** | **`+918 µm²` (`+0.65%`)** |
| **Utilization** | 47.26% | **47.46%** | `+0.20%` |
| **Total Wire Length** | 617,491 µm | **773,174 µm** | **`+155,683 µm` (`+25.2%`)** |
| **Total Vias** | 65,334 | **74,071** | **`+8,737` (`+13.4%`)** |
| **GDS / Precheck / GL Sim** | ✅ PASS | ✅ **PASS** | — |

### Sky130A — `tt-ascon2-sky` (`rtl2/`, `3×2` = 6 tiles, 50 MHz)
| Metric | **Encrypt-Only (`af8259c`)** | **Encrypt + Decrypt (`14c4ecd`)** | Exact Delta |
| :--- | :---: | :---: | :---: |
| **Cell Area** | 51,892 µm² | **54,905 µm²** | **`+3,013 µm²` (`+5.8%`)** |
| **Utilization** | 54.80% | **58.14%** | `+3.34%` |
| **Total Wire Length** | 290,646 µm | **338,819 µm** | **`+48,173 µm` (`+16.6%`)** |
| **Total Vias** | 46,762 | **53,626** | **`+6,864` (`+14.7%`)** |
| **GDS / Precheck / GL Sim** | ✅ PASS | ✅ **PASS** | — |

## 3. Key VLSI Insight: Routing Overhead Dominates Cell-Area Overhead
- **Why `+0.65%` cell area caused `+25.2%` more wire length:**
  - Standard-cell area barely changes because Yosys/ABC folds 2:1 muxes into compound standard cells (`MUX2`/`AOI`/`OAI`) and shares the `j < data_length` comparator.
  - However, **routing congestion scales with bus width and fanout, not just gate count**: fanning `buffer[127:0]` out to a second 128-bit destination (`last_ct` → `state[127:0]`) forces 128 extra parallel nets across the busy 320-bit permutation core, causing longer detours and extra `Metal1 ↔ Metal2 ↔ Metal3` via jumps.
- **Dramatic experimental proof (128-bit `tag_valid` comparator):**
  - When we briefly included a 128-bit parallel hardware comparator (`wire tag_valid = finish_reg && (t == buffer);`), GF180 cell area grew by only **`+1.7%`** (`146,080 µm²`, `49.0%` util), yet wiring `t` (`state[319:192]`) across the die to `buffer[127:0]` exploded detailed routing to **92,488 DRT violations** and timed out at 6 hours on both Sky130 and GF180.
  - Removing that 128-bit cross-die bus immediately restored clean **0-DRC / 0-LVS / 100% precheck PASS**!
- **Architectural takeaway (motivates `rtl3/`):** In wide-state lightweight ciphers on 5-metal open-source ASIC flows, **wide parallel buses (128-bit/320-bit) are the true physical bottleneck**, not flip-flop or gate count—directly motivating `rtl3/`'s 8-bit byte-streaming interface and 64-bit word-folded diffusion.


