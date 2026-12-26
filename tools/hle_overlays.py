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
    """One exact source transformation, guarded by pre- and post-image hashes.

    ``content`` marks a new-file overlay: the file must not exist yet (or must
    already sit at its hashed content) and is created verbatim instead of
    being patched.
    """

    path: str
    base_sha256: str = ""
    patched_sha256: str = ""
    replacements: tuple[tuple[str, str], ...] = ()
    content: str | None = None
    # False for overlays whose host build needs headers no toolchain-free
    # runner has (e.g. cellPad.c includes SDL2): the patched-sha check still
    # guards them, and the real compile gate is the Android build itself.
    compile: bool = True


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

# ---------------------------------------------------------------------------
# cellL10n verified overlay (firmware ABI; RPCS3 Modules/cellL10n @6868dfc2).
#
# The pinned ps3recomp cellL10n.c was never guest-callable: its handlers took
# host pointers, used invented L10N_* codepage numbering, wrong error codes
# (0x8061xxxx instead of the L10nResult enum), and gen_hle_nids.py's
# registration scan only matches cell/sys/sce-prefixed names, so none of the
# firmware cellL10n symbols were ever registered.  The game imports exactly
# three cellL10n symbols (all three are unresolved in Recomp runs):
#   UCS2stoUTF8s (2AD091C6), l10n_convert_str (A298CAD2),
#   l10n_get_converter (CC1633CC).
# The overlay re-implements them with the firmware contract (packed converter
# id, L10nResult codes, in/out length pointers) against guest EAs through the
# eight-GPR adapter, and widens the registration scan to exactly these three
# names - other pinned cellL10n handlers keep host-pointer ABIs and must not
# be registered until they are verified the same way.
# ---------------------------------------------------------------------------

L10N_UCS2STOUTF8S_NID = "2AD091C6"
L10N_CONVERT_STR_NID = "A298CAD2"
L10N_GET_CONVERTER_NID = "CC1633CC"
L10N_UCS2STOUTF8S = "UCS2stoUTF8s"
L10N_CONVERT_STR = "l10n_convert_str"
L10N_GET_CONVERTER = "l10n_get_converter"

_L10N_HEADER_PROTOTYPE_STR_OLD = """s32 l10n_convert_str(s32 src_code, const void* src, u32* src_len,
                     s32 dst_code, void* dst, u32* dst_len);"""
_L10N_HEADER_PROTOTYPE_STR_NEW = """s32 l10n_convert_str(s32 cd, const void* src, u32* src_len,
                     void* dst, u32* dst_len);"""
_L10N_HEADER_PROTOTYPE_UCS2_OLD = """s32 UCS2toUTF8(const u16* ucs2, u32 ucs2_len,
               u8* utf8, u32* utf8_len);"""
_L10N_HEADER_PROTOTYPE_UCS2_NEW = _L10N_HEADER_PROTOTYPE_UCS2_OLD + """
s32 UCS2stoUTF8s(const u16* src, u32* src_len,
                 u8* dst, u32* dst_len);"""

_L10N_GET_CONVERTER_OLD = """s32 l10n_get_converter(u32 src_encoding, u32 dst_encoding)
{
    /* We support UTF-family conversions natively */
    if (src_encoding <= L10N_UCS2 && dst_encoding <= L10N_UCS2)
        return CELL_OK;

    /* ASCII <-> UTF-8 is trivial */
    if ((src_encoding == L10N_ASCII && dst_encoding == L10N_UTF8) ||
        (src_encoding == L10N_UTF8 && dst_encoding == L10N_ASCII))
        return CELL_OK;

    /* ISO-8859-1 <-> UTF conversions */
    if (src_encoding == L10N_ISO_8859_1 && dst_encoding <= L10N_UCS2)
        return CELL_OK;
    if (src_encoding <= L10N_UCS2 && dst_encoding == L10N_ISO_8859_1)
        return CELL_OK;

    printf("[cellL10n] get_converter: unsupported %u -> %u\\n",
           src_encoding, dst_encoding);
    return (s32)CELL_L10N_ERROR_NOT_SUPPORTED;
}"""

_L10N_FW_BLOCK_NEW = """/* ---------------------------------------------------------------------------
 * Firmware-ABI converter interface (verified overlay; DECISIONS.md D9).
 *
 * Firmware cellL10n (RPCS3 Modules/cellL10n @6868dfc2):
 *  - l10n_get_converter(src, dst) returns the packed converter id
 *    (src << 16) | dst with no validation;
 *  - l10n_convert_str(cd, src, src_len, dst, dst_len) unpacks cd the same
 *    way, converts between firmware CodePages, reports bytes written (or
 *    required when dst is NULL) through *dst_len, leaves *src_len untouched,
 *    and returns the L10nResult enum (ConversionOK=0, SRCIllegal=1,
 *    DSTExhausted=2, ConverterUnknown=3);
 *  - UCS2stoUTF8s(src, src_len, dst, dst_len) converts *src_len UCS-2 units
 *    into UTF-8; on success *dst_len = bytes written, on SRCIllegal or
 *    DSTExhausted *src_len holds the remaining unit count.
 *
 * Handlers receive guest EAs through the generic eight-GPR adapter and the
 * guest is big-endian, so every multi-byte access goes through the byte
 * helpers below instead of host pointer casts.
 */
#define L10N_RESULT_CONVERSION_OK     0
#define L10N_RESULT_SRC_ILLEGAL       1
#define L10N_RESULT_DST_EXHAUSTED     2
#define L10N_RESULT_CONVERTER_UNKNOWN 3

#define L10N_FW_UTF8            0u
#define L10N_FW_UTF16           1u
#define L10N_FW_UTF32           2u
#define L10N_FW_UCS2            3u
#define L10N_FW_UCS4            4u
#define L10N_FW_ISO_8859_1      5u

extern uint8_t* vm_base;

static u16 l10n_rd16(const u8* p) { return (u16)((p[0] << 8) | p[1]); }
static void l10n_wr16(u8* p, u16 v) { p[0] = (u8)(v >> 8); p[1] = (u8)v; }
static u32 l10n_rd32(const u8* p)
{
    return ((u32)p[0] << 24) | ((u32)p[1] << 16) | ((u32)p[2] << 8) | (u32)p[3];
}
static void l10n_wr32(u8* p, u32 v)
{
    p[0] = (u8)(v >> 24); p[1] = (u8)(v >> 16); p[2] = (u8)(v >> 8); p[3] = (u8)v;
}

/* One UCS-2 unit to UTF-8, faithful to firmware UCS2toUTF8: surrogate halves
 * are illegal in UCS-2 and produce zero. */
static s32 l10n_ucs2_to_utf8(u16 ucs2, u8* out)
{
    if ((ucs2 & 0xF800u) == 0xD800u) return 0;
    if (ucs2 < 0x80u) { out[0] = (u8)ucs2; return 1; }
    if (ucs2 < 0x800u) {
        out[0] = (u8)(0xC0u | (ucs2 >> 6));
        out[1] = (u8)(0x80u | (ucs2 & 0x3Fu));
        return 2;
    }
    out[0] = (u8)(0xE0u | (ucs2 >> 12));
    out[1] = (u8)(0x80u | ((ucs2 >> 6) & 0x3Fu));
    out[2] = (u8)(0x80u | (ucs2 & 0x3Fu));
    return 3;
}

/* Decode one codepoint of a firmware codepage from a big-endian guest buffer.
 * Returns bytes consumed (0 = illegal sequence). */
static u32 l10n_fw_decode(u32 code, const u8* p, u32 avail, u32* cp)
{
    switch (code) {
    case L10N_FW_UTF8: {
        u8 b;
        if (avail == 0) return 0;
        b = p[0];
        if (b < 0x80u) { *cp = b; return 1; }
        if ((b & 0xE0u) == 0xC0u) {
            if (avail < 2 || (p[1] & 0xC0u) != 0x80u) return 0;
            *cp = ((u32)(b & 0x1Fu) << 6) | (p[1] & 0x3Fu);
            return 2;
        }
        if ((b & 0xF0u) == 0xE0u) {
            if (avail < 3 || (p[1] & 0xC0u) != 0x80u ||
                (p[2] & 0xC0u) != 0x80u) return 0;
            *cp = ((u32)(b & 0x0Fu) << 12) | ((u32)(p[1] & 0x3Fu) << 6) |
                  (p[2] & 0x3Fu);
            return 3;
        }
        if ((b & 0xF8u) == 0xF0u) {
            if (avail < 4 || (p[1] & 0xC0u) != 0x80u ||
                (p[2] & 0xC0u) != 0x80u || (p[3] & 0xC0u) != 0x80u) return 0;
            *cp = ((u32)(b & 0x07u) << 18) | ((u32)(p[1] & 0x3Fu) << 12) |
                  ((u32)(p[2] & 0x3Fu) << 6) | (p[3] & 0x3Fu);
            return 4;
        }
        return 0;
    }
    case L10N_FW_UTF16: {
        u16 w;
        if (avail < 2) return 0;
        w = l10n_rd16(p);
        if ((w & 0xFC00u) == 0xDC00u) return 0;             /* lone low surrogate */
        if ((w & 0xFC00u) != 0xD800u) { *cp = w; return 2; }
        if (avail < 4) return 0;
        {
            u16 lo = l10n_rd16(p + 2);
            if ((lo & 0xFC00u) != 0xDC00u) return 0;
            *cp = 0x10000u + (((u32)(w - 0xD800u) << 10) | (u32)(lo - 0xDC00u));
            return 4;
        }
    }
    case L10N_FW_UCS2: {
        u16 w;
        if (avail < 2) return 0;
        w = l10n_rd16(p);
        if ((w & 0xF800u) == 0xD800u) return 0;             /* UCS-2 has no surrogates */
        *cp = w;
        return 2;
    }
    case L10N_FW_UTF32:
    case L10N_FW_UCS4: {
        u32 v;
        if (avail < 4) return 0;
        v = l10n_rd32(p);
        if (v > 0x10FFFFu || (v >= 0xD800u && v <= 0xDFFFu)) return 0;
        *cp = v;
        return 4;
    }
    case L10N_FW_ISO_8859_1:
        if (avail < 1) return 0;
        *cp = p[0];
        return 1;
    default:
        return 0;
    }
}

/* Encode one codepoint into a firmware codepage (big-endian units).
 * Returns bytes produced (0 = codepoint not representable). */
static u32 l10n_fw_encode(u32 code, u32 cp, u8* out)
{
    switch (code) {
    case L10N_FW_UTF8:
        if (cp < 0x80u) { out[0] = (u8)cp; return 1; }
        if (cp < 0x800u) {
            out[0] = (u8)(0xC0u | (cp >> 6));
            out[1] = (u8)(0x80u | (cp & 0x3Fu));
            return 2;
        }
        if (cp < 0x10000u) {
            if ((cp & 0xF800u) == 0xD800u) return 0;
            out[0] = (u8)(0xE0u | (cp >> 12));
            out[1] = (u8)(0x80u | ((cp >> 6) & 0x3Fu));
            out[2] = (u8)(0x80u | (cp & 0x3Fu));
            return 3;
        }
        if (cp <= 0x10FFFFu) {
            out[0] = (u8)(0xF0u | (cp >> 18));
            out[1] = (u8)(0x80u | ((cp >> 12) & 0x3Fu));
            out[2] = (u8)(0x80u | ((cp >> 6) & 0x3Fu));
            out[3] = (u8)(0x80u | (cp & 0x3Fu));
            return 4;
        }
        return 0;
    case L10N_FW_UTF16:
        if (cp < 0x10000u) {
            if ((cp & 0xF800u) == 0xD800u) return 0;
            l10n_wr16(out, (u16)cp);
            return 2;
        }
        if (cp <= 0x10FFFFu) {
            u32 v = cp - 0x10000u;
            l10n_wr16(out, (u16)(0xD800u | (v >> 10)));
            l10n_wr16(out + 2, (u16)(0xDC00u | (v & 0x3FFu)));
            return 4;
        }
        return 0;
    case L10N_FW_UCS2:
        if (cp < 0x10000u && (cp & 0xF800u) != 0xD800u) {
            l10n_wr16(out, (u16)cp);
            return 2;
        }
        return 0;
    case L10N_FW_UTF32:
    case L10N_FW_UCS4:
        if (cp <= 0x10FFFFu) { l10n_wr32(out, cp); return 4; }
        return 0;
    case L10N_FW_ISO_8859_1:
        if (cp <= 0xFFu) { out[0] = (u8)cp; return 1; }
        return 0;
    default:
        return 0;
    }
}

/* iconv-style conversion between firmware codepages: converts the whole
 * source, reports bytes written (or required when dst is NULL), never
 * advances the source, and is unit-atomic on the destination. */
static s32 l10n_fw_convert(u32 src_code, const u8* src, u32 src_bytes,
                           u32 dst_code, u8* dst, u32 dst_cap, u32* out_written)
{
    u32 written = 0;
    u32 pos = 0;

    switch (src_code) {
    case L10N_FW_UTF8:
    case L10N_FW_UTF16:
    case L10N_FW_UTF32:
    case L10N_FW_UCS2:
    case L10N_FW_UCS4:
    case L10N_FW_ISO_8859_1:
        break;
    default:
        return L10N_RESULT_CONVERTER_UNKNOWN;
    }
    switch (dst_code) {
    case L10N_FW_UTF8:
    case L10N_FW_UTF16:
    case L10N_FW_UTF32:
    case L10N_FW_UCS2:
    case L10N_FW_UCS4:
    case L10N_FW_ISO_8859_1:
        break;
    default:
        return L10N_RESULT_CONVERTER_UNKNOWN;
    }
    if (!src && src_bytes)
        return L10N_RESULT_SRC_ILLEGAL;

    while (pos < src_bytes) {
        u32 cp = 0;
        u32 consumed = l10n_fw_decode(src_code, src + pos, src_bytes - pos, &cp);
        u8 enc[8];
        u32 produced;
        if (consumed == 0) {
            *out_written = written;
            return L10N_RESULT_SRC_ILLEGAL;
        }
        produced = l10n_fw_encode(dst_code, cp, enc);
        if (produced == 0) {
            *out_written = written;
            return L10N_RESULT_SRC_ILLEGAL;
        }
        if (dst) {
            if (dst_cap - written < produced) {
                *out_written = written;
                return L10N_RESULT_DST_EXHAUSTED;
            }
            memcpy(dst + written, enc, produced);
        }
        written += produced;
        pos += consumed;
    }
    *out_written = written;
    return L10N_RESULT_CONVERSION_OK;
}

s32 l10n_get_converter(u32 src_encoding, u32 dst_encoding)
{
    /* Firmware packs the two codepages into the converter id with no
     * validation (RPCS3 Modules/cellL10n @6868dfc2). */
    return (s32)((src_encoding << 16) | dst_encoding);
}

s32 UCS2stoUTF8s(const u16* src, u32* src_len, u8* dst, u32* dst_len)
{
    u32 src_len_ea = (u32)(uintptr_t)src_len;
    u32 dst_len_ea = (u32)(uintptr_t)dst_len;
    u32 src_ea = (u32)(uintptr_t)src;
    u32 dst_ea = (u32)(uintptr_t)dst;
    const u8* sb;
    u8* db;
    u32 len = 0, dst_pos = 0, src_pos;
    u32 src_units, dst_cap;
    u8 tmp[4];

    if (!vm_base || !src_len_ea || !dst_len_ea)
        return L10N_RESULT_CONVERTER_UNKNOWN;
    src_units = l10n_rd32(vm_base + src_len_ea);
    dst_cap = l10n_rd32(vm_base + dst_len_ea);
    if (src_units == 0u) {
        l10n_wr32(vm_base + dst_len_ea, 0);
        return L10N_RESULT_CONVERSION_OK;
    }
    if (!src_ea)
        return L10N_RESULT_SRC_ILLEGAL;
    sb = vm_base + src_ea;
    db = dst_ea ? vm_base + dst_ea : NULL;
    for (src_pos = 0; src_pos < src_units; src_pos++) {
        s32 utf8_size = l10n_ucs2_to_utf8(l10n_rd16(sb + 2u * src_pos), tmp);
        if (utf8_size == 0) {
            l10n_wr32(vm_base + src_len_ea, src_units - src_pos);
            l10n_wr32(vm_base + dst_len_ea, len);
            return L10N_RESULT_SRC_ILLEGAL;
        }
        len += (u32)utf8_size;
        if (db) {
            if (dst_cap < len) {
                l10n_wr32(vm_base + src_len_ea, src_units - src_pos);
                l10n_wr32(vm_base + dst_len_ea, len - (u32)utf8_size);
                return L10N_RESULT_DST_EXHAUSTED;
            }
            for (s32 i = 0; i < utf8_size; i++)
                db[dst_pos++] = tmp[i];
        }
    }
    l10n_wr32(vm_base + dst_len_ea, len);
    return L10N_RESULT_CONVERSION_OK;
}"""

_L10N_CONVERT_STR_OLD = """s32 l10n_convert_str(s32 src_code, const void* src, u32* src_len,
                     s32 dst_code, void* dst, u32* dst_len)
{
    if (!src || !src_len || !dst || !dst_len)
        return (s32)CELL_L10N_ERROR_INVALID_PARAM;

    u32 out_len = *dst_len;
    s32 rc = l10n_convert((u32)src_code, src, *src_len,
                          (u32)dst_code, dst, out_len, dst_len);
    return rc;
}"""

_L10N_CONVERT_STR_NEW = """s32 l10n_convert_str(s32 cd, const void* src, u32* src_len,
                     void* dst, u32* dst_len)
{
    u32 src_len_ea = (u32)(uintptr_t)src_len;
    u32 dst_len_ea = (u32)(uintptr_t)dst_len;
    u32 src_ea = (u32)(uintptr_t)src;
    u32 dst_ea = (u32)(uintptr_t)dst;
    u32 src_bytes, dst_cap, written = 0;
    s32 result;

    if (!vm_base || !src_len_ea || !dst_len_ea)
        return L10N_RESULT_CONVERTER_UNKNOWN;
    src_bytes = l10n_rd32(vm_base + src_len_ea);
    dst_cap = l10n_rd32(vm_base + dst_len_ea);
    if (!src_ea && src_bytes) {
        l10n_wr32(vm_base + dst_len_ea, 0);
        return L10N_RESULT_SRC_ILLEGAL;
    }
    result = l10n_fw_convert((u32)(cd >> 16), src_ea ? vm_base + src_ea : NULL,
                             src_bytes, cd & 0xFFFFu,
                             dst_ea ? vm_base + dst_ea : NULL,
                             dst_ea ? dst_cap : 0, &written);
    /* ConverterUnknown leaves *dst_len untouched, exactly like RPCS3's
     * _ConvertStr early return; the other results report bytes written. */
    if (result != L10N_RESULT_CONVERTER_UNKNOWN)
        l10n_wr32(vm_base + dst_len_ea, written);
    return result;
}"""

_L10N_NIDS_REGEXP_OLD = """    r"^(?!static)[A-Za-z_][\\w \\t\\*]*?\\b(_?(?:cell|sys|sce|_sys)\\w+)\\s*\\([^;]*?\\)\\s*\\{","""
_L10N_NIDS_REGEXP_NEW = """    r"^(?!static)[A-Za-z_][\\w \\t\\*]*?\\b(_?(?:cell|sys|sce|_sys)\\w+|l10n_convert_str|l10n_get_converter|UCS2stoUTF8s)\\s*\\([^;]*?\\)\\s*\\{","""

L10N_FILE_OVERLAYS = (
    FileOverlay(
        path="libs/font/cellL10n.h",
        base_sha256="cb1c0a26c10f4cdb1375ea467d22023716760b0f2a4926332923fa07b40be65e",
        patched_sha256="e18145b4b97a8771d7eab1c22ebc8ceaaa87ac87097ede60fd5aaca8149b06f3",
        replacements=(
            (_L10N_HEADER_PROTOTYPE_STR_OLD, _L10N_HEADER_PROTOTYPE_STR_NEW),
            (_L10N_HEADER_PROTOTYPE_UCS2_OLD, _L10N_HEADER_PROTOTYPE_UCS2_NEW),
        ),
    ),
    FileOverlay(
        path="libs/font/cellL10n.c",
        base_sha256="d24948d079a7bef73acd467ec28f285a639588da9c755219e7d728bd6fb11edc",
        patched_sha256="686266223a09c9d78ee2dd5ce51ae6b402dec5f755f38581eea697417f5d11e6",
        replacements=(
            (_L10N_GET_CONVERTER_OLD, _L10N_FW_BLOCK_NEW),
            (_L10N_CONVERT_STR_OLD, _L10N_CONVERT_STR_NEW),
        ),
    ),
    FileOverlay(
        path="tools/gen_hle_nids.py",
        base_sha256="13bd9d45bc43de32205da72f87ae25748705983a6b5c89e2a0cd94414ddfa76a",
        patched_sha256="fdbfe541a58047830f6cc501cd815c4aff47df4df9b567ea14860af002cc6a36",
        replacements=((_L10N_NIDS_REGEXP_OLD, _L10N_NIDS_REGEXP_NEW),),
    ),
)


@dataclass(frozen=True)
class OverlaySpec:
    """One audited overlay: its guarded edits plus everything the runtime
    verifier needs to prove guest behavior and generated registration."""

    name: str
    overlays: tuple[FileOverlay, ...]
    fixture: str                    # workspace-relative guest-behavior fixture
    source_define: str              # -D name that hands the fixture its source
    source_path: str                # patched source the fixture #includes
    module: str                     # gen_hle_nids.py module (PRX library name)
    registrations: tuple[tuple[str, str], ...]  # audited (NID, symbol) pairs


# ---------------------------------------------------------------------------
# Pinned-lifter overlay: mcrfs record form.
#
# The pinned ppu_lifter.py matched the mcrfs mnemonic with an exact string
# comparison, so the record form "mcrfs." (rc=1) fell through to the TODO
# path -- the EBOOT contains two such words and the strict gate failed with
# TODO=2.  Matching on mn.rstrip(".") lifts both forms; the generic record
# append in _translate already copies FPSCR[FX FEX VX OX] into CR1 for
# op63/rc words, which is exactly the Book I mcrfs. semantics.
# ---------------------------------------------------------------------------

LIFTER_MCRFS_EMIT_OLD = """        if mn == "mcrfs" and raw is not None:"""
LIFTER_MCRFS_EMIT_NEW = """        if mn.rstrip(".") == "mcrfs" and raw is not None:"""

LIFTER_MCRFS_RAW = 0xFC000080          # canonical mcrfs bf=0, bfa=0
LIFTER_MCRFS_RECORD_RAW = 0xFC000081   # its rc=1 record form

LIFTER_MCRFS_RAW = 0xFC000080          # canonical mcrfs bf=0, bfa=0
LIFTER_MCRFS_RECORD_RAW = 0xFC000081   # its rc=1 record form

LIFTER_FALLTHROUGH_REGISTER_OLD = (
    "        if not _last_line_is_terminator(func.body_lines):\n"
    "            func.fallthrough_to = end\n"
)
LIFTER_FALLTHROUGH_REGISTER_NEW = (
    "        if not _last_line_is_terminator(func.body_lines):\n"
    "            func.fallthrough_to = end\n"
    "            # A main-function fallthrough whose continuation is not an emitted\n"
    "            # function start (an alignment/data gap after this function) used\n"
    "            # to reach emit time unresolved and halt the thread with a\n"
    '            # "missing continuation" marker.  Register it exactly like the\n'
    "            # capped-tail continuations do: generate_mid_function_entries then\n"
    "            # lifts a window-guarded, span-capped gap-resident func_<cont> for\n"
    "            # the fallthrough trampoline to land on.  Defined continuations are\n"
    "            # filtered from the pass (all_refs subtracts `defined`), so this\n"
    "            # only ever lifts a genuinely uncovered address.\n"
    "            self._register_continuation(func)\n"
)

LIFTER_FALLTHROUGH_REPAIR_OLD = (
    "        if _by_addr.get(_e) is None:\n"
    "            continue                      # gap holds no decodable code\n"
    "        _k = _bis.bisect_right(_starts, _e)\n"
    "        _nxt = _starts[_k] if _k < len(_starts) else None\n"
    "        if _nxt is None or _nxt <= _e:\n"
    "            continue\n"
    "        _fbmap[_e] = _nxt\n"
)
LIFTER_FALLTHROUGH_REPAIR_NEW = (
    "        _k = _bis.bisect_right(_starts, _e)\n"
    "        _nxt = _starts[_k] if _k < len(_starts) else None\n"
    "        if _nxt is not None and _nxt <= _e:\n"
    "            continue\n"
    "        if _nxt is None:\n"
    "            # Trailing bound: no function starts after the continuation. Cap\n"
    "            # the synthesized tail at the code window instead of skipping it:\n"
    "            # the emit fallback would otherwise halt the thread with a\n"
    '            # "missing continuation" marker on a function that really does\n'
    "            # fall off its bound (this title's mcrfs-pair helper). Guarded and\n"
    "            # span-capped like every other repair; a tail past the last\n"
    "            # function start runs to the code window edge, where the data-word\n"
    "            # classifier keeps rodata from becoming bogus instructions.\n"
    "            if args.code_end is None or _e >= args.code_end:\n"
    "                continue\n"
    "            _nxt = min(_e + _MAX_MID_TAIL, args.code_end)\n"
    "        _fbmap[_e] = _nxt\n"
)

LIFTER_FALLTHROUGH_EMIT_OLD = (
    '            if target:\n'
    '                lines.append(f"        {{ g_trampoline_fn = (void(*)(void*)){target}; return; }}")\n'
    "            else:\n"
    '                print(f"  WARNING: {func.name} has no continuation at "\n'
    '                      f"0x{func.fallthrough_to:08X}; emitting halt", flush=True)\n'
    '                lines.append(f"        /* missing continuation 0x{func.fallthrough_to:08X}: halt */ return;")\n'
)
LIFTER_FALLTHROUGH_EMIT_NEW = (
    '            if target:\n'
    '                lines.append(f"        {{ g_trampoline_fn = (void(*)(void*)){target}; return; }}")\n'
    "            elif getattr(self, \"code_hi\", None) is not None \\\n"
    "                    and func.fallthrough_to >= self.code_hi:\n"
    "                # Continuation at/after the code-window edge: nothing valid\n"
    "                # executes there, so halting is correct behavior -- not a\n"
    '                # "missing continuation" (reserved for an in-window address no\n'
    "                # function covers). Keeps repair-synthesized tails that run to\n"
    "                # the window edge from tripping the strict emit-time gate.\n"
    "                lines.append(\n"
    '                    f"        /* fallthrough past code window "\n'
    '                    f"0x{func.fallthrough_to:08X}: halt */ return;")\n'
    "            else:\n"
    '                print(f"  WARNING: {func.name} has no continuation at "\n'
    '                      f"0x{func.fallthrough_to:08X}; emitting halt", flush=True)\n'
    '                lines.append(f"        /* missing continuation 0x{func.fallthrough_to:08X}: halt */ return;")\n'
)

LIFTER_FILE_OVERLAYS = (
    FileOverlay(
        path="tools/ppu_lifter.py",
        base_sha256="471c73de98e35df4255cdab7bd6a4bb7cab59c70164565d0453a6281f384947d",
        patched_sha256="4b3847580572a4a8b575249fd56e2876de0144c2566000784541e69d0a4efc79",
        replacements=(
            (LIFTER_MCRFS_EMIT_OLD, LIFTER_MCRFS_EMIT_NEW),
            (LIFTER_FALLTHROUGH_REGISTER_OLD, LIFTER_FALLTHROUGH_REGISTER_NEW),
            (LIFTER_FALLTHROUGH_REPAIR_OLD, LIFTER_FALLTHROUGH_REPAIR_NEW),
            (LIFTER_FALLTHROUGH_EMIT_OLD, LIFTER_FALLTHROUGH_EMIT_NEW),
        ),
    ),
)


# ---------------------------------------------------------------------------
# Android SDK overlays (Stage 3): none for the current toolkit pin.  The
# pinned toolkit is now the soyjxck fork of sp00nznet/ps3recomp
# (7c346c0a92ba33eaed138d50af35bc02c787aa61, 438 commits past e85647a3), which
# absorbed every fix these overlays carried: cellFiber builds for Android on
# the aarch64 fiber backend by default (no bionic ucontext), win32_compat
# applies affinity through the thread's kernel tid, cellAudio's stream model
# keeps the queue capped (audio_backend_room), and pad input crosses through
# the public cellPad_set_host_input hook (android_main.cpp registers the
# TouchControls state there -- no cellPad patch needed).  The overlay
# mechanism stays: a future bionic/toolkit gap re-introduces an entry here
# with its verified base->patched sha pair.
# ---------------------------------------------------------------------------

SDK_ANDROID_FILE_OVERLAYS = ()   # upstream (soyjxck fork) absorbed the fiber/affinity/pad-touch/audio fixes



# ---------------------------------------------------------------------------
# cellSail verified overlay (RPCS3 Modules/cellSail.cpp @6868dfc2).
#
# The pinned cellSail.c implements a different 32-symbol subset (player
# lifecycle keyed by the pinned handle table) and leaves the 24 symbols this
# title imports unimplemented, so the generated table never registers them.
# The overlay ports RPCS3's exact guest semantics for those 24 symbols and
# aligns the six existing handlers whose guest-visible state the new handlers
# share: both AdapterInitialize bodies now perform RPCS3's state checks,
# callback copies and initialized/registered flag writes instead of zeroing;
# both PlayerSet*Adapter handlers record the adapter RPCS3-style; Add/Remove
# Descriptor maintain pSelf->descriptors so GetDescriptorCount observes them;
# RemoveDescriptor returns the new count, as RPCS3 does.  The replacements
# below were derived mechanically from the verified base->patched diff and are
# applied in order; their sequence reproduces the patched sha256 exactly.
# ---------------------------------------------------------------------------

