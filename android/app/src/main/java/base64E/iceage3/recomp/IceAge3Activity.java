package base64E.iceage3.recomp;

import android.graphics.Color;
import android.os.Bundle;
import android.view.InputDevice;
import android.view.KeyEvent;
import android.view.MotionEvent;
import android.view.View;
import android.view.ViewGroup;
import android.view.WindowManager;
import android.widget.FrameLayout;

import org.libsdl.app.SDLActivity;

/** SDL's activity: it loads libSDL3.so and libmain.so and runs SDL_main
 *  (android/android_main.cpp) on its own thread. The TouchControls overlay
 *  sits above SDL's surface and feeds the game's pad port 0. */
public class IceAge3Activity extends SDLActivity {
    private TouchControls touch;

    // Hardware keyboard + mouse bridge (merged with TouchControls and SDL gamepad in C++).
    private static native void nativeKeyPad(int buttons, int sticks);
    private int kbdButtons = 0;
    private int mouseButtons = 0;
    private boolean kW, kA, kS, kD;
    private boolean kUp, kDown, kLeft, kRight;
    private boolean kbdNativeReady = false;

    @Override
    protected String[] getLibraries() {
        return new String[] { "SDL3", "main" };
    }

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        // Keep screen on and use solid glacier backdrop so compositor never flashes.
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        getWindow().getDecorView().setBackgroundColor(Color.parseColor("#0A2239"));
        applyImmersive();
        touch = new TouchControls(this);
        FrameLayout root = (FrameLayout) findViewById(android.R.id.content);
        root.setBackgroundColor(Color.parseColor("#0A2239"));
        root.addView(touch, new FrameLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT));
    }

    @Override
    public void onWindowFocusChanged(boolean hasFocus) {
        super.onWindowFocusChanged(hasFocus);
        if (hasFocus) applyImmersive();
    }

    @SuppressWarnings("deprecation")
    private void applyImmersive() {
        getWindow().getDecorView().setSystemUiVisibility(
                View.SYSTEM_UI_FLAG_IMMERSIVE_STICKY
                        | View.SYSTEM_UI_FLAG_FULLSCREEN
                        | View.SYSTEM_UI_FLAG_HIDE_NAVIGATION
                        | View.SYSTEM_UI_FLAG_LAYOUT_STABLE
                        | View.SYSTEM_UI_FLAG_LAYOUT_FULLSCREEN
                        | View.SYSTEM_UI_FLAG_LAYOUT_HIDE_NAVIGATION);
    }

    private void pushKbdPad() {
        int lx = 128, ly = 128;
        if (kA && !kD) lx = 0;
        else if (kD && !kA) lx = 255;
        if (kW && !kS) ly = 0;
        else if (kS && !kW) ly = 255;
        int rx = 128, ry = 128;
        if (kLeft && !kRight) rx = 0;
        else if (kRight && !kLeft) rx = 255;
        if (kUp && !kDown) ry = 0;
        else if (kDown && !kUp) ry = 255;
        int sticks = (lx & 0xFF) | ((ly & 0xFF) << 8) | ((rx & 0xFF) << 16) | ((ry & 0xFF) << 24);
        int btns = (kbdButtons | mouseButtons) & 0xFFFF;
        try {
            nativeKeyPad(btns, sticks);
            kbdNativeReady = true;
        } catch (UnsatisfiedLinkError ignored) {
            kbdNativeReady = false;
        }
    }

    @Override
    public boolean dispatchKeyEvent(KeyEvent e) {
        int src = e.getSource();
        boolean isGamepad = (src & InputDevice.SOURCE_GAMEPAD) == InputDevice.SOURCE_GAMEPAD
                || (src & InputDevice.SOURCE_JOYSTICK) == InputDevice.SOURCE_JOYSTICK;
        boolean isKeyboard = (src & InputDevice.SOURCE_KEYBOARD) == InputDevice.SOURCE_KEYBOARD;
        if (isKeyboard && !isGamepad) {
            int code = e.getKeyCode();
            boolean down = (e.getAction() == KeyEvent.ACTION_DOWN);
            boolean up = (e.getAction() == KeyEvent.ACTION_UP);
            if ((down || up) && e.getRepeatCount() == 0) {
                boolean handled = true;
                int mask = 0;
                switch (code) {
                    case KeyEvent.KEYCODE_W: kW = down; break;
                    case KeyEvent.KEYCODE_A: kA = down; break;
                    case KeyEvent.KEYCODE_S: kS = down; break;
                    case KeyEvent.KEYCODE_D: kD = down; break;
                    case KeyEvent.KEYCODE_I: kUp = down; break;
                    case KeyEvent.KEYCODE_K: kDown = down; break;
                    case KeyEvent.KEYCODE_J: kLeft = down; break;
                    case KeyEvent.KEYCODE_L: kRight = down; break;
                    case KeyEvent.KEYCODE_DPAD_UP: mask = TouchControls.UP; break;
                    case KeyEvent.KEYCODE_DPAD_DOWN: mask = TouchControls.DOWN; break;
                    case KeyEvent.KEYCODE_DPAD_LEFT: mask = TouchControls.LEFT; break;
                    case KeyEvent.KEYCODE_DPAD_RIGHT: mask = TouchControls.RIGHT; break;
                    case KeyEvent.KEYCODE_SPACE:
                    case KeyEvent.KEYCODE_Z: mask = TouchControls.CROSS; break;
                    case KeyEvent.KEYCODE_X:
                    case KeyEvent.KEYCODE_ESCAPE: mask = TouchControls.CIRCLE; break;
                    case KeyEvent.KEYCODE_C:
                    case KeyEvent.KEYCODE_U: mask = TouchControls.SQUARE; break;
                    case KeyEvent.KEYCODE_V:
                    case KeyEvent.KEYCODE_Y: mask = TouchControls.TRIANGLE; break;
                    case KeyEvent.KEYCODE_Q: mask = TouchControls.L1; break;
                    case KeyEvent.KEYCODE_E: mask = TouchControls.R1; break;
                    case KeyEvent.KEYCODE_1:
                    case KeyEvent.KEYCODE_SHIFT_LEFT: mask = TouchControls.L2; break;
                    case KeyEvent.KEYCODE_3:
                    case KeyEvent.KEYCODE_SHIFT_RIGHT: mask = TouchControls.R2; break;
                    case KeyEvent.KEYCODE_F: mask = TouchControls.L3; break;
                    case KeyEvent.KEYCODE_R: mask = TouchControls.R3; break;
                    case KeyEvent.KEYCODE_TAB: mask = TouchControls.SELECT; break;
                    case KeyEvent.KEYCODE_ENTER:
                    case KeyEvent.KEYCODE_NUMPAD_ENTER:
                    case KeyEvent.KEYCODE_P: mask = TouchControls.START; break;
                    default: handled = false; break;
                }
                if (handled) {
                    if (mask != 0) {
                        if (down) kbdButtons |= mask;
                        else kbdButtons &= ~mask;
                    }
                    pushKbdPad();
                    return true;
                }
            }
        }
        return super.dispatchKeyEvent(e);
    }

    @Override
    public boolean onGenericMotionEvent(MotionEvent e) {
        if ((e.getSource() & InputDevice.SOURCE_MOUSE) == InputDevice.SOURCE_MOUSE) {
            int bs = e.getButtonState();
            int mb = 0;
            if ((bs & MotionEvent.BUTTON_PRIMARY) != 0) mb |= TouchControls.CROSS;
            if ((bs & MotionEvent.BUTTON_SECONDARY) != 0) mb |= TouchControls.CIRCLE;
            if ((bs & MotionEvent.BUTTON_TERTIARY) != 0) mb |= TouchControls.SQUARE;
            if (mb != mouseButtons) {
                mouseButtons = mb;
                pushKbdPad();
            }
        }
        return super.onGenericMotionEvent(e);
    }

    @Override
    protected void onPause() {
        super.onPause();
        if (touch != null) touch.releaseAll();   // nothing pressed while away
        kbdButtons = 0;
        mouseButtons = 0;
        kW = kA = kS = kD = false;
        kUp = kDown = kLeft = kRight = false;
        if (kbdNativeReady) pushKbdPad();
    }
}
