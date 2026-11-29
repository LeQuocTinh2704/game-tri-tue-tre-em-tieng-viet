package se.tube42.kidsmem.control;

import se.tube42.kidsmem.data.Settings;

/**
 * Pure-Java progression and contextual voice-guidance gating controller.
 * Keeps gameplay state (Easy default/reset, continuous play, 3-win streak
 * tier-up, and mistake/cooldown-gated voice guidance) independent of libGDX
 * so both Android runtime and headless JVM tests run identical logic.
 */
public class GameProgression
{
    public static final int
        EASY = 0,
        NORMAL = 1,
        HARD = 2,
        MAX_DIFFICULTY = HARD,
        WINS_FOR_TIER_UP = 3,
        MIN_MISMATCH_STREAK = 2,
        MISMATCH_REPEAT_STEP = 3,
        MAX_MISMATCH_CUES_PER_ROUND = 3;

    public static final long
        VOICE_COOLDOWN_MS = 8000L,
        ALMOST_COOLDOWN_MS = 4000L;

    public enum GuidanceCue {
        NONE,
        INTRO,
        MISMATCH,
        ALMOST,
        WIN,
        TIER_NORMAL,
        TIER_HARD
    }

    private int difficulty = EASY;
    private int winStreak = 0;
    private boolean introPlayed = false;
    private int roundMismatches = 0;
    private int consecutiveMismatches = 0;
    private int roundMismatchCues = 0;
    private boolean almostCuePlayed = false;
    private long lastVoiceMs = -100_000L;

    public void resetToEasy()
    {
        difficulty = EASY;
        winStreak = 0;
        introPlayed = false;
        lastVoiceMs = -100_000L;
        resetRoundCounters();
        syncToSettings();
    }

    public void resetRoundCounters()
    {
        roundMismatches = 0;
        consecutiveMismatches = 0;
        roundMismatchCues = 0;
        almostCuePlayed = false;
    }

    public void syncToSettings()
    {
        Settings.size = difficulty;
    }

    public int getDifficulty()
    {
        return difficulty;
    }

    public int getWinStreak()
    {
        return winStreak;
    }

    public int getRoundMismatches()
    {
        return roundMismatches;
    }

    public int getConsecutiveMismatches()
    {
        return consecutiveMismatches;
    }

    public int getRoundMismatchCues()
    {
        return roundMismatchCues;
    }

    public boolean isIntroPlayed()
    {
        return introPlayed;
    }

    public void setDifficultyManual(int size)
    {
        if (size < EASY)
            size = EASY;
        else if (size > MAX_DIFFICULTY)
            size = MAX_DIFFICULTY;
        difficulty = size;
        winStreak = 0;
        syncToSettings();
    }

    public boolean shouldContinueInGameAfterWin()
    {
        return true;
    }

    /**
     * Records a round win and advances difficulty after 3 consecutive wins
     * (capped at HARD). Returns true if difficulty increased.
     */
    public boolean onRoundWon()
    {
        winStreak++;
        if (winStreak >= WINS_FOR_TIER_UP) {
            winStreak = 0;
            if (difficulty < MAX_DIFFICULTY) {
                difficulty++;
                syncToSettings();
                return true;
            }
            return false;
        }
        return false;
    }

    public GuidanceCue onRoundStart(boolean soundEnabled, long nowMs)
    {
        resetRoundCounters();
        if (soundEnabled && !introPlayed) {
            introPlayed = true;
            lastVoiceMs = nowMs;
            return GuidanceCue.INTRO;
        }
        return GuidanceCue.NONE;
    }

    public GuidanceCue onMatch(boolean soundEnabled, int remainingPairs, int totalMoves, long nowMs)
    {
        consecutiveMismatches = 0;
        if (soundEnabled
                && remainingPairs == 1
                && roundMismatches >= 1
                && !almostCuePlayed
                && (nowMs - lastVoiceMs >= ALMOST_COOLDOWN_MS)) {
            almostCuePlayed = true;
            lastVoiceMs = nowMs;
            return GuidanceCue.ALMOST;
        }
        return GuidanceCue.NONE;
    }

    public GuidanceCue onMismatch(boolean soundEnabled, long nowMs)
    {
        roundMismatches++;
        consecutiveMismatches++;

        if (!soundEnabled)
            return GuidanceCue.NONE;
        if (consecutiveMismatches < MIN_MISMATCH_STREAK)
            return GuidanceCue.NONE;
        if (((consecutiveMismatches - MIN_MISMATCH_STREAK) % MISMATCH_REPEAT_STEP) != 0)
            return GuidanceCue.NONE;
        if (roundMismatchCues >= MAX_MISMATCH_CUES_PER_ROUND)
            return GuidanceCue.NONE;
        if (nowMs - lastVoiceMs < VOICE_COOLDOWN_MS)
            return GuidanceCue.NONE;

        roundMismatchCues++;
        lastVoiceMs = nowMs;
        return GuidanceCue.MISMATCH;
    }

    public GuidanceCue onRoundWinCue(boolean soundEnabled, boolean tieredUp, long nowMs)
    {
        if (!soundEnabled)
            return GuidanceCue.NONE;
        lastVoiceMs = nowMs;
        if (tieredUp) {
            return difficulty == NORMAL ? GuidanceCue.TIER_NORMAL : GuidanceCue.TIER_HARD;
        }
        return GuidanceCue.WIN;
    }
}