CELLSAIL_FILE_OVERLAYS = (
    FileOverlay(
        path="libs/codec/cellSail.c",
        base_sha256="d2c091d2169895defcfe92e087ac0c3c4cb4ec8bde8d1aea26d5199edff870b1",
        patched_sha256="b471a1b0ed15019f0d32a1a261b4c8b92767d41fc6f93de43d483d451b85e853",
        replacements=(
            (
            r"""#include <stdlib.h>   /* getenv -- Clang errors on the implicit declaration MSVC allows */
#include "../guest_struct.h"   /* GUEST_EA, guest_struct_load/store */

/* Internal state */
""",
            r"""#include <stdlib.h>   /* getenv -- Clang errors on the implicit declaration MSVC allows */
#include "../guest_struct.h"   /* GUEST_EA, guest_struct_load/store */
/* Verified overlay (DECISIONS.md D9): firmware SDK guest-field offsets and
 * error codes for the RPCS3-verified cellSail handlers in this file.  The
 * firmware error numbering differs from the local cellSail.h defines:
 * CELL_SAIL_ERROR_INVALID_ARG = 0x80610701, CELL_SAIL_ERROR_INVALID_STATE =
 * 0x80610702.
 *
 * CellSailSoundAdapter    { b8 initialized@0; b8 registered@1;
 *                           ptr pMakeup@4; ptr pCleanup@8;
 *                           ptr pFormatChanged@12; ptr arg@16; u32 index@20;
 *                           CellSailAudioFormat format@24 (24 bytes) }
 * CellSailGraphicsAdapter { b8 initialized@0; b8 registered@1;
 *                           ptr pMakeup@4; ptr pCleanup@8;
 *                           ptr pFormatChanged@12; ptr pAlloc@16; ptr pFree@20;
 *                           ptr arg@24; CellSailVideoFormat format@28
 *                           (32 bytes); s32 index@60 }
 * CellSailPlayer          { ...; s32 descriptors@72;
 *                           ptr registeredDescriptors[2]@76; b8 paused@84;
 *                           b8 booted@85; ptr sAdapter@88; ptr gAdapter@92 } */
#define SAIL_FW_INVALID_ARG       0x80610701u
#define SAIL_FW_INVALID_STATE     0x80610702u
#define SAIL_SOUND_FORMAT_OFF     24u
#define SAIL_SOUND_FORMAT_WORDS   6u
#define SAIL_SOUND_INDEX_OFF      20u
#define SAIL_GRAPHICS_FORMAT_OFF  28u
#define SAIL_GRAPHICS_FORMAT_WORDS 8u
#define SAIL_GRAPHICS_INDEX_OFF   60u
#define SAIL_PLAYER_DESCRIPTORS_OFF 72u
#define SAIL_PLAYER_SADAPTER_OFF  88u
#define SAIL_PLAYER_GADAPTER_OFF  92u
/* Adapter state flags are single bytes (RPCS3 bool fields): initialized at
 * offset 0, registered at offset 1, accessed with vm_read8/vm_write8. */


/* Internal state */
""",
            ),
            (
            r"""s32 cellSailPlayerSetSoundAdapter(CellSailPlayerHandle handle, u32 index, void* adapter)
{
    (void)index; (void)adapter;
    u32 self_ea = (u32)handle;
    for (int i = 0; i < CELL_SAIL_PLAYER_MAX; i++)
        if (s_sail_players[i].in_use && s_sail_players[i].self_ea == self_ea)
            return CELL_OK;
    return (s32)CELL_SAIL_ERROR_INVALID_ARGUMENT;
}
""",
            r"""s32 cellSailPlayerSetSoundAdapter(CellSailPlayerHandle handle, u32 index, void* adapter)
{
    u32 self_ea = (u32)handle;
    u32 adapter_ea = (u32)(uintptr_t)adapter;
    printf("[cellSail] SetSoundAdapter(player=0x%08X, idx=%u, adapter=0x%08X)\n",
           self_ea, (unsigned)index, adapter_ea);
    for (int i = 0; i < CELL_SAIL_PLAYER_MAX; i++)
        if (s_sail_players[i].in_use && s_sail_players[i].self_ea == self_ea) {
            /* RPCS3 Modules/cellSail.cpp @6868dfc2: pSelf->sAdapter = pAdapter,
             * pAdapter->index = index, pAdapter->registered = true.  The index
             * range check against pSelf->attribute is not reproduced: the
             * pinned cellSailPlayerInitialize2 zeroes the attribute block, so
             * it would reject every non-zero index. */
            if (adapter_ea && vm_base) {
                vm_write32(adapter_ea + SAIL_SOUND_INDEX_OFF, index);
                vm_write8(adapter_ea + 1, 1);   /* pAdapter->registered = true */
                vm_write32(self_ea + SAIL_PLAYER_SADAPTER_OFF, adapter_ea);
            }
            return CELL_OK;
        }
    return (s32)CELL_SAIL_ERROR_INVALID_ARGUMENT;
}
""",
            ),
            (
            r"""s32 cellSailPlayerSetGraphicsAdapter(CellSailPlayerHandle handle, u32 index, void* adapter)
{
    (void)index; (void)adapter;
    u32 self_ea = (u32)handle;
    for (int i = 0; i < CELL_SAIL_PLAYER_MAX; i++)
        if (s_sail_players[i].in_use && s_sail_players[i].self_ea == self_ea)
            return CELL_OK;
    return (s32)CELL_SAIL_ERROR_INVALID_ARGUMENT;
}
""",
            r"""s32 cellSailPlayerSetGraphicsAdapter(CellSailPlayerHandle handle, u32 index, void* adapter)
{
    u32 self_ea = (u32)handle;
    u32 adapter_ea = (u32)(uintptr_t)adapter;
    printf("[cellSail] SetGraphicsAdapter(player=0x%08X, idx=%u, adapter=0x%08X)\n",
           self_ea, (unsigned)index, adapter_ea);
    for (int i = 0; i < CELL_SAIL_PLAYER_MAX; i++)
        if (s_sail_players[i].in_use && s_sail_players[i].self_ea == self_ea) {
            /* RPCS3 Modules/cellSail.cpp @6868dfc2: pSelf->gAdapter = pAdapter,
             * pAdapter->index = index, pAdapter->registered = true.  The index
             * range check against pSelf->attribute is not reproduced: the
             * pinned cellSailPlayerInitialize2 zeroes the attribute block, so
             * it would reject every non-zero index. */
            if (adapter_ea && vm_base) {
                vm_write32(adapter_ea + SAIL_GRAPHICS_INDEX_OFF, index);
                vm_write8(adapter_ea + 1, 1);   /* pAdapter->registered = true */
                vm_write32(self_ea + SAIL_PLAYER_GADAPTER_OFF, adapter_ea);
            }
            return CELL_OK;
        }
    return (s32)CELL_SAIL_ERROR_INVALID_ARGUMENT;
}
""",
            ),
            (
            r"""                                  CellSailDescriptorHandle desc)
{
    (void)handle;
    printf("[cellSail] AddDescriptor(player=%u, desc=%u)\n", handle, desc);
    if (desc >= MAX_DESCRIPTORS || !s_descs[desc].in_use)
        return (s32)CELL_SAIL_ERROR_INVALID_ARGUMENT;
    return CELL_OK;
}
""",
            r"""                                  CellSailDescriptorHandle desc)
{
    printf("[cellSail] AddDescriptor(player=%u, desc=%u)\n", handle, desc);
    if (desc >= MAX_DESCRIPTORS || !s_descs[desc].in_use)
        return (s32)CELL_SAIL_ERROR_INVALID_ARGUMENT;
    /* RPCS3 Modules/cellSail.cpp @6868dfc2 bumps pSelf->descriptors (max 3)
     * so cellSailPlayerGetDescriptorCount observes the registration. */
    if (vm_base && handle) {
        u32 count = vm_read32((u32)handle + SAIL_PLAYER_DESCRIPTORS_OFF);
        if (count < 3)
            vm_write32((u32)handle + SAIL_PLAYER_DESCRIPTORS_OFF, count + 1);
    }
    return CELL_OK;
}
""",
            ),
            (
            r"""                                     CellSailDescriptorHandle desc)
{
    (void)handle;
    if (desc >= MAX_DESCRIPTORS || !s_descs[desc].in_use)
        return (s32)CELL_SAIL_ERROR_INVALID_ARGUMENT;
    return CELL_OK;
}
""",
            r"""                                     CellSailDescriptorHandle desc)
{
    printf("[cellSail] RemoveDescriptor(player=%u, desc=%u)\n", handle, desc);
    if (desc >= MAX_DESCRIPTORS || !s_descs[desc].in_use)
        return (s32)CELL_SAIL_ERROR_INVALID_ARGUMENT;
    /* RPCS3 Modules/cellSail.cpp @6868dfc2 decrements pSelf->descriptors and
     * RETURNS the new count in the error_code slot. */
    if (vm_base && handle) {
        u32 count = vm_read32((u32)handle + SAIL_PLAYER_DESCRIPTORS_OFF);
        if (count > 0) {
            count--;
            vm_write32((u32)handle + SAIL_PLAYER_DESCRIPTORS_OFF, count);
        }
        return (s32)count;
    }
    return CELL_OK;
}
""",
            ),
            (
            r"""
/* cellSailSoundAdapterInitialize(pSelf, pCallbacks, pArg) -- NID 0x3D0D3B72.
 * Same reasoning: zero it rather than leave the guest reading stale memory. */
s32 cellSailSoundAdapterInitialize(u32 pSelf, u32 pCallbacks, u32 pArg)
{
    printf("[cellSail] SoundAdapterInitialize(self=0x%08X funcs=0x%08X)\n",
           pSelf, pCallbacks);
    if (!pSelf) return (s32)CELL_SAIL_ERROR_INVALID_ARGUMENT;
    sail_zero_guest(pSelf, SAIL_ADAPTER_CLEAR);
    return CELL_OK;
}
""",
            r"""
/* cellSailSoundAdapterInitialize(pSelf, pCallbacks, pArg) -- NID 0x3D0D3B72.
 * RPCS3 Modules/cellSail.cpp @6868dfc2: reject an already-initialized or
 * registered adapter with the firmware INVALID_STATE code, copy the three
 * callback OPDs and the user argument, mark the adapter initialized and
 * unregistered.  (The previous body zeroed 0x100 guest bytes instead, which
 * left initialized=0 and made the verified Finalize/GetFrame state machine
 * below reject every later call.) */
s32 cellSailSoundAdapterInitialize(u32 pSelf, u32 pCallbacks, u32 pArg)
{
    printf("[cellSail] SoundAdapterInitialize(self=0x%08X funcs=0x%08X)\n",
           pSelf, pCallbacks);
    if (!pSelf) return (s32)SAIL_FW_INVALID_ARG;
    if (!vm_base) return CELL_OK;
    if (vm_read8(pSelf) || vm_read8(pSelf + 1))
        return (s32)SAIL_FW_INVALID_STATE;
    if (pCallbacks) {
        vm_write32(pSelf + 4,  vm_read32(pCallbacks));      /* pMakeup */
        vm_write32(pSelf + 8,  vm_read32(pCallbacks + 4));  /* pCleanup */
        vm_write32(pSelf + 12, vm_read32(pCallbacks + 8));  /* pFormatChanged */
    }
    vm_write32(pSelf + 16, pArg);                           /* arg */
    vm_write8(pSelf, 1);                                    /* initialized = true */
    vm_write8(pSelf + 1, 0);                                /* registered = false */
    return CELL_OK;
}
""",
            ),
            (
            r"""s32 cellSailGraphicsAdapterInitialize(u32 pSelf, u32 pCallbacks, u32 pArg)
{
    (void)pArg;
    printf("[cellSail] GraphicsAdapterInitialize(self=0x%08X funcs=0x%08X)\n",
           pSelf, pCallbacks);
    if (!pSelf) return (s32)CELL_SAIL_ERROR_INVALID_ARGUMENT;
    sail_zero_guest(pSelf, SAIL_ADAPTER_CLEAR);
    return CELL_OK;
}
""",
            r"""s32 cellSailGraphicsAdapterInitialize(u32 pSelf, u32 pCallbacks, u32 pArg)
{
    printf("[cellSail] GraphicsAdapterInitialize(self=0x%08X funcs=0x%08X)\n",
           pSelf, pCallbacks);
    if (!pSelf) return (s32)SAIL_FW_INVALID_ARG;
    if (!vm_base) return CELL_OK;
    if (vm_read8(pSelf) || vm_read8(pSelf + 1))
        return (s32)SAIL_FW_INVALID_STATE;
    if (pCallbacks) {
        vm_write32(pSelf + 4,  vm_read32(pCallbacks));      /* pMakeup */
        vm_write32(pSelf + 8,  vm_read32(pCallbacks + 4));  /* pCleanup */
        vm_write32(pSelf + 12, vm_read32(pCallbacks + 8));  /* pFormatChanged */
        vm_write32(pSelf + 16, vm_read32(pCallbacks + 12)); /* pAlloc */
        vm_write32(pSelf + 20, vm_read32(pCallbacks + 16)); /* pFree */
    }
    vm_write32(pSelf + 24, pArg);                           /* arg */
    /* RPCS3 marks a freshly initialized graphics adapter registered. */
    vm_write8(pSelf, 1);                                    /* initialized = true */
    vm_write8(pSelf + 1, 1);                                /* registered = true */
    return CELL_OK;
}
""",
            ),
            (
            r"""    vm_write32((u32)alloc_ea + 8, (u32)(uintptr_t)pArg);
    return CELL_OK;
}
""",
            r"""    vm_write32((u32)alloc_ea + 8, (u32)(uintptr_t)pArg);
    return CELL_OK;
}

/* ---------------------------------------------------------------------------
 * Verified no-ops (RPCS3 UNIMPLEMENTED_FUNC + return CELL_OK @6868dfc2).
 * Guest state is never touched.
 * -----------------------------------------------------------------------*/

s32 cellSailDescriptorSetEs(void) { printf("[cellSail] DescriptorSetEs()\n"); return CELL_OK; }
/* cellSailPlayerInitialize (v1) is the pre-Initialize2 player constructor.
 * The RPCS3 no-op leaves no player slot behind, so every later lookup by
 * pSelf (SetSoundAdapter, AddDescriptor, ...) fails and the title restarts
 * its whole movie setup -- one candidate for the ICE AGE 3 splash loop.
 *
 * Register ABI, from run 50612262117's trace of ICE AGE 3's calls:
 * (pSelf, preset, pAllocator, pCallback, pUserParam).  The register after
 * pSelf is the numeric PRESET (the game passes 6 =
 * CELL_SAIL_PLAYER_PRESET_AV_SYNC_AUTO_DETECT), not the allocator -- arg3 is
 * the game's allocator record EA (the same EA MemAllocatorInitialize got) and
 * arg4 is the event handler OPD in .text.  The previous "same first five
 * registers" forwarding treated the preset as pAllocator and the allocator
 * record as pCallback, so sail_notify called the game's malloc stub instead
 * of its event handler and every player event was silently lost: the game
 * polled its future once, read an untouched word and tore the player down.
 * v1 carries no attribute/resource blocks; Initialize2 zeroes them anyway. */
s32 cellSailPlayerInitialize(u32 pSelf, u32 preset, u32 pAllocator,
                             u32 pCallback, u32 pUserParam)
{
    printf("[cellSail] PlayerInitialize(v1, self=0x%08X preset=%d alloc=0x%08X cb=0x%08X user=0x%08X)\n",
           pSelf, (int)preset, pAllocator, pCallback, pUserParam);
    return cellSailPlayerInitialize2(pSelf, pAllocator, pCallback,
                                     pUserParam, 0, 0);
}
s32 cellSailGraphicsAdapterPtsToTimePosition(void) { printf("[cellSail] GraphicsAdapterPtsToTimePosition()\n"); return CELL_OK; }
s32 cellSailGraphicsAdapterUpdateAvSync(void) { printf("[cellSail] GraphicsAdapterUpdateAvSync()\n"); return CELL_OK; }
s32 cellSailPlayerReplaceEventHandler(u32 pSelf, u32 pCallback, u32 pUserParam)
{
    printf("[cellSail] PlayerReplaceEventHandler(self=0x%08X cb=0x%08X user=0x%08X)\n",
           pSelf, pCallback, pUserParam);
    /* ICE AGE 3 swaps handlers right after Boot's CALL_COMPLETED (run
     * 50619747157): the boot waiter FutureSets and is retired, and the state
     * machine's event sink takes over -- but our no-op kept routing events to
     * the retired handler's pArg, so the CLOSED notification that should
     * trigger the stream open went to the wrong context.  Route subsequent
     * events to the replacement like the firmware does. */
    for (int i = 0; i < CELL_SAIL_PLAYER_MAX; i++) {
        if (s_sail_players[i].in_use && s_sail_players[i].self_ea == pSelf) {
            s_sail_players[i].callback_ea = pCallback;
            s_sail_players[i].arg_ea      = pUserParam;
            break;
        }
    }
    return CELL_OK;
}
s32 cellSailSoundAdapterPtsToTimePosition(void) { printf("[cellSail] SoundAdapterPtsToTimePosition()\n"); return CELL_OK; }
s32 cellSailMp4MovieGetMovieInfo(void) { printf("[cellSail] Mp4MovieGetMovieInfo()\n"); return CELL_OK; }
s32 cellSailDescriptorOpen(void) { printf("[cellSail] DescriptorOpen()\n"); return CELL_OK; }
s32 cellSailMp4MovieGetTrackByTypeAndIndex(void) { printf("[cellSail] Mp4MovieGetTrackByTypeAndIndex()\n"); return CELL_OK; }
s32 cellSailAviMovieGetStreamByTypeAndIndex(void) { printf("[cellSail] AviMovieGetStreamByTypeAndIndex()\n"); return CELL_OK; }
s32 cellSailSoundAdapterUpdateAvSync(void) { printf("[cellSail] SoundAdapterUpdateAvSync()\n"); return CELL_OK; }
s32 cellSailGraphicsAdapterGetFrame(u32 pSelf, u32 pInfo)
{
    (void)pSelf; (void)pInfo;  /* RPCS3: no state checks, frame info untouched */
    printf("[cellSail] GraphicsAdapterGetFrame(self=0x%08X)\n", pSelf);
    return CELL_OK;
}
/* CellSailFuture (RPCS3 cellSail.h): {mutex_id, cond_id, flags, result,
 * userParam} -- a firmware future the title polls after async player calls.
 * Run 50612262117: ICE AGE 3 calls FutureInitialize -> PlayerBoot ->
 * FutureGet(timeout=0) ONCE and reads *pResult as the boot outcome; our
 * no-op left the guest word untouched, the game read stale stack garbage as
 * a failed boot and tore the whole player down -- the splash init loop.
 * Keep the future state host-side keyed by the guest EA (the future lives on
 * the game's stack): unset -> report 0 (success, the RPCS3 no-op's effective
 * answer on zeroed vm), set -> report the stored result. */
typedef struct { u32 ea; u8 in_use; u8 set; s32 result; } sail_future_t;
#define CELL_SAIL_FUTURE_MAX 8
static sail_future_t s_sail_futures[CELL_SAIL_FUTURE_MAX];

static sail_future_t* sail_future(u32 ea, int make)
{
    for (int i = 0; i < CELL_SAIL_FUTURE_MAX; i++)
        if (s_sail_futures[i].in_use && s_sail_futures[i].ea == ea)
            return &s_sail_futures[i];
    if (!make) return NULL;
    for (int i = 0; i < CELL_SAIL_FUTURE_MAX; i++) {
        if (!s_sail_futures[i].in_use) {
            s_sail_futures[i].in_use  = 1;
            s_sail_futures[i].ea      = ea;
            s_sail_futures[i].set     = 0;
            s_sail_futures[i].result  = 0;
            return &s_sail_futures[i];
        }
    }
    return NULL;
}

s32 cellSailFutureInitialize(u32 pSelf)
{
    printf("[cellSail] FutureInitialize(self=0x%08X)\n", pSelf);
    sail_future_t* f = sail_future(pSelf, 1);
    if (f) { f->set = 0; f->result = 0; }
    return CELL_OK;
}
s32 cellSailFutureFinalize(u32 pSelf)
{
    printf("[cellSail] FutureFinalize(self=0x%08X)\n", pSelf);
    sail_future_t* f = sail_future(pSelf, 0);
    if (f) f->in_use = 0;
    return CELL_OK;
}
s32 cellSailFutureSet(u32 pSelf, s32 result)
{
    printf("[cellSail] FutureSet(self=0x%08X, result=%d)\n", pSelf, result);
    sail_future_t* f = sail_future(pSelf, 1);
    if (f) { f->set = 1; f->result = result; }
    return CELL_OK;
}
s32 cellSailFutureGet(u32 pSelf, u64 timeout, u32 pResult)
{
    sail_future_t* f = sail_future(pSelf, 0);
    s32 out = (f && f->set) ? f->result : 0;
    printf("[cellSail] FutureGet(self=0x%08X timeout=%llu res_out=0x%08X -> %d)\n",
           pSelf, (unsigned long long)timeout, pResult, out);
    if (vm_base && pResult) vm_write32(pResult, (u32)out);
    return CELL_OK;
}
s32 cellSailPlayerSetPaused(u32 pSelf, s32 paused)
{
    (void)pSelf; (void)paused;  /* RPCS3 does not write the paused flag */
    printf("[cellSail] PlayerSetPaused(self=0x%08X, paused=%d)\n", pSelf, paused);
    return CELL_OK;
}

/* ---------------------------------------------------------------------------
 * Adapter state machine (RPCS3 @6868dfc2).
 * -----------------------------------------------------------------------*/

static s32 sail_overlay_adapter_finalize(u32 pSelf)
{
    if (!vm_base || !pSelf)
        return (s32)SAIL_FW_INVALID_STATE;
    if (!vm_read8(pSelf))                        /* !initialized */
        return (s32)SAIL_FW_INVALID_STATE;
    if (vm_read8(pSelf + 1))                     /* registered */
        return (s32)SAIL_FW_INVALID_STATE;
    /* Firmware init/finalize pairing: after Finalize the adapter must accept
     * Initialize again.  RPCS3's SoundAdapterFinalize is a `todo` stub that
     * validates the flags but never clears them (Modules/cellSail.cpp
     * @6868dfc2), which strands any title that re-initializes the same
     * adapter EA.  ICE AGE 3 (BLES00525) does exactly that on every splash
     * retry: run 50593190103 showed 306 SoundAdapterInitialize repeats on
     * self=0x402C4AA8, all stuck at INVALID_STATE because the bytes this
     * Finalize leaves behind made every retry look "already initialized". */
    vm_write8(pSelf, 0);                         /* initialized = false */
    vm_write8(pSelf + 1, 0);                     /* registered = false */
    return CELL_OK;
}

s32 cellSailSoundAdapterFinalize(u32 pSelf)
{
    printf("[cellSail] SoundAdapterFinalize(self=0x%08X)\n", pSelf);
    return sail_overlay_adapter_finalize(pSelf);
}

s32 cellSailGraphicsAdapterFinalize(u32 pSelf)
{
    printf("[cellSail] GraphicsAdapterFinalize(self=0x%08X)\n", pSelf);
    return sail_overlay_adapter_finalize(pSelf);
}

s32 cellSailSoundAdapterGetFrame(u32 pSelf, u32 samples, u32 pInfo)
{
    (void)pInfo;  /* RPCS3 leaves the frame info untouched */
    printf("[cellSail] SoundAdapterGetFrame(self=0x%08X, samples=%u)\n",
           pSelf, (unsigned)samples);
    if (!vm_base || !pSelf)
        return (s32)SAIL_FW_INVALID_STATE;
    if (!vm_read8(pSelf))                        /* !initialized */
        return (s32)SAIL_FW_INVALID_STATE;
    if (vm_read8(pSelf + 1))                     /* registered */
        return (s32)SAIL_FW_INVALID_STATE;
    if (samples > 2048)
        return (s32)SAIL_FW_INVALID_ARG;
    return CELL_OK;
}

/* ---------------------------------------------------------------------------
 * Format copies: *pFormat = pSelf->format, reserved fields included.
 * -----------------------------------------------------------------------*/

s32 cellSailSoundAdapterGetFormat(u32 pSelf, u32 pFormat)
{
    u32 i;
    printf("[cellSail] SoundAdapterGetFormat(self=0x%08X)\n", pSelf);
    if (!vm_base || !pSelf || !pFormat)
        return CELL_OK;
    for (i = 0; i < SAIL_SOUND_FORMAT_WORDS; i++)
        vm_write32(pFormat + 4u * i,
                   vm_read32(pSelf + SAIL_SOUND_FORMAT_OFF + 4u * i));
    return CELL_OK;
}

s32 cellSailGraphicsAdapterGetFormat(u32 pSelf, u32 pFormat)
{
    u32 i;
    printf("[cellSail] GraphicsAdapterGetFormat(self=0x%08X)\n", pSelf);
    if (!vm_base || !pSelf || !pFormat)
        return CELL_OK;
    for (i = 0; i < SAIL_GRAPHICS_FORMAT_WORDS; i++)
        vm_write32(pFormat + 4u * i,
                   vm_read32(pSelf + SAIL_GRAPHICS_FORMAT_OFF + 4u * i));
    return CELL_OK;
}

/* ---------------------------------------------------------------------------
 * Player (RPCS3 @6868dfc2).
 * -----------------------------------------------------------------------*/

s32 cellSailPlayerGetDescriptorCount(u32 pSelf)
{
    s32 _n;
    if (!vm_base || !pSelf)
        _n = 0;
    else
        _n = (s32)vm_read32(pSelf + SAIL_PLAYER_DESCRIPTORS_OFF);
    printf("[cellSail] GetDescriptorCount(self=0x%08X) -> %d\n", pSelf, _n);
    return _n;
}

s32 cellSailPlayerFinalize(u32 pSelf)
{
    u32 sAdapter, gAdapter;
    printf("[cellSail] PlayerFinalize(self=0x%08X)\n", pSelf);
    if (!vm_base || !pSelf)
        return CELL_OK;
    /* RPCS3: clears the registered flag of both adapters the player keeps. */
    sAdapter = vm_read32(pSelf + SAIL_PLAYER_SADAPTER_OFF);
    if (sAdapter)
        vm_write8(sAdapter + 1, 0);     /* sAdapter->registered = false */
    gAdapter = vm_read32(pSelf + SAIL_PLAYER_GADAPTER_OFF);
    if (gAdapter)
        vm_write8(gAdapter + 1, 0);     /* gAdapter->registered = false */
    return CELL_OK;
}
""",
            ),
            (
            r"""    for (int i = 0; i < CELL_SAIL_PLAYER_MAX; i++) {
        if (!s_sail_players[i].in_use) {
            s_sail_players[i].in_use       = 1;
            s_sail_players[i].self_ea      = pSelf;
            s_sail_players[i].allocator_ea = pAllocator;
            s_sail_players[i].callback_ea  = pCallback;
            s_sail_players[i].arg_ea       = pUserParam;
            break;
        }
    }
    return CELL_OK;
}
""",
            r"""    for (int i = 0; i < CELL_SAIL_PLAYER_MAX; i++) {
        if (!s_sail_players[i].in_use) {
            s_sail_players[i].in_use       = 1;
            s_sail_players[i].self_ea      = pSelf;
            s_sail_players[i].allocator_ea = pAllocator;
            s_sail_players[i].callback_ea  = pCallback;
            s_sail_players[i].arg_ea       = pUserParam;
            /* RPCS3 Modules/cellSail.cpp @6868dfc2 ends Initialize2 by
             * reporting the fresh player to the event handler:
             * STATE_CHANGED with arg0 = INITIALIZED (state 0 in the SDK's
             * nine-state numbering; see the sail_call table above).  A title
             * that blocks on its first player event waits forever without it. */
            printf("[cellSail]   PlayerInitialize2 -> ev STATE_CHANGED INITIALIZED\n");
            sail_notify(i, SAIL_EV_STATE_CHANGED, 0, 0, 0);
            break;
        }
    }
    return CELL_OK;
}
""",
            ),
            (
            r"""s32 cellSailPlayerCloseStream(CellSailPlayerHandle handle)
{
    const int _sp = sail_player_slot((u32)handle);""",
            r"""s32 cellSailPlayerCloseStream(CellSailPlayerHandle handle)
{
    printf("[cellSail] PlayerCloseStream(%u)\n", handle);
    const int _sp = sail_player_slot((u32)handle);""",
            ),
            (
            r"""s32 cellSailPlayerPause(CellSailPlayerHandle handle)
{
    const int _sp = sail_player_slot((u32)handle);""",
            r"""s32 cellSailPlayerPause(CellSailPlayerHandle handle)
{
    printf("[cellSail] PlayerPause(%u)\n", handle);
    const int _sp = sail_player_slot((u32)handle);""",
            ),
            (
            r"""s32 cellSailPlayerGetState(CellSailPlayerHandle handle, s32* state)
{
    const int _sp = sail_player_slot((u32)handle);
    if (_sp < 0)
        return (s32)CELL_SAIL_ERROR_INVALID_ARGUMENT;
    if (!state) return (s32)CELL_SAIL_ERROR_INVALID_ARGUMENT;
    vm_write32((u32)(uintptr_t)state, (u32)s_sail_players[_sp].state);
    return CELL_OK;
}""",
            r"""s32 cellSailPlayerGetState(CellSailPlayerHandle handle, s32* state)
{
    const int _sp = sail_player_slot((u32)handle);
    if (_sp < 0)
        return (s32)CELL_SAIL_ERROR_INVALID_ARGUMENT;
    if (!state) return (s32)CELL_SAIL_ERROR_INVALID_ARGUMENT;
    vm_write32((u32)(uintptr_t)state, (u32)s_sail_players[_sp].state);
    printf("[cellSail] PlayerGetState(%u) -> %d\n", handle, (int)s_sail_players[_sp].state);
    return CELL_OK;
}""",
            ),
            (
            r"""s32 cellSailPlayerGetStreamNum(CellSailPlayerHandle handle, u32* streamNum)
{
    const int _sp = sail_player_slot((u32)handle);""",
            r"""s32 cellSailPlayerGetStreamNum(CellSailPlayerHandle handle, u32* streamNum)
{
    printf("[cellSail] PlayerGetStreamNum(%u)\n", handle);
    const int _sp = sail_player_slot((u32)handle);""",
            ),
            (
            r"""s32 cellSailPlayerGetStreamInfo(CellSailPlayerHandle handle, u32 streamIndex,
                                  CellSailStreamInfo* info)
{
    (void)streamIndex;""",
            r"""s32 cellSailPlayerGetStreamInfo(CellSailPlayerHandle handle, u32 streamIndex,
                                  CellSailStreamInfo* info)
{
    (void)streamIndex;
    printf("[cellSail] PlayerGetStreamInfo(%u, idx=%u)\n", handle, (unsigned)streamIndex);""",
            ),
            (
            r"""s32 cellSailPlayerCancel(CellSailPlayerHandle handle)
{
    const int _sp = sail_player_slot((u32)handle);
    if (_sp < 0)
        return (s32)CELL_SAIL_ERROR_INVALID_ARGUMENT;
    s_sail_players[_sp].state = CELL_SAIL_PLAYER_STATE_FINISHED;
    return CELL_OK;
}""",
            r"""s32 cellSailPlayerCancel(CellSailPlayerHandle handle)
{
    printf("[cellSail] PlayerCancel(%u)\n", handle);
    const int _sp = sail_player_slot((u32)handle);
    if (_sp < 0)
        return (s32)CELL_SAIL_ERROR_INVALID_ARGUMENT;
    s_sail_players[_sp].state = CELL_SAIL_PLAYER_STATE_FINISHED;
    return CELL_OK;
}""",
            ),
            (
            r"""s32 cellSailPlayerIsPaused(CellSailPlayerHandle handle)
{
    const int _sp = sail_player_slot((u32)handle);""",
            r"""s32 cellSailPlayerIsPaused(CellSailPlayerHandle handle)
{
    printf("[cellSail] PlayerIsPaused(%u)\n", handle);
    const int _sp = sail_player_slot((u32)handle);""",
            ),
            (
            r"""s32 cellSailPlayerDestroyDescriptor(CellSailPlayerHandle handle,
                                      CellSailDescriptorHandle desc)
{
    (void)handle;""",
            r"""s32 cellSailPlayerDestroyDescriptor(CellSailPlayerHandle handle,
                                      CellSailDescriptorHandle desc)
{
    (void)handle;
    printf("[cellSail] DestroyDescriptor(player=%u, desc=%u)\n", handle, desc);""",
            ),
            (
            r"""s32 cellSailDescriptorDestroyDatabase(CellSailDescriptorHandle desc)
{
    if (desc >= MAX_DESCRIPTORS || !s_descs[desc].in_use)
        return (s32)CELL_SAIL_ERROR_INVALID_ARGUMENT;
    return CELL_OK;
}""",
            r"""s32 cellSailDescriptorDestroyDatabase(CellSailDescriptorHandle desc)
{
    printf("[cellSail] DescriptorDestroyDatabase(desc=%u)\n", desc);
    if (desc >= MAX_DESCRIPTORS || !s_descs[desc].in_use)
        return (s32)CELL_SAIL_ERROR_INVALID_ARGUMENT;
    return CELL_OK;
}""",
            ),
            (
            r"""s32 cellSailDescriptorGetStreamType(CellSailDescriptorHandle desc, s32* type)
{
    if (desc >= MAX_DESCRIPTORS || !s_descs[desc].in_use || !type)""",
            r"""s32 cellSailDescriptorGetStreamType(CellSailDescriptorHandle desc, s32* type)
{
    printf("[cellSail] DescriptorGetStreamType(desc=%u)\n", desc);
    if (desc >= MAX_DESCRIPTORS || !s_descs[desc].in_use || !type)""",
            ),
            (
            r"""s32 cellSailDescriptorSetAutoSelection(CellSailDescriptorHandle desc, s32 enable)
{
    (void)enable;""",
            r"""s32 cellSailDescriptorSetAutoSelection(CellSailDescriptorHandle desc, s32 enable)
{
    (void)enable;
    printf("[cellSail] DescriptorSetAutoSelection(desc=%u, enable=%d)\n", desc, enable);""",
            ),
            (
            r"""s32 cellSailDescriptorGetUri(CellSailDescriptorHandle desc, char* uri, u32 maxLen)
{
    if (desc >= MAX_DESCRIPTORS || !s_descs[desc].in_use || !uri)""",
            r"""s32 cellSailDescriptorGetUri(CellSailDescriptorHandle desc, char* uri, u32 maxLen)
{
    printf("[cellSail] DescriptorGetUri(desc=%u)\n", desc);
    if (desc >= MAX_DESCRIPTORS || !s_descs[desc].in_use || !uri)""",
            ),
            (
            r"""s32 cellSailMemAllocatorInitialize(CellSailMemAllocator* allocator,
                                     CellSailMemAllocatorFuncs* pFuncs, void* pArg)
{
    /* These arguments are guest EAs, not host records. Copy the two callback""",
            r"""s32 cellSailMemAllocatorInitialize(CellSailMemAllocator* allocator,
                                     CellSailMemAllocatorFuncs* pFuncs, void* pArg)
{
    printf("[cellSail] MemAllocatorInitialize(alloc=0x%08X, funcs=0x%08X)\n",
           (unsigned)(uintptr_t)allocator, (unsigned)(uintptr_t)pFuncs);
    /* These arguments are guest EAs, not host records. Copy the two callback""",
            ),
            (
            r"""    if (slot < 0 || !g_ps3_guest_caller) return;
    const u32 cb = s_sail_players[slot].callback_ea;""",
            r"""    if (slot < 0 || !g_ps3_guest_caller) return;
    const u32 cb = s_sail_players[slot].callback_ea;
    printf("[cellSail]   ev(%u,%u) -> cb=0x%08X pArg=0x%08X arg0=%u\n", (unsigned)major,
           (unsigned)minor, cb, s_sail_players[slot].arg_ea, (unsigned)arg0);""",
            ),
            (
            r"""s32 cellSailGraphicsAdapterGetFrame(u32 pSelf, u32 pInfo)
{
    (void)pSelf; (void)pInfo;  /* RPCS3: no state checks, frame info untouched */""",
            r"""s32 cellSailGraphicsAdapterGetFrame(u32 pSelf, u32 pInfo)
{
    (void)pSelf;
    /* RPCS3 zeroes the frame-info out-pointer with the rest of vm in this
     * todo handler: the title polls, sees "no frame" and keeps waiting.
     * An uninitialised guest word reads as a frame pointer instead
     * (run 50626604066 pumped on garbage). */
    if (vm_base && pInfo) vm_write32(pInfo, 0);""",
            ),
            (
            r"""s32 cellSailSoundAdapterGetFrame(u32 pSelf, u32 samples, u32 pInfo)
{
    (void)pInfo;  /* RPCS3 leaves the frame info untouched */""",
            r"""s32 cellSailSoundAdapterGetFrame(u32 pSelf, u32 samples, u32 pInfo)
{
    /* Deterministic "no frame": *pInfo = NULL (RPCS3 zeroed-vm parity). */
    if (vm_base && pInfo) vm_write32(pInfo, 0);""",
            ),
        ),
    ),
)


