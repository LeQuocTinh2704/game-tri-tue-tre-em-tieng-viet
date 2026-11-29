# VieNeu-TTS Setup, Hardware Safety & Female Voice Selection Record

> **Project**: `kids_games_vi` & `GCompris-qt-vi` — Vietnamese Preschool Educational Android Games (4-Year-Old Target Audience, 100% Offline)<br>
> **Milestone**: M1 (`F1` — `vieneu-tts` Setup, Smoke Test & Voice Selection)<br>
> **Package**: `vieneu==3.8.5` (torch-free CPU/ONNX `fp32` backend)<br>
> **Host Target**: Windows 64-bit (`Intel(R) Core(TM) i3-6100 CPU @ 3.70GHz`, 2C/4T, `AVX2=True`, `AVX512F=False` / NO VNNI, `7.699 GB` RAM, `Intel(R) HD Graphics 530`)<br>
> **Selected Voice**: **`Trúc Ly`** (`featured: 2`, `Nữ · Bắc · Phong cách tự nhiên`)

---

## Executive Summary

1. **Torch-Free `vieneu==3.8.5` ONNX `fp32` Installed Cleanly**: `vieneu==3.8.5` was installed into Windows Python `3.13.14` (`python -m pip check` exits `0` with `No broken requirements found.`, `importlib.util.find_spec("torch") is None`). Because the host `Intel Core i3-6100` supports `AVX2` (`PF_AVX2=True`) but lacks `AVX-512` / VNNI (`PF_AVX512F=False`), `precision="int8"` is strictly prohibited and `Vieneu(mode="v3turbo", backend="onnx", precision="fp32", threads=2)` is mandatory.
2. **Authoritative Female Voice Selection — `Trúc Ly` (`featured: 2`)**: Cross-referencing `pnnbao97/VieNeu-TTS` `src/vieneu/assets/voices_v3_turbo.json` (`25` presets), `README.md:246` (*"⭐ Editors' picks"*), HuggingFace repository download metrics (`pnnbao-ump/VieNeu-TTS-v3-Turbo`: `2,385,679` downloads), and `voices_v3_nano.json` (`11` fallback presets) establishes **`Trúc Ly`** as the #1-ranked featured female preset across all Vietnamese regions (`featured: 2`, `Nữ · Bắc · Phong cách tự nhiên`) and the sole featured female voice available consistently across both `v3turbo` and `v3nano`.
3. **Live `Trúc Ly` Smoke Test Passed Within Memory & Latency Budget**: On warm-cache `i3-6100`, `Vieneu(mode="v3turbo", backend="onnx", precision="fp32", threads=2)` loaded in `20.491 s` (`1,109.0 MB` RSS), synthesized a `3.120 s` Vietnamese test clip in `5.037 s` (`RTF = 1.614`, peak RSS `1,225.7 MB`, post-infer virtual headroom `489.0 MB` physical + `2,158.1 MB` swap = `2,647.1 MB`), and transcoded cleanly via `imageio_ffmpeg` (`libvorbis`, `44,100 Hz`, mono, `96 kbps`) to `kids_games_vi\tux_paint\build\smoke_test\truc_ly_smoke.ogg` (`32,985` bytes, `peak = 23,362`, `RMS = 3,358.57`).

---

## 1. Host Hardware, ISA Safety & Torch-Free Installation

### 1.1 Host Capability Inspection

Measured directly on the Windows build host via `ctypes.windll.kernel32.IsProcessorFeaturePresent`, `psutil`, `shutil.disk_usage`, and `Win32_Processor` / `Win32_VideoController`:

