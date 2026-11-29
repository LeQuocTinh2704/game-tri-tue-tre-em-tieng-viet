import se.tube42.kidsmem.control.GameProgression;
import se.tube42.kidsmem.control.GameProgression.GuidanceCue;
import se.tube42.kidsmem.control.SoundPolicy;
import se.tube42.kidsmem.data.Constants;
import se.tube42.kidsmem.data.Settings;

public class GameProgressionTest
{
    private static int passed = 0;

    private static void check(boolean cond, String msg)
    {
        if (!cond) {
            throw new AssertionError("FAILED: " + msg);
        }
    }

    private static void testEasyDefaultAndRelaunchReset()
    {
        // CM-BEH-01: Default difficulty is Easy (size=0) and relaunch resets back to Easy
        Settings.size = 2; // simulate stale persisted Hard difficulty
        GameProgression prog = new GameProgression();
        prog.resetToEasy();
        check(prog.getDifficulty() == GameProgression.EASY, "default difficulty must be EASY (0)");
        check(Settings.size == 0, "Settings.size must be synced to 0 on resetToEasy");
        check(prog.getWinStreak() == 0, "winStreak must be 0 after resetToEasy");

        // Advance to Normal in session, then simulate app exit + relaunch
        prog.setDifficultyManual(GameProgression.NORMAL);
        check(Settings.size == 1, "manual mode change updates Settings.size to 1");
        prog.onRoundStart(true, 1000L);
        check(prog.isIntroPlayed(), "introPlayed should become true after first round start");

        prog.resetToEasy();
        check(prog.getDifficulty() == 0, "relaunch reset must return difficulty to Easy (0)");
        check(Settings.size == 0, "relaunch reset must return Settings.size to 0");
        check(!prog.isIntroPlayed(), "relaunch reset must allow intro cue on new session");

        passed++;
        System.out.println("PASS CM-BEH-01: Easy default and relaunch reset verified");
    }

    private static void testContinuousPlayAfterWin()
    {
        // CM-BEH-02: Winning a round continues gameplay in GameScene instead of exiting to MenuScene
        GameProgression prog = new GameProgression();
        prog.resetToEasy();
        check(prog.shouldContinueInGameAfterWin(), "winning a round must continue in GameScene");

        GuidanceCue firstStart = prog.onRoundStart(true, 1000L);
        check(firstStart == GuidanceCue.INTRO, "first round start triggers INTRO");

        // Simulate mistakes in round 1, then win and continue immediately to round 2
        prog.onMismatch(true, 10000L);
        prog.onMismatch(true, 12000L);
        check(prog.getRoundMismatches() == 2, "round 1 recorded 2 mismatches");

        prog.onRoundWon();
        check(prog.shouldContinueInGameAfterWin(), "still continues in GameScene after win");

        GuidanceCue secondStart = prog.onRoundStart(true, 20000L);
        check(secondStart == GuidanceCue.NONE, "subsequent continuous round does not replay INTRO");
        check(prog.getRoundMismatches() == 0, "continuous next round resets roundMismatches");
        check(prog.getConsecutiveMismatches() == 0, "continuous next round resets consecutiveMismatches");
        check(prog.getRoundMismatchCues() == 0, "continuous next round resets roundMismatchCues");

        passed++;
        System.out.println("PASS CM-BEH-02: Continuous play after round win verified");
    }

    private static void testThreeWinStreakTierUp()
    {
        // CM-BEH-03: 3 consecutive wins increase difficulty by 1 tier (0->1->2, capped at Hard)
        GameProgression prog = new GameProgression();
        prog.resetToEasy();

        check(!prog.onRoundWon(), "win 1/3 at Easy must not tier up");
        check(prog.getDifficulty() == 0 && prog.getWinStreak() == 1, "winStreak=1 at Easy");
        check(!prog.onRoundWon(), "win 2/3 at Easy must not tier up");
        check(prog.getDifficulty() == 0 && prog.getWinStreak() == 2, "winStreak=2 at Easy");

        // Manual difficulty change resets winStreak
        prog.setDifficultyManual(GameProgression.EASY);
        check(prog.getWinStreak() == 0, "manual mode change resets winStreak to 0");

        // Now win 3 consecutive rounds at Easy -> Normal (1)
        check(!prog.onRoundWon(), "streak 1/3 at Easy");
        check(!prog.onRoundWon(), "streak 2/3 at Easy");
        check(prog.onRoundWon(), "3rd consecutive win at Easy must tier up to Normal");
        check(prog.getDifficulty() == GameProgression.NORMAL, "difficulty escalated to NORMAL (1)");
        check(Settings.size == 1, "Settings.size synced to 1 after tier-up");
        check(prog.getWinStreak() == 0, "winStreak reset to 0 after tier-up");

        // Win 3 consecutive rounds at Normal -> Hard (2)
        check(!prog.onRoundWon(), "streak 1/3 at Normal");
        check(!prog.onRoundWon(), "streak 2/3 at Normal");
        check(prog.onRoundWon(), "3rd consecutive win at Normal must tier up to Hard");
        check(prog.getDifficulty() == GameProgression.HARD, "difficulty escalated to HARD (2)");
        check(Settings.size == 2, "Settings.size synced to 2 after tier-up");

        // Win 3 consecutive rounds at Hard -> capped at Hard (2)
        check(!prog.onRoundWon(), "streak 1/3 at Hard");
        check(!prog.onRoundWon(), "streak 2/3 at Hard");
        check(!prog.onRoundWon(), "3rd consecutive win at Hard must stay capped at Hard");
        check(prog.getDifficulty() == GameProgression.HARD, "difficulty remains capped at HARD (2)");
        check(prog.getWinStreak() == 0, "winStreak resets after 3 wins at Hard");

        passed++;
        System.out.println("PASS CM-BEH-03: 3-win streak difficulty escalation verified");
    }