# ---------------------------------------------------------------------------
# cellResc verified overlay (RPCS3 Modules/cellResc.cpp @6868dfc2).
#
# The title imports cellRescSetWaitFlip (NID 0x0D3C22CE); the pinned cellResc.c
# does not implement it.  RPCS3 implements it as an unconditional no-op that
# returns CELL_OK, so the overlay appends exactly that handler and the
# generated table registers it under its firmware NID.
# ---------------------------------------------------------------------------

CELLRESC_FILE_OVERLAYS = (
    FileOverlay(
        path="libs/video/cellResc.c",
        base_sha256="0d35bc91090d6b8dd5765c9fced4e5a2252f92e4d081a36aa99c065ac1096c93",
        patched_sha256="5426ea2a9dd8b2d9ba06c0a8d91541d4c482ff7845e5985246294c7930daa91c",
        replacements=(
            (
            r"""    s_aspect_v = vertical;
    return CELL_OK;
}
""",
            r"""    s_aspect_v = vertical;
    return CELL_OK;
}

/* cellRescSetWaitFlip(con) -- NID 0x0D3C22CE. RPCS3 Modules/cellResc.cpp
 * @6868dfc2 implements this as an unconditional no-op returning CELL_OK (the
 * real firmware synchronizes with RSX here; the emulator never waits). */
s32 cellRescSetWaitFlip(void* con)
{
    (void)con;
    return CELL_OK;
}
""",
            ),
        ),
    ),
)

# ---------------------------------------------------------------------------
# cellGcmSys verified overlay (RPCS3 Modules/cellGcmSys.cpp @6868dfc2).
#
# The title imports _cellGcmFunc15 (NID 0x3A33C1FD); the pinned cellGcmSys.c
# does not implement it.  RPCS3 implements it as an empty void function
# (firmware-internal helper), so the overlay appends exactly that handler.
# ---------------------------------------------------------------------------

CELLGCM_FILE_OVERLAYS = (
    FileOverlay(
        path="libs/video/cellGcmSys.c",
        base_sha256="310a367559fa53d35068b0a035e4c2b068971c303da3f5c372484b5c612e7211",
        patched_sha256="3a04fb94faa11cfc840c64a07d04e16f6a26354365829897d9b7bd16eae4868b",
        replacements=(
            (
            r"""    s_fifo_calloff = 0;
}
""",
            r"""    s_fifo_calloff = 0;
}

/* _cellGcmFunc15(context) -- NID 0x3A33C1FD. RPCS3 Modules/cellGcmSys.cpp
 * @6868dfc2 implements this as an empty void function (firmware-internal
 * helper; the emulator performs no work). */
void _cellGcmFunc15(void* context)
{
    (void)context;
}

/* ф17з.11: flip diagnostics on demand (debug-console "stack" verb): every
 * counter the flip completion machine keeps, so "the title polls
 * GetFlipStatus forever" turns into one line naming the stage that never
 * advances (queued vs reached vs completed vs the tick/req seq gate). */
void cellGcm_flip_diag(void)
{
    fprintf(stderr,
        "[flipdiag] status=%u (0=DONE 1=WAITING) req_seq=%u tick_seq=%u "
        "queued=%u reached=%u completed=%u direct_pending=%d "
        "flip_pending=%d request_count=%u vblank=%u gcm_pending=%d "
        "pacing=%d\n",
        (unsigned)s_flip_status, (unsigned)s_flip_req_seq,
        (unsigned)s_flip_tick_seq, (unsigned)s_fifo_flips_queued,
        (unsigned)s_fifo_flips_reached, (unsigned)s_fifo_flips_completed,
        (int)s_flip_direct_pending, (int)s_flip_pending,
        (unsigned)s_flip_request_count, (unsigned)s_vblank_count,
        (int)s_gcm_pending, (int)s_flip_pacing);  /* bits: 1=vblank 2=flip */
    fflush(stderr);
}
""",
            ),
        ),
    ),
)

# ---------------------------------------------------------------------------
# cellSaveData verified overlay (RPCS3 Modules/cellSaveData.cpp @6868dfc2).
#
# The title imports cellSaveDataListAutoSave (NID 0x4DD03A4E); the pinned
# cellSaveData.c implements ListAutoLoad but not ListAutoSave.  RPCS3 routes
# ListAutoSave through the same savedata_op as ListAutoLoad with only the
# direction flag flipped (SAVEDATA_OP_LIST_AUTO_SAVE), so the overlay appends
# a handler delegating to the pinned savedata_list_auto(1, ...) and shadows it
# with a ctx handler that supplies the ninth argument (userdata) from the
# caller's parameter save area, mirroring the pinned ListAutoLoad/User* ctx
# wrappers.  cellSaveData.c carries CRLF lines: the anchors below are
# byte-exact (no newline normalization).
# ---------------------------------------------------------------------------

SAVEDATA_FILE_OVERLAYS = (
    FileOverlay(
        path="libs/system/cellSaveData.c",
        base_sha256="0da583998f4f9d8136a538be4808307b9eca9eba080f1994d51e81319e5bf436",
        patched_sha256="08906d24bc6ba92b8782a566664c9698e680bc25a8f6b9332e7cef024bb75966",
        replacements=(
            (
            r"""
extern void ps3_hle_register_ctx(uint32_t nid, const char* name, void (*fn)(ppu_context*));

/* PPC64 ELFv1: back chain, CR, LR, 2 reserved, TOC = 48 bytes, then the
""",
            r"""
extern void ps3_hle_register_ctx(uint32_t nid, const char* name, void (*fn)(ppu_context*));
void ps3_savedata_list_auto_save(ppu_context* ctx); /* appended below */

/* PPC64 ELFv1: back chain, CR, LR, 2 reserved, TOC = 48 bytes, then the
""",
            ),
            (
            r"""    ps3_hle_register_ctx(0x0E091C36u, "cellSaveDataUserListAutoSave",
                         hle_cellSaveDataUserListAutoSave);
}

""",
            r"""    ps3_hle_register_ctx(0x0E091C36u, "cellSaveDataUserListAutoSave",
                         hle_cellSaveDataUserListAutoSave);
    /* ListAutoSave takes nine arguments like ListAutoLoad; the ctx handler
     * reads the ninth from the caller's parameter save area (the generated
     * 8-arg registration cannot). */
    ps3_hle_register_ctx(0x4DD03A4Eu, "cellSaveDataListAutoSave",
                         ps3_savedata_list_auto_save);
}

""",
            ),
            (
            r"""    return cellSaveDataAutoLoad(version, dirName, errDialog, setBuf,
                                funcStat, funcFile, container, NULL);
}
""",
            r"""    return cellSaveDataAutoLoad(version, dirName, errDialog, setBuf,
                                funcStat, funcFile, container, NULL);
}

/* cellSaveDataListAutoSave -- NID 0x4DD03A4E. RPCS3 Modules/cellSaveData.cpp
 * @6868dfc2: identical to cellSaveDataListAutoLoad except the direction flag
 * (SAVEDATA_OP_LIST_AUTO_SAVE), i.e. the pinned savedata_list_auto(1, ...).
 * funcFixed picks the directory, then the stat/file callbacks run on it. */
s32 cellSaveDataListAutoSave(u32 version, u32 errDialog,
                             CellSaveDataSetList* setList, CellSaveDataSetBuf* setBuf,
                             CellSaveDataFixedCallback funcFixed,
                             CellSaveDataStatCallback funcStat,
                             CellSaveDataFileCallback funcFile,
                             u32 container, void* userdata)
{
    return savedata_list_auto(1, version, errDialog, setList, setBuf, funcFixed,
                              funcStat, funcFile, container, userdata);
}

/* ListAutoSave's ninth argument is in the guest parameter save area, exactly
 * like ListAutoLoad's (ps3_savedata_list_auto_load above). */
void ps3_savedata_list_auto_save(ppu_context* ctx)
{
    ctx->gpr[3] = (uint64_t)(int64_t)cellSaveDataListAutoSave(
        (u32)ctx->gpr[3], (u32)ctx->gpr[4],
        (CellSaveDataSetList*)(uintptr_t)(u32)ctx->gpr[5],
        (CellSaveDataSetBuf*)(uintptr_t)(u32)ctx->gpr[6],
        (CellSaveDataFixedCallback)(uintptr_t)(u32)ctx->gpr[7],
        (CellSaveDataStatCallback)(uintptr_t)(u32)ctx->gpr[8],
        (CellSaveDataFileCallback)(uintptr_t)(u32)ctx->gpr[9],
        (u32)ctx->gpr[10], (void*)(uintptr_t)savedata_arg9(ctx));
}
""",
            ),
        ),
    ),
)




# ---------------------------------------------------------------------------
# sysPrxForUser verified overlay (RPCS3 Modules/sysPrxForUser.cpp and lv2
# sys_prx.cpp @6868dfc2).
#
# The title imports _sys_process_atexitspawn (0x2C847572), _sys_process_at_Exitspawn
# (0x96328741) and sys_prx_register_library (0x42B23552).  The pinned runtime
# shadowed the atexit pair with a boot-time crt_ok ctx stub (return 0, hook
# dropped) and had no library registration at all.  The overlay ports RPCS3's
# real semantics: the atexit handlers keep the FIRST registered hook in HLE
# inject-area guest slots (0x4800/0x4804, RPCS3 vm::gvar equivalents), and
# sys_prx_register_library validates the library pointer (CELL_EFAULT on NULL
# or out-of-range, lv2 vm::check_addr) and records the header EA.  The second
# file removes the crt_ok shadow so the generated table resolves those NIDs.
# ---------------------------------------------------------------------------

SYSPRX_FILE_OVERLAYS = (
    FileOverlay(
        path="libs/system/sysPrxForUser.c",
        base_sha256="463546f9b063be0e7cf59d3987d984f6fa25fc75c6c2c403839d4e03cae30ae7",
        patched_sha256="fd8c1ed1acdbebd7b1ee02ccf9e7ed4a8ce873474cb5fd8d57ae57121036aa6b",
        replacements=(
            (
            r"""    memset(yz_g2h(buf), 0, 256);
    return CELL_OK;
}
""",
            r"""    memset(yz_g2h(buf), 0, 256);
    return CELL_OK;
}

/* ---------------------------------------------------------------------------
 * Atexit spawn + PRX library registration (RPCS3 Modules/sysPrxForUser.cpp and
 * lv2 sys_prx.cpp @6868dfc2)
 * -----------------------------------------------------------------------*/

/* RPCS3 keeps the atexit hooks in vm::gvar<vm::ptr<void()>> guest variables.
 * The pinned recompiler has no module-variable loader, so the two hook slots
 * live in the HLE inject area at 0x4800/0x4804 -- inside the 0x4000..0x5000
 * gap between cellGcmSys's io/ea offset tables, which nothing else claims. */
#define ATEXITSPAWN_GVAR_EA   (VM_HLE_INJECT_BASE + 0x4800u)
#define AT_EXITSPAWN_GVAR_EA  (VM_HLE_INJECT_BASE + 0x4804u)

/* _sys_process_atexitspawn -- NID 0x2C847572; RPCS3: store func only if the
 * slot is still empty (the first registration wins). */
void _sys_process_atexitspawn(void (*func)(void))
{
    printf("[sysPrxForUser] _sys_process_atexitspawn(func=0x%08X)\n",
           (u32)(uintptr_t)func);
    if (!vm_read32(ATEXITSPAWN_GVAR_EA))
        vm_write32(ATEXITSPAWN_GVAR_EA, (u32)(uintptr_t)func);
}

/* _sys_process_at_Exitspawn -- NID 0x96328741; same contract, own slot. */
void _sys_process_at_Exitspawn(void (*func)(void))
{
    printf("[sysPrxForUser] _sys_process_at_Exitspawn(func=0x%08X)\n",
           (u32)(uintptr_t)func);
    if (!vm_read32(AT_EXITSPAWN_GVAR_EA))
        vm_write32(AT_EXITSPAWN_GVAR_EA, (u32)(uintptr_t)func);
}

/* sys_prx_register_library -- NID 0x42B23552 (lv2 _sys_prx_register_library).
 * RPCS3 validates the pointer (CELL_EFAULT), snapshots the 28-byte library
 * header and hands it to ppu_manual_load_imports_exports, which associates
 * the exports with any initialized PRX carrying the same header.  The pinned
 * recompiler resolves PRX exports at load time (prx_resolve_export), so the
 * association half has no equivalent here; the header EA is recorded so the
 * registration is real and inspectable, and bad pointers fail honestly. */
#define SYSPRX_LIBRARY_HEADER_SIZE 0x1Cu

static u32 s_registered_libraries[8];
static u32 s_registered_library_count;

s32 sys_prx_register_library(const void* library)
{
    u32 ea = (u32)(uintptr_t)library;
    printf("[sysPrxForUser] sys_prx_register_library(library=0x%08X)\n", ea);
    if (!ea || ea >= ppu_vm_size)
        return CELL_EFAULT;                     /* vm::check_addr -> CELL_EFAULT */
    if (s_registered_library_count < 8)
        s_registered_libraries[s_registered_library_count++] = ea;
    return CELL_OK;
}
""",
            ),
        ),
    ),
    FileOverlay(
        path="runtime/ppu/ppu_sysprx.cpp",
        base_sha256="162db66a7c9190ad3ca04664c8da34366a1e6449e1d5cd625609779c495112df",
        patched_sha256="b2f95c2e1ea25d20b071915d17247f159aa8147b40669854057946b024891bcb",
        replacements=(
            (
            r"""    ps3_hle_register_ctx(ps3_compute_nid("sys_time_get_system_time"), "sys_time_get_system_time", sys_time_get_system_time);
    ps3_hle_register_ctx(ps3_compute_nid("sys_process_is_stack"),     "sys_process_is_stack",     sys_process_is_stack);
    /* Atexit registration: nothing to do at boot, just succeed. */
    ps3_hle_register_ctx(ps3_compute_nid("_sys_process_atexitspawn"), "_sys_process_atexitspawn", crt_ok);
    ps3_hle_register_ctx(ps3_compute_nid("_sys_process_at_Exitspawn"),"_sys_process_at_Exitspawn",crt_ok);

    /* Lightweight mutex family (guards global/singleton init in the CRT). */
""",
            r"""    ps3_hle_register_ctx(ps3_compute_nid("sys_time_get_system_time"), "sys_time_get_system_time", sys_time_get_system_time);
    ps3_hle_register_ctx(ps3_compute_nid("sys_process_is_stack"),     "sys_process_is_stack",     sys_process_is_stack);
    /* Atexit registration moved to libs/system/sysPrxForUser.c: the real
     * handlers store the hook in the HLE inject area (RPCS3 g_ppu_atexitspawn
     * semantics) and the generated table registers them under their NIDs. */

    /* Lightweight mutex family (guards global/singleton init in the CRT). */
""",
            ),
        ),
    ),
)



# ---------------------------------------------------------------------------
# cellMsgDialog + sceNpTrophy verified overlays (RPCS3 @6868dfc2).
#
# cellMsgDialogOpenErrorCode (0x3E22CB4B): the pinned module has no
# implementation.  RPCS3 maps the code through the localized error table,
# formats the code after the text as "(%08x)" (lowercase), and opens the
# dialog with SE_TYPE_ERROR | BUTTON_TYPE_OK; unknown codes fall back to
# "An error has occurred.".  The overlay carries the full 61-code table from
# rpcs3qt localized_emu.h @6868dfc2 and copies the formatted message into the
# HLE inject area (0x4900) for Open2's guest string pointer.
#
# sceNpTrophyAbortHandle (0x48BD97C7): the pinned module had no abort
# tracking.  RPCS3 rejects out-of-range ids with INVALID_ARGUMENT, unknown
# ids are the unknown-handle error, and a live handle is marked aborted; the
# aborted handle then fails RegisterContext with ERROR_ABORT (the pinned
# header's SDK-block numbering 0x805516xx is kept, with INVALID_HANDLE for the
# unknown case, matching the module's existing convention).
# ---------------------------------------------------------------------------

MSGDIALOG_FILE_OVERLAYS = (
    FileOverlay(
        path="libs/system/cellMsgDialog.c",
        base_sha256="1b15598ae406491addb434d805e2d6261228eefc3b9017423fcb1f2389ab438e",
        patched_sha256="1981ea72c68cd7bae77ef7fc016f0718ef8c849106652a897511266023df0038",
        replacements=(
            (
            r"""    }
}
""",
            r"""    }
}

/* ---------------------------------------------------------------------------
 * cellMsgDialogOpenErrorCode (RPCS3 Modules/cellMsgDialog.cpp @6868dfc2)
 * -----------------------------------------------------------------------*/

#include "../../runtime/memory/vm.h"   /* VM_HLE_INJECT_BASE: guest string buffer */

/* RPCS3 maps the code through the localized error table (rpcs3qt
 * localized_emu.h @6868dfc2), formats the code after the text as "(%08x)"
 * (get_localized_string(string_id, "%08x", errorCode) -- lowercase hex), and
 * opens the dialog with SE_TYPE_ERROR | BUTTON_TYPE_OK.  Open2 reads its
 * message through a guest pointer, so the formatted string is copied into the
 * HLE inject area (0x4900, inside the unclaimed 0x4000..0x5000 gap). */
#define MSGDIALOG_ERROR_MSG_EA (VM_HLE_INJECT_BASE + 0x4900u)
#define MSGDIALOG_ERROR_MSG_MAX 256u

static const struct { u32 code; const char* text; } s_msgdialog_error_texts[] = {
    { 0x80010001u, "The resource is temporarily unavailable.\n(%0)" },
    { 0x80010002u, "Invalid argument or flag.\n(%0)" },
    { 0x80010003u, "The feature is not yet implemented.\n(%0)" },
    { 0x80010004u, "Memory allocation failed.\n(%0)" },
    { 0x80010005u, "The resource with the specified identifier does not exist.\n(%0)" },
    { 0x80010006u, "The file does not exist.\n(%0)" },
    { 0x80010007u, "The file is in an unrecognized format / The file is not a valid ELF file.\n(%0)" },
    { 0x80010008u, "Resource deadlock is avoided.\n(%0)" },
    { 0x80010009u, "Operation not permitted.\n(%0)" },
    { 0x8001000Au, "The device or resource is busy.\n(%0)" },
    { 0x8001000Bu, "The operation is timed out.\n(%0)" },
    { 0x8001000Cu, "The operation is aborted.\n(%0)" },
    { 0x8001000Du, "Invalid memory access.\n(%0)" },
    { 0x8001000Fu, "State of the target thread is invalid.\n(%0)" },
    { 0x80010010u, "Alignment is invalid.\n(%0)" },
    { 0x80010011u, "Shortage of the kernel resources.\n(%0)" },
    { 0x80010012u, "The file is a directory.\n(%0)" },
    { 0x80010013u, "Operation cancelled.\n(%0)" },
    { 0x80010014u, "Entry already exists.\n(%0)" },
    { 0x80010015u, "Port is already connected.\n(%0)" },
    { 0x80010016u, "Port is not connected.\n(%0)" },
    { 0x80010017u, "Failure in authorizing SELF. Program authentication fail.\n(%0)" },
    { 0x80010018u, "The file is not MSELF.\n(%0)" },
    { 0x80010019u, "System version error.\n(%0)" },
    { 0x8001001Au, "Fatal system error occurred while authorizing SELF. SELF auth failure.\n(%0)" },
    { 0x8001001Bu, "Math domain violation.\n(%0)" },
    { 0x8001001Cu, "Math range violation.\n(%0)" },
    { 0x8001001Du, "Illegal multi-byte sequence in input.\n(%0)" },
    { 0x8001001Eu, "File position error.\n(%0)" },
    { 0x8001001Fu, "Syscall was interrupted.\n(%0)" },
    { 0x80010020u, "File too large.\n(%0)" },
    { 0x80010021u, "Too many links.\n(%0)" },
    { 0x80010022u, "File table overflow.\n(%0)" },
    { 0x80010023u, "No space left on device.\n(%0)" },
    { 0x80010024u, "Not a TTY.\n(%0)" },
    { 0x80010025u, "Broken pipe.\n(%0)" },
    { 0x80010026u, "Read-only filesystem.\n(%0)" },
    { 0x80010027u, "Illegal seek.\n(%0)" },
    { 0x80010028u, "Arg list too long.\n(%0)" },
    { 0x80010029u, "Access violation.\n(%0)" },
    { 0x8001002Au, "Invalid file descriptor.\n(%0)" },
    { 0x8001002Bu, "Filesystem mounting failed.\n(%0)" },
    { 0x8001002Cu, "Too many files open.\n(%0)" },
    { 0x8001002Du, "No device.\n(%0)" },
    { 0x8001002Eu, "Not a directory.\n(%0)" },
    { 0x8001002Fu, "No such device or IO.\n(%0)" },
    { 0x80010030u, "Cross-device link error.\n(%0)" },
    { 0x80010031u, "Bad Message.\n(%0)" },
    { 0x80010032u, "In progress.\n(%0)" },
    { 0x80010033u, "Message size error.\n(%0)" },
    { 0x80010034u, "Name too long.\n(%0)" },
    { 0x80010035u, "No lock.\n(%0)" },
    { 0x80010036u, "Not empty.\n(%0)" },
    { 0x80010037u, "Not supported.\n(%0)" },
    { 0x80010038u, "File-system specific error.\n(%0)" },
    { 0x80010039u, "Overflow occurred.\n(%0)" },
    { 0x8001003Au, "Filesystem not mounted.\n(%0)" },
    { 0x8001003Bu, "Not SData.\n(%0)" },
    { 0x8001003Cu, "Incorrect version in sys_load_param.\n(%0)" },
    { 0x8001003Du, "Pointer is null.\n(%0)" },
    { 0x8001003Eu, "Pointer is null.\n(%0)" },
    { 0u, "An error has occurred.\n(%0)" }  /* default: any code outside the table */
};

s32 cellMsgDialogOpenErrorCode(u32 errorCode, CellMsgDialogCallback callback,
                               void* userdata, void* extParam)
{
    const char* text = NULL;
    for (int i = 0; i < (int)(sizeof(s_msgdialog_error_texts) /
                              sizeof(s_msgdialog_error_texts[0])); i++) {
        if (s_msgdialog_error_texts[i].code == errorCode) {
            text = s_msgdialog_error_texts[i].text;
            break;
        }
    }
    if (!text)
        text = s_msgdialog_error_texts[
            sizeof(s_msgdialog_error_texts) / sizeof(s_msgdialog_error_texts[0]) - 1].text;

    /* The localized strings carry Qt's "%0" placeholder where the formatted
     * code goes (get_localized_string(string_id, "%08x", errorCode) + .arg).
     * Strip the "(%0)" tail and append the code the same way. */
    char base[MSGDIALOG_ERROR_MSG_MAX];
    snprintf(base, sizeof(base), "%s", text);
    size_t blen = strlen(base);
    if (blen >= 4 && memcmp(base + blen - 4, "(%0)", 4) == 0)
        base[blen - 4] = '\0';
    char msg[MSGDIALOG_ERROR_MSG_MAX];
    snprintf(msg, sizeof(msg), "%s(%08x)", base, errorCode);

    u32 ea = MSGDIALOG_ERROR_MSG_EA;
    size_t len = strlen(msg);
    if (len >= MSGDIALOG_ERROR_MSG_MAX) len = MSGDIALOG_ERROR_MSG_MAX - 1;
    memcpy(vm_base + ea, msg, len + 1);

    printf("[cellMsgDialog] OpenErrorCode(0x%08X) -> '%s'\n", errorCode, msg);
    return cellMsgDialogOpen2(
        (CellMsgDialogType)(CELL_MSGDIALOG_TYPE_SE_TYPE_ERROR |
                            CELL_MSGDIALOG_TYPE_BUTTON_TYPE_OK),
        (const char*)(uintptr_t)ea, callback, userdata, extParam);
}
""",
            ),
        ),
    ),
)

NPTROPHY_FILE_OVERLAYS = (
    FileOverlay(
        path="libs/network/sceNpTrophy.c",
        base_sha256="fefdd352e21ff6d5e7a7e7a06717afb2fa9eceb854531edba04ac7f109fc9a12",
        patched_sha256="c0a54e89a1430a075db647dd005554f208a3523b0e85702f8d81f2f7596685d1",
        replacements=(
            (
            r"""typedef struct {
    int in_use;
} TrophyHandle;

""",
            r"""typedef struct {
    int in_use;
    int is_aborted;   /* RPCS3 trophy_handle_t: once aborted it is dead */
} TrophyHandle;

""",
            ),
            (
            r"""        !s_handles[handle].in_use)
        return SCE_NP_TROPHY_ERROR_INVALID_HANDLE;

    if (s_contexts[context].registered)
""",
            r"""        !s_handles[handle].in_use)
        return SCE_NP_TROPHY_ERROR_INVALID_HANDLE;
    /* RPCS3 @6868dfc2: an aborted handle cannot be used anymore. */
    if (s_handles[handle].is_aborted)
        return SCE_NP_TROPHY_ERROR_ABORT;

    if (s_contexts[context].registered)
""",
            ),
            (
            r"""           context, pct);
    return CELL_OK;
}
""",
            r"""           context, pct);
    return CELL_OK;
}

/* ---------------------------------------------------------------------------
 * sceNpTrophyAbortHandle (RPCS3 Modules/sceNpTrophy.cpp @6868dfc2)
 * -----------------------------------------------------------------------*/

/* RPCS3: a handle outside the firmware id range (1..4 here) is rejected with
 * INVALID_ARGUMENT before anything else; an in-range id with no live handle
 * is unknown; otherwise the handle is marked aborted ("once it is aborted it
 * cannot be used anymore").  The pinned header numbers trophy errors from the
 * official SDK block (0x805516xx) and has no UNKNOWN_HANDLE entry, so the
 * unknown case reports the module's existing INVALID_HANDLE convention rather
 * than RPCS3's internal 0x80022911 numbering; the init check stays out, as in
 * RPCS3, where it is commented out pending verification. */
s32 sceNpTrophyAbortHandle(SceNpTrophyHandle handle)
{
    printf("[sceNpTrophy] AbortHandle(handle=%d)\n", handle);
    if (handle <= 0 || handle > SCE_NP_TROPHY_MAX_HANDLES)
        return SCE_NP_TROPHY_ERROR_INVALID_ARGUMENT;
    if (!s_handles[handle].in_use)
        return SCE_NP_TROPHY_ERROR_INVALID_HANDLE;
    s_handles[handle].is_aborted = 1;
    return CELL_OK;
}
""",
            ),
        ),
    ),
)


OVERLAY_SPECS = (
    OverlaySpec(
        name="cellPamf",
        overlays=HLE_FILE_OVERLAYS,
        fixture="tools/fixtures/test_cell_pamf_type_index.c",
        source_define="CELL_PAMF_SOURCE",
        source_path="libs/codec/cellPamf.c",
        module="cellPamf",
        registrations=((PAMF_NID, PAMF_SYMBOL),),
    ),
    OverlaySpec(
        name="cellL10n",
        overlays=L10N_FILE_OVERLAYS,
        fixture="tools/fixtures/test_cell_l10n_trio.c",
        source_define="CELL_L10N_SOURCE",
        source_path="libs/font/cellL10n.c",
        module="cellL10n",
        registrations=(
            (L10N_UCS2STOUTF8S_NID, L10N_UCS2STOUTF8S),
            (L10N_CONVERT_STR_NID, L10N_CONVERT_STR),
            (L10N_GET_CONVERTER_NID, L10N_GET_CONVERTER),
        ),
    ),
    OverlaySpec(
        name="cellSail",
        overlays=CELLSAIL_FILE_OVERLAYS,
        fixture="tools/fixtures/test_cell_sail_core.c",
        source_define="CELL_SAIL_SOURCE",
        source_path="libs/codec/cellSail.c",
        module="cellSail",
        registrations=(
            ("0247C69E", "cellSailGraphicsAdapterGetFrame"),
            ("0D0C2F0C", "cellSailDescriptorSetEs"),
            ("17932B26", "cellSailPlayerInitialize"),
            ("1872331B", "cellSailGraphicsAdapterPtsToTimePosition"),
            ("18B4629D", "cellSailPlayerFinalize"),
            ("3A2D806C", "cellSailFutureGet"),
            ("44A20E79", "cellSailGraphicsAdapterUpdateAvSync"),
            ("47632810", "cellSailPlayerReplaceEventHandler"),
            ("4AE979DF", "cellSailSoundAdapterPtsToTimePosition"),
            ("4CC54F8E", "cellSailFutureInitialize"),
            ("5783A454", "cellSailMp4MovieGetMovieInfo"),
            ("752F8585", "cellSailPlayerGetDescriptorCount"),
            ("76488BB1", "cellSailGraphicsAdapterFinalize"),
            ("7EB8D6B5", "cellSailSoundAdapterGetFrame"),
            ("9553AF65", "cellSailFutureFinalize"),
            ("A37FED15", "cellSailFutureSet"),
            ("C044FAB1", "cellSailDescriptorOpen"),
            ("C2D90EC9", "cellSailMp4MovieGetTrackByTypeAndIndex"),
            ("D1462438", "cellSailSoundAdapterFinalize"),
            ("D1D55A90", "cellSailPlayerSetPaused"),
            ("DDEBD2A5", "cellSailAviMovieGetStreamByTypeAndIndex"),
            ("EEC22809", "cellSailSoundAdapterUpdateAvSync"),
            ("F25F197D", "cellSailSoundAdapterGetFormat"),
            ("FFD58AA4", "cellSailGraphicsAdapterGetFormat"),
        ),
    ),
    OverlaySpec(
        name="cellResc",
        overlays=CELLRESC_FILE_OVERLAYS,
        fixture="tools/fixtures/test_cell_resc_setwaitflip.c",
        source_define="CELL_RESC_SOURCE",
        source_path="libs/video/cellResc.c",
        module="cellResc",
        registrations=(("0D3C22CE", "cellRescSetWaitFlip"),),
    ),
    OverlaySpec(
        name="cellGcmSys",
        overlays=CELLGCM_FILE_OVERLAYS,
        fixture="tools/fixtures/test_cell_gcm_func15.c",
        source_define="CELL_GCMSYS_SOURCE",
        source_path="libs/video/cellGcmSys.c",
        module="cellGcmSys",
        registrations=(("3A33C1FD", "_cellGcmFunc15"),),
    ),
    OverlaySpec(
        name="cellSaveData",
        overlays=SAVEDATA_FILE_OVERLAYS,
        fixture="tools/fixtures/test_cell_savedata_list_auto.c",
        source_define="CELL_SAVEDATA_SOURCE",
        source_path="libs/system/cellSaveData.c",
        module="cellSaveData",
        registrations=(("4DD03A4E", "cellSaveDataListAutoSave"),),
    ),
    OverlaySpec(
        name="sysPrxForUser",
        overlays=SYSPRX_FILE_OVERLAYS,
        fixture="tools/fixtures/test_sysprx_atexit_libreg.c",
        source_define="CELL_SYSPRX_SOURCE",
        source_path="libs/system/sysPrxForUser.c",
        module="sysPrxForUser",
        registrations=(
            ("2C847572", "_sys_process_atexitspawn"),
            ("96328741", "_sys_process_at_Exitspawn"),
            ("42B23552", "sys_prx_register_library"),
        ),
    ),    OverlaySpec(
        name="cellMsgDialog",
        overlays=MSGDIALOG_FILE_OVERLAYS,
        fixture="tools/fixtures/test_cell_msgdialog_open_error_code.c",
        source_define="CELL_MSGDIALOG_SOURCE",
        source_path="libs/system/cellMsgDialog.c",
        module="cellMsgDialog",
        registrations=(("3E22CB4B", "cellMsgDialogOpenErrorCode"),),
    ),
    OverlaySpec(
        name="sceNpTrophy",
        overlays=NPTROPHY_FILE_OVERLAYS,
        fixture="tools/fixtures/test_sce_np_trophy_abort.c",
        source_define="CELL_NPTROPHY_SOURCE",
        source_path="libs/network/sceNpTrophy.c",
        module="sceNpTrophy",
        registrations=(("48BD97C7", "sceNpTrophyAbortHandle"),),
    ),
)

