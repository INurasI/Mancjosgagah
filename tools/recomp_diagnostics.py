"""Safe, compact diagnostic summaries for GitHub Actions annotations."""
from __future__ import annotations

import re

_GROUP_PATTERN = re.compile(r"op[0-9A-F]{2}(?:_(?:vx|xo|sub|ds)[0-9A-F]{1,3})?")
_MNEMONIC_PATTERN = re.compile(r"[A-Za-z0-9_.+-]{1,32}")
_MAX_ANNOTATION_CHARS = 3500


def _count(value: object) -> str:
    if isinstance(value, int) and not isinstance(value, bool) and value >= 0:
        return str(value)
    return "unknown"


def _mnemonic_summary(value: object) -> str:
    if not isinstance(value, dict):
        return "none"
    pairs = [
        (mnemonic, count)
        for mnemonic, count in value.items()
        if isinstance(mnemonic, str)
        and _MNEMONIC_PATTERN.fullmatch(mnemonic)
        and isinstance(count, int)
        and not isinstance(count, bool)
        and count > 0
    ]
    pairs.sort(key=lambda item: (-item[1], item[0]))
    if not pairs:
        return "none"
    return ",".join(f"{mnemonic}:{count}" for mnemonic, count in pairs[:6])


def format_opcode_family_detail_summaries(module: object, label: object) -> list[str]:
    """Format up to 32 family aggregates into bounded notices, never raw words.

    GitHub truncates an annotation message at 4096 characters. This function
    keeps each message below 3500 characters and validates every dynamic field.
    Raw instruction words, addresses, and generated source are never included.
    """
    if not isinstance(module, dict):
        return []
    groups = module.get("unsupported_instruction_opcode_groups", {})
    details = module.get("unsupported_instruction_opcode_group_details", {})
    if not isinstance(groups, dict) or not isinstance(details, dict):
        return []

    pairs = [
        (name, count)
        for name, count in groups.items()
        if isinstance(name, str)
        and _GROUP_PATTERN.fullmatch(name)
        and isinstance(count, int)
        and not isinstance(count, bool)
        and count > 0
    ]
    pairs.sort(key=lambda item: (-item[1], item[0]))

    safe_label = re.sub(r"[^A-Za-z0-9_.-]", "?", str(label))[:64] or "module"
    decoder_available = (
        isinstance(module.get("unsupported_instruction_reference_decoder"), str)
        and bool(module["unsupported_instruction_reference_decoder"])
    )
    rendered = []
    for group, todo_count in pairs[:32]:
        detail = details.get(group)
        if not isinstance(detail, dict):
            continue
        if decoder_available:
            reference = (
                f"{_count(detail.get('reference_decoded_count'))} recognized/"
                f"{_count(detail.get('reference_unrecognized_count'))} unrecognized"
            )
        else:
            reference = "unavailable"
        rendered.append(
            f"{group}(TODO={todo_count};"
            f"distinct={_count(detail.get('distinct_encoding_count'))};"
            f"zero={_count(detail.get('zero_encoding_count'))};"
            f"max-repeat={_count(detail.get('max_encoding_repeat_count'))};"
            f"reference={reference};"
            "generic-QEMU-ATTN-exact-pattern="
            f"{_count(detail.get('generic_qemu_attn_exact_pattern_match_count'))};"
            f"mnemonics={_mnemonic_summary(detail.get('reference_decoded_mnemonics'))})"
        )

    if not rendered:
        return []

    prefix = f"{safe_label}; family-details: "
    chunks: list[list[str]] = []
    current: list[str] = []
    for item in rendered:
        candidate = prefix + " | ".join([*current, item])
        if current and len(candidate) > _MAX_ANNOTATION_CHARS - 32:
            chunks.append(current)
            current = [item]
        else:
            current.append(item)
    if current:
        chunks.append(current)

    total = len(chunks)
    return [
        f"{safe_label}; family-details {index}/{total}: " + " | ".join(chunk)
        for index, chunk in enumerate(chunks, start=1)
    ]
