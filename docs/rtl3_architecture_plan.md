# RTL3 Plan: Zero-Buffer Byte-Streaming + Word-Folded Diffusion NIST SP 800-232 Ascon-AEAD128

## 1. Objective & Paper Contribution ("Chidush")
Solve the two physical-design bottlenecks proven in `rtl2/` (where `ascon_linear` + the 128-bit host buffer blocked Sky130 `2×2` routing and prevented GF180 `1×2`):
1. **Eliminate the 320-bit global linear-diffusion spiderweb** via **Word-Folded Diffusion (`ascon_linear64`)** — 5× fewer `xor3` cells, 0 extra flip-flops.
2. **Eliminate the 128-bit host `buffer`, 16:1 byte muxes, 128-bit `pad()`/`truncate()`, and 128-bit `rate_xored`** via a **Zero-Buffer Byte-Streaming Datapath** — hitting Ascon's theoretical **~340-FF floor** (`320` state + ~20 control FFs).

**Targets:**
- **Sky130A (50 MHz):** **`2×2` (4 tiles)** (~`25–30k µm²` cell area)
- **GF180MCU (25 MHz):** **`1×2` (2 tiles)** (~`55–65k µm²` cell area)
- **Speed:** **9 cycles/round** ($p^8 = 72$, $p^{12} = 108$) — **14.2× faster** than bit-serial (`1×2` Pranav), while keeping a **full autonomous NIST SP 800-232 AEAD-128** core (Encrypt + Decrypt + hardware `tag_valid`) and an **asynchronous 2-FF synchronized host interface**.

---

## 2. Core Datapath Architecture (`ascon/rtl3/`)

### A. Single 320-Bit State Register (Theoretical Minimum)
- `reg [319:0] state = {S4, S3, S2, S1, S0}`
  - `S0 = state[63:0]`, `S1 = state[127:64]` (128-bit rate)
  - `S2 = state[191:128]`, `S3 = state[255:192]`, `S4 = state[319:256]` (192-bit capacity)
- **Removed completely:** `reg [127:0] buffer`, `reg [127:0] k`, `pad()`, `truncate()`, and all 128-bit XOR banks.

### B. 9-Cycle Permutation Round (`sub_step` = `0..8`)
1. **Cycles `0..3` — Quarter-Width Constant Addition + S-Box (`ascon_sbox16`):**
   - Reuse proven `ascon_sbox16` from `rtl2/` (16 parallel 5-bit S-boxes).
   - `round_c = (sub_step == 0) ? {~i, i} : 8'b0;`
   - Each cycle rotates all five 64-bit words right by 16 bits, inserting `y0_16..y4_16` into the top 16 bits. After 4 cycles, all 320 bits are aligned.
2. **Cycles `4..8` — Word-Folded Linear Diffusion (`ascon_linear64`):**
   - **One** shared 64-bit diffusion unit reads ONLY `S0 = state[63:0]` with `sel = sub_step - 4` (`0..4`):
     - `sel=0`: `S0 ^ ROR(S0,19) ^ ROR(S0,28)`
     - `sel=1`: `S0 ^ ROR(S0,61) ^ ROR(S0,39)`
     - `sel=2`: `S0 ^ ROR(S0, 1) ^ ROR(S0, 6)`
     - `sel=3`: `S0 ^ ROR(S0,10) ^ ROR(S0,17)`
     - `sel=4`: `S0 ^ ROR(S0, 7) ^ ROR(S0,41)`
   - Each cycle rotates the 5 words vertically:
     ```verilog
     state <= {lin_word_o, state[319:64]};
     ```
   - After 5 cycles (`sub_step = 4..8`), `{S4', S3', S2', S1', S0'}` returns to exact word alignment with **0 extra flip-flops** and **5× fewer `xor3` gates**.
   - On the final cycle of `AD_PERMUTATE` when `ad_last == 1`, flip `lin_word_o[63]` directly (NIST SP 800-232 `S4[63]` domain separation).

