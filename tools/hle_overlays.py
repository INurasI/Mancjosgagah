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
# Android SDK overlay (Stage 3): Bionic is not glibc, and the pinned runtime
# was written for Linux/macOS/Windows hosts.  Two gaps remain after a
# bionic-export sweep over every undefined symbol of the host build (SDK +
# lifted modules):
# 1. libs/spurs/cellFiber.c switches host contexts through
#    getcontext/makecontext/swapcontext/setcontext, which Bionic does not
#    implement.  The overlay adds an __ANDROID__ branch that mirrors the
#    reference port's approach (timboat/demons-souls-recomp
#    ps3recomp-local.patch, MIT): host_create reports failure ("no fibers on
#    Android") exactly like the no-host-stack path already does, resume/yield
#    abort (an ended fiber is never resumed) and fiber_leave leaves the switch
#    out.
# 2. runtime/platform/win32_compat.c applies thread affinity with
#    pthread_setaffinity_np (glibc; bionic only since API 36).  The overlay
#    routes Android to sched_setaffinity(pthread_gettid_np(pt), ...) -- the
#    thread's kernel tid takes the same mask -- mirroring the reference port.
# The sweep is symbol-level, so these are the only libc entry points the
# Android build is missing; every other undefined symbol is either internal to
# the SDK or resolved by bionic headers (e.g. errno/tolower macros expand
# differently on the host).  Host (Linux/macOS/Windows) compile output is
# byte-identical: every new line sits inside an #if defined(__ANDROID__)
# branch.  Verified by compiling each patched file in
# _verify_sdk_android_overlays (host path) and by an __ANDROID__ syntax-only
# pass with the full include graph.
# ---------------------------------------------------------------------------

CELLFIBER_FIBER_BACKEND_ELSE_OLD = (
    "static void host_yield(Fiber* f)\n"
    "{\n"
    "    ps3_host_fiber_yield(&f->host);\n"
    "}\n"
    "#else\n"
)
CELLFIBER_FIBER_BACKEND_ELSE_NEW = (
    "static void host_yield(Fiber* f)\n"
    "{\n"
    "    ps3_host_fiber_yield(&f->host);\n"
    "}\n"
    "#elif defined(__ANDROID__)\n"
    "/* Bionic has no getcontext / makecontext / swapcontext. No fibers on Android\n"
    " * for now: CreateFiber fails exactly as it does when the host stack cannot\n"
    " * be had (the title does not import libfiber). */\n"
    "static int host_create(Fiber* f)\n"
    "{\n"
    "    (void)f;\n"
    '    fprintf(stderr, "[cellFiber] no fibers on Android (no ucontext in bionic): CreateFiber fails\\n");\n'
    "    return 0;\n"
    "}\n"
    "static void host_destroy(Fiber* f) { (void)f; }\n"
    "static void host_resume(Sched* s, Fiber* f) { (void)s; (void)f; abort(); }\n"
    "static void host_yield(Fiber* f) { (void)f; abort(); }\n"
    "#else\n"
)

CELLFIBER_FIBER_LEAVE_OLD = (
    "#ifdef _WIN32\n"
    "    SwitchToFiber(f->sched->back);\n"
    "#elif PS3RECOMP_FIBER_HOST_AARCH64\n"
    "    ps3_host_fiber_exit(&f->host);\n"
    "#else\n"
    "    setcontext(&f->sched->back);\n"
    "#endif\n"
)
CELLFIBER_FIBER_LEAVE_NEW = (
    "#ifdef _WIN32\n"
    "    SwitchToFiber(f->sched->back);\n"
    "#elif PS3RECOMP_FIBER_HOST_AARCH64\n"
    "    ps3_host_fiber_exit(&f->host);\n"
    "#elif defined(__ANDROID__)\n"
    "    (void)f;\n"
    "#else\n"
    "    setcontext(&f->sched->back);\n"
    "#endif\n"
)

WIN32COMPAT_AFFINITY_OLD = (
    "    cpu_set_t set; CPU_ZERO(&set);\n"
    "    for (unsigned i = 0; i < 8 * sizeof mask && i < CPU_SETSIZE; i++)\n"
    "        if (mask & ((DWORD_PTR)1 << i)) CPU_SET(i, &set);\n"
    "    pthread_setaffinity_np(pt, sizeof set, &set);\n"
    "#else\n"
)
WIN32COMPAT_AFFINITY_NEW = (
    "    cpu_set_t set; CPU_ZERO(&set);\n"
    "    for (unsigned i = 0; i < 8 * sizeof mask && i < CPU_SETSIZE; i++)\n"
    "        if (mask & ((DWORD_PTR)1 << i)) CPU_SET(i, &set);\n"
    "#  if defined(__ANDROID__)\n"
    "    /* Bionic has pthread_setaffinity_np only from API 36; the thread's kernel\n"
    "     * tid takes the same mask. */\n"
    "    sched_setaffinity(pthread_gettid_np(pt), sizeof set, &set);\n"
    "#  else\n"
    "    pthread_setaffinity_np(pt, sizeof set, &set);\n"
    "#  endif\n"
    "#else\n"
)

