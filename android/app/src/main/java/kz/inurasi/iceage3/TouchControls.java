package kz.inurasi.iceage3;

import android.app.Activity;
import android.content.Context;
import android.content.Intent;
import android.graphics.Canvas;
import android.graphics.Paint;
import android.graphics.Rect;
import android.graphics.RectF;
import android.graphics.Typeface;
import android.hardware.input.InputManager;
import android.os.Handler;
import android.os.Looper;
import android.view.InputDevice;
import android.view.MotionEvent;
import android.view.View;

import org.json.JSONObject;

import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.List;

/**
 * On-screen controls over the game (Stage 6): two floating sticks, the face buttons, the shoulders,
 * a D-pad, START / SELECT and R3. Their state reaches the game's pad port 0 through nativeTouchPad
 * (android_main.cpp -> cellPad.c's ps3_pad_touch_set, merged after a real controller), so the game
 * sees a plain PS3 pad. Hidden while a game controller is connected.
 *
 * Adapted from the MIT-licensed reference port's TouchControls.java (timboat/demons-souls-recomp)
 * with the Stage 6 additions: the layout (position + per-control scale) persists in
 * files/touch_layout.json, and an edit mode -- enabled by IA3_TOUCH_EDIT=1 in the same iceage3.ini
 * android_main.cpp reads -- lets the player drag controls, scale the selected one and set the global
 * opacity, saving back to that JSON.
 *
 * Layout fractions are of the screen's size, so one saved layout fits any resolution. The defaults
 * are the reference's proportional placement.
 */
public class TouchControls extends View implements InputManager.InputDeviceListener {
    static native void nativeTouchPad(int buttons, int sticks);
    static native int nativeFps();
    static native String nativeStats();
    static native int nativeApplyDisplay(String key, String value);
    static native void nativeAudioCapture(int seconds);

    // CELL_PAD_CTRL_* (libs/input/cellPad.h)
    static final int SELECT = 1, L3 = 1 << 1, R3 = 1 << 2, START = 1 << 3, UP = 1 << 4, RIGHT = 1 << 5,
            DOWN = 1 << 6, LEFT = 1 << 7, L2 = 1 << 8, R2 = 1 << 9, L1 = 1 << 10, R1 = 1 << 11,
            TRIANGLE = 1 << 12, CIRCLE = 1 << 13, CROSS = 1 << 14, SQUARE = 1 << 15;

    static final class Btn {
        final int mask; final String label; final boolean round; final String id;
        RectF r = new RectF();
        int pointer = -1;
        float scale = 1f;            // user scale of the default size
        float fx, fy;                // centre as a fraction of (w, h), persisted
        Btn(int mask, String label, boolean round, String id) {
            this.mask = mask; this.label = label; this.round = round; this.id = id;
        }
    }

    static final class Stick {
        int pointer = -1;
        float ox, oy, x, y;       // where the thumb landed, where it is now
        float homeX, homeY;       // pixels, from the persisted fraction
        float fx = -1f, fy = -1f; // home as a fraction of (w, h), persisted
        int ax = 128, ay = 128;   // 0..255
    }

    private final List<Btn> btns = new ArrayList<>();
    private final Stick ls = new Stick(), rs = new Stick();
    private final Paint fill = new Paint(Paint.ANTI_ALIAS_FLAG), line = new Paint(Paint.ANTI_ALIAS_FLAG),
            text = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Paint toolFill = new Paint(Paint.ANTI_ALIAS_FLAG), toolText = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final RectF chip = new RectF();          // the FPS readout pill
    private final Rect chipText = new Rect();        // measure for the pill's width
    private final RectF glow = new RectF();          // the pressed inner ring
    private float u = 100;        // a tenth of the height, in pixels
    private float stickR = 120;
    private int sentButtons = 0, sentSticks = 0x80808080;
    private final InputManager im;

    // ---- Stage 6 configuration ----
    private boolean editMode = false;      // IA3_TOUCH_EDIT=1 in files/iceage3.ini
    private boolean showFps = true;        // IA3_FPS=1: an on-screen frame counter
    private int fps = -1;                  // last value from nativeFps()
    private boolean fpsNativeUp = false;   // libmain.so has been seen alive
    private int opacity = 100;             // IA3_TOUCH_OPACITY, 0..100, saved in the JSON
    private static final int STICK_NONE = 0, STICK_LS = 1, STICK_RS = 2;
    private int selected = -1;             // index into btns, or -1 if a stick/nothing selected
    private int selectedStick = STICK_NONE;
    private int editPointerId = -1;        // active drag pointer in editMode
    private float stickScale = 1f;         // persisted multiplier for stickR (0.6..2.0)
    private String layoutPreset = "modern"; // "modern" (ergonomic, no overlaps) | "classic" (039fc09)
    private final File layoutFile, iniFile;
    private final RectF[] tool = new RectF[5];   // edit toolbar: scale +/-, opacity +/-, save
    private final String[] toolLabels = { "SIZE+", "SIZE-", "OP+", "OP-", "SAVE" };

    // ---- In-game settings (the gear beside the FPS chip) ----
    // The same rows the other recomp ports' overlays carry (demons souls:
    // Resume / Controls / Edit Layout / Scale / Opacity / Res / FPS): the
    // graphics resolution, the sound buffer, the controls themselves and a
    // log share. Values persist to the same iceage3.ini the launcher and
    // android_main.cpp read; rows that the engine re-reads only at boot say
    // so on the row. */
    private boolean panelOpen = false;
    private final RectF gearR = new RectF();
    private final RectF panelR = new RectF();

    /* One row of the settings list. Headers group it; items carry one main
     * line only -- the round-9 grey sub lines doubled the list height and the
     * menu stopped fitting in-game (round 10), so every row is single-line
     * like the other ports' menus. */
    private static final class Row {
        final boolean header;
        final String label;           /* the value lives in the label */
        final Runnable action;
        Row(boolean h, String l) { header = h; label = l; action = null; }
        Row(String l, Runnable a) { header = false; label = l; action = a; }
    }
    private final java.util.ArrayList<Row> rows = new java.util.ArrayList<>();
    private float panelScroll, panelScrollMax;      /* the list scrolls like the other ports' menus */
    private float panelFit = 1f;                    /* vertical shrink factor, see drawPanel() */
    private float btnScale = 1f;                    /* global УПРАВЛЕНИЕ size multiplier, persisted */
    private final java.util.HashSet<String> hidden = new java.util.HashSet<>();
    private int captureLeft;                        /* B-022: seconds left of the running audio capture */
    /* «Проверка файлов» (B-022): hash every game file on the device and write
     * filelist-sha256.txt next to the ini; «Отправить отчёт разработчику» carries
     * it, and tools/fs_digest_compare.py matches it against the ISO's own hashes. */
    private volatile int fcDone, fcTotal;
    private volatile String fcCur;
    private volatile boolean fcRun;
    private String fcResult;
    private int pPointer = -1;                      /* the finger on the list */
    private float pDownY, pScroll0;
    private boolean pMoved;
    private int pPressed = -1;                      /* the row under the finger, for the highlight */

    public TouchControls(Context ctx) {
        super(ctx);
        setFocusable(false);      // keys stay with SDL's surface
        setFocusableInTouchMode(false);
        btns.add(new Btn(CROSS, "✕", true, "cross"));
        btns.add(new Btn(CIRCLE, "○", true, "circle"));
        btns.add(new Btn(SQUARE, "□", true, "square"));
        btns.add(new Btn(TRIANGLE, "△", true, "triangle"));
        btns.add(new Btn(L1, "L1", false, "l1"));
        btns.add(new Btn(L2, "L2", false, "l2"));
        btns.add(new Btn(R1, "R1", false, "r1"));
        btns.add(new Btn(R2, "R2", false, "r2"));
        btns.add(new Btn(UP, "▲", true, "up"));
        btns.add(new Btn(DOWN, "▼", true, "down"));
        btns.add(new Btn(LEFT, "◀", true, "left"));
        btns.add(new Btn(RIGHT, "▶", true, "right"));
        btns.add(new Btn(SELECT, "SELECT", false, "select"));
        btns.add(new Btn(START, "START", false, "start"));
        btns.add(new Btn(L3, "L3", true, "l3"));
        btns.add(new Btn(R3, "R3", true, "r3"));
        line.setStyle(Paint.Style.STROKE);
        line.setStrokeWidth(getResources().getDisplayMetrics().density * 2.2f);
        text.setTextAlign(Paint.Align.CENTER);
        text.setTypeface(Typeface.DEFAULT_BOLD);
        text.setColor(0xFFFFFFFF);
        toolFill.setStyle(Paint.Style.FILL);
        toolText.setTextAlign(Paint.Align.CENTER);
        toolText.setColor(0xFFFFFFFF);
        File ext = ctx.getExternalFilesDir(null);
        layoutFile = new File(ext, "touch_layout.json");
        iniFile = new File(ext, "iceage3.ini");
        readIni();
        im = (InputManager) ctx.getSystemService(Context.INPUT_SERVICE);
        if (im != null) im.registerInputDeviceListener(this, new Handler(Looper.getMainLooper()));
        updateVisibility();
        // Refresh the FPS readout twice a second; the view only redraws when
        // the number actually changed, so this costs nothing while idle.
        final Handler ui = new Handler(Looper.getMainLooper());
        final Runnable tick = new Runnable() {
            @Override public void run() {
                pollFps();
                ui.postDelayed(this, 500);
            }
        };
        ui.postDelayed(tick, 500);
    }

