> **Cập nhật v1.1.0:** Đây là báo cáo điều tra ban đầu và giữ lại các kết luận dùng Edge-TTS ở thời điểm đó. Giọng mới hiện tại của Tux Paint, GCompris và Candy Memory là VieNeu-TTS Trúc Ly; xem [`VIENEU_VOICE_SELECTION.md`](VIENEU_VOICE_SELECTION.md) và [`AUDIO_QUALITY_JUDGE_REPORT.md`](AUDIO_QUALITY_JUDGE_REPORT.md). Feed The Monster vẫn dùng bản thu người thật.

# Voice Investigation & Recommendation Report (`R4`)

> **Project**: `kids_games_vi` — Vietnamese Preschool Educational Android Games (Target Audience: 4-Year-Old Vietnamese Child, 100% Offline)  
> **Deliverables Covered**: `FeedTheMonster_v1.8.0_vi.apk`, `TuxPaint_v0.9.35_vi.apk`, `CandyMemory_v1.7.0_vi.apk`  
> **Reference Baseline**: `GCompris-qt-vi` (`GCompris-TiengViet-FullVoice.apk` / `GCompris-qt-vi/docs/LOCALIZATION_PLAYBOOK.md`)

---

## Executive Summary

Forensic audio inspection, container/metadata analysis, phonetic spot-listening, and codebase audits across **Feed The Monster (`FeedTheMonsterJS`)**, **`GCompris-qt-vi`**, **`Tux Paint v0.9.35`**, and **`Candy Memory v1.7.0`** establish the following conclusions:

