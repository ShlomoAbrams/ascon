// ascon core module:
module ascon_core(
    input   wire           clk,             // clock
    input   wire           reset_n,         // reset
    input   wire [127:0]   data_in,         // single 128-bit input bus (Nonce, Key, AD, PT, CT)
    input   wire           load,            // load input data
    input   wire           last,            // last data block flag
    input   wire [3:0]     data_length,     // partial block length (0..15 bytes)
    input   wire           ad_empty,        // no associated data flag
    input   wire           decrypt,         // 0: encrypt, 1: decrypt (latched at I_NONCE)
    output  wire [127:0]   data_out,        // ciphertext (encrypt) or plaintext (decrypt)
    output  wire [127:0]   t,               // tag
    output  wire           finish,          // encryption/decryption finished
    output  wire           data_out_valid,  // valid data_out output
    output  wire           ready_for_nonce, // waiting for Nonce
    output  wire           ready_for_key,   // waiting for Key
    output  wire           ready_for_ad,    // waiting for Associated Data
    output  wire           ready_for_pt_ct  // waiting for Plaintext (encrypt) or Ciphertext (decrypt)
);

    // registers:
    reg [319:0] state;
    reg [3:0]   i;            // round counter
    reg [2:0]   sub_step;     // 0..3: sbox 16b chunks, 4: linear layer
    reg         ad_last;      // flag that no more associated data is coming
    reg         decrypt_mode; // 0: encrypt, 1: decrypt

    // wires:
    wire [319:0] state_o;    // linear diffusion output state
    wire [319:0] state_sbox; // quarter-width sbox rotate output
    wire [15:0]  y0_16, y1_16, y2_16, y3_16, y4_16;
    wire [127:0] rate;       // 128-bit rate block (padded if last, else full data_in)
    wire [127:0] rate_xored; // state[127:0] ^ rate (shared 128-bit XOR bank)
    wire [7:0]   round_c;    // round constants


    // round constants (only applied during sub_step 0 on lowest 16 bits):
    assign round_c = (sub_step == 3'd0) ? {~i, i} : 8'b0;
    
    // pad AD/PT/CT if last block, then XOR once with 128-bit rate
    assign rate       = (last) ? pad(data_in, data_length) : data_in;
    assign rate_xored = state[127:0] ^ rate;

    // 16-bit quarter-width constant addition + S-box layer
    ascon_sbox16 u_ascon_sbox16(
        .round_c (round_c),
        .s0_i    (state[15:0]),
        .s1_i    (state[79:64]),
        .s2_i    (state[143:128]),
        .s3_i    (state[207:192]),
        .s4_i    (state[271:256]),
        .y0_o    (y0_16),
        .y1_o    (y1_16),
        .y2_o    (y2_16),
        .y3_o    (y3_16),
        .y4_o    (y4_16)
    );

    // rotate each 64-bit word right by 16 bits while writing the S-box output into the upper 16 bits
    assign state_sbox = {
        y4_16, state[319:272],
        y3_16, state[255:208],
        y2_16, state[191:144],
        y1_16, state[127:80],
        y0_16, state[63:16]
    };

    // 320-bit linear diffusion layer
    ascon_linear u_ascon_linear(
        .state_i (state),
        .state_o (state_o)
    );

    // parameter:
    localparam IV = 64'h00001000808c0001; 

    // finite state machine:
    localparam I_NONCE      = 4'h0; // 1. Load Nonce
    localparam I_KEY        = 4'h1; // 2. Load Key
    localparam I_PERMUTATE  = 4'h2; // 3. 12 rounds permutation + add key
    localparam AD_LOAD      = 4'h3; // 4. Load Associated Data
    localparam AD_PERMUTATE    = 4'h4; // 5. 8 rounds AD permutation + invert state's MSB
    localparam PT_CT_LOAD      = 4'h5; // 6. Load Plaintext / Ciphertext
    localparam PT_CT_PERMUTATE = 4'h6; // 7. 8 rounds PT/CT permutation
    localparam F_KEY           = 4'h7; // 8. Load Key for finalization
    localparam F_PERMUTATE     = 4'h8; // 9. 12 rounds final permutation + output tag

    reg [3:0] fsm;

    //////////////////////////////////
    // encryption / decryption core //
    //////////////////////////////////

    always @(posedge clk or negedge reset_n) begin 
        if (!reset_n) begin
            state        <= 320'b0;
            ad_last      <= 1'b0;
            decrypt_mode <= 1'b0;
            i            <= 4'b0;
            sub_step     <= 3'd0;
            fsm          <= I_NONCE;         
        end
        else begin
            case (fsm)
                /////////////////////////////
                // a. initialization phase //
                /////////////////////////////

                // 1. Load Nonce into state[319:192] and pre-set IV
                I_NONCE: begin
                    if (load) begin
                        state[319:192] <= data_in;  // Nonce placed at S3, S4
                        state[63:0]    <= IV;       // IV placed at S0
                        decrypt_mode   <= decrypt;  // Latch mode (0: encrypt, 1: decrypt)
                        fsm            <= I_KEY;    // load key
                    end
                end

                // 2. Load Key into state[191:64] and begin 12 rounds
                I_KEY: begin
                    if (load) begin
                        state[191:64]  <= data_in;      // Key placed at S1, S2
                        i              <= 4'd0;         // reset counter for permutation *12
                        sub_step       <= 3'd0;
                        fsm            <= I_PERMUTATE;  // start permutation *12
                    end
                end

                // 3. Permutate *12 (5 cycles per round: 4x sbox16, 1x linear)
                I_PERMUTATE: begin
                    if (sub_step < 3'd4) begin
                        state    <= state_sbox;
                        sub_step <= sub_step + 3'd1;
                    end else begin
                        sub_step <= 3'd0;
                        if (i < 4'd11) begin
                            state <= state_o;
                            i     <= i + 1'b1;
                        end else begin
                            // 4. Add key (data_in / buffer still holds Key)
                            state <= state_o ^ {data_in, 192'b0};
                            fsm   <= AD_LOAD;
                        end
                    end
                end

                //////////////////////////////
                // b. associated data phase //
                //////////////////////////////

                // 1. add associated data
                AD_LOAD: begin
                    if (ad_empty) begin
                        state[319] <= ~state[319]; // invert state's MSB (NIST SP 800-232 domain separation)
                        fsm <= PT_CT_LOAD;         // go to plaintext/ciphertext loading phase
                    end
                    else if (load) begin
                        i              <= 4'd4; // reset round counter to 4 for 8 rounds
                        sub_step       <= 3'd0;
                        ad_last        <= last; // Store ad_last so core remembers during permutation
                        fsm            <= AD_PERMUTATE; 
                        state[127:0]   <= rate_xored; // add ad to state
                    end
                end

                // 2. permutate *8 (5 cycles per round)
                AD_PERMUTATE: begin
                    if (sub_step < 3'd4) begin
                        state    <= state_sbox;
                        sub_step <= sub_step + 3'd1;
                    end else begin
                        sub_step <= 3'd0;
                        if (i < 4'd11) begin
                            state <= state_o;
                            i     <= i + 1'b1;
                        end else if (ad_last) begin
                            state <= {~state_o[319], state_o[318:0]}; // invert MSB of state
                            fsm   <= PT_CT_LOAD;
                        end else begin
                            state <= state_o;
                            fsm   <= AD_LOAD; // middle block
                        end
                    end
                end

                // 3. inverted state's MSB (done in the last block of permutation)

                ///////////////////////////////////
                // c. plaintext/ciphertext phase //
                ///////////////////////////////////

                // 1. add plaintext (encrypt) or ciphertext (decrypt)
                PT_CT_LOAD: begin
                    if (load) begin
                        if (decrypt_mode)
                            state[127:0] <= last ? last_ct(data_in, rate_xored, data_length) : data_in;
                        else
                            state[127:0] <= rate_xored;
                        if (last) begin // last block: pad, wait for key
                            fsm           <= F_KEY;
                        end
                        else begin      // middle block: 16 bytes
                            i        <= 4'd4; // reset round counter to 4 for 8 rounds
                            sub_step <= 3'd0;
                            fsm      <= PT_CT_PERMUTATE;
                        end           
                    end
                end

                // 2. permutate *8 (5 cycles per round)
                PT_CT_PERMUTATE: begin
                    if (sub_step < 3'd4) begin
                        state    <= state_sbox;
                        sub_step <= sub_step + 3'd1;
                    end else begin
                        sub_step <= 3'd0;
                        if (i < 4'd11) begin
                            state <= state_o;
                            i     <= i + 1'b1;
                        end else begin
                            state <= state_o;
                            fsm   <= PT_CT_LOAD;
                        end
                    end
                end

                ///////////////////////////
                // d. finalization phase //
                ///////////////////////////

                // 1. Wait for host to re-load Key into buffer, then XOR into capacity
                F_KEY: begin
                    if (load) begin
                        state[255:128] <= state[255:128] ^ data_in; // add key for finalization stage
                        i              <= 4'd0;                     // reset counter to 0 for finalization stage
                        sub_step       <= 3'd0;
                        fsm            <= F_PERMUTATE;              // go to finalization stage
                    end
                end

                // 2. permutate *12 (5 cycles per round)
                F_PERMUTATE: begin
                    if (sub_step < 3'd4) begin
                        state    <= state_sbox;
                        sub_step <= sub_step + 3'd1;
                    end else begin
                        sub_step <= 3'd0;
                        if (i < 4'd11) begin
                            state <= state_o;
                            i     <= i + 1'b1;
                        end else begin
                            // 3. Tag ready (data_in / buffer still holds Key)
                            state <= state_o ^ {data_in, 192'b0};
                            fsm   <= I_NONCE;
                        end
                    end
                end

                default: fsm <= I_NONCE;
            endcase
        end
    end

    // Output assignments
    assign data_out       = (last) ? truncate(rate_xored, data_length) : rate_xored;
    assign data_out_valid = (fsm == PT_CT_LOAD) && load;
    assign t = state[319:192];
    assign finish = (fsm == F_PERMUTATE) && (i == 4'd11) && (sub_step == 3'd4);

    // Guided Status Flags
    assign ready_for_nonce = (fsm == I_NONCE);
    assign ready_for_key   = (fsm == I_KEY) || (fsm == F_KEY);
    assign ready_for_ad    = (fsm == AD_LOAD);
    assign ready_for_pt_ct = (fsm == PT_CT_LOAD);

    // Helper function: truncates data according to length (clears trailing bits)
    function [127:0] truncate;
        input [127:0] data;
        input [3:0]   length; // 0 to 15 bytes
        integer j;
        begin
            for (j = 0; j < 16; j = j + 1) begin
                truncate[8*j +: 8] = (j[3:0] < length) ? data[8*j +: 8] : 8'h00;
            end
        end
    endfunction

    // Helper function: pads data by retaining length bytes, inserting 0x01 at boundary, and zeroing the rest
    function [127:0] pad;
        input [127:0] data;
        input [3:0]   length; // 0 to 15 bytes
        integer j;
        begin
            for (j = 0; j < 16; j = j + 1) begin
                if (j[3:0] < length)
                    pad[8*j +: 8] = data[8*j +: 8];
                else if (j[3:0] == length)
                    pad[8*j +: 8] = 8'h01;
                else
                    pad[8*j +: 8] = 8'h00;
            end
        end
    endfunction

    // Helper function: for last decrypt block, stitch CT bytes (< length) with padded rate_xored (>= length)
    function [127:0] last_ct;
        input [127:0] ct;
        input [127:0] padded_rate;
        input [3:0]   length; // 0 to 15 bytes
        integer j;
        begin
            for (j = 0; j < 16; j = j + 1) begin
                last_ct[8*j +: 8] = (j[3:0] < length) ? ct[8*j +: 8] : padded_rate[8*j +: 8];
            end
        end
    endfunction

endmodule