    private String stats = null;           // RAM | internal res | frame ms, from nativeStats()

    /** nativeFps() lives in libmain.so, loaded when the game activity starts;
     *  before that the call would throw, so latch the first success once. */
    private void pollFps() {
        if (!showFps || !isShown()) return;
        try {
            int v = nativeFps();
            fpsNativeUp = true;
            if (v != fps || panelOpen) {
                fps = v;
                stats = nativeStats();   // "RAM .. MB | W x H | .. ms"
                invalidate();
            }
        } catch (UnsatisfiedLinkError notLoadedYet) {
            fpsNativeUp = false;
        }
    }

    /** IA3_TOUCH_EDIT / IA3_TOUCH_OPACITY from the same ini android_main.cpp reads. */
    private void readIni() {
        try (FileInputStream in = new FileInputStream(iniFile)) {
            byte[] buf = new byte[16384];
            int n = in.read(buf);
            String s = new String(buf, 0, Math.max(0, n), StandardCharsets.UTF_8);
            for (String line : s.split("\n")) {
                int eq = line.indexOf('=');
                if (eq <= 0) continue;
                String k = line.substring(0, eq).trim();
                String v = line.substring(eq + 1).trim();
                if (k.equals("IA3_TOUCH_EDIT")) editMode = v.equals("1");
                else if (k.equals("IA3_FPS")) showFps = !v.equals("0");
                else if (k.equals("IA3_TOUCH_OPACITY")) {
                    try { opacity = Math.max(1, Math.min(100, Integer.parseInt(v))); }
                    catch (NumberFormatException ignored) { }
                }
            }
        } catch (Exception ignored) { }   // no ini yet: defaults stand
    }

    /** touch_layout.json: persisted layout, see saveLayout(). */
    private void loadLayout() {
        try (FileInputStream in = new FileInputStream(layoutFile)) {
            byte[] b = new byte[16384];
            int n = in.read(b);
            JSONObject root = new JSONObject(new String(b, 0, Math.max(0, n), StandardCharsets.UTF_8));
            opacity = Math.max(1, Math.min(100, root.optInt("opacity", opacity)));
            btnScale = Math.max(0.5f, Math.min(2f, (float) root.optDouble("buttonScale", 1.0)));
            stickScale = Math.max(0.6f, Math.min(2f, (float) root.optDouble("stickScale", 1.0)));
            String preset = root.optString("layoutPreset", "modern");
            layoutPreset = "classic".equals(preset) ? "classic" : "modern";
            if ("classic".equals(layoutPreset) && getWidth() > 0 && getHeight() > 0)
                placeClassicDefaults(getWidth(), getHeight());
            JSONObject ctl = root.optJSONObject("controls");
            if (ctl != null)
                for (Btn bt : btns) {
                    JSONObject j = ctl.optJSONObject(bt.id);
                    if (j == null) continue;
                    bt.fx = clampFrac((float) j.optDouble("cx", bt.fx));
                    bt.fy = clampFrac((float) j.optDouble("cy", bt.fy));
                    bt.scale = Math.max(0.5f, Math.min(2.5f, (float) j.optDouble("scale", bt.scale)));
                }
            JSONObject sticks = root.optJSONObject("sticks");
            if (sticks != null) {
                JSONObject l = sticks.optJSONObject("ls");
                if (l != null) { ls.fx = clampFrac((float) l.optDouble("cx", ls.fx)); ls.fy = clampFrac((float) l.optDouble("cy", ls.fy)); }
                JSONObject r = sticks.optJSONObject("rs");
                if (r != null) { rs.fx = clampFrac((float) r.optDouble("cx", rs.fx)); rs.fy = clampFrac((float) r.optDouble("cy", rs.fy)); }
            }
            org.json.JSONArray ha = root.optJSONArray("hidden");
            hidden.clear();
            if (ha != null)
                for (int i = 0; i < ha.length(); i++) hidden.add(ha.optString(i));
        } catch (Exception ignored) { }   // no saved layout yet: the defaults stand
    }

    private static float clampFrac(float v) {
        if (Float.isNaN(v) || Float.isInfinite(v)) return 0.5f;
        return Math.max(0.02f, Math.min(0.98f, v));
    }

    /** Persisted layout: fractions, so one file fits every resolution. */
    void saveLayout() {
        try {
            JSONObject root = new JSONObject();
            root.put("opacity", opacity);
            root.put("buttonScale", btnScale);
            root.put("stickScale", stickScale);
            root.put("layoutPreset", layoutPreset);
            JSONObject ctl = new JSONObject();
            for (Btn bt : btns) {
                JSONObject j = new JSONObject();
                j.put("cx", bt.fx); j.put("cy", bt.fy); j.put("scale", bt.scale);
                ctl.put(bt.id, j);
            }
            root.put("controls", ctl);
            JSONObject sticks = new JSONObject();
            JSONObject l = new JSONObject(); l.put("cx", ls.fx); l.put("cy", ls.fy);
            JSONObject r = new JSONObject(); r.put("cx", rs.fx); r.put("cy", rs.fy);
            sticks.put("ls", l); sticks.put("rs", r);
            root.put("sticks", sticks);
            root.put("hidden", new org.json.JSONArray(new java.util.ArrayList<>(hidden)));
            try (FileOutputStream out = new FileOutputStream(layoutFile)) {
                out.write(root.toString().getBytes(StandardCharsets.UTF_8));
            }
        } catch (Exception ignored) { }
    }

    /** Let go of everything (activity pause): no button sticks on the way back. */
    public void releaseAll() {
        for (Btn b : btns) b.pointer = -1;
        letGo(ls); letGo(rs);
        send();
        invalidate();
    }

    // ---- in-game settings: ini helpers, rows, drawing, input ----

    /** A single KEY=VALUE from files/iceage3.ini (the launcher's file). */
    private String iniValue(String key, String def) {
        try (FileInputStream in = new FileInputStream(iniFile)) {
            byte[] buf = new byte[16384];
            int n = in.read(buf);
            String s = new String(buf, 0, Math.max(0, n), StandardCharsets.UTF_8);
            for (String line : s.split("\n")) {
                int eq = line.indexOf('=');
                if (eq <= 0) continue;
                if (line.substring(0, eq).trim().equals(key)) {
                    String v = line.substring(eq + 1).trim();
                    return v.isEmpty() ? def : v;
                }
            }
        } catch (Exception ignored) { }
        return def;
    }

    /** KEY=VALUE into the same ini: replaced in place, appended when absent,
     * removed when the value is null (the key falls back to the runtime's
     * default -- that is what "Авто" means for the rotation). */
    private void iniWrite(String key, String value) {
        try {
            java.util.ArrayList<String> lines = new java.util.ArrayList<>();
            boolean found = false;
            if (iniFile.isFile()) {
                try (java.io.BufferedReader r = new java.io.BufferedReader(
                        new java.io.InputStreamReader(new FileInputStream(iniFile), StandardCharsets.UTF_8))) {
                    String line;
                    while ((line = r.readLine()) != null) {
                        int eq = line.indexOf('=');
                        if (eq > 0 && line.substring(0, eq).trim().equals(key)) {
                            found = true;
                            if (value != null) lines.add(key + "=" + value);
                        } else lines.add(line);
                    }
                }
            }
            if (!found && value != null) lines.add(key + "=" + value);
            try (java.io.Writer w = new java.io.OutputStreamWriter(
                    new FileOutputStream(iniFile), StandardCharsets.UTF_8)) {
                for (String line : lines) w.write(line + "\n");
            }
        } catch (Exception ignored) { }
    }

