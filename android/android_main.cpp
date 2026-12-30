/*
 * Ice Age 3 (ps3recomp) -- Android entry point, adapted from the reference
 * port's android_main.cpp (timboat/demons-souls-recomp @50e2e9a, MIT) to the
 * upstream pinned runtime's environment names.
 *
 * SDLActivity loads libSDL2.so and libmain.so and calls SDL_main on its
 * "SDLThread". This does the device setup and then runs the game's runner
 * (android/native/main.cpp, compiled with main=game_main for this build).
 *
 * Everything lives in the app's external files folder,
 * /sdcard/Android/data/<package>/files (no storage permission needed):
 *
 *   files/game/PS3_GAME/USRDIR/EBOOT.elf   the game, decrypted from your own
 *                                          disc (see android/README.md)
 *   files/hdd0 hdd1 gamedata no_flash      the console's drives and the saves
 *   files/logs/last_run_out.txt, last_run_err.txt   stdout / stderr
 *
 * An optional files/iceage3.ini (KEY=VALUE lines) overrides any setting below.
 * A thread logs VmHWM / VmRSS every 10 s to logcat (tag "IceAge3").
 */
#include <android/log.h>
#include <jni.h>
#include <SDL3/SDL.h>
#include <SDL3/SDL_system.h>   /* SDL_GetAndroidExternalStoragePath */
#include "cellPad.h"           /* cellPad_set_host_input, CellPadHostInput */

#include <dirent.h>
#include <errno.h>
#include <ftw.h>
#include <pthread.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <time.h>
#include <unistd.h>

#include <string>

int game_main(int argc, char** argv);

#define TAG "IceAge3"
#define LOGI(...) __android_log_print(ANDROID_LOG_INFO, TAG, __VA_ARGS__)
#define LOGE(...) __android_log_print(ANDROID_LOG_ERROR, TAG, __VA_ARGS__)

namespace {

int rm_entry(const char* path, const struct stat*, int, struct FTW*) { return remove(path); }

int open_entry(const char* path, const struct stat* st, int type, struct FTW*) {
    chmod(path, type == FTW_D || type == FTW_DP ? 0777 : (st->st_mode & 0777) | 0666);
    return 0;
}
void open_up(const std::string& dir) { nftw(dir.c_str(), open_entry, 16, FTW_PHYS); }

void rm_rf(const std::string& dir) { nftw(dir.c_str(), rm_entry, 16, FTW_DEPTH | FTW_PHYS); }

void mkdirs(const std::string& dir) {
    for (size_t i = 1; i <= dir.size(); i++)
        if (i == dir.size() || dir[i] == '/') mkdir(dir.substr(0, i).c_str(), 0775);
}

bool exists(const std::string& p) { struct stat st; return stat(p.c_str(), &st) == 0; }

// iceage3.ini: KEY=VALUE per line, applied before the defaults (which never
// overwrite what it set). '#' / ';' start a comment; "KEY=" with nothing
// unsets.
void apply_ini(const std::string& path) {
    FILE* f = fopen(path.c_str(), "r");
    if (!f) return;
    char line[1024];
    while (fgets(line, sizeof line, f)) {
        char* s = line;
        while (*s == ' ' || *s == '\t') s++;
        if (*s == '#' || *s == ';' || *s == '\n' || *s == '\r' || !*s) continue;
        s[strcspn(s, "\r\n")] = 0;
        char* eq = strchr(s, '=');
        if (!eq) continue;
        *eq = 0;
        setenv(s, eq[1] ? eq + 1 : "", 1);
    }
    fclose(f);
}

// Unset variables are set to "\x01" markers and cleared before the run: a
// pre-existing env from an earlier .ini must not leak into the game.
void def(const char* k, const char* v) { setenv(k, v, 0); }
void clear_unset_markers(void) {
    extern char** environ;
    for (char** e = environ; *e; e++) {
        char* eq = strchr(*e, '=');
        if (eq && eq[1] == '\x01') **e = '_';
    }
}

void rss_kb(long* hwm, long* rss) {
    *hwm = *rss = -1;
    FILE* f = fopen("/proc/self/status", "r");
    if (!f) return;
    char line[256];
    while (fgets(line, sizeof line, f)) {
        if (!strncmp(line, "VmHWM:", 6)) *hwm = atol(line + 6);
        else if (!strncmp(line, "VmRSS:", 6)) *rss = atol(line + 6);
    }
    fclose(f);
}

void* rss_thread(void*) {
    for (;;) {
        sleep(10);
        long hwm, rss;
        rss_kb(&hwm, &rss);
        if (hwm >= 0)
            fprintf(stderr, "[mem] VmHWM %ld MB, VmRSS %ld MB\n", hwm / 1024, rss / 1024);
    }
    return nullptr;
}

}  // namespace

