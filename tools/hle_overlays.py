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

LIFTER_FILE_OVERLAYS = (
    FileOverlay(
        path="tools/ppu_lifter.py",
        base_sha256="471c73de98e35df4255cdab7bd6a4bb7cab59c70164565d0453a6281f384947d",
        patched_sha256="b7f16fc0b597b54908233e14f6a715c4bcd2d83f3b774231b0215726a29e69ce",
        replacements=((LIFTER_MCRFS_EMIT_OLD, LIFTER_MCRFS_EMIT_NEW),),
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
)

# Every NID whose guest behavior and generated registration the verifier has
# proven.  The recompile inventory counts exactly these as resolved handlers.
HLE_OVERLAY_NIDS = frozenset(
    nid for spec in OVERLAY_SPECS for nid, _symbol in spec.registrations
)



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
    """Apply every audited overlay and return its verified NID set."""
    root = Path(ps3recomp_root).resolve()
    for spec in OVERLAY_SPECS:
        _apply_file_overlays(root, spec.overlays)
    _apply_file_overlays(root, LIFTER_FILE_OVERLAYS)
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
        _verify_overlay_guest_behavior(root, spec, compiler, cxx, generator)

    _verify_lifter_record_probe(root)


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

    with tempfile.TemporaryDirectory(prefix=f"{spec.name.lower()}-hle-test-") as temporary_dir:
        temporary = Path(temporary_dir)
        all_table = temporary / "ppu_hle_nids_all.cpp"
        module_table = temporary / f"ppu_hle_nids_{spec.module}.cpp"
        for table, modules in ((all_table, ("--all",)), (module_table, (spec.module,))):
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

        # Link the real generated module registration TU against the patched
        # C implementation and a tiny registration sink. The fixture then calls
        # the registered handler using ppu_hle.cpp's eight-uint64 adapter shape.
        module_table_object = temporary / f"ppu_hle_nids_{spec.module}.o"
        compile_module_table = cxx + [
            "-std=c++20", "-c", str(module_table), "-o", str(module_table_object),
        ]
        try:
            compiled_module = subprocess.run(
                compile_module_table, capture_output=True, text=True, check=False)
        except OSError as exc:
            raise HleOverlayError(
                f"could not compile {spec.name} HLE registration table: {exc}") from exc
        if compiled_module.returncode or not module_table_object.is_file():
            raise HleOverlayError(
                f"{spec.name} HLE registration table did not compile: " +
                (compiled_module.stdout + compiled_module.stderr)[-5000:]
            )

        fixture_object = temporary / f"{fixture.stem}.o"
        source_path = (root / spec.source_path).as_posix()
        compile_fixture = compiler + [
            "-std=gnu17", "-w", "-I", str(root / "include"),
            f'-D{spec.source_define}="{source_path}"',
            "-c", str(fixture), "-o", str(fixture_object),
        ]
        try:
            compiled_fixture = subprocess.run(
                compile_fixture, capture_output=True, text=True, check=False)
        except OSError as exc:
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
        try:
            linked = subprocess.run(link, capture_output=True, text=True, check=False)
        except OSError as exc:
            raise HleOverlayError(f"could not link {spec.name} HLE fixture: {exc}") from exc
        if linked.returncode or not executable.is_file():
            raise HleOverlayError(
                f"{spec.name} implementation and generated HLE table did not link: " +
                (linked.stdout + linked.stderr)[-5000:]
            )
        try:
            run = subprocess.run([str(executable)], capture_output=True, text=True, check=False)
        except OSError as exc:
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
