# 薄封装：所有逻辑在 dv CLI 中，这里只转发。
DUT ?= refsub
CFG ?= $(firstword $(notdir $(wildcard tb/$(DUT)/configs/*.yaml)))
TEST ?=

.PHONY: sync lint build run regress wave clean

sync:
	dv sync

lint:
	dv lint
	dv lint filelist

build:
	dv build --dut $(DUT) --config $(CFG)

run:
	dv run --dut $(DUT) --config $(CFG) -t $(TEST)

regress:
	dv regress -l regress/testlists/$(DUT)_smoke.yaml

wave:
	dv wave --dut $(DUT) --config $(CFG) -t $(TEST)

clean:
	rm -rf build regress/results coverage