# Every NID whose guest behavior and generated registration the verifier has
# proven.  The recompile inventory counts exactly these as resolved handlers.
HLE_OVERLAY_NIDS = frozenset(
    nid for spec in OVERLAY_SPECS for nid, _symbol in spec.registrations
)

# ---------------------------------------------------------------------------
# The Android runtime SDK's overlay set (the soyjxck fork @7c346c0a, checked
# out beside the lift pin and compiled by android/build_so.sh).  The same
# title-required handler code the NID overlays add to the lift pin's sources
# must also be in the runtime the NDK build compiles: the generated
# ppu_hle_nids.cpp (from the Stage 2 artifact) registers those handlers.
# The fork's copies differ from the pin's (438 commits), so this set carries
# the fork's own content hashes -- same replacement pairs, re-hashed
# fail-closed.  Entries the fork absorbed outright are NOT re-patched:
# sceNpTrophy.c already carries the whole AbortHandle firmware surface
# (TrophyHandle.aborted, sceNpTrophyAbortHandle, the aborted-context
# refusal), and gen_hle_nids.py/ppu_lifter.py are lift-side tools the NDK
# build never compiles.
# ---------------------------------------------------------------------------
RUNTIME_SDK_SHA256 = {
    "libs/codec/cellPamf.h":
        ("afb0ef97e1af921dcd3a5e6978ef32b56f8c665bd613783c8441f4a23ae9e51c",
         "11c9d634b9cd989984d872448d8757a7c29d7b294cff8bb3aa908da318c20e84"),
    "libs/codec/cellPamf.c":
        ("f06b2b7c27324be6b8513bd90fb5cebc328079f626a58058857d106bc0c17261",
         "2d4f19fbc581b995fb9e0950ed3ca820de02a255d29698070672cd8952bf93f4"),
    "libs/font/cellL10n.h":
        ("cb1c0a26c10f4cdb1375ea467d22023716760b0f2a4926332923fa07b40be65e",
         "e18145b4b97a8771d7eab1c22ebc8ceaaa87ac87097ede60fd5aaca8149b06f3"),
    "libs/font/cellL10n.c":
        ("d24948d079a7bef73acd467ec28f285a639588da9c755219e7d728bd6fb11edc",
         "686266223a09c9d78ee2dd5ce51ae6b402dec5f755f38581eea697417f5d11e6"),
    "libs/codec/cellSail.c":
        ("d2c091d2169895defcfe92e087ac0c3c4cb4ec8bde8d1aea26d5199edff870b1",
         "b471a1b0ed15019f0d32a1a261b4c8b92767d41fc6f93de43d483d451b85e853"),
    "libs/video/cellResc.c":
        ("0d35bc91090d6b8dd5765c9fced4e5a2252f92e4d081a36aa99c065ac1096c93",
         "5426ea2a9dd8b2d9ba06c0a8d91541d4c482ff7845e5985246294c7930daa91c"),
    "libs/video/cellGcmSys.c":
        ("4db4797c050142452dad43bcf27dc951ed1d79288c3f6eccc99e5e5b3b88da89",
         "2aee528498ebee1a208f1412b149fd0291001b0b67b20feba5a7e6385fe2ba4a"),
    "libs/system/cellSaveData.c":
        ("47156d0cdf95b027116480f73632219cf3045908a69b2fc2e91f549698303b31",
         "14eab65ab35532f6349bfaa89c5bf83c739953103a491f5a51f8cd78457fd315"),
    "libs/system/sysPrxForUser.c":
        ("463546f9b063be0e7cf59d3987d984f6fa25fc75c6c2c403839d4e03cae30ae7",
         "fd8c1ed1acdbebd7b1ee02ccf9e7ed4a8ce873474cb5fd8d57ae57121036aa6b"),
    "runtime/ppu/ppu_sysprx.cpp":
        ("1fc6b94928e73f9af6ac2d648b256eb28f2ee6133573373e36d3079a047df5c2",
         "6684290d106ae33200f7b9766a3797be1cdb9b593fe6f6ec726f87eb6aacbfe6"),
    "libs/system/cellMsgDialog.c":
        ("da3b51c997b619bfeee5d63b742a3f2a401e55842c42d4399bbc169d49298fe6",
         "91981766f3ce5307e3d33c786894e2e60edf41bc2c8259a51cf21ed745ef8d4c"),
}

RUNTIME_FILE_OVERLAYS = tuple(
    FileOverlay(path=overlay.path,
                base_sha256=RUNTIME_SDK_SHA256[overlay.path][0],
                patched_sha256=RUNTIME_SDK_SHA256[overlay.path][1],
                replacements=overlay.replacements)
    for _spec in OVERLAY_SPECS
    for overlay in _spec.overlays
    if overlay.path in RUNTIME_SDK_SHA256
)

# The fork replaced the pin's cellOvis (an invented API: Init/Term/Create/
# Destroy/Invalidate over a fake handle) with the real libovis one -- and the
# certified Stage 2 table registers the firmware-shaped imports the pin's
# stub answered. The compat pair below appends that exact stub surface beside
# the real API (verified against the fork's headers: gcc -fsyntax-only clean;
# the HLE dispatcher passes pointer arguments through as raw guest EAs, so
# the pin's (u32)(uintptr_t) handle write lands on the same guest word).
RUNTIME_COMPAT_FILE_OVERLAYS = (
    FileOverlay(
        path="libs/misc/cellOvis.h",
        base_sha256="70c38cf689d3aa621dfc9e8c93e0159a383a176d5584101769f26b45d6857bb7",
        patched_sha256="690d802ca9d83e9626597b31d1b6db339670f6eec5e251fd62abbd4e00b80d29",
        replacements=(
            (
"""/* Functions -- the real libovis signatures. Note GetOverlayTableSize RETURNS
""",
"""/* The title's HLE table (the Stage 2 artifact) registers the firmware-shaped
 * overlay surface below: CellOvisHandle and the init/create/destroy calls it
 * imports. This build keeps the real libovis API above and answers those
 * calls exactly as the certified pin's stub did (cellOvis.c, tail). */
typedef u32 CellOvisHandle;

#define CELL_OVIS_ERROR_NOT_INITIALIZED     0x80410701
#define CELL_OVIS_ERROR_ALREADY_INITIALIZED 0x80410702
#define CELL_OVIS_ERROR_INVALID_ARGUMENT    0x80410703

/* Functions -- the real libovis signatures. Note GetOverlayTableSize RETURNS
""",
            ),
        ),
    ),
    FileOverlay(
        path="libs/misc/cellOvis.c",
        base_sha256="ffe8a43e3ad10c446332c2d487b86a7b750ad2ba51e7c25997bf4e99dc3099c9",
        patched_sha256="732bb26fedc686bd526fb3185d821361db2abca7911d317da3ce436149b6907c",
        replacements=(
            (
"""void cellOvisInvalidateOverlappedSegments(u32 r, u32 num)
{
    (void)r; (void)num;
}
""",
"void cellOvisInvalidateOverlappedSegments(u32 r, u32 num)\n{\n    (void)r; (void)num;\n}\n\n/* ---------------------------------------------------------------------------\n * The firmware-shaped calls the title's HLE table registers: the certified\n * pin's stub surface, answered exactly as it answered them. The fork\n * replaced the pin's invented API with the real libovis one above (the\n * firmware has no init and GetOverlayTableSize RETURNS the size), but the\n * generated ppu_hle_nids.cpp still registers the firmware-shaped imports,\n * so they are defined here beside the real ones. The HLE dispatcher hands\n * pointer arguments through as the raw guest EAs, so the pin's\n * (u32)(uintptr_t) handle write lands on the same guest word here.\n * -------------------------------------------------------------------------*/\n#include \"../../runtime/ppu/ppu_memory.h\"   /* vm_write32: guest EA -> host */\n\nstatic int s_ovis_initialized = 0;\nstatic u32 s_ovis_next_handle = 1;\n\ns32 cellOvisInit(void)\n{\n    printf(\"[cellOvis] Init()\\n\");\n    if (s_ovis_initialized)\n        return (s32)CELL_OVIS_ERROR_ALREADY_INITIALIZED;\n    s_ovis_initialized = 1;\n    s_ovis_next_handle = 1;\n    return CELL_OK;\n}\n\ns32 cellOvisTerm(void)\n{\n    printf(\"[cellOvis] Term()\\n\");\n    s_ovis_initialized = 0;\n    return CELL_OK;\n}\n\ns32 cellOvisCreateOverlay(const void* table, u32 tableSize, CellOvisHandle* handle)\n{\n    (void)table; (void)tableSize;\n    if (!s_ovis_initialized) return (s32)CELL_OVIS_ERROR_NOT_INITIALIZED;\n    if (!handle) return (s32)CELL_OVIS_ERROR_INVALID_ARGUMENT;\n    vm_write32((u32)(uintptr_t)handle, s_ovis_next_handle++);\n    return CELL_OK;\n}\n\ns32 cellOvisDestroyOverlay(CellOvisHandle handle)\n{\n    (void)handle;\n    if (!s_ovis_initialized) return (s32)CELL_OVIS_ERROR_NOT_INITIALIZED;\n    return CELL_OK;\n}\n\ns32 cellOvisInvalidateOverlay(CellOvisHandle handle)\n{\n    (void)handle;\n    if (!s_ovis_initialized) return (s32)CELL_OVIS_ERROR_NOT_INITIALIZED;\n    return CELL_OK;\n}\n",
            ),
        ),
    ),
)

# ---------------------------------------------------------------------------
# ---------------------------------------------------------------------------
# cellSysutil delivery logging (ф17з.17-20): every queued sysutil event
# delivery is logged ("deliver status=... -> opd=...") so a device log
# (last_run_err.txt / ia3-diag.zip) and the CI events filter show exactly
# what the title's event dispatcher (OPD 0x6FFD08) receives.
#
# History (do not re-try): synthesized boot events were WRONG for this
# title. The launcher gate (obj+0xC) is set only by the game's own
# func_004B1588 (OPD 0x6FFD10) callback; the dispatcher's jump table
# (inline at 0x4B1404) maps 0x101 -> gate+quit (REQUEST_EXITGAME -- the
# title shuts down cleanly, run 50813744397), 0x121/0x122 -> the overlay
# flag byte 0x74, 0x131/0x132 -> the menu flag byte 0x75 (runs 50669541438
# / 50783523370: those pairs pumped 78k times and CreateDescriptor stayed
# 0). Log only.
# ---------------------------------------------------------------------------

SYSUTIL_BOOT_EVENTS_FILE_OVERLAY = FileOverlay(
    path="libs/system/cellSysutil.c",
    base_sha256="d79a7bb78bd25eaa83f9a2a0505f9dbce5d3e0363efc93e91e24afe260426d31",
    patched_sha256="c9224f082a224d026ca4f46d6a2a886b1180ac5193ea7765df03ea1c969bfbd8",
    replacements=(
        (
            '''s32 cellSysutilRegisterCallback(s32 slot, CellSysutilCallback func, void* userdata)
{''',
            '''/* Diagnostics (ф17з.17-20): every queued sysutil event delivery is logged so
 * a device/CI log shows exactly what the title's event dispatcher receives.
 * Synthesized boot events were tried here (0x121/0x122 pairs, then 0x101) and
 * BOTH were wrong for this title: the launcher gate (obj+0xC) is set only by
 * the game's own func_004B1588 (OPD 0x6FFD10) callback, while 0x101 is
 * REQUEST_EXITGAME and makes the title shut down. No synthesis: log only. */

s32 cellSysutilRegisterCallback(s32 slot, CellSysutilCallback func, void* userdata)
{''',
        ),
        (
            r'''        if (g_ps3_guest_caller) {
            g_ps3_guest_caller(s_callbacks[e.slot].guest_opd,
                               (uint64_t)e.status,
                               (uint64_t)e.param,
                               (uint64_t)s_callbacks[e.slot].userdata,
                               0, 0, 0, 0, 0);
        }
    }
    return CELL_OK;
}''',
            r'''        if (g_ps3_guest_caller) {
            printf("[cellSysutil] deliver status=0x%X param=0x%llX -> opd=0x%08X\n",
                   (unsigned)e.status, (unsigned long long)e.param,
                   s_callbacks[e.slot].guest_opd);
            g_ps3_guest_caller(s_callbacks[e.slot].guest_opd,
                               (uint64_t)e.status,
                               (uint64_t)e.param,
                               (uint64_t)s_callbacks[e.slot].userdata,
                               0, 0, 0, 0, 0);
        }
    }
    return CELL_OK;
}''',
        ),
    ),
)

# Android pre-rotation of the Vulkan present (verified on TECNO Spark Go 1,
# Mali-G57): an Android landscape window reports currentTransform
# ROTATE_90/270, but the fork's vk_record_window_blit drew the guest frame
# upright into the swapchain image -- the compositor rotated the content
# again and the whole game showed up sideways. The overlay records the
# surface transform at swapchain creation, falls back to IDENTITY when a
# driver reports a landscape extent it cannot pre-rotate into, and encodes
# the pre-rotation in the present blit's dst rectangle. PS3RECOMP_VK_ROT
# overrides the auto choice if a driver disagrees.
# ---------------------------------------------------------------------------

VK_ROTATION_FILE_OVERLAY = FileOverlay(
    path="libs/video/rsx_vulkan_backend.c",
    base_sha256="eafe295943bcd21f4ee00f4159edac84d1f3b727816d1e17452909e3f8bb8223",
    patched_sha256="c11c8e3ec4b71bc153cc389b94f500b8fff862bc2dc420ad7c48013a2e77c433",
    compile=False,   # needs <vulkan/vulkan.h>: no toolchain-free runner has it; the NDK build is the compile gate
    replacements=(
        (
         r"""static void vk_dump_ppm(const unsigned char* rgba)
{
    FILE* f = fopen(s_vk.dump_path, "wb");
    if (!f) { VK_LOG("cannot open %s for the frame dump\n", s_vk.dump_path); return; }
    fprintf(f, "P6\n%u %u\n255\n", s_vk.width, s_vk.height);
    for (size_t i = 0; i < (size_t)s_vk.width * s_vk.height; i++)
        fwrite(rgba + i * 4, 1, 3, f);
    fclose(f);
}
""",
         r"""static void vk_dump_ppm(const unsigned char* rgba)
{
    FILE* f = fopen(s_vk.dump_path, "wb");
    if (!f) { VK_LOG("cannot open %s for the frame dump\n", s_vk.dump_path); return; }
    fprintf(f, "P6\n%u %u\n255\n", s_vk.width, s_vk.height);
    for (size_t i = 0; i < (size_t)s_vk.width * s_vk.height; i++)
        fwrite(rgba + i * 4, 1, 3, f);
    fclose(f);
    /* ф17z.7: чексумма кадра — развести "дамп врёт" vs "рендер чёрный". */
    { size_t nz = 0; unsigned sum = 0;
      size_t n = (size_t)s_vk.width * s_vk.height;
      for (size_t i = 0; i < n; i++) {
          unsigned r = rgba[i*4], g = rgba[i*4+1], b = rgba[i*4+2];
          if (r | g | b) nz++;
          sum = sum * 31u + r * 7u + g * 13u + b * 17u;
      }
      size_t c = ((size_t)(s_vk.height / 2) * s_vk.width + s_vk.width / 2) * 4;
      printf("[vk-dump] frame %ux%u nonzero=%zu center=%02x%02x%02x sum=%08x\n",
             s_vk.width, s_vk.height, nz, rgba[c], rgba[c+1], rgba[c+2], sum);
      fflush(stdout); }
}
""",
        ),
        (
         """    VkExtent2D       sc_extent;
""",
         """    VkExtent2D       sc_extent;
    /* Android pre-rotation: the panel's natural orientation is portrait, so a
     * landscape window reports currentTransform ROTATE_90/270 and the app must
     * draw pre-rotated into the swapchain image -- or the compositor rotates
     * the un-rotated content again and the frame shows up sideways. 0 = none. */
    int              sc_rot;
""",
        ),
        (
         """    if (!ext.width || !ext.height) return 1;   /* minimized: no drawable area, try again once it is shown */
""",
         """    if (!ext.width || !ext.height) return 1;   /* minimized: no drawable area, try again once it is shown */

    /* Pre-rotation (see sc_rot): with currentTransform ROTATE_90/270 the app
     * draws pre-rotated content into the naturally-portrait buffer. That needs
     * the extent in the panel's natural orientation -- taller than wide for a
     * landscape title. A driver reporting a landscape extent with a 90/270
     * transform cannot hold pre-rotated landscape content: present unrotated
     * (IDENTITY) and let the compositor do the rotation instead.
     * PS3RECOMP_VK_ROT=90|270|180 forces a direction if a driver disagrees. */
    u32 rot = 0;
    if (caps.currentTransform == VK_SURFACE_TRANSFORM_ROTATE_90_BIT_KHR) rot = 90;
    if (caps.currentTransform == VK_SURFACE_TRANSFORM_ROTATE_270_BIT_KHR) rot = 270;
    { const char* rotv = getenv("PS3RECOMP_VK_ROT");
      if (rotv && *rotv) { int f = atoi(rotv); rot = (f == 90 || f == 180 || f == 270) ? (u32)f : 0; } }
    if ((rot == 90 || rot == 270) && ext.width > ext.height) rot = 0;
    VkSurfaceTransformFlagBitsKHR pre = rot ? caps.currentTransform
                                            : VK_SURFACE_TRANSFORM_IDENTITY_BIT_KHR;
""",
        ),
        (
         """.preTransform = caps.currentTransform, .compositeAlpha = alpha,""",
         """.preTransform = pre, .compositeAlpha = alpha,""",
        ),
        (
         """    s_vk.sc_extent = ext;
    s_vk.sc_count = n;
    VK_LOG("window swapchain %ux%u, %u images, format %d\\n", ext.width, ext.height, n, (int)fmt.format);
""",
         """    s_vk.sc_extent = ext;
    s_vk.sc_rot = (int)rot;
    s_vk.sc_count = n;
    VK_LOG("window swapchain %ux%u, %u images, format %d, pre-rot %u (transform %d)\\n",
           ext.width, ext.height, n, (int)fmt.format, rot, (int)caps.currentTransform);
""",
        ),
        (
         """static vk_rect vk_window_fit(void)
{
    const u32 dw = s_vk.sc_extent.width, dh = s_vk.sc_extent.height;
""",
         """static vk_rect vk_window_fit_in(u32 dw, u32 dh)
{
""",
        ),
        (
         """    return r;
}

/* Record the blit of the offscreen target into swapchain image `idx`""",
         """    return r;
}

static vk_rect vk_window_fit(void)
{
    return vk_window_fit_in(s_vk.sc_extent.width, s_vk.sc_extent.height);
}

/* Record the blit of the offscreen target into swapchain image `idx`""",
        ),
        (
         """    const vk_rect fit = vk_window_fit();
    if (fit.w != s_vk.sc_extent.width || fit.h != s_vk.sc_extent.height) {
        /* The bars. The clear and the blit write disjoint pixels, so they need no barrier between them. */
        static const VkClearColorValue black = { { 0.0f, 0.0f, 0.0f, 1.0f } };
        pvkCmdClearColorImage(cb, s_vk.sc_images[idx], VK_IMAGE_LAYOUT_TRANSFER_DST_OPTIMAL, &black, 1,
                              &b.subresourceRange);
    }
    VkImageBlit blit = {
        .srcSubresource = { VK_IMAGE_ASPECT_COLOR_BIT, 0, 0, 1 },
        .srcOffsets = { { 0, 0, 0 }, { (int32_t)s_vk.width, (int32_t)s_vk.height, 1 } },
        .dstSubresource = { VK_IMAGE_ASPECT_COLOR_BIT, 0, 0, 1 },
        .dstOffsets = { { (int32_t)fit.x, (int32_t)fit.y, 0 },
                        { (int32_t)(fit.x + fit.w), (int32_t)(fit.y + fit.h), 1 } },
    };
    pvkCmdBlitImage(cb, s_vk.color.img, VK_IMAGE_LAYOUT_GENERAL,
                    s_vk.sc_images[idx], VK_IMAGE_LAYOUT_TRANSFER_DST_OPTIMAL,
                    1, &blit, VK_FILTER_LINEAR);""",
         """    if (s_vk.sc_rot == 90 || s_vk.sc_rot == 180 || s_vk.sc_rot == 270) {
        /* Pre-rotated present: fit the frame into the upright canvas first
         * (a 90/270 buffer holds the panel's portrait orientation, so the
         * upright canvas is its width/height swapped), then map it into
         * buffer coordinates with the rotation baked into the blit's dst
         * rectangle: swapping the blit's axes turns the content 90 degrees
         * and running one dst axis against the src direction flips it. */
        const u32 bw = s_vk.sc_extent.width, bh = s_vk.sc_extent.height;
        const u32 uw = (s_vk.sc_rot == 90 || s_vk.sc_rot == 270) ? bh : bw;
        const u32 uh = (s_vk.sc_rot == 90 || s_vk.sc_rot == 270) ? bw : bh;
        const vk_rect fit = vk_window_fit_in(uw, uh);
        if (fit.w != uw || fit.h != uh) {
            /* The bars. The clear and the blit write disjoint pixels, so they need no barrier between them. */
            static const VkClearColorValue black = { { 0.0f, 0.0f, 0.0f, 1.0f } };
            pvkCmdClearColorImage(cb, s_vk.sc_images[idx], VK_IMAGE_LAYOUT_TRANSFER_DST_OPTIMAL, &black, 1,
                                  &b.subresourceRange);
        }
        VkImageBlit blit = {
            .srcSubresource = { VK_IMAGE_ASPECT_COLOR_BIT, 0, 0, 1 },
            .srcOffsets = { { 0, 0, 0 }, { (int32_t)s_vk.width, (int32_t)s_vk.height, 1 } },
            .dstSubresource = { VK_IMAGE_ASPECT_COLOR_BIT, 0, 0, 1 },
        };
        if (s_vk.sc_rot == 90) {
            /* clockwise: frame top-left -> buffer top-right -- the same turn
             * the engine path's present (VK_ENGINE_ROTATION_FILE_OVERLAY)
             * makes, so both Android paths agree */
            blit.dstOffsets[0].x = (int32_t)(bw - fit.y - fit.h);
            blit.dstOffsets[0].y = (int32_t)fit.x;
            blit.dstOffsets[1].x = (int32_t)(bw - fit.y);
            blit.dstOffsets[1].y = (int32_t)(fit.x + fit.w);
        } else if (s_vk.sc_rot == 270) {
            /* counter-clockwise: frame top-left -> buffer bottom-left */
            blit.dstOffsets[0].x = (int32_t)fit.y;
            blit.dstOffsets[0].y = (int32_t)(bh - fit.x);
            blit.dstOffsets[1].x = (int32_t)(fit.y + fit.h);
            blit.dstOffsets[1].y = (int32_t)(bh - fit.x - fit.w);
        } else {
            blit.dstOffsets[0].x = (int32_t)(bw - fit.x - fit.w);
            blit.dstOffsets[0].y = (int32_t)(bh - fit.y - fit.h);
            blit.dstOffsets[1].x = (int32_t)(bw - fit.x);
            blit.dstOffsets[1].y = (int32_t)(bh - fit.y);
        }
        pvkCmdBlitImage(cb, s_vk.color.img, VK_IMAGE_LAYOUT_GENERAL,
                        s_vk.sc_images[idx], VK_IMAGE_LAYOUT_TRANSFER_DST_OPTIMAL,
                        1, &blit, VK_FILTER_LINEAR);
    } else {
        const vk_rect fit = vk_window_fit();
        if (fit.w != s_vk.sc_extent.width || fit.h != s_vk.sc_extent.height) {
            /* The bars. The clear and the blit write disjoint pixels, so they need no barrier between them. */
            static const VkClearColorValue black = { { 0.0f, 0.0f, 0.0f, 1.0f } };
            pvkCmdClearColorImage(cb, s_vk.sc_images[idx], VK_IMAGE_LAYOUT_TRANSFER_DST_OPTIMAL, &black, 1,
                                  &b.subresourceRange);
        }
        VkImageBlit blit = {
            .srcSubresource = { VK_IMAGE_ASPECT_COLOR_BIT, 0, 0, 1 },
            .srcOffsets = { { 0, 0, 0 }, { (int32_t)s_vk.width, (int32_t)s_vk.height, 1 } },
            .dstSubresource = { VK_IMAGE_ASPECT_COLOR_BIT, 0, 0, 1 },
            .dstOffsets = { { (int32_t)fit.x, (int32_t)fit.y, 0 },
                            { (int32_t)(fit.x + fit.w), (int32_t)(fit.y + fit.h), 1 } },
        };
        pvkCmdBlitImage(cb, s_vk.color.img, VK_IMAGE_LAYOUT_GENERAL,
                        s_vk.sc_images[idx], VK_IMAGE_LAYOUT_TRANSFER_DST_OPTIMAL,
                        1, &blit, VK_FILTER_LINEAR);
    }""",
        ),
    ),
)

RUNTIME_COMPAT_FILE_OVERLAYS = (*RUNTIME_COMPAT_FILE_OVERLAYS,
                                VK_ROTATION_FILE_OVERLAY,
                                SYSUTIL_BOOT_EVENTS_FILE_OVERLAY)
# ---------------------------------------------------------------------------
# Android pre-rotation of the ENGINE's Vulkan present (the active Android
# path: PS3RECOMP_VULKAN_ENGINE_SDL -> rsx_vulkan_engine.c, which includes
# this file). An Android landscape window reports currentTransform
# ROTATE_90/270; drawing upright into the buffer shows the game sideways
# (verified on TECNO Spark Go 1, Mali-G57). The overlay decides the
# pre-rotation at swap-chain creation, lays the present out on the upright
# canvas and encodes the turn into the blit's destination rectangle,
# falling back to IDENTITY when a driver reports a landscape extent it
# cannot pre-rotate into. PS3RECOMP_VK_ROT=90|270|180 overrides.
# ---------------------------------------------------------------------------

