package kz.inurasi.iceage3;

import android.app.Activity;
import android.graphics.Color;
import android.graphics.Typeface;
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
 * save backups (Stage 7, Saves.java) and a diagnostics view of the last
 * run's log. No on-device ISO picker: the decrypted game/ folder is placed
 * in Android/data/kz.inurasi.iceage3/files by the player (D4), the launcher
 * only verifies it.
 */
public class LauncherActivity extends Activity {
    private File ext, iniFile, logFile;
    private TextView status, savesInfo, logView;
    private Button play, backupBtn, restoreBtn, deleteBtn;
    private final CheckBox[] opts = new CheckBox[4];
    private static final String[] OPT_KEYS = {
            "PS3_VERBOSE", "SPU_INTERP_UNLIFTED", "PS3_NO_SAIL", "PS3RECOMP_VK_GUEST_PROGRAMS"
    };
    // The effective defaults android_main.cpp applies when the ini has no
    // key; the checkboxes show what the game will actually run with.
    private static final String[] OPT_DEFAULTS = { "0", "1", "1", "1" };
    private static final String[] OPT_LABELS = {
            "Подробный лог (PS3_VERBOSE)", "SPU-интерполятор для неполифтованного кода",
            "Без кат-сцен cellSail (PS3_NO_SAIL)", "Гостевые шейдеры Vulkan (guest programs)"
    };
    private EditText opacity;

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
        LinearLayout root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        int pad = (int) (getResources().getDisplayMetrics().density * 16);
        root.setPadding(pad, pad, pad, pad);
        scroll.addView(root);

        TextView title = new TextView(this);
        title.setText("Ice Age 3 — нативный порт (beta)");
        title.setTextSize(20);
        title.setTypeface(Typeface.DEFAULT_BOLD);
        root.addView(title);

        status = new TextView(this);
        status.setPadding(0, pad / 2, 0, pad / 2);
        root.addView(status);

        play = new Button(this);
        play.setText("Играть");
        play.setOnClickListener(v -> startActivity(new android.content.Intent(this, IceAge3Activity.class)));
        root.addView(play);

        addSection(root, "Настройки (пишутся в iceage3.ini)");
        for (int i = 0; i < opts.length; i++) {
            opts[i] = new CheckBox(this);
            opts[i].setText(OPT_LABELS[i]);
            opts[i].setOnClickListener(v -> saveIni());
            root.addView(opts[i]);
        }
        LinearLayout op = new LinearLayout(this);
        op.setOrientation(LinearLayout.HORIZONTAL);
        opacity = new EditText(this);
        opacity.setInputType(android.text.InputType.TYPE_CLASS_NUMBER);
        opacity.setFilters(new android.text.InputFilter[] { new android.text.InputFilter.LengthFilter(3) });
        op.addView(opacity, new LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f));
        TextView opLabel = new TextView(this);
        opLabel.setText("  прозрачность сенсорных кнопок, % (IA3_TOUCH_OPACITY)");
        op.addView(opLabel, new LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 3f));
        root.addView(op);
        opacity.setOnFocusChangeListener((v, has) -> { if (!has) saveIni(); });

        addSection(root, "Сохранения (gamedata + hdd0/home)");
        savesInfo = new TextView(this);
        root.addView(savesInfo);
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
        root.addView(savesRow);
        TextView note = new TextView(this);
        note.setText("Восстановление затирает текущие сохранения копией из бэкапа — запускать до «Играть», пока игра не работает.");
        note.setTextSize(12);
        root.addView(note);

        addSection(root, "Диагностика — хвост лога последнего запуска");
        logView = new TextView(this);
        logView.setTypeface(Typeface.MONOSPACE);
        logView.setTextSize(11);
        logView.setTextColor(Color.parseColor("#FFCCCCCC"));
        root.addView(logView);

        setContentView(scroll);
    }

    private Button rowButton(LinearLayout row, String label, View.OnClickListener onClick) {
        Button b = new Button(this);
        b.setText(label);
        b.setOnClickListener(onClick);
        row.addView(b, new LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f));
        return b;
    }

    private void addSection(LinearLayout root, String label) {
        TextView t = new TextView(this);
        t.setText(label);
        t.setTypeface(Typeface.DEFAULT_BOLD);
        t.setPadding(0, (int) (getResources().getDisplayMetrics().density * 12), 0, 4);
        root.addView(t);
    }

    private void refresh() {
        File eboot = new File(ext, "game/PS3_GAME/USRDIR/EBOOT.elf");
        if (eboot.isFile()) {
            status.setText("Игровые файлы на месте: game/PS3_GAME/USRDIR/EBOOT.elf");
            status.setTextColor(Color.parseColor("#FF7BD87B"));
            play.setEnabled(true);
        } else {
            status.setText("Нет игровых файлов. Положите расшифрованный каталог game/ в\n"
                    + "Android/data/kz.inurasi.iceage3/files/ (game/PS3_GAME/USRDIR/EBOOT.elf).");
            status.setTextColor(Color.parseColor("#FFD8A657"));
            play.setEnabled(false);
        }

        for (int i = 0; i < opts.length; i++) opts[i].setChecked("1".equals(readIni(OPT_KEYS[i], OPT_DEFAULTS[i])));
        String op = readIni("IA3_TOUCH_OPACITY", "");
        if (!opacity.getText().toString().equals(op)) opacity.setText(op);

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
        if (found >= 0) lines.set(found, key + "=" + value);
        else lines.add(key + "=" + value);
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
