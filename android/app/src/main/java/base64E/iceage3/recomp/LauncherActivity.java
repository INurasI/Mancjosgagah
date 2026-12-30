package base64E.iceage3.recomp;

import android.app.Activity;
import android.content.Intent;
import android.graphics.Color;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.net.Uri;
import android.os.Bundle;
import android.view.Gravity;
import android.view.View;
import android.widget.Button;
import android.widget.CheckBox;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;
import android.widget.Toast;

import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.InputStream;
import java.io.OutputStream;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;

/**
 * Ice Age 3 — Android launcher (release).
 * Styled after Ice Age's glacier & prehistoric acorn palette, localized in
 * English, Russian and Kazakh (IA3_LANG), with 1-tap SAF Export/Import saves
 * and minimal player-facing settings.
 */
public class LauncherActivity extends Activity {
    private static final int REQ_PICK_ISO = 101;
    private static final int REQ_EXPORT_SAVES = 102;
    private static final int REQ_IMPORT_SAVES = 103;

    private File ext, iniFile, logFile;
    private String lang = I18n.LANG_EN;

    private TextView status, savesInfo, logView, installStatus;
    private Button play, installBtn, layoutBtn, exportBtn, importBtn, quickRestoreBtn;
    private final CheckBox[] opts = new CheckBox[3];
    private static final String[] OPT_KEYS = {
            "IA3_FPS", "PS3_NO_SAIL", "SPU_INTERP_UNLIFTED"
    };
    private static final String[] OPT_DEFAULTS = { "1", "1", "1" };

    // ---- Ice Age Glacier & Acorn Theme ----
    private static final int COL_SKY_TOP    = 0xFF0A2239;
    private static final int COL_SKY_MID    = 0xFF123B5D;
    private static final int COL_ICE_BOT    = 0xFF1B5A7E;
    private static final int COL_CARD       = 0xCC0F2E49;
    private static final int COL_CARD_RING  = 0x88AEEBFF;
    private static final int COL_TEXT       = 0xFFF0F9FF;
    private static final int COL_TEXT_DIM   = 0xFFBAE6FD;
    private static final int COL_PLAY_TOP   = 0xFF38BDF8;
    private static final int COL_PLAY_BOT   = 0xFF0284C7;
    private static final int COL_AMBER_TOP  = 0xFFFBBF24;
    private static final int COL_AMBER_BOT  = 0xFFD97706;
    private static final int COL_GHOST      = 0x30AEEBFF;
    private static final int COL_OK         = 0xFF6EE7B7;
    private static final int COL_WARN       = 0xFFFCD34D;

    private float dp(float v) { return getResources().getDisplayMetrics().density * v; }

    private GradientDrawable gradPill(int top, int bot, float radiusDp, float strokeDp, int strokeColor) {
        GradientDrawable g = new GradientDrawable(GradientDrawable.Orientation.TOP_BOTTOM, new int[] { top, bot });
        g.setCornerRadius(dp(radiusDp));
        if (strokeDp > 0) g.setStroke(Math.max(1, (int) dp(strokeDp)), strokeColor);
        return g;
    }

    private GradientDrawable solidPill(int fill, float radiusDp, float strokeDp, int strokeColor) {
        GradientDrawable g = new GradientDrawable();
        g.setColor(fill);
        g.setCornerRadius(dp(radiusDp));
        if (strokeDp > 0) g.setStroke(Math.max(1, (int) dp(strokeDp)), strokeColor);
        return g;
    }

    private LinearLayout card(LinearLayout parent) {
        LinearLayout box = new LinearLayout(this);
        box.setOrientation(LinearLayout.VERTICAL);
        box.setBackground(solidPill(COL_CARD, 16, 1.2f, COL_CARD_RING));
        int p = (int) dp(12);
        box.setPadding(p, p, p, p);
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        lp.setMargins(0, (int) dp(8), 0, 0);
        parent.addView(box, lp);
        return box;
    }

    private void stylePlay(Button b) {
        b.setTextColor(0xFFFFFFFF);
        b.setTypeface(Typeface.DEFAULT_BOLD);
        b.setAllCaps(false);
        b.setBackground(gradPill(COL_PLAY_TOP, COL_PLAY_BOT, 26, 1.5f, 0xCCFFFFFF));
        int v = (int) dp(14);
        b.setPadding(0, v, 0, v);
    }

