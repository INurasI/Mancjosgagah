# HLE NID symbol research

## Scope and confidence

This is a diagnostic mapping for the 42 original `(library, NID)` pairs first
reported by real Recomp run `48326840846`. Run `48334334330` still showed all 42
unresolved; after the runtime-inventory correction, run `48338786385` reports 36
remaining unresolved pairs. Six were already boot-wired context handlers, not new
symbol-based implementations. Names are **symbol candidates only**. A name match
does not prove that `ps3recomp` contains a handler, that a third-party emulator's
implementation matches retail behavior, or that an import can be marked resolved.
This symbol map itself does not change handler counts or Stage 2 gate conditions.

`tools/hle_nid_symbols.json` stores the candidates and source provenance. Its loader
recomputes every NID from the symbol name and pinned PS3 suffix; a bad or duplicate
entry is rejected. The recompile manifest may attach `symbol_candidate` to an
unresolved edge, but the edge remains `unresolved` until an actual handler is
registered. Actions annotations show `library:NID=symbol-candidate` only; they do
not include PPU instruction words or memory addresses.

## Mapping evidence

RPCS3's pinned source computes the NID as SHA-1 of the symbol name plus the
16-byte suffix, then interprets the first four digest bytes as a little-endian
integer ([`ppu_generate_id`](https://github.com/RPCS3/rpcs3/blob/6868dfc2b02e74b36bacfecb4ff3fb76b2c3808d/rpcs3/Emu/Cell/PPUModule.cpp#L58-L74));
`REG_FUNC` derives the registered NID from the function name
([macro](https://github.com/RPCS3/rpcs3/blob/6868dfc2b02e74b36bacfecb4ff3fb76b2c3808d/rpcs3/Emu/Cell/PPUModule.h#L327-L333)).
Thirty-seven names below match explicit registrations in that source snapshot.
The remaining five `sysPrxForUser` candidates come from the built-in library/name
entries in pinned [`ps3recomp/tools/nid_database.py`](https://github.com/sp00nznet/ps3recomp/blob/e85647a33ce5f9391788f0e3f52ab395a7fe6a89/tools/nid_database.py).
These are useful source-level name matches, not official SDK documentation or
behavior proof.

## Candidates

| Library | NID | Candidate name | Source |
|---|---|---|---|
| `cellGcmSys` | `15BAE46B` | `_cellGcmInitBody` | RPCS3 registration |
| `cellGcmSys` | `3A33C1FD` | `_cellGcmFunc15` | RPCS3 registration |
| `cellL10n` | `2AD091C6` | `UCS2stoUTF8s` | RPCS3 registration |
| `cellL10n` | `A298CAD2` | `l10n_convert_str` | RPCS3 registration |
| `cellL10n` | `CC1633CC` | `l10n_get_converter` | RPCS3 registration |
| `cellPamf` | `28B4E2C1` | `cellPamfReaderSetStreamWithTypeAndIndex` | RPCS3 registration |
| `cellResc` | `0D3C22CE` | `cellRescSetWaitFlip` | RPCS3 registration |
| `cellSail` | `0247C69E` | `cellSailGraphicsAdapterGetFrame` | RPCS3 registration |
| `cellSail` | `0D0C2F0C` | `cellSailDescriptorSetEs` | RPCS3 registration |
| `cellSail` | `17932B26` | `cellSailPlayerInitialize` | RPCS3 registration |
| `cellSail` | `1872331B` | `cellSailGraphicsAdapterPtsToTimePosition` | RPCS3 registration |
| `cellSail` | `18B4629D` | `cellSailPlayerFinalize` | RPCS3 registration |
| `cellSail` | `3A2D806C` | `cellSailFutureGet` | RPCS3 registration |
| `cellSail` | `44A20E79` | `cellSailGraphicsAdapterUpdateAvSync` | RPCS3 registration |
| `cellSail` | `47632810` | `cellSailPlayerReplaceEventHandler` | RPCS3 registration |
| `cellSail` | `4AE979DF` | `cellSailSoundAdapterPtsToTimePosition` | RPCS3 registration |
| `cellSail` | `4CC54F8E` | `cellSailFutureInitialize` | RPCS3 registration |
| `cellSail` | `5783A454` | `cellSailMp4MovieGetMovieInfo` | RPCS3 registration |
| `cellSail` | `752F8585` | `cellSailPlayerGetDescriptorCount` | RPCS3 registration |
| `cellSail` | `76488BB1` | `cellSailGraphicsAdapterFinalize` | RPCS3 registration |
| `cellSail` | `7EB8D6B5` | `cellSailSoundAdapterGetFrame` | RPCS3 registration |
| `cellSail` | `9553AF65` | `cellSailFutureFinalize` | RPCS3 registration |
| `cellSail` | `A37FED15` | `cellSailFutureSet` | RPCS3 registration |
| `cellSail` | `C044FAB1` | `cellSailDescriptorOpen` | RPCS3 registration |
| `cellSail` | `C2D90EC9` | `cellSailMp4MovieGetTrackByTypeAndIndex` | RPCS3 registration |
| `cellSail` | `D1462438` | `cellSailSoundAdapterFinalize` | RPCS3 registration |
| `cellSail` | `D1D55A90` | `cellSailPlayerSetPaused` | RPCS3 registration |
| `cellSail` | `DDEBD2A5` | `cellSailAviMovieGetStreamByTypeAndIndex` | RPCS3 registration |
| `cellSail` | `EEC22809` | `cellSailSoundAdapterUpdateAvSync` | RPCS3 registration |
| `cellSail` | `F25F197D` | `cellSailSoundAdapterGetFormat` | RPCS3 registration |
| `cellSail` | `FFD58AA4` | `cellSailGraphicsAdapterGetFormat` | RPCS3 registration |
| `cellSysutil` | `3E22CB4B` | `cellMsgDialogOpenErrorCode` | RPCS3 registration |
| `cellSysutil` | `4DD03A4E` | `cellSaveDataListAutoSave` | RPCS3 registration |
| `sceNpTrophy` | `48BD97C7` | `sceNpTrophyAbortHandle` | RPCS3 registration |
| `sysPrxForUser` | `24A1EA07` | `sys_ppu_thread_create` | pinned ps3recomp NID database |
| `sysPrxForUser` | `2C847572` | `_sys_process_atexitspawn` | RPCS3 registration |
| `sysPrxForUser` | `350D454E` | `sys_ppu_thread_get_id` | pinned ps3recomp NID database |
| `sysPrxForUser` | `42B23552` | `sys_prx_register_library` | pinned ps3recomp NID database |
| `sysPrxForUser` | `744680A2` | `sys_initialize_tls` | pinned ps3recomp NID database |
| `sysPrxForUser` | `8461E528` | `sys_time_get_system_time` | RPCS3 registration |
| `sysPrxForUser` | `96328741` | `_sys_process_at_Exitspawn` | RPCS3 registration |
| `sysPrxForUser` | `AFF080A4` | `sys_ppu_thread_exit` | pinned ps3recomp NID database |

## Pinned runtime registration audit

The previous checker read the generated `ppu_hle_nids.cpp` C table but omitted
context handlers registered by the pinned runtime. The pinned project template
compiles `runtime/ppu/ppu_sysprx.cpp` and calls `ppu_sysprx_register()` during
startup ([CMake source list](https://github.com/sp00nznet/ps3recomp/blob/e85647a33ce5f9391788f0e3f52ab395a7fe6a89/templates/project/CMakeLists.txt#L120-L124),
[template call](https://github.com/sp00nznet/ps3recomp/blob/e85647a33ce5f9391788f0e3f52ab395a7fe6a89/templates/project/main.cpp#L467)).
A local source audit parsed all 45 direct context-registration calls and
confirmed six relevant, non-placeholder registrations:

| Library | NID | Symbol | Registered implementation |
|---|---|---|---|
| `cellGcmSys` | `15BAE46B` | `_cellGcmInitBody` | `hle_cellGcmInitBody` calls the context-setup implementation |
| `sysPrxForUser` | `24A1EA07` | `sys_ppu_thread_create` | `hle_ppu_thread_create` delegates to the PPU thread syscall |
| `sysPrxForUser` | `350D454E` | `sys_ppu_thread_get_id` | `sys_ppu_thread_get_id` writes the current guest thread ID |
| `sysPrxForUser` | `744680A2` | `sys_initialize_tls` | `sys_initialize_tls` copies TLS data and sets the guest thread pointer |
| `sysPrxForUser` | `8461E528` | `sys_time_get_system_time` | `sys_time_get_system_time` uses the runtime's monotonic system clock |
| `sysPrxForUser` | `AFF080A4` | `sys_ppu_thread_exit` | `hle_ppu_thread_exit` delegates to the PPU thread syscall |

`tools/hle_runtime_inventory.py` fails closed unless the pinned source is fully
parseable, all six registrations match their names/NIDs/targets, the handlers
have definitions, and the template both compiles and invokes the registration
function. Only these six audited NIDs are added to the dependency resolver.
Two other matching `sysPrxForUser` registrations route to generic `crt_ok`
(success-only) code; they remain unresolved under the no-placeholder rule.
`sys_prx_register_library` also has no audited runtime registration. This is
source-based availability evidence, not a new runtime build or gameplay result.

## Pinned HLE library implementation review

Separate from those six runtime registrations, only two exact `cellL10n`
functions were found in the pinned HLE library C source, and neither is safe to
count as resolved without correcting and testing its ABI/behavior:

- RPCS3 registers `l10n_convert_str` with a five-argument contract whose first
  argument is the converter descriptor (`cd`); the current pinned
  `libs/font/cellL10n.h`/`.c` declaration instead has six arguments and separate
  source/destination encoding arguments.
- The pinned `l10n_get_converter` currently returns `CELL_OK` for some supported
  pairs, while RPCS3's registered implementation returns the packed source and
  destination encoding descriptor. This mismatch must be resolved against a
  trustworthy API contract before registration.
- `UCS2stoUTF8s` is a distinct UCS-2 routine; the existence of
  `UTF16stoUTF8s` is not sufficient grounds to alias it.
- The other candidate names have no handler in the corresponding pinned
  `ps3recomp` HLE library sources or in the six audited runtime registrations.
  RPCS3 registration or a NID database entry is not a substitute for
  implementing and validating those behaviors.

The latest real Recomp result is run `48338786385`: 15,556 PPU TODO, one failed
PPU module, 36 unresolved dependencies/HLE imports, and strict Stage 2 FAIL. This
run confirms that the six source-audited runtime registrations are now counted;
they were already wired in the pinned template and were not new implementations.
Artifact metadata is available, but downloading its ZIP returned `EOF`, so the
manifest's source-specific counters were not directly inspected. Next investigate
the remaining HLE imports and PPU instruction families from evidence-backed
sources. Do not insert empty handlers, return fabricated `CELL_OK`, or treat
symbol candidates as a Stage 2 pass.