### C. Zero-Buffer Byte-Streaming Absorption, Padding & Key XOR
All host I/O operates **8 bits at a time** using an internal 4-bit counter `byte_cnt` (`0..15`):
- **Nonce load (`I_NONCE`, 16 byte writes):** Preload `S0 <= IV`; shift each `ui_in[7:0]` into `state[319:192]` (`{ui_in, state[319:200]}`).
- **Key load (`I_KEY`, 16 byte writes):** Shift each `ui_in[7:0]` into `state[191:64]` (`{ui_in, state[191:72]}`), then start $p^{12}$.
- **Post-Init Key XOR (`I_KEY_POST`, 16 byte writes):** XOR each `ui_in[7:0]` with `state[199:192]` while rotating `state[319:192]` right by 8 bits (`{state[199:192] ^ ui_in, state[319:200]}`).
- **AD / PT / CT byte absorption (`AD_LOAD` / `PT_LOAD`):**
  - `xored_byte = state[7:0] ^ ui_in;`
  - Encrypt (`decrypt==0`) or AD: `new_byte = xored_byte;`
  - Decrypt (`decrypt==1`) during PT: `new_byte = ui_in;`
  - Rotate rate right by 8 bits: `state[127:0] <= {new_byte, state[127:8]};`
  - Latch `out_byte <= xored_byte;` (host reads `CT`/`PT` byte live on `uo_out[7:0]`!).
  - When `byte_cnt == 15` (full 16-byte block complete): automatically run $p^8$!
- **Autonomous `0x01` Padding (`PAD_SHIFT`, 0..15 clock cycles):**
  - When host asserts `END_LAST` after $L \in 0..15$ bytes (`byte_cnt == L`):
    - First cycle: `state[127:0] <= {state[7:0] ^ 8'h01, state[127:8]}`
    - Remaining $15 - L$ cycles: rotate `state[127:0] <= {state[7:0], state[127:8]}` until `byte_cnt == 15` (100% aligned, **0 padding muxes!**).
- **Finalization Key XORs (`F_KEY_PRE` & `F_KEY_POST`, 16 byte writes each):**
  - `F_KEY_PRE`: rotate-XOR 16 Key bytes into `state[255:128]`, then run $p^{12}$.
  - `F_KEY_POST`: rotate-XOR 16 Key bytes into `state[319:192]`:
    - **Encrypt mode:** each resulting `tag_byte = state[199:192] ^ ui_in` is latched into `out_byte` for the host to read live!
    - **Decrypt mode:** host then streams 16 `T_rx` bytes (`TAG_VERIFY`), accumulating `tag_mismatch |= (state[199:192] != ui_in)` across 16 bytes (1-FF constant-time tag check, 0 tag leakage!).

---

## 3. Pinout & Host Protocol (`tt_um_ascon`)
Fits inside Tiny Tapeout's standard pins with room to spare:
- `ui_in[7:0]`: 8-bit streaming data input
- `uo_out[7:0]`: 8-bit output (`out_byte` or `status_byte`)
- `uio_in[2:0]`: `cmd[2:0]`
  - `3'd0`: `STREAM_BYTE` (feed next byte of Nonce/Key/AD/PT/CT/Tag)
  - `3'd1`: `END_LAST` (terminate partial AD or PT/CT block & auto-pad `0x01`)
  - `3'd2`: `AD_EMPTY` (skip AD phase & apply `S4[63]` domain separation)
  - `3'd3`: `START_ENC` (reset FSM for new Encryption packet)
  - `3'd4`: `START_DEC` (reset FSM for new Decryption packet)
- `uio_in[4]`: `read_status` (`0` = read `out_byte`, `1` = read `status_byte`)
- `uio_in[6]`: `write_raw` (2-FF synchronized command/byte strobe)

---

## 4. Implementation & Verification Milestones

1. **Step 1 — Write `ascon/rtl3/`:**
   - `ascon_round.v` (`ascon_sbox16` + `ascon_linear64`)
   - `ascon_core.v` (unified 1-`PERMUTATE`-state FSM + byte-streaming state machine + `PAD_SHIFT`)
   - `tt_um_ascon.v` (2-FF synchronizer + 8-bit streaming wrapper)
2. **Step 2 — Exhaustive Verification:**
   - Run **all 1,089/1,089 NIST SP 800-232 KATs** for **Encryption** AND **Decryption** (0 byte errors) + tampered-tag negative tests via `iverilog`/`vvp`.
3. **Step 3 — Physical ASIC & FPGA Benchmarking:**
   - Create `tt-ascon3-sky` (`2×2` target, 50 MHz) and `tt-ascon3-gf` (`1×2` target, 25 MHz) → verify **0 DRC, 0 LVS, precheck PASS, GL sim PASS**.
   - Synthesize on **Artix-7 (Vivado)** and **MAX 10 (Quartus)** to complete the **4-architecture × 4-technology Pareto frontier** (`Akiva Modular`, `rtl`, `rtl2`, `rtl3` × `Artix-7`, `MAX 10`, `Sky130A`, `GF180MCU`).
4. **Step 4 — Write MOCAST 2027 4-Page IEEE Paper:**
   - Present the complete physical-design story: why modular & half-folded parallel designs hit Sky130 routing congestion, and how `rtl3`'s word-folded diffusion + zero-buffer streaming breaks both the Sky130 `2×2` and GF180 `1×2` walls while staying **14.2× faster** than bit-serial!