/* The on-screen controls (TouchControls.java, UI thread) reach the game's pad
 * port 0 through the runtime's public host-input hook
 * (cellPad_set_host_input): one atomic word per field written by the UI
 * thread, read inside cellPad's poll, where they merge with a real
 * controller (buttons OR-ed, a touched stick wins). The hook runs whether or
 * not anything is touched, which also keeps port 0 connected for a
 * touch-only device. */
/* The pad-0 host hook: the touch overlay feeds it through nativeTouchPad, the
 * game polls it every frame. The poll cadence doubles as the on-screen FPS
 * measurement (TouchControls_nativeFps reads it). */
static volatile unsigned s_touch_btns;
static volatile unsigned s_touch_sticks = 0x80808080u;
static volatile unsigned s_kbd_btns;
static volatile unsigned s_kbd_sticks = 0x80808080u;
static volatile int s_ia3_fps;
static volatile int s_ia3_ftms;            /* mean frame interval x10 ms */

static int touch_host_input(void* user, int focused, CellPadHostInput* out)
{
    (void)user; (void)focused;
    /* FPS: polls per second over a 1-second window; the mean poll-to-poll
     * interval over that window is the frame time the player feels (the
     * pad poll is the game's main loop cadence). */
    static long long fps_sec = -1;
    static int fps_count = 0;
    static long long fps_last_ns = 0, fps_acc_ns = 0;
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    const long long now = (long long)ts.tv_sec;
    const long long ns = (long long)ts.tv_sec * 1000000000ll + ts.tv_nsec;
    if (fps_last_ns > 0) fps_acc_ns += ns - fps_last_ns;
    fps_last_ns = ns;
    if (now != fps_sec) {
        if (fps_sec >= 0) {
            s_ia3_fps = fps_count;
            s_ia3_ftms = fps_count > 0
                ? (int)((double)fps_acc_ns / (double)fps_count / 1e5 + 0.5) : 0;
        }
        fps_count = 0;
        fps_acc_ns = 0;
        fps_sec = now;
    }
    fps_count++;
    const unsigned b = __atomic_load_n(&s_touch_btns, __ATOMIC_ACQUIRE);
    const unsigned st = __atomic_load_n(&s_touch_sticks, __ATOMIC_ACQUIRE);
    const unsigned kb = __atomic_load_n(&s_kbd_btns, __ATOMIC_ACQUIRE);
    const unsigned kst = __atomic_load_n(&s_kbd_sticks, __ATOMIC_ACQUIRE);
    const unsigned merged_b = (b | kb) & 0xFFFFu;
    const unsigned merged_lx = ((st & 0xFFFFu) != 0x8080u) ? (st & 0xFFFFu) : (kst & 0xFFFFu);
    const unsigned merged_rx = (((st >> 16) & 0xFFFFu) != 0x8080u) ? ((st >> 16) & 0xFFFFu) : ((kst >> 16) & 0xFFFFu);
    out->buttons = (unsigned short)merged_b;
    out->lx = (unsigned char)(merged_lx & 255);
    out->ly = (unsigned char)((merged_lx >> 8) & 255);
    out->rx = (unsigned char)(merged_rx & 255);
    out->ry = (unsigned char)((merged_rx >> 8) & 255);
    out->l2 = out->r2 = 0;
    /* 1 = the overlay/keyboard carried input this poll (cellPad's keyboard-vs-pad
     * heuristic); idle ticks say 0 so a real controller stays the one that
     * was "touched last". */
    return merged_b != 0u || merged_lx != 0x8080u || merged_rx != 0x8080u;
}