# The engine present pre-rotation (see the note in the first pair) plus the
# driver pipeline cache wiring (init after the device, save at shutdown): one
# overlay per file, fail-closed on the fork's own content hashes.
VK_ENGINE_ROTATION_FILE_OVERLAY = FileOverlay(
    path="libs/video/rsx_vulkan_encode.inc",
    base_sha256="e8182f4fea7aac7373f7fe04c3d9f874aab73655f6563e708565efa2a763e8f2",
    patched_sha256="badecf556d2966040c0df93712ae21ae6f3b68d72b49a5ed561409c08ac3e6ec",
    compile=False,   # included by rsx_vulkan_engine.c (SDL3 + Vulkan headers); the NDK/host build is the compile gate
    replacements=(
        (
         """    ci.imageSharingMode = VK_SHARING_MODE_EXCLUSIVE;
    ci.preTransform = caps.currentTransform;
    ci.compositeAlpha = VK_COMPOSITE_ALPHA_OPAQUE_BIT_KHR;
""",
         """    ci.imageSharingMode = VK_SHARING_MODE_EXCLUSIVE;
    /* Android pre-rotation: a landscape window on a portrait panel reports
     * currentTransform ROTATE_90/270, and with that transform the compositor
     * rotates the buffer again before scanout. Drawing the frame upright into
     * the buffer therefore shows it sideways. Draw pre-rotated instead: the
     * blit's destination rectangle carries the rotation (see the present
     * below). A driver that reports a landscape extent together with a 90/270
     * transform cannot hold pre-rotated landscape content -- present upright
     * (IDENTITY) and let the compositor rotate. PS3RECOMP_VK_ROT=90|270|180
     * forces a direction when a driver disagrees with the auto choice. */
    { u32 rot = 0;
      const char* rotv = getenv("PS3RECOMP_VK_ROT");
      if (caps.currentTransform == VK_SURFACE_TRANSFORM_ROTATE_90_BIT_KHR) rot = 90;
      if (caps.currentTransform == VK_SURFACE_TRANSFORM_ROTATE_270_BIT_KHR) rot = 270;
      if (rotv && *rotv) { const int f = atoi(rotv); rot = (f == 90 || f == 180 || f == 270) ? (u32)f : 0;
                           s_rot_env = (f == 90 || f == 180 || f == 270) ? f : 0; }
      else s_rot_env = 0;
      /* NO landscape-extent fallback here (the B-005 root: the TECNO KL4
       * reports a landscape extent WITH ROTATE_90 and the old fallback chose
       * IDENTITY "for the compositor to rotate" -- the compositor's turn then
       * showed the frame sideways. The present now makes the turn itself
       * (the transpose pass), so the extent's shape no longer matters. */
      s_swap_rot = (int)rot;
      ci.preTransform = rot ? caps.currentTransform : VK_SURFACE_TRANSFORM_IDENTITY_BIT_KHR;
    }
    ci.compositeAlpha = VK_COMPOSITE_ALPHA_OPAQUE_BIT_KHR;
""",
        ),
        (
         """    s_swap_fmt = sf.format; s_swap_ext = caps.currentExtent;
    s_swap_n = 8;
""",
         """    s_swap_fmt = sf.format; s_swap_ext = caps.currentExtent;
    if (!s_headless)   /* every create: a recreated chain may report a different transform -- that is what a suddenly sideways frame needs named */
        fprintf(stderr, "[rsx engine/vulkan] swap chain %ux%u, pre-rot %d (surface transform %d)%s\\n",
                s_swap_ext.width, s_swap_ext.height, s_swap_rot, (int)caps.currentTransform,
                s_swap_rot ? "" : " -- the compositor rotates");
    s_swap_n = 8;
""",
        ),
        (
         """                float lvp[4]; int lrect[4];
                const int part = rsx_present_layout(src->w, src->h, s_swap_ext.width, s_swap_ext.height, lvp, lrect);
                u32 vw = (u32)(lvp[2] + 0.5f), vh = (u32)(lvp[3] + 0.5f);
                if (vw < 1) vw = 1;
                if (vh < 1) vh = 1;
                if (s_hdr_on && s_present_hdr_pso && vw <= 16384 && vh <= 16384) {
                    /* RSX_HDR: the HDR pass -- decoded, area-averaged, the
                     * highlights -- at that size in the swap chain's format,
                     * then the same blit. */
                    const u32 ho = eng_present_target_fmt(&s_hdr_obj, vw, vh, s_swap_fmt);
                    if (ho) {
                        const EngObj* pl = eng_obj(s_plane_obj);
                        const int hl = s_hdr_highlights && pl && s_plane_surface &&
                                       eng_owner(s_plane_surface) == src && pl->w == src->w && pl->h == src->h;
                        static int dbg = -1;   /* RSX_HDR_DEBUG=1: the plane shown (kPresentHdrHLSL) */
                        if (dbg < 0) { const char* e = getenv(\"RSX_HDR_DEBUG\"); dbg = e && *e && *e != '0'; }
                        const float k[8] = { s_hdr_white / 80.0f, s_hdr_peak / 80.0f, s_hdr_srgb ? 1.0f : 0.0f,
                                             hl ? (dbg ? 2.0f : 1.0f) : 0.0f, s_hdr_pq ? 1.0f : 0.0f, s_hdr_hue, 0.0f, 0.0f };
                        eng_helper_constants(k, 8);
                        if (hl) eng_helper_t1(s_plane_obj);
                        eng_present_pass(s_present_hdr_pso, shown, ho);
                        shown = ho;
                    }
                } else if (s_area_pso && vw <= 16384 && vh <= 16384 &&
                    (src->w > vw + vw / 4 || src->h > vh + vh / 4)) {
                    const u32 ar2 = eng_present_target(&s_area_obj, vw, vh);
                    if (ar2) { eng_present_pass(s_area_pso, shown, ar2); shown = ar2; }
                }
                if (shown != present_surface) src = eng_obj(shown);
                obj_layout(src, VK_IMAGE_LAYOUT_TRANSFER_SRC_OPTIMAL);
                VkImageLayout sl = VK_IMAGE_LAYOUT_UNDEFINED;
                img_layout(s_swap_img[img_index], &sl, VK_IMAGE_ASPECT_COLOR_BIT, VK_IMAGE_LAYOUT_TRANSFER_DST_OPTIMAL);
                bar_flush();
                if (part) {
                    const VkClearColorValue black = { { 0.0f, 0.0f, 0.0f, 1.0f } };
                    const VkImageSubresourceRange all = { VK_IMAGE_ASPECT_COLOR_BIT, 0, 1, 0, 1 };
                    vkCmdClearColorImage(s_cmd, s_swap_img[img_index], VK_IMAGE_LAYOUT_TRANSFER_DST_OPTIMAL, &black, 1, &all);
                }
                /* lrect, in the source's pixels */
                const float kx = (float)src->w / lvp[2], ky = (float)src->h / lvp[3];
                VkImageBlit bl = {0};
                bl.srcSubresource.aspectMask = bl.dstSubresource.aspectMask = VK_IMAGE_ASPECT_COLOR_BIT;
                bl.srcSubresource.layerCount = bl.dstSubresource.layerCount = 1;
                bl.srcOffsets[0].x = (int32_t)((lrect[0] - lvp[0]) * kx + 0.5f);
                bl.srcOffsets[0].y = (int32_t)((lrect[1] - lvp[1]) * ky + 0.5f);
                bl.srcOffsets[1].x = (int32_t)((lrect[0] + lrect[2] - lvp[0]) * kx + 0.5f);
                bl.srcOffsets[1].y = (int32_t)((lrect[1] + lrect[3] - lvp[1]) * ky + 0.5f);
                bl.srcOffsets[1].z = 1;
                bl.dstOffsets[0].x = lrect[0]; bl.dstOffsets[0].y = lrect[1];
                bl.dstOffsets[1].x = lrect[0] + lrect[2]; bl.dstOffsets[1].y = lrect[1] + lrect[3]; bl.dstOffsets[1].z = 1;
""",
         """                /* The driver cache file: written while the game runs, not
                 * only at shutdown -- a phone user swipes the app away and
                 * the shutdown path never comes. Every 10 s when new
                 * pipelines appeared; the create and the save share the
                 * cache lock. */
                { static double s_pso_last_save = 0.0;
                  if (s_pso_cache && s_pso_new > 0) {
                      const double now_ms = eng_now_ms();
                      if (now_ms - s_pso_last_save > 10000.0) {
                          s_pso_last_save = now_ms;
                          eng_pso_cache_save(1);
                      }
                  } }
                const u32 bw = s_swap_ext.width, bh = s_swap_ext.height;
                /* B-005 pre-rotation (the turn the compositor adds on a
                 * portrait panel): the frame lays out on the SCREEN -- the
                 * window the player sees. A 90/270 turn is made by the
                 * transpose pass, because vkCmdBlitImage cannot turn (its
                 * map is axis-aligned; the old dst-rectangle trick only
                 * squashed the frame), and the blit carries the turn's flip
                 * as its reversed source axis. */
                float lvp[4]; int lrect[4];
                const int part = rsx_present_layout(src->w, src->h, bw, bh, lvp, lrect);
                u32 vw = (u32)(lvp[2] + 0.5f), vh = (u32)(lvp[3] + 0.5f);
                if (vw < 1) vw = 1;
                if (vh < 1) vh = 1;
                if (s_hdr_on && s_present_hdr_pso && vw <= 16384 && vh <= 16384) {
                    /* RSX_HDR: the HDR pass -- decoded, area-averaged, the
                     * highlights -- at that size in the swap chain's format,
                     * then the same blit. */
                    const u32 ho = eng_present_target_fmt(&s_hdr_obj, vw, vh, s_swap_fmt);
                    if (ho) {
                        const EngObj* pl = eng_obj(s_plane_obj);
                        const int hl = s_hdr_highlights && pl && s_plane_surface &&
                                       eng_owner(s_plane_surface) == src && pl->w == src->w && pl->h == src->h;
                        static int dbg = -1;   /* RSX_HDR_DEBUG=1: the plane shown (kPresentHdrHLSL) */
                        if (dbg < 0) { const char* e = getenv(\"RSX_HDR_DEBUG\"); dbg = e && *e && *e != '0'; }
                        const float k[8] = { s_hdr_white / 80.0f, s_hdr_peak / 80.0f, s_hdr_srgb ? 1.0f : 0.0f,
                                             hl ? (dbg ? 2.0f : 1.0f) : 0.0f, s_hdr_pq ? 1.0f : 0.0f, s_hdr_hue, 0.0f, 0.0f };
                        eng_helper_constants(k, 8);
                        if (hl) eng_helper_t1(s_plane_obj);
                        eng_present_pass(s_present_hdr_pso, shown, ho);
                        shown = ho;
                    }
                } else if (s_area_pso && vw <= 16384 && vh <= 16384 &&
                    (src->w > vw + vw / 4 || src->h > vh + vh / 4)) {
                    const u32 ar2 = eng_present_target(&s_area_obj, vw, vh);
                    if (ar2) { eng_present_pass(s_area_pso, shown, ar2); shown = ar2; }
                }
                if (shown != present_surface) src = eng_obj(shown);
                /* the crop the layout shows, in the shown frame's pixels */
                const float kx = (float)src->w / lvp[2], ky = (float)src->h / lvp[3];
                const int cx0 = (int)((lrect[0] - lvp[0]) * kx + 0.5f);
                const int cy0 = (int)((lrect[1] - lvp[1]) * ky + 0.5f);
                const int cx1 = (int)((lrect[0] + lrect[2] - lvp[0]) * kx + 0.5f);
                const int cy1 = (int)((lrect[1] + lrect[3] - lvp[1]) * ky + 0.5f);
                if ((s_swap_rot == 90 || s_swap_rot == 270) && s_rot_pso) {
                    /* the turn: the shown frame transposed into a target of
                     * its own swapped size (the transpose shader samples at
                     * the swapped pixel), then the blit places it */
                    const u32 tp = eng_present_target(&s_rot_obj, src->h, src->w);
                    if (tp) {
                        eng_present_pass(s_rot_pso, shown, tp);
                        shown = tp;
                        src = eng_obj(tp);
                    }
                }
                obj_layout(src, VK_IMAGE_LAYOUT_TRANSFER_SRC_OPTIMAL);
                VkImageLayout sl = VK_IMAGE_LAYOUT_UNDEFINED;
                img_layout(s_swap_img[img_index], &sl, VK_IMAGE_ASPECT_COLOR_BIT, VK_IMAGE_LAYOUT_TRANSFER_DST_OPTIMAL);
                bar_flush();
                VkImageBlit bl = {0};
                bl.srcSubresource.aspectMask = bl.dstSubresource.aspectMask = VK_IMAGE_ASPECT_COLOR_BIT;
                bl.srcSubresource.layerCount = bl.dstSubresource.layerCount = 1;
                bl.srcOffsets[1].z = 1;
                bl.dstOffsets[1].z = 1;
                if (s_swap_rot == 90 || s_swap_rot == 270) {
                    /* The frame's screen fit -> the buffer rectangle whose
                     * image under the compositor's own turn is exactly that
                     * fit: the compositor maps the buffer's (x,y) to the
                     * screen's (y*bw/bh, (bw-1-x)*bh/bw) -- a turn with two
                     * stretches -- so the rectangle is the fit's transposed,
                     * re-stretched twin. */
                    int rx0 = (int)((float)(bh - lrect[1] - lrect[3]) * (float)bw / (float)bh + 0.5f);
                    int ry0 = (int)((float)lrect[0] * (float)bh / (float)bw + 0.5f);
                    int rw  = (int)((float)lrect[3] * (float)bw / (float)bh + 0.5f);
                    int rh  = (int)((float)lrect[2] * (float)bh / (float)bw + 0.5f);
                    if (rx0 < 0) rx0 = 0;
                    if (ry0 < 0) ry0 = 0;
                    if (rx0 + rw > (int)bw) rw = (int)bw - rx0;
                    if (ry0 + rh > (int)bh) rh = (int)bh - ry0;
                    if (rx0 || ry0 || rw != (int)bw || rh != (int)bh) {
                        const VkClearColorValue black = { { 0.0f, 0.0f, 0.0f, 1.0f } };
                        const VkImageSubresourceRange all = { VK_IMAGE_ASPECT_COLOR_BIT, 0, 1, 0, 1 };
                        vkCmdClearColorImage(s_cmd, s_swap_img[img_index], VK_IMAGE_LAYOUT_TRANSFER_DST_OPTIMAL, &black, 1, &all);
                    }
                    /* the crop in the transposed frame: the axes swap */
                    int tx0 = cy0, ty0 = cx0, tx1 = cy1, ty1 = cx1;
                    bl.srcOffsets[0].x = tx0; bl.srcOffsets[0].y = ty0;
                    bl.srcOffsets[1].x = tx1; bl.srcOffsets[1].y = ty1;
                    if (s_swap_rot == 90) {
                        /* clockwise: the turn's flip is the reversed x */
                        bl.srcOffsets[0].x = tx1; bl.srcOffsets[1].x = tx0;
                    } else {
                        /* counter-clockwise: the reversed y */
                        bl.srcOffsets[0].y = ty1; bl.srcOffsets[1].y = ty0;
                    }
                    bl.dstOffsets[0].x = rx0; bl.dstOffsets[0].y = ry0;
                    bl.dstOffsets[1].x = rx0 + rw; bl.dstOffsets[1].y = ry0 + rh;
                } else {
                    if (part) {
                        const VkClearColorValue black = { { 0.0f, 0.0f, 0.0f, 1.0f } };
                        const VkImageSubresourceRange all = { VK_IMAGE_ASPECT_COLOR_BIT, 0, 1, 0, 1 };
                        vkCmdClearColorImage(s_cmd, s_swap_img[img_index], VK_IMAGE_LAYOUT_TRANSFER_DST_OPTIMAL, &black, 1, &all);
                    }
                    bl.srcOffsets[0].x = cx0; bl.srcOffsets[0].y = cy0;
                    bl.srcOffsets[1].x = cx1; bl.srcOffsets[1].y = cy1;
                    bl.dstOffsets[0].x = lrect[0]; bl.dstOffsets[0].y = lrect[1];
                    bl.dstOffsets[1].x = lrect[0] + lrect[2]; bl.dstOffsets[1].y = lrect[1] + lrect[3];
                    if (s_swap_rot == 180) {
                        /* a half-turn: both source axes reversed */
                        bl.srcOffsets[0].x = cx1; bl.srcOffsets[1].x = cx0;
                        bl.srcOffsets[0].y = cy1; bl.srcOffsets[1].y = cy0;
                    }
                }
""",
        ),
        (
         """static const char kHelperCopyPS[] =
    \"Texture2D<float4> src : register(t0);\\n\"
    \"struct VSOut { float4 pos : SV_Position; float2 uv : TEXCOORD0; };\\n\"
    \"float4 main(VSOut i) : SV_Target { return src.Load(int3(i.pos.xy, 0)); }\\n\";
""",
         """static const char kHelperCopyPS[] =
    \"Texture2D<float4> src : register(t0);\\n\"
    \"struct VSOut { float4 pos : SV_Position; float2 uv : TEXCOORD0; };\\n\"
    \"float4 main(VSOut i) : SV_Target { return src.Load(int3(i.pos.xy, 0)); }\\n\";

/* The 90-degree turn the present needs on a portrait panel (B-005): the
 * frame sampled at the SWAPPED pixel -- vkCmdBlitImage cannot turn (its map
 * is axis-aligned), so the turn is made here, into a target of the frame's
 * own swapped size. The turn's mirror half is the blit's reversed axis. */
static const char kHelperTransposePS[] =
    \"Texture2D<float4> src : register(t0);\\n\"
    \"struct VSOut { float4 pos : SV_Position; float2 uv : TEXCOORD0; };\\n\"
    \"float4 main(VSOut i) : SV_Target { return src.Load(int3(i.pos.y, i.pos.x, 0)); }\\n\";
""",
        ),
        (
         """    s_helper_ps_copy = eng_module(kHelperCopyPS, RSX_SPV_STAGE_FRAGMENT, \"helper copy\");
""",
         """    s_helper_ps_copy = eng_module(kHelperCopyPS, RSX_SPV_STAGE_FRAGMENT, \"helper copy\");
    s_helper_ps_transpose = eng_module(kHelperTransposePS, RSX_SPV_STAGE_FRAGMENT, \"helper transpose\");
    s_rot_pso = eng_helper_pso(s_helper_ps_transpose, VK_FORMAT_R8G8B8A8_UNORM);
""",
        ),
        (
         """    if (s_display == od && s_win_w == ow && s_win_h == oh && s_vsync == ov && !hdr_new) return;""",
         """    { /* The panel's rotation row: PS3RECOMP_VK_ROT changed -- the swap chain
         * must be remade even though nothing else changed (the create below
         * re-reads the value and the present maps through the new turn). */
      const char* rotv = getenv("PS3RECOMP_VK_ROT");
      const int f = (rotv && *rotv) ? atoi(rotv) : 0;
      const int want = (f == 90 || f == 180 || f == 270) ? f : 0;
      if (want != s_rot_env) s_rot_env = want;
      else if (s_display == od && s_win_w == ow && s_win_h == oh && s_vsync == ov && !hdr_new) return;
    }""",
        ),
        (
         """        const VkResult pr = vkQueuePresentKHR(s_queue, &pi);
        if (pr == VK_ERROR_OUT_OF_DATE_KHR || pr == VK_SUBOPTIMAL_KHR) {
            vkDeviceWaitIdle(s_dev);
            eng_swapchain_create();
        }""",
         """        const VkResult pr = vkQueuePresentKHR(s_queue, &pi);
        if (pr == VK_ERROR_OUT_OF_DATE_KHR) {
            vkDeviceWaitIdle(s_dev);
            eng_swapchain_create();
        } else if (pr == VK_SUBOPTIMAL_KHR) {
            /* The presentation went through; the driver only prefers other
             * parameters, and the spec says the chain keeps presenting.
             * Recreating here remade the chain on most frames on Mali --
             * g10 counted 289 remakes inside a few hundred frames, each a
             * device wait that unpipelines everything -- so it is the next
             * true OUT_OF_DATE that remakes it instead. */
            static u32 sub_n;
            if (++sub_n % 60 == 1)
                fprintf(stderr, "[rsx engine/vulkan] present SUBOPTIMAL, chain kept (%u so far)\\n", sub_n);
        }""",
        ),
        (
         """    } else if (present_surface && !s_headless && s_swap) {
        vkDeviceWaitIdle(s_dev);
        eng_swapchain_create();
    }""",
         """    } else if (present_surface && !s_headless && s_swap) {
        static u32 acq_n;
        if (++acq_n % 60 == 1)
            fprintf(stderr, "[rsx engine/vulkan] acquire out of date, chain remade (%u so far)\\n", acq_n);
        vkDeviceWaitIdle(s_dev);
        eng_swapchain_create();
    }""",
        ),
        (
         """static int eng_swapchain_create(void);
static void eng_dump_frame(u32 surface);""",
         """/* The pre-rotation the current swap chain was created with (0 = none): the
 * present lays the frame on the upright canvas and encodes the turn into the
 * blit's destination rectangle (see eng_swapchain_create). This stands beside
 * the forward declaration, ABOVE eng_submit's use -- the definition of
 * eng_swapchain_create comes only after it. */
static int s_swap_rot;
static int s_rot_env;   /* the PS3RECOMP_VK_ROT value the current swap chain was created with (0 = auto) */
static VkShaderModule s_helper_ps_transpose;   /* the 90/270 turn (kHelperTransposePS) */
static VkPipeline s_rot_pso;
static u32 s_rot_obj;   /* the transposed target the turn draws into */
static int eng_swapchain_create(void);
static void eng_dump_frame(u32 surface);""",
        ),
        (
         """#define VK_LOAD_D(n) n = (PFN_##n)vkGetDeviceProcAddr(s_dev, #n);
    VK_DEVICE_FNS(VK_LOAD_D)
#undef VK_LOAD_D
    eng_stats_install();""",
         """#define VK_LOAD_D(n) n = (PFN_##n)vkGetDeviceProcAddr(s_dev, #n);
    VK_DEVICE_FNS(VK_LOAD_D)
#undef VK_LOAD_D
    eng_stats_install();
    /* The pipeline cache needs the loaded device functions, so it comes
     * here -- after VK_DEVICE_FNS(VK_LOAD_D) -- not right after
     * vkCreateDevice, where an earlier version of this overlay crashed
     * calling vkCreatePipelineCache through a NULL pointer. */
    eng_pso_cache_init();""",
        ),
        (
         """        memset(s_blk, 0, sizeof s_blk); s_nblk = 0;
        vkDestroyDevice(s_dev, NULL);""",
         """        memset(s_blk, 0, sizeof s_blk); s_nblk = 0;
        eng_pso_cache_save(1);
        if (s_pso_cache) { vkDestroyPipelineCache(s_dev, s_pso_cache, NULL); s_pso_cache = VK_NULL_HANDLE; }
        vkDestroyDevice(s_dev, NULL);""",
        ),
    ),
)

# The engine's driver pipeline cache (rsx_vulkan_engine.c): see the block
# comment in the replacement -- Mali/PowerVR recompile every pipeline each
# launch; demons-souls-recomp measured the fix's shape on Android (58 ms a
# pipeline -> 0.2 ms warm, 21 -> 0 hitches in a walk). Default on for
# __ANDROID__, RSX_VK_PIPELINE_CACHE=0 turns it off.
VK_ENGINE_PSOCACHE_FILE_OVERLAY = FileOverlay(
    path="libs/video/rsx_vulkan_engine.c",
    base_sha256="48b5dca38789d178d3c3a661c6cbbd8c71bc45b54c569cc55c8a0a6856a08c8c",
    patched_sha256="6244324e3a8bdd143bdc7344c9cfade6f810aa9773f384b9611a3e84c3b338fc",
    compile=False,   # compiled by the NDK/host build with SDL3 + Vulkan headers; CI compiles it too
    replacements=(
        (
         """    X(vkCreateGraphicsPipelines) X(vkDestroyPipeline) X(vkCreateQueryPool) X(vkDestroyQueryPool) \\
    X(vkCmdBeginRendering)""",
         """    X(vkCreateGraphicsPipelines) X(vkDestroyPipeline) X(vkCreateQueryPool) X(vkDestroyQueryPool) \\
    X(vkCreatePipelineCache) X(vkGetPipelineCacheData) X(vkDestroyPipelineCache) \\
    X(vkCmdBeginRendering)""",
        ),
        (
         """static VkDevice s_dev;
static VkQueue s_queue; static u32 s_qfam;""",
         """static VkDevice s_dev;
/* ---- the driver's pipeline cache (RSX_VK_PIPELINE_CACHE) ------------------ */
/* Mali, PowerVR and friends keep no disk cache of compiled pipelines: every
 * launch recompiled the same programs -- about 58 ms a pipeline, felt as
 * hitches while new scenes come up and seconds of warm-up CPU (the demons
 * souls port measured exactly this shape on Android; a cached pipeline
 * builds in 0.2 ms). The engine keeps its own VkPipelineCache: created at
 * device init from $PS3RECOMP_SPIRV_CACHE/vkpipelines.<vendor>-<device>-<dr
 * iver>.bin when the file's driver UUID matches, handed to every pipeline
 * build (the one vkCreateGraphicsPipelines call, serialised on the cache
 * lock because the warm-up threads build concurrently), and written back
 * atomically -- every 256 new pipelines, and once at shutdown. On by
 * default on Android; RSX_VK_PIPELINE_CACHE=0 turns it off. */
static VkPipelineCache s_pso_cache;
static long s_pso_new;
static char s_pso_cache_path[512];
#ifdef _WIN32
static SRWLOCK s_pso_lock = SRWLOCK_INIT;
#define PSO_LOCK()   AcquireSRWLockExclusive(&s_pso_lock)
#define PSO_UNLOCK() ReleaseSRWLockExclusive(&s_pso_lock)
#else
static pthread_mutex_t s_pso_lock = PTHREAD_MUTEX_INITIALIZER;
#define PSO_LOCK()   pthread_mutex_lock(&s_pso_lock)
#define PSO_UNLOCK() pthread_mutex_unlock(&s_pso_lock)
#endif

static void eng_pso_le32(u8* p, u32 v) { p[0] = (u8)v; p[1] = (u8)(v >> 8); p[2] = (u8)(v >> 16); p[3] = (u8)(v >> 24); }

/* A cache file only helps while its driver is the same one: the version-one
 * header carries vendor/device/UUID, and a mismatched seed is discarded. */
static void eng_pso_cache_path(void)
{
    const char* base = getenv("PS3RECOMP_SPIRV_CACHE");
    if (!base || !*base) return;
    snprintf(s_pso_cache_path, sizeof s_pso_cache_path,
             "%s/vkpipelines.%u-%u-%u.bin", base, s_props.vendorID, s_props.deviceID,
             s_props.driverVersion);
}

static void eng_pso_cache_init(void)
{
    int on = 0;
#ifdef __ANDROID__
    on = 1;
#endif
    const char* e = getenv("RSX_VK_PIPELINE_CACHE");
    if (e) on = e[0] == '1';
    if (!on || !s_dev) return;
    eng_pso_cache_path();
    if (!s_pso_cache_path[0]) return;
    u8* seed = NULL;
    size_t seed_n = 0;
    FILE* f = fopen(s_pso_cache_path, "rb");
    if (f) {
        fseek(f, 0, SEEK_END); const long n = ftell(f); fseek(f, 0, SEEK_SET);
        if (n >= 32 && n <= (64L << 20)) {
            seed = (u8*)malloc((size_t)n);
            if (seed && fread(seed, 1, (size_t)n, f) == (size_t)n) {
                u8 v[4], d[4];
                eng_pso_le32(v, s_props.vendorID); eng_pso_le32(d, s_props.deviceID);
                if (seed[4] != 1 ||                       /* headerVersion one */
                    memcmp(seed + 8,  v, 4) || memcmp(seed + 12, d, 4) ||
                    memcmp(seed + 16, s_props.pipelineCacheUUID, VK_UUID_SIZE)) seed_n = 0;
                else seed_n = (size_t)n;
            }
        }
        fclose(f);
    }
    VkPipelineCacheCreateInfo ci = { VK_STRUCTURE_TYPE_PIPELINE_CACHE_CREATE_INFO };
    ci.pInitialData = seed_n ? seed : NULL;
    ci.initialDataSize = seed_n;
    if (vkCreatePipelineCache(s_dev, &ci, NULL, &s_pso_cache) != VK_SUCCESS) {
        ci.pInitialData = NULL; ci.initialDataSize = 0;
        if (vkCreatePipelineCache(s_dev, &ci, NULL, &s_pso_cache) != VK_SUCCESS)
            s_pso_cache = VK_NULL_HANDLE;
    }
    free(seed);
    if (s_pso_cache)
        fprintf(stderr, "[rsx engine/vulkan] pipeline cache: %s (%u bytes seed)\\n",
                s_pso_cache_path, (unsigned)seed_n);
}

static void eng_pso_cache_save(int force)
{
    if (!s_pso_cache || !s_pso_cache_path[0]) return;
    if (!force && s_pso_new < 256) return;    /* not enough new to be worth a write */
    PSO_LOCK();
    const long new_now = s_pso_new;
    s_pso_new = 0;
    size_t n = 0;
    if (vkGetPipelineCacheData(s_dev, s_pso_cache, &n, NULL) == VK_SUCCESS && n >= 32) {
        void* blob = malloc(n);
        if (blob && vkGetPipelineCacheData(s_dev, s_pso_cache, &n, blob) == VK_SUCCESS && n >= 32) {
            char tmp[560];
            snprintf(tmp, sizeof tmp, "%s.tmp", s_pso_cache_path);
            FILE* f = fopen(tmp, "wb");
            if (f) {
                const size_t w = fwrite(blob, 1, n, f);
                fclose(f);
                if (w == n) {
#ifdef _WIN32
                    remove(s_pso_cache_path);   /* rename will not replace there */
#endif
                    if (rename(tmp, s_pso_cache_path) == 0)
                        fprintf(stderr, "[rsx engine/vulkan] pipeline cache saved (%u bytes, %ld new)\\n",
                                (unsigned)n, new_now);
                } else remove(tmp);
            }
        }
        free(blob);
    }
    PSO_UNLOCK();
}

static void eng_pso_cache_note_new(void)
{
    if (!s_pso_cache) return;
    s_pso_new++;
    if (s_pso_new >= 256) eng_pso_cache_save(1);
}
static VkQueue s_queue; static u32 s_qfam;
""",
        ),
        (
         """    VkPipeline pso = VK_NULL_HANDLE;
    const VkResult r = vkCreateGraphicsPipelines(s_dev, VK_NULL_HANDLE, 1, &gi, NULL, &pso);
    if (r != VK_SUCCESS) {
        static int n = 0;
        if (n < 16 && ++n) fprintf(stderr, "[rsx engine/vulkan] pipeline failed: %d\\n", (int)r);
        return VK_NULL_HANDLE;
    }
    return pso;""",
         """    VkPipeline pso = VK_NULL_HANDLE;
    /* The driver cache (see its note above), serialised with the save lock:
     * the warm-up threads build concurrently and a VkPipelineCache wants one
     * writer. */
    PSO_LOCK();
    const VkResult r = vkCreateGraphicsPipelines(s_dev, s_pso_cache, 1, &gi, NULL, &pso);
    PSO_UNLOCK();
    if (r != VK_SUCCESS) {
        static int n = 0;
        if (n < 16 && ++n) fprintf(stderr, "[rsx engine/vulkan] pipeline failed: %d\\n", (int)r);
        return VK_NULL_HANDLE;
    }
    eng_pso_cache_note_new();
    return pso;""",
        ),
    ),
)
RUNTIME_COMPAT_FILE_OVERLAYS = (*RUNTIME_COMPAT_FILE_OVERLAYS, VK_ENGINE_ROTATION_FILE_OVERLAY)
RUNTIME_COMPAT_FILE_OVERLAYS = (*RUNTIME_COMPAT_FILE_OVERLAYS, VK_ENGINE_PSOCACHE_FILE_OVERLAY)

