"""Verified, fail-closed overlays for the pinned ps3recomp HLE runtime.

The toolkit is checked out at a fixed commit by the Recomp workflow, rather
than vendored here.  Keep each source edit content-addressed and refuse to
apply it to an unreviewed upstream revision.  The Stage 2 inventory may count
an overlay NID only after its guest-facing fixture and generated registration
have both been verified.
"""
from __future__ import annotations

import hashlib
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable


class HleOverlayError(RuntimeError):
    """An overlay did not match its pinned source or failed verification."""


@dataclass(frozen=True)
class FileOverlay:
    """One exact source transformation, guarded by pre- and post-image hashes."""

    path: str
    base_sha256: str
    patched_sha256: str
    replacements: tuple[tuple[str, str], ...]


PAMF_NID = "28B4E2C1"
PAMF_SYMBOL = "cellPamfReaderSetStreamWithTypeAndIndex"

_PAMF_ERROR_BLOCK_OLD = """#define CELL_PAMF_ERROR_INVALID_ARG          0x80610301
#define CELL_PAMF_ERROR_INVALID_HEADER       0x80610302
#define CELL_PAMF_ERROR_STREAM_NOT_FOUND     0x80610303
#define CELL_PAMF_ERROR_EP_NOT_FOUND         0x80610304
#define CELL_PAMF_ERROR_NOT_AVAILABLE        0x80610305"""
_PAMF_ERROR_BLOCK_NEW = """#define CELL_PAMF_ERROR_STREAM_NOT_FOUND     0x80610501
#define CELL_PAMF_ERROR_INVALID_PAMF         0x80610502
#define CELL_PAMF_ERROR_INVALID_HEADER       CELL_PAMF_ERROR_INVALID_PAMF /* local compatibility name */
#define CELL_PAMF_ERROR_INVALID_ARG          0x80610503
#define CELL_PAMF_ERROR_EP_NOT_FOUND         0x80610507
#define CELL_PAMF_ERROR_NOT_AVAILABLE        0x80610508"""

_PAMF_PROTOTYPE_OLD = (
    "s32 cellPamfReaderSetStreamWithTypeAndChannel(CellPamfReader* reader, "
    "u8 streamType, u32 channel);"
)
_PAMF_PROTOTYPE_NEW = _PAMF_PROTOTYPE_OLD + (
    "\ns32 cellPamfReaderSetStreamWithTypeAndIndex(CellPamfReader* reader, "
    "u8 streamType, u8 streamIndex);"
)

_PAMF_FUNCTION_ANCHOR = (
    "s32 cellPamfReaderSetStreamWithTypeAndChannel(CellPamfReader* reader, "
    "u8 streamType, u32 channel)\n{"
)
_PAMF_FUNCTION_INSERT = """/* Select the zero-based stream of the requested SDK type. The index is
 * relative to streams of that type, while currentStream remains absolute. */
s32 cellPamfReaderSetStreamWithTypeAndIndex(CellPamfReader* reader, u8 streamType, u8 streamIndex)
{
    reader = pamf_get(reader);
    if (!reader)
        return (s32)CELL_PAMF_ERROR_INVALID_ARG;

    if (streamIndex >= reader->numStreams)
        return (s32)CELL_PAMF_ERROR_INVALID_ARG;

    u32 found = 0;
    for (u32 i = 0; i < reader->numStreams; i++) {
        if (get_stream_sdk_type(reader, i) != (s32)streamType)
            continue;
        if (found++ != streamIndex)
            continue;
        reader->currentStream = (u8)i;
        return CELL_OK;
    }
    return (s32)CELL_PAMF_ERROR_STREAM_NOT_FOUND;
}

""" + _PAMF_FUNCTION_ANCHOR