| Hardware / Runtime Dimension | Exact Observed Value | Impact on `vieneu-tts` Configuration |
|---|---|---|
| **CPU Model** | `Intel(R) Core(TM) i3-6100 CPU @ 3.70GHz` (`Intel64 Family 6 Model 94 Stepping 3`) | Skylake dual-core desktop CPU |
| **Core Topology** | `2` physical cores / `4` logical processors (Hyper-Threading) | Cap ONNX intra-op threads to `threads=2` (`inter_op_num_threads=1`) to match physical cores and avoid contention |
| **CPU ISA Flags** | `PF_AVX2 (40) = True`, `PF_AVX512F (41) = False` (**NO AVX-512 VNNI**) | **Must use `precision="fp32"`** (`onnx_update`); **`precision="int8"` strictly forbidden** |
| **GPU** | `Intel(R) HD Graphics 530` (no discrete CUDA GPU) | CPU ONNX Runtime execution only (`backend="onnx"`) |
| **Host Physical RAM** | `7.699 GB` total (`~0.90–1.53 GB` available prior to TTS load) | Strictly sequential jobs (`CONCURRENCY_LIMIT = 1`); never overlap TTS with NDK/Gradle |
| **Host Pagefile / Swap** | `3.297 GB` total (`~2.16–2.26 GB` free) | Sufficient headroom for `~1.23 GB` `v3turbo` peak RSS when run solo |
| **Disk Free (`C:`)** | `98.73 GB` free | Ample space for `~580.45 MB` HF ONNX cache (`%USERPROFILE%\.cache\huggingface\hub`) |
| **Python Runtime** | `Python 3.13.14` (64-bit `win_amd64`) | Native `cp313` / `abi3` wheels available for all dependencies |

### 1.2 Why `precision="int8"` Is Forbidden (`pnnbao97/VieNeu-TTS` `README.md` Citations)

Upstream `pnnbao97/VieNeu-TTS` explicitly warns across `README.md:141`, `README.md:330-331`, and `README.md:508` that `precision="int8"` (`onnx_int8`) relies on AVX-512 VNNI / AVX-VNNI instructions and produces **garbled / distorted audio** on older CPUs lacking VNNI (including Intel Skylake `i3-6100` where `PF_AVX512F = False`). Therefore, all TTS instantiation across M1–M6 MUST specify:

```python
tts = Vieneu(mode="v3turbo", backend="onnx", precision="fp32", threads=2)
```

In `src/vieneu/v3turbo.py:162` and `src/vieneu/_v3_turbo_engine/onnx_runtime_lite.py:142-158`, `precision="fp32"` resolves to `onnx_subfolder="onnx_update"`, sets `ORT_ENABLE_ALL`, pins `inter_op_num_threads = 1`, disables intra-op spinning (`session.intra_op.allow_spinning = "0"`), and passes `intra_op_num_threads = 2`.

### 1.3 Torch-Free Installation & Verified Package Versions

Executed `python -m pip install "vieneu==3.8.5"` followed by `python -m pip check` (exit code `0`: `No broken requirements found.`) and `importlib.util.find_spec("torch") is None` (verified `torch` absent):

| Package | Installed Version | Role |
|---|---|---|
| `vieneu` | `3.8.5` | Core TTS factory (`V3TurboVieNeuTTS` / `V3NanoVieNeuTTS`) |
| `onnxruntime` | `1.27.0` | CPU ONNX inference engine (pre-installed, no conflict) |
| `numpy` | `2.5.1` | Waveform array processing |
| `scipy` | `1.18.0` | Signal processing dependency (`librosa`) |
| `librosa` | `1.0.1` | Audio feature dependency |
| `soundfile` | `0.14.0` | WAV output (`tts.save()`) |
| `soxr` | `1.1.0` | High-quality resampling |
| `kaldi-native-fbank` | `1.23.3` | Acoustic feature extraction |
| `sea-g2p` | `0.11.0` | Vietnamese grapheme-to-phoneme frontend |
| `tokenizers` | `0.23.3` | Backbone tokenizer |
| `huggingface-hub` | `2.5.0` | ONNX model download/cache |
| `gradio` | `6.32.0` | Required dependency of `vieneu==3.8.5` |
| `imageio-ffmpeg` | `0.8.1` | Bundled `ffmpeg-win-x86_64-v9.0.2.exe` for Ogg Vorbis transcoding |
| `mutagen` | `1.48.1` | Ogg Vorbis container & duration verification |
| `torch` | **Not installed** (`None`) | Confirmed torch-free install |

