# Changelog

## 1.14.0

- Linux personal vocabulary now supports optional pronunciation readings (`Term | reading`) used locally for phonetic matching, while keeping only standard spellings in Volcengine ASR hotword requests.
- Unified weighted phonetic scoring matches marked names across English near-spellings, consonant abbreviations, mixed Chinese/English syllables, and full-Chinese transliterations without hardcoded domain keyword blacklists.
- Chinese vocabulary ranking now uses ICU `uconv` lexical tones and bounded, directional preferences learned only from explicitly confirmed corrections; forgetting a correction removes its effect immediately.
- Polishing receives aligned candidate pairs for per-clause disambiguation, guards against partial mixed-script replacements, uses `temperature=0` for consistent edits, and adds an opt-in 5-minute `polish-trace` metadata diagnostic marker that never logs transcripts or secrets.
- Added a 73-case synthetic offline/live pronunciation and disambiguation A/B evaluation suite under `tests/manual/pronunciation_eval.py`.
- Verify downloads against SHA256SUMS. Live microphone, physical-key, and account checks remain separate manual acceptance steps.

## 1.13.0

- Linux and macOS now suggest common product names such as GitHub, DeepSeek, Mac mini and ChatGPT. Personal vocabulary takes priority. Built-in names fill unused Volcengine hotword space.
- Linux microphone dictation now samples audio levels every 64 ms and captures 140–280 ms after release. Radio timing is unchanged.
- Linux polishing checks numbers, negations and technical text. It can suggest similar spellings from personal vocabulary alongside optional Fcitx5 hints.
- On Linux, save corrected phrases in Recent text and compare recognition with delivered text. With history enabled, exact matches can be sent to your polishing provider in corrected form. Clear history to forget saved phrases.
- Verify downloads against SHA256SUMS. The macOS installer requires Apple Silicon.

## 1.12.0

- Linux ranks saved hotwords using recent dictations and corrections. Optional Fcitx5 suggestions remain available.
- Linux microphone dictation captures 200 ms after release. Standby mode buffers up to 300 ms before activation.
- In Recent text on Linux, compare corrected text with recognition and output. Optional learning remembers single-word edits on copy or retry. Optional review keeps the latest short recording in memory and resends it to Volcengine on request, which may incur charges.
- DeepSeek Flash is the default polishing model for new configurations. Reasoning is off by default. Window spelling hints explain which excerpts are sent and to whom.
- Marketplace installations use Omarchy for updates. New Mac installers support Apple Silicon only. Intel users can download older releases.
- Verify downloads against SHA256SUMS.

## 1.11.0

- Custom polishing services now require HTTPS except on loopback. Saved API keys are scoped to the service origin. After upgrading, re-enter your polishing key once for the intended service.
- On Linux, Automatic input delivers text to the focused input field and keeps it on the clipboard if focus changes. You can also keep a clipboard copy after dictation or keep the microphone ready between recordings.
- Linux and macOS have a four-step setup flow, reorganized preferences and clearer feedback during dictation and delivery.
- Optional window context helps polishing preserve names and technical terms, including Mandarin words with similar pronunciations. Speech evaluation has been removed.
- On Linux, Fcitx5 hotwords can help recognition and spelling when enabled. Polishing preserves the original dictation when an edit appears to answer a question instead of transcribing it.

## 1.10.0

- On Linux with the evdev keyboard backend, press any keyboard key during dictation to finish recording and insert the transcript. Esc cancels. The finishing key also reaches the focused application, so Enter can submit a form.
- Add soft scroll edges to input history and a setup guide link in Settings.

## 1.9.0

- Add opt-in AIOC walkie-talkie input on macOS and Linux with automatic standby, reconnection and live transcription.
- Keep AIOC capture bound to the selected radio, respect exclusive device ownership, and preserve ordinary dictation input preferences.
- Linux: buffer one consecutive radio call while the previous call finishes, with bounded memory and cancellation cleanup.
- Linux: wait for the official ASR terminal response, preserve quieter syllables, and allow more time for final results.
- Linux: make the recognition overlay dismissible while Settings is open and remove the duplicate transcript tooltip.

## 1.8.3

- macOS: start Doubao audio streaming when the WebSocket opens instead of waiting for a heartbeat reply.
- macOS: require and request both Accessibility and Input Monitoring before reporting global shortcuts ready.
- macOS: receive remapped Fn at the HID event layer and accept standalone Fn while a remapper’s trigger modifier is held.

## 1.8.2

- Follow the system language by default on macOS while preserving explicit choices.
- Use clipboard paste for web editors in automatic mode, avoiding successful accessibility calls that do not insert text.
- Cancel recording, transcription, polishing and pending input with Escape; allow immediate restart and ignore stale callbacks.
- Deliver at the current cursor after shortcut release and retain actionable recognition-service errors in the overlay.
- Improve contextual polishing corrections and Qwen response latency.