HLE_FILE_OVERLAYS = (
    FileOverlay(
        path="libs/codec/cellPamf.h",
        base_sha256="afb0ef97e1af921dcd3a5e6978ef32b56f8c665bd613783c8441f4a23ae9e51c",
        patched_sha256="11c9d634b9cd989984d872448d8757a7c29d7b294cff8bb3aa908da318c20e84",
        replacements=(
            (_PAMF_ERROR_BLOCK_OLD, _PAMF_ERROR_BLOCK_NEW),
            (_PAMF_PROTOTYPE_OLD, _PAMF_PROTOTYPE_NEW),
        ),
    ),
    FileOverlay(
        path="libs/codec/cellPamf.c",
        base_sha256="f06b2b7c27324be6b8513bd90fb5cebc328079f626a58058857d106bc0c17261",
        patched_sha256="2d4f19fbc581b995fb9e0950ed3ca820de02a255d29698070672cd8952bf93f4",
        replacements=((_PAMF_FUNCTION_ANCHOR, _PAMF_FUNCTION_INSERT),),
    ),
)

HLE_OVERLAY_NIDS = frozenset({PAMF_NID})


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _apply_file_overlays(root: Path, overlays: Iterable[FileOverlay]) -> tuple[str, ...]:
    """Apply a set of guarded edits, validating all inputs before writing any."""
    overlays = tuple(overlays)
    pending: list[tuple[Path, bytes, str]] = []
    already_patched: list[str] = []

    for overlay in overlays:
        relative = Path(overlay.path)
        if relative.is_absolute() or ".." in relative.parts:
            raise HleOverlayError(f"unsafe overlay path: {overlay.path}")
        path = root / relative
        try:
            original = path.read_bytes()
        except OSError as exc:
            raise HleOverlayError(f"overlay source is unavailable ({overlay.path}): {exc}") from exc

        source_hash = _sha256(original)
        if source_hash == overlay.patched_sha256:
            already_patched.append(overlay.path)
            continue
        if source_hash != overlay.base_sha256:
            raise HleOverlayError(
                f"unrecognized ps3recomp source at {overlay.path}: sha256={source_hash}; "
                "refusing to patch an unverified revision"
            )

        try:
            text = original.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise HleOverlayError(f"overlay source is not UTF-8 ({overlay.path})") from exc
        for old, new in overlay.replacements:
            matches = text.count(old)
            if matches != 1:
                raise HleOverlayError(
                    f"expected one overlay anchor in {overlay.path}, found {matches}"
                )
            text = text.replace(old, new, 1)
        patched = text.encode("utf-8")
        patched_hash = _sha256(patched)
        if patched_hash != overlay.patched_sha256:
            raise HleOverlayError(
                f"overlay output hash mismatch for {overlay.path}: sha256={patched_hash}"
            )
        pending.append((path, patched, overlay.path))

    # Write temporary siblings and replace atomically. If a process stops
    # between files, the next invocation can safely finish the remaining exact
    # base-to-patch transition.
    for path, patched, relative_name in pending:
        temporary = path.with_name(f".{path.name}.{os.getpid()}.overlay-tmp")
        try:
            temporary.write_bytes(patched)
            os.replace(temporary, path)
        except OSError as exc:
            try:
                temporary.unlink(missing_ok=True)
            except OSError:
                pass
            raise HleOverlayError(f"could not write verified overlay {relative_name}: {exc}") from exc

    for overlay in overlays:
        path = root / overlay.path
        try:
            final_hash = _sha256(path.read_bytes())
        except OSError as exc:
            raise HleOverlayError(f"could not verify patched source {overlay.path}: {exc}") from exc
        if final_hash != overlay.patched_sha256:
            raise HleOverlayError(f"post-write overlay verification failed for {overlay.path}")

    return tuple(already_patched + [name for _path, _data, name in pending])


def apply_verified_hle_overlays(ps3recomp_root: Path) -> frozenset[str]:
    """Apply the pinned cellPamf implementation and return its audited NID set."""
    root = Path(ps3recomp_root).resolve()
    _apply_file_overlays(root, HLE_FILE_OVERLAYS)
    return HLE_OVERLAY_NIDS


def _tool_command(variable: str, candidates: tuple[str, ...], description: str) -> list[str]:
    configured = os.environ.get(variable)
    if configured:
        parts = shlex.split(configured)
        if parts and shutil.which(parts[0]):
            return parts
        raise HleOverlayError(f"{variable} is set but its {description} cannot be found")
    for candidate in candidates:
        resolved = shutil.which(candidate)
        if resolved:
            return [resolved]
    raise HleOverlayError(f"no {description} is available to test the verified HLE overlay")