---

## 2. Authoritative Female Voice Selection (`Trúc Ly`)

### 2.1 Upstream `pnnbao97/VieNeu-TTS` Metadata & Repository Popularity

1. **`src/vieneu/assets/voices_v3_turbo.json` (`25` Presets, `default_voice: "Hải Đăng"`)**:
   Assigns explicit editorial `featured` ranks `1` through `10` to the top 10 recommended voices across male and female speakers. Among all `11` female voices in `v3turbo` (`Trúc Ly`, `Mai Anh`, `Thùy Dung`, `Ngọc Huyền`, `Ngọc Trân`, `Ngọc Linh`, `Đoan Trang`, `Thục Đoan`, `Mỹ Duyên`, `Quỳnh Anh`, `Kim Thanh`), **`Trúc Ly` holds the highest rank overall among female voices (`featured: 2`)**.
2. **`README.md:246` (*"⭐ Editors' picks"*)**:
   *"⭐ Editors' picks — the 10 we recommend starting with, hand-selected for naturalness and stability: Adam bựa, **Trúc Ly**, Thiện Minh, **Mai Anh**, Hải Đăng (default), **Thùy Dung**, Thiền Tâm Đức, **Ngọc Huyền**, Quang Sơn, **Ngọc Trân**"* — placing **`Trúc Ly`** as the very first female voice recommended by the authors.
3. **HuggingFace Repository Adoption Stats** (`huggingface.co/api/models`):
   - `pnnbao-ump/VieNeu-TTS-v3-Turbo` (primary `v3turbo` engine containing `Trúc Ly`): **`2,385,679` downloads**, `118` likes.
   - `pnnbao-ump/VieNeu-TTS-v3-Nano` (lightweight fallback engine): **`41,331` downloads**, `4` likes.
   - `pnnbao-ump/VieNeu-TTS-0.3B-lora-ngoc-huyen` (community LoRA referenced at `README.md:461`): `339` downloads, `6` likes.
4. **Cross-Engine Availability (`src/vieneu/assets/voices_v3_nano.json`, `11` Presets)**:
   Inspecting `voices_v3_nano.json` confirms only two featured `v3turbo` female voices exist in `v3nano`: `Trúc Ly` (`Nữ · Bắc · Phong cách tự nhiên`) and `Mai Anh` (`Nữ · Bắc · Phong cách tin tức`). `Thùy Dung`, `Ngọc Huyền`, and `Ngọc Trân` are absent from `v3nano`. Thus, selecting `Trúc Ly` preserves identical voice identity even if `v3nano` fallback is ever needed.

### 2.2 Comparison of Featured Female Picks (`voices_v3_turbo.json`)

| `featured` Rank | Voice ID | Region | Style (`style` key) | Description (`voices_v3_turbo.json`) | In `v3nano`? | Selection Decision |
|---:|---|---|---|---|---|---|
| **`#2`** | **`Trúc Ly`** | Bắc | `tu_nhien` (natural) | `Nữ · Bắc · Phong cách tự nhiên` | **Yes** | **SELECTED** — #1-ranked female Editors' Pick (`README.md:246`), natural conversational prosody ideal for 4-year-old games, cross-engine compatible |
| `#4` | `Mai Anh` | Bắc | `tin_tuc` (newsreader) | `Nữ · Bắc · Phong cách tin tức` | Yes | Rejected — formal newsreader cadence less warm for preschool play |
| `#6` | `Thùy Dung` | Nam | `tin_tuc` (newsreader) | `Nữ · Nam · Phong cách tin tức` | No | Rejected — lower featured rank (`#6`), news style, absent from `v3nano` |
| `#8` | `Ngọc Huyền` | Bắc | `tu_nhien` (natural) | `Nữ · Bắc · Giọng đọc tự nhiên` | No | Rejected — lower featured rank (`#8`), absent from `v3nano` |
| `#10` | `Ngọc Trân` | Trung | `tu_nhien` (natural) | `Nữ · Trung · Phong cách tự nhiên` | No | Rejected — lowest featured rank (`#10`), absent from `v3nano` |

