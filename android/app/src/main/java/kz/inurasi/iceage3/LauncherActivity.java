package kz.inurasi.iceage3;

import android.app.Activity;
import android.graphics.Color;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.os.Bundle;
import android.view.Gravity;
import android.view.View;
import android.widget.Button;
import android.widget.CheckBox;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;

import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;

/**
 * Stage 8 launcher: game-file status, Play, the settings android_main.cpp and
 * TouchControls read from files/iceage3.ini (written here, applied there),
 * save backups (Stage 7, Saves.java), the in-place ISO installer
 * (Installer.java) and a diagnostics view of the last run's log.
 */
public class LauncherActivity extends Activity {
    private File ext, iniFile, logFile;
    private TextView status, savesInfo, logView, installStatus;
    private Button play, backupBtn, restoreBtn, deleteBtn, installBtn;
    private static final int REQ_PICK_ISO = 101;
    private final CheckBox[] opts = new CheckBox[5];
    private static final String[] OPT_KEYS = {
            "PS3_VERBOSE", "SPU_INTERP_UNLIFTED", "PS3_NO_SAIL", "PS3RECOMP_VK_GUEST_PROGRAMS", "IA3_FPS"
    };
    // The effective defaults android_main.cpp applies when the ini has no
    // key; the checkboxes show what the game will actually run with.
    private static final String[] OPT_DEFAULTS = { "0", "1", "1", "1", "1" };
    private static final String[] OPT_LABELS = {
            "Подробный лог (PS3_VERBOSE)", "SPU-интерполятор для неполифтованного кода",
            "Без кат-сцен cellSail (PS3_NO_SAIL)", "Гостевые шейдеры Vulkan (guest programs)",
            "Счётчик FPS на экране (IA3_FPS)"
    };
    private EditText opacity;
    private EditText rsScale, audioBuf;
    private Button layoutBtn;

    // ---- The launcher's look: a dark game-style theme, rounded cards, one
    // ---- accent action. All of it is drawn in code (no theme XML), so the
    // ---- same file stays the single source of the UI. ----
    private static final int COL_BG_TOP    = 0xFF101821;
    private static final int COL_BG_BOT    = 0xFF1A2430;
    private static final int COL_CARD      = 0xFF18202B;
    private static final int COL_TEXT      = 0xFFE8EDF4;
    private static final int COL_TEXT_DIM  = 0xFF9FB0C0;
    private static final int COL_ACCENT    = 0xFF3D8BFF;
    private static final int COL_RING      = 0x66FFFFFF;

    private float dp(float v) { return getResources().getDisplayMetrics().density * v; }

    private GradientDrawable pill(int fill, float radiusDp, float strokeDp, int strokeColor) {
        GradientDrawable g = new GradientDrawable();
        g.setColor(fill);
        g.setCornerRadius(dp(radiusDp));
        if (strokeDp > 0) g.setStroke((int) dp(strokeDp), strokeColor);
        return g;
    }

    /** A rounded card the sections sit in. */
    private LinearLayout card(LinearLayout parent) {
        LinearLayout box = new LinearLayout(this);
        box.setOrientation(LinearLayout.VERTICAL);
        box.setBackground(pill(COL_CARD, 14, 1, COL_RING));
        int p = (int) dp(12);
        box.setPadding(p, p, p, p);
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        lp.setMargins(0, (int) dp(8), 0, 0);
        parent.addView(box, lp);
        return box;
    }

    private void stylePrimary(Button b) {
        b.setTextColor(0xFFFFFFFF);
        b.setTypeface(Typeface.DEFAULT_BOLD);
        b.setAllCaps(false);
        b.setBackground(pill(COL_ACCENT, 26, 0, 0));
        int v = (int) dp(14);
        b.setPadding(0, v, 0, v);
    }

    private void styleGhost(Button b) {
        b.setTextColor(COL_TEXT);
        b.setAllCaps(false);
        b.setBackground(pill(0x22FFFFFF, 22, 1, COL_RING));
        int v = (int) dp(10);
        b.setPadding((int) dp(14), v, (int) dp(14), v);
    }

    private void styleText(TextView t, boolean dim) {
        t.setTextColor(dim ? COL_TEXT_DIM : COL_TEXT);
    }

