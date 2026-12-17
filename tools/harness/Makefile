# Makefile изолированного харнесса ресемплера (трек A, ф17t).
#
# Использование:
#   make LIFTSRC=<каталог распакованного lift-src.zip> header build
#   make abi          # ABI-зонд func_0062A8E0 (маркерные r3..r8)
#   make call ARGS="..."  # прогон func_0062A8E0
#   make test         # мини-корпус tools/harness/testdata/mini_corpus.cpp

LIFTSRC ?= liftsrc
CC ?= gcc
CXX ?= g++
HDIR := $(dir $(realpath $(firstword $(MAKEFILE_LIST))))
HEADER_BUILDER := $(HDIR)../build_harness_header.py

CORPUS := $(wildcard $(LIFTSRC)/modules/*/ppu/*.cpp) $(LIFTSRC)/ppu_hle_nids.cpp

.PHONY: header build abi call test build_mini

header:
	python3 $(HEADER_BUILDER) $(LIFTSRC) $(LIFTSRC)/ppu_recomp.h

build: header
	$(CC) -O2 -fno-strict-aliasing -I $(LIFTSRC) -c -o rt.o $(HDIR)harness_runtime.c
	$(CC) -O2 -fno-strict-aliasing -I $(LIFTSRC) -c -o main.o $(HDIR)harness_main.c
	$(CXX) -O2 -fno-strict-aliasing -I $(LIFTSRC) -c -o corpus.o $(CORPUS)
	$(CC) -o harness rt.o main.o corpus.o -lm

abi: build
	./harness abi 0062A8E0

call: build
	./harness call 0062A8E0 $(ARGS)

test: build_mini
	./harness_mini call 00000001 0x10000000

build_mini:
	rm -rf /tmp/harness-mini && mkdir -p /tmp/harness-mini
	cp $(HDIR)testdata/mini_corpus.cpp /tmp/harness-mini/mini.cpp
	python3 $(HEADER_BUILDER) /tmp/harness-mini /tmp/harness-mini/ppu_recomp.h
	$(CC) -O2 -I /tmp/harness-mini -c -o /tmp/harness-mini/rt.o $(HDIR)harness_runtime.c
	$(CC) -O2 -I /tmp/harness-mini -c -o /tmp/harness-mini/main.o $(HDIR)harness_main.c
	$(CXX) -O2 -I /tmp/harness-mini -c -o /tmp/harness-mini/corpus.o /tmp/harness-mini/mini.cpp
	$(CC) -o harness_mini /tmp/harness-mini/rt.o /tmp/harness-mini/main.o /tmp/harness-mini/corpus.o -lm
