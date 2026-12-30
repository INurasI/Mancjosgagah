package base64E.iceage3.recomp;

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
 * On-screen controls over the game: two floating sticks, face buttons, shoulders,
 * D-pad, START / SELECT, L3 / R3, Ice Age styled settings panel (EN/RU/KK), and
 * per-button layout editor with magnetism (snap-to-grid + alignment guides).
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
        float scale = 1f;            // per-button scale (0.5..2.5)
        int alphaPct = 100;          // per-button opacity (20..100)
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
        int alphaPct = 100;       // per-stick opacity (20..100)
        int ax = 128, ay = 128;   // 0..255
    }

    private final List<Btn> btns = new ArrayList<>();
    private final Stick ls = new Stick(), rs = new Stick();
    private final Paint fill = new Paint(Paint.ANTI_ALIAS_FLAG), line = new Paint(Paint.ANTI_ALIAS_FLAG),
            text = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Paint toolFill = new Paint(Paint.ANTI_ALIAS_FLAG), toolText = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Paint guidePaint = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final RectF chip = new RectF();          // the FPS readout pill
    private final Rect chipText = new Rect();        // measure for the pill's width
    private final RectF glow = new RectF();          // the pressed inner ring
    private float u = 100;        // a tenth of the height, in pixels
    private float stickR = 120;
    private int sentButtons = 0, sentSticks = 0x80808080;
    private final InputManager im;

    // ---- Configuration ----
    private boolean editMode = false;      // IA3_TOUCH_EDIT=1 in files/iceage3.ini
    private boolean showFps = true;        // IA3_FPS=1: an on-screen frame counter
    private int fps = -1;                  // last value from nativeFps()
    private boolean fpsNativeUp = false;   // libmain.so has been seen alive
    private int opacity = 100;             // global opacity (1..100)
    private String lang = I18n.LANG_EN;    // IA3_LANG ("en" / "ru" / "kk")
    private static final int STICK_NONE = 0, STICK_LS = 1, STICK_RS = 2;
    private int selected = -1;             // index into btns, or -1 if stick/nothing selected
    private int selectedStick = STICK_NONE;
    private int editPointerId = -1;        // active drag pointer in editMode
    private float stickScale = 1f;         // persisted multiplier for stickR (0.6..2.0)
    private String layoutPreset = "modern"; // "modern" | "classic"
    private boolean magnetism = true;      // snap-to-grid + alignment guides in edit mode
    private float snapLineX = -1f, snapLineY = -1f; // active laser guide coordinates (-1 = none)
    private final File layoutFile, iniFile;
    private final RectF[] tool = new RectF[7];   // SIZE+, SIZE-, OP+, OP-, HIDE, MAG, SAVE
    private final String[] toolLabels = { "SIZE+", "SIZE-", "OP+", "OP-", "HIDE", "MAG", "SAVE" };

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

    private String tr(String en, String ru, String kk) {
        return I18n.tr(lang, en, ru, kk);
    }

    /** IA3_TOUCH_EDIT / IA3_TOUCH_OPACITY / IA3_LANG from files/iceage3.ini. */
    private void readIni() {
        lang = I18n.load(iniFile);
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
                    try { opacity = Math.max(10, Math.min(100, Integer.parseInt(v))); }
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
            opacity = Math.max(10, Math.min(100, root.optInt("opacity", opacity)));
            btnScale = Math.max(0.5f, Math.min(2f, (float) root.optDouble("buttonScale", 1.0)));
            stickScale = Math.max(0.6f, Math.min(2f, (float) root.optDouble("stickScale", 1.0)));
            magnetism = root.optBoolean("magnetism", true);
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
                    bt.alphaPct = Math.max(20, Math.min(100, j.optInt("opacity", 100)));
                }
            JSONObject sticks = root.optJSONObject("sticks");
            if (sticks != null) {
                JSONObject l = sticks.optJSONObject("ls");
                if (l != null) {
                    ls.fx = clampFrac((float) l.optDouble("cx", ls.fx));
                    ls.fy = clampFrac((float) l.optDouble("cy", ls.fy));
                    ls.alphaPct = Math.max(20, Math.min(100, l.optInt("opacity", 100)));
                }
                JSONObject r = sticks.optJSONObject("rs");
                if (r != null) {
                    rs.fx = clampFrac((float) r.optDouble("cx", rs.fx));
                    rs.fy = clampFrac((float) r.optDouble("cy", rs.fy));
                    rs.alphaPct = Math.max(20, Math.min(100, r.optInt("opacity", 100)));
                }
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

    /** Persisted layout: fractions + per-control scale/opacity + magnetism. */
    void saveLayout() {
        try {
            JSONObject root = new JSONObject();
            root.put("opacity", opacity);
            root.put("buttonScale", btnScale);
            root.put("stickScale", stickScale);
            root.put("layoutPreset", layoutPreset);
            root.put("magnetism", magnetism);
            JSONObject ctl = new JSONObject();
            for (Btn bt : btns) {
                JSONObject j = new JSONObject();
                j.put("cx", bt.fx); j.put("cy", bt.fy);
                j.put("scale", bt.scale); j.put("opacity", bt.alphaPct);
                ctl.put(bt.id, j);
            }
            root.put("controls", ctl);
            JSONObject sticks = new JSONObject();
            JSONObject l = new JSONObject();
            l.put("cx", ls.fx); l.put("cy", ls.fy); l.put("opacity", ls.alphaPct);
            JSONObject r = new JSONObject();
            r.put("cx", rs.fx); r.put("cy", rs.fy); r.put("opacity", rs.alphaPct);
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
        if (f <= 0.6f) return tr("Fast", "Быстрая", "Жылдам");
        if (f <= 0.9f) return tr("Balanced", "Стандарт", "Теңгерімді");
        return tr("High", "Красивая", "Жоғары");
    }

    private void applyGraphics(String scale) {
        iniWrite("RSX_SCALE", scale);
        try { nativeApplyDisplay("RSX_SCALE", scale); } catch (UnsatisfiedLinkError notLoadedYet) { }
        rebuildRows();
    }

    private String vsyncName() {
        return "0".equals(iniValue("RSX_VSYNC", "1"))
                ? tr("Off", "Выкл", "Өшірулі")
                : tr("On", "Вкл", "Қосулы");
    }

    private void applyVsync(String v) {
        iniWrite("RSX_VSYNC", v);
        try { nativeApplyDisplay("RSX_VSYNC", v); } catch (UnsatisfiedLinkError notLoadedYet) { }
        rebuildRows();
    }

    private String rotationName() {
        String v = iniValue("PS3RECOMP_VK_ROT", "");
        return v.isEmpty() ? tr("Auto", "Авто", "Авто") : v + "°";
    }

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

    private void rebuildRows() {
        rows.clear();
        rows.add(new Row(true, tr("GRAPHICS", "ГРАФИКА", "ГРАФИКА")));
        rows.add(new Row(tr("Resolution: ", "Разрешение: ", "Ажыратымдылық: ") + graphicsName(), () -> {
            String g = graphicsName();
            applyGraphics(g.equals("640x360") ? "0.75" : g.equals("960x540") ? "1.0"
                        : g.equals("1280x720") ? "1.5" : "0.5");
        }));
        rows.add(new Row(tr("Preset: ", "Пресет: ", "Пресет: ") + presetName(), () -> {
            float f;
            try { f = Float.parseFloat(iniValue("RSX_SCALE", "0.5")); } catch (Exception e) { f = 0.5f; }
            if (f <= 0.6f) { applyGraphics("0.75"); iniWrite("RSX_ANISO", "2"); }
            else if (f <= 0.9f) { applyGraphics("1.0"); iniWrite("RSX_ANISO", "4"); }
            else { applyGraphics("0.5"); iniWrite("RSX_ANISO", "1"); }
            rebuildRows();
        }));
        rows.add(new Row("VSync: " + vsyncName(), () -> {
            boolean isOn = !"0".equals(iniValue("RSX_VSYNC", "1"));
            applyVsync(isOn ? "0" : "1");
        }));
        rows.add(new Row(tr("Rotation: ", "Поворот: ", "Бұру: ") + rotationName(), this::applyRotation));

        rows.add(new Row(true, tr("CONTROLS & AUDIO", "УПРАВЛЕНИЕ И ЗВУК", "БАСҚАРУ ЖӘНЕ ДЫБЫС")));
        rows.add(new Row(tr("Language: ", "Язык: ", "Тіл: ") + I18n.langDisplay(lang), () -> {
            lang = I18n.next(lang);
            I18n.save(iniFile, lang);
            rebuildRows();
            invalidate();
        }));
        rows.add(new Row(tr("Audio buffer: ", "Буфер звука: ", "Дыбыс буфері: ")
                + iniValue("PS3_AUDIO_BUF_MS", "160") + " ms", () -> {
            String cur = iniValue("PS3_AUDIO_BUF_MS", "160");
            iniWrite("PS3_AUDIO_BUF_MS", cur.equals("160") ? "80" : cur.equals("80") ? "40" : "160");
            rebuildRows();
        }));
        rows.add(new Row(tr("Edit Layout (drag & magnet)", "Редактор кнопок (магнит)", "Батырма редакторы (магнит)"), () -> {
            panelOpen = false;
            for (Btn b : btns) b.pointer = -1;
            letGo(ls); letGo(rs);
            send();
            selected = -1; selectedStick = STICK_NONE; editPointerId = -1;
            snapLineX = -1f; snapLineY = -1f;
            editMode = true;
            invalidate();
        }));
        rows.add(new Row(tr("Base: ", "База: ", "Негіз: ")
                + ("classic".equals(layoutPreset)
                    ? tr("Classic (039fc09)", "Классика (039fc09)", "Классика (039fc09)")
                    : tr("Modern", "Удобная", "Ыңғайлы")),
                this::toggleLayoutPreset));
        rows.add(new Row(tr("Button size: ", "Размер кнопок: ", "Батырма өлшемі: ") + Math.round(btnScale * 100) + "%", () -> {
            btnScale = btnScale >= 1.29f ? 0.85f : btnScale >= 1.14f ? 1.3f
                     : btnScale >= 0.99f ? 1.15f : 1f;
            applyLayout(getWidth(), getHeight());
            saveLayout();
            rebuildRows();
        }));
        rows.add(new Row(layoutModeLabel(), this::toggleLayoutMode));
        rows.add(new Row(tr("Opacity: ", "Прозрачность: ", "Мөлдірлік: ") + opacity + "%", () -> {
            opacity = opacity >= 100 ? 30 : opacity >= 70 ? 100 : opacity >= 50 ? 70 : 50;
            iniWrite("IA3_TOUCH_OPACITY", String.valueOf(opacity));
            saveLayout();
            rebuildRows();
        }));
        rows.add(new Row(tr("Magnetism: ", "Магнетизм: ", "Магнетизм: ")
                + (magnetism ? tr("On", "Вкл", "Қосулы") : tr("Off", "Выкл", "Өшірулі")), () -> {
            magnetism = !magnetism;
            saveLayout();
            rebuildRows();
        }));
        rows.add(new Row(tr("Reset layout", "Сброс раскладки", "Батырманы қалпына келтіру"), this::resetLayout));

        rows.add(new Row(true, tr("SYSTEM", "СИСТЕМА", "ЖҮЙЕ")));
        rows.add(new Row(tr("Status: ", "Статус: ", "Күйі: ") + (stats != null ? stats.replace("|", " · ") : "…"),
                () -> { stats = pollStats(); rebuildRows(); }));
        rows.add(new Row(fileCheckLabel(), this::startFileCheck));
        rows.add(new Row(tr("Share report (ZIP)", "Отправить отчёт (ZIP)", "Есеп жіберу (ZIP)"), this::exportZip));
        rows.add(new Row(tr("Exit game", "Выход из игры", "Ойыннан шығу"), () -> {
            panelOpen = false;
            ((Activity) getContext()).finishAndRemoveTask();
            android.os.Process.killProcess(android.os.Process.myPid());
        }));
        rows.add(new Row(tr("Close", "Закрыть", "Жабу"), () -> { panelOpen = false; invalidate(); }));
        panelScroll = 0; panelScrollMax = 0;
    }

    /** Switch between the ergonomic modern default and the classic 039fc09 layout. */
    private void toggleLayoutPreset() {
        layoutPreset = "classic".equals(layoutPreset) ? "modern" : "classic";
        for (Btn b : btns) { b.scale = 1f; b.alphaPct = 100; }
        ls.alphaPct = 100; rs.alphaPct = 100;
        stickScale = 1f;
        placeDefaults(getWidth(), getHeight());
        applyLayout(getWidth(), getHeight());
        saveLayout();
        rebuildRows();
        invalidate();
    }

    private String layoutModeLabel() {
        return hidden.isEmpty()
                ? tr("Mode: Full", "Режим: полная", "Режим: толық")
                : tr("Mode: Simple (larger)", "Режим: простая (крупнее)", "Режим: қарапайым (ірі)");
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
        if (fcRun) return tr("Checking files: ", "Проверка файлов: ", "Файл тексеру: ") + fcDone + "/" + fcTotal
                          + (fcCur != null ? " (" + fcCur + ")" : "");
        return fcResult != null ? fcResult : tr("Check game files", "Проверка файлов игры", "Ойын файлдарын тексеру");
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
                        continue;
                    }
                    StringBuilder hex = new StringBuilder(64);
                    for (byte b : md.digest())
                        hex.append("0123456789abcdef".charAt((b >> 4) & 15)).append("0123456789abcdef".charAt(b & 15));
                    pw.print(hex + "  " + size + "  " + e.getKey() + "\n");
                    fcDone++;
                }
            } catch (Exception ignored) { }
            fcCur = null; fcRun = false;
            fcResult = tr("Files OK: ", "Файлы OK: ", "Файлдар OK: ") + fcDone + "/" + fcTotal;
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

    private void rebuildRowsLater() {
        post(() -> { rebuildRows(); invalidate(); });
    }

    private String pollStats() {
        try { return nativeStats(); } catch (UnsatisfiedLinkError e) { return null; }
    }

    private void exportZip() {
        panelOpen = false;
        File out = base64E.iceage3.recomp.DiagProvider.diagZip(getContext());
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
            zipFull(z, new File(dir, "audio_capture_mix.raw"), "audio_capture_mix.raw");
            zipFull(z, new File(dir, "audio_capture_port0.raw"), "audio_capture_port0.raw");
            zipFull(z, new File(dir, "filelist-sha256.txt"), "filelist-sha256.txt");
        } catch (Exception e) {
            android.widget.Toast.makeText(getContext(),
                    tr("ZIP failed: ", "Ошибка ZIP: ", "ZIP қатесі: ") + e, android.widget.Toast.LENGTH_LONG).show();
            return;
        }
        try {
            Intent i = new Intent(Intent.ACTION_SEND);
            i.setType("application/zip");
            i.putExtra(Intent.EXTRA_SUBJECT, "Ice Age 3 diagnostics");
            i.putExtra(Intent.EXTRA_STREAM, base64E.iceage3.recomp.DiagProvider.shareUri());
            i.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);
            getContext().startActivity(Intent.createChooser(i, tr("Share report", "Отправить отчёт", "Есеп жіберу")));
        } catch (Exception e) {
            android.widget.Toast.makeText(getContext(),
                    "ZIP: " + out.getAbsolutePath(), android.widget.Toast.LENGTH_LONG).show();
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
        fill.setColor(0xE80C2840);
        line.setColor(0xB09CE2FF);
        panelR.set(w * 0.03f, h * 0.05f, w * 0.97f, h * 0.95f);
        final float rad = 0.38f * u;
        c.drawRoundRect(panelR, rad, rad, fill);
        c.drawRoundRect(panelR, rad, rad, line);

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
                               panelR.width() - 2 * padX, 0xFFFBBF24);
                } else {
                    if (i == pPressed) {
                        fill.setColor(0x4438BDF8);
                        c.drawRoundRect(panelR.left + 0.15f * u, y + 0.04f * u,
                                        panelR.right - 0.15f * u, y + rh - 0.04f * u, 0.18f * u, 0.18f * u, fill);
                    }
                    float ls = Math.min(0.35f * u, rh * 0.52f);
                    drawFitted(c, r.label, panelR.left + padX, y + rh / 2f + ls * 0.35f, ls,
                               panelR.width() - 2 * padX - 0.5f * u, 0xFFF0F9FF);
                    text.setTextSize(Math.min(0.4f * u, rh * 0.5f));
                    text.setColor(0xFF7DD3FC);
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
            fill.setColor(0x907DD3FC);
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
        toolText.setTextSize(0.26f * u);
        toolFill.setStrokeWidth(Math.max(2f, 0.04f * u));
        guidePaint.setStrokeWidth(Math.max(1.5f, 0.03f * u));
        float gap = 0.12f * u;
        float tw = Math.min(1.22f * u, (w - 3.0f * u - (tool.length - 1) * gap) / tool.length);
        float th = 0.68f * u;
        float totalW = tool.length * tw + (tool.length - 1) * gap;
        float tx0 = (w - totalW) / 2f;
        for (int i = 0; i < tool.length; i++) {
            float l = tx0 + i * (tw + gap);
            tool[i] = new RectF(l, 0.22f * u, l + tw, 0.22f * u + th);
        }
    }

    /** Re-derive the pixel rectangles from the persisted fractions and scales. */
    private void applyLayout(int w, int h) {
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

    /** Reset layout to modern ergonomic defaults, full opacity, magnetism ON. */
    private void resetLayout() {
        layoutFile.delete();
        hidden.clear();
        for (Btn b : btns) { b.scale = 1f; b.alphaPct = 100; }
        ls.alphaPct = 100; rs.alphaPct = 100;
        btnScale = 1f;
        stickScale = 1f;
        opacity = 100;
        magnetism = true;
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
            if (!editMode && hidden.contains(b.id)) continue; // in editMode, hidden buttons stay tappable so user can restore them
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

    /** Magnetism: snaps a dragged control center (in pixels) to other visible controls'
     *  axes, screen center lines, or a 20x10 grid. Sets snapLineX/snapLineY for laser guides. */
    private float applyMagnetX(float px, float w, int skipBtn, int skipStick) {
        snapLineX = -1f;
        if (!magnetism || w <= 0) return px;
        final float thresh = 0.22f * u;
        float best = px, bestD = thresh;
        // 1. Screen center
        float cx = w * 0.5f;
        if (Math.abs(px - cx) < bestD) { bestD = Math.abs(px - cx); best = cx; snapLineX = cx; }
        // 2. Other buttons
        for (int i = 0; i < btns.size(); i++) {
            if (i == skipBtn) continue;
            Btn o = btns.get(i);
            if (hidden.contains(o.id)) continue;
            float ox = o.fx * w;
            float d = Math.abs(px - ox);
            if (d < bestD) { bestD = d; best = ox; snapLineX = ox; }
        }
        // 3. Other sticks
        if (skipStick != STICK_LS && !hidden.contains("ls")) {
            float d = Math.abs(px - ls.homeX);
            if (d < bestD) { bestD = d; best = ls.homeX; snapLineX = ls.homeX; }
        }
        if (skipStick != STICK_RS && !hidden.contains("rs")) {
            float d = Math.abs(px - rs.homeX);
            if (d < bestD) { bestD = d; best = rs.homeX; snapLineX = rs.homeX; }
        }
        // 4. Grid fallback (5% width steps)
        if (snapLineX < 0f) {
            float step = w / 20f;
            float gx = Math.round(px / step) * step;
            if (Math.abs(px - gx) < 0.16f * u) { best = gx; snapLineX = gx; }
        }
        return best;
    }

    private float applyMagnetY(float py, float h, int skipBtn, int skipStick) {
        snapLineY = -1f;
        if (!magnetism || h <= 0) return py;
        final float thresh = 0.22f * u;
        float best = py, bestD = thresh;
        float cy = h * 0.5f;
        if (Math.abs(py - cy) < bestD) { bestD = Math.abs(py - cy); best = cy; snapLineY = cy; }
        for (int i = 0; i < btns.size(); i++) {
            if (i == skipBtn) continue;
            Btn o = btns.get(i);
            if (hidden.contains(o.id)) continue;
            float oy = o.fy * h;
            float d = Math.abs(py - oy);
            if (d < bestD) { bestD = d; best = oy; snapLineY = oy; }
        }
        if (skipStick != STICK_LS && !hidden.contains("ls")) {
            float d = Math.abs(py - ls.homeY);
            if (d < bestD) { bestD = d; best = ls.homeY; snapLineY = ls.homeY; }
        }
        if (skipStick != STICK_RS && !hidden.contains("rs")) {
            float d = Math.abs(py - rs.homeY);
            if (d < bestD) { bestD = d; best = rs.homeY; snapLineY = rs.homeY; }
        }
        if (snapLineY < 0f) {
            float step = h / 10f;
            float gy = Math.round(py / step) * step;
            if (Math.abs(py - gy) < 0.16f * u) { best = gy; snapLineY = gy; }
        }
        return best;
    }

    @Override
    public boolean onTouchEvent(MotionEvent e) {
        // Let real mouse events pass through to SDL when not interacting with our panel/editor.
        if (!panelOpen && !editMode && e.isFromSource(InputDevice.SOURCE_MOUSE)) {
            return false;
        }
        final int action = e.getActionMasked();
        final int idx = e.getActionIndex();
        switch (action) {
            case MotionEvent.ACTION_DOWN:
            case MotionEvent.ACTION_POINTER_DOWN: {
                int id = e.getPointerId(idx);
                float x = e.getX(idx), y = e.getY(idx);
                if (gearR.contains(x, y)) {
                    if (!panelOpen) {
                        for (Btn b : btns) b.pointer = -1;
                        letGo(ls); letGo(rs);
                        send();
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
                if (panelOpen) {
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
                if (editMode) {
                    float dl = (x - ls.homeX) * (x - ls.homeX) + (y - ls.homeY) * (y - ls.homeY);
                    float dr = (x - rs.homeX) * (x - rs.homeX) + (y - rs.homeY) * (y - rs.homeY);
                    float pickR2 = stickR * stickR * 4f;
                    if (Math.min(dl, dr) < pickR2) {
                        selectedStick = dl <= dr ? STICK_LS : STICK_RS;
                        selected = -1;
                        editPointerId = id;
                        break;
                    }
                    selected = -1; selectedStick = STICK_NONE; editPointerId = -1;
                    snapLineX = -1f; snapLineY = -1f;
                    break;
                }
                if (x < getWidth() * 0.45f && y > getHeight() * 0.45f && ls.pointer < 0 && !hidden.contains("ls"))
                    grab(ls, id, x, y);
                else if (x >= getWidth() * 0.45f && rs.pointer < 0 && !hidden.contains("rs")) grab(rs, id, x, y);
                break;
            }
            case MotionEvent.ACTION_MOVE:
                if (panelOpen) {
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
                        final float w = Math.max(1f, getWidth());
                        final float h = Math.max(1f, getHeight());
                        float x = e.getX(pi), y = e.getY(pi);
                        if (selectedStick == STICK_LS) {
                            x = applyMagnetX(x, w, -1, STICK_LS);
                            y = applyMagnetY(y, h, -1, STICK_LS);
                            ls.fx = clampFrac(x / w);
                            ls.fy = clampFrac(y / h);
                            applyLayout(getWidth(), getHeight());
                        } else if (selectedStick == STICK_RS) {
                            x = applyMagnetX(x, w, -1, STICK_RS);
                            y = applyMagnetY(y, h, -1, STICK_RS);
                            rs.fx = clampFrac(x / w);
                            rs.fy = clampFrac(y / h);
                            applyLayout(getWidth(), getHeight());
                        } else if (selected >= 0) {
                            Btn b = btns.get(selected);
                            x = applyMagnetX(x, w, selected, STICK_NONE);
                            y = applyMagnetY(y, h, selected, STICK_NONE);
                            b.fx = clampFrac(x / w);
                            b.fy = clampFrac(y / h);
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
                                if (a != null) a.run();
                            } else if (!panelR.contains(tx, ty)) {
                                panelOpen = false;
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
                snapLineX = -1f; snapLineY = -1f;
                for (Btn b : btns) b.pointer = -1;
                letGo(ls); letGo(rs);
                break;
            default:
                return true;
        }
        send();
        invalidate();
        return true;
    }

    private void toolAction(int t) {
        switch (t) {
            case 0: scaleSelected(1.12f); break;
            case 1: scaleSelected(1f / 1.12f); break;
            case 2: adjustOpacity(+10); break;
            case 3: adjustOpacity(-10); break;
            case 4: toggleSelectedHidden(); break;
            case 5:
                magnetism = !magnetism;
                snapLineX = -1f; snapLineY = -1f;
                break;
            case 6:
                saveLayout();
                editMode = false;
                selected = -1;
                selectedStick = STICK_NONE;
                editPointerId = -1;
                snapLineX = -1f; snapLineY = -1f;
                break;
        }
    }

    private void adjustOpacity(int delta) {
        if (selected >= 0) {
            Btn b = btns.get(selected);
            b.alphaPct = Math.max(20, Math.min(100, b.alphaPct + delta));
        } else if (selectedStick == STICK_LS) {
            ls.alphaPct = Math.max(20, Math.min(100, ls.alphaPct + delta));
        } else if (selectedStick == STICK_RS) {
            rs.alphaPct = Math.max(20, Math.min(100, rs.alphaPct + delta));
        } else {
            opacity = Math.max(10, Math.min(100, opacity + delta));
            iniWrite("IA3_TOUCH_OPACITY", String.valueOf(opacity));
        }
    }

    private void toggleSelectedHidden() {
        String id = null;
        if (selected >= 0) id = btns.get(selected).id;
        else if (selectedStick == STICK_LS) id = "ls";
        else if (selectedStick == STICK_RS) id = "rs";
        if (id == null) return;
        if (hidden.contains(id)) hidden.remove(id);
        else hidden.add(id);
        applyLayout(getWidth(), getHeight());
    }

    private void scaleSelected(float k) {
        if (selected >= 0) {
            Btn b = btns.get(selected);
            b.scale = Math.max(0.5f, Math.min(2.5f, b.scale * k));
            applyLayout(getWidth(), getHeight());
        } else {
            stickScale = Math.max(0.6f, Math.min(2.0f, stickScale * k));
            applyLayout(getWidth(), getHeight());
        }
    }

    private void grab(Stick s, int id, float x, float y) { s.pointer = id; s.ox = s.x = x; s.oy = s.y = y; s.ax = s.ay = 128; }

    private void drag(Stick s, float x, float y) {
        float dx = (x - s.ox) / stickR, dy = (y - s.oy) / stickR;
        float len = (float) Math.hypot(dx, dy);
        if (len > 1f) {
            s.ox = x - dx / len * stickR; s.oy = y - dy / len * stickR;
            dx /= len; dy /= len;
        }
        s.x = x; s.y = y;
        s.ax = Math.max(0, Math.min(255, Math.round(128 + dx * 127)));
        s.ay = Math.max(0, Math.min(255, Math.round(128 + dy * 127)));
    }

    private void letGo(Stick s) { s.pointer = -1; s.ax = s.ay = 128; }

    private void release(int id) {
        if (editPointerId == id) {
            editPointerId = -1;
            snapLineX = -1f; snapLineY = -1f;
        }
        for (Btn b : btns) if (b.pointer == id) b.pointer = -1;
        if (ls.pointer == id) letGo(ls);
        if (rs.pointer == id) letGo(rs);
    }

    private void send() {
        if (editMode) return;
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

    private int alphaOf(int argb, int itemPct) {
        int a = (int) ((argb >>> 24) * (opacity / 100f) * (itemPct / 100f));
        return (a << 24) | (argb & 0xFFFFFF);
    }

    private int glyphColor(Btn b) {
        switch (b.mask) {
            case CROSS:    return 0xFF38BDF8;
            case CIRCLE:   return 0xFFFB7185;
            case SQUARE:   return 0xFFF472B6;
            case TRIANGLE: return 0xFF5EEAD4;
            default:       return 0xFFF0F9FF;
        }
    }

    private void drawGear(Canvas c) {
        fill.setColor(panelOpen ? 0xEE0F3452 : alpha(0xA60C2840));
        line.setColor(panelOpen ? 0xFFFBBF24 : alpha(0x88AEEBFF));
        c.drawOval(gearR, fill);
        c.drawOval(gearR, line);
        text.setColor(0xFFF0F9FF);
        text.setAlpha(panelOpen ? 255 : 220 * opacity / 100);
        String g = panelOpen ? "X" : (text.hasGlyph("\u2699") ? "\u2699" : "?");
        c.drawText(g, gearR.centerX(), gearR.centerY() - (text.descent() + text.ascent()) / 2, text);
        text.setColor(0xFFFFFFFF);
        text.setAlpha(255);
    }

    private String selectedBadgeText() {
        if (selected >= 0) {
            Btn b = btns.get(selected);
            String st = hidden.contains(b.id) ? " · " + tr("HIDDEN", "СКРЫТА", "ЖАСЫРЫН") : "";
            return b.label + "  " + Math.round(b.scale * 100) + "%  ·  OP " + b.alphaPct + "%" + st;
        }
        if (selectedStick == STICK_LS) {
            String st = hidden.contains("ls") ? " · " + tr("HIDDEN", "СКРЫТ", "ЖАСЫРЫН") : "";
            return "LS  " + Math.round(stickScale * 100) + "%  ·  OP " + ls.alphaPct + "%" + st;
        }
        if (selectedStick == STICK_RS) {
            String st = hidden.contains("rs") ? " · " + tr("HIDDEN", "СКРЫТ", "ЖАСЫРЫН") : "";
            return "RS  " + Math.round(stickScale * 100) + "%  ·  OP " + rs.alphaPct + "%" + st;
        }
        return tr("Tap a button to edit · MAG: ", "Нажмите кнопку · МАГНИТ: ", "Батырманы таңдаңыз · МАГНИТ: ")
                + (magnetism ? "ON" : "OFF");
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
            fill.setColor(alpha(0xAA0C2840));
            float rr = chip.height() / 2f;
            c.drawRoundRect(chip, rr, rr, fill);
            line.setColor(alpha(0x66AEEBFF));
            c.drawRoundRect(chip, rr, rr, line);
            text.setAlpha(220 * opacity / 100);
            c.drawText(s, chip.centerX(), chip.centerY() - (text.descent() + text.ascent()) / 2, text);
            text.setAlpha(255);
        }
        if (panelOpen) {
            drawPanel(c);
            drawGear(c);
            return;
        }
        if (editMode && magnetism) {
            final float w = getWidth(), h = getHeight();
            guidePaint.setColor(0x227DD3FC);
            for (int i = 1; i < 20; i++) {
                float gx = w * i / 20f;
                c.drawLine(gx, 0, gx, h, guidePaint);
            }
            for (int i = 1; i < 10; i++) {
                float gy = h * i / 10f;
                c.drawLine(0, gy, w, gy, guidePaint);
            }
            guidePaint.setColor(0x6638BDF8);
            c.drawLine(w * 0.5f, 0, w * 0.5f, h, guidePaint);
            c.drawLine(0, h * 0.5f, w, h * 0.5f, guidePaint);
            // Active snap laser guides
            if (snapLineX >= 0f) {
                guidePaint.setColor(0xEEFBBF24);
                c.drawLine(snapLineX, 0, snapLineX, h, guidePaint);
            }
            if (snapLineY >= 0f) {
                guidePaint.setColor(0xEEFBBF24);
                c.drawLine(0, snapLineY, w, snapLineY, guidePaint);
            }
        }
        drawGear(c);
        for (Btn b : btns) {
            boolean isHid = hidden.contains(b.id);
            if (!editMode && isHid) continue;
            boolean on = b.pointer >= 0;
            int itemPct = isHid ? Math.min(35, b.alphaPct) : b.alphaPct;
            fill.setColor(alphaOf(on ? 0x6038BDF8 : 0x990C2840, itemPct));
            line.setColor(alphaOf(on ? 0xF0FFFFFF : (isHid ? 0x66FBBF24 : 0x77AEEBFF), itemPct));
            float rad = b.round ? Math.min(b.r.width(), b.r.height()) / 2f : 0.3f * Math.min(b.r.width(), b.r.height());
            if (b.round) { c.drawOval(b.r, fill); c.drawOval(b.r, line); }
            else { c.drawRoundRect(b.r, rad, rad, fill); c.drawRoundRect(b.r, rad, rad, line); }
            if (on) {
                glow.set(b.r.left + line.getStrokeWidth() * 1.6f, b.r.top + line.getStrokeWidth() * 1.6f,
                         b.r.right - line.getStrokeWidth() * 1.6f, b.r.bottom - line.getStrokeWidth() * 1.6f);
                line.setColor(alphaOf(0x88FFFFFF, itemPct));
                if (b.round) c.drawOval(glow, line); else c.drawRoundRect(glow, rad, rad, line);
            }
            text.setColor(on ? 0xFFFFFFFF : glyphColor(b));
            text.setAlpha(on ? 255 : (int) (220 * (opacity / 100f) * (itemPct / 100f)));
            c.drawText(b.label, b.r.centerX(), b.r.centerY() - (text.descent() + text.ascent()) / 2, text);
            text.setColor(0xFFFFFFFF);
            if (editMode && btns.indexOf(b) == selected) {
                line.setColor(0xFFFBBF24);
                if (b.round) c.drawOval(b.r, line);
                else c.drawRoundRect(b.r, rad, rad, line);
            }
        }
        if (editMode || !hidden.contains("ls")) drawStick(c, ls, editMode && selectedStick == STICK_LS, hidden.contains("ls"));
        if (editMode || !hidden.contains("rs")) drawStick(c, rs, editMode && selectedStick == STICK_RS, hidden.contains("rs"));
        if (editMode) {
            boolean selHid = (selected >= 0 && hidden.contains(btns.get(selected).id))
                    || (selectedStick == STICK_LS && hidden.contains("ls"))
                    || (selectedStick == STICK_RS && hidden.contains("rs"));
            for (int i = 0; i < tool.length; i++) {
                String lbl = toolLabels[i];
                int bgCol = 0xD00C2840;
                int borderCol = 0xAA9CE2FF;
                int txtCol = 0xFFFFFFFF;
                if (i == 4) lbl = selHid ? "SHOW" : "HIDE";
                if (i == 5 && magnetism) { bgCol = 0xEEB45309; borderCol = 0xFFFDE68A; }
                if (i == 6) { bgCol = 0xEE0284C7; borderCol = 0xFFFFFFFF; }
                toolFill.setStyle(Paint.Style.FILL);
                toolFill.setColor(bgCol);
                c.drawRoundRect(tool[i], 0.24f * u, 0.24f * u, toolFill);
                toolFill.setStyle(Paint.Style.STROKE);
                toolFill.setColor(borderCol);
                c.drawRoundRect(tool[i], 0.24f * u, 0.24f * u, toolFill);
                toolFill.setStyle(Paint.Style.FILL);
                toolText.setColor(txtCol);
                toolText.setAlpha(255);
                c.drawText(lbl, tool[i].centerX(),
                        tool[i].centerY() - (toolText.descent() + toolText.ascent()) / 2, toolText);
            }
            // Selected control info pill below the toolbar
            String badge = selectedBadgeText();
            float bw = Math.max(3.6f * u, toolText.measureText(badge) + 0.6f * u);
            float bx = (getWidth() - bw) / 2f, by = tool[0].bottom + 0.14f * u;
            RectF br = new RectF(bx, by, bx + bw, by + 0.48f * u);
            toolFill.setStyle(Paint.Style.FILL);
            toolFill.setColor(0xD80A2239);
            c.drawRoundRect(br, 0.24f * u, 0.24f * u, toolFill);
            toolText.setColor(0xFFFDE68A);
            c.drawText(badge, br.centerX(), br.centerY() - (toolText.descent() + toolText.ascent()) / 2, toolText);
            toolText.setColor(0xFFFFFFFF);
        }
    }

    private void drawStick(Canvas c, Stick s, boolean isSelected, boolean isHid) {
        boolean on = s.pointer >= 0;
        int itemPct = isHid ? Math.min(35, s.alphaPct) : s.alphaPct;
        float bx = on ? s.ox : s.homeX, by = on ? s.oy : s.homeY;
        fill.setColor(alphaOf(on ? 0x4438BDF8 : 0x800C2840, itemPct));
        line.setColor(isSelected ? 0xFFFBBF24 : alphaOf(on ? 0xE6FFFFFF : (isHid ? 0x66FBBF24 : 0x77AEEBFF), itemPct));
        c.drawCircle(bx, by, stickR, fill);
        c.drawCircle(bx, by, stickR, line);
        float kx = bx + (s.ax - 128) / 127f * stickR, ky = by + (s.ay - 128) / 127f * stickR;
        fill.setColor(alphaOf(on ? 0xB8FFFFFF : 0x66BAE6FD, itemPct));
        line.setColor(alphaOf(on ? 0xFFFFFFFF : 0xCCAEEBFF, itemPct));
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