    private void styleAmber(Button b) {
        b.setTextColor(0xFF1E1404);
        b.setTypeface(Typeface.DEFAULT_BOLD);
        b.setAllCaps(false);
        b.setBackground(gradPill(COL_AMBER_TOP, COL_AMBER_BOT, 20, 1.2f, 0xEEFFFBEB));
        int v = (int) dp(11);
        b.setPadding((int) dp(14), v, (int) dp(14), v);
    }

    private void styleGhost(Button b) {
        b.setTextColor(COL_TEXT);
        b.setAllCaps(false);
        b.setBackground(solidPill(COL_GHOST, 20, 1.0f, COL_CARD_RING));
        int v = (int) dp(10);
        b.setPadding((int) dp(14), v, (int) dp(14), v);
    }

    private void styleLangBtn(Button b, boolean active) {
        b.setAllCaps(false);
        b.setTextSize(12);
        b.setTypeface(active ? Typeface.DEFAULT_BOLD : Typeface.DEFAULT);
        b.setTextColor(active ? 0xFF0A2239 : COL_TEXT);
        b.setBackground(active
                ? gradPill(0xFFE0F2FE, 0xFF7DD3FC, 14, 1.0f, 0xFFFFFFFF)
                : solidPill(0x22FFFFFF, 14, 1.0f, 0x55BAE6FD));
        int h = (int) dp(10), v = (int) dp(6);
        b.setPadding(h, v, h, v);
        b.setMinHeight(0);
        b.setMinimumHeight(0);
        b.setMinWidth(0);
        b.setMinimumWidth(0);
    }

