#!/usr/bin/env bash
# Reproduces every audio check recorded in third_party/pdg3-audio/VERIFICATION.md
# and docs/B-022i-handoff.md. Run from the repo root. Prints one "RESULT name=exit"
# line per check; exit 0 only if all checks exit 0. Needs: gcc, python3 with numpy,
# network to github.com (rebuilds runtime + SDL3 into build/scratch/, which is gitignored),
# and google_drive/Uu.zip (the user's capture, not in git). numpy: set PY=<python with numpy>.
set -u
ROOT="$(pwd)"; S="$ROOT/build/scratch"; PY="${PY:-$( [ -x /tmp/venv/bin/python ] && echo /tmp/venv/bin/python || echo python3)}"; FAIL=0
mkdir -p "$S" "$S/uu"
res() { echo "RESULT $1=$2"; [ "$2" = 0 ] || FAIL=1; }

# 0. capture
if [ ! -f "$S/uu/audio_capture_mix.raw" ]; then
  python3 -c "import zipfile,sys; zipfile.ZipFile('google_drive/Uu.zip').extractall('$S/uu')"; res unzip $?
fi

# 1. boundary repair tests + metric on the capture
gcc -std=gnu11 -O1 -Wall -Wextra -Iandroid/overlays tools/audio_eval/test_audio_boundary.c -o "$S/test_boundary" -lm; res test_boundary_build $?
"$S/test_boundary" >/dev/null; res test_boundary_run $?
gcc -std=gnu11 -O1 -Wall -Wextra -Iandroid/overlays tools/audio_eval/run_boundary.c -o "$S/run_boundary" -lm; res run_boundary_build $?
"$S/run_boundary" "$S/uu/audio_capture_mix.raw" "$S/bnd_final.raw"; res run_boundary $?
"$PY" tools/audio_eval/join_metric.py "$S/uu/audio_capture_mix.raw" "$S/bnd_final.raw"; res join_metric $?

# 2. header compiles for Linux and Android
gcc -std=gnu11 -fsyntax-only -x c -Iandroid/overlays android/overlays/audio_boundary.h; res header_linux $?
gcc -D__ANDROID__ -std=gnu11 -fsyntax-only -x c -Iandroid/overlays android/overlays/audio_boundary.h; res header_android $?

# 3. PDG3 pacing unit test (its own test file, unmodified)
gcc -std=gnu11 -O1 -Wall -Wextra -Ithird_party/pdg3-audio/ps3recomp/libs/audio third_party/pdg3-audio/ps3recomp/libs/audio/tests/test_audio_pace.c -o "$S/test_pace" -lm -lpthread; res pace_build $?
"$S/test_pace" >/dev/null; res pace_run $?

# 4. runtime + SDL3 + overlays (network), then CI-style self-test
if [ ! -d "$S/rt-full" ] || [ ! -d "$S/sdl3" ]; then
  bash -c "set -e; cd '$S'; rm -rf rt-full; git clone -q https://github.com/soyjxck/ps3recomp.git rt-full; git -C rt-full checkout -q 7c346c0a; cd '$ROOT'; \
    python3 tools/hle_overlays.py '$S/rt-full' --target android-runtime >/dev/null; \
    cd '$S'; rm -rf SDL; git clone -q --depth 1 -b release-3.2.0 https://github.com/libsdl-org/SDL.git SDL; \
    cmake -S SDL -B SDL/build -G Ninja -DCMAKE_BUILD_TYPE=Release -DCMAKE_INSTALL_PREFIX='$S/sdl3' -DSDL_UNIX_CONSOLE_BUILD=ON -DSDL_X11=OFF -DSDL_WAYLAND=OFF -DSDL_VIDEO=OFF -DSDL_OPENGL=OFF -DSDL_VULKAN=OFF -DSDL_TESTS=OFF -DSDL_EXAMPLES=OFF >/dev/null; \
    cmake --build SDL/build >/dev/null; cmake --install SDL/build >/dev/null"
  res rebuild_runtime_sdl $?
fi
RUNTIME_DIR="$S/rt-full" timeout 900 bash tools/ci_audio_selftest.sh "$S/sdl3" > "$S/selftest.log" 2>&1; res ci_selftest $?
grep -c "SELFTEST: PASS" "$S/selftest.log" | sed 's/^/selftest_pass_count=/'

# 5. full-runtime tests (scratch copies: test_audio_ring gets MAP_NORESERVE for a 4 GB map on a small host)
R="$S/rt-full"; SDLP="$S/sdl3"
mkdir -p "$R/libs/audio/tests"
cp third_party/pdg3-audio/ps3recomp/libs/audio/tests/test_voice_port_control.c "$R/libs/audio/tests/"
cp third_party/pdg3-audio/ps3recomp/libs/audio/tests/test_audio_ring.c "$R/libs/audio/tests/"
sed -i 's/MAP_PRIVATE | MAP_ANON, -1, 0);/MAP_PRIVATE | MAP_ANON | MAP_NORESERVE, -1, 0);/' "$R/libs/audio/tests/test_audio_ring.c"
printf 'unsigned int g_rsx_engine_frame;\n' > "$S/rsx_stub.c"
( cd "$R" && gcc -std=gnu17 -O1 -w -I include -I "$SDLP/include" libs/audio/tests/test_voice_port_control.c -o "$S/test_voice_port_control" -L "$SDLP/lib" -lSDL3 -lm -lpthread -ldl ); res voice_port_build $?
( cd "$S" && LD_LIBRARY_PATH="$SDLP/lib" ./test_voice_port_control >"$S/voice.out" 2>&1 ); res voice_port_run $?
( cd "$R" && gcc -no-pie -std=gnu17 -O1 -w -I include -I "$SDLP/include" libs/audio/tests/test_audio_ring.c "$S/rsx_stub.c" -o "$S/test_audio_ring" -L "$SDLP/lib" -lSDL3 -lm -lpthread -ldl -Wl,--unresolved-symbols=ignore-all ); res ring_build $?
( cd "$S" && LD_LIBRARY_PATH="$SDLP/lib" timeout 300 ./test_audio_ring >"$S/ring.out" 2>&1 ); res ring_run $?

# 6. cellAudio.c on Linux and with -D__ANDROID__
gcc -std=gnu17 -fsyntax-only -I "$R/include" -I "$SDLP/include" "$R/libs/audio/cellAudio.c"; res cellAudio_linux $?
gcc -D__ANDROID__ -std=gnu17 -fsyntax-only -I "$R/include" -I "$SDLP/include" "$R/libs/audio/cellAudio.c"; res cellAudio_android $?

echo "ALL_OK=$((1-FAIL))"
exit $FAIL