- macOS: turn Setup into a four-step guided flow with completion gates, Back navigation and automatic saving.

- macOS: place recognition at the bottom of the active screen, recover one startup audio reconfiguration, and keep microphone/recognition failure messages visible.

- macOS: save settings automatically, flush edits before tests and on close, defer changes during dictation, and remove the Save settings button.

- macOS: expose English, Simplified Chinese and system language selection in General settings with immediate switching and persistent preferences.

## 1.7.0

- Add native Mac/Linux personal speech evaluation with local recordings, reviewed references, same-audio ASR/hotword/polishing comparisons and protected-term scoring.
- Carry selected words and exact occurrence positions into explicitly confirmed corrections.
- Record stop-to-recognition, polishing and delivery timings; compute Mac evaluation statistics in the background.
- Persist API-key drafts across onboarding/settings provider changes and verify credential ownership.
- Cancel interrupted polishing HTTP/TLS requests, reject redirects and incomplete results, and recover the final request worker.
- Keep recording, retry delivery, microphone checks, evaluations and updates mutually exclusive; mark synthetic Mac paste events.

## 1.6.0

- Send a conservatively bounded personal hotword subset to official Volcengine streaming ASR on Mac and Linux, prioritize confirmed spellings, and show the exact preview.
- Add explicit history correction preview/confirmation, immutable originals, contextual polishing references, persistent memory and per-entry forgetting.
- Count confirmed corrections in local frequencies while keeping AI frequency organization limited to candidate terms and counts.
- Add opt-in same-audio ASR/hotwords/polishing replay and offline scoring with failures, negative cases, latency and private reports.

## 1.5.3

- Clear stale Mac settings sidebar focus when opening or navigating with the mouse, preserve Tab/Space navigation, and keep keyboard focus outlines aligned to the full rounded row.

## 1.5.2

- Check a public update manifest first, fall back to the GitHub API, allow longer requests, reject invalid caches and show specific Mac connection, HTTP, timeout and rate-limit errors. Ignore stale responses after cancellation.

## 1.5.1

- Simplify the Mac update page to one state-dependent action, show release notes as a text link, and prevent repeated checks while a request is active.

## 1.5.0

- Add personal vocabulary for contextual polishing, a local rolling 30-day input ledger, reviewed AI frequency suggestions, and padded recent-text editors on macOS and Linux.

- Match the macOS dictation overlay to the compact Linux layout, colors and state borders; center transcript and polishing activity on both platforms.

- Add in-app update notifications, manual checks, verified downloads and restart installation on macOS and Linux, with retained settings and rollback on failed installation checks.

- Hide receiver mappings while AU05 support is disabled and clarify when settings take effect.

- Rework macOS settings with sidebar navigation, grouped forms, labeled polishing fields and a pinned save area, following the studio application settings structure.

- Add a distinct macOS basketball shoulder drive with backward loading, forward torso travel, leading shoulder, delayed head follow-through and planted feet.

- Refine the macOS basketball waveform with stronger shoulder and crouch poses, palm contact, grounded ball flight and clearer hair/vest detail.

- Align macOS waveform motion and basketball speech cadence with Linux, add a synthetic appearance preview, delay the polishing shortcut hint, and migrate legacy built-in prompts while preserving custom text.

- Add a native macOS development preview with Doubao web sign-in, Keychain credentials, tap/hold dictation, a nonactivating overlay, guarded paste and last-result recovery.
- Align the Mac client with Linux recognition providers, bilingual polishing prompts, speculative previews, five-second fallback, configurable tap/hold/double-tap shortcuts, microphones, receiver mappings, settings and recent-text recovery.
- Add loopback polishing and official-provider protocol acceptance, and isolated native settings screenshots.
- Add local Swift/loopback transport checks and a separate Mac build workflow. Release Mac packages use Developer ID signing and Apple notarization; live microphone/paste acceptance remains separate.

## 1.4.0

- Automatically use permission-scoped GlobalShortcuts on GNOME without a special launch command or raw keyboard read permission for the dictation trigger.
- Default new installations on every desktop to Ctrl+semicolon. Preserve saved shortcuts on other desktops and adapt unsupported saved evdev shortcuts on GNOME.
- Register a valid GTK application identity before binding, retry rejected authorization, consume held shortcuts, and release sessions cleanly without an evdev fallback.
- Add real GNOME 49 Wayland CI for authorization, normal launch, hold/release and cleanup, with regression tests for backend selection and settings migration.

## 1.3.1