    private void styleEdit(EditText e, String hint) {
        e.setTextColor(COL_TEXT);
        e.setHintTextColor(COL_TEXT_DIM);
        e.setHint(hint);
        e.setBackground(pill(0x11000000, 10, 1, COL_RING));
        int p = (int) dp(10);
        e.setPadding(p, p / 2, p, p / 2);
    }

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        ext = getExternalFilesDir(null);
        buildUi();
        if (ext == null) {           // storage not mounted: say so, keep the UI up
            status.setText("Внешнее хранилище недоступно.");
            play.setEnabled(false);
            return;
        }
        iniFile = new File(ext, "iceage3.ini");
        logFile = new File(new File(ext, "logs"), "last_run_err.txt");
        refresh();
    }

    @Override
    protected void onResume() {
        super.onResume();
        refresh();
    }

    private void buildUi() {
        ScrollView scroll = new ScrollView(this);
        scroll.setFillViewport(true);
        LinearLayout root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        int pad = (int) (getResources().getDisplayMetrics().density * 16);
        root.setPadding(pad, pad, pad, pad);
        GradientDrawable bg = new GradientDrawable(GradientDrawable.Orientation.TOP_BOTTOM,
                new int[] { COL_BG_TOP, COL_BG_BOT });
        root.setBackground(bg);
        scroll.addView(root);

        TextView title = new TextView(this);
        title.setText("Ice Age 3 — нативный порт (beta)");
        title.setTextSize(22);
        title.setTypeface(Typeface.DEFAULT_BOLD);
        title.setTextColor(0xFFFFFFFF);
        root.addView(title);
        TextView subtitle = new TextView(this);
        subtitle.setText("PS3 → Android ARM64 (Vulkan)");
        subtitle.setTextSize(12);
        styleText(subtitle, true);
        root.addView(subtitle);

        status = new TextView(this);
        status.setPadding(0, pad / 2, 0, pad / 2);
        styleText(status, false);
        root.addView(status);

        play = new Button(this);
        play.setText("▶  ИГРАТЬ");
        play.setTextSize(20);
        play.setOnClickListener(v -> startActivity(new android.content.Intent(this, IceAge3Activity.class)));
        stylePrimary(play);
        LinearLayout.LayoutParams playLp = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        playLp.setMargins(0, (int) dp(6), 0, (int) dp(10));
        root.addView(play, playLp);

        installBtn = new Button(this);
        installBtn.setOnClickListener(v -> openIsoPicker());
        styleGhost(installBtn);
        root.addView(installBtn, new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT));
        installStatus = new TextView(this);
        installStatus.setTextSize(12);
        styleText(installStatus, true);
        root.addView(installStatus);

        LinearLayout settingsBox = collapsible(root, "Настройки (пишутся в iceage3.ini)");
        for (int i = 0; i < opts.length; i++) {
            opts[i] = new CheckBox(this);
            opts[i].setText(OPT_LABELS[i]);
            opts[i].setOnClickListener(v -> saveIni());
            styleText(opts[i], false);
            settingsBox.addView(opts[i]);
        }
        LinearLayout op = new LinearLayout(this);
        op.setOrientation(LinearLayout.HORIZONTAL);
        opacity = new EditText(this);
        styleEdit(opacity, "прозрачность %");
        opacity.setInputType(android.text.InputType.TYPE_CLASS_NUMBER);
        opacity.setFilters(new android.text.InputFilter[] { new android.text.InputFilter.LengthFilter(3) });
        op.addView(opacity, new LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f));
        TextView opLabel = new TextView(this);
        opLabel.setText("  прозрачность сенсорных кнопок, % (IA3_TOUCH_OPACITY)");
        styleText(opLabel, true);
        op.addView(opLabel, new LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 3f));
        settingsBox.addView(op);
        opacity.setOnFocusChangeListener((v, has) -> { if (!has) saveIni(); });

        LinearLayout rs = new LinearLayout(this);
        rs.setOrientation(LinearLayout.HORIZONTAL);
        rsScale = new EditText(this);
        styleEdit(rsScale, "1.0");
        rsScale.setInputType(android.text.InputType.TYPE_CLASS_NUMBER | android.text.InputType.TYPE_NUMBER_FLAG_DECIMAL);
        rsScale.setFilters(new android.text.InputFilter[] { new android.text.InputFilter.LengthFilter(5) });
        rs.addView(rsScale, new LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f));
        TextView rsLabel = new TextView(this);
        rsLabel.setText("  масштаб рендера 0.5–8 (RSX_SCALE; пусто = 0.75). Меньше = быстрее,\\n  помогает GPU и FPS на слабых телефонах; 1.0 = полные 1280×720");
        styleText(rsLabel, true);
        rs.addView(rsLabel, new LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 3f));
        rsScale.setOnFocusChangeListener((v, has) -> { if (!has) saveIni(); });
        settingsBox.addView(rs);

        LinearLayout ab = new LinearLayout(this);
        ab.setOrientation(LinearLayout.HORIZONTAL);
        audioBuf = new EditText(this);
        styleEdit(audioBuf, "40");
        audioBuf.setInputType(android.text.InputType.TYPE_CLASS_NUMBER);
        audioBuf.setFilters(new android.text.InputFilter[] { new android.text.InputFilter.LengthFilter(3) });
        ab.addView(audioBuf, new LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f));
        TextView abLabel = new TextView(this);
        abLabel.setText("  буфер звука, мс 20–500 (PS3_AUDIO_BUF_MS; пусто = 40).\\n  Больше = звук реже заикается при просадках FPS");
        styleText(abLabel, true);
        ab.addView(abLabel, new LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 3f));
        audioBuf.setOnFocusChangeListener((v, has) -> { if (!has) saveIni(); });
        settingsBox.addView(ab);

        layoutBtn = new Button(this);
        layoutBtn.setAllCaps(false);
        styleGhost(layoutBtn);
        layoutBtn.setOnClickListener(v -> toggleLayoutEdit());
        settingsBox.addView(layoutBtn);
        TextView layoutHint = new TextView(this);
        layoutHint.setText("Когда включено и вы в игре: тяните кнопку пальцем, SIZE+/SIZE− — размер,\\nOP+/OP− — прозрачность, затем SAVE. После настройте здесь обратно.");
        layoutHint.setTextSize(12);
        styleText(layoutHint, true);
        settingsBox.addView(layoutHint);

        LinearLayout savesBox = collapsible(root, "Сохранения (gamedata + hdd0/home)");
        savesInfo = new TextView(this);
        styleText(savesInfo, false);
        savesBox.addView(savesInfo);
        LinearLayout savesRow = new LinearLayout(this);
        savesRow.setOrientation(LinearLayout.HORIZONTAL);
        backupBtn = rowButton(savesRow, "Бэкап", v -> { Saves.backupNow(ext); refresh(); });
        restoreBtn = rowButton(savesRow, "Восстановить последний", v -> {
            String last = Saves.last(ext);
            if (!last.isEmpty()) Saves.restore(ext, last);
            refresh();
        });
        deleteBtn = rowButton(savesRow, "Удалить последний", v -> {
            String last = Saves.last(ext);
            if (!last.isEmpty()) Saves.deleteBackup(ext, last);
            refresh();
        });
        savesBox.addView(savesRow);
        TextView note = new TextView(this);
        note.setText("Восстановление затирает текущие сохранения копией из бэкапа — запускать до «Играть», пока игра не работает.");
        note.setTextSize(12);
        styleText(note, true);
        savesBox.addView(note);

        LinearLayout logBox = collapsible(root, "Диагностика — хвост лога последнего запуска");
        logView = new TextView(this);
        logView.setTypeface(Typeface.MONOSPACE);
        logView.setTextSize(11);
        logView.setTextColor(Color.parseColor("#FFCCCCCC"));
        logBox.addView(logView);

        setContentView(scroll);
    }

    /** A collapsed-by-default section: a small toggle button plus its card. */
    private LinearLayout collapsible(LinearLayout root, String label) {
        final Button toggle = new Button(this);
        toggle.setText("▸ " + label);
        toggle.setTextSize(14);
        toggle.setAllCaps(false);
        styleGhost(toggle);
        LinearLayout.LayoutParams tlp = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        tlp.setMargins(0, (int) dp(10), 0, 0);
        root.addView(toggle, tlp);
        final LinearLayout box = card(root);
        box.setVisibility(View.GONE);
        toggle.setOnClickListener(v -> {
            boolean open = box.getVisibility() == View.GONE;
            box.setVisibility(open ? View.VISIBLE : View.GONE);
            toggle.setText((open ? "▾ " : "▸ ") + label);
        });
        return box;
    }

    @Override
    protected void onActivityResult(int requestCode, int resultCode, android.content.Intent data) {
        super.onActivityResult(requestCode, resultCode, data);
        if (requestCode == REQ_PICK_ISO && resultCode == RESULT_OK && data != null && data.getData() != null)
            startIsoInstall(data.getData());
    }

    /** ACTION_OPEN_DOCUMENT: the ISO is never copied first -- the installer
     *  reads it through the content fd, wherever the picker found it. */
    private void openIsoPicker() {
        android.content.Intent i = new android.content.Intent(android.content.Intent.ACTION_OPEN_DOCUMENT);
        i.addCategory(android.content.Intent.CATEGORY_OPENABLE);
        i.setType("*/*");
        i.putExtra(android.content.Intent.EXTRA_MIME_TYPES, new String[] {
                "application/octet-stream", "application/x-iso9660-image", "application/vnd.ibm.securecontainer"
        });
        startActivityForResult(android.content.Intent.createChooser(i, "Файл образа игры (ISO)"), REQ_PICK_ISO);
    }

    private void startIsoInstall(android.net.Uri iso) {
        installBtn.setEnabled(false);
        play.setEnabled(false);
        installStatus.setText("Читаю ISO…");
        Installer.installFromIso(this, iso, new Installer.Listener() {
            @Override
            public void onPhase(String message) {
                installStatus.setText(message);
            }

            @Override
            public void onProgress(long filesDone, long filesTotal, long mbDone, long mbTotal) {
                installStatus.setText("Извлечено " + filesDone + "/" + filesTotal
                        + " файлов, " + mbDone + " МБ" + (mbTotal > 0 ? " / " + mbTotal + " МБ" : ""));
            }

            @Override
            public void onDone(String summary) {
                installBtn.setEnabled(true);
                installStatus.setText(summary);
                refresh();
            }

            @Override
            public void onError(String message) {
                installBtn.setEnabled(true);
                installStatus.setText("Ошибка: " + message);
                refresh();
            }
        });
    }

    private Button rowButton(LinearLayout row, String label, View.OnClickListener onClick) {
        Button b = new Button(this);
        b.setText(label);
        b.setAllCaps(false);
        styleGhost(b);
        b.setOnClickListener(onClick);
        row.addView(b, new LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f));
        return b;
    }

    /** IA3_TOUCH_EDIT=1 enables the drag-to-edit mode inside the game overlay;
     *  the button flips it, so no ini hand-editing is needed. */
    private void toggleLayoutEdit() {
        boolean on = "1".equals(readIni("IA3_TOUCH_EDIT", "0"));
        writeIni("IA3_TOUCH_EDIT", on ? "0" : "1");
        refresh();
    }

    private void refresh() {
        File eboot = new File(ext, "game/PS3_GAME/USRDIR/EBOOT.elf");
        if (eboot.isFile()) {
            status.setText("Игра установлена (files/game/PS3_GAME). Нажмите «ИГРАТЬ».");
            status.setTextColor(Color.parseColor("#FF7BD87B"));
            play.setEnabled(true);
            play.setAlpha(1f);
            installBtn.setText("Переустановить из ISO (заменит файлы игры)");
        } else {
            status.setText("Игра ещё не установлена. Нажмите кнопку ниже и выберите ISO —\n"
                    + "установка, извлечение и расшифровка EBOOT.elf проходят сами,\n"
                    + "вручную ничего копировать не нужно.");
            status.setTextColor(Color.parseColor("#FFD8A657"));
            play.setEnabled(false);
            play.setAlpha(0.45f);
            installBtn.setText("Установить игру из ISO");
        }

        for (int i = 0; i < opts.length; i++) opts[i].setChecked("1".equals(readIni(OPT_KEYS[i], OPT_DEFAULTS[i])));
        String op = readIni("IA3_TOUCH_OPACITY", "");
        if (!opacity.getText().toString().equals(op)) opacity.setText(op);
        String sc = readIni("RSX_SCALE", "");
        if (!rsScale.getText().toString().equals(sc)) rsScale.setText(sc);
        String ab = readIni("PS3_AUDIO_BUF_MS", "");
        if (!audioBuf.getText().toString().equals(ab)) audioBuf.setText(ab);
        boolean editing = "1".equals(readIni("IA3_TOUCH_EDIT", "0"));
        layoutBtn.setText(editing
                ? "Раскладка сенсорных кнопок: ВЫКЛЮЧИТЬ настройку"
                : "Раскладка сенсорных кнопок: включить настройку");

        String last = Saves.last(ext);
        savesInfo.setText(last.isEmpty()
                ? "Бэкапов пока нет."
                : "Последний бэкап: " + last + (Saves.list(ext).size() > 1
                        ? " (всего: " + Saves.list(ext).size() + ")" : ""));

        StringBuilder log = new StringBuilder();
        try (FileInputStream in = new FileInputStream(logFile)) {
            byte[] buf = new byte[32768];
            int n = in.read(buf);
            String[] lines = new String(buf, 0, Math.max(0, n), StandardCharsets.UTF_8).split("\n");
            for (int i = Math.max(0, lines.length - 60); i < lines.length; i++) log.append(lines[i]).append('\n');
            if (log.length() == 0) log.append("(лог пуст)");
        } catch (Exception ignored) {
            log.append("(логов ещё нет — игра ни разу не запускалась)");
        }
        logView.setText(log.toString());
    }

    private void saveIni() {
        for (int i = 0; i < opts.length; i++) writeIni(OPT_KEYS[i], opts[i].isChecked() ? "1" : "0");
        try {
            String v = opacity.getText().toString().trim();
            if (!v.isEmpty()) {
                int n = Integer.parseInt(v);
                if (n >= 1 && n <= 100) writeIni("IA3_TOUCH_OPACITY", String.valueOf(n));
            }
        } catch (NumberFormatException ignored) { }
        try {
            String v = rsScale.getText().toString().trim();
            if (v.isEmpty()) writeIni("RSX_SCALE", null);      // removed: the runtime default (1.0) stands
            else {
                float f = Float.parseFloat(v);
                if (f >= 0.5f && f <= 8f) writeIni("RSX_SCALE", v);
            }
        } catch (NumberFormatException ignored) { }
        try {
            String v = audioBuf.getText().toString().trim();
            if (v.isEmpty()) writeIni("PS3_AUDIO_BUF_MS", null);
            else {
                int n = Integer.parseInt(v);
                if (n >= 20 && n <= 500) writeIni("PS3_AUDIO_BUF_MS", String.valueOf(n));
            }
        } catch (NumberFormatException ignored) { }
    }

    /** iceage3.ini: KEY=VALUE lines; unknown lines survive, android_main.cpp's
     *  apply_ini reads the same file before its own defaults. */
    private String readIni(String key, String fallback) {
        for (String line : iniLines()) {
            int eq = line.indexOf('=');
            if (eq > 0 && line.substring(0, eq).trim().equals(key))
                return line.substring(eq + 1).trim();
        }
        return fallback;
    }

    private void writeIni(String key, String value) {
        ArrayList<String> lines = iniLines();
        int found = -1;
        for (int i = 0; i < lines.size(); i++) {
            int eq = lines.get(i).indexOf('=');
            if (eq > 0 && lines.get(i).substring(0, eq).trim().equals(key)) { found = i; break; }
        }
        if (value == null) {                     // remove the key: the runtime default stands
            if (found >= 0) lines.remove(found);
        } else if (found >= 0) {
            lines.set(found, key + "=" + value);
        } else {
            lines.add(key + "=" + value);
        }
        try (FileOutputStream out = new FileOutputStream(iniFile)) {
            StringBuilder sb = new StringBuilder();
            for (String line : lines) sb.append(line).append('\n');
            out.write(sb.toString().getBytes(StandardCharsets.UTF_8));
        } catch (Exception ignored) { }
    }

    private ArrayList<String> iniLines() {
        ArrayList<String> lines = new ArrayList<>();
        try (FileInputStream in = new FileInputStream(iniFile)) {
            byte[] buf = new byte[16384];
            int n = in.read(buf);
            for (String line : new String(buf, 0, Math.max(0, n), StandardCharsets.UTF_8).split("\n"))
                lines.add(line);
        } catch (Exception ignored) { }
        return lines;
    }
}