    private static void testMistakeAndCooldownGatedVoiceGuidance()
    {
        // CM-BEH-04: Situational voice guidance gated by mistake streak, cooldown, cap, and mute
        GameProgression prog = new GameProgression();
        prog.resetToEasy();

        // Muted sound suppresses all guidance cues
        check(prog.onRoundStart(false, 1000L) == GuidanceCue.NONE, "muted suppresses INTRO");
        check(prog.onMismatch(false, 10000L) == GuidanceCue.NONE, "muted suppresses MISMATCH 1");
        check(prog.onMismatch(false, 11000L) == GuidanceCue.NONE, "muted suppresses MISMATCH 2");
        check(prog.onMatch(false, 1, 4, 15000L) == GuidanceCue.NONE, "muted suppresses ALMOST");
        check(prog.onRoundWinCue(false, false, 20000L) == GuidanceCue.NONE, "muted suppresses WIN");

        // Fresh unmuted session
        prog.resetToEasy();
        check(prog.onRoundStart(true, 1000L) == GuidanceCue.INTRO, "first round plays INTRO");

        // First mismatch does not trigger guidance
        check(prog.onMismatch(true, 10000L) == GuidanceCue.NONE, "single mismatch must not fire voice");
        // Second consecutive mismatch after >= 8000ms cooldown triggers MISMATCH
        check(prog.onMismatch(true, 11000L) == GuidanceCue.MISMATCH, "2nd consecutive mismatch fires MISMATCH");
        // 3rd and 4th consecutive mismatches are silent (cadence 2, 5, 8)
        check(prog.onMismatch(true, 20000L) == GuidanceCue.NONE, "3rd consecutive mismatch suppressed");
        check(prog.onMismatch(true, 30000L) == GuidanceCue.NONE, "4th consecutive mismatch suppressed");
        // 5th consecutive mismatch within 8000ms cooldown is suppressed
        check(prog.onMismatch(true, 15000L) == GuidanceCue.NONE, "cooldown suppresses rapid 5th mismatch");

        // Reset streak via match, then test cooldown & per-round cap
        check(prog.onMatch(true, 2, 6, 40000L) == GuidanceCue.NONE, "match with 2 pairs left returns NONE");
        check(prog.getConsecutiveMismatches() == 0, "match resets consecutiveMismatches");

        // 2nd cue in same round (consecutive=2 at t=50000)
        check(prog.onMismatch(true, 49000L) == GuidanceCue.NONE, "1st mismatch after match silent");
        check(prog.onMismatch(true, 50000L) == GuidanceCue.MISMATCH, "2nd cue in round fires");

        // 3rd cue in same round (consecutive=5 at t=60000)
        check(prog.onMismatch(true, 52000L) == GuidanceCue.NONE, "3rd mismatch silent");
        check(prog.onMismatch(true, 54000L) == GuidanceCue.NONE, "4th mismatch silent");
        check(prog.onMismatch(true, 60000L) == GuidanceCue.MISMATCH, "3rd cue in round fires");

        // 4th cue in same round (consecutive=8 at t=75000) must be blocked by MAX_MISMATCH_CUES_PER_ROUND=3
        check(prog.onMismatch(true, 62000L) == GuidanceCue.NONE, "6th mismatch silent");
        check(prog.onMismatch(true, 64000L) == GuidanceCue.NONE, "7th mismatch silent");
        check(prog.onMismatch(true, 75000L) == GuidanceCue.NONE, "cap blocks 4th mismatch cue in same round");

        // Almost-done cue fires once when 1 pair left after prior mistakes
        check(prog.onMatch(true, 1, 14, 80000L) == GuidanceCue.ALMOST, "1 pair left after mistakes triggers ALMOST");
        check(prog.onMatch(true, 1, 15, 90000L) == GuidanceCue.NONE, "ALMOST plays at most once per round");

        // Win and tier-up cues
        check(prog.onRoundWinCue(true, false, 95000L) == GuidanceCue.WIN, "normal win cue");
        prog.setDifficultyManual(GameProgression.NORMAL);
        check(prog.onRoundWinCue(true, true, 100000L) == GuidanceCue.TIER_NORMAL, "tier up to normal cue");
        prog.setDifficultyManual(GameProgression.HARD);
        check(prog.onRoundWinCue(true, true, 110000L) == GuidanceCue.TIER_HARD, "tier up to hard cue");

        passed++;
        System.out.println("PASS CM-BEH-04: Mistake/cooldown/cap/mute voice guidance gating verified");
    }

