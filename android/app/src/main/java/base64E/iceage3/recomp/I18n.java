package base64E.iceage3.recomp;

import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.Locale;

/**
 * Lightweight EN / RU / KK localization helper (no XML resource overhead).
 * Language is stored in files/iceage3.ini under IA3_LANG ("en", "ru", "kk").
 * Falls back to the device system locale on first launch.
 */
final class I18n {
    static final String LANG_EN = "en";
    static final String LANG_RU = "ru";
    static final String LANG_KK = "kk";

    private I18n() { }

    static String systemDefault() {
        String l = Locale.getDefault().getLanguage();
        if ("kk".equals(l) || "kaz".equals(l)) return LANG_KK;
        if ("ru".equals(l) || "rus".equals(l)) return LANG_RU;
        return LANG_EN;
    }

    static String load(File iniFile) {
        if (iniFile != null && iniFile.isFile()) {
            try (FileInputStream in = new FileInputStream(iniFile)) {
                byte[] buf = new byte[16384];
                int n = in.read(buf);
                String s = new String(buf, 0, Math.max(0, n), StandardCharsets.UTF_8);
                for (String line : s.split("\n")) {
                    int eq = line.indexOf('=');
                    if (eq > 0 && "IA3_LANG".equals(line.substring(0, eq).trim())) {
                        String v = line.substring(eq + 1).trim();
                        if (LANG_EN.equals(v) || LANG_RU.equals(v) || LANG_KK.equals(v)) return v;
                    }
                }
            } catch (Exception ignored) { }
        }
        return systemDefault();
    }

    static void save(File iniFile, String lang) {
        if (iniFile == null) return;
        String safe = (LANG_RU.equals(lang) || LANG_KK.equals(lang)) ? lang : LANG_EN;
        ArrayList<String> lines = new ArrayList<>();
        boolean found = false;
        if (iniFile.isFile()) {
            try (FileInputStream in = new FileInputStream(iniFile)) {
                byte[] buf = new byte[16384];
                int n = in.read(buf);
                String s = new String(buf, 0, Math.max(0, n), StandardCharsets.UTF_8);
                for (String line : s.split("\n")) {
                    if (line.isEmpty()) continue;
                    int eq = line.indexOf('=');
                    if (eq > 0 && "IA3_LANG".equals(line.substring(0, eq).trim())) {
                        lines.add("IA3_LANG=" + safe);
                        found = true;
                    } else {
                        lines.add(line);
                    }
                }
            } catch (Exception ignored) { }
        }
        if (!found) lines.add("IA3_LANG=" + safe);
        try (FileOutputStream out = new FileOutputStream(iniFile)) {
            StringBuilder sb = new StringBuilder();
            for (String line : lines) sb.append(line).append('\n');
            out.write(sb.toString().getBytes(StandardCharsets.UTF_8));
        } catch (Exception ignored) { }
    }

    static String next(String lang) {
        if (LANG_EN.equals(lang)) return LANG_RU;
        if (LANG_RU.equals(lang)) return LANG_KK;
        return LANG_EN;
    }

    static String langDisplay(String lang) {
        if (LANG_KK.equals(lang)) return "Қазақша";
        if (LANG_RU.equals(lang)) return "Русский";
        return "English";
    }

    static String tr(String lang, String en, String ru, String kk) {
        if (LANG_KK.equals(lang)) return kk;
        if (LANG_RU.equals(lang)) return ru;
        return en;
    }
}
