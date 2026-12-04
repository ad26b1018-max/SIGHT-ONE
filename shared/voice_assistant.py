"""
Sight One "Hey Google" Style Always-Listening Voice Assistant.
Rendered via st.html(..., unsafe_allow_javascript=True) in the top-level DOM (NO IFRAME).
Features:
- True "Hey Google" always-on standby listening: auto-starts without clicking Listen every time.
- Persists smoothly across Streamlit reruns and Model 1 / Model 2 navigation.
- Acoustic wake-word variants for "Sight One" (supports natural accents/phonetics).
- Two-step ("Sight One" -> Ding -> "Start lecture") AND one-shot ("Sight One start lecture") commands.
- Self-speech echo guard (does not trigger on its own spoken confirmations).
- Recording safety guard (during active class recording, ignores classroom chatter except Stop).
- Exact DOM anchors for Play Tutor Audio, Play Summary Audio, Download PDF/MP3, Tabs, and Retry.
"""

def get_voice_assistant_html(current_model: str = "Model 1") -> str:
    """
    Return the top-level HTML + JS component for Sight One's Hey-Google style Voice Commander.
    """
    html_code = r"""
    <div id="sightOneVoiceCommander" role="region" aria-label="Sight One Hey Google Voice Commander" style="
        background-color: #050505;
        border: 3px solid #FFFF00;
        border-radius: 14px;
        padding: 16px 18px;
        margin: 8px 0 16px 0;
        box-shadow: 0 6px 22px rgba(255, 255, 0, 0.22);
        color: #FFFF00;
        font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
    ">
        <div style="display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 10px; margin-bottom: 10px;">
            <div style="font-size: 1.3rem; font-weight: 900; display: flex; align-items: center; gap: 8px; text-transform: uppercase;">
                <span>🎙️</span>
                <span>Sight One Voice Assistant ("Hey Google" Mode)</span>
            </div>
            <div id="soStatusBadge" style="
                display: inline-flex;
                align-items: center;
                gap: 6px;
                padding: 6px 14px;
                border-radius: 20px;
                font-weight: 800;
                font-size: 0.95rem;
                border: 2px solid #00FF66;
                background-color: #002800;
                color: #00FF66;
            ">
                ⏳ Initializing Always-On Listener...
            </div>
        </div>

        <div id="soTranscriptBox" aria-live="polite" style="
            background-color: #0d0d0d;
            border: 2px solid #00FFCC;
            border-radius: 8px;
            padding: 10px 14px;
            min-height: 42px;
            font-size: 1.08rem;
            font-family: monospace;
            color: #00FFCC;
            margin-bottom: 12px;
            display: flex;
            align-items: center;
        ">
            👂 Just say "Sight One" followed by your command (e.g. "Sight One start the lecture")...
        </div>

        <div style="display: flex; gap: 10px; flex-wrap: wrap; align-items: center; margin-bottom: 10px;">
            <button id="soToggleMicBtn" type="button" style="
                background-color: #FF3366;
                color: #FFFFFF;
                border: 2px solid #FFFFFF;
                padding: 8px 16px;
                font-size: 0.98rem;
                font-weight: 900;
                border-radius: 8px;
                cursor: pointer;
            ">
                🛑 Pause Voice Listener
            </button>
            <button id="soHelpBtn" type="button" style="
                background-color: #FFFF00;
                color: #000000;
                border: 2px solid #FFFFFF;
                padding: 8px 16px;
                font-size: 0.98rem;
                font-weight: 900;
                border-radius: 8px;
                cursor: pointer;
            ">
                🗣️ Read Voice Commands
            </button>
            <label style="display: inline-flex; align-items: center; gap: 6px; cursor: pointer; color: #FFFFFF; font-size: 0.95rem; font-weight: 700; margin-left: 6px;">
                <input id="soWakeWordCheckbox" type="checkbox" checked style="width: 18px; height: 18px; accent-color: #FFFF00;" />
                Require "Sight One" Wake Word (Hey Google Mode)
            </label>
        </div>

        <div style="font-size: 0.92rem; line-height: 1.5; color: #EAEAEA; background-color: #111111; padding: 10px 12px; border-radius: 6px; border: 1px solid #333333;">
            <strong style="color: #FFFF00;">Always-Listening Hands-Free Commands (No Button Click Needed):</strong><br/>
            • <strong>Wake + Start:</strong> Say <code style="color: #00FFCC;">"Sight One, start the lecture"</code> (stops via 1-click button OR <code style="color: #00FFCC;">"Sight One stop lecture"</code>)<br/>
            • <strong>Listen Audio:</strong> Say <code style="color: #00FFCC;">"Sight One, listen file"</code> | <code style="color: #00FFCC;">"Sight One, read summary"</code> | <code style="color: #00FFCC;">"Sight One, explain diagram"</code> | <code style="color: #00FFCC;">"Sight One, read formulas"</code><br/>
            • <strong>Download Files:</strong> Say <code style="color: #00FFCC;">"Sight One, download notes"</code> (PDF) | <code style="color: #00FFCC;">"Sight One, download audio"</code> (MP3) | <code style="color: #00FFCC;">"Sight One, download file"</code><br/>
            • <strong>Two-Step Works Too:</strong> Say <code style="color: #00FFCC;">"Sight One"</code> ➔ hear chime ➔ speak any command within 15 seconds! (Shortcut: <code>Alt+V</code>)
        </div>
    </div>

    <script>
    (function() {
        const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition;

        if (!window.SightOneVoice) {
            window.SightOneVoice = {
                recognition: null,
                isListening: false,
                userPaused: false,
                activeWindowUntil: 0,
                requireWakeWord: true,
                isSpeaking: false,
                waitingForGesture: false,
                lastTranscript: '👂 Listening... Say "Sight One" followed by your command.',
                lastBadgeMode: 'init',
                startedOnce: false,
                restartTimer: null,
                activeWindowTimer: null
            };
        }

        const state = window.SightOneVoice;

        function getUI() {
            return {
                badge: document.getElementById('soStatusBadge'),
                box: document.getElementById('soTranscriptBox'),
                toggleBtn: document.getElementById('soToggleMicBtn'),
                helpBtn: document.getElementById('soHelpBtn'),
                wakeCb: document.getElementById('soWakeWordCheckbox')
            };
        }

        function playChime(type) {
            try {
                const AudioCtx = window.AudioContext || window.webkitAudioContext;
                if (!AudioCtx) return;
                const ctx = new AudioCtx();
                const now = ctx.currentTime;
                const osc = ctx.createOscillator();
                const gain = ctx.createGain();
                osc.connect(gain);
                gain.connect(ctx.destination);

                if (type === 'wake') {
                    // Pleasant Google-Assistant-like rising two-note chime
                    osc.type = 'sine';
                    osc.frequency.setValueAtTime(587.33, now);       // D5
                    osc.frequency.setValueAtTime(880.00, now + 0.09); // A5
                    gain.gain.setValueAtTime(0.18, now);
                    gain.gain.exponentialRampToValueAtTime(0.001, now + 0.25);
                    osc.start(now);
                    osc.stop(now + 0.26);
                } else if (type === 'ack') {
                    osc.type = 'triangle';
                    osc.frequency.setValueAtTime(783.99, now);
                    gain.gain.setValueAtTime(0.15, now);
                    gain.gain.exponentialRampToValueAtTime(0.001, now + 0.16);
                    osc.start(now);
                    osc.stop(now + 0.17);
                } else if (type === 'err') {
                    osc.type = 'sawtooth';
                    osc.frequency.setValueAtTime(220, now);
                    gain.gain.setValueAtTime(0.12, now);
                    gain.gain.exponentialRampToValueAtTime(0.001, now + 0.22);
                    osc.start(now);
                    osc.stop(now + 0.23);
                }
            } catch (e) {}
        }

        function speakFeedback(text) {
            if (!('speechSynthesis' in window)) return;
            try {
                window.speechSynthesis.cancel();
                const utter = new SpeechSynthesisUtterance(text);
                utter.rate = 1.12;
                utter.pitch = 1.0;
                utter.lang = 'en-US';
                state.isSpeaking = true;
                utter.onend = function() {
                    setTimeout(function() { state.isSpeaking = false; }, 450);
                };
                utter.onerror = function() {
                    state.isSpeaking = false;
                };
                window.speechSynthesis.speak(utter);
            } catch (e) {
                state.isSpeaking = false;
            }
        }

        function syncUI() {
            const ui = getUI();
            if (ui.box && state.lastTranscript) {
                ui.box.textContent = state.lastTranscript;
            }
            if (ui.wakeCb) {
                ui.wakeCb.checked = state.requireWakeWord;
            }
            if (!ui.badge || !ui.toggleBtn) return;

            const inActiveWindow = Date.now() < state.activeWindowUntil;
            if (state.userPaused) {
                ui.badge.style.backgroundColor = '#221800';
                ui.badge.style.color = '#FFFF00';
                ui.badge.style.borderColor = '#FFFF00';
                ui.badge.textContent = '⚪ Listener Paused (Click to Resume)';
                ui.toggleBtn.style.backgroundColor = '#00FF66';
                ui.toggleBtn.style.color = '#000000';
                ui.toggleBtn.textContent = '🎤 Resume Always-On Listening';
            } else if (state.waitingForGesture) {
                ui.badge.style.backgroundColor = '#332200';
                ui.badge.style.color = '#FFD166';
                ui.badge.style.borderColor = '#FFD166';
                ui.badge.textContent = '👆 Tap Anywhere or Press Any Key Once to Start Mic';
                ui.toggleBtn.style.backgroundColor = '#00FF66';
                ui.toggleBtn.style.color = '#000000';
                ui.toggleBtn.textContent = '🎤 Allow & Activate Mic';
            } else if (inActiveWindow && state.isListening) {
                ui.badge.style.backgroundColor = '#3a2e00';
                ui.badge.style.color = '#FFD700';
                ui.badge.style.borderColor = '#FFD700';
                ui.badge.textContent = '🟡 SIGHT ONE AWAKE — Speak Command Now!';
                ui.toggleBtn.style.backgroundColor = '#FF3366';
                ui.toggleBtn.style.color = '#FFFFFF';
                ui.toggleBtn.textContent = '🛑 Pause Voice Listener';
            } else if (state.isListening) {
                ui.badge.style.backgroundColor = '#002e00';
                ui.badge.style.color = '#00FF66';
                ui.badge.style.borderColor = '#00FF66';
                ui.badge.textContent = state.requireWakeWord
                    ? '🟢 Always Listening (Say "Sight One...")'
                    : '🟢 Always Listening (Direct Command Mode)';
                ui.toggleBtn.style.backgroundColor = '#FF3366';
                ui.toggleBtn.style.color = '#FFFFFF';
                ui.toggleBtn.textContent = '🛑 Pause Voice Listener';
            } else {
                ui.badge.style.backgroundColor = '#221800';
                ui.badge.style.color = '#FFFF00';
                ui.badge.style.borderColor = '#FFFF00';
                ui.badge.textContent = '⏳ Starting Always-On Mic...';
            }
        }

        function setTranscript(msg) {
            state.lastTranscript = msg;
            const ui = getUI();
            if (ui.box) ui.box.textContent = msg;
        }

        function isLectureRecordingActive() {
            const txt = (document.body && document.body.innerText) || '';
            return txt.includes('RECORDING IN PROGRESS') || txt.includes('RECORDING ACTIVE (Model 2)');
        }

        function findAudioForAnchor(anchorId) {
            const anchor = document.getElementById(anchorId);
            if (!anchor) return null;
            // Walk up to Streamlit element container and scan following sibling containers
            let container = anchor.closest('[data-testid="stElementContainer"]') || anchor.parentElement;
            let cursor = container ? container.nextElementSibling : null;
            for (let i = 0; i < 4 && cursor; i++) {
                const audio = cursor.querySelector('audio');
                if (audio) return audio;
                cursor = cursor.nextElementSibling;
            }
            return null;
        }

        function clickButtonMatching(substrings, includeDisabled) {
            const els = Array.from(document.querySelectorAll('button, a, label'));
            for (const sub of substrings) {
                const match = els.find(el => {
                    const t = (el.innerText || el.textContent || '').trim();
                    if (!t.includes(sub)) return false;
                    if (!includeDisabled && el.disabled) return false;
                    return true;
                });
                if (match) {
                    match.click();
                    return true;
                }
            }
            return false;
        }

        function triggerAction(action) {
            if (action === 'START_LECTURE') {
                if (isLectureRecordingActive()) {
                    speakFeedback('Recording is already active.');
                    return true;
                }
                const ok = clickButtonMatching(['START CLASS RECORDING', 'START CLASS BOARD & AUDIO CAPTURE']);
                if (ok) {
                    speakFeedback('Starting classroom lecture recording now.');
                } else {
                    speakFeedback('Could not find Start Recording button on this screen.');
                }
                return ok;
            }

            if (action === 'STOP_LECTURE') {
                if (!isLectureRecordingActive()) {
                    speakFeedback('No recording is currently active.');
                    return false;
                }
                const ok = clickButtonMatching(['END CLASS & PROCESS LECTURE', 'END & PUBLISH TO PHONE LINE']);
                if (ok) {
                    speakFeedback('Stopping lecture recording and processing notes.');
                }
                return ok;
            }

            if (action === 'PLAY_AUDIO') {
                // Stop other audios first
                document.querySelectorAll('audio').forEach(a => { try { a.pause(); } catch (e) {} });
                let audio = findAudioForAnchor('so-tutor-audio-anchor') || findAudioForAnchor('so-summary-audio-anchor');
                if (!audio) {
                    const allAudios = Array.from(document.querySelectorAll('audio'));
                    if (allAudios.length > 0) audio = allAudios[allAudios.length - 1];
                }
                if (audio) {
                    audio.currentTime = 0;
                    audio.play().catch(err => {
                        speakFeedback('Tutor audio is ready on screen. Press space to play.');
                    });
                    speakFeedback('Playing accessible tutor lesson audio.');
                    return true;
                }
                speakFeedback('No lesson audio file is ready yet. Record or process a lecture first.');
                return false;
            }

            if (action === 'PAUSE_AUDIO') {
                let paused = false;
                document.querySelectorAll('audio').forEach(a => {
                    if (!a.paused) { a.pause(); paused = true; }
                });
                if ('speechSynthesis' in window) window.speechSynthesis.cancel();
                setTranscript('⏸️ Audio playback paused.');
                return paused;
            }

            if (action === 'READ_SUMMARY') {
                // Prefer Dialpad 3 audio in Model 2, or speak embedded summary text in Model 1
                const sumMarker = document.getElementById('so-summary-text-data');
                const sumText = sumMarker ? sumMarker.getAttribute('data-summary') : '';
                const d3Audio = findAudioForAnchor('so-summary-audio-anchor');
                if (sumText && sumText.trim().length > 5) {
                    speakFeedback('Today 3 to 5 minute lecture summary: ' + sumText);
                    return true;
                }
                if (d3Audio) {
                    document.querySelectorAll('audio').forEach(a => { try { a.pause(); } catch (e) {} });
                    d3Audio.currentTime = 0;
                    d3Audio.play().catch(() => {});
                    return true;
                }
                if (clickButtonMatching(['3-5m Summary', 'SUMMARY'])) return true;
                speakFeedback('No lecture summary has been generated yet.');
                return false;
            }

            if (action === 'DOWNLOAD_PDF') {
                const ok = clickButtonMatching(['Download Accessible PDF']);
                if (ok) {
                    speakFeedback('Downloading accessible PDF study notes.');
                } else {
                    speakFeedback('PDF study notes are not generated yet.');
                }
                return ok;
            }

            if (action === 'DOWNLOAD_AUDIO') {
                const ok = clickButtonMatching(['Download Tutor MP3']);
                if (ok) {
                    speakFeedback('Downloading tutor audio MP3 file.');
                } else {
                    speakFeedback('Tutor MP3 audio file is not generated yet.');
                }
                return ok;
            }

            if (action === 'DOWNLOAD_ALL') {
                const okPdf = clickButtonMatching(['Download Accessible PDF']);
                setTimeout(() => {
                    const okMp3 = clickButtonMatching(['Download Tutor MP3']);
                    if (okPdf && okMp3) {
                        speakFeedback('Downloading both study notes PDF and tutor MP3.');
                    } else if (okPdf) {
                        speakFeedback('Downloading accessible PDF study notes.');
                    } else if (okMp3) {
                        speakFeedback('Downloading tutor MP3 audio.');
                    } else {
                        speakFeedback('No generated files are available to download yet.');
                    }
                }, 450);
                return true;
            }

            if (action === 'EXPLAIN_DIAGRAM') {
                clickButtonMatching(['Spatial Diagrams (Mental Map)']);
                const marker = document.getElementById('so-diagram-text-data');
                const txt = marker ? marker.getAttribute('data-diagram') : '';
                if (txt && txt.trim()) {
                    speakFeedback(txt);
                    return true;
                }
                speakFeedback('Opened Spatial Diagrams tab.');
                return false;
            }

            if (action === 'READ_FORMULAS') {
                clickButtonMatching(['Spoken Formulas']);
                const marker = document.getElementById('so-formula-text-data');
                const txt = marker ? marker.getAttribute('data-formulas') : '';
                if (txt && txt.trim()) {
                    speakFeedback(txt);
                    return true;
                }
                speakFeedback('Opened Spoken Formulas tab.');
                return false;
            }

            if (action === 'OPEN_QUIZ') {
                clickButtonMatching(['Review Quiz']);
                speakFeedback('Opened Review Quiz tab.');
                return true;
            }

            if (action === 'SWITCH_MODEL_2') {
                const ok = clickButtonMatching(['Model 2: Keypad Phone Study Line']);
                if (ok) speakFeedback('Switching to Model 2 Keypad Phone Study Line.');
                return ok;
            }

            if (action === 'SWITCH_MODEL_1') {
                const ok = clickButtonMatching(['Model 1: Classroom Studio']);
                if (ok) speakFeedback('Switching to Model 1 Classroom Studio.');
                return ok;
            }

            if (action === 'RETRY') {
                const ok = clickButtonMatching(['Retry Synthesis Now', 'Retry with Gemini 2.5 Flash', 'Retry with Gemini 1.5 Flash']);
                if (ok) {
                    speakFeedback('Retrying lecture synthesis from safety buffer.');
                } else {
                    speakFeedback('No failed lecture is waiting in the safety buffer.');
                }
                return ok;
            }

            return false;
        }

        // Normalize common phonetic transcriptions of "Sight One" from speech recognition
        const WAKE_REGEX = /(?:^|\b)(?:hey\s+|ok\s+|okay\s+|hello\s+)?(?:sight\s*one|site\s*one|side\s*one|cite\s*one|sight\s*1|site\s*1|side\s*1|cite\s*1|sightone|siteone|sign\s*one|sight\s*on|site\s*on|sight\s*win|sight\s*when|hey\s*sight|hey\s*site)(?:\s+app)?(?:\s+start\s+listening)?\b/i;

        function classifyCommand(cmd) {
            if (!cmd) return null;
            if (cmd.includes('stop audio') || cmd.includes('pause audio') || cmd.includes('stop listening playback') || cmd.includes('quiet') || cmd.includes('silence')) return 'PAUSE_AUDIO';
            if (cmd.includes('start lecture') || cmd.includes('start the lecture') || cmd.includes('start the lec') || cmd.includes('start lec') || cmd.includes('start recording') || cmd.includes('begin lecture') || cmd.includes('begin class') || cmd.includes('start class')) return 'START_LECTURE';
            if (cmd.includes('stop lecture') || cmd.includes('stop the lecture') || cmd.includes('stop the lec') || cmd.includes('stop recording') || cmd.includes('end class') || cmd.includes('finish class') || cmd.includes('end lecture')) return 'STOP_LECTURE';
            if (cmd.includes('download both') || cmd.includes('download all') || cmd === 'download file' || cmd === 'download files' || cmd.includes('download the file')) return 'DOWNLOAD_ALL';
            if (cmd.includes('download pdf') || cmd.includes('download note') || cmd.includes('download study')) return 'DOWNLOAD_PDF';
            if (cmd.includes('download audio') || cmd.includes('download mp3') || cmd.includes('download tutor')) return 'DOWNLOAD_AUDIO';
            if (cmd.includes('listen file') || cmd.includes('listen the file') || cmd.includes('play file') || cmd.includes('play tutor') || cmd.includes('listen tutor') || cmd.includes('listen to lecture') || cmd.includes('play lesson') || cmd.includes('play audio') || cmd.includes('listen audio') || cmd.includes('full explanation')) return 'PLAY_AUDIO';
            if (cmd.includes('summary') || cmd.includes('summarize')) return 'READ_SUMMARY';
            if (cmd.includes('diagram') || cmd.includes('spatial') || cmd.includes('shape') || cmd.includes('graph') || cmd.includes('image')) return 'EXPLAIN_DIAGRAM';
            if (cmd.includes('formula') || cmd.includes('equation')) return 'READ_FORMULAS';
            if (cmd.includes('quiz') || cmd.includes('question')) return 'OPEN_QUIZ';
            if (cmd.includes('model 2') || cmd.includes('model two') || cmd.includes('phone line') || cmd.includes('keypad')) return 'SWITCH_MODEL_2';
            if (cmd.includes('model 1') || cmd.includes('model one') || cmd.includes('classroom studio')) return 'SWITCH_MODEL_1';
            if (cmd.includes('retry') || cmd.includes('try again')) return 'RETRY';
            return null;
        }

        function handleTranscript(rawText) {
            if (!rawText) return;
            const trimmed = rawText.trim();
            const lower = trimmed.toLowerCase();

            // Prevent self-triggering from Sight One's own TTS feedback
            if (state.isSpeaking && !lower.includes('stop')) {
                return;
            }

            const recordingNow = isLectureRecordingActive();
            const wakeMatch = lower.match(WAKE_REGEX);
            const hasWakeWord = Boolean(wakeMatch);
            const inActiveWindow = Date.now() < state.activeWindowUntil;

            // Mode switching by voice
            if (hasWakeWord && lower.includes('direct mode')) {
                state.requireWakeWord = false;
                playChime('ack');
                speakFeedback('Direct command mode enabled.');
                setTranscript('⚡ Mode: Direct Voice Commands Enabled');
                syncUI();
                return;
            }
            if (hasWakeWord && (lower.includes('hey google mode') || lower.includes('wake word mode'))) {
                state.requireWakeWord = true;
                playChime('ack');
                speakFeedback('Wake word mode enabled. Say Sight One before commands.');
                setTranscript('⚡ Mode: Hey Google Wake Word Enabled');
                syncUI();
                return;
            }

            // While actively recording a lecture, ALWAYS require wake word AND only allow STOP commands
            // so the teacher speaking in class never triggers downloads or navigation accidentally.
            if (recordingNow) {
                if (!hasWakeWord) return;
                const stripped = lower.replace(WAKE_REGEX, ' ').trim();
                if (classifyCommand(stripped) === 'STOP_LECTURE' || stripped.includes('stop')) {
                    state.activeWindowUntil = 0;
                    playChime('ack');
                    setTranscript('🗣️ Heard: "' + trimmed + '" ➔ Stopping Class...');
                    triggerAction('STOP_LECTURE');
                }
                return;
            }

            // Normal standby / post-class operation
            if (state.requireWakeWord && !hasWakeWord && !inActiveWindow) {
                // Silently ignore non-wake speech, just show subtle hint
                setTranscript('👂 Standby heard: "' + trimmed + '" (Say "Sight One..." to trigger)');
                return;
            }

            const remainder = hasWakeWord ? lower.replace(WAKE_REGEX, ' ').replace(/^[,\.\s]+/, '').trim() : lower;

            // Case 1: Only the wake word "Sight One" was spoken (like saying "Hey Google"!)
            if (hasWakeWord && (!remainder || remainder === 'listening' || remainder === 'listen')) {
                state.activeWindowUntil = Date.now() + 15000; // 15-second active window
                playChime('wake');
                speakFeedback('Yes, listening.');
                setTranscript('🟡 Sight One Awake! Speak your command (Start lecture, Listen file, Download notes)...');
                syncUI();
                if (state.activeWindowTimer) clearTimeout(state.activeWindowTimer);
                state.activeWindowTimer = setTimeout(function() {
                    if (Date.now() >= state.activeWindowUntil) syncUI();
                }, 15200);
                return;
            }

            // Case 2: Command spoken (either right after "Sight One ..." or within 15s active window)
            const action = classifyCommand(remainder);
            if (action) {
                state.activeWindowUntil = 0;
                playChime('ack');
                setTranscript('⚡ Executed [' + action + '] from: "' + trimmed + '"');
                syncUI();
                triggerAction(action);
            } else if (hasWakeWord || inActiveWindow) {
                playChime('err');
                setTranscript('❓ Heard: "' + trimmed + '" — Try: start lecture, listen file, read summary, download notes.');
                speakFeedback('Sorry, I heard ' + remainder + '. Please say start lecture, listen file, read summary, or download notes.');
            }
        }

        function startRecognition(silentIfBlocked) {
            if (!SpeechRecognition) {
                setTranscript('❌ Voice API unsupported in this browser. Please open in Chrome or Microsoft Edge.');
                return;
            }
            if (state.isListening) {
                syncUI();
                return;
            }

            state.userPaused = false;
            try {
                const rec = new SpeechRecognition();
                rec.continuous = true;
                rec.interimResults = false;
                rec.lang = 'en-US';
                rec.maxAlternatives = 3;

                rec.onstart = function() {
                    state.isListening = true;
                    state.waitingForGesture = false;
                    if (!state.startedOnce) {
                        state.startedOnce = true;
                        playChime('wake');
                    }
                    setTranscript('🟢 Always Listening — Just say "Sight One start the lecture" or "Sight One listen file"...');
                    syncUI();
                };

                rec.onresult = function(event) {
                    const lastIdx = event.results.length - 1;
                    const resObj = event.results[lastIdx];
                    if (!resObj || !resObj.isFinal) return;

                    // Inspect top alternatives to catch phonetic wake-word matches reliably
                    let chosenText = resObj[0].transcript;
                    for (let i = 0; i < resObj.length; i++) {
                        const alt = resObj[i].transcript;
                        if (WAKE_REGEX.test(alt.toLowerCase())) {
                            chosenText = alt;
                            break;
                        }
                    }
                    handleTranscript(chosenText);
                };

                rec.onerror = function(event) {
                    const err = event && event.error;
                    if (err === 'not-allowed' || err === 'service-not-allowed') {
                        state.isListening = false;
                        if (silentIfBlocked) {
                            state.waitingForGesture = true;
                            setTranscript('👆 Browser needs 1 tap or keypress to enable Always-On Mic (only needed once).');
                            armOneTimeGestureWakeup();
                        } else {
                            speakFeedback('Microphone access is blocked. Please click Allow microphone in the browser address bar.');
                            setTranscript('⚠️ Microphone blocked by browser. Please allow microphone in URL bar.');
                        }
                        syncUI();
                    }
                    // 'no-speech' and 'aborted' are normal; onend will auto-restart seamlessly
                };

                rec.onend = function() {
                    state.isListening = false;
                    if (!state.userPaused && !state.waitingForGesture) {
                        if (state.restartTimer) clearTimeout(state.restartTimer);
                        state.restartTimer = setTimeout(function() {
                            startRecognition(true);
                        }, 250);
                    } else {
                        syncUI();
                    }
                };

                state.recognition = rec;
                rec.start();
            } catch (err) {
                state.isListening = false;
                if (silentIfBlocked) {
                    state.waitingForGesture = true;
                    armOneTimeGestureWakeup();
                    syncUI();
                }
            }
        }

        function pauseRecognition() {
            state.userPaused = true;
            state.waitingForGesture = false;
            if (state.restartTimer) clearTimeout(state.restartTimer);
            if (state.recognition) {
                try { state.recognition.stop(); } catch (e) {}
            }
            state.isListening = false;
            setTranscript('⚪ Always-On Voice Listener paused.');
            speakFeedback('Voice listener paused.');
            syncUI();
        }

        function armOneTimeGestureWakeup() {
            if (window._sightOneGestureArmed) return;
            window._sightOneGestureArmed = true;
            const wakeOnGesture = function(ev) {
                // Ignore if user clicked the pause button explicitly
                if (ev.target && ev.target.id === 'soToggleMicBtn') return;
                if (!state.userPaused && !state.isListening) {
                    state.waitingForGesture = false;
                    startRecognition(false);
                }
            };
            document.addEventListener('pointerdown', wakeOnGesture, { once: true, capture: true });
            document.addEventListener('keydown', wakeOnGesture, { once: true, capture: true });
        }

        // Attach global document handlers ONCE
        if (!window._sightOneGlobalEventsAttached) {
            window._sightOneGlobalEventsAttached = true;

            document.addEventListener('click', function(e) {
                if (!e.target) return;
                if (e.target.id === 'soToggleMicBtn') {
                    if (state.isListening) {
                        pauseRecognition();
                    } else {
                        state.waitingForGesture = false;
                        startRecognition(false);
                    }
                } else if (e.target.id === 'soHelpBtn') {
                    speakFeedback(
                        'Sight One Hey Google mode is always listening. ' +
                        'Say Sight One start the lecture to begin recording. ' +
                        'Click the stop button or say Sight One stop lecture when finished. ' +
                        'Say Sight One listen file to play your tutor lesson, Sight One read summary for the summary, or Sight One download notes to save the PDF.'
                    );
                }
            });

            document.addEventListener('change', function(e) {
                if (e.target && e.target.id === 'soWakeWordCheckbox') {
                    state.requireWakeWord = Boolean(e.target.checked);
                    syncUI();
                }
            });

            document.addEventListener('keydown', function(e) {
                if (e.altKey && (e.key === 'v' || e.key === 'V')) {
                    e.preventDefault();
                    if (state.isListening) pauseRecognition();
                    else startRecognition(false);
                }
            });

            // Keep freshly-rendered Streamlit DOM elements synchronized across reruns
            setInterval(syncUI, 700);
        }

        // Immediately sync UI and auto-start listening on load ("Hey Google" behavior!)
        syncUI();
        if (!state.userPaused && !state.isListening && !state.waitingForGesture) {
            if (navigator.permissions && navigator.permissions.query) {
                navigator.permissions.query({ name: 'microphone' }).then(function(perm) {
                    if (perm.state === 'granted') {
                        startRecognition(true);
                    } else {
                        // Try starting directly; if browser requires 1 tap, arm automatic wakeup
                        startRecognition(true);
                    }
                }).catch(function() {
                    startRecognition(true);
                });
            } else {
                startRecognition(true);
            }
        }
    })();
    </script>
    """
    return html_code
