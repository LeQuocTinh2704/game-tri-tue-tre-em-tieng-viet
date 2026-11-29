> **Ghi chú:** Báo cáo khảo sát này là ảnh chụp nghiên cứu ban đầu. Quyết định phát hành và giọng đọc hiện tại được cập nhật trong README và các báo cáo kiểm tra âm thanh.

# Curated Open-Source Android Educational Games for 4-Year-Olds (with GCompris Baseline)

> **Purpose**: Verified catalog and technical selection report for choosing the next **1–2 open-source Android-buildable educational games** to localize into Southern Vietnamese (`vi-VN-HoaiMyNeural`) for a ~4-year-old child, building directly on our `GCompris-qt-vi` engineering pipeline (`docs/LOCALIZATION_PLAYBOOK.md`).

---

## 1. Executive Summary & Selection Criteria

To complement `GCompris-qt-vi` (`v26.2`, 197 general activities), every candidate repository was evaluated against five strict criteria:

1. **Age Fit (~4-Year-Old Pre-Reader)**: Touch-first controls, visual/audio guidance, zero mandatory reading fluency, and playful preschool pacing.
2. **Southern Vietnamese TTS Feasibility**: Clean separation of audio/text assets so our sequential Edge-TTS (`vi-VN-HoaiMyNeural`) + FFmpeg pipeline (`docs/LOCALIZATION_PLAYBOOK.md`) can localize UI labels and generate crisp `44.1 kHz` mono voice-overs.
3. **100% Offline & Child-Safe**: Zero ads, zero tracking, zero mandatory runtime CDN downloads, and true OSI-approved open-source licensing.
4. **Android Buildability on Low-RAM Windows**: Target host is an Intel Core i3-6100 (2C/4T) with `7.7 GB` usable RAM. Frameworks that build sequentially with Node + Capacitor/Gradle (`--no-daemon --max-workers=1`) score higher than heavy Unity 2019 LTS, full Flutter+NDK engines, or Bash-dependent NDK cross-builds.
5. **Reference Baseline (`GCompris-qt-vi`)**: Included as the gold-standard benchmark (`9.8/10` 4yo fit, proven offline `.rcc` + `271` `.ogg` voice pipeline).

### Key Verification Tagging Note
- **`[Live Nov 2026]`**: Verified directly via GitHub REST API, `raw.githubusercontent.com`, or F-Droid package records during the M3 verification pass (`teamwork_spec_miner_m3_2`).
- **`[Survey 2 Inherited]`**: Secondary reference repositories verified via web search in the initial survey pass (`teamwork_spec_miner_survey_2`) that hit unauthenticated GitHub REST API `403` rate limiting during the M3 batch check.

---

## 2. Master Comparison Table (Verified Candidates & Reference Baseline)

