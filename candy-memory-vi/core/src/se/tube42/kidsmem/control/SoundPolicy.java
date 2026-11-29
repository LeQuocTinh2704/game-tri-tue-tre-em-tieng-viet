package se.tube42.kidsmem.control;

/**
 * Pure-Java sound toggle confirmation and mute gating policy.
 * Shared between Android runtime (MenuScene / ServiceProvider) and headless JVM tests.
 */
public final class SoundPolicy
{
    public static final String LABEL_SOUND_ON = "Bật âm thanh";
    public static final String LABEL_SOUND_OFF = "Tắt âm thanh";

    private SoundPolicy()
    {
    }

    /**
     * Toggle confirmation ("talk_on" / "talk_off") must play even when transitioning
     * Settings.sound from true -> false so the child hears "Tắt âm thanh".
     */
    public static boolean shouldPlayToggleConfirmation(boolean soundEnabled)
    {
        return true;
    }

    /**
     * Normal gameplay voices/SFX are suppressed whenever soundEnabled is false.
     */
    public static boolean shouldPlayGameplayAudio(boolean soundEnabled, boolean isToggleConfirmation)
    {
        return isToggleConfirmation || soundEnabled;
    }

    /**
     * Any voice trigger (including muting) must stop active voice playback first.
     */
    public static boolean shouldStopActiveVoiceBeforeTrigger()
    {
        return true;
    }

    public static String getToggleLabel(boolean soundEnabled)
    {
        return soundEnabled ? LABEL_SOUND_ON : LABEL_SOUND_OFF;
    }

    public static String getToggleVoiceKey(boolean soundEnabled)
    {
        return soundEnabled ? "talk_on" : "talk_off";
    }
}
