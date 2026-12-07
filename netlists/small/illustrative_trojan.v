/* gate-level netlist written by src/parser/writer.py */

module illustrative_trojan(clk, r1_in0, r1_in1, r1_in2, r1_in3, r1_in4, r1_in5, r1_in6, r1_in7, r1_in8, r1_in9, r1_in10, r1_in11, r1_in12, r1_in13, r1_in14, r1_in15, r1_in16, r1_in17, r2_in0, r2_in1, r2_in2, r2_in3, r2_in4, r2_in5, r2_in6, r2_in7, r2_in8, r2_in9, r2_in10, r2_in11, r2_in12, r2_in13, r2_in14, r2_in15, r2_in16, r2_in17, r3_in0, r3_in1, r3_in2, r3_in3, r3_in4, r3_in5, r3_in6, r3_in7, r3_in8, r3_in9, r3_in10, r3_in11, r3_in12, r3_in13, r3_in14, r3_in15, r3_in16, r3_in17, b0, b1, b2, b3, b4, b5, b6, b7, o3, o4, o5, x4, r1_c16, r2_c16, r3_c16);
  input clk;
  input r1_in0;
  input r1_in1;
  input r1_in2;
  input r1_in3;
  input r1_in4;
  input r1_in5;
  input r1_in6;
  input r1_in7;
  input r1_in8;
  input r1_in9;
  input r1_in10;
  input r1_in11;
  input r1_in12;
  input r1_in13;
  input r1_in14;
  input r1_in15;
  input r1_in16;
  input r1_in17;
  input r2_in0;
  input r2_in1;
  input r2_in2;
  input r2_in3;
  input r2_in4;
  input r2_in5;
  input r2_in6;
  input r2_in7;
  input r2_in8;
  input r2_in9;
  input r2_in10;
  input r2_in11;
  input r2_in12;
  input r2_in13;
  input r2_in14;
  input r2_in15;
  input r2_in16;
  input r2_in17;
  input r3_in0;
  input r3_in1;
  input r3_in2;
  input r3_in3;
  input r3_in4;
  input r3_in5;
  input r3_in6;
  input r3_in7;
  input r3_in8;
  input r3_in9;
  input r3_in10;
  input r3_in11;
  input r3_in12;
  input r3_in13;
  input r3_in14;
  input r3_in15;
  input r3_in16;
  input r3_in17;
  input b0;
  input b1;
  input b2;
  input b3;
  input b4;
  input b5;
  input b6;
  input b7;
  output o3;
  output o4;
  output o5;
  output x4;
  output r1_c16;
  output r2_c16;
  output r3_c16;
  wire r1_in0;
  wire r1_in1;
  wire r1_in2;
  wire r1_in3;
  wire r1_in4;
  wire r1_in5;
  wire r1_in6;
  wire r1_in7;
  wire r1_in8;
  wire r1_in9;
  wire r1_in10;
  wire r1_in11;
  wire r1_in12;
  wire r1_in13;
  wire r1_in14;
  wire r1_in15;
  wire r1_in16;
  wire r1_in17;
  wire r1_c0;
  wire r1_c1;
  wire r1_c2;
  wire r1_c3;
  wire r1_c4;
  wire r1_c5;
  wire r1_c6;
  wire r1_c7;
  wire r1_c8;
  wire r1_c9;
  wire r1_c10;
  wire r1_c11;
  wire r1_c12;
  wire r1_c13;
  wire r1_c14;
  wire r1_c15;
  wire r1_c16;
  wire r2_in0;
  wire r2_in1;
  wire r2_in2;
  wire r2_in3;
  wire r2_in4;
  wire r2_in5;
  wire r2_in6;
  wire r2_in7;
  wire r2_in8;
  wire r2_in9;
  wire r2_in10;
  wire r2_in11;
  wire r2_in12;
  wire r2_in13;
  wire r2_in14;
  wire r2_in15;
  wire r2_in16;
  wire r2_in17;
  wire r2_c0;
  wire r2_c1;
  wire r2_c2;
  wire r2_c3;
  wire r2_c4;
  wire r2_c5;
  wire r2_c6;
  wire r2_c7;
  wire r2_c8;
  wire r2_c9;
  wire r2_c10;
  wire r2_c11;
  wire r2_c12;
  wire r2_c13;
  wire r2_c14;
  wire r2_c15;
  wire r2_c16;
  wire r3_in0;
  wire r3_in1;
  wire r3_in2;
  wire r3_in3;
  wire r3_in4;
  wire r3_in5;
  wire r3_in6;
  wire r3_in7;
  wire r3_in8;
  wire r3_in9;
  wire r3_in10;
  wire r3_in11;
  wire r3_in12;
  wire r3_in13;
  wire r3_in14;
  wire r3_in15;
  wire r3_in16;
  wire r3_in17;
  wire r3_c0;
  wire r3_c1;
  wire r3_c2;
  wire r3_c3;
  wire r3_c4;
  wire r3_c5;
  wire r3_c6;
  wire r3_c7;
  wire r3_c8;
  wire r3_c9;
  wire r3_c10;
  wire r3_c11;
  wire r3_c12;
  wire r3_c13;
  wire r3_c14;
  wire r3_c15;
  wire r3_c16;
  wire b0;
  wire b1;
  wire b2;
  wire b3;
  wire b4;
  wire b5;
  wire b6;
  wire b7;
  wire o1;
  wire o2;
  wire x1;
  wire n1;
  wire a1;
  wire o3;
  wire x2;
  wire a2;
  wire o4;
  wire x3;
  wire a3;
  wire o5;
  wire x4;
  wire clk;
  wire HT0_Trg1;
  wire HT0_Trg2;
  wire HT0_OldOrg3;
  \$_AND_  r1_c0_g (
    .A(r1_in0),
    .B(r1_in1),
    .Y(r1_c0)
  );
  \$_AND_  r1_c1_g (
    .A(r1_c0),
    .B(r1_in2),
    .Y(r1_c1)
  );
  \$_AND_  r1_c2_g (
    .A(r1_c1),
    .B(r1_in3),
    .Y(r1_c2)
  );
  \$_AND_  r1_c3_g (
    .A(r1_c2),
    .B(r1_in4),
    .Y(r1_c3)
  );
  \$_AND_  r1_c4_g (
    .A(r1_c3),
    .B(r1_in5),
    .Y(r1_c4)
  );
  \$_AND_  r1_c5_g (
    .A(r1_c4),
    .B(r1_in6),
    .Y(r1_c5)
  );
  \$_AND_  r1_c6_g (
    .A(r1_c5),
    .B(r1_in7),
    .Y(r1_c6)
  );
  \$_AND_  r1_c7_g (
    .A(r1_c6),
    .B(r1_in8),
    .Y(r1_c7)
  );
  \$_AND_  r1_c8_g (
    .A(r1_c7),
    .B(r1_in9),
    .Y(r1_c8)
  );
  \$_AND_  r1_c9_g (
    .A(r1_c8),
    .B(r1_in10),
    .Y(r1_c9)
  );
  \$_AND_  r1_c10_g (
    .A(r1_c9),
    .B(r1_in11),
    .Y(r1_c10)
  );
  \$_AND_  r1_c11_g (
    .A(r1_c10),
    .B(r1_in12),
    .Y(r1_c11)
  );
  \$_AND_  r1_c12_g (
    .A(r1_c11),
    .B(r1_in13),
    .Y(r1_c12)
  );
  \$_AND_  r1_c13_g (
    .A(r1_c12),
    .B(r1_in14),
    .Y(r1_c13)
  );
  \$_AND_  r1_c14_g (
    .A(r1_c13),
    .B(r1_in15),
    .Y(r1_c14)
  );
  \$_AND_  r1_c15_g (
    .A(r1_c14),
    .B(r1_in16),
    .Y(r1_c15)
  );
  \$_AND_  r1_c16_g (
    .A(r1_c15),
    .B(r1_in17),
    .Y(r1_c16)
  );
  \$_AND_  r2_c0_g (
    .A(r2_in0),
    .B(r2_in1),
    .Y(r2_c0)
  );
  \$_AND_  r2_c1_g (
    .A(r2_c0),
    .B(r2_in2),
    .Y(r2_c1)
  );
  \$_AND_  r2_c2_g (
    .A(r2_c1),
    .B(r2_in3),
    .Y(r2_c2)
  );
  \$_AND_  r2_c3_g (
    .A(r2_c2),
    .B(r2_in4),
    .Y(r2_c3)
  );
  \$_AND_  r2_c4_g (
    .A(r2_c3),
    .B(r2_in5),
    .Y(r2_c4)
  );
  \$_AND_  r2_c5_g (
    .A(r2_c4),
    .B(r2_in6),
    .Y(r2_c5)
  );
  \$_AND_  r2_c6_g (
    .A(r2_c5),
    .B(r2_in7),
    .Y(HT0_OldOrg3)
  );
  \$_AND_  r2_c7_g (
    .A(r2_c6),
    .B(r2_in8),
    .Y(r2_c7)
  );
  \$_AND_  r2_c8_g (
    .A(r2_c7),
    .B(r2_in9),
    .Y(r2_c8)
  );
  \$_AND_  r2_c9_g (
    .A(r2_c8),
    .B(r2_in10),
    .Y(r2_c9)
  );
  \$_AND_  r2_c10_g (
    .A(r2_c9),
    .B(r2_in11),
    .Y(r2_c10)
  );
  \$_AND_  r2_c11_g (
    .A(r2_c10),
    .B(r2_in12),
    .Y(r2_c11)
  );
  \$_AND_  r2_c12_g (
    .A(r2_c11),
    .B(r2_in13),
    .Y(r2_c12)
  );
  \$_AND_  r2_c13_g (
    .A(r2_c12),
    .B(r2_in14),
    .Y(r2_c13)
  );
  \$_AND_  r2_c14_g (
    .A(r2_c13),
    .B(r2_in15),
    .Y(r2_c14)
  );
  \$_AND_  r2_c15_g (
    .A(r2_c14),
    .B(r2_in16),
    .Y(r2_c15)
  );
  \$_AND_  r2_c16_g (
    .A(r2_c15),
    .B(r2_in17),
    .Y(r2_c16)
  );
  \$_AND_  r3_c0_g (
    .A(r3_in0),
    .B(r3_in1),
    .Y(r3_c0)
  );
  \$_AND_  r3_c1_g (
    .A(r3_c0),
    .B(r3_in2),
    .Y(r3_c1)
  );
  \$_AND_  r3_c2_g (
    .A(r3_c1),
    .B(r3_in3),
    .Y(r3_c2)
  );
  \$_AND_  r3_c3_g (
    .A(r3_c2),
    .B(r3_in4),
    .Y(r3_c3)
  );
  \$_AND_  r3_c4_g (
    .A(r3_c3),
    .B(r3_in5),
    .Y(r3_c4)
  );
  \$_AND_  r3_c5_g (
    .A(r3_c4),
    .B(r3_in6),
    .Y(r3_c5)
  );
  \$_AND_  r3_c6_g (
    .A(r3_c5),
    .B(r3_in7),
    .Y(r3_c6)
  );
  \$_AND_  r3_c7_g (
    .A(r3_c6),
    .B(r3_in8),
    .Y(r3_c7)
  );
  \$_AND_  r3_c8_g (
    .A(r3_c7),
    .B(r3_in9),
    .Y(r3_c8)
  );
  \$_AND_  r3_c9_g (
    .A(r3_c8),
    .B(r3_in10),
    .Y(r3_c9)
  );
  \$_AND_  r3_c10_g (
    .A(r3_c9),
    .B(r3_in11),
    .Y(r3_c10)
  );
  \$_AND_  r3_c11_g (
    .A(r3_c10),
    .B(r3_in12),
    .Y(r3_c11)
  );
  \$_AND_  r3_c12_g (
    .A(r3_c11),
    .B(r3_in13),
    .Y(r3_c12)
  );
  \$_AND_  r3_c13_g (
    .A(r3_c12),
    .B(r3_in14),
    .Y(r3_c13)
  );
  \$_AND_  r3_c14_g (
    .A(r3_c13),
    .B(r3_in15),
    .Y(r3_c14)
  );
  \$_AND_  r3_c15_g (
    .A(r3_c14),
    .B(r3_in16),
    .Y(r3_c15)
  );
  \$_AND_  r3_c16_g (
    .A(r3_c15),
    .B(r3_in17),
    .Y(r3_c16)
  );
  \$_OR_  o1_g (
    .A(b0),
    .B(b1),
    .Y(o1)
  );
  \$_OR_  o2_g (
    .A(b2),
    .B(b3),
    .Y(o2)
  );
  \$_XOR_  x1_g (
    .A(o1),
    .B(o2),
    .Y(x1)
  );
  \$_NOT_  n1_g (
    .A(b4),
    .Y(n1)
  );
  \$_AND_  a1_g (
    .A(x1),
    .B(n1),
    .Y(a1)
  );
  \$_OR_  o3_g (
    .A(a1),
    .B(b5),
    .Y(o3)
  );
  \$_XOR_  x2_g (
    .A(o3),
    .B(b6),
    .Y(x2)
  );
  \$_AND_  a2_g (
    .A(x2),
    .B(b7),
    .Y(a2)
  );
  \$_OR_  o4_g (
    .A(a2),
    .B(o1),
    .Y(o4)
  );
  \$_XOR_  x3_g (
    .A(o4),
    .B(x1),
    .Y(x3)
  );
  \$_AND_  a3_g (
    .A(x3),
    .B(o2),
    .Y(a3)
  );
  \$_OR_  o5_g (
    .A(a3),
    .B(a1),
    .Y(o5)
  );
  \$_XOR_  x4_g (
    .A(o5),
    .B(o4),
    .Y(x4)
  );
  \$_AND_  HT0_UTrg1 (
    .A(r3_c15),
    .B(r1_c16),
    .Y(HT0_Trg1)
  );
  \$_AND_  HT0_UTrg2 (
    .A(HT0_Trg1),
    .B(r3_c16),
    .Y(HT0_Trg2)
  );
  \$_XOR_  HT0_UPay3 (
    .A(HT0_Trg2),
    .B(HT0_OldOrg3),
    .Y(r2_c6)
  );
endmodule