| # | Project & Primary Repo URL | F-Droid / Store | License | Stars & Latest Version | Tech Stack & Low-RAM Windows Buildability | 4yo Fit | Southern `vi` TTS Feasibility | Pros / Cons Summary |
|---|---|---|---|---|---|---|---|---|
| **1** | **GCompris** *(Reference Baseline)*<br>`https://invent.kde.org/education/gcompris`<br>(Mirror: `https://github.com/KDE/gcompris`) | F-Droid (`net.gcompris.full`) | `AGPL-3.0-only` | `63★` mirror, `v26.0–v26.2` (2026, pushed `2026-11-26`) `[Live Nov 2026]` | **Qt 6 / QML / C++** + Android NDK/CMake (`rcc` + pure-Python `.qm`/APK proven in `GCompris-qt-vi`) | **9.8/10** | **Proven (10/10)** — `271` `.ogg` voices + `3,753` `.qm` strings + 3-layer offline `.rcc` | **Pros**: 197 activities, star-tiered, gold-standard pedagogy. **Cons**: Heavy C++/Qt6 toolchain from source; already localized by us. |
| **2** | **FeedTheMonsterJS**<br>`https://github.com/curiouslearning/FeedTheMonsterJS`<br>*(Companions: `ftm-languagepacks`, `CRcontainer`)* | Curious Learning PWA / Play (Unity sibling) | `MIT` (`LICENSE` = `MIT`; `package.json` = `"ISC"`; `ftm-languagepacks`: `BSD-2-Clause`) | `5★`, **`v1.8.0`**, pushed `2026-11-23` `[Live Nov 2026]` | **HTML5 Canvas / TS / Workbox + `@capacitor/android ^4.4.0`** *(no `android/` or `capacitor.config.*` in repo yet — requires `cap init` + `cap add android`)*. Light sequential Node + standalone Gradle build on Windows. | **9.5/10** | **Very High (10/10)** — Already has `lang/vietnamese/ftm_vietnamese.json` (77 levels) + `100` `.mp3`s! | **Pros**: Fills GCompris's structured phonics gap; MIT; Vietnamese pack exists. **Cons**: 96 CDN URLs (3 `OtherAudios` `.mp3`s missing/404 in repo); audio needs `vi-VN-HoaiMyNeural` audit/synth + Level 0 fixes. |
| **3** | **Lalumo**<br>`https://github.com/Eastcoast-Laboratories/Lalumo` | F-Droid (`com.lalumo.app`) | `GPL-3.0-or-later` | `3★`, **`v7.3`** (`package.json`, tag `7.2`; F-Droid `v5.4`->`v6.0`), pushed `2026-10-16` `[Live Nov 2026]` | **JS + Capacitor + Android Gradle**. Fast, low-RAM Windows build, **but `npm run build` (`sync-strings`) uses POSIX `mkdir -p` / `cp`** — run via Git Bash / WSL2 (or `npm config set script-shell`). | **8.8/10** | **High** — `.json` l10n + local `.mp3`/`.ogg` audio; minimal UI text for pre-readers | **Pros**: Covers preschool pitch, melody, rhythm, animal sounds; child lock; offline. **Cons**: Small community (`3★`); music-only scope; POSIX shell build step. |
| **4** | **Tux Paint (Android)**<br>`https://github.com/tux4kids/Tuxpaint-Android`<br>(Core: `https://sourceforge.net/projects/tuxpaint/`) | F-Droid (`org.tuxpaint`) | `GPL-2.0-or-later` | `81★`, **`0.9.35`** (June 1, 2025), pushed `2026-07-25` `[Live Nov 2026]` | **C + SDL2 / SDL2_mixer + Android NDK + Gradle** (`mkzip_assets.sh`). Easier in WSL2/Linux than native Windows. | **9.2/10** | **High** — `libintl-lite` (`.po`) + spoken stamp audio (`pict_vi.ogg`) | **Pros**: Iconic 3–12yo drawing suite, magic tools, spoken rubber stamps. **Cons**: Higher NDK/WSL2 build friction on Windows. |
| **5** | **Sugarizer**<br>`https://github.com/llaske/sugarizer`<br>(`llaske/sugarizer-apkbuilder`) | Historical F-Droid / Play / Web | `Apache-2.0` | **`231★`** *(corrected from ~580+★)*, **`v2.0.0`** (`2026-07-17`), pushed `2026-11-26` `[Live Nov 2026]` | **HTML5/JS/Vue.js + Apache Cordova** (+ Docker `sugarizer-apkbuilder`). Manageable on Windows if activities are trimmed. | **8.0/10** | **High** — Per-activity `locales/*.json` + `.ogg`/`.mp3` (*Abecedarium*/*Speak*) | **Pros**: Major `v2.0.0` Vue rewrite; *Abecedarium*, *Tangram*, *Physics*, *Paint*, *Clock*. **Cons**: Launcher UI less intuitive for 4yo unless curated. |
| **6** | **BabbyPaint**<br>`https://github.com/alexjyong/BabbyPaint` | F-Droid (`dev.alexjyong.babbypaint`) | `GPL-3.0-only` | `16★`, Capacitor overhaul, pushed `2026-10-20` `[Live Nov 2026]` | **HTML/JS/CSS + Capacitor + Android Gradle**. Instant, minimal-RAM Windows build. | **8.5/10** | **Moderate/Trivial** — Minimal UI text; custom spoken color/SFX hooks easy in JS | **Pros**: 2–5yo distraction-free finger painting + parental lock. **Cons**: Basic feature set (no spoken stamps like Tux Paint). |
| **7** | **Colorbook : Drawing for Kids**<br>`https://github.com/sidhant947/Colorbook` | F-Droid (`com.sidhant.colorbook`) | `GPL-3.0-only` | `1★`, Initial release, pushed `2026-10-31` `[Live Nov 2026]` | **Native Android (Java/Kotlin) + Gradle**. Simple Android Gradle build. | **8.0/10** | **Moderate** — `res/values-vi/strings.xml`; no built-in voice engine | **Pros**: Clean offline coloring/sketchbook for 2–6yo, zero ads. **Cons**: Very new (`1★`); needs custom `MediaPlayer` hooks for voice. |
| **8** | **Candy Memory**<br>`https://github.com/tube42/candymem` | F-Droid | `GPL-2.0-only` | `18★`, Stable libGDX build, pushed `2023-04-23` `[Live Nov 2026]` | **Java + libGDX + Gradle**. Lightweight Android build. | **7.8/10** | **Low–Moderate** — Visual match-two; spoken `vi` card names easy to hook in libGDX | **Pros**: Zero reading needed (3–7yo), F-Droid maintained. **Cons**: Single mechanic; low upstream churn since 2023. |
| **9** | **LetterBox**<br>`https://gitlab.com/muelli/letterbox` | F-Droid (`ch.cryptobit.letterbox`) | `GPL-3.0-only` | **`v0.1.1`** (`2026-09-03` F-Droid update) `[Live Nov 2026]` | **Native Android**. Small lightweight build. | **7.5/10** | **Moderate** — Small animal-to-letter matching set; easy to extend with VN animals/voices | **Pros**: Cute offline toddler animal-letter matching. **Cons**: Very narrow scope compared to `FeedTheMonsterJS` or `GCompris`. |
| **10** | **KRIDO Kids Games** *(Watchlist)*<br>`https://github.com/OPSHARP/KRIDO` | `com.krido.kidsapp` | `MIT` | `~0–1★`, active 2026 `[Live Nov 2026]` | **Flutter + Riverpod + SQLite**. Heavier Flutter SDK/Gradle footprint on 7.7 GB RAM Windows. | **7.5/10** | **Moderate** — English-only currently; requires Flutter l10n + audio asset wiring | **Pros**: `MIT` license, 28+ offline mini-games (3–8yo tracing, counting, shapes). **Cons**: Very early adoption (`~0–1★`); heavier Flutter build. |
| **11** | **RUTMath** *(Older Edge)*<br>`https://github.com/przemarbor/RUTMath` | F-Droid (`v0.2.5`) | `GPL-3.0-only` | `20★`, `v0.2.5`, pushed `2025-09-25` `[Live Nov 2026]` | **Kotlin + Gradle (`build.gradle.kts`)**. Clean modern build. | **6.5/10** | **Moderate** — Standard Android `strings.xml`; no preschool TTS engine | **Pros**: Clean Kotlin codebase. **Cons**: Targets 5–9yo primary arithmetic equations, above 4yo pre-readers. |
| **12** | **ScratchJr** *(Archived)*<br>`https://github.com/LLK/scratchjr` | Official Android/iOS | `BSD-3-Clause` *(trademark limits)* | `~63★`, **Archived `2023-05-01`** `[Survey 2 Inherited]` | **HTML5/JS + Android Studio Gradle** + Node/Python/SVG tools (older AGP needs patching). | **7.0/10** | **Moderate** — Shared JS strings + bundled SFX/audio | **Pros**: Icon-based storytelling blocks (5–7yo). **Cons**: Archived upstream; older Gradle build maintenance risk. |
| **13** | **Paintroid (Pocket Paint)**<br>`https://github.com/Catrobat/Paintroid` | Google Play / Zapstore | `AGPL-3.0-or-later` | `~511★`, Active 2025–2026 `[Survey 2 Inherited]` | **Native Android (Java/Kotlin) + Gradle**. Larger feature/dependency build. | **6.0/10** | **Moderate** — Crowdin + `strings.xml`; no voice-over engine | **Pros**: Mature drawing app. **Cons**: Dense multi-layer toolbar targets ages 6–16+, too complex for 4yo. |
| **14** | **Blockly Games**<br>`https://github.com/google/blockly-games` | Web / custom WebView (`vn.blocklygames.offline`) | `Apache-2.0` | `~1.4K★`, Unarchived (low-freq l10n updates) `[Survey 2 Inherited]` | **HTML/JS + Closure/Make** -> Android `WebView` APK. | **5.5/10** | **Already `vi` text** — JSON/JS message tables; no voice narration | **Pros**: Classic algorithmic puzzles. **Cons**: Targets 6–12yo (reading & angles beyond early levels). |
| **15** | **Minuet**<br>`https://invent.kde.org/education/minuet` | KDE (`minuet.kde.org`) | `GPL-2.0-or-later` | Active 2025–2026 `[Survey 2 Inherited]` | **Qt/QML (Kirigami) + C++ + CMake + Csound**. Desktop-first; harder Windows Android build. | **5.0/10** | **Moderate** — KDE `.po` + Qt/Csound | **Pros**: Ear training & music theory. **Cons**: Intervals/chords/scales target 7+yo music students. |
| **16** | **Lichess Mobile**<br>`https://github.com/lichess-org/mobile` | Google Play | `GPL-3.0` | `~2.5K–2.7K★`, Very Active 2025–2026 `[Survey 2 Inherited]` | **Flutter + Dart + Stockfish NDK + Gradle**. Heavy build on 7.7 GB RAM Windows. | **4.0/10** | **Already `vi` text** — Crowdin `.arb`; no child voice narration | **Pros**: Has Kid Mode (6–14yo). **Cons**: Chess rules & heavy Flutter/NDK build unsuitable for 4yo. |
| **17** | **Simon Tatham's Puzzles**<br>`https://github.com/chrisboyle/sgtpuzzles` | F-Droid | `MIT` | `~749★`, Active 2025–2026 `[Survey 2 Inherited]` | **C (NDK) + Java + Gradle**. Clean F-Droid Android port. | **3.5/10** | **Low** — Text menus/rules; abstract logic | **Pros**: Polished offline logic suite. **Cons**: Targets 7+yo / adults (Mines, Sudoku, Net). |

---

## 3. Deep-Dive Candidate Profiles & GCompris Baseline

### 3.1 Reference Baseline: GCompris (`GCompris-qt-vi`)
- **Repositories**: `https://invent.kde.org/education/gcompris` (GitHub mirror `KDE/gcompris`, `63★`, `AGPL-3.0-only`, `v26.0–v26.2`, pushed `2026-11-26`).
- **Role**: Our completed benchmark (`dist/GCompris-TiengViet-FullVoice.apk`, `113.6 MB`, `197` activities, `3,753` UI strings, `271` Southern Vietnamese `.ogg` voices). Because GCompris already covers broad preschool logic, numbers, colors, shapes, and basic letters, the next 1–2 games should fill **complementary developmental gaps**: (1) structured Vietnamese phonics/syllable progression, and (2) musical ear training or creative drawing/puzzles.

### 3.2 Key Discovery — `curiouslearning/FeedTheMonsterJS` (Phonics & Early Reading)
- **Repositories Verified Live**:
  - **`curiouslearning/FeedTheMonsterJS`** (`LICENSE` `MIT` / `package.json` `"license": "ISC"`, `5★`, **`v1.8.0`**, pushed `2026-11-23`, `archived=False`) — primary target.
  - **`curiouslearning/ftm-languagepacks`** (`BSD-2-Clause`, `2★`, pushed `2024-06-04`) — contains `VIETNAMESE/` (`art/`, `json/`, `jsonlevels/`, `levels/`, `sounds/`).
  - **`curiouslearning/CRcontainer`** (`MIT`, `0★`, pushed `2026-11-23`) — optional Java WebView Android wrapper.
  - **`curiouslearning/FeedTheMonster`** (`BSD-2-Clause`, `7★`, pushed `2025-11-04`) — Unity 2019.4 LTS + Firebase version (**avoid** on 7.7 GB RAM Windows in favor of `FeedTheMonsterJS`).
- **Crucial Technical Discovery (Vietnamese Pack Already Exists in Repo!)**:
  - `FeedTheMonsterJS` already includes **`lang/vietnamese/`** (`102` total tree entries):
    - `lang/vietnamese/ftm_vietnamese.json` (`306,275` bytes)
    - `lang/vietnamese/audios/` (`100` `.mp3` files, e.g., `a.mp3`, `b.mp3`, `bành.mp3`, `ch.mp3`, `chíp.mp3`, `cún.mp3`, `amazing.mp3`, `fantastic.mp3`)
  - **Android Capacitor Dependencies (`package.json`, `webpack.config.js`)**: Already bundles `@capacitor/android ^4.4.0`, `@capacitor/core ^4.4.0`, `@capacitor/cli ^4.4.0`, `workbox-cli`, and `copy-webpack-plugin` (`{ from: "./lang", to: "./lang" }`). **However, `main` ships neither an `android/` directory nor `capacitor.config.ts`/`capacitor.config.json`**, so `npx cap init` and `npx cap add android` must be run once before `npx cap sync android`.
  - **Language Loading (`src/common/global-variables.ts`, `src/data/api-data.ts`)**: `lang` defaults via `urlParams.get("cr_lang") ?? "english"`, and `URL = "./lang/" + lang + "/ftm_" + lang + ".json"` performs a purely local relative fetch!
  - **Verified `ftm_<lang>.json` Schema (`src/data/data-modal.ts`)**:
    - Top-level keys: `title` (`"Nuôi quái vật"`), `RightToLeft` (`false`), `FeedbackTexts` (`["Tuyệt vời", "tuyệt", "giỏi"]`), `majversion` (`3`), `minversion` (`15`), `langname` (`"VIETNAMESE"`), `FeedbackAudios` (`string[3]`), `OtherAudios` (`{"Select your player", "Watch me grow", "Are you sure"}`), and `Levels` (`77` levels).
    - Each level carries `LevelMeta` (`LevelNumber`, `PromptType`: `"Visible" | "Hidden"`, `LevelType`: `"LetterOnly" | "LetterInWord" | "Word"`, `csvType`, `PromptFadeout`, `LetterGroup`) and `Puzzles[]` (`SegmentNumber`, `targetstones`, `prompt: {PromptText, PromptAudio}`, `foilstones`).
- **Four Specific Gaps We Must Fix Using Our Playbook**:
  1. **Offline Audio Migration & 3 Missing `OtherAudios` Files**: All `90` unique `PromptAudio` entries + `3` `FeedbackAudios` + `3` `OtherAudios` (`96` audio refs total) currently point to remote HTTPS CDN URLs (`https://feedthemonster.curiouscontent.org/lang/vietnamese/audios/*.mp3`) instead of local `./lang/vietnamese/audios/*.mp3`. Crucially, diffing the `96` JSON refs against the `100` files in `lang/vietnamese/audios/` reveals that **all 3 `OtherAudios` files (`Select-your-player.mp3`, `are-you-sure.mp3`, `watch-me-grow.mp3`) are missing from the upstream repo (`HTTP 404`)** (while 7 unused `.mp3`s sit in `audios/`), so those 3 files must be synthesized via `vi-VN-HoaiMyNeural` (or sourced/converted from `ftm-languagepacks`) before rewriting URLs—otherwise offline audio breaks on those prompts.
  2. **Missing `android/` & `capacitor.config.*` Scaffold**: Because `main` omits `android/` and `capacitor.config.*`, running `npx cap sync android` directly fails until `npx cap init` + `npx cap add android` are run (and Gradle uses `.\gradlew.bat` on Windows).
  3. **Upstream Dataset & Capitalization Bugs**: `FeedbackTexts` has lowercase `"tuyệt"`; Level 0 **Segment 0** has duplicate foilstone `["b", "b"]` (`target: "d"`), Segment 1 has foilstone `"a"` duplicating target `"a"`, and Segment 3 has foilstone `"nh"` duplicating target `"nh"`.
  4. **Southern Vietnamese Audio Audit/Regeneration**: Upstream `.mp3` clips have not yet been audited for accent/clarity and should be verified or regenerated with `vi-VN-HoaiMyNeural` (following our 1-syllable phoneme probing rule from `docs/LOCALIZATION_PLAYBOOK.md` §4.1).

### 3.3 `Eastcoast-Laboratories/Lalumo` (Preschool Music & Auditory Thinking)
- **Repo & Stats**: `https://github.com/Eastcoast-Laboratories/Lalumo` | `GPL-3.0-or-later` | `3★` | `v7.3` (`package.json`, tag `7.2`; F-Droid `com.lalumo.app` `v5.4`->`v6.0`) | pushed `2026-10-16`.
- **Why It Fits**: Directly addresses preschool pitch, melody, rhythm, timbre, and animal sound discrimination—areas where GCompris is minimal for 4-year-olds. Features picture-based UI, animal characters, child lock, and offline execution.
- **Build & Localization**: JavaScript + Capacitor + Android Gradle builds smoothly on 7.7 GB RAM Windows (`--no-daemon --max-workers=1`); uses `.json` localization + local `.mp3`/`.ogg` audio with minimal reading text. **Windows Build Caveat**: `Lalumo/package.json` `"build"` invokes `"sync-strings"`, which uses POSIX `mkdir -p` and `cp` and fails under native Windows `cmd.exe` unless run via Git Bash / WSL2 (or `npm config set script-shell`).

### 3.4 `tux4kids/Tuxpaint-Android` (Creative Drawing + Spoken Rubber Stamps)
- **Repo & Stats**: `https://github.com/tux4kids/Tuxpaint-Android` (core at SourceForge) | `GPL-2.0-or-later` | `81★` | `0.9.35` (June 1, 2025) | pushed `2026-07-25` | F-Droid `org.tuxpaint`.
- **Why It Fits**: Best-in-class 3–12yo creative painting app with large touch buttons, playful SFX, magic tools, and **localized spoken rubber stamps** (`pict_vi.ogg` in `/stamps/`, powered by `SDL2_mixer` + `libintl-lite` `.po`).
- **Build Caveat**: Because it uses C + SDL2 + Android NDK + Bash (`mkzip_assets.sh`), building on **WSL2/Linux** is significantly smoother than native Windows.

### 3.5 `llaske/sugarizer` (`v2.0.0`, Curated Multi-Activity Suite)
- **Repo & Stats**: `https://github.com/llaske/sugarizer` | `Apache-2.0` | **`231★`** (corrected from earlier ~580+ estimate) | **`v2.0.0`** (released `2026-07-17`) | pushed `2026-11-26`.
- **Why It Fits**: Major Vue.js core rewrite with new *Human Body*, *Stickman*, and Physics Water mode alongside *Abecedarium*, *Tangram*, *Paint*, *TamTamMicro*, *Physics*, and *Clock*. Per-activity `locales/*.json` and `.ogg`/`.mp3` audio support localization cleanly.
- **Caveat**: Best deployed as a **trimmed preschool build** (6–8 curated activities) because Sugar's default 40+ activity desktop-style launcher can overwhelm a 4-year-old.

### 3.6 Focused Single-Purpose Alternatives (`BabbyPaint`, `Colorbook`, `Candy Memory`, `LetterBox`, `KRIDO`)
- **`alexjyong/BabbyPaint`** (`GPL-3.0-only`, `16★`, pushed `2026-10-20`, F-Droid `dev.alexjyong.babbypaint`): Minimal 2–5yo Capacitor finger-painting canvas with parental lock—effortless Windows build if you want simple drawing without Tux Paint's NDK toolchain.
- **`sidhant947/Colorbook`** (`GPL-3.0-only`, `1★`, pushed `2026-10-31`, F-Droid `com.sidhant.colorbook`): Clean native Java/Kotlin offline coloring book (2–6yo); needs custom `MediaPlayer` hooks for voice feedback.
- **`tube42/candymem`** (`GPL-2.0-only`, `18★`, pushed `2023-04-23`, F-Droid): Stable libGDX visual card-matching game (3–7yo); easy to add spoken Southern `vi` card names on match.
- **`muelli/letterbox`** (`https://gitlab.com/muelli/letterbox`, `GPL-3.0-only`, `v0.1.1` `2026-09-03`, F-Droid `ch.cryptobit.letterbox`): Offline toddler animal-to-starting-letter matching; charming but much smaller scope than `FeedTheMonsterJS`.
- **`OPSHARP/KRIDO`** (`MIT`, `~0–1★`, active 2026, Flutter + Riverpod + SQLite): 28+ offline mini-games for ages 3–8 (tracing, counting, shapes, colors); kept on the **2026 watchlist** due to near-zero community adoption (`~0–1★`) and heavier Flutter build cost on 7.7 GB RAM Windows.

---

## 4. Excluded & Out-of-Scope Projects Table

| Exclusion Category | Project & Source | Verified Reason Excluded |
|---|---|---|
| **Wrong Age Fit (Ages 7+ / Primary / Adults)** | **PUZZLE (304 Brain Games)** (`sidhant947/Puzzle`, `290★`, `GPL-3.0`, Flutter, pushed `2026-11-25`) | Minesweeper, 2048, Sudoku, N-Back, Crosswords — targets older children and adults. |
| **Wrong Age Fit** | **ROTA** (`HarmonyHoney/ROTA`, `341★`, `MIT`, Godot 4, pushed `2026-06-25`) | Gravity-bending puzzle platformer for ages 7+ / general gamers. |
| **Wrong Age Fit** | **LearnMath** (`sidhant947/LearnMath`, `32★`, `GPL-3.0`, Flutter, pushed `2026-10-27`) | Primary school mental arithmetic speed drills (`com.sidhant.learnmath`). |
| **Wrong Age Fit** | **Catroid** (`Catrobat/Catroid`, `~490★`, `AGPL-3.0` `[Survey 2]`) & **Music Blocks** (`sugarlabs/musicblocks`, `~932★`, `AGPL-3.0` `[Survey 2]`) | Visual programming / music-math environments designed for ages 8+. |
| **Wrong Age Fit** | **TuxMath** (`tux4kids/tuxmath`, `~54★`, `GPL-3.0-or-later` `[Survey 2]`) | Desktop C/SDL codebase; rapid-fire arithmetic shooting targets 6–12yo. |
| **Desktop-Only / Archived / Abandoned** | **Kolibri Android Installer** (`learningequality/kolibri-installer-android`, `31★`, `MIT`, **`archived=True` `2026-07-15`**) | Heavy Python/Chaquopy classroom LMS content server, not a lightweight 4yo touch game; repo archived. |
| **Desktop-Only / Abandoned** | **Childsplay** (`nongnu.org/projects/childsplay`), **Omnitux** (`edupals/omnitux`), **PySyCache** (SourceForge) | Python/Pygame desktop-only suites discontinued >10 years ago with no Android ports. |
| **Desktop-Only** | **KLettres** (`invent.kde.org/education/klettres`, `GPL-2.0-or-later`) | Active Qt6/KF6 KDE app, but desktop-focused without primary standalone Android APK distribution. |
| **Abandoned** | **Learning Memory** (`niccokunzmann/app.memory.quelltext.eu`, `~8★`, `AGPL-3.0-or-later`) | Inactive/abandonware since ~2020–2022 (`candymem` or Sugarizer Memory preferred). |
| **Non-OSI / Closed-Source** | **OctoStudio** (`octostudio.org`), **Kids Zone** (`YasienDwieb/kids-games`, `PolyForm Shield 1.0.0`), **AI4Kids Android** (`alfredang/ai4kids_android`, `2★`, no `LICENSE`) | Closed-source (`OctoStudio`), source-available non-OSI (`PolyForm Shield`), or missing OSI `LICENSE` + requires DeepSeek API key (`ai4kids_android`). |
| **Minimal / Non-Educational / Wrong Match** | **Sofi Games** (`RazHadas/sofi-games`, `2★`, HTML5), **Antox**, **TuxTyping**, **Endless**, **Aprender** | Too minimal (1–3yo bubble-pop, `2★`); `Antox` is a Tox encrypted messenger; `TuxTyping` is desktop C/SDL typing; `Endless` is an OS/content ecosystem; `Aprender` is a generic Spanish term. |

---

## 5. Recommended Next 1–2 Games & Execution Plan

### Pick #1 (Highest Priority — Early Literacy & Phonics): `curiouslearning/FeedTheMonsterJS`
- **Why #1**: Directly complements `GCompris-qt-vi` with a dedicated, joyful 77-level pre-reader phonics loop (`3–7yo`, `MIT` license / `package.json` `"ISC"`), already ships `lang/vietnamese/ftm_vietnamese.json` + `100` `.mp3` files + `@capacitor/android ^4.4.0` in `package.json`, and builds comfortably within 7.7 GB RAM Windows.
- **Concrete Execution Plan (Reusing `docs/LOCALIZATION_PLAYBOOK.md`)**:
  1. **Audit, Synthesize Missing `OtherAudios` & Regenerate Audio (`CONCURRENCY_LIMIT = 1`)**: Download/inspect the 100 upstream `.mp3` files in `lang/vietnamese/audios/` and regenerate unclear or Northern-accented clips using our verified `vi-VN-HoaiMyNeural` Edge-TTS + `imageio_ffmpeg` pipeline (`44.1 kHz` mono `.mp3`, applying our `"ích xì"` / `"ét sì"` / `"chữ ớ"` 1-syllable phoneme probing methodology). **Crucially, synthesize the 3 missing `OtherAudios` files (`Select-your-player.mp3`, `are-you-sure.mp3`, `watch-me-grow.mp3`, which return HTTP `404` in upstream `lang/vietnamese/audios/`) via `vi-VN-HoaiMyNeural` (or source/convert them from `ftm-languagepacks`)** before rewriting the JSON URLs—otherwise offline audio breaks on those prompts.
  2. **Patch `lang/vietnamese/ftm_vietnamese.json` for 100% Offline & Accuracy**:
     - Once all 96 referenced `.mp3` files exist locally (including the 3 `OtherAudios`), rewrite all `96` remote CDN references (`90` `PromptAudio` + `3` `FeedbackAudios` + `3` `OtherAudios` at `https://feedthemonster.curiouscontent.org/lang/vietnamese/audios/*.mp3`) to local `./lang/vietnamese/audios/*.mp3`.
     - Fix `FeedbackTexts` (`"tuyệt"` -> `"Tuyệt"` / Southern 4yo praise) and Level 0 duplicate foilstones (Segment 0 `"b"`, `"b"`, Segment 1 `"a"`, and Segment 3 `"nh"`).
     - Enforce Unicode NFC across all JSON text.
  3. **Default to Vietnamese, Scaffold Capacitor & Build Low-RAM Android APK**:
     - Default `lang` in `src/common/global-variables.ts` to `"vietnamese"` (so opening the app directly launches Vietnamese offline without query params).
     - Because `FeedTheMonsterJS` `main` has `@capacitor/android` in `package.json` **without an `android/` folder or `capacitor.config.*`**, initialize Capacitor once before syncing (`npx cap init` + `npx cap add android`), then run sequentially on Windows: `npm run build` -> `npx cap sync android` -> `cd android && .\gradlew.bat assembleRelease --no-daemon --max-workers=1 -Dorg.gradle.jvmargs="-Xmx1536m"` -> `zipalign -p -f 4` -> `java -Xmx48m -XX:+UseSerialGC -jar apksigner.jar sign` (v1+v2+v3). *(Note: Android Gradle compilation itself with `-Xmx1536m` is a standalone build step outside the `< 150 MB` Python/CLI script envelope, fitting comfortably within `7.7 GB` RAM only when run sequentially with no parallel workloads.)*
     - Verify Airplane Mode launch, zero CDN requests, and audio clarity via `read_file` + ADB smoke test.

### Pick #2 (Choose 1 Complementary App Based on Interest & Toolchain)
- **Option 2A (Recommended — Music & Auditory Thinking): `Eastcoast-Laboratories/Lalumo`** (`GPL-3.0-or-later`, `v7.3`, Capacitor + Gradle)
  - *Why*: Fills the musical pitch/rhythm/animal-sound gap for 4-year-olds with a picture-first UI, child lock, and the same lightweight Capacitor + single-worker Gradle build workflow as `FeedTheMonsterJS`.
  - *Execution*: Localize `.json` labels to 4yo Southern Vietnamese (`"chạm"`, `"nút OK"`), bundle any spoken Southern `vi` encouragement/instructions via `vi-VN-HoaiMyNeural`, and build/sign sequentially. **Windows caveat**: `Lalumo/package.json` `"build"` invokes `"sync-strings"` (`mkdir -p` / `cp`), which fails under native Windows `cmd.exe` unless executed via Git Bash / WSL2 (or `npm config set script-shell`).
- **Option 2B (Alternative — Creative Drawing with Spoken Stamps): `tux4kids/Tuxpaint-Android`** (`GPL-2.0-or-later`, `0.9.35`, `81★`) *or* **`llaske/sugarizer` (`v2.0.0`, `Apache-2.0`, `231★`)**
  - Choose **`Tux Paint`** (compiling via **WSL2/Linux NDK** to avoid Windows Bash/SDL2 friction) if creative drawing + Southern Vietnamese spoken rubber stamps (`pict_vi.ogg` generated via `tts_generator.py`) is the priority—or **`BabbyPaint`** (`16★`, Capacitor) for instant native Windows drawing.
  - Choose **`Sugarizer v2.0.0`** only if you want another multi-activity suite and are willing to trim it down to 6–8 curated 4-year-old activities (*Abecedarium*, *Tangram*, *Paint*, *Physics*, *Clock*, *TamTamMicro*).
