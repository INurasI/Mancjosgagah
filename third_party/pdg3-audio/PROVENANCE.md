# Аудио-модуль из PDG3Android (Drakengard 3 Android port)

- Источник: https://github.com/xGowther2102/PDG3Android
- Коммит: 199330a (тег v0.7.7, "docs(v0.7.7): update README and CHANGELOG for v0.7.7 release")
- Путь в источнике: `dod3-recomp-android/ps3recomp/libs/audio/` и `dod3-recomp-android/android/app/src/main/java/org/libsdl/app/SDLAudioManager.java`
- Лицензия: GPL-3.0 (файл `LICENSE-GPL-3.0`, `NOTICE` из источника). Этот каталог ОБЯЗАН сохранять лицензию.
- База: ps3recomp (sp00nznet / soyjxck). Модифицированный cellAudio.c, не совпадает с нашей базой `58b026…`.

## Состав и контрольные суммы (sha256, первые 16 символов)
27db11b8436dc4b8  ./android-sdl/SDLAudioManager.java
64cbfb4a9084f3a2  ./ps3recomp/libs/audio/audio_pace.h
a52b79ac9c102266  ./ps3recomp/libs/audio/audio_stretch.h
6bdbd89a5492b071  ./ps3recomp/libs/audio/cellAudio.c
84fc14b3aaccd066  ./ps3recomp/libs/audio/cellAudio.h
aa4f984f27196441  ./ps3recomp/libs/audio/cellMic.c
a7e01bf7938f68be  ./ps3recomp/libs/audio/cellMic.h
17223b0c892ab2d2  ./ps3recomp/libs/audio/cellVoice.c
d916fd939ab47907  ./ps3recomp/libs/audio/cellVoice.h
9df1cebb1979c903  ./ps3recomp/libs/audio/tests/test_audio_pace.c
692de04e9647f936  ./ps3recomp/libs/audio/tests/test_audio_ring.c
e4c009294303a8cb  ./ps3recomp/libs/audio/tests/test_voice_port_control.c