def _compiler_command() -> list[str]:
    return _tool_command("CC", ("cc", "clang", "gcc"), "C compiler")


def _cxx_command() -> list[str]:
    return _tool_command("CXX", ("c++", "clang++", "g++"), "C++ compiler")


def verify_hle_overlay_runtime(ps3recomp_root: Path) -> None:
    """Test guest behavior, generated NID registration, and the runtime source path."""
    root = Path(ps3recomp_root).resolve()
    try:
        source = (root / "libs/codec/cellPamf.c").read_bytes()
        header = (root / "libs/codec/cellPamf.h").read_bytes()
    except OSError as exc:
        raise HleOverlayError(f"cellPamf overlay files are unavailable: {exc}") from exc
    if (_sha256(source) != HLE_FILE_OVERLAYS[1].patched_sha256 or
            _sha256(header) != HLE_FILE_OVERLAYS[0].patched_sha256):
        raise HleOverlayError("cellPamf overlay is not at its verified post-patch state")

    try:
        root_cmake = (root / "CMakeLists.txt").read_text(encoding="utf-8")
        project_cmake = (root / "templates/project/CMakeLists.txt").read_text(encoding="utf-8")
        project_main = (root / "templates/project/main.cpp").read_text(encoding="utf-8")
        hle_runtime = (root / "runtime/ppu/ppu_hle.cpp").read_text(encoding="utf-8")
    except OSError as exc:
        raise HleOverlayError(f"cannot audit ps3recomp runtime wiring: {exc}") from exc

    wiring_checks = (
        ('"libs/codec/*.c"' in root_cmake, "codec HLE C sources are in the runtime source glob"),
        ('${HLE_NID_TABLE}' in project_cmake, "generated HLE table is a project source"),
        ('"${PS3RECOMP_DIR}" "${CMAKE_BINARY_DIR}/ps3recomp_sdk"' in project_cmake,
         "project links the pinned ps3recomp runtime"),
        ('"${PS3RECOMP_DIR}/runtime/ppu/ppu_hle.cpp"' in project_cmake,
         "HLE dispatcher is compiled into the game project"),
        ('ppu_hle_init();' in project_main, "project initializes HLE registration during boot"),
        ('ppu_hle_register_all();' in hle_runtime,
         "HLE initialization invokes the generated registration table"),
    )
    missing = [description for passed, description in wiring_checks if not passed]
    if missing:
        raise HleOverlayError("runtime wiring audit failed: " + "; ".join(missing))

    fixture = Path(__file__).resolve().parent / "fixtures/test_cell_pamf_type_index.c"
    compiler = _compiler_command()
    cxx = _cxx_command()
    generator = root / "tools/gen_hle_nids.py"
    expected = (
        f'ps3_hle_register(0x{PAMF_NID}u, "{PAMF_SYMBOL}", '
        f'(void*){PAMF_SYMBOL});'
    )
    with tempfile.TemporaryDirectory(prefix="pamf-hle-test-") as temporary_dir:
        temporary = Path(temporary_dir)
        all_table = temporary / "ppu_hle_nids_all.cpp"
        module_table = temporary / "ppu_hle_nids_cellPamf.cpp"
        for table, modules in ((all_table, ("--all",)), (module_table, ("cellPamf",))):
            command = [sys.executable, str(generator), "--out", str(table), *modules]
            try:
                generated = subprocess.run(command, capture_output=True, text=True, check=False)
            except OSError as exc:
                raise HleOverlayError(f"could not run HLE NID generator: {exc}") from exc
            if generated.returncode or not table.is_file():
                raise HleOverlayError(
                    "HLE NID generator failed for the overlay: " +
                    (generated.stdout + generated.stderr)[-5000:]
                )
            registrations = table.read_text(encoding="utf-8").splitlines()
            if registrations.count(f"    {expected}") != 1:
                scope = "all-module" if modules == ("--all",) else "cellPamf"
                raise HleOverlayError(
                    f"{scope} HLE table does not contain exactly one 0x{PAMF_NID} "
                    f"registration for {PAMF_SYMBOL}"
                )

        # Compile the same all-module TU that the recompile inventory consumes.
        all_table_object = temporary / "ppu_hle_nids_all.o"
        compile_all_table = cxx + [
            "-std=c++20", "-c", str(all_table), "-o", str(all_table_object),
        ]
        try:
            compiled_all = subprocess.run(
                compile_all_table, capture_output=True, text=True, check=False)
        except OSError as exc:
            raise HleOverlayError(f"could not compile generated HLE table: {exc}") from exc
        if compiled_all.returncode or not all_table_object.is_file():
            raise HleOverlayError(
                "generated all-module HLE table did not compile: " +
                (compiled_all.stdout + compiled_all.stderr)[-5000:]
            )

        # Link the real generated cellPamf registration TU against the patched
        # C implementation and a tiny registration sink. The fixture then calls
        # the registered handler using ppu_hle.cpp's eight-uint64 adapter shape.
        module_table_object = temporary / "ppu_hle_nids_cellPamf.o"
        compile_module_table = cxx + [
            "-std=c++20", "-c", str(module_table), "-o", str(module_table_object),
        ]
        try:
            compiled_module = subprocess.run(
                compile_module_table, capture_output=True, text=True, check=False)
        except OSError as exc:
            raise HleOverlayError(f"could not compile cellPamf HLE registration table: {exc}") from exc
        if compiled_module.returncode or not module_table_object.is_file():
            raise HleOverlayError(
                "cellPamf HLE registration table did not compile: " +
                (compiled_module.stdout + compiled_module.stderr)[-5000:]
            )

        fixture_object = temporary / "test_cell_pamf_type_index.o"
        source_path = (root / "libs/codec/cellPamf.c").as_posix()
        compile_fixture = compiler + [
            "-std=gnu17", "-w", "-I", str(root / "include"),
            f'-DCELL_PAMF_SOURCE="{source_path}"',
            "-c", str(fixture), "-o", str(fixture_object),
        ]
        try:
            compiled_fixture = subprocess.run(
                compile_fixture, capture_output=True, text=True, check=False)
        except OSError as exc:
            raise HleOverlayError(f"could not compile cellPamf guest-ABI fixture: {exc}") from exc
        if compiled_fixture.returncode or not fixture_object.is_file():
            raise HleOverlayError(
                "cellPamf guest-ABI fixture did not compile: " +
                (compiled_fixture.stdout + compiled_fixture.stderr)[-5000:]
            )

        executable = temporary / ("test_cell_pamf_type_index.exe" if os.name == "nt"
                                  else "test_cell_pamf_type_index")
        link = cxx + [
            str(fixture_object), str(module_table_object), "-o", str(executable),
        ]
        try:
            linked = subprocess.run(link, capture_output=True, text=True, check=False)
        except OSError as exc:
            raise HleOverlayError(f"could not link cellPamf HLE fixture: {exc}") from exc
        if linked.returncode or not executable.is_file():
            raise HleOverlayError(
                "cellPamf implementation and generated HLE table did not link: " +
                (linked.stdout + linked.stderr)[-5000:]
            )
        try:
            run = subprocess.run([str(executable)], capture_output=True, text=True, check=False)
        except OSError as exc:
            raise HleOverlayError(f"could not run cellPamf HLE fixture: {exc}") from exc
        if run.returncode:
            raise HleOverlayError(
                "cellPamf guest-behavior fixture failed: " +
                (run.stdout + run.stderr)[-5000:]
            )
        if run.stdout:
            print(run.stdout.rstrip())


def main() -> int:
    import argparse

    parser = argparse.ArgumentParser(description="Apply/test the pinned verified HLE overlays")
    parser.add_argument("ps3recomp", type=Path)
    args = parser.parse_args()
    try:
        nids = apply_verified_hle_overlays(args.ps3recomp)
        verify_hle_overlay_runtime(args.ps3recomp)
    except HleOverlayError as exc:
        print(f"HLE overlay verification failed: {exc}", file=sys.stderr)
        return 2
    print("Verified runtime HLE overlays: " + ", ".join(sorted(nids)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