CELLPAD_TOUCH_OLD = "static void pad_poll_backend(void)\n{\n"
CELLPAD_TOUCH_NEW = (
    "#if defined(__ANDROID__)\n"
    "/* Android: the on-screen controls (android/.../TouchControls.java, through\n"
    " * android_main.cpp's JNI) as one more input source on port 0, merged after\n"
    " * the real pads: buttons OR-ed, a stick the touch moves wins over the others'\n"
    " * idle axes. buttons: CELL_PAD_CTRL_*; sticks: lx | ly << 8 | rx << 16 |\n"
    " * ry << 24, 0 = left/up, 128 centre, 255 = right/down. Written by the UI\n"
    " * thread, read here: one atomic word each. */\n"
    "static uint32_t s_touch_btns;\n"
    "static uint32_t s_touch_sticks = 0x80808080u;\n"
    "void ps3_pad_touch_set(uint32_t buttons, uint32_t sticks)\n"
    "{\n"
    "    __atomic_store_n(&s_touch_btns, buttons & 0xFFFFu, __ATOMIC_RELEASE);\n"
    "    __atomic_store_n(&s_touch_sticks, sticks, __ATOMIC_RELEASE);\n"
    "}\n"
    "\n"
    "static void pad_merge_touch(void)\n"
    "{\n"
    "    const uint32_t tb = __atomic_load_n(&s_touch_btns, __ATOMIC_ACQUIRE);\n"
    "    const uint32_t ts = __atomic_load_n(&s_touch_sticks, __ATOMIC_ACQUIRE);\n"
    "    if (!tb && ts == 0x80808080u) return;   /* nothing touched */\n"
    "    PadHostState* hs = &s_host_state[0];\n"
    "    int lx = (int)(ts & 255), ly = (int)(ts >> 8 & 255);\n"
    "    int rx = (int)(ts >> 16 & 255), ry = (int)(ts >> 24);\n"
    "    if (!hs->connected) {\n"
    "        hs->connected = 1;\n"
    "        hs->buttons = 0;\n"
    "        hs->analog_lx = hs->analog_ly = hs->analog_rx = hs->analog_ry = 128;\n"
    "        hs->trigger_l2 = hs->trigger_r2 = 0;\n"
    "    }\n"
    "    if (lx == 128) lx = hs->analog_lx;      /* the touch left a stick: the others' axes stand */\n"
    "    if (ly == 128) ly = hs->analog_ly;\n"
    "    if (rx == 128) rx = hs->analog_rx;\n"
    "    if (ry == 128) ry = hs->analog_ry;\n"
    "    const u16 b = (u16)(hs->buttons | tb);\n"
    "    hs->buttons = b;\n"
    "    hs->analog_lx = (u8)lx; hs->analog_ly = (u8)ly;\n"
    "    hs->analog_rx = (u8)rx; hs->analog_ry = (u8)ry;\n"
    "    hs->press_up       = (b & CELL_PAD_CTRL_UP)       ? 255 : 0;\n"
    "    hs->press_down     = (b & CELL_PAD_CTRL_DOWN)     ? 255 : 0;\n"
    "    hs->press_left     = (b & CELL_PAD_CTRL_LEFT)     ? 255 : 0;\n"
    "    hs->press_right    = (b & CELL_PAD_CTRL_RIGHT)    ? 255 : 0;\n"
    "    hs->press_triangle = (b & CELL_PAD_CTRL_TRIANGLE) ? 255 : 0;\n"
    "    hs->press_circle   = (b & CELL_PAD_CTRL_CIRCLE)   ? 255 : 0;\n"
    "    hs->press_cross    = (b & CELL_PAD_CTRL_CROSS)    ? 255 : 0;\n"
    "    hs->press_square   = (b & CELL_PAD_CTRL_SQUARE)   ? 255 : 0;\n"
    "}\n"
    "#endif\n"
    "\n"
    "static void pad_poll_backend(void)\n"
    "{\n"
)

CELLPAD_MERGE_CALL_OLD = (
    "    if (!s_host_state[0].connected) pad_poll_keyboard();\n"
    "    pad_track_assign();\n"
    "    pad_unlock();\n"
)
CELLPAD_MERGE_CALL_NEW = (
    "    if (!s_host_state[0].connected) pad_poll_keyboard();\n"
    "#if defined(__ANDROID__)\n"
    "    pad_merge_touch();\n"
    "#endif\n"
    "    pad_track_assign();\n"
    "    pad_unlock();\n"
)