extern "C" JNIEXPORT void JNICALL
Java_base64E_iceage3_recomp_TouchControls_nativeTouchPad(JNIEnv* env, jclass clazz,
                                                     jint buttons, jint sticks)
{
    (void)env; (void)clazz;
    __atomic_store_n(&s_touch_btns, (unsigned)buttons & 0xFFFFu, __ATOMIC_RELEASE);
    __atomic_store_n(&s_touch_sticks, (unsigned)sticks, __ATOMIC_RELEASE);
}

extern "C" JNIEXPORT void JNICALL
Java_base64E_iceage3_recomp_IceAge3Activity_nativeKeyPad(JNIEnv* env, jclass clazz,
                                                         jint buttons, jint sticks)
{
    (void)env; (void)clazz;
    __atomic_store_n(&s_kbd_btns, (unsigned)buttons & 0xFFFFu, __ATOMIC_RELEASE);
    __atomic_store_n(&s_kbd_sticks, (unsigned)sticks, __ATOMIC_RELEASE);
}

extern "C" JNIEXPORT jint JNICALL
Java_base64E_iceage3_recomp_TouchControls_nativeFps(JNIEnv* env, jclass clazz)
{
    (void)env; (void)clazz;
    return s_ia3_fps;
}

/* One diagnostics line a second for the overlay chip and the settings
 * panel: RAM now, the internal render size (RSX_SCALE x the game's
 * 1280x720, the same value eng_rescale rebuilds targets at), the frame
 * interval. Everything here is measured or read from the live process --
 * nothing is echoed back from the ini. */
extern "C" JNIEXPORT jstring JNICALL
Java_base64E_iceage3_recomp_TouchControls_nativeStats(JNIEnv* env, jclass clazz)
{
    (void)clazz;
    long hwm, rss;
    rss_kb(&hwm, &rss);
    float f = 0.5f;
    { const char* e = getenv("RSX_SCALE");
      if (e && *e) f = strtof(e, nullptr); }
    if (f < 0.5f || f > 8.0f) f = 0.5f;
    char buf[128];
    snprintf(buf, sizeof buf, "RAM %ld MB | %u x %u | %d ms",
             rss / 1024, (unsigned)(1280 * f), (unsigned)(720 * f), s_ia3_ftms / 10);
    return env->NewStringUTF(buf);
}

/* The settings panel's display rows apply at once: the value into the
 * process environment (eng_read_scale / the vsync read re-parse it) and the
 * engine's settings-page flag set -- the next pump calls eng_display_
 * reload, which rebuilds the internal targets (RSX_SCALE), the swap
 * chain's present mode (RSX_VSYNC) or its pre-rotation (PS3RECOMP_VK_ROT)
 * on the presenting thread (the fork's own "the settings page changed"
 * path; the rotation change makes eng_display_reload remake the swap
 * chain even when nothing else differs). An empty value unsets. */
extern volatile int g_rsx_display_reload;   /* rsx_draw_engine.c, same .so */

extern "C" JNIEXPORT jint JNICALL
Java_base64E_iceage3_recomp_TouchControls_nativeApplyDisplay(JNIEnv* env, jclass clazz,
                                                         jstring key, jstring value)
{    (void)clazz;
    if (!key || !value) return 0;
    const char* k = env->GetStringUTFChars(key, nullptr);
    const char* v = env->GetStringUTFChars(value, nullptr);
    jint ok = 0;
    if (k && v) {
        if (!strcmp(k, "RSX_SCALE")) {
            const float f = strtof(v, nullptr);
            if (f >= 0.5f && f <= 8.0f) ok = 1;
        } else if (!strcmp(k, "RSX_VSYNC")) {
            ok = !strcmp(v, "0") || !strcmp(v, "1");
        } else if (!strcmp(k, "PS3RECOMP_VK_ROT")) {
            const int r = atoi(v);
            ok = v[0] == 0 || r == 90 || r == 180 || r == 270;
        }
        if (ok) {
            if (v[0]) setenv(k, v, 1);
            else unsetenv(k);
            g_rsx_display_reload = 1;   /* the next present's pump picks it up */
            fprintf(stderr, "[ia3] settings panel: %s=%s applied live (the engine rebuilds what it names)\n",
                    k, v[0] ? v : "(auto)");
        }
    }
    if (k) env->ReleaseStringUTFChars(key, k);
    if (v) env->ReleaseStringUTFChars(value, v);
    return ok;
}

