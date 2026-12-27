# ==============================================================================
# Cocotb Simulation Makefile for Ascon-128 Tiny Tapeout Accelerator
# Supports Icarus Verilog (default) / ModelSim / QuestaSim / Verilator
# ==============================================================================

SIM ?= icarus
TOPLEVEL_LANG ?= verilog

PROJ_DIR = $(shell cygpath -m $(CURDIR) 2>/dev/null || pwd)
RTL_DIR  = $(PROJ_DIR)/../rtl

VERILOG_SOURCES += $(RTL_DIR)/ascon_round.v
VERILOG_SOURCES += $(RTL_DIR)/ascon_core.v
VERILOG_SOURCES += $(RTL_DIR)/tt_um_ascon.v
VERILOG_SOURCES += $(PROJ_DIR)/tb.v

TOPLEVEL = tb
MODULE   = ascon_tests

include $(shell cocotb-config --makefiles)/Makefile.sim