CELLAUDIO_WATCH_OLD = (
    "static SDL_AudioDeviceID s_sdl_audio_dev = 0;\n"
    "\n"
    "static int audio_backend_init(void)\n"
    "{\n"
)
CELLAUDIO_WATCH_NEW = (
    "static SDL_AudioDeviceID s_sdl_audio_dev = 0;\n"
    "\n"
    "#if defined(__ANDROID__)\n"
    "/* Android: SDL pauses the audio device while the app is in the background, and\n"
    " * the mixer kept queueing (14 s of sound queued after a minute away). The\n"
    " * blocks made meanwhile are dropped, and what was queued goes when the app is\n"
    " * back. The event watch runs on the thread that sends the events. */\n"
    "static volatile int s_sdl_audio_bg = 0;\n"
    "static int SDLCALL audio_android_event_watch(void* ud, SDL_Event* e)\n"
    "{\n"
    "    (void)ud;\n"
    "    if (e->type == SDL_APP_WILLENTERBACKGROUND) {\n"
    "        __atomic_store_n(&s_sdl_audio_bg, 1, __ATOMIC_RELEASE);\n"
    "    } else if (e->type == SDL_APP_DIDENTERFOREGROUND) {\n"
    "        if (s_sdl_audio_dev) SDL_ClearQueuedAudio(s_sdl_audio_dev);\n"
    "        __atomic_store_n(&s_sdl_audio_bg, 0, __ATOMIC_RELEASE);\n"
    "    }\n"
    "    return 0;\n"
    "}\n"
    "#endif\n"
    "\n"
    "static int audio_backend_init(void)\n"
    "{\n"
)
CELLAUDIO_ADD_OLD = "    SDL_PauseAudioDevice(s_sdl_audio_dev, 0); /* Start playback */\n    return 0;\n"
CELLAUDIO_ADD_NEW = (
    "#if defined(__ANDROID__)\n"
    "    SDL_AddEventWatch(audio_android_event_watch, NULL);\n"
    "#endif\n"
    "    SDL_PauseAudioDevice(s_sdl_audio_dev, 0); /* Start playback */\n"
    "    return 0;\n"
)
CELLAUDIO_DEL_OLD = (
    "static void audio_backend_shutdown(void)\n"
    "{\n"
    "    if (s_sdl_audio_dev) {\n"
    "        SDL_CloseAudioDevice(s_sdl_audio_dev);\n"
)
CELLAUDIO_DEL_NEW = (
    "static void audio_backend_shutdown(void)\n"
    "{\n"
    "    if (s_sdl_audio_dev) {\n"
    "#if defined(__ANDROID__)\n"
    "        SDL_DelEventWatch(audio_android_event_watch, NULL);\n"
    "#endif\n"
    "        SDL_CloseAudioDevice(s_sdl_audio_dev);\n"
)
CELLAUDIO_DROP_OLD = (
    "static void audio_backend_submit(const float* stereo_samples, u32 num_samples)\n"
    "{\n"
    "    if (s_sdl_audio_dev) {\n"
)
CELLAUDIO_DROP_NEW = (
    "static void audio_backend_submit(const float* stereo_samples, u32 num_samples)\n"
    "{\n"
    "#if defined(__ANDROID__)\n"
    "    if (__atomic_load_n(&s_sdl_audio_bg, __ATOMIC_ACQUIRE)) return;   /* in the background: dropped */\n"
    "#endif\n"
    "    if (s_sdl_audio_dev) {\n"
)