/* ---- B-022 audio capture (the settings panel's Захват звука row) ----
 *
 * The elephant-line buzz is a defect in what the game WRITES into its
 * audio port, not in the mixer that relays it -- so the capture files
 * (the final mix, and port 0's own blocks) have to be written by
 * cellAudio while the user reproduces the sound. The mixer re-reads
 * these envs every ~2 s (round-15 overlay), so setting them starts a
 * fresh capture file and unsetting closes it; a detached thread stops
 * the capture after the requested seconds. The files land next to the
 * logs (files/audio_capture_*.raw) and the diagnostics ZIP carries
 * them. Raw f32, host-endian: the mix is stereo 48 kHz (ffmpeg -f f32le
 * -ar 48000 -ac 2), port-0 blocks carry a u32 port, u32 block header
 * and are 2ch BE-converted by the writer. */
static std::string s_capture_dir;

static void* audio_capture_stop_timer(void* arg)
{
    int left = (int)(intptr_t)arg;
    while (left > 0) { sleep(1); left--; }
    unsetenv("AUDIO_WAV");
    unsetenv("AUDIO_PORT_RAW");
    unsetenv("AUDIO_PORT_RAW0");
    fprintf(stderr, "[ia3] audio capture finished (audio_capture_mix.raw, audio_capture_port0.raw)\n");
    return nullptr;
}

extern "C" JNIEXPORT void JNICALL
Java_base64E_iceage3_recomp_TouchControls_nativeAudioCapture(JNIEnv* env, jclass clazz, jint seconds)
{
    (void)env; (void)clazz;
    if (s_capture_dir.empty()) return;
    char mix[512], port[512];
    snprintf(mix, sizeof mix, "%s/audio_capture_mix.raw", s_capture_dir.c_str());
    snprintf(port, sizeof port, "%s/audio_capture_port0.raw", s_capture_dir.c_str());
    setenv("AUDIO_WAV", mix, 1);
    setenv("AUDIO_PORT_RAW", port, 1);
    setenv("AUDIO_PORT_RAW0", "1", 1);
    fprintf(stderr, "[ia3] audio capture started (%d s): %s + audio_capture_port0.raw\n", seconds, mix);
    static pthread_t stopper;
    pthread_create(&stopper, nullptr, audio_capture_stop_timer,
                   (void*)(intptr_t)(seconds > 1 ? seconds : 1));
    pthread_detach(stopper);
}

/* PPU_WAITPROF records the time guest threads spend inside lv2 syscalls and
 * HLE calls (per thread, call and guest call site); the fork exports
 * ppu_waitprof_report for the host to print it on a clock -- no other caller
 * exists, so without this thread the numbers are gathered and never shown
 * (exactly what the round-6 log looked like). Five seconds matches the
 * fork's own window. */
extern "C" void ppu_waitprof_report(double window_s);

static void* waitprof_timer(void* arg)
{
    (void)arg;
    for (;;) {
        usleep(5000000);
        /* Checked each tick: the def() that sets PPU_WAITPROF runs after
         * this thread starts (def uses overwrite=0 and the ini may set it
         * too), so a one-time read at startup missed it -- the round-7
         * build gathered the wait numbers and printed nothing. */
        const char* wp = getenv("PPU_WAITPROF");
        if (wp && *wp && strcmp(wp, "0")) ppu_waitprof_report(5.0);
    }
    return nullptr;
}

