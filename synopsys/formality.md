# Formality 
Formality is a Synopsys tool for Logic Equivalence Checking (LEC) to compare RTL with Netlist or Gate Level Netlist.

## Terminal Commands
1. "cd ../formal"
2. "formality" opens Gui
3. remove all files except run_me.fm and dn_cntr.vhd "rm -rf formality.log run_me.log fm_shell_command.log FM_INFO formality_svf"

## Steps in Gui

0. click on Guidence then add static verification file ../synt/default.svf then click on arrow button to load the file.
1. Ref. click on VHDL 1993 then on VHDL open file /scr/cntr.vhd and click on arrow button. change Tab to Set Top Design then choose CNTR then click Set Top
2. Imp. Select Verilog 2001 click Verilog and add synt/CNTR.v (netlist) then click the arrow button. Select DB Tab add /shabrams/tools/../tcbn...wc.db then click arrow button. then set CNTR to Top design.
then click on Set Implementation button.
3. Setup: 
4. Match: click on Run matching button, click on Tab Matched Points (to compare Reference to Implementation) to compare the gereral matching of names of white box signals.
5. Verify: click Verify button. (functinality test - if the implementation behaves like the reference).
6. Debug: only if there is unmatched signals.
Click on left top File -> Exit  

# Save Commands in file
Terminal: 
1. "cp fm_shell_command.log run_me.fm" (fm = formal verification)
2. gvim run_me.fm
Editor:
3. remove all text before the commands starts with set_svf
4. save with :w exit with :q

# CleanUp
Terminal: "rm -rf fm_shell_command.log  formality.log /FM_INFO /formality_svf"

# Run Command file 
terminal: "fm_shell -f run_me.fm | tee formality.log"
(| = pipeline, tee = save in file and show on screen)

# Running Down Counter (fails)

Run the Terminal Commands in the begining, and SetUp Gui just load the dn_cntr.vhd instead of the cntr.vhd and then verify will fail. click on debug and double click on the flipflops that failed to open up a window explaining the failer.