AUDIO_QUEUE_FILE_OVERLAY = FileOverlay(
    path="libs/audio/cellAudio.c",
    base_sha256="58b026308ed925e5a7894387b2fc2accaf66dd5b48579509625db708b5db6f52",
    patched_sha256="bc0fd04791f88b2c237cd669fc81bf2e531b49ef18180c185e3d0b0eb3c8abf8",
    compile=False,   # compiled inside the runtime build; the sha check is the gate here
    replacements=(
        (
         """    int target = 8;
    { const char* e = getenv("AUDIO_QUEUE_BLOCKS"); if (e && atoi(e) > 0) target = atoi(e); }""",
         """    int target = 8;
    { const char* e = getenv("AUDIO_QUEUE_BLOCKS"); if (e && atoi(e) > 0) target = atoi(e); }
    /* PS3_AUDIO_BUF_MS is real on this path too: the queue depth in ms
     * (5.33 ms a block). The 8-block default ran dry on Android whenever
     * the guest hitched past ~43 ms -- g11 measured frame worsts at 110 ms
     * in game -- and that is heard as the frozen, crackling sound the
     * round-9 report names. 160 ms (30 blocks) swallows them. */
    { const char* e = getenv("PS3_AUDIO_BUF_MS"); const long ms = e ? atol(e) : 0;
      if (ms >= 20 && ms <= 500)
          target = (int)((long long)ms * CELL_AUDIO_SAMPLE_RATE / (1000ll * CELL_AUDIO_BLOCK_SAMPLES)); }""",
        ),
        (
         """    int rate_on = getenv("AUDIO_RATE") ? 1 : 0;""",
         """    int rate_on = getenv("AUDIO_RATE") ? 1 : 0;
    { const char* e = getenv("AUDIO_RATE");
      if (e && e[0] == '0') rate_on = 0;
#if defined(__ANDROID__)
      else if (!e) rate_on = 1;   /* the dry counter is how a device log proves the audio fix */
#endif
    }""",
        ),
        (
'    struct timespec r0 = t0; unsigned rn = 0, dry = 0;',
"    struct timespec r0 = t0; unsigned rn = 0, dry = 0;\n    /* g14 follow-up: the phone reports the sound dying completely after a\n     * while, yet the exported log ends healthy -- blocks/s exact, dry 0,\n     * the queue at its 160 ms target. Everything up to the SDL stream is\n     * alive; what stopped is the DEVICE taking from it. That happens when\n     * Android pauses the stream (the app lost focus for one of the\n     * reported millisecond screen flashes) or the AAudio device goes away\n     * and SDL's reopen lands paused: the queue sits full forever, nothing\n     * in the old code ever nudged it, and the phone stays silent. Track\n     * how long the device has taken nothing and kick it. */\n    int stall_ms = 0, stall_healed = 0;",
        ),
        (
'        } else if (audio_backend_room() >= 0) {   /* a device is open */\n            const u32 queued = audio_backend_queued_samples();\n            if (queued >= (u32)target * CELL_AUDIO_BLOCK_SAMPLES) { usleep(1000); continue; }\n            if (queued == 0 && blocks > (unsigned long long)target) dry++;',
'        } else if (audio_backend_room() >= 0) {   /* a device is open */\n            const u32 queued = audio_backend_queued_samples();\n            if (queued >= (u32)target * CELL_AUDIO_BLOCK_SAMPLES) {\n                stall_ms += 1;\n#if AUDIO_BACKEND_SDL\n                /* 1.5 s of a full queue: the system paused us -- resume.\n                 * 5 s and every 5 s after: the stream itself is rotten\n                 * (a dead AAudio device, a reopen that landed paused) --\n                 * build a fresh one, same format, resumed. Each step\n                 * logs, so the next device log names the exact sickness. */\n                if (stall_ms == 1500) {\n                    fprintf(stderr, "[audio-dev] output stalled %.1f s (queued %u, dev %u, paused %d) -- resume\\n",\n                            stall_ms / 1000.0, queued,\n                            SDL_GetAudioStreamDevice(s_sdl_audio_stream),\n                            s_sdl_audio_stream ? (int)SDL_AudioStreamDevicePaused(s_sdl_audio_stream) : -1);\n                    SDL_ResumeAudioStreamDevice(s_sdl_audio_stream);\n                    stall_healed = 1;\n                } else if (stall_ms >= 5000 && stall_ms % 5000 == 0) {\n                    fprintf(stderr, "[audio-dev] output still stalled %d ms -- rebuilding the stream\\n", stall_ms);\n                    SDL_DestroyAudioStream(s_sdl_audio_stream);\n                    s_sdl_audio_stream = NULL;\n                    if (audio_backend_init() != 0)\n                        fprintf(stderr, "[audio-dev] rebuild failed: %s\\n", SDL_GetError());\n                    stall_healed = 1;\n                }\n#endif\n                usleep(1000);\n                continue;\n            }\n#if AUDIO_BACKEND_SDL\n            if (stall_ms) {\n                if (stall_healed)\n                    fprintf(stderr, "[audio-dev] output recovered after %d ms (queued %u, dev %u, paused %d)\\n",\n                            stall_ms, queued, SDL_GetAudioStreamDevice(s_sdl_audio_stream),\n                            s_sdl_audio_stream ? (int)SDL_AudioStreamDevicePaused(s_sdl_audio_stream) : -1);\n                stall_ms = 0; stall_healed = 0;\n            }\n#endif\n            if (queued == 0 && blocks > (unsigned long long)target) dry++;',
        ),
        (
'        } else {\n            struct timespec now; clock_gettime(CLOCK_MONOTONIC, &now);',
'        } else {\n#if AUDIO_BACKEND_SDL\n            /* No device at all: a stream that failed to open or a rebuild\n             * that did. Keep mixing on the clock (the game runs) and try\n             * the stream again every 5 s instead of staying silent. */\n            { static int retry_ms = 0;\n              if (++retry_ms >= 5000) { retry_ms = 0;\n                  fprintf(stderr, "[audio-dev] no output device -- retrying the stream\\n");\n                  audio_backend_init(); } }\n#endif\n            struct timespec now; clock_gettime(CLOCK_MONOTONIC, &now);',
        ),
        (
'                fprintf(stderr, "[audio-rate] %.1f blocks/s (real time 187.5), queue ran dry %u times, queued %u samples\\n",\n                        rn / el, dry, audio_backend_queued_samples());',
'#if AUDIO_BACKEND_SDL\n                fprintf(stderr, "[audio-rate] %.1f blocks/s (real time 187.5), queue ran dry %u times, queued %u samples, dev %u paused %d\\n",\n                        rn / el, dry, audio_backend_queued_samples(),\n                        SDL_GetAudioStreamDevice(s_sdl_audio_stream),\n                        s_sdl_audio_stream ? (int)SDL_AudioStreamDevicePaused(s_sdl_audio_stream) : -1);\n#else\n                fprintf(stderr, "[audio-rate] %.1f blocks/s (real time 187.5), queue ran dry %u times, queued %u samples\\n",\n                        rn / el, dry, audio_backend_queued_samples());\n#endif',
        ),
        (
'static void audio_backend_wait(void) { SDL_Delay(1); }',
"static void audio_backend_wait(void) { SDL_Delay(1); }\n\n/* Test hook (audio_selftest / CI): the harness must pause the LOGICAL\n * device behind our stream the way Android's focus loss does -- physical\n * ids cannot be paused, and the stream is private. Returns the SDL3 audio\n * stream the SDL backend mixed into, or NULL (other backends). */\nvoid* cellAudio_test_stream(void)\n{\n#if AUDIO_BACKEND_SDL\n    return (void*)s_sdl_audio_stream;\n#else\n    return NULL;\n#endif\n}",
        ),
        (
'        { static int pk_on = -1; if (pk_on < 0) pk_on = getenv("AUDIO_PEAK") ? 1 : 0;\n          if (pk_on) {\n              const float pk = audio_mix_peak(); if (pk > peak) peak = pk;\n              if (++peak_blocks % 188 == 0) { fprintf(stderr, "[audio-peak] %lu s: peak %.4f\\n", peak_blocks / 188, peak); peak = 0.0f; }\n          } }',
'        { static int pk_on = -1;\n          if (pk_on < 0) { const char* e = getenv("AUDIO_PEAK"); if (e) pk_on = (e[0] == \'0\') ? 0 : 1;\n#if defined(__ANDROID__)\n            else pk_on = 1;   /* the loudness meter is how a device log proves the game still produces audio */\n#endif\n            if (pk_on < 0) pk_on = 0; }\n          if (pk_on) {\n              const float pk = audio_mix_peak(); if (pk > peak) peak = pk;\n              if (++peak_blocks % 188 == 0) { fprintf(stderr, "[audio-peak] %lu s: peak %.4f\\n", peak_blocks / 188, peak); peak = 0.0f; }\n          } }',
        ),
        (
'    int clock_paced = 0;\n    { const char* e = getenv("AUDIO_PACE"); if (e && e[0] == \'c\') clock_paced = 1; }',
'    int clock_paced = 0;\n    { const char* e = getenv("AUDIO_PACE"); if (e && e[0] == \'c\') clock_paced = 1;\n#if defined(__ANDROID__)\n      else if (!e) clock_paced = 1;   /* AAudio pulls 960-frame bursts: pacing on the\n                                       * queue fires the guest\'s one-deep notify queue\n                                       * in bursts of three, FMOD drops the surplus,\n                                       * writes fall behind consumption and the mix\n                                       * reads stale ring blocks -- the garble g16\n                                       * named. The clock keeps one notify per\n                                       * 5.33 ms period, as the PS3 does; audio_pace.h\n                                       * is the Windows cure, same disease.\n                                       * AUDIO_PACE=q returns to the queue. */\n#endif\n    }',
        ),
        (
'            const u32 queued_blocks = has_device\n                ? audio_backend_queued_samples() / CELL_AUDIO_BLOCK_SAMPLES : 0;',
'            const u32 queued_blocks = has_device\n                ? audio_backend_queued_samples() / CELL_AUDIO_BLOCK_SAMPLES : 0;\n#if AUDIO_BACKEND_SDL\n            /* The clock branch\'s self-heal: a paused device (Android\'s focus\n             * loss) pins the queue at the HI watermark, which SKIPs look\n             * exactly like a healthy drift guard -- watch SDL\'s own pause\n             * flag every ~0.5 s instead of guessing from the queue. */\n            { static int wd = 0, paused_ms = 0;\n              if (++wd >= 94) { wd = 0;\n                  if (s_sdl_audio_stream && SDL_AudioStreamDevicePaused(s_sdl_audio_stream)) {\n                      paused_ms += 500;\n                      if (paused_ms == 500)\n                          fprintf(stderr, "[audio-dev] device paused (queued %u blk) -- resume\\n", queued_blocks);\n                      SDL_ResumeAudioStreamDevice(s_sdl_audio_stream);\n                      if (paused_ms >= 5000 && paused_ms % 5000 == 0) {\n                          fprintf(stderr, "[audio-dev] still paused %d ms -- rebuilding the stream\\n", paused_ms);\n                          SDL_DestroyAudioStream(s_sdl_audio_stream);\n                          s_sdl_audio_stream = NULL;\n                          if (audio_backend_init() != 0)\n                              fprintf(stderr, "[audio-dev] rebuild failed: %s\\n", SDL_GetError());\n                      }\n                  } else if (paused_ms) {\n                      fprintf(stderr, "[audio-dev] pause cleared after %d ms\\n", paused_ms);\n                      paused_ms = 0;\n                  }\n              } }\n#endif',
        ),
        (
'        { static int s_gaps = -1; if (s_gaps < 0) s_gaps = getenv("AUDIO_GAPS") ? 1 : 0;',
'        { static int s_gaps = -1;\n          if (s_gaps < 0) { const char* e = getenv("AUDIO_GAPS"); if (e) s_gaps = (e[0] == \'0\') ? 0 : 1;\n#if defined(__ANDROID__)\n            else s_gaps = 1;   /* blocks the game did not write in time are heard as\n                                * the garble; the counter is how the log proves or\n                                * clears the notify-drop theory (g16) */\n#endif\n            if (s_gaps < 0) s_gaps = 0; }',
        ),
        (
'              static unsigned cap = 0; if (!cap) { const char* e = getenv("AUDIO_GAPS"); cap = (e && atoi(e) > 1) ? (unsigned)atoi(e) : 400u; }',
'              static unsigned cap = 0;\n              if (!cap) { const char* e = getenv("AUDIO_GAPS");\n#if defined(__ANDROID__)\n                  cap = (e && atoi(e) > 1) ? (unsigned)atoi(e) : 40u;\n#else\n                  cap = (e && atoi(e) > 1) ? (unsigned)atoi(e) : 400u;\n#endif\n              }',
        ),
        (
'#if AUDIO_BACKEND_SDL\n                fprintf(stderr, "[audio-rate] %.1f blocks/s (real time 187.5), queue ran dry %u times, queued %u samples, dev %u paused %d\\n",\n                        rn / el, dry, audio_backend_queued_samples(),\n                        SDL_GetAudioStreamDevice(s_sdl_audio_stream),\n                        s_sdl_audio_stream ? (int)SDL_AudioStreamDevicePaused(s_sdl_audio_stream) : -1);\n#else\n                fprintf(stderr, "[audio-rate] %.1f blocks/s (real time 187.5), queue ran dry %u times, queued %u samples\\n",\n                        rn / el, dry, audio_backend_queued_samples());\n#endif',
'#if AUDIO_BACKEND_SDL\n                { static unsigned long long gg0, gb0;\n                  fprintf(stderr, "[audio-rate] %.1f blocks/s (real time 187.5), queue ran dry %u times, queued %u samples, gaps %llu (%llu blk), dev %u paused %d\\n",\n                          rn / el, dry, audio_backend_queued_samples(),\n                          g_audio_gaps - gg0, g_audio_gap_blocks - gb0,\n                          SDL_GetAudioStreamDevice(s_sdl_audio_stream),\n                          s_sdl_audio_stream ? (int)SDL_AudioStreamDevicePaused(s_sdl_audio_stream) : -1);\n                  gg0 = g_audio_gaps; gb0 = g_audio_gap_blocks; }\n#else\n                fprintf(stderr, "[audio-rate] %.1f blocks/s (real time 187.5), queue ran dry %u times, queued %u samples\\n",\n                        rn / el, dry, audio_backend_queued_samples());\n#endif',
        ),
        (
'static void audio_dump_mix(void)\n{\n    static FILE* wf = (FILE*)-1;\n    if (wf == (FILE*)-1) { const char* e = getenv("AUDIO_WAV"); wf = e ? fopen(e, "wb") : NULL; }\n    if (wf) fwrite(s_mix_buffer, sizeof(float), CELL_AUDIO_BLOCK_SAMPLES * 2, wf);\n}',
'static void audio_dump_mix(void)\n{\n    /* Round 15: the mix capture is a settings-panel action (Захват звука),\n     * so AUDIO_WAV is re-read every ~2 s instead of once at the first\n     * block -- a new path starts a fresh file, unsetting closes it. */\n    static FILE* wf = NULL;\n    static char wf_path[512] = "";\n    static int since_check = 0;\n    if (++since_check >= 37) {                       /* 37 blocks ≈ 2 s */\n        since_check = 0;\n        const char* e = getenv("AUDIO_WAV");\n        const int want = e && e[0] && strlen(e) < sizeof wf_path;\n        if (want && strcmp(wf_path, e) != 0) {\n            if (wf) fclose(wf);\n            wf = fopen(e, "wb");\n            snprintf(wf_path, sizeof wf_path, "%s", e);\n        } else if (!want && wf) {\n            fclose(wf); wf = NULL; wf_path[0] = 0;\n        }\n    }\n    if (wf) fwrite(s_mix_buffer, sizeof(float), CELL_AUDIO_BLOCK_SAMPLES * 2, wf);\n}',
        ),
        (
'        { static FILE* rf = (FILE*)-1;\n          if (rf == (FILE*)-1) { const char* e = getenv("AUDIO_PORT_RAW"); rf = e ? fopen(e, "wb") : NULL; }\n          if (rf && p != 0) {\n              u32 hdr[2] = { (u32)p, block_idx };\n              fwrite(hdr, 4, 2, rf);\n              for (u32 k = 0; k < CELL_AUDIO_BLOCK_SAMPLES * nch; k++) {\n                  float f = ld_be_f32(&src[k]); fwrite(&f, 4, 1, rf); }\n          } }',
'        { /* Round 15: re-read every ~2 s like the mix capture, and take\n           * port 0 too when AUDIO_PORT_RAW0=1 -- the game\'s voice output\n           * (FMOD\'s mixed stereo) is port 0, and B-022\'s buzz is a defect\n           * in what it WRITES, so the capture has to include it. */\n          static FILE* rf = NULL;\n          static int take0 = -1;\n          static int since_check = 0;\n          if (++since_check >= 37) { since_check = 0;\n              const char* e = getenv("AUDIO_PORT_RAW");\n              if (e && e[0]) {\n                  if (!rf) rf = fopen(e, "wb");\n                  const char* e0 = getenv("AUDIO_PORT_RAW0");\n                  take0 = e0 && e0[0] == \'1\';\n              } else if (rf) { fclose(rf); rf = NULL; take0 = -1; }\n          }\n          if (rf && (p != 0 || take0 == 1)) {\n              u32 hdr[2] = { (u32)p, block_idx };\n              fwrite(hdr, 4, 2, rf);\n              for (u32 k = 0; k < CELL_AUDIO_BLOCK_SAMPLES * nch; k++) {\n                  float f = ld_be_f32(&src[k]); fwrite(&f, 4, 1, rf); }\n          } }',
        ),
        (
            """static inline float ld_be_f32(const float* p)
{
    u32 v;
    memcpy(&v, p, 4);
    v = (v >> 24) | ((v >> 8) & 0xFF00u) | ((v << 8) & 0xFF0000u) | (v << 24);
    float f;
    memcpy(&f, &v, 4);
    return f;
}""",
            """static inline float ld_be_f32(const float* p)
{
    u32 v;
    memcpy(&v, p, 4);
    v = (v >> 24) | ((v >> 8) & 0xFF00u) | ((v << 8) & 0xFF0000u) | (v << 24);
    float f;
    memcpy(&f, &v, 4);
    return f;
}

/* B-022: byte-swapped store, the write-side twin of ld_be_f32. The seam
 * repair below writes reconstructed samples back into the guest's port slot
 * (big-endian float, exactly as the guest wrote them; the slot is consumed
 * and cleared right after the mix anyway). */
static inline void st_be_f32(float* p, float v)
{
    u32 bits;
    memcpy(&bits, &v, 4);
    bits = (bits >> 24) | ((bits >> 8) & 0xFF00u) | ((bits << 8) & 0xFF0000u) | (bits << 24);
    memcpy(p, &bits, 4);
}""",
        ),
        (
            """        for (u32 s = 0; s < CELL_AUDIO_BLOCK_SAMPLES; s++) {
            float left, right;
            if (nch >= 2) {""",
            """        /* B-022h «зззз» fix -- gap concealment v2: a BRIDGE, not a repeat.
         *
         * WHAT WAS STILL BROKEN in beta-9a990ef8cd (the user, 25.12, TECNO
         * KL4 capture): «зззз дыбысы әлі бар». Measured on THAT device's own
         * mix (audio_capture_mix.raw, the signal the player actually hears):
         * at every gap the fill put a 0.378 step on the fill-to-fill boundary
         * (blocks 863/864, natural sample-to-sample step of the same music
         * there 0.023) -- a LOUD CLICK, once per gap, gaps ~1/s. The old fill
         * REPEATED the last good block, and the repeat's wrap (|block[255] -
         * block[0]|, which is NOT a real boundary of the stream but a jump
         * 256 samples apart) landed in the middle of the fill-to-fill seam:
         * in the quieter 22.12 capture that wrap was 0.128 and could pass; in
         * loud music it is 0.378 and it is exactly the rattle the user hears.
         *
         * THE BRIDGE: the firmware clears each ring slot after reading it
         * (memset below), so a slot ahead that still holds data was written
         * since it was last consumed -- FRESH. The device logs prove the
         * guest writes 2..7 blocks ahead of the read cursor (ring maps
         * \".#...##R published 7\": data 2,6,7 blocks ahead), and on the real
         * capture every gap has a live block 1..2 blocks later (863,864 ->
         * 865 live; 866 -> 867 live; 875 -> 876 live; 1883,1884 -> 1885 live).
         * So the fill is a LINEAR RAMP from where the output left off
         * (gap_tail) to the first sample of the next live block in the ring
         * (its head, seam-repaired the same way LAYER 1 will repair it), the
         * ramp spanning the whole gap run (gap_total = dist blocks). Every
         * sample of the ramp is between its two endpoints, so:
         *   - no wrap discontinuity anywhere (the repeat's click is gone),
         *   - consecutive gap blocks continue the SAME ramp (gap_pos), so the
         *     fill-to-fill boundary is continuous by construction,
         *   - the ramp LANDS exactly on the live block's first sample, so the
         *     resume is continuous too (the shoulder below becomes a no-op),
         *   - the music genuinely continues into the next real block.
         * When no live block is ahead (the ring is empty: a real silence, or
         * the first block of one) the fill is a smooth ramp to zero over one
         * block and then exact zero -- the silence guard is unchanged and real
         * silence is still never touched (menus, the startup, quiet passages).
         *
         * KEPT from B-022g: LAYER 1 seam repair v3 (the stale y[0] of blocks
         * in even ring slots, F bit-exact in the 22.12 capture, replaced by
         * the midpoint of its true neighbours; the 25.12 capture shows the
         * defect itself is gone -- 1397/1397 -> none -- but the repair costs
         * nothing and is measured zero-false-positive), the silence guard
         * (heard_ago <= 40 blocks, writer alive OR first two blocks of the
         * run), and the resume shoulder (now a no-op after a bridged gap, and
         * a smooth fade-in after a fade-to-zero one).
         *
         * CONVENTIONS: the block is F = CELL_AUDIO_BLOCK_SAMPLES frames x nch
         * interleaved; the flat index of (frame s, channel c) is s*nch+c;
         * the ring stores BIG-ENDIAN floats, so every sample goes through
         * ld_be_f32/st_be_f32. The crash of the first concealment version came
         * from mixing these up; this code is ASAN/UBSAN-verified against the
         * real capture. */
        u32 nz_now = 0;
        for (u32 k = 0; k < CELL_AUDIO_BLOCK_SAMPLES * nch; k++)
            if (src[k] != 0u) { nz_now = 1; break; }
        /* LAYER 1 -- seam repair v3 (B-022f) */
        { static float prev_last[CELL_AUDIO_PORT_MAX][8];
          static float seam_y0[CELL_AUDIO_PORT_MAX][8][8];
          static unsigned char seam_n[CELL_AUDIO_PORT_MAX];
          static unsigned char have_prev[CELL_AUDIO_PORT_MAX];
          if (nz_now) {
              float y0raw[8];
              for (u32 ch = 0; ch < nch && ch < 8; ch++) {
                  const float y0 = ld_be_f32(&src[0 * nch + ch]);
                  const float y1 = ld_be_f32(&src[1 * nch + ch]);
                  y0raw[ch] = y0;
                  int corrupt = 0;
                  for (u32 h = 0; h < seam_n[p] && h < 8; h++)
                      if (y0 != 0.0f && y0 == seam_y0[p][h][ch]) { corrupt = 1; break; }
                  if (have_prev[p]) {
                      const float mid = 0.5f * (prev_last[p][ch] + y1);
                      float d = y0 - mid;
                      if (d < 0.0f) d = -d;
                      if (d > 0.02f) corrupt = 1;
                      if (corrupt)
                          st_be_f32(&src[0 * nch + ch], mid);
                  }
              }
              for (u32 ch = 0; ch < nch && ch < 8; ch++) {
                  for (u32 h = 7; h > 0; h--) seam_y0[p][h][ch] = seam_y0[p][h - 1][ch];
                  seam_y0[p][0][ch] = y0raw[ch];
                  prev_last[p][ch] = ld_be_f32(&src[(CELL_AUDIO_BLOCK_SAMPLES - 1) * nch + ch]);
              }
              if (seam_n[p] < 8) seam_n[p]++;
              have_prev[p] = 1;
          }
        }
        /* LAYER 2 -- gap concealment v3 (B-022h): a BRIDGE, not a repeat.
         *
         * WHAT WAS STILL BROKEN in beta-9a990ef8cd (the user, 25.12, TECNO
         * KL4 capture): «зззз дыбысы әлі бар». Measured on THAT device's own
         * mix (audio_capture_mix.raw, the signal the player actually hears):
         * at every gap the fill put a 0.378 step on the fill-to-fill boundary
         * (blocks 863/864, natural sample-to-sample step of the same music
         * there 0.023) -- a LOUD CLICK, once per gap, gaps ~1/s. The old fill
         * REPEATED the last good block, and the repeat's wrap (|block[255] -
         * block[0]|, which is NOT a real boundary of the stream but a jump
         * 256 samples apart) landed in the middle of the fill-to-fill seam:
         * in the quieter 22.12 capture that wrap was 0.128 and could pass; in
         * loud music it is 0.378 and it is exactly the rattle the user hears.
         *
         * THE BRIDGE: the firmware clears each ring slot after reading it
         * (memset below), so a slot ahead that still holds data was written
         * since it was last consumed -- FRESH. The device logs prove the
         * guest writes 2..7 blocks ahead of the read cursor (ring maps
         * \".#...##R published 7\": data 2,6,7 blocks ahead), and on the real
         * capture every gap has a live block 1..2 blocks later (863,864 ->
         * 865 live; 866 -> 867 live; 875 -> 876 live; 1883,1884 -> 1885 live).
         * So the fill is a LINEAR RAMP from the value the output left off at
         * (gap_tail) to the first sample of the next live block in the ring
         * (its head, seam-repaired the same way LAYER 1 will repair it), the
         * ramp spanning exactly the blocks between here and that live block.
         * The ramp is RE-DERIVED at every gap block from the current value,
         * so it is continuous by construction in every ordering of events:
         *   - no wrap discontinuity anywhere (the repeat's click is gone),
         *   - consecutive gap blocks each continue from the last emitted
         *     sample (gap_tail), so the fill-to-fill boundary cannot step,
         *   - the ramp lands on the live block's first sample, so the resume
         *     is continuous too (the shoulder below becomes a no-op),
         *   - if the guest catches up mid-run, the ramp simply re-targets to
         *     the closer live block, still starting from the current value,
         *   - when no live block is ahead (the ring is empty: a real silence,
         *     or the writer died) the ramp targets zero over one block and
         *     then stays at exact zero -- it can only ever take sound away,
         *     never add any, so real silence is untouched by construction.
         *
         * KEPT from B-022g: LAYER 1 seam repair v3 (the stale y[0] of blocks
         * in even ring slots, F bit-exact in the 22.12 capture, replaced by
         * the midpoint of its true neighbours; the 25.12 capture shows the
         * defect itself is gone -- 1397/1397 -> none -- but the repair costs
         * nothing and is measured zero-false-positive), and the resume
         * shoulder (a no-op after a bridged gap, a smooth fade-in after a
         * fade-to-zero one).
         *
         * CONVENTIONS: the block is F = CELL_AUDIO_BLOCK_SAMPLES frames x nch
         * interleaved; the flat index of (frame s, channel c) is s*nch+c;
         * the ring stores BIG-ENDIAN floats, so every sample goes through
         * ld_be_f32/st_be_f32. The crash of the first concealment version came
         * from mixing these up; this code is ASAN/UBSAN-verified against the
         * real capture. */

        { static float prev_last[CELL_AUDIO_PORT_MAX][8];
          static float seam_y0[CELL_AUDIO_PORT_MAX][8][8];
          static unsigned char seam_n[CELL_AUDIO_PORT_MAX];
          static unsigned char have_prev[CELL_AUDIO_PORT_MAX];
          if (nz_now) {
              float y0raw[8];
              for (u32 ch = 0; ch < nch && ch < 8; ch++) {
                  const float y0 = ld_be_f32(&src[0 * nch + ch]);
                  const float y1 = ld_be_f32(&src[1 * nch + ch]);
                  y0raw[ch] = y0;
                  int corrupt = 0;
                  for (u32 h = 0; h < seam_n[p] && h < 8; h++)
                      if (y0 != 0.0f && y0 == seam_y0[p][h][ch]) { corrupt = 1; break; }
                  if (have_prev[p]) {
                      const float mid = 0.5f * (prev_last[p][ch] + y1);
                      float d = y0 - mid;
                      if (d < 0.0f) d = -d;
                      if (d > 0.02f) corrupt = 1;
                      if (corrupt)
                          st_be_f32(&src[0 * nch + ch], mid);
                  }
              }
              for (u32 ch = 0; ch < nch && ch < 8; ch++) {
                  for (u32 h = 7; h > 0; h--) seam_y0[p][h][ch] = seam_y0[p][h - 1][ch];
                  seam_y0[p][0][ch] = y0raw[ch];
                  prev_last[p][ch] = ld_be_f32(&src[(CELL_AUDIO_BLOCK_SAMPLES - 1) * nch + ch]);
              }
              if (seam_n[p] < 8) seam_n[p]++;
              have_prev[p] = 1;
          }
        }
        /* LAYER 2 -- gap concealment v3 (B-022h): bridge to the next live
         * block, or ramp to zero when the ring ahead is empty. */
        { static float gap_tail[CELL_AUDIO_PORT_MAX][8];     /* the value the output left off at */
          static float gap_start[CELL_AUDIO_PORT_MAX][8];    /* ramp origin for the current gap block */
          static float gap_target[CELL_AUDIO_PORT_MAX][8];   /* ramp destination */
          static unsigned gap_total[CELL_AUDIO_PORT_MAX];    /* ramp length in samples */
          static unsigned gap_pos[CELL_AUDIO_PORT_MAX];      /* samples of this ramp already emitted */
          static float live_tail[CELL_AUDIO_PORT_MAX][8];    /* tail of the last LIVE block (seam-repair reference) */
          static unsigned char gap_have[CELL_AUDIO_PORT_MAX];
          static unsigned char in_gap[CELL_AUDIO_PORT_MAX];
          static unsigned gap_run[CELL_AUDIO_PORT_MAX];
          static unsigned heard_ago[CELL_AUDIO_PORT_MAX];
          const u32 N = CELL_AUDIO_BLOCK_SAMPLES * nch;
          if (nz_now) {
              gap_run[p] = 0;
              gap_pos[p] = 0;
              gap_total[p] = 0;
              heard_ago[p] = 0;
              for (u32 c = 0; c < nch && c < 8; c++)
                  live_tail[p][c] = ld_be_f32(&src[(CELL_AUDIO_BLOCK_SAMPLES - 1) * nch + c]);
              if (in_gap[p]) {
                  /* resume shoulder: after a bridged gap gap_tail already sits
                   * on the live head, so this is a no-op; after a fade-to-zero
                   * gap it is the smooth fade-in. */
                  const u32 E = 16;
                  for (u32 s = 0; s < E; s++) {
                      const float t = (float)(s + 1) / (float)(E + 1);
                      for (u32 c = 0; c < nch && c < 8; c++) {
                          const float cur = ld_be_f32(&src[s * nch + c]);
                          st_be_f32(&src[s * nch + c], gap_tail[p][c] * (1.0f - t) + cur * t);
                      }
                  }
                  in_gap[p] = 0;
              }
              for (u32 c = 0; c < nch && c < 8; c++)
                  gap_tail[p][c] = ld_be_f32(&src[(CELL_AUDIO_BLOCK_SAMPLES - 1) * nch + c]);
              gap_have[p] = 1;
          } else {
              heard_ago[p]++;
              if (gap_have[p] && heard_ago[p] <= 40u) {
                  /* The bridge destination: the next ring slot ahead that still
                   * holds data. Slots are cleared after every read, so data
                   * found ahead was written since it was consumed -- fresh. */
                  int found = 0;
                  u32 dist = 0;
                  if (nblock > 1u) {
                      for (u32 d = 1; d < nblock; d++) {
                          const u32 b = (block_idx + d) % nblock;
                          const float* bp = port->buffer + (u32)b * CELL_AUDIO_BLOCK_SAMPLES * nch;
                          for (u32 k = 0; k < N; k++) if (bp[k] != 0.0f) { found = 1; dist = d; break; }
                          if (found) break;
                      }
                  }
                  /* The ramp always starts from the value the output left off
                   * at, so the fill can never step at its own entry. */
                  for (u32 c = 0; c < nch && c < 8; c++) gap_start[p][c] = gap_tail[p][c];
                  if (found) {
                      const float* np = port->buffer
                          + ((block_idx + dist) % nblock) * CELL_AUDIO_BLOCK_SAMPLES * nch;
                      for (u32 c = 0; c < nch && c < 8; c++) {
                          const float y0 = ld_be_f32(&np[0 * nch + c]);
                          const float y1 = ld_be_f32(&np[1 * nch + c]);
                          /* land exactly where LAYER 1 will put this block's
                           * first sample: the raw y0 when it is sane, the
                           * neighbour midpoint when it is not. */
                          const float mid = 0.5f * (live_tail[p][c] + y1);
                          float dd = y0 - mid;
                          if (dd < 0.0f) dd = -dd;
                          gap_target[p][c] = (dd > 0.02f) ? mid : y0;
                      }
                      gap_total[p] = dist * CELL_AUDIO_BLOCK_SAMPLES;
                  } else {
                      /* Nothing ahead: a real silence, or the writer died.
                       * Ramp to zero over this one block and stay there --
                       * this can only take sound away, never add any. */
                      for (u32 c = 0; c < nch && c < 8; c++) gap_target[p][c] = 0.0f;
                      gap_total[p] = CELL_AUDIO_BLOCK_SAMPLES;
                  }
                  gap_pos[p] = 0;
                  for (u32 s = 0; s < CELL_AUDIO_BLOCK_SAMPLES; s++) {
                      for (u32 c = 0; c < nch && c < 8; c++) {
                          /* t reaches exactly 1.0 on the last sample of the
                           * ramp, so the bridge lands ON the live block's head
                           * and a fade-to-zero reaches exact zero. */
                          float t = (float)(gap_pos[p] + s + 1) / (float)gap_total[p];
                          if (t > 1.0f) t = 1.0f;
                          const float g = gap_start[p][c] * (1.0f - t) + gap_target[p][c] * t;
                          st_be_f32(&src[s * nch + c], g);
                      }
                  }
                  for (u32 c = 0; c < nch && c < 8; c++)
                      gap_tail[p][c] = ld_be_f32(&src[(CELL_AUDIO_BLOCK_SAMPLES - 1) * nch + c]);
                  gap_pos[p] += CELL_AUDIO_BLOCK_SAMPLES;
                  gap_run[p]++;
                  in_gap[p] = 1;
              } else {
                  /* long silence: the output genuinely left off at zero */
                  for (u32 c = 0; c < nch && c < 8; c++) gap_tail[p][c] = 0.0f;
              }
          }
        }
        for (u32 s = 0; s < CELL_AUDIO_BLOCK_SAMPLES; s++) {
            float left, right;
            if (nch >= 2) {""",
        ),
        (
            '#include "audio_pace.h"',
            '#include "audio_pace.h"\n#if defined(__linux__)\n#include <sys/resource.h>   /* B-022g: the mixer URGENT_AUDIO priority (setpriority) */\n#include <sys/syscall.h>\n#include <unistd.h>\n#endif',
        ),
        (
            r"""#ifdef __APPLE__
    /* The mixer is what keeps the device fed: let the scheduler treat it so. */
    pthread_set_qos_class_self_np(QOS_CLASS_USER_INTERACTIVE, 0);
#endif""",
            r"""#ifdef __APPLE__
    /* The mixer is what keeps the device fed: let the scheduler treat it so. */
    pthread_set_qos_class_self_np(QOS_CLASS_USER_INTERACTIVE, 0);
#endif
#if defined(__ANDROID__)
    /* B-022g: on Android the mixer had NO priority at all (Windows: MMCSS
     * Pro Audio, Switch: boost, Apple: user-interactive QoS -- Android:
     * nothing), so the game's render threads starved it exactly during heavy
     * frames: the mixer missed periods, the device queue ran dry ("queue ran
     * dry 1 times" in the device log of 24.12) and the guest was notified
     * late. URGENT_AUDIO is the priority Android itself gives its own audio
     * callbacks; setpriority() is what android_set_thread_priority() calls
     * underneath and is how this very codebase already sets priorities on
     * Android (rsx_vulkan_engine.c, the warm-up threads). AUDIO_MIXER_PRIO=0
     * turns the boost off for an A/B log. */
    { const char* e = getenv("AUDIO_MIXER_PRIO");
      if (!(e && e[0] == '0')) {
          int rc = setpriority(PRIO_PROCESS, (id_t)syscall(SYS_gettid), -19);
          printf("[cellAudio] Mixing thread started (URGENT_AUDIO, rc=%d)\n", rc);
      } else printf("[cellAudio] Mixing thread started (default priority)\n"); }
#endif""",
        ),
        (
            """            const audio_pace_decision dec = audio_pace_decide(&pacer, now_ns, queued_blocks, has_device != 0);""",
            """            /* B-022g: the HI watermark of the pacer was the fixed 6 blocks (32 ms),
             * so the "160 ms buffer" (PS3_AUDIO_BUF_MS, the in-game settings row)
             * could never actually fill: a 34-43 ms frame hitch emptied the 32 ms
             * headroom and the device ran dry. HI is now the configured target,
             * so the queue can bank up to PS3_AUDIO_BUF_MS of audio. The notify
             * cadence is untouched (one mix per clock period), so the guest's
             * one-deep notify queue still sees exactly one event per block. */
            const audio_pace_decision dec = audio_pace_decide_hi(&pacer, now_ns, queued_blocks, has_device != 0,
                                                               (u32)(target > 6 ? target : 6));""",
        ),
        (
            '#include "ps3emu/thread_name.h"\n',
            '#include "ps3emu/thread_name.h"\n#include "audio_boundary.h"   /* B-022i */\n',
        ),
        (
            'static float s_mix_buffer[CELL_AUDIO_BLOCK_SAMPLES * 2];\n',
            'static float s_mix_buffer[CELL_AUDIO_BLOCK_SAMPLES * 2];\n'
            '/* B-022i: per-block join repair state (mix thread only) */\n'
            'static AudioBoundaryState s_boundary;\n',
        ),
        (
            '        if (s_mix_buffer[i] < -1.0f) s_mix_buffer[i] = -1.0f;\n    }\n}\n',
            '        if (s_mix_buffer[i] < -1.0f) s_mix_buffer[i] = -1.0f;\n    }\n'
            '    /* B-022i: the game writes 256-sample blocks whose first sample can jump far from the\n'
            '     * previous block\'s last one (the 187.5 Hz buzz). Repair only broken joins, causally. */\n'
            '    audio_boundary_process(&s_boundary, s_mix_buffer, CELL_AUDIO_BLOCK_SAMPLES);\n}\n',
        ),
    ),
)
AUDIO_BOUNDARY_HEADER_FILE_OVERLAY = FileOverlay(
    path="libs/audio/audio_boundary.h",
    patched_sha256="8016a6baca783615ac3297921c87b975c3732f40d8290b262bb78302a72a4109",
    compile=False,   # compiled inside the runtime build; tools/audio_eval/test_audio_boundary.c is the gate
    content=r"""/*
 * audio_boundary.h -- B-022i: repair of 256-sample block boundaries in the mixed output.
 *
 * Problem ("zzzz" in the user's reports): the mix emits one 256-frame block per
 * period. When the first sample of a block jumps far from the last sample of the
 * previous block, the join is heard as a 187.5 Hz buzz. A join is "broken" when
 * its step is more than 2x the natural step of the two adjacent blocks.
 *
 * Repair: a causal raised-cosine crossfade over the first K samples of the block,
 * from the previous block's last output sample into the block's own samples.
 * Applied only to broken joins, and only when the join gets measurably better
 * (energy across the join window falls, the largest join step does not grow
 * beyond max(original join, 2 * natural)). Clean audio is left bit-identical.
 *
 * Causal: uses only samples already emitted plus the current block; no lookahead.
 * Stereo interleaved float buffer, frames = 256 per call, state per channel.
 */
#ifndef PS3RECOMP_AUDIO_BOUNDARY_H
#define PS3RECOMP_AUDIO_BOUNDARY_H

#include <math.h>
#include <string.h>

#ifndef M_PI
#define M_PI 3.14159265358979323846
#endif

#define AUDIO_BOUNDARY_K 16

typedef struct {
    float prev_last[2];   /* last emitted sample of the previous block, per channel */
    float prev_nat[2];    /* natural step measured inside the previous block (s >= 2) */
    int   initialized;
    unsigned long long repaired_joins;   /* diagnostics */
} AudioBoundaryState;

static inline void audio_boundary_reset(AudioBoundaryState* st)
{
    if (st) memset(st, 0, sizeof *st);
}

/* Repairs one block in place. `buf` holds `frames` stereo frames (interleaved L,R). */
static inline void audio_boundary_process(AudioBoundaryState* st, float* buf, unsigned frames)
{
    if (!st || !buf || frames < (unsigned)AUDIO_BOUNDARY_K + 2u) return;

    for (int ch = 0; ch < 2; ch++) {
        float* x = buf + ch;                       /* x[s*2] is sample s of this channel */

        /* natural step of this block: max |x[s]-x[s-1]| for s >= 2 (step 0->1 excluded:
         * sample 0 may be a corrupt sample, which would inflate the natural step) */
        float nat_this = 0.0f;
        for (unsigned s = 2; s < frames; s++) {
            const float d = fabsf(x[s * 2u] - x[(s - 1u) * 2u]);
            if (d > nat_this) nat_this = d;
        }

        if (st->initialized) {
            const float prev = st->prev_last[ch];
            const float bstep = fabsf(x[0] - prev);
            const float nat = nat_this > st->prev_nat[ch] ? nat_this : st->prev_nat[ch];

            if (nat > 0.0f && bstep > 2.0f * nat) {
                float cand[AUDIO_BOUNDARY_K];
                float e_orig = 0.0f, e_new = 0.0f;
                float join_orig = bstep, join_new = 0.0f;
                float p_orig = prev, p_new = prev;

                for (int s = 0; s < AUDIO_BOUNDARY_K; s++) {
                    const float w = 0.5f * (1.0f - cosf((float)M_PI * (float)(s + 1) / (float)(AUDIO_BOUNDARY_K + 1)));
                    cand[s] = prev * (1.0f - w) + x[(unsigned)s * 2u] * w;

                    const float d_o = x[(unsigned)s * 2u] - p_orig;
                    const float d_n = cand[s] - p_new;
                    e_orig += d_o * d_o;
                    e_new  += d_n * d_n;
                    if (fabsf(d_n) > join_new) join_new = fabsf(d_n);
                    p_orig = x[(unsigned)s * 2u];
                    p_new = cand[s];
                }

                const float limit = join_orig > 2.0f * nat ? join_orig : 2.0f * nat;
                if (e_new < e_orig && join_new <= limit) {
                    for (int s = 0; s < AUDIO_BOUNDARY_K; s++) x[(unsigned)s * 2u] = cand[s];
                    st->repaired_joins++;
                }
            }
        }

        st->prev_nat[ch] = nat_this;
        st->prev_last[ch] = x[(frames - 1u) * 2u];
    }
    st->initialized = 1;
}

#endif /* PS3RECOMP_AUDIO_BOUNDARY_H */
""",
)
RUNTIME_COMPAT_FILE_OVERLAYS = (*RUNTIME_COMPAT_FILE_OVERLAYS, AUDIO_BOUNDARY_HEADER_FILE_OVERLAY)
RUNTIME_COMPAT_FILE_OVERLAYS = (*RUNTIME_COMPAT_FILE_OVERLAYS, AUDIO_QUEUE_FILE_OVERLAY)