    private String graphicsName() {
        float f;
        try { f = Float.parseFloat(iniValue("RSX_SCALE", "0.5")); } catch (Exception e) { f = 0.5f; }
        if (f <= 0.6f) return "640x360";
        if (f <= 0.9f) return "960x540";
        if (f <= 1.2f) return "1280x720";
        return "1920x1080";
    }

    private String presetName() {
        float f;
        try { f = Float.parseFloat(iniValue("RSX_SCALE", "0.5")); } catch (Exception e) { f = 0.5f; }
        if (f <= 0.6f) return "Быстрая";
        if (f <= 0.9f) return "Стандарт";
        return "Красивая";
    }

    /** What the graphics rows honestly do: the internal render size changes
     * at once (the engine rebuilds its targets, g_rsx_display_reload); the
     * on-screen window size does not change. FPS follows only while the GPU
     * is the bottleneck -- the device measured 70 ms of GPU a frame at
     * 1920x1080 and 6 ms at 640x360, so the presets carry the sizes in
     * their names. */
    private void applyGraphics(String scale) {
        iniWrite("RSX_SCALE", scale);
        try { nativeApplyDisplay("RSX_SCALE", scale); } catch (UnsatisfiedLinkError notLoadedYet) { }
        rebuildRows();
    }

    private String vsyncName() {
        return "0".equals(iniValue("RSX_VSYNC", "1")) ? "Выкл" : "Вкл";
    }

    private void applyVsync(String v) {
        iniWrite("RSX_VSYNC", v);
        try { nativeApplyDisplay("RSX_VSYNC", v); } catch (UnsatisfiedLinkError notLoadedYet) { }
        rebuildRows();
    }

    private String rotationName() {
        String v = iniValue("PS3RECOMP_VK_ROT", "");
        return v.isEmpty() ? "Авто" : v + "°";
    }

    /** The panel's own remedy for a sideways frame: force the pre-rotation
     * direction (or hand it back to the surface's transform). The engine
     * remakes the swap chain and the present maps through the new turn at
     * once; the value persists. */
    private void applyRotation() {
        String cur = iniValue("PS3RECOMP_VK_ROT", "");
        String next;
        if (cur.isEmpty()) next = "0";
        else if (cur.equals("0")) next = "90";
        else if (cur.equals("90")) next = "270";
        else if (cur.equals("270")) next = "180";
        else next = "";
        iniWrite("PS3RECOMP_VK_ROT", next.isEmpty() ? null : next);
        try { nativeApplyDisplay("PS3RECOMP_VK_ROT", next); } catch (UnsatisfiedLinkError notLoadedYet) { }
        rebuildRows();
    }

    private String verboseName() {
        return "1".equals(iniValue("PS3_VERBOSE", "0")) ? "Вкл" : "Выкл";
    }

    private void rebuildRows() {
        rows.clear();
        rows.add(new Row(true, "ГРАФИКА"));
        rows.add(new Row("Графика: " + graphicsName(), () -> {
            String g = graphicsName();
            applyGraphics(g.equals("640x360") ? "0.75" : g.equals("960x540") ? "1.0"
                        : g.equals("1280x720") ? "1.5" : "0.5");
        }));
        rows.add(new Row("Пресет: " + presetName(), () -> {
            String p = presetName();
            if (p.equals("Быстрая")) { applyGraphics("0.75"); iniWrite("RSX_ANISO", "2"); }
            else if (p.equals("Стандарт")) { applyGraphics("1.0"); iniWrite("RSX_ANISO", "4"); }
            else { applyGraphics("0.5"); iniWrite("RSX_ANISO", "1"); }
            rebuildRows();
        }));
        rows.add(new Row("VSync: " + vsyncName(), () -> {
            applyVsync(vsyncName().equals("Вкл") ? "0" : "1");
        }));
        rows.add(new Row("Поворот: " + rotationName(), this::applyRotation));
        rows.add(new Row(true, "ЗВУК И УПРАВЛЕНИЕ"));
        rows.add(new Row("Звук: " + iniValue("PS3_AUDIO_BUF_MS", "160") + " мс буфер", () -> {
            String cur = iniValue("PS3_AUDIO_BUF_MS", "160");
            iniWrite("PS3_AUDIO_BUF_MS", cur.equals("160") ? "80" : cur.equals("80") ? "40" : "160");
            rebuildRows();
        }));
        rows.add(new Row("Раскладка", () -> {
            panelOpen = false;
            for (Btn b : btns) b.pointer = -1;   // the editor never presses the game's buttons
            letGo(ls); letGo(rs);
            send();                              // cleared mask out while still in play mode
            selected = -1; selectedStick = STICK_NONE; editPointerId = -1;
            editMode = true;
            invalidate();
        }));
        rows.add(new Row("База: " + ("classic".equals(layoutPreset) ? "Классика (039fc09)" : "Удобная (без наложений)"),
                this::toggleLayoutPreset));
        rows.add(new Row("Размер кнопок: " + Math.round(btnScale * 100) + "%", () -> {
            btnScale = btnScale >= 1.29f ? 0.85f : btnScale >= 1.14f ? 1.3f
                     : btnScale >= 0.99f ? 1.15f : 1f;
            applyLayout(getWidth(), getHeight());
            saveLayout();
            rebuildRows();
        }));
        rows.add(new Row("Сброс раскладки", this::resetLayout));
        rows.add(new Row(layoutModeLabel(), this::toggleLayoutMode));
        rows.add(new Row("Прозрачность: " + opacity + "%", () -> {
            opacity = opacity >= 100 ? 30 : opacity >= 70 ? 100 : opacity >= 50 ? 70 : 50;
            iniWrite("IA3_TOUCH_OPACITY", String.valueOf(opacity));
            saveLayout();
            rebuildRows();
        }));
        rows.add(new Row(true, "СИСТЕМА"));
        rows.add(new Row(captureLabel(), () -> {
            if (captureLeft > 0) return;                 // a capture is running
            try {
                nativeAudioCapture(15);
                captureLeft = 15;
                new Thread(() -> {
                    while (captureLeft > 0) {
                        try { Thread.sleep(1000); } catch (InterruptedException ignored) { return; }
                        captureLeft--;
                        if (panelOpen) rebuildRowsLater();
                    }
                    if (panelOpen) rebuildRowsLater();
                }).start();
            } catch (UnsatisfiedLinkError notLoadedYet) { }
            rebuildRows();
        }));
        rows.add(new Row("Диагностика: " + (stats != null ? stats.replace("|", " · ") : "…"),
                () -> { stats = pollStats(); rebuildRows(); }));
        rows.add(new Row(fileCheckLabel(), this::startFileCheck));
        rows.add(new Row("Отправить отчёт разработчику", this::exportZip));
        rows.add(new Row("Лог текстом", this::sendLog));
        rows.add(new Row("Подробный лог: " + verboseName(), () -> {
            iniWrite("PS3_VERBOSE", verboseName().equals("Вкл") ? "0" : "1");
            rebuildRows();
        }));
        rows.add(new Row("Выход", () -> {
            panelOpen = false;
            ((Activity) getContext()).finishAndRemoveTask();
            android.os.Process.killProcess(android.os.Process.myPid());
        }));
        rows.add(new Row("Закрыть", () -> { panelOpen = false; invalidate(); }));
        panelScroll = 0; panelScrollMax = 0;
    }

    /** The capture row: countdown while the files are being written. */
    private String captureLabel() {
        return captureLeft > 0 ? "Захват звука: идёт (" + captureLeft + " с)"
                               : "Захват звука: 15 с";
    }

    /** Switch between the ergonomic modern default and the classic 039fc09 layout. */
    private void toggleLayoutPreset() {
        layoutPreset = "classic".equals(layoutPreset) ? "modern" : "classic";
        for (Btn b : btns) b.scale = 1f;
        stickScale = 1f;
        placeDefaults(getWidth(), getHeight());
        applyLayout(getWidth(), getHeight());
        saveLayout();
        rebuildRows();
        invalidate();
    }

    /** УПРАВЛЕНИЕ: «простая» keeps only what a platformer uses (D-pad, face
     * buttons, left stick) with larger buttons; one tap switches back. */
    private String layoutModeLabel() {
        return hidden.isEmpty() ? "Раскладка: полная"
                                : "Раскладка: простая (крупнее кнопки)";
    }

