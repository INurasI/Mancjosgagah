package base64E.iceage3.recomp;

import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.text.SimpleDateFormat;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.Date;
import java.util.List;
import java.util.Locale;
import java.util.zip.ZipEntry;
import java.util.zip.ZipInputStream;
import java.util.zip.ZipOutputStream;

/**
 * Backup, Export and Import of the player's saves (gamedata + hdd0/home).
 * Supports both quick local backups under files/backups/<timestamp>/ and
 * portable ZIP export/import via Android Storage Access Framework (SAF).
 */
public final class Saves {
    private Saves() { }

    /** The dirs a backup keeps, relative to the external files dir. */
    private static final String[] KEEP = { "gamedata", "hdd0/home" };

    public static File backupsDir(File ext) { return new File(ext, "backups"); }

    /** Existing backup names, oldest first. */
    public static List<String> list(File ext) {
        List<String> out = new ArrayList<>();
        File[] dirs = backupsDir(ext).listFiles();
        if (dirs != null) {
            Arrays.sort(dirs);
            for (File d : dirs) {
                if (new File(d, "gamedata").isDirectory() || new File(d, "hdd0/home").isDirectory()
                        || new File(d, "home").isDirectory()) {
                    out.add(d.getName());
                }
            }
        }
        return out;
    }

    public static String last(File ext) {
        List<String> all = list(ext);
        return all.isEmpty() ? "" : all.get(all.size() - 1);
    }

    /** Copy one local backup and return its name, or "" when there was nothing to keep. */
    public static String backupNow(File ext) {
        String name = new SimpleDateFormat("yyyy-MM-dd_HH-mm-ss", Locale.US).format(new Date());
        File dst = new File(backupsDir(ext), name);
        boolean any = false;
        for (String src : KEEP) {
            File from = new File(ext, src);
            if (copyTree(from, new File(dst, src))) any = true;
        }
        if (!any) { dst.delete(); return ""; }
        prune(ext);
        return name;
    }

    /** Restore one local backup (game must not be running). */
    public static boolean restore(File ext, String name) {
        if (!name.matches("[0-9_-]+")) return false;
        File src = new File(backupsDir(ext), name);
        if (!src.isDirectory()) return false;
        for (String dst : KEEP) {
            File from = new File(src, dst);
            File to = new File(ext, dst);
            deleteTree(to);
            copyTree(from, to);
        }
        return true;
    }

    public static boolean deleteBackup(File ext, String name) {
        if (!name.matches("[0-9_-]+")) return false;
        return deleteTree(new File(backupsDir(ext), name));
    }

    /** Export saves (gamedata + hdd0/home) directly to a ZIP stream. Returns file count. */
    public static int exportToZip(File ext, OutputStream out) throws IOException {
        int count = 0;
        try (ZipOutputStream zos = new ZipOutputStream(out)) {
            for (String rel : KEEP) {
                File dir = new File(ext, rel);
                if (dir.isDirectory()) {
                    count += zipDir(zos, dir, rel);
                }
            }
        }
        return count;
    }

    /** Import saves from a ZIP stream. Only accepts paths under gamedata/ or hdd0/home/. Returns file count. */
    public static int importFromZip(File ext, InputStream in) throws IOException {
        File tmp = new File(ext, "saves_import_tmp");
        deleteTree(tmp);
        if (!tmp.mkdirs() && !tmp.isDirectory()) return 0;

        int count = 0;
        byte[] buf = new byte[65536];
        try (ZipInputStream zis = new ZipInputStream(in)) {
            ZipEntry e;
            while ((e = zis.getNextEntry()) != null) {
                if (e.isDirectory()) { zis.closeEntry(); continue; }
                String name = e.getName().replace('\\', '/');
                while (name.startsWith("/")) name = name.substring(1);
                if (name.contains("..")) { zis.closeEntry(); continue; }
                if (!name.startsWith("gamedata/") && !name.startsWith("hdd0/home/")) {
                    zis.closeEntry();
                    continue;
                }
                File outFile = new File(tmp, name);
                File parent = outFile.getParentFile();
                if (parent != null && !parent.isDirectory()) parent.mkdirs();
                try (FileOutputStream fos = new FileOutputStream(outFile)) {
                    for (int n; (n = zis.read(buf)) > 0; ) fos.write(buf, 0, n);
                }
                count++;
                zis.closeEntry();
            }
        }

        if (count == 0) {
            deleteTree(tmp);
            return 0;
        }

        // Save current state before replacing
        backupNow(ext);
        for (String rel : KEEP) {
            File from = new File(tmp, rel);
            if (!from.isDirectory()) continue;
            File to = new File(ext, rel);
            deleteTree(to);
            copyTree(from, to);
        }
        deleteTree(tmp);
        return count;
    }

    public static String suggestedExportName() {
        return "IceAge3-Saves-" + new SimpleDateFormat("yyyy-MM-dd", Locale.US).format(new Date()) + ".zip";
    }

    private static int zipDir(ZipOutputStream zos, File dir, String prefix) throws IOException {
        File[] entries = dir.listFiles();
        if (entries == null) return 0;
        int count = 0;
        byte[] buf = new byte[65536];
        for (File e : entries) {
            String path = prefix + "/" + e.getName();
            if (e.isDirectory()) {
                count += zipDir(zos, e, path);
            } else if (e.isFile()) {
                zos.putNextEntry(new ZipEntry(path));
                try (FileInputStream fis = new FileInputStream(e)) {
                    for (int n; (n = fis.read(buf)) > 0; ) zos.write(buf, 0, n);
                }
                zos.closeEntry();
                count++;
            }
        }
        return count;
    }

    /** Keep the ten newest backups; the player also deletes by hand. */
    private static void prune(File ext) {
        List<String> all = list(ext);
        while (all.size() > 10) {
            deleteBackup(ext, all.get(0));
            all.remove(0);
        }
    }

    private static boolean copyTree(File from, File to) {
        if (!from.exists()) return false;
        try {
            File[] entries = from.listFiles();
            if (entries == null) return false;
            if (!to.isDirectory() && !to.mkdirs()) return false;
            boolean any = false;
            for (File e : entries) {
                File t = new File(to, e.getName());
                if (e.isDirectory()) any |= copyTree(e, t);
                else { copyFile(e, t); any = true; }
            }
            return any;
        } catch (IOException | SecurityException ignored) {
            return false;
        }
    }

    private static void copyFile(File from, File to) throws IOException {
        try (FileInputStream in = new FileInputStream(from);
             FileOutputStream out = new FileOutputStream(to)) {
            byte[] buf = new byte[65536];
            for (int n; (n = in.read(buf)) > 0; ) out.write(buf, 0, n);
        }
        //noinspection ResultOfMethodCallIgnored
        to.setLastModified(from.lastModified());
    }

    private static boolean deleteTree(File dir) {
        File[] entries = dir.listFiles();
        if (entries != null) {
            for (File e : entries) {
                if (e.isDirectory()) deleteTree(e);
                //noinspection ResultOfMethodCallIgnored
                e.delete();
            }
        }
        return dir.delete();
    }
}