    private String tr(String en, String ru, String kk) {
        return I18n.tr(lang, en, ru, kk);
    }

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        ext = getExternalFilesDir(null);
        if (ext != null) {
            iniFile = new File(ext, "iceage3.ini");
            logFile = new File(new File(ext, "logs"), "last_run_err.txt");
            lang = I18n.load(iniFile);
        } else {
            lang = I18n.systemDefault();
        }
        buildUi();
        if (ext == null) {
            status.setText(tr("Storage unavailable.", "Хранилище недоступно.", "Жад қолжетімсіз."));
            play.setEnabled(false);
            return;
        }
        refresh();
    }

    @Override
    protected void onResume() {
        super.onResume();
        if (iniFile != null) {
            String cur = I18n.load(iniFile);
            if (!cur.equals(lang)) {
                lang = cur;
                buildUi();
            }
        }
        if (ext != null) refresh();
    }

    private void setLang(String next) {
        if (next.equals(lang)) return;
        lang = next;
        I18n.save(iniFile, lang);
        buildUi();
        refresh();
    }

    private void buildUi() {
        ScrollView scroll = new ScrollView(this);
        scroll.setFillViewport(true);
        LinearLayout root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        int pad = (int) dp(16);
        root.setPadding(pad, (int) dp(12), pad, (int) dp(14));
        GradientDrawable bg = new GradientDrawable(
                GradientDrawable.Orientation.TOP_BOTTOM,
                new int[] { COL_SKY_TOP, COL_SKY_MID, COL_ICE_BOT });
        root.setBackground(bg);
        scroll.addView(root);

        // ---- Header + Language Switcher (EN | RU | KZ) ----
        LinearLayout header = new LinearLayout(this);
        header.setOrientation(LinearLayout.HORIZONTAL);
        header.setGravity(Gravity.CENTER_VERTICAL);

        LinearLayout titleCol = new LinearLayout(this);
        titleCol.setOrientation(LinearLayout.VERTICAL);
        TextView title = new TextView(this);
        title.setText("ICE AGE 3");
        title.setTextSize(26);
        title.setTypeface(Typeface.DEFAULT_BOLD);
        title.setTextColor(0xFFFFFFFF);
        title.setShadowLayer(dp(6), 0, dp(2), 0xAA0284C7);
        titleCol.addView(title);

        TextView subtitle = new TextView(this);
        subtitle.setText(tr("Dawn of the Dinosaurs · Android",
                            "Эра динозавров · Android",
                            "Динозаврлар дәуірі · Android"));
        subtitle.setTextSize(12);
        subtitle.setTextColor(COL_TEXT_DIM);
        titleCol.addView(subtitle);
        header.addView(titleCol, new LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f));

        LinearLayout langBar = new LinearLayout(this);
        langBar.setOrientation(LinearLayout.HORIZONTAL);
        langBar.setGravity(Gravity.CENTER_VERTICAL);
        String[] codes = { I18n.LANG_EN, I18n.LANG_RU, I18n.LANG_KK };
        String[] labels = { "EN", "RU", "KZ" };
        for (int i = 0; i < codes.length; i++) {
            final String code = codes[i];
            Button lb = new Button(this);
            lb.setText(labels[i]);
            styleLangBtn(lb, code.equals(lang));
            lb.setOnClickListener(v -> setLang(code));
            LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(
                    LinearLayout.LayoutParams.WRAP_CONTENT, LinearLayout.LayoutParams.WRAP_CONTENT);
            if (i > 0) lp.setMargins((int) dp(6), 0, 0, 0);
            langBar.addView(lb, lp);
        }
        header.addView(langBar);
        root.addView(header);

        // ---- Status & Main Actions ----
        status = new TextView(this);
        status.setPadding(0, (int) dp(8), 0, (int) dp(6));
        status.setTextSize(13);
        status.setTextColor(COL_TEXT);
        root.addView(status);

        LinearLayout mainRow = new LinearLayout(this);
        mainRow.setOrientation(LinearLayout.HORIZONTAL);
        mainRow.setGravity(Gravity.CENTER_VERTICAL);

        play = new Button(this);
        play.setText(tr("▶  PLAY", "▶  ИГРАТЬ", "▶  ОЙНАУ"));
        play.setTextSize(19);
        stylePlay(play);
        play.setOnClickListener(v -> startActivity(new Intent(this, IceAge3Activity.class)));
        LinearLayout.LayoutParams playLp = new LinearLayout.LayoutParams(
                0, LinearLayout.LayoutParams.WRAP_CONTENT, 1.35f);
        mainRow.addView(play, playLp);

        installBtn = new Button(this);
        styleGhost(installBtn);
        installBtn.setTextSize(13);
        installBtn.setOnClickListener(v -> openIsoPicker());
        LinearLayout.LayoutParams instLp = new LinearLayout.LayoutParams(
                0, LinearLayout.LayoutParams.WRAP_CONTENT, 1.0f);
        instLp.setMargins((int) dp(10), 0, 0, 0);
        mainRow.addView(installBtn, instLp);
        root.addView(mainRow);

        installStatus = new TextView(this);
        installStatus.setTextSize(12);
        installStatus.setTextColor(COL_TEXT_DIM);
        installStatus.setPadding(0, (int) dp(4), 0, 0);
        root.addView(installStatus);

        // ---- Simple Saves Card (5-year-old friendly: Export / Import) ----
        LinearLayout savesCard = card(root);
        TextView savesTitle = new TextView(this);
        savesTitle.setText(tr("SAVES", "СОХРАНЕНИЯ", "САҚТАУЛАР"));
        savesTitle.setTextSize(12);
        savesTitle.setTypeface(Typeface.DEFAULT_BOLD);
        savesTitle.setTextColor(COL_AMBER_TOP);
        savesCard.addView(savesTitle);

        savesInfo = new TextView(this);
        savesInfo.setTextSize(12);
        savesInfo.setTextColor(COL_TEXT_DIM);
        savesInfo.setPadding(0, (int) dp(2), 0, (int) dp(8));
        savesCard.addView(savesInfo);

        LinearLayout savesRow = new LinearLayout(this);
        savesRow.setOrientation(LinearLayout.HORIZONTAL);

        exportBtn = new Button(this);
        exportBtn.setText(tr("↑  Export", "↑  Экспорт", "↑  Экспорт"));
        exportBtn.setTextSize(15);
        styleAmber(exportBtn);
        exportBtn.setOnClickListener(v -> openExportSaves());
        savesRow.addView(exportBtn, new LinearLayout.LayoutParams(
                0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f));

        importBtn = new Button(this);
        importBtn.setText(tr("↓  Import", "↓  Импорт", "↓  Импорт"));
        importBtn.setTextSize(15);
        styleGhost(importBtn);
        importBtn.setTypeface(Typeface.DEFAULT_BOLD);
        importBtn.setOnClickListener(v -> openImportSaves());
        LinearLayout.LayoutParams impLp = new LinearLayout.LayoutParams(
                0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f);
        impLp.setMargins((int) dp(10), 0, 0, 0);
        savesRow.addView(importBtn, impLp);

        quickRestoreBtn = new Button(this);
        quickRestoreBtn.setText(tr("↺ Undo", "↺ Назад", "↺ Қайту"));
        quickRestoreBtn.setTextSize(13);
        styleGhost(quickRestoreBtn);
        quickRestoreBtn.setOnClickListener(v -> {
            String last = Saves.last(ext);
            if (!last.isEmpty() && Saves.restore(ext, last)) {
                Toast.makeText(this, tr("Restored!", "Восстановлено!", "Қалпына келді!"),
                        Toast.LENGTH_SHORT).show();
            }
            refresh();
        });
        LinearLayout.LayoutParams undoLp = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.WRAP_CONTENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        undoLp.setMargins((int) dp(10), 0, 0, 0);
        savesRow.addView(quickRestoreBtn, undoLp);
        savesCard.addView(savesRow);

        // ---- Clean Settings (only useful, easy-to-understand toggles) ----
        LinearLayout settingsBox = collapsible(root,
                tr("Settings & Controls", "Настройки и управление", "Баптаулар және басқару"));
        String[] optLabels = {
                tr("Show FPS counter", "Показывать FPS", "FPS көрсету"),
                tr("Fast boot (skip intro videos)", "Быстрый запуск (без роликов)", "Жылдам қосу (видеосыз)"),
                tr("Sound & SPU compatibility", "Совместимость звука и SPU", "Дыбыс пен SPU үйлесімділігі")
        };
        for (int i = 0; i < opts.length; i++) {
            opts[i] = new CheckBox(this);
            opts[i].setText(optLabels[i]);
            opts[i].setTextColor(COL_TEXT);
            opts[i].setTextSize(14);
            opts[i].setOnClickListener(v -> saveIni());
            settingsBox.addView(opts[i]);
        }
        layoutBtn = new Button(this);
        styleGhost(layoutBtn);
        layoutBtn.setOnClickListener(v -> toggleLayoutEdit());
        LinearLayout.LayoutParams editLp = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        editLp.setMargins(0, (int) dp(8), 0, 0);
        settingsBox.addView(layoutBtn, editLp);

        // ---- Diagnostics Log (collapsed) ----
        LinearLayout logBox = collapsible(root,
                tr("Last launch log", "Лог последнего запуска", "Соңғы іске қосу логы"));
        logView = new TextView(this);
        logView.setTypeface(Typeface.MONOSPACE);
        logView.setTextSize(11);
        logView.setTextColor(COL_TEXT_DIM);
        logBox.addView(logView);

        // ---- Footer: Telegram + Author (always preserved) ----
        LinearLayout foot = new LinearLayout(this);
        foot.setOrientation(LinearLayout.HORIZONTAL);
        foot.setGravity(Gravity.CENTER_VERTICAL);
        LinearLayout.LayoutParams flp = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        flp.setMargins(0, (int) dp(12), 0, 0);

        Button tg = new Button(this);
        tg.setText("Telegram: @android_port");
        tg.setTextSize(13);
        styleGhost(tg);
        tg.setOnClickListener(v -> startActivity(new Intent(
                Intent.ACTION_VIEW, Uri.parse("https://t.me/android_port"))));
        foot.addView(tg, new LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f));

        TextView author = new TextView(this);
        author.setText(tr("Author: @base64E", "Автор: @base64E", "Автор: @base64E"));
        author.setTextSize(12);
        author.setTextColor(COL_TEXT_DIM);
        LinearLayout.LayoutParams alp = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.WRAP_CONTENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        alp.setMargins((int) dp(10), 0, 0, 0);
        foot.addView(author, alp);
        root.addView(foot, flp);

        setContentView(scroll);
    }

    private LinearLayout collapsible(LinearLayout root, String label) {
        final Button toggle = new Button(this);
        toggle.setText("▸  " + label);
        toggle.setTextSize(14);
        toggle.setAllCaps(false);
        toggle.setGravity(Gravity.START | Gravity.CENTER_VERTICAL);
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
            toggle.setText((open ? "▾  " : "▸  ") + label);
        });
        return box;
    }

    @Override
    protected void onActivityResult(int requestCode, int resultCode, Intent data) {
        super.onActivityResult(requestCode, resultCode, data);
        if (resultCode != RESULT_OK || data == null || data.getData() == null) return;
        Uri uri = data.getData();
        if (requestCode == REQ_PICK_ISO) {
            startIsoInstall(uri);
        } else if (requestCode == REQ_EXPORT_SAVES) {
            handleExportSaves(uri);
        } else if (requestCode == REQ_IMPORT_SAVES) {
            handleImportSaves(uri);
        }
    }

    private void openIsoPicker() {
        Intent i = new Intent(Intent.ACTION_OPEN_DOCUMENT);
        i.addCategory(Intent.CATEGORY_OPENABLE);
        i.setType("*/*");
        i.putExtra(Intent.EXTRA_MIME_TYPES, new String[] {
                "application/octet-stream", "application/x-iso9660-image", "application/vnd.ibm.securecontainer"
        });
        startActivityForResult(Intent.createChooser(i, tr("Select ISO", "Выберите ISO", "ISO таңдаңыз")), REQ_PICK_ISO);
    }

    private void openExportSaves() {
        Intent i = new Intent(Intent.ACTION_CREATE_DOCUMENT);
        i.addCategory(Intent.CATEGORY_OPENABLE);
        i.setType("application/zip");
        i.putExtra(Intent.EXTRA_TITLE, Saves.suggestedExportName());
        startActivityForResult(i, REQ_EXPORT_SAVES);
    }

    private void openImportSaves() {
        Intent i = new Intent(Intent.ACTION_OPEN_DOCUMENT);
        i.addCategory(Intent.CATEGORY_OPENABLE);
        i.setType("application/zip");
        startActivityForResult(Intent.createChooser(i, tr("Select Saves ZIP", "Выберите ZIP", "ZIP таңдаңыз")), REQ_IMPORT_SAVES);
    }

    private void handleExportSaves(Uri uri) {
        new Thread(() -> {
            try (OutputStream out = getContentResolver().openOutputStream(uri)) {
                if (out == null) throw new Exception("no stream");
                int n = Saves.exportToZip(ext, out);
                runOnUiThread(() -> {
                    Toast.makeText(this,
                            n > 0 ? tr("Exported!", "Экспорт готов!", "Экспорт дайын!")
                                  : tr("No saves yet", "Сохранений нет", "Сақтау жоқ"),
                            Toast.LENGTH_SHORT).show();
                    refresh();
                });
            } catch (Exception e) {
                runOnUiThread(() -> Toast.makeText(this,
                        tr("Export failed", "Ошибка экспорта", "Экспорт қатесі"),
                        Toast.LENGTH_SHORT).show());
            }
        }, "saves-export").start();
    }

    private void handleImportSaves(Uri uri) {
        new Thread(() -> {
            try (InputStream in = getContentResolver().openInputStream(uri)) {
                if (in == null) throw new Exception("no stream");
                int n = Saves.importFromZip(ext, in);
                runOnUiThread(() -> {
                    Toast.makeText(this,
                            n > 0 ? tr("Imported!", "Импорт готов!", "Импорт дайын!")
                                  : tr("Empty ZIP", "Пустой ZIP", "Бос ZIP"),
                            Toast.LENGTH_SHORT).show();
                    refresh();
                });
            } catch (Exception e) {
                runOnUiThread(() -> Toast.makeText(this,
                        tr("Import failed", "Ошибка импорта", "Импорт қатесі"),
                        Toast.LENGTH_SHORT).show());
            }
        }, "saves-import").start();
    }

    private void startIsoInstall(Uri iso) {
        installBtn.setEnabled(false);
        play.setEnabled(false);
        installStatus.setText(tr("Reading ISO…", "Читаю ISO…", "ISO оқылуда…"));
        Installer.installFromIso(this, iso, new Installer.Listener() {
            @Override public void onPhase(String message) {
                installStatus.setText(message);
            }
            @Override public void onProgress(long done, long total, long mbDone, long mbTotal) {
                installStatus.setText(tr("Extracted ", "Извлечено ", "Шығарылды ")
                        + done + "/" + total + " · " + mbDone + (mbTotal > 0 ? " / " + mbTotal : "") + " MB");
            }
            @Override public void onDone(String summary) {
                installBtn.setEnabled(true);
                installStatus.setText(summary);
                refresh();
            }
            @Override public void onError(String message) {
                installBtn.setEnabled(true);
                installStatus.setText(tr("Error: ", "Ошибка: ", "Қате: ") + message);
                refresh();
            }
        });
    }

    private void toggleLayoutEdit() {
        boolean on = "1".equals(readIni("IA3_TOUCH_EDIT", "0"));
        writeIni("IA3_TOUCH_EDIT", on ? "0" : "1");
        refresh();
    }

    private void refresh() {
        File eboot = new File(ext, "game/PS3_GAME/USRDIR/EBOOT.elf");
        if (eboot.isFile()) {
            status.setText(tr("✓ Ready to play", "✓ Игра готова", "✓ Ойын дайын"));
            status.setTextColor(COL_OK);
            play.setEnabled(true);
            play.setAlpha(1f);
            installBtn.setText(tr("Reinstall ISO", "Переустановить ISO", "ISO қайта орнату"));
        } else {
            status.setText(tr("Select your Ice Age 3 ISO to install.",
                              "Выберите ваш ISO Ice Age 3 для установки.",
                              "Орнату үшін Ice Age 3 ISO файлын таңдаңыз."));
            status.setTextColor(COL_WARN);
            play.setEnabled(false);
            play.setAlpha(0.45f);
            installBtn.setText(tr("Install ISO", "Установить ISO", "ISO орнату"));
        }

        for (int i = 0; i < opts.length; i++) {
            opts[i].setChecked("1".equals(readIni(OPT_KEYS[i], OPT_DEFAULTS[i])));
        }
        boolean editing = "1".equals(readIni("IA3_TOUCH_EDIT", "0"));
        layoutBtn.setText(editing
                ? tr("Layout editor on start: ON", "Редактор при старте: ВКЛ", "Старттағы редактор: ҚОСУЛЫ")
                : tr("Layout editor on start: OFF", "Редактор при старте: ВЫКЛ", "Старттағы редактор: ӨШІРУЛІ"));

        String last = Saves.last(ext);
        boolean hasBackup = !last.isEmpty();
        quickRestoreBtn.setVisibility(hasBackup ? View.VISIBLE : View.GONE);
        savesInfo.setText(hasBackup
                ? tr("Last backup: ", "Последняя копия: ", "Соңғы көшірме: ") + last
                : tr("Tap Export to save a copy.", "Нажмите Экспорт для копии.", "Көшірме үшін Экспорт басыңыз."));

        StringBuilder log = new StringBuilder();
        try (FileInputStream in = new FileInputStream(logFile)) {
            byte[] buf = new byte[32768];
            int n = in.read(buf);
            String[] lines = new String(buf, 0, Math.max(0, n), StandardCharsets.UTF_8).split("\n");
            for (int i = Math.max(0, lines.length - 40); i < lines.length; i++) log.append(lines[i]).append('\n');
            if (log.length() == 0) log.append("—");
        } catch (Exception ignored) {
            log.append(tr("(no log yet)", "(лога пока нет)", "(лог әлі жоқ)"));
        }
        logView.setText(log.toString());
    }

    private void saveIni() {
        for (int i = 0; i < opts.length; i++) writeIni(OPT_KEYS[i], opts[i].isChecked() ? "1" : "0");
    }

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
        if (value == null) {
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
                if (!line.isEmpty()) lines.add(line);
        } catch (Exception ignored) { }
        return lines;
    }
}
