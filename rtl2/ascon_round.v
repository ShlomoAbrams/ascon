// 16-bit quarter-width Ascon constant addition + substitution layer:
module ascon_sbox16 (
    input  wire [7:0]   round_c,
    input  wire [15:0]  s0_i,
    input  wire [15:0]  s1_i,
    input  wire [15:0]  s2_i,
    input  wire [15:0]  s3_i,
    input  wire [15:0]  s4_i,
    output wire [15:0]  y0_o,
    output wire [15:0]  y1_o,
    output wire [15:0]  y2_o,
    output wire [15:0]  y3_o,
    output wire [15:0]  y4_o
);
    wire [15:0] s2_c;
    wire [15:0] x0, x1, x2, x3, x4;
    wire [15:0] t0, t1, t2, t3, t4;

    // 1. Constant addition layer (only active on lowest 16-bit chunk when round_c != 0)
    assign s2_c = s2_i ^ {8'b0, round_c};

    // 2. Substitution layer (16 parallel 5-bit S-boxes)
    assign x0 = s0_i ^ s4_i;
    assign x1 = s1_i;
    assign x2 = s2_c ^ s1_i;
    assign x3 = s3_i;
    assign x4 = s4_i ^ s3_i;

    assign t0 = x0 ^ (~x1 & x2);
    assign t1 = x1 ^ (~x2 & x3);
    assign t2 = x2 ^ (~x3 & x4);
    assign t3 = x3 ^ (~x4 & x0);
    assign t4 = x4 ^ (~x0 & x1);

    assign y0_o = t0 ^ t4;
    assign y1_o = t0 ^ t1;
    assign y2_o = ~t2;
    assign y3_o = t3 ^ t2;
    assign y4_o = t4;
endmodule

// 320-bit Ascon linear diffusion layer:
module ascon_linear (
    input  wire [319:0] state_i,
    output wire [319:0] state_o
);
    wire [63:0] y0 = state_i[63:0];
    wire [63:0] y1 = state_i[127:64];
    wire [63:0] y2 = state_i[191:128];
    wire [63:0] y3 = state_i[255:192];
    wire [63:0] y4 = state_i[319:256];

    wire [63:0] s0_next = y0 ^ {y0[18:0], y0[63:19]} ^ {y0[27:0], y0[63:28]};
    wire [63:0] s1_next = y1 ^ {y1[60:0], y1[63:61]} ^ {y1[38:0], y1[63:39]};
    wire [63:0] s2_next = y2 ^ {y2[0], y2[63:1]}     ^ {y2[5:0], y2[63:6]};
    wire [63:0] s3_next = y3 ^ {y3[9:0], y3[63:10]}  ^ {y3[16:0], y3[63:17]};
    wire [63:0] s4_next = y4 ^ {y4[6:0], y4[63:7]}   ^ {y4[40:0], y4[63:41]};

    assign state_o = {s4_next, s3_next, s2_next, s1_next, s0_next};
endmodule