SDK_ANDROID_FILE_OVERLAYS = (
    FileOverlay(
        path="libs/audio/cellAudio.c",
        base_sha256="0fb012570fd42f782e9f5954ffe6b5342268837e0485fdee8d31023e9af70895",
        patched_sha256="c30a57ea7b242ccfc68dd1c74f49f9b06f304a1b598ed4825ba75ecf5042fc65",
        replacements=(
            (CELLAUDIO_WATCH_OLD, CELLAUDIO_WATCH_NEW),
            (CELLAUDIO_ADD_OLD, CELLAUDIO_ADD_NEW),
            (CELLAUDIO_DEL_OLD, CELLAUDIO_DEL_NEW),
            (CELLAUDIO_DROP_OLD, CELLAUDIO_DROP_NEW),
        ),
        compile=False,   # needs SDL2 headers; compiled for real by the Android build
    ),
    FileOverlay(
        path="libs/input/cellPad.c",
        base_sha256="bbcdf5ab3adff71e74e23839ce3761a754061dea9aceff962e2671ecc6325b6c",
        patched_sha256="b92a3cadedbdab99adc3e167315f4af3d8ba5aa56f6cd5dfc1f37d03076f348a",
        replacements=(
            (CELLPAD_TOUCH_OLD, CELLPAD_TOUCH_NEW),
            (CELLPAD_MERGE_CALL_OLD, CELLPAD_MERGE_CALL_NEW),
        ),
        compile=False,   # needs SDL2 headers; compiled for real by the Android build
    ),
    FileOverlay(
        path="runtime/platform/win32_compat.c",
        base_sha256="d300c8ced0be52f030b3af7abd0b74504d692511da5fd36a589cbf5949c1ef7f",
        patched_sha256="08102d634f7daadd675dcb34c6bfcf96ebc154254118bbd4d4e7ac043ad06fc4",
        replacements=(
            (WIN32COMPAT_AFFINITY_OLD, WIN32COMPAT_AFFINITY_NEW),
        ),
    ),
    FileOverlay(
        path="libs/spurs/cellFiber.c",
        base_sha256="d9896247f4c875e662e7662174ce5289f17ce4e548319d049721a02296cf6763",
        patched_sha256="efe6d3fa79d065f6b13f70d7c552337b1e98bc103db463aaa086ebe69be28f7e",
        replacements=(
            (CELLFIBER_FIBER_BACKEND_ELSE_OLD, CELLFIBER_FIBER_BACKEND_ELSE_NEW),
            (CELLFIBER_FIBER_LEAVE_OLD, CELLFIBER_FIBER_LEAVE_NEW),
        ),
    ),
)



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
        patched_sha256="8e20312fa035c7c76348b84af75fb831f1f8cb156807ad95071951a5bd867029",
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

s32 cellSailDescriptorSetEs(void) { return CELL_OK; }
s32 cellSailPlayerInitialize(void) { return CELL_OK; }
s32 cellSailGraphicsAdapterPtsToTimePosition(void) { return CELL_OK; }
s32 cellSailGraphicsAdapterUpdateAvSync(void) { return CELL_OK; }
s32 cellSailPlayerReplaceEventHandler(void) { return CELL_OK; }
s32 cellSailSoundAdapterPtsToTimePosition(void) { return CELL_OK; }
s32 cellSailMp4MovieGetMovieInfo(void) { return CELL_OK; }
s32 cellSailDescriptorOpen(void) { return CELL_OK; }
s32 cellSailMp4MovieGetTrackByTypeAndIndex(void) { return CELL_OK; }
s32 cellSailAviMovieGetStreamByTypeAndIndex(void) { return CELL_OK; }
s32 cellSailSoundAdapterUpdateAvSync(void) { return CELL_OK; }
s32 cellSailGraphicsAdapterGetFrame(u32 pSelf, u32 pInfo)
{
    (void)pSelf; (void)pInfo;  /* RPCS3: no state checks, frame info untouched */
    return CELL_OK;
}
s32 cellSailFutureGet(u32 pSelf, u64 timeout, u32 pResult)
{
    (void)pSelf; (void)timeout; (void)pResult;
    return CELL_OK;
}
s32 cellSailFutureInitialize(u32 pSelf) { (void)pSelf; return CELL_OK; }
s32 cellSailFutureFinalize(u32 pSelf) { (void)pSelf; return CELL_OK; }
s32 cellSailFutureSet(u32 pSelf, s32 result)
{
    (void)pSelf; (void)result;
    return CELL_OK;
}
s32 cellSailPlayerSetPaused(u32 pSelf, s32 paused)
{
    (void)pSelf; (void)paused;  /* RPCS3 does not write the paused flag */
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
    return CELL_OK;
}

s32 cellSailSoundAdapterFinalize(u32 pSelf)
{
    return sail_overlay_adapter_finalize(pSelf);
}

s32 cellSailGraphicsAdapterFinalize(u32 pSelf)
{
    return sail_overlay_adapter_finalize(pSelf);
}

s32 cellSailSoundAdapterGetFrame(u32 pSelf, u32 samples, u32 pInfo)
{
    (void)pInfo;  /* RPCS3 leaves the frame info untouched */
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
    if (!vm_base || !pSelf)
        return 0;
    return (s32)vm_read32(pSelf + SAIL_PLAYER_DESCRIPTORS_OFF);
}

s32 cellSailPlayerFinalize(u32 pSelf)
{
    u32 sAdapter, gAdapter;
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
        patched_sha256="23199489b7bd99c7525fa60e375c8d4a29519a1caa5c7311b77eb9f6eb0c7d81",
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