extern "C" int SDL_main(int argc, char** argv)
{
    (void)argc; (void)argv;
    const char* ext = SDL_GetAndroidExternalStoragePath();
    if (!ext || !*ext) {
        LOGE("no external storage path; cannot run");
        return 1;
    }
    const std::string F = ext;
    s_capture_dir = F;

    const std::string logs = F + "/logs";
    mkdirs(F); mkdirs(logs);
    // Previous run's logs survive as *_prev.txt.
    rm_rf(logs + "/last_run_out_prev.txt");
    rm_rf(logs + "/last_run_err_prev.txt");
    rename((logs + "/last_run_out.txt").c_str(), (logs + "/last_run_out_prev.txt").c_str());
    rename((logs + "/last_run_err.txt").c_str(), (logs + "/last_run_err_prev.txt").c_str());
    fflush(stdout); fflush(stderr);
    freopen((logs + "/last_run_out.txt").c_str(), "w", stdout);
    freopen((logs + "/last_run_err.txt").c_str(), "w", stderr);
    setvbuf(stdout, nullptr, _IONBF, 0);
    setvbuf(stderr, nullptr, _IONBF, 0);
    chmod((logs + "/last_run_out.txt").c_str(), 0666);
    chmod((logs + "/last_run_err.txt").c_str(), 0666);
    LOGI("files: %s; game log: %s/last_run_err.txt", F.c_str(), logs.c_str());

    apply_ini(F + "/iceage3.ini");

    const std::string eboot = F + "/game/PS3_GAME/USRDIR/EBOOT.elf";
    if (!exists(eboot)) {
        fprintf(stderr, "no %s: put your decrypted game/ folder there first "
                        "(see android/README.md)\n", eboot.c_str());
        LOGE("no %s", eboot.c_str());
        return 1;
    }

    // The console's drives and the saves (upstream runtime env names).
    def("PS3_HDD0_ROOT", (F + "/hdd0").c_str());
    def("PS3_HDD1_ROOT", (F + "/hdd1").c_str());
    def("PS3_DEV_FLASH", (F + "/no_flash").c_str());
    def("PS3_GAMEDATA_ROOT", (F + "/gamedata").c_str());
    // The disc tree the installer extracts (files/game/PS3_GAME/...). Every
    // filesystem layer resolves /dev_bdvd/PS3_GAME/... against this root:
    // main.cpp derives it for ppu_fs from the EBOOT path, but the sys_fs and
    // cellFs layers read $PS3_VFS_ROOT and keep their default "." without it
    // -- a disc title then stalls forever on its first data file (Ice Age 3
    // retried /dev_bdvd/PS3_GAME/USRDIR/DATA/FILELIST.BIN 483k times, the
    // screen stayed black). PS3_USRDIR_BASE sends the USRDIR/... paths sys_fs
    // builds straight to the PS3_GAME level instead of relying on the
    // strip/insert fallbacks.
    def("PS3_VFS_ROOT", (F + "/game").c_str());
    def("PS3_USRDIR_BASE", (F + "/game/PS3_GAME").c_str());
    // The HDD1 cache goes before every run (a killed run leaves truncated files).
    for (const char* k : {"PS3_HDD0_ROOT", "PS3_HDD1_ROOT", "PS3_DEV_FLASH", "PS3_GAMEDATA_ROOT"}) {
        const char* d = getenv(k);
        if (!d || *d == '\x01') continue;
        if (!strcmp(k, "PS3_HDD1_ROOT")) rm_rf(std::string(d) + "/cache");
        mkdirs(d);
        open_up(d);
    }

    def("PS3_TITLE", "Ice Age 3: Dawn of the Dinosaurs (ps3recomp)");
    def("PS3_NO_SAIL", "1");          // cellSail movies: no FFmpeg in this build yet
    def("PS3_VERBOSE", "0");
    def("PS3_NET_ONLINE", "0");       // offline beta
    def("SPU_INTERP_UNLIFTED", "1");
    /* PS3 scheduling: a created thread with a higher priority (a lower
     * number) preempts its creator until it first blocks, so the creator
     * only runs after the new thread's init is done. The runtime emulates
     * that handshake only with PS3_PRIO_START=1 (wait_first_block,
     * sys_ppu_thread.c): without it the creator races ahead on the host's
     * threads and reads the mixer thread's globals before they are written.
     * Round-3 device log (this game): the main thread called
     * cellAudioSetNotifyEventQueue with r3=0 -- the pre-publish value of the
     * key the mixer thread (prio 99) publishes from its entry -- the audio
     * mixer then notified nothing (0 wakeups, round 2: 16707) and the game
     * skipped its whole SPURS audio setup (0 CreateTaskset vs 15): total
     * silence. The same log shows the flip directly: the mixer thread's
     * queue_create landed after the creator's GetPortConfig in round 3 and
     * before it in round 2 -- a scheduling race, not a guest code change. */
    def("PS3_PRIO_START", "1");
    // The Vulkan renderer: guest programs, a full-screen window, shader cache.
    def("PS3RECOMP_VK_GUEST_PROGRAMS", "1");
    def("PS3RECOMP_VK_WINDOW", "1");
    def("PS3RECOMP_VK_FULLSCREEN", "1");
    def("PS3RECOMP_SPIRV_CACHE", (F + "/cache/spirv").c_str());
    if (getenv("PS3RECOMP_SPIRV_CACHE")) mkdirs(getenv("PS3RECOMP_SPIRV_CACHE"));
    // g13: the phone's one-second hitches (and the audio freezing under them)
    // were Vulkan pipeline compiles -- frame 4119 spent 1052 ms, draws waited
    // 310-350 ms each for their shaders, and the game's threads piled up on
    // guest mutexes behind the walker. The fork already has the cure: it
    // records every pipeline the title shows into <GUEST_DIR>/guest_
    // pipelines.txt, and RSX_GUEST_PREWARM=<dir> rebuilds that whole list
    // through 6 async workers while the game boots, so gameplay draws hit a
    // ready pipeline. Until now neither env existed on Android, so the list
    // was never written (and prewarm had nothing to read). First session
    // records it; from the second session on, boot prewarms. The driver's
    // own VkPipelineCache file (vkpipelines.bin, PS3RECOMP_SPIRV_CACHE) makes
    // even the fresh compiles of repeat runs several times cheaper.
    def("PS3RECOMP_GUEST_DIR", (F + "/cache/guest").c_str());
    if (getenv("PS3RECOMP_GUEST_DIR")) mkdirs(getenv("PS3RECOMP_GUEST_DIR"));
    def("RSX_GUEST_PREWARM", (F + "/cache/guest").c_str());
    // Per-second [RSX FPS] log off in release (on-screen FPS uses nativeFps() directly).
    def("PS3RECOMP_VK_FPS", "0");
    // Performance defaults for the phone build; iceage3.ini overrides each.
    def("RSX_SCALE", "0.5");            // GPU-proven: 6 ms/frame at 640x360 vs 28 ms at 960x540, 70 ms at 1080
    def("PS3_AUDIO_BUF_MS", "160");     // 160 ms mixer queue (survives frame hitches cleanly)
    def("RSX_ANISO", "2");
    // Release defaults: disable noisy per-frame diagnostics / wait profiler overhead.
    def("RSX_HITCH_LOG", "0");
    def("RSX_VK_STATS", "0");
    def("PPU_WAITPROF", "0");
    // Landscape only.
    SDL_SetHint(SDL_HINT_ORIENTATIONS, "LandscapeLeft LandscapeRight");

    cellPad_set_host_input(touch_host_input, nullptr);
    fprintf(stderr, "[android] files %s\n", F.c_str());
    pthread_t th;
    if (pthread_create(&th, nullptr, rss_thread, nullptr) == 0) pthread_detach(th);

    char arg0[] = "IceAge3Recomp";
    std::string a1 = eboot;
    char* argv2[] = {arg0, a1.data(), nullptr};
    /* The wait profiler's printer: gatherers exist in the runtime, the
     * clock lives here. The thread checks PPU_WAITPROF each tick. */
    { pthread_t t;
      if (pthread_create(&t, nullptr, waitprof_timer, nullptr) == 0)
          pthread_detach(t);
      else fprintf(stderr, "[android] waitprof timer did not start\n"); }

    const int rc = game_main(2, argv2);

    long hwm, rss;
    rss_kb(&hwm, &rss);
    fprintf(stderr, "[mem] at exit: VmHWM %ld MB, VmRSS %ld MB\n", hwm / 1024, rss / 1024);
    LOGI("game exited with %d (VmHWM %ld MB)", rc, hwm / 1024);
    /* The game is done; the runtime's detached helpers (the stdio flusher,
     * the rss reporter) keep running, and the static teardown then destroys
     * mutexes they still lock -- Android's FORTIFY aborts on that ("pthread_
     * mutex_lock called on a destroyed mutex", round-5 log) after the game
     * already finished. Flush the logs and leave without the destructors. */
    fflush(nullptr);
    _exit(rc);
}