*Note on API ID Usage*: `tts.list_preset_voices()` prepends `"⭐ "` only to the display label (`tuple[0]`), whereas `tuple[1]` is the exact key `"Trúc Ly"`. Both `tts.get_preset_voice("Trúc Ly")` and `tts.infer(text=..., voice="Trúc Ly", apply_watermark=False)` MUST pass `"Trúc Ly"` without the `"⭐ "` prefix.

### 2.3 Verbatim Local `tts.list_preset_voices()` Output (`vieneu==3.8.5`, `v3turbo`)

Captured directly from `Vieneu(mode="v3turbo", backend="onnx", precision="fp32", threads=2).list_preset_voices()` (`25` total entries):

```python
[
  ("⭐ Adam bựa — Nam · Bắc · Phong cách tự nhiên", "Adam bựa"),
  ("⭐ Trúc Ly — Nữ · Bắc · Phong cách tự nhiên", "Trúc Ly"),
  ("⭐ Thiện Minh — Nam · Bắc · Phong cách kể chuyện", "Thiện Minh"),
  ("⭐ Mai Anh — Nữ · Bắc · Phong cách tin tức", "Mai Anh"),
  ("⭐ Hải Đăng — Nam · Bắc · Phong cách tự nhiên", "Hải Đăng"),
  ("⭐ Thùy Dung — Nữ · Nam · Phong cách tin tức", "Thùy Dung"),
  ("⭐ Thiền Tâm Đức — Nam · Bắc · Phong cách kể chuyện", "Thiền Tâm Đức"),
  ("⭐ Ngọc Huyền — Nữ · Bắc · Giọng đọc tự nhiên", "Ngọc Huyền"),
  ("⭐ Quang Sơn — Nam · Trung · Phong cách tự nhiên", "Quang Sơn"),
  ("⭐ Ngọc Trân — Nữ · Trung · Phong cách tự nhiên", "Ngọc Trân"),
  ("Minh Đức — Nam · Bắc · Phong cách tin tức", "Minh Đức"),
  ("Phạm Tuyên — Nam · Bắc · Phong cách tự nhiên", "Phạm Tuyên"),
  ("Thái Sơn — Nam · Nam · Phong cách kể chuyện", "Thái Sơn"),
  ("Xuân Vĩnh — Nam · Bắc · Phong cách tự nhiên", "Xuân Vĩnh"),
  ("Thanh Bình — Nam · Bắc · Phong cách kể chuyện", "Thanh Bình"),
  ("Ngọc Linh — Nữ · Bắc · Phong cách kể chuyện", "Ngọc Linh"),
  ("Đoan Trang — Nữ · Bắc · Phong cách tự nhiên", "Đoan Trang"),
  ("Thục Đoan — Nữ · Nam · Phong cách kể chuyện", "Thục Đoan"),
  ("Minh Triết — Nam · Nam · Phong cách tin tức", "Minh Triết"),
  ("Mỹ Duyên — Nữ · Nam · Phong cách đọc truyện", "Mỹ Duyên"),
  ("Quỳnh Anh — Nữ · Bắc · Phong cách đọc truyện", "Quỳnh Anh"),
  ("Đức Trí — Nam · Nam · Phong cách đọc truyện", "Đức Trí"),
  ("Kim Thanh — Nữ · Nam · Phong cách đọc truyện", "Kim Thanh"),
  ("Adam — Nam · Nam · Giọng đọc tự nhiên", "Adam"),
  ("Quốc Tuấn — Nam · Bắc · Phong cách tự nhiên", "Quốc Tuấn"),
]
```

