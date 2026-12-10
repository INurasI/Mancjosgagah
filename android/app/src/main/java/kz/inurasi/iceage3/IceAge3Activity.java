package kz.inurasi.iceage3;

import android.os.Bundle;
import android.view.WindowManager;

import org.libsdl.app.SDLActivity;

/** SDL's activity: it loads libSDL2.so and libmain.so and runs SDL_main
 *  (android/android_main.cpp) on its own thread. */
public class IceAge3Activity extends SDLActivity {
    @Override
    protected String[] getLibraries() {
        return new String[] { "SDL2", "main" };
    }

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        // A game: the screen stays on while it is in front.
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
    }
}