    private void toggleLayoutMode() {
        if (hidden.isEmpty()) {
            for (String id : new String[] {"l1", "l2", "r1", "r2", "select", "start", "l3", "r3", "rs"})
                hidden.add(id);
        } else {
            hidden.clear();
        }
        for (Btn b : btns)
            if (hidden.contains(b.id) && b.pointer >= 0) b.pointer = -1;
        if (hidden.contains("rs") && rs.pointer >= 0) letGo(rs);
        send();   // the released controls must not stay pressed in the game
        applyLayout(getWidth(), getHeight());
        saveLayout();
        rebuildRows();
        invalidate();
    }

    /** СИСТЕМА → «Проверка файлов»: SHA-256 of every game file on the device,
     * written to files/filelist-sha256.txt in the same format the CI's
     * iso-bank-sha256.txt uses — tools/fs_digest_compare.py then says per file
     * whether the device copy matches the ISO (B-022 data-vs-code, decisive). */
    private String fileCheckLabel() {
        if (fcRun) return "Проверка файлов: " + fcDone + "/" + fcTotal
                          + (fcCur != null ? " (" + fcCur + ")" : "");
        return fcResult != null ? fcResult : "Проверка файлов игры";
    }

    private void startFileCheck() {
        if (fcRun) return;
        fcRun = true; fcDone = 0; fcTotal = 0; fcCur = null;
        File ext = iniFile.getParentFile();
        final File root = new File(ext, "game/PS3_GAME/USRDIR");
        final File out = new File(ext, "filelist-sha256.txt");
        new Thread(() -> {
            java.util.ArrayList<File> files = new java.util.ArrayList<>();
            collect(root, files);
            java.util.TreeMap<String, File> byRel = new java.util.TreeMap<>();
            for (int i = 0; i < files.size(); i++)
                byRel.put(root.toPath().relativize(files.get(i).toPath()).toString().replace('\\', '/'), files.get(i));
            fcTotal = byRel.size();
            try (java.io.PrintWriter pw = new java.io.PrintWriter(
                    new java.io.OutputStreamWriter(
                            new java.io.BufferedOutputStream(new FileOutputStream(out), 1 << 16),
                            StandardCharsets.UTF_8), false)) {
                for (java.util.Map.Entry<String, File> e : byRel.entrySet()) {
                    fcCur = e.getKey();
                    java.security.MessageDigest md;
                    try { md = java.security.MessageDigest.getInstance("SHA-256"); }
                    catch (Exception x) { fcRun = false; return; }
                    long size = 0;
                    try (FileInputStream in = new FileInputStream(e.getValue())) {
                        byte[] buf = new byte[1 << 18];
                        int n;
                        while ((n = in.read(buf)) > 0) { md.update(buf, 0, n); size += n; }
                    } catch (Exception x) {
                        continue;   // unreadable file: skip, the size 0 will show it
                    }
                    StringBuilder hex = new StringBuilder(64);
                    for (byte b : md.digest())
                        hex.append("0123456789abcdef".charAt((b >> 4) & 15)).append("0123456789abcdef".charAt(b & 15));
                    pw.print(hex + "  " + size + "  " + e.getKey() + "\n");
                    fcDone++;
                }
            } catch (Exception ignored) { }
            fcCur = null; fcRun = false;
            fcResult = "Проверка файлов: готово (" + fcDone + "/" + fcTotal + ") — отправьте отчёт";
            rebuildRowsLater();
        }, "file-check").start();
        rebuildRows();
    }

    private void collect(File dir, java.util.ArrayList<File> out) {
        File[] ls = dir.listFiles();
        if (ls == null) return;
        for (File f : ls) {
            if (f.isDirectory()) collect(f, out);
            else out.add(f);
        }
    }

    /** rebuildRows() from a non-UI thread (the capture countdown). */
    private void rebuildRowsLater() {
        post(() -> { rebuildRows(); invalidate(); });
    }

    private String pollStats() {
        try { return nativeStats(); } catch (UnsatisfiedLinkError e) { return null; }
    }