And `tts.get_preset_voice("Trúc Ly")` returned:
- `description`: `"Nữ · Bắc · Phong cách tự nhiên"`
- `gender`: `"female"`
- `style`: `"tu_nhien"`
- `featured`: `2`
- `aliases`: `[]`
- `speaker_emb`: `<ndarray shape=(192,) dtype=float32>`

---

## 3. Smoke Test Benchmark, Audio Spec & Fallback Policy

### 3.1 Live `Trúc Ly` Smoke Test Measurements (`i3-6100`, Warm Cache)

Synthesized `"Xin chào bé, đây là giọng đọc Trúc Ly dùng cho trò chơi học tập."` with `Vieneu(mode="v3turbo", backend="onnx", precision="fp32", threads=2)` and `voice="Trúc Ly"`, `apply_watermark=False`:

| Metric | Measured Value | Threshold / Target |
|---|---|---|
| **Engine / Sample Rate** | `v3turbo` (`onnx`, `fp32`, `threads=2`), `48,000 Hz` | `fp32` mandatory (`no int8`) |
| **Model Load Wall Time (`load_time_s`)** | `20.491 s` | Warm HF cache (`~580.45 MB` on disk) |
| **Inference Wall Time (`infer_time_s`)** | `5.037 s` | Single clip |
| **Generated Audio Duration (`audio_duration_s`)** | `3.120 s` | `0.2 s <= dur <= 20.0 s` |
| **Real-Time Factor (`rtf = infer / dur`)** | **`1.614`** | Pass (`<= 4.0` threshold) |
| **Process RSS Pre-Load (`rss_pre_mb`)** | `32.9 MB` | — |
| **Process RSS Post-Load (`rss_post_load_mb`)** | `1,109.0 MB` | — |
| **Process RSS Post-Infer (`rss_post_infer_mb`)** | `1,225.7 MB` | Peak single-process footprint |
| **Host Available Physical RAM (Pre -> Post)** | `1,529.7 MB -> 489.0 MB` | Clean exit frees all `1.23 GB` RSS |
| **Host Free Swap / Virtual Post-Infer** | `2,158.1 MB` swap (`2,647.1 MB` virtual free) | Pass (`>= 500 MB` free virtual threshold) |
| **Output Artifact (`truc_ly_smoke.ogg`)** | `32,985` bytes (`OggS` magic, `SHA-256: 0d9917ca48fcd1b024c5da5fcb98e87ceb9078cd1267bfe88f0df1050a6277c2`) | `>= 1,024` bytes |
| **Ogg Vorbis Format (`mutagen.oggvorbis`)** | `44,100 Hz`, `1` channel (mono), `96,000 bps`, `3.120 s` | Matches `GCompris-qt-vi` / `Tux Paint` / `Candy Memory` spec |
| **PCM Decode Amplitude (`8 kHz s16le`)** | `peak = 23,362` (int16), `RMS = 3,358.57` | Pass (`peak >= 32`, `RMS >= 10.0`) |

Saved smoke-test output (outside APK assets and outside `.agents/teamwork/`):
`<local-workspace>\scratch\kids_games_vi\tux_paint\build\smoke_test\truc_ly_smoke.ogg`

### 3.2 `imageio_ffmpeg` Ogg Vorbis Transcode Contract

Matches `GCompris-qt-vi/tools/tts_generator.py:311-330` and `kids_games_vi/tux_paint/synthesize_stamps.py:36-114`:

```text
<ffmpeg-win-x86_64-v9.0.2.exe> -v error -y -threads 1 -i <in.wav> ^
  -vn -acodec libvorbis -ar 44100 -ac 1 -b:a 96k -map_metadata -1 <out.ogg>
```