    private static void testVietnameseConstantsAndCharset()
    {
        check(Constants.MODE_NAMES.length == 3, "MODE_NAMES must have 3 entries");
        check("Mức dễ".equals(Constants.MODE_NAMES[0]), "Easy mode localized");
        check("Mức vừa".equals(Constants.MODE_NAMES[1]), "Normal mode localized");
        check("Mức khó".equals(Constants.MODE_NAMES[2]), "Hard mode localized");

        check(Constants.FONT_CHARSET.contains("abcdefghijklmnopqrstuvwxyz"), "lowercase ASCII contiguous");
        check(Constants.FONT_CHARSET.contains("ABCDEFGHIJKLMNOPQRSTUVWXYZ"), "uppercase ASCII contiguous");

        String[] markers = {
            "à", "ê", "ô", "đ", "À", "Ê", "Ô", "Đ",
            "ợ", "ử", "ỹ", "ặ", "ề", "ổ", "ừ",
            "Ặ", "Ề", "Ổ", "Ợ", "Ử", "Ỹ"
        };
        for (String m : markers) {
            check(Constants.FONT_CHARSET.contains(m), "FONT_CHARSET missing marker: " + m);
        }

        passed++;
        System.out.println("PASS CM-LOC-01: Vietnamese MODE_NAMES and FONT_CHARSET coverage verified");
    }

    private static void testSoundToggleConfirmationAndMuteSuppression()
    {
        // CM-BEH-05 (G7): Toggling sound OFF stops active voice, plays talk_off confirmation,
        // and keeps Settings.sound=false suppressing all subsequent gameplay voices/SFX.
        Settings.sound = true;
        check(SoundPolicy.shouldStopActiveVoiceBeforeTrigger(), "active voice must stop before voice trigger");
        check("talk_on".equals(SoundPolicy.getToggleVoiceKey(true)), "ON voice key is talk_on");
        check("Bật âm thanh".equals(SoundPolicy.getToggleLabel(true)), "ON label is Bật âm thanh");
        check(Constants.FONT_CHARSET.contains("ậ") && Constants.FONT_CHARSET.contains("ắ"), "toggle labels covered by FONT_CHARSET");

        // Toggle OFF: Settings.sound transitions to false BEFORE audio trigger
        Settings.sound = false;
        boolean confirmOff = SoundPolicy.shouldPlayToggleConfirmation(Settings.sound);
        check(confirmOff, "toggle-off confirmation must still be allowed when muting");
        check(SoundPolicy.shouldPlayGameplayAudio(Settings.sound, confirmOff), "talk_off plays as toggle confirmation while Settings.sound==false");
        check("talk_off".equals(SoundPolicy.getToggleVoiceKey(Settings.sound)), "OFF voice key is talk_off");
        check("Tắt âm thanh".equals(SoundPolicy.getToggleLabel(Settings.sound)), "OFF label is Tắt âm thanh");

        // Subsequent gameplay audio/guidance must remain suppressed while Settings.sound == false
        check(!SoundPolicy.shouldPlayGameplayAudio(Settings.sound, false), "subsequent gameplay voice/SFX suppressed when muted");
        GameProgression prog = new GameProgression();
        prog.resetToEasy();
        check(prog.onRoundStart(Settings.sound, 1000L) == GuidanceCue.NONE, "muted gameplay suppresses INTRO");
        check(prog.onRoundWinCue(Settings.sound, false, 5000L) == GuidanceCue.NONE, "muted gameplay suppresses WIN");

        // Toggle ON restores normal gameplay audio
        Settings.sound = true;
        check(SoundPolicy.shouldPlayGameplayAudio(Settings.sound, false), "unmuted gameplay audio restored");

        passed++;
        System.out.println("PASS CM-BEH-05: Sound toggle talk_off confirmation and mute suppression verified");
    }

    public static void main(String[] args)
    {
        testEasyDefaultAndRelaunchReset();
        testContinuousPlayAfterWin();
        testThreeWinStreakTierUp();
        testMistakeAndCooldownGatedVoiceGuidance();
        testVietnameseConstantsAndCharset();
        testSoundToggleConfirmationAndMuteSuppression();
        System.out.println("ALL TESTS PASSED (" + passed + " suites)");
    }
}