1. **Feed The Monster's Built-In Vietnamese Voice Is a Real Human Studio Actress**: All `100` built-in `.mp3` clips in `curiouslearning/FeedTheMonsterJS` (`lang/vietnamese/audios/`, `44.1 kHz` mono `64 kbps` CBR `LAME3.100`, ID3 `TSSE = Lavf60.3.100`) are studio recordings by a live human female speaker with expressive Southern/South-Central Vietnamese articulation—not neural TTS. The `3` missing `OtherAudios` files (`Select-your-player.mp3`, `watch-me-grow.mp3`, `are-you-sure.mp3`) were recovered directly from the same actress's uncompressed `44.1 kHz` stereo 16-bit PCM `.wav` studio masters in `curiouslearning/ftm-languagepacks/VIETNAMESE/sounds/other/` and transcoded (`Lavf63.1.102` / `LAME3.100`, `44.1 kHz` mono `64 kbps` CBR), preserving 100% single-speaker coherence across all `103` `.mp3` files on disk (`391` JSON references resolving to `96` unique files, `0` missing, `0` remote URLs).
2. **Why Feed The Monster Sounds Better Than `GCompris-qt-vi`'s `vi-VN-HoaiMyNeural`**: FTM's human actress outperforms Microsoft Edge-TTS `vi-VN-HoaiMyNeural` in three measurable ways: (a) expressive child-directed prosody with natural smile/breath resonance and dynamic pitch excursions on short praise (*"Tuyệt vời!"*, *"Giỏi!"*, *"Bạn chắc chứ?"*), whereas `vi-VN-HoaiMyNeural` exhibits flatter newsreader cadence on short cues (`misc/fantastic.ogg`, `misc/great.ogg`); (b) complete stability on isolated 1-syllable phonics (`r.mp3`, `s.mp3`, `tr.mp3`, `x.mp3`, `d.mp3`, `nh.mp3`), whereas `vi-VN-HoaiMyNeural` collapsed `8` bare alphabet letters in `GCompris-qt-vi` (`LOCALIZATION_PLAYBOOK.md §4.1`), forcing multi-syllable carrier workarounds; and (c) authentic Southern/South-Central phonetic realizations (`/r/`, `/ʂ/`, `/ʈ/`, and `/j/` on `d`/`gi`/ *"Giỏi!"*) compared to `vi-VN-HoaiMyNeural`'s Northern-neutral acoustic tendencies (e.g., `/z/` on *"giỏi"* and *"giống"*).
3. **Why Candy Memory (`v1.7.0`) Uses Southern Vietnamese `vi-VN-HoaiMyNeural` (Not FTM's Voice)**: FTM's audio pack is a closed, non-generative bank of `103` static phonics/word clips containing zero Candy Memory vocabulary (*"viên kẹo"*, *"hai ô"*, *"mức dễ/vừa/khó"*, *"bật/tắt âm thanh"*). Splicing FTM clips with synthetic speech would create jarring timbre and bitrate discontinuities (`64 kbps` MP3 vs `96 kbps` Ogg Vorbis). Conversely, `vi-VN-HoaiMyNeural` (`rate="-6%"`, `pitch="+2Hz"`, `44.1 kHz` mono `96 kbps` Ogg Vorbis) excels on full multi-word Southern Vietnamese preschool sentences—matching the proven voice pipeline used across `GCompris-qt-vi` (`271` `.ogg` clips) and `Tux Paint` (`951` `*_desc_vi.ogg` + `10` `027_0..9_vi.ogg` clips)—while strict mistake/cooldown gating in `GameProgression.java` prevents repetition fatigue. On-screen UI text and `talk_*.ogg` menu clips were also localized into Vietnamese using `Roboto-Regular.ttf` (`0/146` missing Vietnamese NFC glyphs) so child and caregiver experience a unified Vietnamese app.

---

## 1. What Feed The Monster's Built-In Vietnamese Voice Is

### 1.1 Provenance, Encoding & Inventory Audit

Inspection of `feed_the_monster/FeedTheMonsterJS/` (upstream `curiouslearning/FeedTheMonsterJS` HEAD `0402066`) and its Vietnamese asset pack (`lang/vietnamese/audios/` and `ftm_vietnamese.json`) proves that the game's voiceover is a **pre-recorded human female studio voice pack**, not synthesized speech:

- **Audio Bank Size & Format**: `103` `.mp3` files on disk (`1,210,518` bytes total; individual file sizes `3,778`–`22,795` bytes; durations `0.444s` min, `2.821s` max, `1.441s` mean, `1.437s` median). Every file (`103/103`) is encoded at **`44100 Hz`**, **`1` channel (mono)**, **`64 kbps` CBR** (`BitrateMode.CBR`, `63988`–`64000 bps`) using **`LAME3.100`**.
- **Container Tag Forensics**:
  - The **`100` original built-in `.mp3` clips** carry ID3 `TSSE = Lavf60.3.100` with raw bitstream tag `LAME3.100`.
  - The **`3` recovered `OtherAudios` clips** (`Select-your-player.mp3`, `watch-me-grow.mp3`, `are-you-sure.mp3`) carry ID3 `TSSE = Lavf63.1.102` with `LAME3.100` because they were transcoded locally in Milestone M1 from upstream studio `.wav` masters (`44.1 kHz` mono `64 kbps` CBR, `-map_metadata -1` audio normalization).
- **JSON Reference Graph (`ftm_vietnamese.json`)**:
  - `Levels`: `77` levels containing `385` `Puzzles[*].prompt.PromptAudio` references mapping to **`90` unique `.mp3` files**.
  - `FeedbackAudios`: `3` references (`fantastic.mp3`, `great.mp3`, `amazing.mp3`) — **`3` unique files** (paired with `FeedbackTexts`: `["Tuyệt vời", "Tuyệt", "Giỏi"]`).
  - `OtherAudios`: `3` references (`Select-your-player.mp3`, `watch-me-grow.mp3`, `are-you-sure.mp3`) — **`3` unique files**.
  - **Totals**: **`391` JSON audio references** resolving to **`96` unique local `.mp3` files** (`90 + 3 + 3`), **`0` missing files**, **`0` remote `http://` or `https://` URLs**, and **`7` unused `.mp3` files** retained on disk (`loạn.mp3`, `rúc.mp3`, `ră.mp3`, `thụt.mp3`, `trét.mp3`, `vét.mp3`, `vẹt.mp3`).

### 1.2 Resolution of the 3 Missing `OtherAudios` Clips

In upstream `FeedTheMonsterJS`, `ftm_vietnamese.json` referenced `Select-your-player.mp3`, `watch-me-grow.mp3`, and `are-you-sure.mp3` via remote CDN paths, and those three `.mp3` files were missing from the local `lang/vietnamese/audios/` directory. Rather than synthesizing replacements with TTS (which would have introduced a jarring second speaker), the original studio source files were located in Curious Learning's companion language-pack repository (`curiouslearning/ftm-languagepacks/VIETNAMESE/sounds/other/`):

| JSON `OtherAudios` Key | Target Bundled `.mp3` | Upstream `.wav` Master (`wav_ref/`) | Master PCM Specs | Spoken Vietnamese Phrase |
|---|---|---|---|---|
| `"Select your player"` | `Select-your-player.mp3` (`18,851 B`, `2.325s`) | `select_player.wav` (`406,052 B`, `2.298s`) | `44100 Hz`, stereo (2 ch), 16-bit PCM (`101,329` frames) | *"Chọn người chơi!"* |
| `"Watch me grow"` | `watch-me-grow.mp3` (`20,105 B`, `2.482s`) | `watch_grow.wav` (`431,920 B`, `2.444s`) | `44100 Hz`, stereo (2 ch), 16-bit PCM (`107,796` frames) | *"Hãy xem tôi trưởng thành!"* |
| `"Are you sure"` | `are-you-sure.mp3` (`20,105 B`, `2.482s`) | `are_you_sure.wav` (`430,624 B`, `2.437s`) | `44100 Hz`, stereo (2 ch), 16-bit PCM (`107,472` frames) | *"Bạn chắc chứ?"* |

Direct listening to both the `wav_ref/*.wav` masters and the transcoded `.mp3` clips confirms they are the **exact same human voice actress** as the `100` built-in phonics and praise clips (`100%` single-speaker coherence across all `103` files).

### 1.3 Phonetic & Dialect Forensics (Direct Listening Evidence)

Spot-listening directly to `18` FTM audio files (`15` `.mp3` + `3` `.wav` masters) reveals clear human acoustic traits and a **Southern / South-Central studio-articulated Vietnamese** profile:

- **Distinct Retroflex Consonants**: Unlike Northern Hanoi speech (which merges `r`, `d`, `gi` to `/z/` and `tr`/`ch`, `s`/`x`), the FTM actress articulates crisp, deliberate retroflexes on isolated phonics: `r.mp3` (*"Rờ"*, trilled/retroflex `/r/`), `s.mp3` (*"Sờ"*, retroflex `/ʂ/`), and `tr.mp3` (*"Trờ"*, retroflex `/ʈ/`), clearly contrasted with `x.mp3` (*"Sờ"*, unretroflexed `/s/`) and `nh.mp3` (*"Nhờ"*, `/ɲəː˨˩/`). She also retains the retroflex `/ʈ/` in *"Hãy xem tôi trưởng thành!"* (`watch-me-grow.mp3`).
- **Southern `/j/` Glide on `d`, `gi`, and *"Giỏi!"***: `d.mp3` (*"Dờ"*) and `gi.mp3` (*"Giờ"*) exhibit a soft palatal glide `/j/` rather than Northern `/z/`, and `great.mp3` (*"Giỏi!"*) opens with a warm Southern-leaning `/jɔj˧˩˧/` onset.
- **Human Studio Micro-Prosody**: `amazing.mp3` (`2.821s`) and `fantastic.mp3` (`2.456s`) both deliver *"Tuyệt vời!"* as two genuinely distinct studio takes—featuring natural vocal breathiness, smile resonance, organic pitch arcs, and smooth trailing decay rather than deterministic neural waveforms.

---

## 2. Why Feed The Monster's Voice Sounds Better Than `GCompris-qt-vi`'s `vi-VN-HoaiMyNeural` Voice

Direct A/B listening and technical comparison against `GCompris-qt-vi/build/audio/vi/` (`271` `.ogg` files: `54` `alphabet`, `11` `colors`, `60` `intro`, `12` `misc`, `134` `words`; all `44.1 kHz` mono `96 kbps` Ogg Vorbis synthesized via Edge-TTS `vi-VN-HoaiMyNeural` with `Lavf63.1.102` / `libvorbis`) explains why FTM's built-in voice sounds noticeably warmer and more natural to human listeners:

| Evaluation Dimension | Feed The Monster (Human Studio Actress) | `GCompris-qt-vi` (`vi-VN-HoaiMyNeural` TTS) | Impact on 4-Year-Old Listener |
|---|---|---|---|
| **Expressive Child-Directed Prosody** | High dynamic pitch range, warm smile resonance, natural breath/decay, varied takes (`amazing.mp3` vs `fantastic.mp3` *"Tuyệt vời!"*, rising encouraging `great.mp3` *"Giỏi!"*, gentle questioning `are-you-sure.mp3` *"Bạn chắc chứ?"*). | Smooth, polite, well-paced (`-5%` to `-8%` rate, `+2Hz` pitch), but flatter announcer/assistant pitch contour on short praise (`misc/fantastic.ogg` *"Thật xuất sắc!"*, `misc/great.ogg` *"Rất tốt!"*). | Human voice conveys genuine delight and emotional engagement on short praise cues. |
| **Isolated 1-Syllable Phonics Stability** | Cleanly isolates single-syllable phonemes (`r.mp3`, `s.mp3`, `tr.mp3`, `x.mp3`, `d.mp3`, `gi.mp3`, `đ.mp3`, `nh.mp3`, `cún.mp3`) in `1.1s`–`2.8s` studio takes without phonetic drift. | Relies on surrounding prosodic context; **`8` bare alphabet letters collapsed** (`x` `"xờ"`→`a/à`, `s` `"sờ"`→`ra/rà`, `h` `"hờ"`→`hặc`, `p` `"pờ"`→`tờ`, `o`→`a`, `ê`→`e`, `â` `"ớ"`→`ơ`, `z` `"gét"`→`ghét`, per `LOCALIZATION_PLAYBOOK.md §4.1`). | FTM can speak pure single-letter phonics directly; `vi-VN-HoaiMyNeural` required multi-syllable carrier workarounds (`"ích xì"`, `"ét sì"`, `"chữ o"`, `"chữ ê"`, `"chữ ớ"`). |
| **Dialectal Phonetics (`d`/`gi`/`r`/`s`/`tr`)** | Authentic Southern/South-Central `/j/` on `d`/`gi` and crisp retroflexes (`/r/`, `/ʂ/`, `/ʈ/`), matching Southern phonics instruction. | Underlying Microsoft neural acoustic model leans Northern-neutral on several consonants (e.g., `/z/` realization on *"giỏi"* / *"giống"*), even when scripted with Southern vocabulary (*"trái"*, *"nhé"*, *"nha"*, *"chạm"*). | FTM matches regional Southern consonant sounds naturally; `vi-VN-HoaiMyNeural` achieves Southern warmth primarily through lexical choice and gentle pacing. |

In short: FTM's human voice actress sounds better because **live human emotion, breath articulation, and isolated-phoneme control cannot be matched by a general-purpose neural TTS voice on short, 1–2-syllable utterances**.

---

## 3. Voice & UI Localization Decision for Candy Memory (`v1.7.0`) and Missing FTM Clips

### 3.1 Decision Summary Across Missing FTM Clips and Candy Memory

| Target Scope | Chosen Voice / Text Approach | Rationale |
|---|---|---|
| **Missing FTM `OtherAudios` (`3` clips)** | **Original human actress `.wav` masters** (`curiouslearning/ftm-languagepacks`) | Preserves 100% single-speaker timbre, prosody, and `44.1 kHz` mono `64 kbps` MP3 coherence with the existing `100` built-in FTM clips. |
| **Candy Memory (`5` `talk_*` + `8` `guide_*` `.ogg` clips)** | **Southern Vietnamese `vi-VN-HoaiMyNeural`** (`rate="-6%"`, `pitch="+2Hz"`, `44.1 kHz` mono `96 kbps` Ogg Vorbis) | FTM's closed 103-clip pack lacks Candy Memory concepts; `vi-VN-HoaiMyNeural` excels on full multi-word Southern preschool sentences and matches `GCompris-qt-vi` & `Tux Paint`. |
| **Candy Memory On-Screen UI & Launcher Label** | **Localized to Vietnamese** (`Kẹo Ngọt Trí Nhớ`, `Mức dễ`/`Mức vừa`/`Mức khó`, `Bật/Tắt âm thanh`, `Toàn màn hình`, `Chạm lần nữa để thoát`) | Eliminates confusing English menu/toast text alongside Vietnamese audio; supported by `Roboto-Regular.ttf` (`0/146` missing Vietnamese NFC glyphs). |

### 3.2 Why Feed The Monster's Voice Cannot Be Used for Candy Memory

Although FTM's human actress sounds superior on isolated phonics and short praise, **FTM's audio pack cannot be used to voice Candy Memory** for four decisive technical and UX reasons:

1. **Closed, Non-Generative Audio Bank**: FTM provides `103` static `.mp3` files (`96` referenced) for letter/syllable reading puzzles—there is no TTS model, voice clone, or studio recording session available to generate new lines.
2. **Zero Vocabulary Overlap with Candy Memory**: None of Candy Memory's core gameplay concepts—*"viên kẹo"*, *"hai ô"*, *"hai hộp"*, *"một cặp kẹo"*, *"mức dễ"*, *"mức vừa"*, *"mức khó"*, *"thắng ba ván"*, *"bật âm thanh"*, *"tắt âm thanh"*—exist in FTM's `103`-clip phonics inventory.
3. **Speaker & Format Mismatch Risk**: Mixing FTM's close-mic human actress (e.g., borrowing `great.mp3` *"Giỏi!"* or `amazing.mp3` *"Tuyệt vời!"*, `64 kbps` MP3) with synthesized Edge-TTS guidance (`96 kbps` Ogg Vorbis) inside the same game would create an abrupt, unnatural switch between two different speakers and acoustic environments mid-round.
4. **Portfolio Consistency**: Standardizing all newly authored preschool narration on `vi-VN-HoaiMyNeural` (`rate="-6%"`, `pitch="+2Hz"`, `44.1 kHz` mono `96 kbps` `libvorbis`) maintains a single friendly virtual teacher voice across **`GCompris-qt-vi`** (`271` `.ogg` clips), **`Tux Paint`** (`951` `*_desc_vi.ogg` + `10` `symbols/027_0..9_vi.ogg` clips per `docs/TUX_PAINT_INSPECTION.md`), and **`Candy Memory`** (`13` spoken `.ogg` clips).

### 3.3 Why `vi-VN-HoaiMyNeural` Works Well in Candy Memory (Plus Gating Mitigation)

In `candy_memory/scripts/build_audio.py`, all `13` spoken clips (`5` replaced `talk_*` + `8` new `guide_*`, alongside `10` preserved baseline non-speech SFX = `23` `.ogg` files total) were synthesized strictly sequentially (`CONCURRENCY_LIMIT = 1`) using `vi-VN-HoaiMyNeural` (`rate="-6%"`, `pitch="+2Hz"`, `44100 Hz` mono `96 kbps` `libvorbis`, `-map_metadata -1`):

- **Zero 1-Syllable Collapse Regime**: Every Candy Memory clip is either a 2–3-syllable menu phrase (`1.872s`: *"Bật âm thanh"*, *"Tắt âm thanh"*, *"Mức dễ"*, *"Mức vừa"*, *"Mức khó"*) or a full multi-word Southern preschool sentence (`3.792s`–`5.376s`: e.g., `guide_intro.ogg` *"Con hãy chọn hai ô có viên kẹo giống nhau nhé!"*, `guide_mismatch0.ogg` *"Hai hộp này có viên kẹo khác nhau rồi, con thử tìm lại nhé!"*, `guide_mismatch1.ogg` *"Chưa giống nhau rồi, con nhớ vị trí viên kẹo vừa mở nhé!"*, `guide_almost.ogg` *"Chỉ còn một cặp kẹo nữa thôi, cố lên con nhé!"*, `guide_win0.ogg` *"Giỏi quá! Con tìm được hết kẹo rồi!"*, `guide_win1.ogg` *"Hoan hô! Con giỏi lắm, mình chơi tiếp nha!"*, `guide_tier_normal.ogg` *"Tuyệt vời! Thắng ba ván rồi, mình lên mức vừa nhé!"*, `guide_tier_hard.ogg` *"Siêu quá! Thắng ba ván liên tiếp rồi, thử mức khó nhé!"*). Direct listening confirms smooth, unhurried, warm delivery with zero syllable collapse.
- **Mistake & Cooldown Gating (`GameProgression.java`)**: Because neural TTS becomes fatiguing if triggered on every card flip, `se.tube42.kidsmem.control.GameProgression` strictly gates situational cues:
  - `INTRO`: Plays **once** per session/reset on first round start (`450ms` delay).
  - `MISMATCH`: Fires **only** on consecutive mismatch streaks **`2, 5, 8...`** (`(consecutiveMismatches - 2) % 3 == 0`), capped at **`MAX_MISMATCH_CUES_PER_ROUND = 3`**, with an **`8000 ms`** voice cooldown (`VOICE_COOLDOWN_MS = 8000L`) and `950ms` delay past `sound_no`.
  - `ALMOST`: Plays at most **once** per round when `remainingPairs == 1` **and** `roundMismatches >= 1` (skipped on flawless rounds), with a `4000 ms` cooldown (`ALMOST_COOLDOWN_MS = 4000L`) and `900ms` delay past `sound_yes`.
  - `WIN` / `TIER_NORMAL` / `TIER_HARD`: Plays on round completion (`1000ms` delay past `sound_end`), announcing tier-ups after `3` consecutive wins (`Easy -> Normal -> Hard`).
  - **Non-Overlapping Playback & Lifecycle Hygiene**: `ServiceProvider.playVoice()` / `playVoiceOne()` calls `stopVoice()` before starting a new clip (`0.95f` volume, avoiding immediate repeats via `voice_mem`), and `GameScene.onHide()` cancels pending `JobService` cues (`roundEpoch`) and stops voice playback immediately on scene exit.

### 3.4 Candy Memory UI Vietnamese Translation Rationale

Although a 4-year-old child interacts primarily through icons and voice cues, `Candy Memory` displays visible text on `MenuScene` (`MODE_NAMES`, sound/fullscreen toggles, `"Press again to exit"`) and the Android launcher (`app_name`). Leaving English UI labels alongside Vietnamese audio would create a jarring bilingual mismatch for both child and caregiver, and leaving English `talk_*.ogg` files would speak English whenever the child taps the speaker or difficulty buttons.

Because the bundled `android/assets/fonts/Roboto-Regular.ttf` (`883` glyphs) already provides **`146/146`** Vietnamese NFC characters (`0` missing), all on-screen UI strings were translated into natural Vietnamese (`"Kẹo Ngọt Trí Nhớ"`, `MODE_NAMES = {"Mức dễ", "Mức vừa", "Mức khó"}`, `"Bật âm thanh"`, `"Tắt âm thanh"`, `"Toàn màn hình"`, `"Chạm lần nữa để thoát"`), `Constants.FONT_CHARSET` was expanded to include all `146` Vietnamese NFC lowercase/uppercase characters, and all `5` `talk_*.ogg` clips were replaced in-place with Vietnamese `vi-VN-HoaiMyNeural` recordings.

---

## 4. Verification & Reproducibility Summary

All findings in this report are backed by reproducible scripts and automated E2E checks inside `<local-workspace>\scratch\kids_games_vi`:

- **Report Compliance (`T1.DOC.02`)**: Verified via `e2e_tests/tier1_deliverables.py` (`>= 500` characters, explicitly documenting `Feed The Monster` / `FTM`, `vi-VN-HoaiMyNeural`, and `Candy Memory`).
- **Audio & Packaging Verification**:
  - **Feed The Monster (`FeedTheMonster_v1.8.0_vi.apk`)**: `103` local `.mp3`s (`44.1 kHz` mono `64 kbps` CBR), `96/96` JSON-referenced clips present (`3` `OtherAudios` recovered from `ftm-languagepacks`), `0` remote HTTP/HTTPS audio URLs, NFC `"mép"`, fixed `"Tuyệt"`/`"Giỏi"` capitalization, Level 0 disjoint foilstones, Vietnamese default launch, `NotoSans-Regular.ttf`, `zipalign -c -v 4`, and `apksigner` v1+v2+v3.
  - **Tux Paint (`TuxPaint_v0.9.35_vi.apk`)**: `951` `*_desc_vi.ogg` + `10` `027_0..9_vi.ogg` (`44.1 kHz` mono `96 kbps` Vorbis, `ZIP_STORED`), `tuxpaint.cfg` (`lang=vietnamese`), `496`-entry `tuxpaint.mo`, `vi.ttf` (`DejaVu Sans`), `0` foreign `_desc*` files, `zipalign -c -v 4`, and `apksigner` v1+v2+v3.
  - **Candy Memory (`CandyMemory_v1.7.0_vi.apk`)**: `23` `.ogg`s (`10` baseline SFX + `5` `talk_*` + `8` `guide_*`, `44.1 kHz` mono `96 kbps` Vorbis), `Roboto-Regular.ttf` (`146/146` VN NFC glyphs), `GameProgressionTest` (`5/5` JVM suites), `targetSdkVersion=33`, `android:exported="true"`, `zipalign -c -v 4`, and `apksigner` v1+v2+v3.
- **Full E2E Suite & Exclusions**: Executed sequentially via `python e2e_tests\run_e2e.py --apk all --tier all [--no-device] --json-out e2e_report.json` and `python -m unittest discover -s e2e_tests\tests -v`, confirming zero excluded games (`Lalumo`, `Sugarizer`, `BabbyPaint`, `Colorbook`, `LetterBox`) exist anywhere in `kids_games_vi`.