### 3.3 `v3nano` Fallback Policy

`v3turbo` (`fp32`) passed all M1 memory and RTF gates (`rtf = 1.614`, `2,647.1 MB` free virtual memory post-infer), so **`v3turbo` (`fp32`, `threads=2`) is the primary synthesis engine for M3**. If a long M3 batch ever encounters an OOM, leaves `< 500 MB` free virtual RAM, or degrades to `rtf > 4.0`, fall back cleanly using:

```python
tts = Vieneu(mode="v3nano", threads=2)  # 24,000 Hz output -> ffmpeg -ar 44100 resamples to 44.1 kHz
```

`"Trúc Ly"` is natively present in `voices_v3_nano.json` (`get_preset_voice("Trúc Ly")` and `infer(..., voice="Trúc Ly")` require no voice ID change).

---

## 4. Hardware Safety Rules for Downstream Milestones (M2–M6)

All downstream agents operating on this `Intel Core i3-6100` (`7.699 GB` RAM) Windows host MUST enforce:

1. **TTS Synthesis (`M3`)**:
   - Strictly sequential (`CONCURRENCY_LIMIT = 1`), single-clip `tts.infer(text=..., voice="Trúc Ly", apply_watermark=False)`.
   - Instantiate **one** `Vieneu(mode="v3turbo", backend="onnx", precision="fp32", threads=2)` per batch; call `gc.collect()` every `25` clips; call `tts.close(); del tts; gc.collect()` before invoking any APK build tool.
   - **Never** use `precision="int8"`.
2. **Android NDK / Gradle Builds (`M2`, `M3`)**:
   - **Never** run `vieneu`, `ndk-build`, and `gradlew.bat` concurrently.
   - Gradle flags: `--no-daemon --max-workers=1 -Dorg.gradle.jvmargs="-Xmx1536m -XX:+UseSerialGC"` with `org.gradle.parallel=false`, `org.gradle.caching=false`, `org.gradle.daemon=false`, `org.gradle.workers.max=1` in `gradle.properties`.
   - NDK flags: `"-j1"` in `app/build.gradle` `ndkBuild.arguments` (only `-j2` if free physical RAM > `2.5 GB` with zero other heavy workloads).
3. **APK Signing & Verification (`M3`, `M5`)**:
   - Invoke `java.exe -Xmx48m -XX:+UseSerialGC -jar apksigner.jar sign ...` and `java.exe -Xmx64m -XX:+UseSerialGC -jar apksigner.jar verify ...` directly rather than spawning extra Gradle daemons.

---

## 5. Verification & Reproducibility Summary

Run the following sequential checks to independently verify F1 deliverables:

```powershell
# 1. Verify torch-free vieneu==3.8.5 installation and clean dependencies
python -m pip show vieneu
python -m pip check
python -c "import importlib.util; assert importlib.util.find_spec('torch') is None, 'torch found'"

# 2. Verify CPU ISA flags (AVX2=True, AVX512F=False)
python -c "import ctypes; k=ctypes.windll.kernel32; print('AVX2:', bool(k.IsProcessorFeaturePresent(40)), 'AVX512F:', bool(k.IsProcessorFeaturePresent(41)))"

# 3. Verify preset voice listing & exact 'Trúc Ly' lookup
python -c "from vieneu import Vieneu; t=Vieneu(mode='v3turbo', backend='onnx', precision='fp32', threads=2); print(len(t.list_preset_voices())); v=t.get_preset_voice('Trúc Ly'); print(v['description'], v['featured']); t.close()"

# 4. Verify smoke-test Ogg Vorbis output
python -c "import mutagen.oggvorbis; m=mutagen.oggvorbis.OggVorbis(r'<local-workspace>\scratch\kids_games_vi\tux_paint\build\smoke_test\truc_ly_smoke.ogg'); print(m.info.sample_rate, m.info.channels, round(m.info.length,3), m.info.bitrate)"
```
