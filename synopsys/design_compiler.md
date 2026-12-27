# Synopsys tools

# Design Compiler

## How to run design compiler grafic interface
1) write in terminal:
cd project/demo_for_shlomo/synt
design_vision // openes the grafic interface

2) open CNTR file, then open the schematic set input and output delays by clicking on signals and selecting atrributes/operationg Enviroments/Input&Output delay
3) compile design - Click Design/Compile Design
4) report_area in the tcl on the bottem to get area report
5) click Timing/Check Timing to check timing
6) click Timing/Report timing path to get timing report
7) write into tcl: current_design CNTR (or another top level)
8) File/Save As... CNTR.v to save design 
9) write into tcl: write_sdf CNTR.sdf (standard delay format)

 ## Edit command.log file and run it automatically as a source file

 1) open file gvim command.log
 2) type :set number to see the lines in editor
 3) :1 to return the line 1
 4) type 9533d to delete the  until line 9533.
 5) x to delete letter, dd to delete line, i to insert words and click esc to exit insert mode.
 6) cp command.log run_me.dc to copy to new.file so it isnt overrided
 7) rm all over files 
 8) run command design_vision 
 9) run tcl in grafic interface command ''' tcl source run_me.dc '''
 10) tcl ```history``` to see history of commands. and !number to run that command.

## run tool terminal
 cd project/demo_for_shlomo/synt

 1) dc_shell -f run_me.dc
 2) save the commands printed to tcl in file kuku.log: ```dc_shell -f run_me.dc > kuku.log```
 3) writes into file and in the terminal: ```dc_shell -f run_me.dc | tee kuku.log```

 ## Reduceing area

 1) run in gui Design/ Compile Design /Area Effort/High
 2) run in tcl ```set_max_area 90```
 3) ```compile -exact_map -area_effort high``` run twice
 4) or run in gui Design/ Compile Ultra to run time for better results.