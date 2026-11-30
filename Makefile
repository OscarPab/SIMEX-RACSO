MPICXX   ?= mpicxx
CXXFLAGS ?= -std=c++17 -O3 -Wall -Wextra -Wpedantic
SRC_DIR  := src/cpp
BIN_DIR  := .

TARGETS  := mc_core colision_core anim_core sim_core

.PHONY: all clean

all: $(TARGETS)

mc_core: $(SRC_DIR)/mc_core.cpp
	$(MPICXX) $(CXXFLAGS) $< -o $(BIN_DIR)/$@

colision_core: $(SRC_DIR)/colision_core.cpp
	$(MPICXX) $(CXXFLAGS) $< -o $(BIN_DIR)/$@

anim_core: $(SRC_DIR)/anim_core.cpp
	$(MPICXX) $(CXXFLAGS) $< -o $(BIN_DIR)/$@

sim_core: $(SRC_DIR)/sim_core.cpp
	$(MPICXX) $(CXXFLAGS) $< -o $(BIN_DIR)/$@

clean:
	rm -f $(TARGETS) cern_cache.dat