    /** The whole diagnostics bundle as one zip: the boot half and the tail of
     * the engine log (a recreation's swap-chain line sits in the half the
     * tail alone misses), the run log's tail, the ini, the layout and the
     * device constants -- one tap shares it through DiagProvider, no storage
     * permission. */
    private void exportZip() {
        panelOpen = false;
        File out = kz.inurasi.iceage3.DiagProvider.diagZip(getContext());
        try (java.util.zip.ZipOutputStream z = new java.util.zip.ZipOutputStream(
                new java.io.FileOutputStream(out))) {
            java.util.zip.ZipEntry dev = new java.util.zip.ZipEntry("device.txt");
            z.putNextEntry(dev);
            z.write(("model=" + android.os.Build.MODEL
                    + "\nandroid=" + android.os.Build.VERSION.RELEASE
                    + "\nsdk=" + android.os.Build.VERSION.SDK_INT
                    + "\nhardware=" + android.os.Build.HARDWARE
                    + "\ncores=" + Runtime.getRuntime().availableProcessors()
                    + "\nmemTotalMB=" + totalMemMb()
                    + "\n").getBytes(StandardCharsets.UTF_8));
            z.closeEntry();
            zipOne(z, iniFile, "iceage3.ini", false);
            File dir = iniFile.getParentFile();
            zipOne(z, new File(dir, "touch_layout.json"), "touch_layout.json", false);
            File logs = new File(dir, "logs");
            File err = new File(logs, "last_run_err.txt");
            zipOne(z, err, "logs/last_run_err_head.txt", true);
            zipOne(z, err, "logs/last_run_err_tail.txt", false);
            zipOne(z, new File(logs, "last_run_out.txt"), "logs/last_run_out_tail.txt", false);
            // B-022 evidence: the raw captures, when one was taken. Both are
            // bounded (15 s ≈ 5.7 MB each) and only exist after a capture.
            zipFull(z, new File(dir, "audio_capture_mix.raw"), "audio_capture_mix.raw");
            zipFull(z, new File(dir, "audio_capture_port0.raw"), "audio_capture_port0.raw");
            // B-022: the device-side file digests («Проверка файлов»), when taken.
            zipFull(z, new File(dir, "filelist-sha256.txt"), "filelist-sha256.txt");
        } catch (Exception e) {
            android.widget.Toast.makeText(getContext(),
                    "Не удалось собрать архив: " + e, android.widget.Toast.LENGTH_LONG).show();
            return;
        }
        try {
            Intent i = new Intent(Intent.ACTION_SEND);
            i.setType("application/zip");
            i.putExtra(Intent.EXTRA_SUBJECT, "Ice Age 3 recomp diagnostics");
            i.putExtra(Intent.EXTRA_STREAM, kz.inurasi.iceage3.DiagProvider.shareUri());
            i.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);
            getContext().startActivity(Intent.createChooser(i, "Отправить отчёт"));
        } catch (Exception e) {
            android.widget.Toast.makeText(getContext(),
                    "Архив: " + out.getAbsolutePath(), android.widget.Toast.LENGTH_LONG).show();
        }
        invalidate();
    }

    private long totalMemMb() {
        android.app.ActivityManager.MemoryInfo mi = new android.app.ActivityManager.MemoryInfo();
        ((android.app.ActivityManager) getContext().getSystemService(Context.ACTIVITY_SERVICE))
                .getMemoryInfo(mi);
        return mi.totalMem / (1024 * 1024);
    }

    /** A head or a tail of a file, capped so the zip carries what a report
     * needs and not everything ever printed. */
    /** A full copy of a small binary file (the audio captures); skipped when absent. */
    private void zipFull(java.util.zip.ZipOutputStream z, File f, String name) {
        if (!f.isFile()) return;
        try (java.io.FileInputStream in = new java.io.FileInputStream(f)) {
            z.putNextEntry(new java.util.zip.ZipEntry(name));
            byte[] buf = new byte[65536];
            int n;
            while ((n = in.read(buf)) > 0) z.write(buf, 0, n);
            z.closeEntry();
        } catch (Exception ignored) { }
    }

    private void zipOne(java.util.zip.ZipOutputStream z, File f, String name, boolean head) {
        if (!f.isFile()) return;
        try (java.io.RandomAccessFile r = new java.io.RandomAccessFile(f, "r")) {
            long len = r.length();
            byte[] buf = new byte[200000];
            int n;
            if (head) { r.seek(0); n = r.read(buf); }
            else { r.seek(Math.max(0, len - 200000)); n = r.read(buf); }
            z.putNextEntry(new java.util.zip.ZipEntry(name));
            z.write(buf, 0, Math.max(0, n));
            z.closeEntry();
        } catch (Exception ignored) { }
    }

    /** The log tail as a share intent (a FileProvider would need a manifest
     * entry; the tail as text carries everything a report needs). */
    private void sendLog() {
        StringBuilder b = new StringBuilder();
        for (String name : new String[] {"logs/last_run_err.txt", "logs/last_run_out.txt"}) {
            File f = new File(iniFile.getParentFile(), name);
            try (java.io.RandomAccessFile r = new java.io.RandomAccessFile(f, "r")) {
                long len = r.length();
                r.seek(Math.max(0, len - 12000));
                byte[] buf = new byte[12000];
                int n = r.read(buf);
                b.append("=== ").append(name).append(" ===\n")
                 .append(new String(buf, 0, Math.max(0, n), StandardCharsets.UTF_8)).append("\n");
            } catch (Exception ignored) { }
        }
        panelOpen = false;
        invalidate();
        Intent i = new Intent(Intent.ACTION_SEND);
        i.setType("text/plain");
        i.putExtra(Intent.EXTRA_SUBJECT, "Ice Age 3 recomp log");
        i.putExtra(Intent.EXTRA_TEXT, b.toString());
        getContext().startActivity(Intent.createChooser(i, "Отправить лог"));
    }

    /** Height of one list row: base height × the fit factor. drawPanel and
     * rowAt() both call this, so taps can never drift from what is drawn. */
    private float rowH(Row r) { return (r.header ? 0.5f : 0.88f) * u * panelFit; }

    /** Draws one line, shrinking it until it fits the width -- the guarantee
     * that no menu text ever runs off the screen (the round-7 sub lines did
     * on every device wider than a tablet). */
    private void drawFitted(Canvas c, String t, float x, float y, float size, float maxW, int color) {
        text.setTextSize(size);
        final float tw = text.measureText(t);
        if (tw > maxW && tw > 0) text.setTextSize(Math.max(size * 0.55f, size * maxW / tw));
        text.setColor(color);
        c.drawText(t, x, y, text);
    }

    private void drawPanel(Canvas c) {
        final float w = getWidth(), h = getHeight();
        fill.setColor(alpha(0xE6141A22));
        line.setColor(alpha(0x90FFFFFF));
        panelR.set(w * 0.03f, h * 0.05f, w * 0.97f, h * 0.95f);
        final float rad = 0.35f * u;
        c.drawRoundRect(panelR, rad, rad, fill);
        c.drawRoundRect(panelR, rad, rad, line);

        /* Round-10 vertical fit: at the base heights the 18-row list was
         * ~14u tall against a 9u panel, so every menu visit opened mid-scroll
         * and the user read it as "the menu does not fit the screen". Shrink
         * the rows by exactly the factor that makes the WHOLE list fit, with
         * a floor of 55% so rows stay tappable; only past that floor (very
         * long lists) does the scrollbar return. drawPanel and rowAt share
         * rowH() so taps can never drift from what is drawn. */
        final float pad = 0.3f * u, padX = 0.45f * u;
        final float viewTop = panelR.top + pad, viewBot = panelR.bottom - pad;
        final float viewH = viewBot - viewTop;
        float baseH = pad;
        for (Row r : rows) baseH += (r.header ? 0.5f : 0.88f) * u;
        panelFit = baseH > viewH ? Math.max(0.55f, viewH / baseH) : 1f;
        float contentH = baseH * panelFit;
        panelScrollMax = Math.max(0, contentH - viewH);
        if (panelScroll > panelScrollMax) panelScroll = panelScrollMax;
        if (panelScroll < 0) panelScroll = 0;

        final float baseText = text.getTextSize();
        final Paint.Align baseAlign = text.getTextAlign();
        /* g13 screenshot root cause: the shared paint is CENTER-aligned (the
         * FPS chip and the gear want that), so a label anchored at the left
         * padding was CENTERED on its anchor -- half of it drawn LEFT of the
         * panel and clipped ("Графика: 640x360" showed as "ика: 640x360").
         * Panel text is left-aligned from here on. */
        text.setTextAlign(Paint.Align.LEFT);
        c.save();
        c.clipRect(panelR.left, viewTop, panelR.right, viewBot);
        float y = viewTop - panelScroll;
        for (int i = 0; i < rows.size(); i++) {
            final Row r = rows.get(i);
            final float rh = rowH(r);
            if (y + rh >= viewTop && y <= viewBot) {
                if (r.header) {
                    float hs = Math.min(0.26f * u, rh * 0.62f);
                    drawFitted(c, r.label, panelR.left + padX, y + rh / 2f + hs * 0.35f, hs,
                               panelR.width() - 2 * padX, 0xFF7C8A9C);
                } else {
                    if (i == pPressed) {
                        fill.setColor(alpha(0x2E7FD4FF));
                        c.drawRoundRect(panelR.left + 0.15f * u, y + 0.04f * u,
                                        panelR.right - 0.15f * u, y + rh - 0.04f * u, 0.18f * u, 0.18f * u, fill);
                    }
                    float ls = Math.min(0.35f * u, rh * 0.52f);
                    drawFitted(c, r.label, panelR.left + padX, y + rh / 2f + ls * 0.35f, ls,
                               panelR.width() - 2 * padX - 0.5f * u, 0xFFE8EDF4);
                    text.setTextSize(Math.min(0.4f * u, rh * 0.5f));  /* every actionable row points right */
                    text.setColor(0xFF6E829B);
                    text.setTextAlign(Paint.Align.CENTER);
                    c.drawText("\u203a", panelR.right - padX - 0.3f * u, y + rh / 2f + text.getTextSize() * 0.35f, text);
                    text.setTextAlign(Paint.Align.LEFT);
                }
            }
            y += rh;
        }
        c.restore();
        text.setTextAlign(baseAlign);
        if (panelScrollMax > 0) {
            float barH = Math.max(0.6f * u, (viewBot - viewTop) * (viewBot - viewTop) / contentH);
            float barY = viewTop + (viewBot - viewTop - barH) * (panelScroll / panelScrollMax);
            fill.setColor(alpha(0x60FFFFFF));
            c.drawRoundRect(panelR.right - 0.12f * u, barY, panelR.right - 0.05f * u, barY + barH,
                            0.04f * u, 0.04f * u, fill);
        }
        text.setTextSize(baseText);
    }

    /** The settings row under a point, in list coordinates (scroll included). */
    private int rowAt(float x, float y) {
        if (!panelR.contains(x, y)) return -1;
        final float pad = 0.3f * u;
        final float cy = y - (panelR.top + pad) + panelScroll;
        float acc = 0;
        for (int i = 0; i < rows.size(); i++) {
            final float rh = rowH(rows.get(i));
            if (cy >= acc && cy < acc + rh) return i;
            acc += rh;
        }
        return -1;
    }

    private void place(int mask, float cx, float cy, float bw, float bh, float screenW, float screenH) {
        for (Btn b : btns) if (b.mask == mask) {
            b.fx = clampFrac(cx / Math.max(1f, screenW));
            b.fy = clampFrac(cy / Math.max(1f, screenH));
            b.r.set(cx - bw / 2f, cy - bh / 2f, cx + bw / 2f, cy + bh / 2f);
        }
    }

    @Override
    protected void onSizeChanged(int w, int h, int ow, int oh) {
        placeDefaults(w, h);                                       // built-in fractions first
        loadLayout();                                              // saved layout over the defaults
        applyLayout(w, h);
        // Settings gear top-right: completely clear of the modern shoulders (y >= 1.24u)
        gearR.set(w - 1.15f * u, 0.20f * u, w - 0.20f * u, 1.15f * u);
        text.setTextSize(0.38f * u);
        line.setStrokeWidth(Math.max(2f, 0.04f * u));
        toolText.setTextSize(0.3f * u);
        toolFill.setStrokeWidth(Math.max(2f, 0.04f * u));
        float tw = 1.5f * u, th = 0.7f * u;
        for (int i = 0; i < tool.length; i++)
            tool[i] = new RectF(w / 2f + (i - 2.5f) * (tw + 0.2f * u), 0.25f * u,
                                w / 2f + (i - 1.5f) * (tw + 0.2f * u), 0.25f * u + th);
    }

    /** Re-derive the pixel rectangles from the persisted fractions and scales. */
    private void applyLayout(int w, int h) {
        // Simple mode genuinely enlarges the remaining platformer buttons by 1.20x
        // without mutating the player's saved btnScale.
        final float simpleBoost = hidden.isEmpty() ? 1f : 1.20f;
        final float baseStick = "classic".equals(layoutPreset) ? 1.30f * u : 1.25f * u;
        stickR = Math.max(0.6f * u, Math.min(2.5f * u, baseStick * stickScale));
        for (Btn b : btns) {
            float bw = defaultW(b), bh = defaultH(b);
            float k = b.scale * btnScale * (hidden.contains(b.id) ? 1f : simpleBoost);
            bw *= k; bh *= k;
            b.r.set(b.fx * w - bw / 2f, b.fy * h - bh / 2f, b.fx * w + bw / 2f, b.fy * h + bh / 2f);
        }
        ls.homeX = ls.fx * w; ls.homeY = ls.fy * h;
        rs.homeX = rs.fx * w; rs.homeY = rs.fy * h;
    }

    /** УПРАВЛЕНИЕ → Сброс раскладки: drop the persisted layout and rebuild
     * the built-in ergonomic placement live, then persist it as the new baseline. */
    private void resetLayout() {
        layoutFile.delete();
        hidden.clear();
        for (Btn b : btns) b.scale = 1f;
        btnScale = 1f;
        stickScale = 1f;
        opacity = 100;
        layoutPreset = "modern";
        iniWrite("IA3_TOUCH_OPACITY", "100");
        placeDefaults(getWidth(), getHeight());
        applyLayout(getWidth(), getHeight());
        panelScroll = 0;
        saveLayout();
        rebuildRows();
        invalidate();
    }

    /** Built-in placement selected by layoutPreset ("modern" ergonomic default
     * or "classic" 039fc09). Verified zero-overlap on 4:3, 16:9, 19.5:9, 20:9, 21:9. */
    private void placeDefaults(int w, int h) {
        if ("classic".equals(layoutPreset)) {
            placeClassicDefaults(w, h);
        } else {
            placeModernDefaults(w, h);
        }
    }

    /** Modern ergonomic layout:
     *  - Top bar: FPS (left), SELECT/START (center), ⚙ gear (right) — no shoulder overlap!
     *  - Shoulders side-by-side below the top bar (L2/L1 left, R1/R2 right)
     *  - Roomy D-pad (0.88u) on left, large thumb-arc face buttons (1.18u) on right
     *  - Optional L3/R3 tucked cleanly near bottom center-sides
     *  - Floating stick homes well separated from buttons */
    private void placeModernDefaults(int w, int h) {
        u = h / 10f;
        stickR = 1.25f * u * stickScale;
        // Face diamond (right bottom): generous thumb-roll spacing
        float fb = 1.22f * u, fr = 1.18f * u;
        float fx = w - 2.35f * u, fy = h - 2.85f * u;
        place(TRIANGLE, fx, fy - fb, fr, fr, w, h);
        place(CROSS,    fx, fy + fb, fr, fr, w, h);
        place(SQUARE,   fx - fb, fy, fr, fr, w, h);
        place(CIRCLE,   fx + fb, fy, fr, fr, w, h);
        // L3 / R3 (hidden in simple mode)
        place(L3, 4.95f * u,     h - 1.30f * u, 0.90f * u, 0.90f * u, w, h);
        place(R3, w - 4.75f * u, h - 1.30f * u, 0.90f * u, 0.90f * u, w, h);
        // Shoulders side-by-side below FPS chip & ⚙ gear (zero overlap!)
        float sw = 1.65f * u, sh = 0.82f * u, sy = 1.65f * u;
        place(L2, 1.25f * u,     sy, sw, sh, w, h);
        place(L1, 3.15f * u,     sy, sw, sh, w, h);
        place(R1, w - 3.15f * u, sy, sw, sh, w, h);
        place(R2, w - 1.25f * u, sy, sw, sh, w, h);
        // D-pad (left middle): comfortable cross
        float dx = 1.95f * u, dy = 4.15f * u, db = 0.96f * u, dr = 0.88f * u;
        place(UP,    dx, dy - db, dr, dr, w, h);
        place(DOWN,  dx, dy + db, dr, dr, w, h);
        place(LEFT,  dx - db, dy, dr, dr, w, h);
        place(RIGHT, dx + db, dy, dr, dr, w, h);
        // SELECT / START top center
        place(SELECT, w / 2f - 1.20f * u, 0.68f * u, 1.65f * u, 0.65f * u, w, h);
        place(START,  w / 2f + 1.20f * u, 0.68f * u, 1.65f * u, 0.65f * u, w, h);
        // Floating stick homes
        ls.homeX = 2.75f * u;     ls.homeY = h - 2.45f * u;
        ls.fx = clampFrac(ls.homeX / Math.max(1f, w)); ls.fy = clampFrac(ls.homeY / Math.max(1f, h));
        rs.homeX = w - 5.35f * u; rs.homeY = h - 4.95f * u;
        rs.fx = clampFrac(rs.homeX / Math.max(1f, w)); rs.fy = clampFrac(rs.homeY / Math.max(1f, h));
    }

    /** Original 039fc09 placement kept as one-tap selectable classic preset. */
    private void placeClassicDefaults(int w, int h) {
        u = h / 10f;
        stickR = 1.3f * u * stickScale;
        float fb = 1.05f * u, fr = 1.1f * u;
        float fx = w - 2.3f * u, fy = h - 2.6f * u;
        place(TRIANGLE, fx, fy - fb, fr, fr, w, h);
        place(CROSS,    fx, fy + fb, fr, fr, w, h);
        place(SQUARE,   fx - fb, fy, fr, fr, w, h);
        place(CIRCLE,   fx + fb, fy, fr, fr, w, h);
        place(L3, 4.95f * u,     h - 1.0f * u, 0.9f * u, 0.9f * u, w, h);
        place(R3, fx - 2.4f * u, h - 1.0f * u, 0.9f * u, 0.9f * u, w, h);
        float sw = 1.7f * u, sh = 0.85f * u;
        place(L2, 1.3f * u,     0.75f * u, sw, sh, w, h);
        place(L1, 1.3f * u,     1.85f * u, sw, sh, w, h);
        place(R2, w - 1.3f * u, 0.75f * u, sw, sh, w, h);
        place(R1, w - 1.3f * u, 1.85f * u, sw, sh, w, h);
        float dx = 1.9f * u, dy = 4.3f * u, db = 0.8f * u, dr = 0.75f * u;
        place(UP,    dx, dy - db, dr, dr, w, h);
        place(DOWN,  dx, dy + db, dr, dr, w, h);
        place(LEFT,  dx - db, dy, dr, dr, w, h);
        place(RIGHT, dx + db, dy, dr, dr, w, h);
        place(SELECT, w / 2f - 1.1f * u, 0.55f * u, 1.7f * u, 0.65f * u, w, h);
        place(START,  w / 2f + 1.1f * u, 0.55f * u, 1.7f * u, 0.65f * u, w, h);
        ls.homeX = 3.4f * u;     ls.homeY = h - 2.4f * u;
        ls.fx = clampFrac(ls.homeX / Math.max(1f, w)); ls.fy = clampFrac(ls.homeY / Math.max(1f, h));
        rs.homeX = w - 5.6f * u; rs.homeY = h - 4.6f * u;
        rs.fx = clampFrac(rs.homeX / Math.max(1f, w)); rs.fy = clampFrac(rs.homeY / Math.max(1f, h));
    }

    /** The default size each control had before the user's scale, in u units. */
    private float defaultW(Btn b) {
        final boolean classic = "classic".equals(layoutPreset);
        switch (b.mask) {
            case L2: case R2: case L1: case R1: return (classic ? 1.7f : 1.65f) * u;
            case SELECT: case START: return (classic ? 1.7f : 1.65f) * u;
            case UP: case DOWN: case LEFT: case RIGHT: return (classic ? 0.75f : 0.88f) * u;
            case L3: case R3: return 0.9f * u;
            default: return (classic ? 1.1f : 1.18f) * u;        // face buttons
        }
    }

    private float defaultH(Btn b) {
        final boolean classic = "classic".equals(layoutPreset);
        switch (b.mask) {
            case L2: case R2: case L1: case R1: return (classic ? 0.85f : 0.82f) * u;
            case SELECT: case START: return 0.65f * u;
            case UP: case DOWN: case LEFT: case RIGHT: return (classic ? 0.75f : 0.88f) * u;
            case L3: case R3: return 0.9f * u;
            default: return (classic ? 1.1f : 1.18f) * u;
        }
    }

    private Btn hit(float x, float y) {
        float slack = 0.15f * u;
        for (Btn b : btns) {
            if (hidden.contains(b.id)) continue;   // «Раскладка: простая» hides it
            if (x >= b.r.left - slack && x <= b.r.right + slack && y >= b.r.top - slack && y <= b.r.bottom + slack)
                return b;
        }
        return null;
    }

    private int toolHit(float x, float y) {
        if (!editMode) return -1;
        for (int i = 0; i < tool.length; i++)
            if (tool[i].contains(x, y)) return i;
        return -1;
    }

    @Override
    public boolean onTouchEvent(MotionEvent e) {
        final int action = e.getActionMasked();
        final int idx = e.getActionIndex();
        switch (action) {
            case MotionEvent.ACTION_DOWN:
            case MotionEvent.ACTION_POINTER_DOWN: {
                int id = e.getPointerId(idx);
                float x = e.getX(idx), y = e.getY(idx);
                if (gearR.contains(x, y)) {
                    if (!panelOpen) {   /* held controls go up: their UP would land in the panel branch and leak the pointer */
                        for (Btn b : btns) b.pointer = -1;
                        letGo(ls); letGo(rs);
                        send();         // push the cleared mask before the panel covers everything
                        stats = pollStats();
                        rebuildRows(); panelOpen = true;
                    } else {
                        panelOpen = false;
                        pPointer = -1;
                        pPressed = -1;
                    }
                    invalidate();
                    break;
                }
                if (panelOpen) {          // the settings list: scroll on drag, tap on release
                    pPointer = id;
                    pDownY = y;
                    pScroll0 = panelScroll;
                    pMoved = false;
                    pPressed = rowAt(x, y);
                    invalidate();
                    break;
                }
                if (editMode) {
                    int t = toolHit(x, y);
                    if (t >= 0) { toolAction(t); break; }
                }
                Btn b = hit(x, y);
                if (b != null && b.pointer < 0) {
                    b.pointer = id;
                    if (editMode) {
                        selected = btns.indexOf(b);
                        selectedStick = STICK_NONE;
                        editPointerId = id;
                    }
                    break;
                }
                if (editMode) {   // either stick home can be selected and dragged independently
                    float dl = hidden.contains("ls") ? Float.MAX_VALUE
                            : (x - ls.homeX) * (x - ls.homeX) + (y - ls.homeY) * (y - ls.homeY);
                    float dr = hidden.contains("rs") ? Float.MAX_VALUE
                            : (x - rs.homeX) * (x - rs.homeX) + (y - rs.homeY) * (y - rs.homeY);
                    float pickR2 = stickR * stickR * 4f;
                    if (Math.min(dl, dr) < pickR2) {
                        selectedStick = dl <= dr ? STICK_LS : STICK_RS;
                        selected = -1;
                        editPointerId = id;
                        break;
                    }
                    selected = -1; selectedStick = STICK_NONE; editPointerId = -1;
                    break;
                }
                if (x < getWidth() * 0.45f && y > getHeight() * 0.45f && ls.pointer < 0 && !hidden.contains("ls"))
                    grab(ls, id, x, y);
                else if (x >= getWidth() * 0.45f && rs.pointer < 0 && !hidden.contains("rs")) grab(rs, id, x, y);
                break;
            }
            case MotionEvent.ACTION_MOVE:
                if (panelOpen) {          // drag scrolls the settings list
                    if (pPointer >= 0) {
                        final int pi = e.findPointerIndex(pPointer);
                        if (pi >= 0) {
                            final float y = e.getY(pi);
                            if (!pMoved && Math.abs(y - pDownY) > 0.15f * u) pMoved = true;
                            if (pMoved) { panelScroll = pScroll0 + (pDownY - y); pPressed = -1; invalidate(); }
                        }
                    }
                    break;
                }
                if (editMode) {
                    int pi = editPointerId >= 0 ? e.findPointerIndex(editPointerId) : -1;
                    if (pi >= 0) {
                        float x = e.getX(pi), y = e.getY(pi);
                        if (selectedStick == STICK_LS) {
                            ls.fx = clampFrac(x / Math.max(1f, getWidth()));
                            ls.fy = clampFrac(y / Math.max(1f, getHeight()));
                            applyLayout(getWidth(), getHeight());
                        } else if (selectedStick == STICK_RS) {
                            rs.fx = clampFrac(x / Math.max(1f, getWidth()));
                            rs.fy = clampFrac(y / Math.max(1f, getHeight()));
                            applyLayout(getWidth(), getHeight());
                        } else if (selected >= 0) {
                            Btn b = btns.get(selected);
                            b.fx = clampFrac(x / Math.max(1f, getWidth()));
                            b.fy = clampFrac(y / Math.max(1f, getHeight()));
                            applyLayout(getWidth(), getHeight());
                        }
                    }
                    break;
                }
                for (int i = 0; i < e.getPointerCount(); i++) {
                    int id = e.getPointerId(i);
                    if (ls.pointer == id) drag(ls, e.getX(i), e.getY(i));
                    else if (rs.pointer == id) drag(rs, e.getX(i), e.getY(i));
                }
                break;
            case MotionEvent.ACTION_UP:
            case MotionEvent.ACTION_POINTER_UP:
                if (panelOpen) {
                    if (e.getPointerId(idx) == pPointer) {
                    if (!pMoved) {
                        final float tx = e.getX(idx), ty = e.getY(idx);
                        final int row = rowAt(tx, ty);
                        if (row >= 0) {
                            final Runnable a = rows.get(row).action;
                            pPressed = -1;
                            if (a != null) a.run();   // rows may rebuild themselves
                        } else if (!panelR.contains(tx, ty)) {
                            panelOpen = false;        // a tap outside the list closes it, like the other ports' menus
                        }
                    }
                        pPointer = -1;
                        pPressed = -1;
                        invalidate();
                    }
                    break;
                }
                release(e.getPointerId(idx));
                break;
            case MotionEvent.ACTION_CANCEL:
                pPointer = -1;
                pPressed = -1;
                editPointerId = -1;
                for (Btn b : btns) b.pointer = -1;
                letGo(ls); letGo(rs);
                break;
            default:
                return true;
        }
        send();
        invalidate();
        return true;   // nothing reaches SDL's surface (its touches would be mouse clicks)
    }

    private void toolAction(int t) {
        switch (t) {
            case 0: scaleSelected(1.15f); break;
            case 1: scaleSelected(1 / 1.15f); break;
            case 2: opacity = Math.min(100, opacity + 10); iniWrite("IA3_TOUCH_OPACITY", String.valueOf(opacity)); break;
            case 3: opacity = Math.max(10, opacity - 10); iniWrite("IA3_TOUCH_OPACITY", String.valueOf(opacity)); break;
            case 4:
                saveLayout();
                editMode = false;
                selected = -1;
                selectedStick = STICK_NONE;
                editPointerId = -1;
                break;
        }
    }

    private void scaleSelected(float k) {
        if (selected >= 0) {
            Btn b = btns.get(selected);
            b.scale = Math.max(0.5f, Math.min(2.5f, b.scale * k));
            applyLayout(getWidth(), getHeight());
        } else {
            /* stick selected or nothing selected: scale stick radius and persist it */
            stickScale = Math.max(0.6f, Math.min(2.0f, stickScale * k));
            applyLayout(getWidth(), getHeight());
        }
    }

    private void grab(Stick s, int id, float x, float y) { s.pointer = id; s.ox = s.x = x; s.oy = s.y = y; s.ax = s.ay = 128; }

    private void drag(Stick s, float x, float y) {
        float dx = (x - s.ox) / stickR, dy = (y - s.oy) / stickR;
        float len = (float) Math.hypot(dx, dy);
        if (len > 1f) {   // past the rim: the base follows the thumb, so turning round is quick
            s.ox = x - dx / len * stickR; s.oy = y - dy / len * stickR;
            dx /= len; dy /= len;
        }
        s.x = x; s.y = y;
        s.ax = Math.max(0, Math.min(255, Math.round(128 + dx * 127)));
        s.ay = Math.max(0, Math.min(255, Math.round(128 + dy * 127)));
    }

    private void letGo(Stick s) { s.pointer = -1; s.ax = s.ay = 128; }

    private void release(int id) {
        if (editPointerId == id) editPointerId = -1;
        for (Btn b : btns) if (b.pointer == id) b.pointer = -1;
        if (ls.pointer == id) letGo(ls);
        if (rs.pointer == id) letGo(rs);
    }

    private void send() {
        if (editMode) return;   // the editor never presses the game's buttons
        int m = 0;
        for (Btn b : btns) if (b.pointer >= 0) m |= b.mask;
        int sticks = ls.ax | ls.ay << 8 | rs.ax << 16 | rs.ay << 24;
        if (m == sentButtons && sticks == sentSticks) return;
        sentButtons = m; sentSticks = sticks;
        try { nativeTouchPad(m, sticks); } catch (UnsatisfiedLinkError ignored) { }
    }

    private int alpha(int argb) {
        int a = (int) ((argb >>> 24) * opacity / 100f);
        return (a << 24) | (argb & 0xFFFFFF);
    }

    /* The DualShock glyph colours (CROSS blue, CIRCLE red, SQUARE pink,
     * TRIANGLE teal): a touch overlay reads instantly when the face buttons
     * match what the game's prompts show. Everything else stays neutral. */
    private int glyphColor(Btn b) {
        switch (b.mask) {
            case CROSS:    return 0xFF53B4F0;
            case CIRCLE:   return 0xFFF05A5A;
            case SQUARE:   return 0xFFF06AB4;
            case TRIANGLE: return 0xFF4AE0C0;
            default:       return 0xFFFFFFFF;
        }
    }

    private void drawGear(Canvas c) {
        fill.setColor(panelOpen ? 0xDD243142 : alpha(0x99141A22));
        line.setColor(panelOpen ? 0xEEFFFFFF : alpha(0x5AFFFFFF));
        c.drawOval(gearR, fill);
        c.drawOval(gearR, line);
        text.setColor(0xFFE8EDF4);
        text.setAlpha(panelOpen ? 255 : 200 * opacity / 100);
        String g = panelOpen ? "X" : (text.hasGlyph("\u2699") ? "\u2699" : "?");
        c.drawText(g, gearR.centerX(), gearR.centerY() - (text.descent() + text.ascent()) / 2, text);
        text.setColor(0xFFFFFFFF);
        text.setAlpha(255);
    }

    @Override
    protected void onDraw(Canvas c) {
        if (showFps && fpsNativeUp) {
            String ms = "";
            if (stats != null) {
                int bar = stats.lastIndexOf('|');
                if (bar >= 0) {
                    try { ms = " · " + Integer.parseInt(stats.substring(bar + 1).trim()) + " ms"; }
                    catch (NumberFormatException nf) { }
                }
            }
            String s = (fps >= 0 ? "FPS " + fps : "FPS …") + ms;
            text.getTextBounds(s, 0, s.length(), chipText);
            float tw = chipText.width(), pad = 0.14f * u;
            chip.set(0.12f * u, 0.12f * u, 0.12f * u + tw + 2 * pad,
                     0.12f * u + text.getTextSize() + 1.6f * pad);
            fill.setColor(alpha(0x99000000));
            float rr = chip.height() / 2f;
            c.drawRoundRect(chip, rr, rr, fill);
            line.setColor(alpha(0x40FFFFFF));
            c.drawRoundRect(chip, rr, rr, line);
            text.setAlpha(210 * opacity / 100);
            c.drawText(s, chip.centerX(), chip.centerY() - (text.descent() + text.ascent()) / 2, text);
            text.setAlpha(255);
        }
        if (panelOpen) {
            drawPanel(c);
            drawGear(c);   // always on top so the X close button is visible and tappable
            return;
        }
        drawGear(c);
        for (Btn b : btns) {
            if (hidden.contains(b.id)) continue;   // «Раскладка: простая» hides it
            boolean on = b.pointer >= 0;
            /* Two-layer control: a dark slate base under a light ring, so a
             * button reads against any scene; pressed lights the whole one. */
            fill.setColor(alpha(on ? 0x50FFFFFF : 0x99141A22));
            line.setColor(alpha(on ? 0xF0FFFFFF : 0x5AFFFFFF));
            float rad = b.round ? Math.min(b.r.width(), b.r.height()) / 2f : 0.3f * Math.min(b.r.width(), b.r.height());
            if (b.round) { c.drawOval(b.r, fill); c.drawOval(b.r, line); }
            else { c.drawRoundRect(b.r, rad, rad, fill); c.drawRoundRect(b.r, rad, rad, line); }
            if (on) {   // pressed glow: a second, inner ring
                glow.set(b.r.left + line.getStrokeWidth() * 1.6f, b.r.top + line.getStrokeWidth() * 1.6f,
                         b.r.right - line.getStrokeWidth() * 1.6f, b.r.bottom - line.getStrokeWidth() * 1.6f);
                line.setColor(alpha(0x60FFFFFF));
                if (b.round) c.drawOval(glow, line); else c.drawRoundRect(glow, rad, rad, line);
            }
            text.setColor(on ? 0xFFFFFFFF : glyphColor(b));
            text.setAlpha(on ? 255 : 200 * opacity / 100);
            c.drawText(b.label, b.r.centerX(), b.r.centerY() - (text.descent() + text.ascent()) / 2, text);
            text.setColor(0xFFFFFFFF);
            if (editMode && btns.indexOf(b) == selected) {
                line.setColor(0xFF7FD4FF);
                if (b.round) c.drawOval(b.r, line);
                else c.drawRoundRect(b.r, rad, rad, line);
            }
        }
        if (!hidden.contains("ls")) drawStick(c, ls, editMode && selectedStick == STICK_LS);
        if (!hidden.contains("rs")) drawStick(c, rs, editMode && selectedStick == STICK_RS);
        if (editMode) {
            for (int i = 0; i < tool.length; i++) {
                toolFill.setStyle(Paint.Style.FILL);
                toolFill.setColor(alpha(0xC0141A22));
                c.drawRoundRect(tool[i], 0.3f * u, 0.3f * u, toolFill);
                toolFill.setStyle(Paint.Style.STROKE);
                toolFill.setColor(alpha(0x88FFFFFF));
                c.drawRoundRect(tool[i], 0.3f * u, 0.3f * u, toolFill);
                toolFill.setStyle(Paint.Style.FILL);
                toolText.setAlpha(255);
                c.drawText(toolLabels[i], tool[i].centerX(),
                        tool[i].centerY() - (toolText.descent() + toolText.ascent()) / 2, toolText);
            }
        }
    }

    private void drawStick(Canvas c, Stick s, boolean isSelected) {
        boolean on = s.pointer >= 0;
        float bx = on ? s.ox : s.homeX, by = on ? s.oy : s.homeY;
        fill.setColor(alpha(on ? 0x3DFFFFFF : 0x80141A22));
        line.setColor(isSelected ? 0xFF7FD4FF : alpha(on ? 0xE6FFFFFF : 0x66FFFFFF));
        c.drawCircle(bx, by, stickR, fill);
        c.drawCircle(bx, by, stickR, line);
        float kx = bx + (s.ax - 128) / 127f * stickR, ky = by + (s.ay - 128) / 127f * stickR;
        fill.setColor(alpha(on ? 0xA8FFFFFF : 0x59FFFFFF));
        line.setColor(alpha(on ? 0xFFFFFFFF : 0xB8FFFFFF));
        c.drawCircle(kx, ky, 0.45f * stickR, fill);
        c.drawCircle(kx, ky, 0.45f * stickR, line);
    }

    // ---- hidden while a real controller is connected ----

    private static boolean isGamepad(InputDevice d) {
        if (d == null || d.isVirtual()) return false;
        int src = d.getSources();
        return (src & InputDevice.SOURCE_GAMEPAD) == InputDevice.SOURCE_GAMEPAD ||
               (src & InputDevice.SOURCE_JOYSTICK) == InputDevice.SOURCE_JOYSTICK;
    }

    private void updateVisibility() {
        boolean pad = false;
        for (int id : InputDevice.getDeviceIds()) if (isGamepad(InputDevice.getDevice(id))) pad = true;
        if (pad) releaseAll();
        setVisibility(pad ? GONE : VISIBLE);
    }

    @Override public void onInputDeviceAdded(int id) { updateVisibility(); }
    @Override public void onInputDeviceRemoved(int id) { updateVisibility(); }
    @Override public void onInputDeviceChanged(int id) { updateVisibility(); }
}