SPU_TASKSYS_DIAG_FILE_OVERLAY = FileOverlay(
    path="runtime/spu/spu_channels.c",
    base_sha256="267712893074a6eb80cbf9a31b0805af26178ef187b6ef29513d04d35d260657",
    patched_sha256="997858f89f1bded33ab0445413f020771221736850f2bef6ea84842d72f73125",
    compile=False,
    replacements=(
        (
'    { static int s_sa = -1; if (s_sa < 0) s_sa = getenv("YDKJ_SYSCALL_ARG") ? 1 : 0;\n      if (s_sa) { static int _n = 0; if (PS3_LOG_FIRST(_n, 40)) {',
'    { static int s_sa = -1;\n      if (s_sa < 0) { const char* e = getenv("YDKJ_SYSCALL_ARG"); if (e) s_sa = (e[0] == \'0\') ? 0 : 1;\n#if defined(__ANDROID__)\n        else s_sa = 1;   /* B-022: the unknown num=0 SPURS task needs its LS argument\n                          * named from a device log; the 40-line budget keeps the\n                          * log readable */\n#endif\n        if (s_sa < 0) s_sa = 0; }\n      if (s_sa) { static int _n = 0; if (PS3_LOG_FIRST(_n, 40)) {',
        ),
    ),
)
RUNTIME_COMPAT_FILE_OVERLAYS = (*RUNTIME_COMPAT_FILE_OVERLAYS, SPU_TASKSYS_DIAG_FILE_OVERLAY)

# B-022 round 17: the device capture proved the buzz is in the PCM the guest
# WRITES to port 0 (ring healthy, mix byte-exact, SPU idle) -- so the next
# fork is data-vs-code: hash every byte the game reads, per fd, digest logged
# at close; recomp.yml hashes the ISO's own files as the reference side.
SYS_FS_DIGEST_FILE_OVERLAY = FileOverlay(
    path="runtime/ppu/ppu_fs.cpp",
    base_sha256="dd16e7da6d6a1bb38bdb74abd0d180cb34c15b8fd737d3f032cd9901af662593",
    patched_sha256="46a20b9f8642702ab4d46f7b7a5a6d3043fe8030b9a9b368c0a71785b32b5f33",
    compile=False,   # g++ -fsyntax-only clean (stub ppu_recomp.h); logic harness vs hashlib PASS
    replacements=(
        (
        'static void cellFsOpen(ppu_context* ctx)\n{\n    char gpath[1024], hpath[1100];',
        '/* --- AUDIO_FS_DIGEST (B-022): SHA-256 of everything the game reads --------\n * The device capture (ia3-diag) proved the elephant-voice buzz is in the PCM\n * the guest itself WRITES into the port-0 ring: the ring is healthy, the mix\n * equals port 0 byte-exactly, the SPU is idle during play, the file reads\n * complete -- so the garble is inside the content the guest computes from its\n * banks. A bank corrupted on the phone (bad download/copy) would decode to\n * exactly that. Hash every byte read, per fd, and log the digest at close:\n * matching the digests against the ISO\'s own file hashes (recomp.yml emits\n * them) decides data-vs-code in one step. Android defaults on; \'0\' disables. */\nstruct FsDigest { uint32_t h[8]; uint64_t bits; uint8_t buf[64]; uint32_t fill; int active; };\nstatic FsDigest g_fs_digest[FS_MAX];\n\nstatic inline uint32_t dg_ror(uint32_t x, int r) { return (x >> r) | (x << (32 - r)); }\n\nstatic void fs_sha256_init(FsDigest* d)\n{\n    static const uint32_t H0[8] = { 0x6a09e667, 0xbb67ae85, 0x3c6ef372, 0xa54ff53a,\n                                    0x510e527f, 0x9b05688c, 0x1f83d9ab, 0x5be0cd19 };\n    memcpy(d->h, H0, sizeof H0);\n    d->bits = 0; d->fill = 0; d->active = 1;\n}\n\nstatic void fs_sha256_block(FsDigest* d, const uint8_t* p)\n{\n    static const uint32_t K[64] = {\n        0x428a2f98,0x71374491,0xb5c0fbcf,0xe9b5dba5,0x3956c25b,0x59f111f1,0x923f82a4,0xab1c5ed5,\n        0xd807aa98,0x12835b01,0x243185be,0x550c7dc3,0x72be5d74,0x80deb1fe,0x9bdc06a7,0xc19bf174,\n        0xe49b69c1,0xefbe4786,0x0fc19dc6,0x240ca1cc,0x2de92c6f,0x4a7484aa,0x5cb0a9dc,0x76f988da,\n        0x983e5152,0xa831c66d,0xb00327c8,0xbf597fc7,0xc6e00bf3,0xd5a79147,0x06ca6351,0x14292967,\n        0x27b70a85,0x2e1b2138,0x4d2c6dfc,0x53380d13,0x650a7354,0x766a0abb,0x81c2c92e,0x92722c85,\n        0xa2bfe8a1,0xa81a664b,0xc24b8b70,0xc76c51a3,0xd192e819,0xd6990624,0xf40e3585,0x106aa070,\n        0x19a4c116,0x1e376c08,0x2748774c,0x34b0bcb5,0x391c0cb3,0x4ed8aa4a,0x5b9cca4f,0x682e6ff3,\n        0x748f82ee,0x78a5636f,0x84c87814,0x8cc70208,0x90befffa,0xa4506ceb,0xbef9a3f7,0xc67178f2 };\n    uint32_t w[64];\n    for (int i = 0; i < 16; i++)\n        w[i] = ((uint32_t)p[i*4] << 24) | ((uint32_t)p[i*4+1] << 16) |\n               ((uint32_t)p[i*4+2] << 8) | (uint32_t)p[i*4+3];\n    for (int i = 16; i < 64; i++) {\n        uint32_t s0 = dg_ror(w[i-15], 7) ^ dg_ror(w[i-15], 18) ^ (w[i-15] >> 3);\n        uint32_t s1 = dg_ror(w[i-2], 17) ^ dg_ror(w[i-2], 19) ^ (w[i-2] >> 10);\n        w[i] = w[i-16] + s0 + w[i-7] + s1;\n    }\n    uint32_t a=d->h[0],b=d->h[1],c=d->h[2],dd=d->h[3],e=d->h[4],f=d->h[5],g=d->h[6],h=d->h[7];\n    for (int i = 0; i < 64; i++) {\n        uint32_t S1 = dg_ror(e,6) ^ dg_ror(e,11) ^ dg_ror(e,25);\n        uint32_t ch = (e & f) ^ (~e & g);\n        uint32_t t1 = h + S1 + ch + K[i] + w[i];\n        uint32_t S0 = dg_ror(a,2) ^ dg_ror(a,13) ^ dg_ror(a,22);\n        uint32_t maj = (a & b) ^ (a & c) ^ (b & c);\n        uint32_t t2 = S0 + maj;\n        h=g; g=f; f=e; e=dd+t1; dd=c; c=b; b=a; a=t1+t2;\n    }\n    d->h[0]+=a; d->h[1]+=b; d->h[2]+=c; d->h[3]+=dd;\n    d->h[4]+=e; d->h[5]+=f; d->h[6]+=g; d->h[7]+=h;\n}\n\nstatic void fs_sha256_update(FsDigest* d, const uint8_t* p, size_t n)\n{\n    if (!d->active) return;\n    d->bits += (uint64_t)n * 8;\n    while (n) {\n        uint32_t take = (uint32_t)(64 - d->fill < n ? 64 - d->fill : n);\n        memcpy(d->buf + d->fill, p, take);\n        d->fill += take; p += take; n -= take;\n        if (d->fill == 64) { fs_sha256_block(d, d->buf); d->fill = 0; }\n    }\n}\n\nstatic void fs_sha256_final(FsDigest* d, uint8_t out[32])\n{\n    uint64_t bits = d->bits;\n    uint8_t pad = 0x80, z = 0;\n    fs_sha256_update(d, &pad, 1);\n    d->bits = bits;\n    while (d->fill != 56) fs_sha256_update(d, &z, 1);\n    d->bits = bits;\n    uint8_t lenb[8];\n    for (int i = 0; i < 8; i++) lenb[i] = (uint8_t)(bits >> (56 - i*8));\n    memcpy(d->buf + 56, lenb, 8);\n    fs_sha256_block(d, d->buf);\n    d->fill = 0;\n    for (int i = 0; i < 8; i++) {\n        out[i*4]   = (uint8_t)(d->h[i] >> 24);\n        out[i*4+1] = (uint8_t)(d->h[i] >> 16);\n        out[i*4+2] = (uint8_t)(d->h[i] >> 8);\n        out[i*4+3] = (uint8_t)(d->h[i]);\n    }\n    d->active = 0;\n}\n\nstatic void audio_fs_digest_open(int fd)\n{\n    if (fd < 0 || fd >= FS_MAX) return;\n    memset(&g_fs_digest[fd], 0, sizeof g_fs_digest[fd]);\n}\n\nstatic void audio_fs_digest_update(int fd, const void* p, size_t n)\n{\n    if (fd < 0 || fd >= FS_MAX || !p || !n) return;\n    FsDigest* d = &g_fs_digest[fd];\n    if (!d->active) fs_sha256_init(d);\n    fs_sha256_update(d, (const uint8_t*)p, n);\n}\n\nstatic void audio_fs_digest_close(int fd)\n{\n    if (fd < 0 || fd >= FS_MAX || !g_fs_digest[fd].active) return;\n    FsDigest* d = &g_fs_digest[fd];\n    uint64_t bytes = d->bits / 8;\n    uint8_t o[32]; char hex[65];\n    static const char* HG = "0123456789abcdef";\n    fs_sha256_final(d, o);\n    for (int i = 0; i < 32; i++) { hex[i*2] = HG[o[i] >> 4]; hex[i*2+1] = HG[o[i] & 15]; }\n    hex[64] = 0;\n    fprintf(stderr, "[fs] sha256 fd=%d path=\'%s\' bytes=%llu digest=%s\\n",\n            fd, g_fd_path[fd], (unsigned long long)bytes, hex);\n}\n\nstatic void cellFsOpen(ppu_context* ctx)\n{\n    char gpath[1024], hpath[1100];',
        ),
        (
        '    if (fd >= 0 && fd < FS_MAX) { strncpy(g_fd_path[fd], gpath, sizeof g_fd_path[fd]-1); g_fd_path[fd][sizeof g_fd_path[fd]-1]=0; }\n',
        '    if (fd >= 0 && fd < FS_MAX) { strncpy(g_fd_path[fd], gpath, sizeof g_fd_path[fd]-1); g_fd_path[fd][sizeof g_fd_path[fd]-1]=0; }\n    audio_fs_digest_open(fd);\n',
        ),
        (
        '    size_t n = fread(vm_base + buf, 1, (size_t)nbytes, f);   /* raw bytes, no swap */\n',
        '    size_t n = fread(vm_base + buf, 1, (size_t)nbytes, f);   /* raw bytes, no swap */\n    { /* AUDIO_FS_DIGEST: feed the read into the fd\'s running digest (B-022). */\n      static int s_dg = -1;\n      if (s_dg < 0) { const char* e = getenv("AUDIO_FS_DIGEST");\n#if defined(__ANDROID__)\n                      s_dg = (e && e[0] == \'0\') ? 0 : 1;   /* on unless explicitly disabled */\n#else\n                      s_dg = (e && e[0] == \'1\') ? 1 : 0;   /* opt-in elsewhere */\n#endif\n      }\n      if (s_dg && n) audio_fs_digest_update(fd, vm_base + buf, n); }\n',
        ),
        (
        '            __atomic_store_n(&g_files[fd], (FILE*)nullptr, __ATOMIC_RELEASE);\n            g_fd_usm[fd] = 0; g_fd_dir[fd] = 0;\n',
        '            __atomic_store_n(&g_files[fd], (FILE*)nullptr, __ATOMIC_RELEASE);\n            g_fd_usm[fd] = 0; g_fd_dir[fd] = 0;\n            audio_fs_digest_close(fd);\n',
        ),
    ),
)
RUNTIME_COMPAT_FILE_OVERLAYS = (*RUNTIME_COMPAT_FILE_OVERLAYS, SYS_FS_DIGEST_FILE_OVERLAY)

SYS_WAIT_SEM_THROTTLE_FILE_OVERLAY = FileOverlay(
    path="runtime/syscalls/sys_semaphore.c",
    base_sha256="dc31a8e137169c2ca0ff04e69e0497a0d7f425fe8d11948aa91ccab2534bee65",
    patched_sha256="beb8c2a7919bc6a48343bf8b3c688f3707a50b69d88f8e3a85d87d1a69990947",
    compile=False,
    replacements=(
        (
         """      else if (!st && ps3_log_verbose())
        fprintf(stderr, "[WAIT] semaphore_wait(sem=%u timeout=%llu)\\n", sem_id, (unsigned long long)timeout_us); }""",
         """      /* Verbose throttled to 30 prints: the mixer paces this call at 120 Hz
         * and the audio path adds its own, so an hour of verbose logging
         * here was tens of thousands of synchronous file writes -- g12
         * measured hitches up to 139 ms and a phone-wide jank with the
         * stamp on (the file is flushed every 50 ms). The first 30 keep
         * the diagnostic; PS3_LOG_FIRST holds the counter. */
      else if (!st && ps3_log_verbose() && PS3_LOG_FIRST(_n, 30))
        fprintf(stderr, "[WAIT] semaphore_wait(sem=%u timeout=%llu)\\n", sem_id, (unsigned long long)timeout_us); }""",
        ),
    ),
)

SYS_WAIT_EVT_THROTTLE_FILE_OVERLAY = FileOverlay(
    path="runtime/syscalls/sys_event.c",
    base_sha256="834d10fef7df627826c289bc3a31d9123a2f1e16c412eb008f5c05f6008e70c6",
    patched_sha256="1400b004032f935471fd63c188b6716baa800c7811059cc82414c9754738a029",
    compile=False,
    replacements=(
        (
         """    if (ps3_log_verbose())
        fprintf(stderr, "[WAIT] event_queue_receive(q=%u timeout=%llu) tid=%llu cia=0x%08X lr=0x%08X\\n",
                queue_id, (unsigned long long)timeout_us,
                (unsigned long long)ctx->thread_id, (uint32_t)ctx->cia, (uint32_t)ctx->lr);""",
         """    /* Verbose throttled to 30 prints: the audio mixer receives at 120 Hz
         * here -- unthrottled verbose logging was a synchronous file write
         * several times a frame (g12: 2462 [WAIT] lines in a 200 KB tail,
         * hitches to 139 ms). The first 30 keep the diagnostic. */
    { static int n = 0; if (ps3_log_verbose() && PS3_LOG_FIRST(n, 30))
        fprintf(stderr, "[WAIT] event_queue_receive(q=%u timeout=%llu) tid=%llu cia=0x%08X lr=0x%08X\\n",
                queue_id, (unsigned long long)timeout_us,
                (unsigned long long)ctx->thread_id, (uint32_t)ctx->cia, (uint32_t)ctx->lr); }""",
        ),
    ),
)
RUNTIME_COMPAT_FILE_OVERLAYS = (*RUNTIME_COMPAT_FILE_OVERLAYS, SYS_WAIT_SEM_THROTTLE_FILE_OVERLAY)
RUNTIME_COMPAT_FILE_OVERLAYS = (*RUNTIME_COMPAT_FILE_OVERLAYS, SYS_WAIT_EVT_THROTTLE_FILE_OVERLAY)
# ---------------------------------------------------------------------------
# ф17t/трек B: PS3_DEBUG-консоль в template main.cpp (портативный порт
# boot_main.cpp). В меню вход игнорируется и геймплея нет — консоль даёт
# guest-видимость без пересборки: stat/mem/poke32/knobs/find32 из CI-раннера
# или с устройства (файл-канал, docs/DEBUG_CONSOLE.md). compile=False:
# настоящий компиляторный гейт — сама host-run/NDK сборка (у pytest-раннера
# нет дерева форка с CoreFoundation).
_DEBUG_CONSOLE_OLD_MAIN = """int main(int argc, char** argv)
{"""
_DEBUG_CONSOLE_NEW_MAIN = r"""/* ── Debug console: PS3_DEBUG=<path> (portable port of boot_main.cpp) ───────
 * A file-based command channel for a title that is already running: write one
 * command into <path>, the console executes it, appends the answer to
 * <path>.out, and truncates <path> ready for the next one
 * (docs/DEBUG_CONSOLE.md).
 *
 *     echo stat              > dbg.txt    # uptime, flips, vm state
 *     echo "mem 10200 64"    > dbg.txt    # hexdump of guest memory
 *     echo "poke32 10200 41" > dbg.txt    # write a guest u32
 *     echo knobs             > dbg.txt    # diagnostic knobs this run started with
 *     echo "find32 3f800000" > dbg.txt    # committed-memory scan for a BE u32
 *
 * A file and not a socket on purpose: no listening port inside a game
 * process, nothing for a firewall to prompt about, and it drives from a
 * shell script exactly the way PAD_FILE does. Read-only by design apart from
 * poke32. Windows-only console commands from boot_main.cpp (threads, prof,
 * qbset) are absent here; the portable set above is what a headless CI run
 * or an Android build can answer. */
#include <cstdarg>    /* va_list: dbg_printf */
#ifndef _WIN32
#include <unistd.h>   /* environ: dbg_knobs */
#endif
extern "C" unsigned    cellGcm_flip_request_count(void);   /* cellGcmSys.c */
extern "C" uint32_t    g_last_hle_nid;                     /* ppu_hle.cpp breadcrumb */
extern "C" const char* g_last_hle_name;

static FILE* s_dbg_out = nullptr;

static void dbg_printf(const char* fmt, ...)
{
    va_list ap;
    va_start(ap, fmt);
    if (s_dbg_out) { va_list c; va_copy(c, ap); vfprintf(s_dbg_out, fmt, c); va_end(c); }
    vfprintf(stderr, fmt, ap);
    va_end(ap);
}

static void dbg_mem(uint32_t ea, uint32_t len)
{
    if (!vm_base) { dbg_printf("  vm_base not live yet\n"); return; }
    if (len == 0 || len > 4096) len = 64;
    for (uint32_t off = 0; off < len; off += 16) {
        char asc[17];
        dbg_printf("  0x%08X ", ea + off);
        for (uint32_t i = 0; i < 16; i++) {
            if (off + i < len) {
                uint8_t b = vm_base[(size_t)(ea + off + i)];
                dbg_printf("%02X ", b);
                asc[i] = (b >= 32 && b < 127) ? (char)b : '.';
            } else { dbg_printf("   "); asc[i] = ' '; }
        }
        asc[16] = 0;
        dbg_printf(" |%s|\n", asc);
    }
}

static void dbg_knobs(const char* prefix)
{
    /* Which diagnostics this run was actually started with (portable scan of
     * the process environment, the runtime's own namespaces only). */
    static const char* known[] = {
        "PS3_", "SPU_", "SPURS_", "GCM_", "RSX_", "LD_", "YZ_", "YDKJ_",
        "LBP_", "FLOW_", "RD_", "TEX_", "FP_", "VP_", "PPU_", "PS1_",
        "CELLMARK_", "RTT_", "PAD_", "FS_", "WATCHDOG_", "SYNC_", "IA3_", NULL };
#ifdef _WIN32
    LPCH env = GetEnvironmentStringsA();
    if (!env) return;
    int n = 0;
    for (LPCH p = env; *p; p += strlen(p) + 1) {
        const char* eq = strchr(p, '=');
        if (!eq || eq == p) continue;
        int match = 0;
        for (int k = 0; known[k]; k++)
            if (strncmp(p, known[k], strlen(known[k])) == 0) { match = 1; break; }
        if (!match || (prefix && *prefix && strncmp(p, prefix, strlen(prefix)) != 0)) continue;
        dbg_printf("  %s\n", p);
        n++;
    }
    FreeEnvironmentStringsA(env);
#else
    int n = 0;
    for (char** e = environ; *e; e++) {
        const char* eq = strchr(*e, '=');
        if (!eq || eq == *e) continue;
        int match = 0;
        for (int k = 0; known[k]; k++)
            if (strncmp(*e, known[k], strlen(known[k])) == 0) { match = 1; break; }
        if (!match || (prefix && *prefix && strncmp(*e, prefix, strlen(prefix)) != 0)) continue;
        dbg_printf("  %s\n", *e);
        n++;
    }
#endif
    dbg_printf("  (%d set; docs/DIAGNOSTICS.md lists all of them)\n", n);
}

static void dbg_find32(uint32_t v)
{
    /* find32 <hex>: every aligned big-endian u32 equal to <hex> in committed
     * guest memory below 0xC0000000 (first 4096 hits). POSIX walks the
     * committed ranges out of /proc/self/maps; _WIN32 uses VirtualQuery. */
    const uint32_t be = ((v & 0xFF) << 24) | ((v & 0xFF00) << 8) | ((v >> 8) & 0xFF00) | (v >> 24);
    if (!vm_base) { dbg_printf("  vm_base not live yet\n"); return; }
    int hits = 0;
#ifdef _WIN32
    for (uintptr_t p = 0; p < 0xC0000000u && hits < 4096; ) {
        MEMORY_BASIC_INFORMATION mi;
        if (!VirtualQuery(vm_base + p, &mi, sizeof mi)) break;
        const uintptr_t end = (uintptr_t)((uint8_t*)mi.BaseAddress + mi.RegionSize) - (uintptr_t)vm_base;
        if (mi.State == MEM_COMMIT && !(mi.Protect & (PAGE_NOACCESS | PAGE_GUARD)))
            for (uintptr_t q = p & ~3u; q + 4 <= end && q < 0xC0000000u && hits < 4096; q += 4)
                if (*(const uint32_t*)(vm_base + q) == be) { dbg_printf("  0x%08X\n", (unsigned)q); hits++; }
        p = end;
    }
#else
    FILE* mf = fopen("/proc/self/maps", "r");
    if (!mf) { dbg_printf("  no /proc/self/maps\n"); return; }
    char line[512];
    const uintptr_t base = (uintptr_t)vm_base;
    while (fgets(line, sizeof line, mf) && hits < 4096) {
        uintptr_t lo = 0, hi = 0; char perms[8] = {0};
        if (sscanf(line, "%lx-%lx %7s", &lo, &hi, perms) != 3) continue;
        if (perms[1] != 'w') continue;                    /* writable only */
        if (hi <= base || lo >= base + 0xC0000000ull) continue;
        uintptr_t q0 = (lo > base ? lo : base) & ~3ull;
        uintptr_t q1 = hi < base + 0xC0000000ull ? hi : base + 0xC0000000ull;
        for (uintptr_t q = q0; q + 4 <= q1 && hits < 4096; q += 4)
            if (*(const uint32_t*)q == be) { dbg_printf("  0x%08X\n", (unsigned)(q - base)); hits++; }
    }
    fclose(mf);
#endif
    dbg_printf("  %d hit(s)\n", hits);
}

/* ── pad verb: button injection at the cellPad host-input layer ──────────────
 * libs/input/cellPad.c merges this callback into port 0 on every poll sweep
 * (cellPad_set_host_input). Headless CI has no SDL pad: this becomes the only
 * live input, identical in kind to a real controller's report. */
typedef struct DbgPadHostInput { unsigned short buttons; unsigned char lx, ly, rx, ry, l2, r2; } DbgPadHostInput;
typedef int (*DbgPadHostInputFn)(void* user, int focused, DbgPadHostInput* out);
extern "C" void cellPad_set_host_input(DbgPadHostInputFn fn, void* user);
static DbgPadHostInput s_dbg_pad_in;   /* buttons; sticks centred */
static int s_dbg_pad_left = 0;         /* polls the press still holds */
static int dbg_pad_cb(void*, int, DbgPadHostInput* out)
{
    if (s_dbg_pad_left > 0) {
        *out = s_dbg_pad_in;
        /* ф17z.5: стики всегда центр. s_dbg_pad_in нулевой (0 = угол стика!),
         * а cellPad.c пишет их в hs->analog_* при !=128 — pad-verb ломал
         * стики на время пресса. */
        out->lx = out->ly = out->rx = out->ry = 128;
        if (s_dbg_pad_left < 100000000) s_dbg_pad_left--;
        return 1;                          /* in use, merge me */
    }
    memset(out, 0, sizeof *out);
    out->lx = out->ly = out->rx = out->ry = 128;
    return 0;
}

/* ф17з.9: stack verb — C symbol from runtime/syscalls/sys_ppu_thread.c.
 * extern "C" only at namespace scope (a block-scope linkage spec is illegal). */
extern "C" void ppu_debug_dump_all_stacks(void);
/* ф17з.10: the same but over g_resv_ctxs (every context incl. the main one
 * that never lives in g_ppu_threads) + the BCTRL ring of indirect targets. */
extern "C" void ppu_report_guest_lrs(void);
/* ф17з.11: flip-machine counters (cellGcmSys.c overlay). */
extern "C" void cellGcm_flip_diag(void);

static DWORD WINAPI debug_console(LPVOID param)
{
    const char* path = (const char*)param;
    char outpath[1024];
    snprintf(outpath, sizeof outpath, "%s.out", path);
    const DWORD t0 = GetTickCount();
    fprintf(stderr, "[dbg] console on '%s' -- write a command, read '%s'\n", path, outpath);

    for (;;) {
        Sleep(100);
        FILE* f = fopen(path, "rb");
        if (!f) continue;
        char cmd[512] = {0};
        if (!fgets(cmd, sizeof cmd, f)) { fclose(f); continue; }
        fclose(f);
        char* nl = strpbrk(cmd, "\r\n"); if (nl) *nl = 0;
        if (!cmd[0]) continue;
        FILE* t = fopen(path, "wb"); if (t) fclose(t);   /* consume it */

        s_dbg_out = fopen(outpath, "ab");
        dbg_printf("\n[dbg] > %s\n", cmd);

        char verb[64] = {0};
        unsigned a = 0, b = 0;
        sscanf(cmd, "%63s", verb);

        if (!strcmp(verb, "help")) {
            dbg_printf("  stat             uptime, flips, last HLE, vm state\n");
            dbg_printf("  mem <hex> [len]  hexdump guest memory\n");
            dbg_printf("  poke32 <hex> <v> write a guest u32\n");
            dbg_printf("  knobs [prefix]   diagnostics this run was started with\n");
            dbg_printf("  find32 <hex>     committed-memory scan for a BE u32\n");
            dbg_printf("  pad <hex> [n]    inject buttons for n pad polls (default 100)\n");
            dbg_printf("  stack            dump live guest thread stacks\n");
        } else if (!strcmp(verb, "stack")) {
            ppu_debug_dump_all_stacks();
            ppu_report_guest_lrs();   /* g_resv_ctxs: ALL contexts incl. main + BCTRL ring */
            cellGcm_flip_diag();      /* ф17з.11: flip machine counters */
        } else if (!strcmp(verb, "stat")) {
            dbg_printf("  uptime   %.1f s\n", (GetTickCount() - t0) / 1000.0);
            dbg_printf("  flips    %u\n", cellGcm_flip_request_count());
            dbg_printf("  last HLE 0x%08X (%s)\n", g_last_hle_nid,
                       g_last_hle_name ? g_last_hle_name : "");
            dbg_printf("  vm_base  %s\n", vm_base ? "live" : "not mapped");
        } else if (!strcmp(verb, "mem") && sscanf(cmd, "%*s %x %u", &a, &b) >= 1) {
            dbg_mem(a, b);
        } else if (!strcmp(verb, "poke32") && sscanf(cmd, "%*s %x %x", &a, &b) == 2) {
            if (vm_base) {
                uint32_t be = ((b & 0xFF) << 24) | ((b & 0xFF00) << 8) |
                              ((b >> 8) & 0xFF00) | ((b >> 24) & 0xFF);
                memcpy(vm_base + a, &be, 4);
                dbg_printf("  [0x%08X] = 0x%08X\n", a, b);
            } else dbg_printf("  vm_base not live yet\n");
        } else if (!strcmp(verb, "knobs")) {
            char pfx[64] = {0};
            sscanf(cmd, "%*s %63s", pfx);
            dbg_knobs(pfx);
        } else if (!strcmp(verb, "find32") && sscanf(cmd, "%*s %x", &a) == 1) {
            dbg_find32(a);
        } else if (!strcmp(verb, "pad")) {
            unsigned pm = 0, pn = 0;
            sscanf(cmd, "%*s %hx %u", &pm, &pn);
            if (pm) {
                s_dbg_pad_in.buttons = (unsigned short)pm;
                s_dbg_pad_in.lx = s_dbg_pad_in.ly = s_dbg_pad_in.rx = s_dbg_pad_in.ry = 128;
                s_dbg_pad_in.l2 = s_dbg_pad_in.r2 = 0;
                s_dbg_pad_left = pn ? (int)pn : 100;
                dbg_printf("  pad 0x%04X for %d polls\n", pm, s_dbg_pad_left);
            } else {
                s_dbg_pad_left = 0;
                dbg_printf("  pad released\n");
            }
        } else {
            dbg_printf("  ? '%s' -- try 'help'\n", verb);
        }

        if (s_dbg_out) { fclose(s_dbg_out); s_dbg_out = nullptr; }
    }
    return 0;
}

static void debug_console_start(void)
{
    /* PS3_DEBUG=<file>: ask a running title what it is doing. Started after
     * the frame clock so the first command already sees a live vm_base. */
    static char dbgpath[1024];
    const char* dp = getenv("PS3_DEBUG");
    if (dp && *dp) { snprintf(dbgpath, sizeof dbgpath, "%s", dp);
                     CreateThread(NULL, 0, debug_console, dbgpath, 0, NULL);
                     cellPad_set_host_input(&dbg_pad_cb, nullptr); }
}

int main(int argc, char** argv)
{
"""
DEBUG_CONSOLE_FILE_OVERLAY = FileOverlay(
    path="templates/project/main.cpp",
    base_sha256="b103a91c0e4ceb4790f53a5e88996823a5eee61660a0e33a5be884853b69cedc",
    patched_sha256="0fb61e08b42b5277f7a81dbb45b0c065caa0caae8a86ac6cdea6a044956a7e5d",
    compile=False,
    replacements=(
        (_DEBUG_CONSOLE_OLD_MAIN, _DEBUG_CONSOLE_NEW_MAIN),
        ("    CreateThread(NULL, 4u * 1024 * 1024, frame_clock, NULL, 0, NULL);",
         "    CreateThread(NULL, 4u * 1024 * 1024, frame_clock, NULL, 0, NULL);\n"
         "    debug_console_start();"),
    ),
)
RUNTIME_COMPAT_FILE_OVERLAYS = (*RUNTIME_COMPAT_FILE_OVERLAYS, DEBUG_CONSOLE_FILE_OVERLAY)