- Fixed clipboard restoration after dictation: prefer plain text when the original clipboard offers both plain text and HTML, preventing HTML markup from appearing in later text pastes. Image and file payloads retain priority; HTML-only clipboards still use HTML. Added Wayland and X11 regression coverage.
- Upgraded Midscene desktop acceptance to 1.13.3 and stabilized onboarding, microphone, polishing, and cancellation flows.
- Preserved historical CI screenshots and reports, including custom steps without linked screenshots, and retried transient report-history download failures.

## 1.3.0

- Added Deepgram Nova-3 as an optional recognition provider for US English dictation. Users supply their own API key; interim and final transcripts appear in the existing voice-input flow. The key is stored separately with owner-only permissions.
- Kept Doubao web-account recognition and the official Volcengine Seed ASR 2.0 API available through the same recognition-service settings.
- Allowed another key to finish an Fn-triggered dictation session.
- Fixed the Debian offline runtime dependency installation path and refreshed the English and Chinese README screenshots and setup guidance.

## 1.2.0

- Added optional Vibekey receiver support with authenticated heartbeat and hot-plug
  recovery. Its three buttons, two dial directions, and dial press have useful
  defaults and can each send a custom recorded shortcut. Support remains off by
  default and uses a narrowly scoped udev rule without adding a software dependency.
- Recover cleanly when a microphone or keyboard device disconnects. Unexpected
  PipeWire termination stops the active session, stale callbacks cannot affect a
  newer recording, and one failed evdev device no longer drops every keyboard.
- Added live microphone refresh in Settings. Opening Settings or pressing Refresh
  devices rescans PipeWire inputs while preserving a saved device that is temporarily
  unavailable.
- Gave voice polishing its own status row, subtle sparkle animation, delayed
  original-text shortcut hint, and reduced-motion presentation. Streaming text no
  longer has to carry the polishing status prefix.
- Added provider-aware low-latency reasoning controls and clearer bilingual guidance.
  Official DeepSeek and compatible Gemini configurations request thinking off;
  Zhipu standard and Coding Plan endpoints request thinking off where supported,
  while GLM-5.3 variants use low reasoning effort because they reject that switch.
  The five-second deadline and original-text fallback remain unchanged.
- Simplified onboarding navigation with larger icon-only arrow controls and localized
  tooltips.
- Rebuilt desktop acceptance around Midscene Test on Ubuntu 22.04 and Omarchy 4.0.3.
  CI now publishes per-case Markdown evidence tables, node screenshots, AI text or
  errors, direct failed-node links, replayable HTML reports, and retained report
  history even when individual cases fail. Product cases run in parallel shards.
- Removed automatically loaded coding-agent instruction files from the distributed
  Marketplace checkout and added a publication guard to prevent them from returning.

## 1.1.0

- Added native X11/XFCE automatic input with target/focus guards, terminal-aware
  paste shortcuts and a non-activating overlay. `xdotool` and `xclip` remain
  optional runtime enhancements; recognition still works without either tool.