def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _plan_new_file_overlay(root: Path, overlay: FileOverlay,
                           pending: list, already_patched: list[str]) -> list:
    """Plan a new-file overlay: create it verbatim or accept the hashed copy."""
    path = root / overlay.path
    content = overlay.content.encode("utf-8")
    content_hash = _sha256(content)
    if overlay.patched_sha256 and content_hash != overlay.patched_sha256:
        raise HleOverlayError(
            f"new-file overlay content hash mismatch for {overlay.path}: sha256={content_hash}")
    if path.exists():
        existing_hash = _sha256(path.read_bytes())
        if existing_hash != content_hash:
            raise HleOverlayError(
                f"new-file overlay refuses to overwrite existing source at "
                f"{overlay.path}: sha256={existing_hash}")
        already_patched.append(overlay.path)
        return pending
    pending.append((path, content, overlay.path))
    return pending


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
        if overlay.content is not None:
            pending = _plan_new_file_overlay(root, overlay, pending, already_patched)
            continue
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
    """Apply every audited overlay and return its verified NID set."""
    root = Path(ps3recomp_root).resolve()
    for spec in OVERLAY_SPECS:
        _apply_file_overlays(root, spec.overlays)
    _apply_file_overlays(root, LIFTER_FILE_OVERLAYS)
    _apply_file_overlays(root, SDK_ANDROID_FILE_OVERLAYS)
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

    # Every audited source must sit at its verified post-patch state before any
    # behavior test runs.
    for spec in OVERLAY_SPECS:
        for overlay in spec.overlays:
            try:
                patched = (root / overlay.path).read_bytes()
            except OSError as exc:
                raise HleOverlayError(
                    f"{spec.name} overlay files are unavailable: {exc}") from exc
            if _sha256(patched) != overlay.patched_sha256:
                raise HleOverlayError(
                    f"{spec.name} overlay is not at its verified post-patch state "
                    f"({overlay.path})")
    for overlay in SDK_ANDROID_FILE_OVERLAYS:
        try:
            patched = (root / overlay.path).read_bytes()
        except OSError as exc:
            raise HleOverlayError(
                f"the Android SDK overlay file is unavailable: {exc}") from exc
        if _sha256(patched) != overlay.patched_sha256:
            raise HleOverlayError(
                "the Android SDK overlay is not at its verified post-patch state "
                f"({overlay.path})")

    try:
        root_cmake = (root / "CMakeLists.txt").read_text(encoding="utf-8")
        project_cmake = (root / "templates/project/CMakeLists.txt").read_text(encoding="utf-8")
        project_main = (root / "templates/project/main.cpp").read_text(encoding="utf-8")
        hle_runtime = (root / "runtime/ppu/ppu_hle.cpp").read_text(encoding="utf-8")
    except OSError as exc:
        raise HleOverlayError(f"cannot audit ps3recomp runtime wiring: {exc}") from exc

    wiring_checks = (
        ('"libs/codec/*.c"' in root_cmake, "codec HLE C sources are in the runtime source glob"),
        ('"libs/font/*.c"' in root_cmake, "font HLE C sources are in the runtime source glob"),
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

    compiler = _compiler_command()
    cxx = _cxx_command()
    generator = root / "tools/gen_hle_nids.py"

    for spec in OVERLAY_SPECS:
        print(f"[overlay-verify] spec {spec.name} ({len(spec.registrations)} NID)",
              file=sys.stderr, flush=True)
        _verify_overlay_guest_behavior(root, spec, compiler, cxx, generator)

    print("[overlay-verify] lifter record probe", file=sys.stderr, flush=True)
    _verify_lifter_record_probe(root)
    _verify_sdk_android_overlays(root, compiler)


def _verify_sdk_android_overlays(root: Path, compiler: list[str]) -> None:
    """Compile every Android SDK overlay source on the host: the __ANDROID__
    branches are inert for non-Android builds, so the host compile proves both
    that the host path is unchanged and that the patched file is valid C."""
    with tempfile.TemporaryDirectory(prefix="sdk-android-overlay-") as temporary_dir:
        for overlay in SDK_ANDROID_FILE_OVERLAYS:
            if not overlay.compile:
                continue
            output = Path(temporary_dir) / (Path(overlay.path).stem + ".o")
            command = compiler + [
                "-std=gnu17", "-I", str(root / "include"),
                "-I", str(root / "runtime/platform"),
                "-I", str(root / Path(overlay.path).parent),
                "-c", str(root / overlay.path), "-o", str(output),
            ]
            try:
                compiled = subprocess.run(command, capture_output=True, text=True,
                                          check=False, timeout=600)
            except (OSError, subprocess.TimeoutExpired) as exc:
                raise HleOverlayError(
                    f"could not compile the Android SDK overlay source "
                    f"({overlay.path}): {exc}") from exc
            if compiled.returncode or not output.is_file():
                raise HleOverlayError(
                    f"the Android SDK overlay source did not compile ({overlay.path}): " +
                    (compiled.stdout + compiled.stderr)[-5000:]
                )


def _verify_lifter_record_probe(root: Path) -> None:
    """Probe the patched lifter in the pipeline interpreter: both mcrfs forms
    emit ppu_mcrfs, and the record form additionally copies FPSCR[0:3] into
    CR1 via the generic record append."""
    sys.path.insert(0, str(root / "tools"))
    try:
        import ppu_disasm
        import ppu_lifter
    except Exception as exc:  # capstone missing or lifter broken
        raise HleOverlayError(f"lifter overlay probe could not import ppu_lifter: {exc}") from exc
    finally:
        sys.path.pop(0)
    try:
        lifter = ppu_lifter.PPULifter()
        for raw in (LIFTER_MCRFS_RAW, LIFTER_MCRFS_RECORD_RAW):
            insn = ppu_disasm.decode(raw, 0x1000)
            code = lifter._translate(insn, None)
            if "ppu_mcrfs" not in code:
                raise HleOverlayError(
                    f"lifter overlay probe: raw 0x{raw:08X} did not emit ppu_mcrfs: {code[:200]}")
            if raw & 1 and "0x0F000000u" not in code:
                raise HleOverlayError(
                    f"lifter overlay probe: record form 0x{raw:08X} misses the "
                    f"CR1=FPSCR append: {code[:200]}")
    except HleOverlayError:
        raise
    except Exception as exc:
        raise HleOverlayError(f"lifter overlay probe failed: {exc}") from exc


def _verify_overlay_guest_behavior(root: Path, spec: OverlaySpec,
                                   compiler: list[str], cxx: list[str],
                                   generator: Path) -> None:
    """Prove one overlay end to end: the generated registration tables contain
    exactly one entry per audited (NID, symbol), compile as the same TUs the
    recompile inventory consumes, and the registered handler passes the
    guest-behavior fixture through ppu_hle.cpp's eight-GPR adapter."""
    expected_lines = [
        f'    ps3_hle_register(0x{nid}u, "{symbol}", (void*){symbol});'
        for nid, symbol in spec.registrations
    ]
    fixture = Path(__file__).resolve().parent / spec.fixture.removeprefix("tools/")

    def _progress(step: str) -> None:
        # stderr stays unbuffered even when the pipeline's stdout is a pipe,
        # so a hard runner death still leaves the exact subprocess in the
        # console the CI diagnostics step annotates.
        print(f"[overlay-verify] {spec.name}: {step}", file=sys.stderr, flush=True)

    with tempfile.TemporaryDirectory(prefix=f"{spec.name.lower()}-hle-test-") as temporary_dir:
        temporary = Path(temporary_dir)
        all_table = temporary / "ppu_hle_nids_all.cpp"
        module_table = temporary / f"ppu_hle_nids_{spec.module}.cpp"
        for table, modules in ((all_table, ("--all",)), (module_table, (spec.module,))):
            _progress(f"gen {' '.join(modules)}")
            command = [sys.executable, str(generator), "--out", str(table), *modules]
            try:
                generated = subprocess.run(command, capture_output=True, text=True,
                                           check=False, timeout=300)
            except (OSError, subprocess.TimeoutExpired) as exc:
                raise HleOverlayError(f"could not run HLE NID generator: {exc}") from exc
            if generated.returncode or not table.is_file():
                raise HleOverlayError(
                    "HLE NID generator failed for the overlay: " +
                    (generated.stdout + generated.stderr)[-5000:]
                )
            registrations = table.read_text(encoding="utf-8").splitlines()
            for expected in expected_lines:
                if registrations.count(expected) != 1:
                    scope = "all-module" if "--all" in modules else spec.module
                    raise HleOverlayError(
                        f"{scope} HLE table does not contain exactly one "
                        f"registration for the audited {spec.name} handler "
                        f"({expected.strip()})"
                    )

        # Compile the same all-module TU that the recompile inventory consumes.
        all_table_object = temporary / "ppu_hle_nids_all.o"
        compile_all_table = cxx + [
            "-std=c++20", "-c", str(all_table), "-o", str(all_table_object),
        ]
        _progress("c++ all-table")
        try:
            compiled_all = subprocess.run(
                compile_all_table, capture_output=True, text=True, check=False,
                timeout=600)
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise HleOverlayError(f"could not compile generated HLE table: {exc}") from exc
        if compiled_all.returncode or not all_table_object.is_file():
            raise HleOverlayError(
                "generated all-module HLE table did not compile: " +
                (compiled_all.stdout + compiled_all.stderr)[-5000:]
            )

        # Link the real generated module registration TU against the patched
        # C implementation and a tiny registration sink. The fixture then calls
        # the registered handler using ppu_hle.cpp's eight-uint64 adapter shape.
        module_table_object = temporary / f"ppu_hle_nids_{spec.module}.o"
        compile_module_table = cxx + [
            "-std=c++20", "-c", str(module_table), "-o", str(module_table_object),
        ]
        _progress(f"c++ {spec.module} table")
        try:
            compiled_module = subprocess.run(
                compile_module_table, capture_output=True, text=True, check=False,
                timeout=600)
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise HleOverlayError(
                f"could not compile {spec.name} HLE registration table: {exc}") from exc
        if compiled_module.returncode or not module_table_object.is_file():
            raise HleOverlayError(
                f"{spec.name} HLE registration table did not compile: " +
                (compiled_module.stdout + compiled_module.stderr)[-5000:]
            )

        fixture_object = temporary / f"{fixture.stem}.o"
        source_path = (root / spec.source_path).as_posix()
        # gcc 14 promotes implicit-function-declaration /
        # incompatible-pointer-types / int-conversion to hard errors; promote
        # them explicitly here so a fixture that relies on an implicit
        # declaration fails on every toolchain, not just the newest runner.
        compile_fixture = compiler + [
            "-std=gnu17", "-Werror=implicit-function-declaration",
            "-Werror=incompatible-pointer-types", "-Werror=int-conversion",
            "-I", str(root / "include"),
            f'-D{spec.source_define}="{source_path}"',
            "-c", str(fixture), "-o", str(fixture_object),
        ]
        _progress("cc fixture")
        try:
            compiled_fixture = subprocess.run(
                compile_fixture, capture_output=True, text=True, check=False,
                timeout=600)
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise HleOverlayError(
                f"could not compile {spec.name} guest-ABI fixture: {exc}") from exc
        if compiled_fixture.returncode or not fixture_object.is_file():
            raise HleOverlayError(
                f"{spec.name} guest-ABI fixture did not compile: " +
                (compiled_fixture.stdout + compiled_fixture.stderr)[-5000:]
            )

        executable = temporary / (f"{fixture.stem}.exe" if os.name == "nt"
                                  else fixture.stem)
        link = cxx + [
            str(fixture_object), str(module_table_object), "-o", str(executable),
        ]
        _progress("link fixture")
        try:
            linked = subprocess.run(link, capture_output=True, text=True, check=False,
                                    timeout=300)
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise HleOverlayError(f"could not link {spec.name} HLE fixture: {exc}") from exc
        if linked.returncode or not executable.is_file():
            raise HleOverlayError(
                f"{spec.name} implementation and generated HLE table did not link: " +
                (linked.stdout + linked.stderr)[-5000:]
            )
        _progress("run fixture")
        try:
            run = subprocess.run([str(executable)], capture_output=True, text=True,
                                 check=False, timeout=120)
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise HleOverlayError(f"could not run {spec.name} HLE fixture: {exc}") from exc
        if run.returncode:
            raise HleOverlayError(
                f"{spec.name} guest-behavior fixture failed: " +
                (run.stdout + run.stderr)[-5000:]
            )
        if run.stdout:
            print(run.stdout.rstrip())


def apply_runtime_sdk_overlays(ps3recomp_root: Path) -> None:
    """Apply the Android runtime SDK's overlays (fail-closed, fork hashes).

    The NDK build compiles this checkout's HLE sources beside the generated
    ppu_hle_nids.cpp; only the fork-sha overlay set applies here -- the lifter
    and the NID-table generator are lift-side tools, and the handler surface
    the fork absorbed is not patched twice.
    """
    root = Path(ps3recomp_root).resolve()
    _apply_file_overlays(root, SDK_ANDROID_FILE_OVERLAYS)
    _apply_file_overlays(root, RUNTIME_FILE_OVERLAYS)
    _apply_file_overlays(root, RUNTIME_COMPAT_FILE_OVERLAYS)


def main() -> int:
    import argparse

    parser = argparse.ArgumentParser(description="Apply/test the pinned verified HLE overlays")
    parser.add_argument("ps3recomp", type=Path)
    parser.add_argument("--target", choices=("lift", "android-runtime"), default="lift",
                        help="lift: the pinned toolkit checkout (lifter + NID overlays); "
                             "android-runtime: the fork runtime the NDK build compiles")
    args = parser.parse_args()
    try:
        if args.target == "android-runtime":
            # No fixture suite here: the fork's gen_hle_nids.py has not taken
            # the lift-side NID-mapping patch the suite replays, and the same
            # handler code has already passed its guest-behavior fixtures at
            # Recomp time on the pin. The application itself is the gate --
            # fail-closed on the fork's content hashes -- plus this explicit
            # re-check of every post-patch state.
            apply_runtime_sdk_overlays(args.ps3recomp)
            root = Path(args.ps3recomp).resolve()
            for overlay in (*RUNTIME_FILE_OVERLAYS, *RUNTIME_COMPAT_FILE_OVERLAYS):
                if _sha256((root / overlay.path).read_bytes()) != overlay.patched_sha256:
                    raise HleOverlayError(
                        "the runtime SDK overlay is not at its verified "
                        f"post-patch state ({overlay.path})")
            print("Verified runtime SDK overlays: "
                  + ", ".join(o.path for o in (*RUNTIME_FILE_OVERLAYS,
                                               *RUNTIME_COMPAT_FILE_OVERLAYS)))
            return 0
        nids = apply_verified_hle_overlays(args.ps3recomp)
        verify_hle_overlay_runtime(args.ps3recomp)
    except HleOverlayError as exc:
        print(f"HLE overlay verification failed: {exc}", file=sys.stderr)
        return 2
    print("Verified runtime HLE overlays: " + ", ".join(sorted(nids)))
    return 0


# ---------------------------------------------------------------------------
# ф17z: GetData emission logging (libs/input/cellPad.c). The menu ignored
# every injected press while cellPadGetData was the guest's LAST HLE call
# nonstop. This overlay prints what the guest actually receives: len + the
# digital button words, every 2000th call and EVERY call with any button set.
# If presses appear here and the menu still ignores them, the blindness is
# guest-side logic; if they never appear, the injection layers are broken.
# ---------------------------------------------------------------------------

_CELLPAD_LOG_OLD = r"""    {
        unsigned int ea = (unsigned int)(uintptr_t)data_guest;
        vm_write32((unsigned long long)ea + 0, (unsigned int)data->len);   /* len (s32) */"""
_CELLPAD_LOG_NEW = r"""    { static unsigned _gd_n = 0; ++_gd_n;
      unsigned _b1 = (unsigned)data->button[CELL_PAD_BTN_OFFSET_DIGITAL1];
      unsigned _b2 = (unsigned)data->button[CELL_PAD_BTN_OFFSET_DIGITAL2];
      if ((_b1 | _b2) || (_gd_n % 2000) == 0)
          printf("[cellPad] GetData#%u port%u len=%d btn=%04x%04x\n",
                 _gd_n, port_no, data->len, _b2, _b1);
    }
    /* ф17z.5: PS-кнопка. Packed-маска форка (DIGITAL2<<8)|DIGITAL1 не имеет
     * бита для PS (0x100 в packed занят L2). PS3_PAD_PS_MODE=1 трактует
     * бит 8 packed-маски как PS (CELL_PAD_CTRL_PS = 0x100 в DIGITAL1-слове,
     * RPCS3 pad_types.h), а не как L2: экраны "press the PS button" иначе
     * недостижимы синтетическим вводом. */
    { static int _psm = -1;
      if (_psm < 0) _psm = getenv("PS3_PAD_PS_MODE") ? 1 : 0;
      if (_psm) {
          unsigned _m = (unsigned)data->button[CELL_PAD_BTN_OFFSET_DIGITAL1] |
                        ((unsigned)data->button[CELL_PAD_BTN_OFFSET_DIGITAL2] << 8);
          if (_m & 0x100) {
              data->button[CELL_PAD_BTN_OFFSET_DIGITAL1] |= 0x100;   /* PS */
              data->button[CELL_PAD_BTN_OFFSET_DIGITAL2] &= ~0x01u;  /* не L2 */
          }
      } }
    {
        unsigned int ea = (unsigned int)(uintptr_t)data_guest;
        vm_write32((unsigned long long)ea + 0, (unsigned int)data->len);   /* len (s32) */"""

# ф17z.8: len-конвенция RPCS3 (8/20/24) против форка (8/24/28): игра поставила
# SENSOR_ON и может отбрасывать пакеты с "неправильной" длиной (SDK-канон 24).
_CELLPAD_LEN_OLD = r"""    {
        static int always = -1;
        if (always < 0) always = getenv("PAD_ALWAYS_CHANGE") ? 1 : 0;
        if (!always && port_no < PAD_MAX_HOST_PORTS && data->len) {
            if (!s_data_fresh[port_no]) data->len = 0;   /* nothing new: end the drain */
            else                        s_data_fresh[port_no] = 0;
        }
    }"""
_CELLPAD_LEN_NEW = r"""    {
        static int always = -1;
        if (always < 0) always = getenv("PAD_ALWAYS_CHANGE") ? 1 : 0;
        if (!always && port_no < PAD_MAX_HOST_PORTS && data->len) {
            if (!s_data_fresh[port_no]) data->len = 0;   /* nothing new: end the drain */
            else                        s_data_fresh[port_no] = 0;
        }
    }
    /* ф17z.8: PS3_PAD_LEN_RPC3=1 — len по RPCS3 (эталон SDK): SENSOR=24, PRESS=20. */
    { static int _lr = -1;
      if (_lr < 0) _lr = getenv("PS3_PAD_LEN_RPC3") ? 1 : 0;
      if (_lr && data->len > 0) {
          if (setting & CELL_PAD_SETTING_SENSOR_ON)      data->len = 24;
          else if (setting & CELL_PAD_SETTING_PRESS_ON)  data->len = 20;
      } }"""

# ф17z.8: PS3_PAD_ALLPORTS=1 — ввод и connected на все порты (гипотеза порта).
_CELLPAD_PORT_OLD = r"""    if (port_no >= PAD_MAX_HOST_PORTS || (!s_host_state[port_no].connected && port_no != 0)) {
        goto emit;   /* data stays zeroed -> len=0 */
    }"""
_CELLPAD_PORT_NEW = r"""    /* ф17z.8: PS3_PAD_ALLPORTS=1 — ввод/статус на ВСЕ порты. */
    { static int _ap = -1;
      if (_ap < 0) _ap = getenv("PS3_PAD_ALLPORTS") ? 1 : 0;
      if (_ap && port_no < PAD_MAX_HOST_PORTS && port_no != 0) {
          s_host_state[port_no].connected = 1;
          s_host_state[port_no].buttons |= s_host_state[0].buttons;
      } }
    if (port_no >= PAD_MAX_HOST_PORTS || (!s_host_state[port_no].connected && port_no != 0)) {
        goto emit;   /* data stays zeroed -> len=0 */
    }"""

# ф17z.8: GetInfo(v1) лог.
_CELLPAD_GI_OLD = r"""    pad_poll_backend();

    /* Present a virtual pad on port 0 when nothing physical is attached, the
     * same as cellPadGetInfo2 does."""
_CELLPAD_GI_NEW = r"""    pad_poll_backend();

    /* ф17z.8: лог GetInfo(v1) — что игра видит о падах (первые 5). */
    { static int _gi = 0; if (_gi < 5) { _gi++;
        printf("[cellPad] GetInfo(v1) #%d max=%u\n", _gi, (unsigned)s_max_connect); fflush(stdout); } }

    /* Present a virtual pad on port 0 when nothing physical is attached, the
     * same as cellPadGetInfo2 does."""

CELLPAD_EXTRA_PAIRS = (
    (_CELLPAD_LEN_OLD, _CELLPAD_LEN_NEW),
    (_CELLPAD_PORT_OLD, _CELLPAD_PORT_NEW),
    (_CELLPAD_GI_OLD, _CELLPAD_GI_NEW),
)

CELLPAD_LOG_FILE_OVERLAY = FileOverlay(
    path="libs/input/cellPad.c",
    base_sha256="ece0d1772e451943f047152a2afe642f8861ad5a5668f4705ea8f6ac768fa179",
    patched_sha256="1d741342f481cadd00bef02e907898a2cf437308cb2afada31be358a7c81309f",
    compile=False,
    replacements=(
        (_CELLPAD_LOG_OLD, _CELLPAD_LOG_NEW),
        *CELLPAD_EXTRA_PAIRS,
    ),
)
RUNTIME_COMPAT_FILE_OVERLAYS = (*RUNTIME_COMPAT_FILE_OVERLAYS, CELLPAD_LOG_FILE_OVERLAY)



# ---------------------------------------------------------------------------
# ф17z.9: stack verb support — dump the guest stack of every live thread from
# the debug console, so a "what is the title waiting on" question gets answered
# from the outside: the state-machine loop spins but never reacts to input or
# draws menu geometry; the guest call chain says which state is stuck.
# ---------------------------------------------------------------------------
_SYSPPU_STACK_OLD = r"""    lv2_syscall_register(tbl, SYS_PPU_THREAD_RENAME,              sys_ppu_thread_rename);
}
"""
_SYSPPU_STACK_NEW = r"""    lv2_syscall_register(tbl, SYS_PPU_THREAD_RENAME,              sys_ppu_thread_rename);
}

/* ф17z.9: debug-console "stack" verb: walk g_ppu_threads and dump each live
 * thread's guest stack (ppu_dump_guest_stack reads VM only -- safe from the
 * console thread). */
extern void ppu_dump_guest_stack(ppu_context*, const char*);
void ppu_debug_dump_all_stacks(void)
{
    for (int i = 0; i < PPU_THREAD_MAX; i++) {
        ppu_thread_info* t = &g_ppu_threads[i];
        if (t->state != PPU_THREAD_STATE_RUNNING && t->state != PPU_THREAD_STATE_DETACHED)
            continue;
        char tag[96];
        snprintf(tag, sizeof tag, "stackdump tid=%d name=\"%s\" prof_pc=0x%08X",
                 i + 1, t->name, (unsigned)t->prof_pc);
        ppu_dump_guest_stack(&t->ctx, tag);
    }
}
"""

_SYSPPU_QOS_OLD = r"""    fprintf(stderr, "[THREAD %llu] \"%s\" runs at THREAD_PRIORITY_HIGHEST\n",
                      (unsigned long long)info->ctx.thread_id, info->name);
              break;
          }
          list = end ? end + 1 : NULL;
      } }
#endif"""
_SYSPPU_QOS_NEW = r"""    fprintf(stderr, "[THREAD %llu] \"%s\" runs at THREAD_PRIORITY_HIGHEST\n",
                      (unsigned long long)info->ctx.thread_id, info->name);
              break;
          }
          list = end ? end + 1 : NULL;
      } }
#elif defined(__ANDROID__)
    /* B-022g: on Android a guest audio thread had NO priority boost (Switch,
     * Apple and Windows all have one), so the game's render threads put the
     * audio loop (_cellsurMixerMain, _sys_mixerSurBusReq) behind them during
     * heavy frames and it wrote its blocks late -- "[audio-gap] ... not
     * written in time" in the device log of 24.12, up to 14 gaps per 5 s.
     * On the PS3 the guest's priorities are strict, so its audio loop runs
     * the moment it wakes; here every guest thread is equal. Any thread whose
     * name contains "mix" or "audio" (the titles name their audio threads) is
     * raised to URGENT_AUDIO, the priority Android gives its own audio
     * callbacks; PPU_QOS_INTERACTIVE=<prefix>[,<prefix>...] overrides the
     * choice, PPU_AUDIO_PRIO=0 turns the default off. setpriority() is what
     * android_set_thread_priority() calls underneath and is how this very
     * codebase already sets priorities on Android. */
    { int want = 0;
      const char* lst = getenv("PPU_QOS_INTERACTIVE");
      if (lst) {
          while (*lst) {
              const char* end = strchr(lst, ',');
              const size_t n = end ? (size_t)(end - lst) : strlen(lst);
              if (n && strncmp(info->name, lst, n) == 0) { want = 1; break; }
              lst = end ? end + 1 : NULL;
          }
      } else {
          const char* off = getenv("PPU_AUDIO_PRIO");
          if (!(off && off[0] == '0')) {
              for (const char* q = info->name; *q; q++) {
                  if ((q[0]=='m'||q[0]=='M') && (q[1]=='i'||q[1]=='I') && (q[2]=='x'||q[2]=='X')) { want = 1; break; }
                  if ((q[0]=='a'||q[0]=='A') && (q[1]=='u'||q[1]=='U') && (q[2]=='d'||q[2]=='D') && (q[3]=='i'||q[3]=='I') && (q[4]=='o'||q[4]=='O')) { want = 1; break; }
              }
          }
      }
      if (want) {
          int rc = setpriority(PRIO_PROCESS, (id_t)syscall(SYS_gettid), -19);
          fprintf(stderr, "[THREAD %llu] \"%s\" runs at URGENT_AUDIO (rc=%d)\n",
                  (unsigned long long)info->ctx.thread_id, info->name, rc);
      } }
#endif"""

_SYSPPU_INC_OLD = """#include <string.h>
#include <stdio.h>
#include <stdlib.h>   /* getenv (else return value truncated to int on x64) */"""
_SYSPPU_INC_NEW = """#include <string.h>
#include <stdio.h>
#include <stdlib.h>   /* getenv (else return value truncated to int on x64) */
#if defined(__ANDROID__)
#include <sys/resource.h>   /* B-022g: the audio threads' URGENT_AUDIO priority (setpriority) */
#include <sys/syscall.h>
#include <unistd.h>
#endif"""

SYSPPU_STACK_FILE_OVERLAY = FileOverlay(
    path="runtime/syscalls/sys_ppu_thread.c",
    base_sha256="351f2607bd580a3962352f1aa3398dd41043d24b82f38fb95805efcb17d27ee4",
    patched_sha256="8a321a3596b8f19a280da98ddbbd2c3a28752320ca46a3421a668fb9af64c961",
    compile=False,
    replacements=(
        (_SYSPPU_STACK_OLD, _SYSPPU_STACK_NEW),
        (_SYSPPU_QOS_OLD, _SYSPPU_QOS_NEW),
        (_SYSPPU_INC_OLD, _SYSPPU_INC_NEW),
    ),
)
RUNTIME_COMPAT_FILE_OVERLAYS = (*RUNTIME_COMPAT_FILE_OVERLAYS, SYSPPU_STACK_FILE_OVERLAY)



# --- B-022g: the pacer's HI watermark follows the configured audio buffer ---
AUDIO_PACE_HI_FILE_OVERLAY = FileOverlay(
    path="libs/audio/audio_pace.h",
    base_sha256="cc6bf00ae3597d5219bef38908d2a9a636658c5c58fc87f20e3adc950e17d625",
    patched_sha256="76e53977876ce94ae7a3abb55dcdfc3f16a7b9b9abe45b8735665c19c39ab48a",
    compile=False,
    replacements=(
        (
            """static inline audio_pace_decision audio_pace_decide(audio_pace_state* state, uint64_t now_ns,
                                                    uint32_t queued_blocks, bool has_device)
{
    audio_pace_decision dec;
    dec.action = AUDIO_PACE_ACTION_MIX;
    dec.deadline_ns = 0;
    dec.sleep_ns = 0;
    dec.reanchored = false;

    uint64_t deadline = audio_pace_deadline(state);
    const uint64_t stall_ns = (AUDIO_PACE_STALL_PERIODS * AUDIO_PACE_PERIOD_NUM_NS) / AUDIO_PACE_PERIOD_DENOM;

    if (now_ns > deadline && now_ns - deadline > stall_ns) {
        state->anchor_ns = now_ns;
        state->period_idx = 0;
        state->reanchor_count++;
        dec.reanchored = true;
        deadline = now_ns;
    }

    if (has_device && now_ns < deadline && queued_blocks < AUDIO_PACE_QUEUE_LO_BLOCKS) {
        if (state->anchor_ns != now_ns) {
            state->anchor_ns = now_ns;
            state->reanchor_count++;
            dec.reanchored = true;
        }
        state->period_idx = 1;
        return dec;
    }

    if (now_ns < deadline) {
        dec.action = AUDIO_PACE_ACTION_SLEEP;
        dec.deadline_ns = deadline;
        dec.sleep_ns = deadline - now_ns;
        return dec;
    }

    state->period_idx++;
    if (has_device && queued_blocks >= AUDIO_PACE_QUEUE_HI_BLOCKS)
        dec.action = AUDIO_PACE_ACTION_SKIP;
    return dec;
}""",
            """static inline audio_pace_decision audio_pace_decide_hi(audio_pace_state* state, uint64_t now_ns,
                                                       uint32_t queued_blocks, bool has_device,
                                                       uint32_t hi_blocks)
{
    audio_pace_decision dec;
    dec.action = AUDIO_PACE_ACTION_MIX;
    dec.deadline_ns = 0;
    dec.sleep_ns = 0;
    dec.reanchored = false;

    uint64_t deadline = audio_pace_deadline(state);
    const uint64_t stall_ns = (AUDIO_PACE_STALL_PERIODS * AUDIO_PACE_PERIOD_NUM_NS) / AUDIO_PACE_PERIOD_DENOM;

    if (now_ns > deadline && now_ns - deadline > stall_ns) {
        state->anchor_ns = now_ns;
        state->period_idx = 0;
        state->reanchor_count++;
        dec.reanchored = true;
        deadline = now_ns;
    }

    if (has_device && now_ns < deadline && queued_blocks < AUDIO_PACE_QUEUE_LO_BLOCKS) {
        if (state->anchor_ns != now_ns) {
            state->anchor_ns = now_ns;
            state->reanchor_count++;
            dec.reanchored = true;
        }
        state->period_idx = 1;
        return dec;
    }

    if (now_ns < deadline) {
        dec.action = AUDIO_PACE_ACTION_SLEEP;
        dec.deadline_ns = deadline;
        dec.sleep_ns = deadline - now_ns;
        return dec;
    }

    state->period_idx++;
    /* B-022g: the HI watermark is the caller's configured queue depth
     * (PS3_AUDIO_BUF_MS), not the fixed 6 blocks -- see cellAudio.c. */
    if (has_device && queued_blocks >= hi_blocks)
        dec.action = AUDIO_PACE_ACTION_SKIP;
    return dec;
}

/* The original entry point, kept for every caller that wants the default HI. */
static inline audio_pace_decision audio_pace_decide(audio_pace_state* state, uint64_t now_ns,
                                                    uint32_t queued_blocks, bool has_device)
{
    return audio_pace_decide_hi(state, now_ns, queued_blocks, has_device, AUDIO_PACE_QUEUE_HI_BLOCKS);
}""",
        ),
    ),
)
RUNTIME_COMPAT_FILE_OVERLAYS = (*RUNTIME_COMPAT_FILE_OVERLAYS, AUDIO_PACE_HI_FILE_OVERLAY)


if __name__ == "__main__":
    raise SystemExit(main())
# ---------------------------------------------------------------------------
# Android pre-rotation of the ENGINE's Vulkan present (the active Android
# path: PS3RECOMP_VULKAN_ENGINE_SDL -> rsx_vulkan_engine.c, which includes
# this file). An Android landscape window reports currentTransform
# ROTATE_90/270; drawing upright into the buffer shows the game sideways
# (verified on TECNO Spark Go 1, Mali-G57). The overlay decides the
# pre-rotation at swap-chain creation, lays the present out on the upright
# canvas and encodes the turn into the blit's destination rectangle,
# falling back to IDENTITY when a driver reports a landscape extent it
# cannot pre-rotate into. PS3RECOMP_VK_ROT=90|270|180 overrides.
# ---------------------------------------------------------------------------