- Preserve the contributor history behind native X11 support. Thanks to
  [@laukkw](https://github.com/laukkw) for the original implementation and
  desktop acceptance coverage.
- Keep local microphone pre-roll out of the network stream until a recording
  gesture is confirmed, ignore the first startup RMS block, remove DC offset
  from level detection and finish recognition after a 500 ms quiet period.
- Preserve complete clipboard MIME payloads during paste and restore them only
  when the temporary text is still present, avoiding overwriting a clipboard
  change made while delivery is in progress. CopyQ is not required.
- Refresh onboarding readiness after microphone, voice and credential checks;
  retain recent recognition results for copy or guarded retry when delivery
  cannot be confirmed.
- Restrict diagnostics to allowlisted stages and timing data, without
  credentials, transcripts or device identifiers.
- Expanded regression, native-X11 and release documentation coverage.

## 1.0.0 — release candidate

- Add an optional direct typing mode using wtype without touching the clipboard; clipboard paste remains the default.
- Added one `install.sh` entry point for source checkouts and release archives, with explicit Arch/Omarchy dependency detection, confirmation and read-only checks.
- Replaced the recording overlay's large update arrow with a compact red status dot.
- Update caches are scoped to the installed application version, preventing stale development-version notifications after an upgrade, downgrade or version reset.
- Normal recording completion drains the final sample-aligned PipeWire audio block; cancellation discards it. Drain failures retain partial text instead of submitting it.
- Recognition safety timeouts retain partial text for review and never automatically paste or press Enter.
- Login completion is scoped to its originating attempt; closing/signing out invalidates stale callbacks. Credential deletion failures are reported instead of claiming success.
- App and plugin archives now build from the same Git-visible source snapshot as publication checks, excluding ignored local source files.
- Trigger-key capture now saves and activates a detected key immediately; timeout guidance offers the reliable list-based fallback.
- Settings now state explicitly that pressing the active trigger twice sends Enter without dictation, including the submit/command warning.
- Physical key capture now accepts and labels ordinary keyboard keys instead of silently discarding everything outside the preset list; Escape remains cancel.
- Trigger setup now uses one mutually exclusive dropdown: preset selections apply immediately, while its final Record a shortcut item captures a custom chord (for example Ctrl + Alt + Space) that completely replaces the preset. Removed the separate Record and Use buttons; existing single-key settings migrate unchanged.
- Shortcut summaries use familiar symbols (for example `⌃ + ⌥ + Space`) with visible separators, without brackets or Linux key-code numbers.
- Modifier keys are logical triggers in settings and recorded shortcuts: Ctrl, Shift, Alt and Meta never display a left/right qualifier, and either physical side works. Shortcut rows no longer carry a redundant Custom label.
- Shortcut recording now shows the accumulated keys live in a dedicated field as each key is pressed, before saving on release.
- Added optional OpenAI-compatible voice polishing on the Trigger page: private API-key storage, editable/restorable built-in prompt, endpoint test, cancellable original-text fallback, and a five-second best-effort deadline.
- Voice polishing is an explicit Experimental switch. Stable text after 1.2 seconds of silence starts a provisional whole-recording preview; resumed recognized speech invalidates stale work, while microphone noise does not. A preview never ends recording or pastes. Tap mode finishes only on another tap; hold mode finishes on release, and then the final text is pasted once.
- The settings recommend DeepSeek Flash and explain that deep thinking should be disabled for low latency. Official DeepSeek requests ask for non-thinking mode; verified provider/model pairs use their documented controls.
- Streaming polishing now rejects abrupt EOF and non-success finish reasons rather than accepting partial generated text; errors safely fall back to the original transcript.
- Added a rate-limited stable-release check shared by app and plugin installs. A newer semantic version shows a red control-center button with a version tooltip and opens an allowlisted GitHub Release page; it never downloads or installs automatically.
- Setup navigation wraps into rows in narrow/tiled windows; long action labels wrap instead of forcing horizontal clipping. Added real-GTK English/Chinese layout checks at 400, 609 and 680 px.
- Settings-window close now cancels the shared trigger picker, without removed legacy fields.
- TriggerController owns keyboard listeners, gesture state, capture timeouts and stale-event rejection.
- SetupSession owns microphone/voice rehearsals and appearance timers; old callbacks cannot hide a new session.
- Paste and Enter use a single background input worker with main-loop completions, cancellation checks and virtual-key cleanup.
- Settings application restores previous files/runtime on handled failures; rollback failures are surfaced explicitly.
- Added regression tests and isolated real-GTK wiring checks. Physical input acceptance is still required before deployment.

- Dedicated trigger-key setup step shared with Settings: one visible active
  shortcut, immediately applied presets, and an in-list custom recorder.
- Key selection handles Escape, unsupported keys and keyboard-access failures;
  leaving the guide step or closing preferences cancels pending capture.
- Chinese preferences show 豆包说设置 in both window and page headings.

- Independent Doubao Say identity, bun/waveform icon and Home control center.
- Single in-memory recent-result recovery: copy, clear and target-selected retry.
- Window identity checks before paste/Enter; cancelled timers cannot send input.
- Empty/failed recognition never schedules a pending Enter; partial text retained.
- Eight-second hardware key capture, cancellation, Escape and gesture safety guards.
- PipeWire microphone selection, appearance preview and reduced waveform updates.
- Grouped settings, immediate language-window rebuild and sign-out confirmation.
- Allowlisted diagnostic preview/copy without credentials or transcript contents.
- Guided setup completion requires successful microphone and voice checks.
- Product identifiers and installation paths are consistently named Doubao Say.

Clean-desktop acceptance and marketplace approval remain separate from automated
release checks. This is an unofficial client and does not imply endorsement by or
affiliation with Doubao or ByteDance.

### Features

- English-first four-step setup, Chinese and System language options.
- Configurable Fn/Alt/function-key tap, hold and double-tap gestures.
- Bottom live-transcript waveform and a single-process system tray entry.
- Independent app and Omarchy service bundles with offline dependency wheels.

### Engineering and security

- Atomic owner-only credential saves, validated reads and visible save failures.
- Removed transcript excerpts and account/device identifiers from normal logs.
- Explicit microphone RMS callbacks replace application method monkey patches.
- Bundle verification rejects unlisted files and symlinks at all depths.
- Preserve NOTICE in releases; contributor/security/architecture guides and
  regression tests added. See SECURITY.md for release limitations and NOTICE for
  source provenance and licensing.

This entry remains a release candidate until the `v1.0.0` tag workflow successfully
publishes its GitHub Release.
