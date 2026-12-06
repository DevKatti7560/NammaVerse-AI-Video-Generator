import { useEffect, useState } from "react";

const DEFAULT_OPTIONS = {
  styles: ["Anime", "2D", "3D", "Cartoon", "Cinematic"],
  durations: [
    { label: "30 seconds", seconds: 30 },
    { label: "1 minute", seconds: 60 },
    { label: "3 minutes", seconds: 180 },
    { label: "5 minutes", seconds: 300 }
  ],
  languages: [
    "English",
    "Kannada",
    "Hindi",
    "Tamil",
    "Telugu",
    "Malayalam",
    "Marathi",
    "Bengali",
    "Spanish",
    "French",
    "Japanese"
  ],
  voices: ["Multiple Characters", "Narrator", "Male", "Female", "No Voice (Silent)"],
  aspect_ratios: ["16:9", "9:16"]
};

export default function App() {
  const [options, setOptions] = useState(DEFAULT_OPTIONS);
  const [health, setHealth] = useState(null);
  const [backendError, setBackendError] = useState("");

  const [prompt, setPrompt] = useState("");
  const [style, setStyle] = useState("Cinematic");
  const [durationSeconds, setDurationSeconds] = useState(30);
  const [language, setLanguage] = useState("English");
  const [voiceMode, setVoiceMode] = useState("Multiple Characters");
  const [aspectRatio, setAspectRatio] = useState("16:9");
  const [subtitles, setSubtitles] = useState(true);

  const [estimate, setEstimate] = useState(null);
  const [showConfirm, setShowConfirm] = useState(false);
  const [showGeminiConfirm, setShowGeminiConfirm] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [planningStory, setPlanningStory] = useState(false);
  const [generatingAudio, setGeneratingAudio] = useState(false);
  const [storyPlan, setStoryPlan] = useState(null);
  const [audioResult, setAudioResult] = useState(null);
  const [uploadedMusic, setUploadedMusic] = useState(null);
  const [uploadingMusic, setUploadingMusic] = useState(false);
  const [job, setJob] = useState(null);
  const [uiError, setUiError] = useState("");

  useEffect(() => {
    let active = true;
    async function loadInitial() {
      try {
        const [healthRes, optsRes] = await Promise.all([
          fetch("/api/health"),
          fetch("/api/options")
        ]);
        if (!healthRes.ok || !optsRes.ok) {
          throw new Error("Backend returned an unexpected status.");
        }
        const [healthData, optsData] = await Promise.all([
          healthRes.json(),
          optsRes.json()
        ]);
        if (active) {
          setHealth(healthData);
          setOptions(optsData);
          setBackendError("");
        }
      } catch {
        if (active) {
          setBackendError(
            "Cannot reach the FastAPI backend at http://127.0.0.1:8000. Start the backend server first."
          );
        }
      }
    }
    loadInitial();
    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    if (!job || !["queued", "running"].includes(job.status)) {
      return undefined;
    }
    const timer = setInterval(async () => {
      try {
        const res = await fetch(`/api/jobs/${job.id}`);
        if (res.ok) {
          const updated = await res.json();
          setJob(updated);
        }
      } catch {
        // Keep polling on transient network hiccup
      }
    }, 2000);
    return () => clearInterval(timer);
  }, [job]);

  async function handleRequestGenerate(e) {
    e.preventDefault();
    setUiError("");

    if (prompt.trim().length < 5) {
      setUiError("Please enter a story prompt (at least 5 characters).");
      return;
    }

    if (health?.readiness?.free_mode !== false) {
      await startGenerationJob(true);
      return;
    }

    try {
      setSubmitting(true);
      const res = await fetch("/api/jobs/estimate", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          duration_seconds: durationSeconds,
          voice_mode: voiceMode
        })
      });
      const data = await res.json();
      if (!res.ok) {
        throw new Error(data.detail || "Failed to estimate API cost.");
      }
      if (!data.requires_confirmation) {
        await startGenerationJob(true);
        return;
      }
      setEstimate(data);
      setShowConfirm(true);
    } catch (err) {
      setUiError(err.message || "Unable to calculate generation cost.");
    } finally {
      setSubmitting(false);
    }
  }

  async function startGenerationJob(confirmed = true) {
    setUiError("");
    setShowConfirm(false);
    try {
      setSubmitting(true);
      const res = await fetch("/api/jobs", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          prompt: prompt.trim(),
          style,
          duration_seconds: durationSeconds,
          language,
          voice_mode: voiceMode,
          aspect_ratio: aspectRatio,
          subtitles,
          music_id: uploadedMusic?.music_id || null,
          confirmed
        })
      });
      const data = await res.json();
      if (!res.ok) {
        if (typeof data.detail === "object" && data.detail?.setup_instructions) {
          throw new Error(
            `${data.detail.message} ${data.detail.setup_instructions.join(" ")}`
          );
        }
        throw new Error(data.detail || "Failed to start generation job.");
      }
      setJob(data);
    } catch (err) {
      setUiError(err.message || "Failed to start generation.");
    } finally {
      setSubmitting(false);
    }
  }

  async function handleConfirmGenerate() {
    await startGenerationJob(true);
  }

  async function handleMusicUpload(e) {
    const file = e.target.files?.[0];
    if (!file) return;
    setUiError("");
    try {
      setUploadingMusic(true);
      const formData = new FormData();
      formData.append("file", file);
      const res = await fetch("/api/audio/upload-music", {
        method: "POST",
        body: formData
      });
      const data = await res.json();
      if (!res.ok) {
        throw new Error(data.detail || "Failed to upload background music.");
      }
      setUploadedMusic(data);
    } catch (err) {
      setUiError(err.message || "Background music upload failed.");
    } finally {
      setUploadingMusic(false);
    }
  }

  async function handlePlanStory({ allowPaidApi = false, useMock = true } = {}) {
    setUiError("");
    setShowGeminiConfirm(false);

    if (prompt.trim().length < 5) {
      setUiError("Please enter a story prompt (at least 5 characters).");
      return;
    }

    const isFree = health?.readiness?.free_mode !== false;
    try {
      setPlanningStory(true);
      const res = await fetch("/api/stories/plan", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          prompt: prompt.trim(),
          style,
          duration_seconds: durationSeconds,
          language,
          voice_mode: voiceMode,
          allow_paid_api: isFree ? false : allowPaidApi,
          use_mock: isFree ? true : useMock
        })
      });
      const data = await res.json();
      if (res.status === 402 && data.detail?.code === "PAID_APPROVAL_REQUIRED") {
        setShowGeminiConfirm(true);
        return;
      }
      if (!res.ok) {
        throw new Error(data.detail?.message || data.detail || "Story planning failed.");
      }
      setStoryPlan(data);
      setAudioResult(null);
    } catch (err) {
      setUiError(err.message || "Failed to plan story.");
    } finally {
      setPlanningStory(false);
    }
  }

  async function handleGenerateAudio() {
    if (!storyPlan) return;
    setUiError("");
    try {
      setGeneratingAudio(true);
      const res = await fetch("/api/audio/generate", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          story: storyPlan,
          voice_mode: voiceMode,
          language
        })
      });
      const data = await res.json();
      if (!res.ok) {
        throw new Error(data.detail || "Audio generation failed.");
      }
      setAudioResult(data);
    } catch (err) {
      setUiError(err.message || "Failed to generate scene voices.");
    } finally {
      setGeneratingAudio(false);
    }
  }

  async function handleCancelJob() {
    if (!job) return;
    try {
      const res = await fetch(`/api/jobs/${job.id}/cancel`, { method: "POST" });
      if (res.ok) {
        const updated = await res.json();
        setJob(updated);
      }
    } catch {
      setUiError("Failed to send cancellation request.");
    }
  }

  const isRunning = job && ["queued", "running"].includes(job.status);
  const readiness = health?.readiness;

  return (
    <div className="page">
      <header className="header">
        <div>
          <div className="badge-row">
            <span className="badge">Local Windows Studio</span>
            <span className="badge badge-free">
              FREE MODE • $0.00 • No Paid API Keys Required
            </span>
          </div>
          <h1>NammaVerse AI Video Generator</h1>
          <p className="subtitle">
            Local story templates, free Edge-TTS multi-character voices, local Python + FFmpeg
            animated scenes, SRT subtitles, custom background music, and MP4 output.
          </p>
        </div>
      </header>

      {backendError && (
        <div className="alert alert-error" role="alert">
          <strong>Backend Offline:</strong> {backendError}
        </div>
      )}

      {readiness && !readiness.ready && (
        <div className="alert alert-warning" role="status">
          <strong>Setup Required ({readiness.missing_items.join(", ")}):</strong>
          <ul>
            {readiness.setup_instructions.map((tip, idx) => (
              <li key={idx}>{tip}</li>
            ))}
          </ul>
        </div>
      )}

      <main className="layout">
        <form className="panel form-panel" onSubmit={handleRequestGenerate}>
          <div className="field">
            <label htmlFor="prompt-input">Story Prompt</label>
            <textarea
              id="prompt-input"
              rows={5}
              placeholder="Describe your story, characters, setting, and mood... e.g., A curious village girl in Karnataka discovers a glowing clockwork lantern in an ancient forest and talks to a wise owl."
              value={prompt}
              onChange={(e) => setPrompt(e.target.value)}
              disabled={isRunning}
            />
          </div>

          <div className="grid-controls">
            <div className="field">
              <label htmlFor="style-select">Animation Style</label>
              <select
                id="style-select"
                value={style}
                onChange={(e) => setStyle(e.target.value)}
                disabled={isRunning}
              >
                {options.styles.map((s) => (
                  <option key={s} value={s}>
                    {s}
                  </option>
                ))}
              </select>
            </div>

            <div className="field">
              <label htmlFor="duration-select">Duration</label>
              <select
                id="duration-select"
                value={durationSeconds}
                onChange={(e) => setDurationSeconds(Number(e.target.value))}
                disabled={isRunning}
              >
                {options.durations.map((d) => (
                  <option key={d.seconds} value={d.seconds}>
                    {d.label}
                  </option>
                ))}
              </select>
            </div>

            <div className="field">
              <label htmlFor="language-select">Language</label>
              <select
                id="language-select"
                value={language}
                onChange={(e) => setLanguage(e.target.value)}
                disabled={isRunning}
              >
                {options.languages.map((lang) => (
                  <option key={lang} value={lang}>
                    {lang}
                  </option>
                ))}
              </select>
            </div>

            <div className="field">
              <label htmlFor="voice-select">Voice</label>
              <select
                id="voice-select"
                value={voiceMode}
                onChange={(e) => setVoiceMode(e.target.value)}
                disabled={isRunning}
              >
                {options.voices.map((v) => (
                  <option key={v} value={v}>
                    {v}
                  </option>
                ))}
              </select>
            </div>

            <div className="field">
              <label>Aspect Ratio</label>
              <div className="segmented">
                {options.aspect_ratios.map((ratio) => (
                  <button
                    key={ratio}
                    type="button"
                    className={`seg-btn ${aspectRatio === ratio ? "active" : ""}`}
                    onClick={() => setAspectRatio(ratio)}
                    disabled={isRunning}
                  >
                    {ratio}
                  </button>
                ))}
              </div>
            </div>

            <div className="field">
              <label>Subtitles</label>
              <div className="segmented">
                <button
                  type="button"
                  className={`seg-btn ${subtitles ? "active" : ""}`}
                  onClick={() => setSubtitles(true)}
                  disabled={isRunning}
                >
                  On
                </button>
                <button
                  type="button"
                  className={`seg-btn ${!subtitles ? "active" : ""}`}
                  onClick={() => setSubtitles(false)}
                  disabled={isRunning}
                >
                  Off
                </button>
              </div>
            </div>
          </div>

          <div className="field">
            <label htmlFor="music-upload">Background Music (Optional — Local Upload)</label>
            <div className="music-upload-row">
              <input
                id="music-upload"
                type="file"
                accept=".mp3,.wav,.m4a,.ogg,.aac"
                onChange={handleMusicUpload}
                disabled={uploadingMusic || isRunning}
              />
              {uploadedMusic && (
                <div className="music-pill">
                  <span>
                    {uploadedMusic.original_filename} ({uploadedMusic.duration_seconds.toFixed(1)}s)
                  </span>
                  <button
                    type="button"
                    className="btn-clear-music"
                    onClick={() => setUploadedMusic(null)}
                    disabled={isRunning}
                  >
                    Remove
                  </button>
                </div>
              )}
            </div>
          </div>

          {uiError && (
            <div className="alert alert-error" role="alert">
              {uiError}
            </div>
          )}

          <div className="actions">
            <button
              type="button"
              className="btn-secondary"
              onClick={() => handlePlanStory()}
              disabled={planningStory || generatingAudio || isRunning}
            >
              {planningStory ? "Planning Story..." : "Plan Story & Dialogue"}
            </button>

            <button
              type="submit"
              className="btn-primary"
              disabled={submitting || isRunning}
            >
              {submitting
                ? "Calculating Estimate..."
                : isRunning
                ? "Generation in Progress..."
                : "Generate Video"}
            </button>

            {isRunning && (
              <button
                type="button"
                className="btn-secondary"
                onClick={handleCancelJob}
              >
                Cancel
              </button>
            )}
          </div>
        </form>

        <section className="panel output-panel">
          <h2>Story, Scene Voices &amp; Preview</h2>

          {!job && !storyPlan && (
            <div className="empty-state">
              <p>
                Click <strong>Plan Story &amp; Dialogue</strong> to generate scenes,
                characters, and multi-voice speech audio, or click{" "}
                <strong>Generate Video</strong>.
              </p>
              <p className="muted">
                Final MP4 files are saved locally in <code>generated_videos/</code>.
              </p>
            </div>
          )}

          {storyPlan && (
            <div className="story-card">
              <div className="status-row">
                <h3>{storyPlan.title}</h3>
                <span
                  className={`pill ${
                    storyPlan.source === "gemini" ? "pill-completed" : "pill-queued"
                  }`}
                >
                  {storyPlan.source === "gemini" ? "Gemini API" : "Mock Fallback"}
                </span>
              </div>
              <p className="muted">{storyPlan.synopsis}</p>
              {storyPlan.notice && <p className="notice-line">{storyPlan.notice}</p>}

              <div className="story-toolbar">
                <button
                  type="button"
                  className="btn-primary"
                  onClick={handleGenerateAudio}
                  disabled={generatingAudio || voiceMode === "No Voice (Silent)"}
                >
                  {generatingAudio
                    ? "Synthesizing Voices..."
                    : voiceMode === "No Voice (Silent)"
                    ? "Voice Disabled (Silent)"
                    : "Generate Scene Voices (Free Edge-TTS)"}
                </button>
              </div>

              {audioResult && (
                <div className="audio-summary">
                  <div className="status-row">
                    <strong>Master Voice Track</strong>
                    <span className="muted">
                      {audioResult.total_duration_seconds.toFixed(2)}s • {audioResult.language}
                    </span>
                  </div>
                  <audio controls src={audioResult.master_audio_url} className="audio-player" />
                  <div className="voice-chips">
                    {Object.entries(audioResult.voice_assignments).map(([speaker, cfg]) => (
                      <span key={speaker} className="voice-chip">
                        {speaker}: <code>{cfg.voice}</code>
                      </span>
                    ))}
                  </div>
                </div>
              )}

              <div className="scene-list">
                {storyPlan.scenes.map((scene) => {
                  const sceneAudio = audioResult?.scenes?.find(
                    (s) => s.scene_number === scene.scene_number
                  );
                  return (
                    <div key={scene.scene_number} className="scene-item">
                      <div className="status-row">
                        <strong>
                          Scene {scene.scene_number}: {scene.title}
                        </strong>
                        <span className="muted">
                          {sceneAudio
                            ? `${sceneAudio.duration_seconds.toFixed(2)}s audio`
                            : `~${scene.target_duration_seconds}s`}
                        </span>
                      </div>
                      <p className="scene-visual">{scene.visual_prompt}</p>
                      <ul className="dialogue-list">
                        {scene.lines.map((line, i) => (
                          <li key={i}>
                            <span className="speaker-tag">{line.speaker}:</span> {line.text}
                          </li>
                        ))}
                      </ul>
                      {sceneAudio && (
                        <audio controls src={sceneAudio.audio_url} className="audio-player" />
                      )}
                    </div>
                  );
                })}
              </div>
            </div>
          )}

          {job && (
            <div className="job-status-card">
              <div className="status-row">
                <span className={`pill pill-${job.status}`}>{job.status}</span>
                <span className="muted">Job ID: {job.id}</span>
              </div>
              <p className="stage-text">{job.stage}</p>
              <div className="progress-track" aria-label="Generation progress">
                <div
                  className="progress-fill"
                  style={{ width: `${job.progress}%` }}
                />
              </div>
              <div className="progress-meta">
                <span>{job.progress}%</span>
                <span>Est. Cost: ${job.estimated_cost_usd.toFixed(2)}</span>
              </div>

              {job.error_message && (
                <div className="alert alert-error" role="alert">
                  {job.error_message}
                </div>
              )}

              {job.video_url && job.status === "completed" && (
                <div className="preview-box">
                  <video
                    controls
                    src={job.video_url}
                    className={`video-player ${
                      job.aspect_ratio === "9:16" ? "portrait" : "landscape"
                    }`}
                  />
                  <a
                    href={job.video_url}
                    download={job.output_filename || "nammaverse-video.mp4"}
                    className="btn-primary download-btn"
                  >
                    Download MP4
                  </a>
                </div>
              )}
            </div>
          )}
        </section>
      </main>

      {showGeminiConfirm && (
        <div className="modal-backdrop" role="dialog" aria-modal="true">
          <div className="modal-card">
            <h3>Approve Gemini Story Planning Call?</h3>
            <p className="muted">
              Your <code>GEMINI_API_KEY</code> is configured. Calling Gemini for story
              planning may incur token usage or consume free-tier quota. You can approve
              the live call or preview with the free offline mock fallback.
            </p>
            <div className="actions">
              <button
                type="button"
                className="btn-primary"
                onClick={() => handlePlanStory({ allowPaidApi: true, useMock: false })}
              >
                Use Gemini API
              </button>
              <button
                type="button"
                className="btn-secondary"
                onClick={() => handlePlanStory({ allowPaidApi: false, useMock: true })}
              >
                Use Free Mock Fallback
              </button>
              <button
                type="button"
                className="btn-secondary"
                onClick={() => setShowGeminiConfirm(false)}
              >
                Cancel
              </button>
            </div>
          </div>
        </div>
      )}

      {showConfirm && estimate && (
        <div className="modal-backdrop" role="dialog" aria-modal="true">
          <div className="modal-card">
            <h3>Confirm Estimated API Cost</h3>
            <p className="muted">
              No paid API calls are made until you confirm this run.
            </p>
            <dl className="cost-list">
              <div>
                <dt>Scene Clips</dt>
                <dd>
                  {estimate.clip_count} clips × {estimate.clip_duration_seconds}s
                </dd>
              </div>
              <div>
                <dt>Story Model</dt>
                <dd>
                  {estimate.story_model} (~${estimate.estimated_story_usd.toFixed(2)})
                </dd>
              </div>
              <div>
                <dt>Video Provider</dt>
                <dd>
                  {estimate.video_provider} (~${estimate.estimated_video_usd.toFixed(2)})
                </dd>
              </div>
              <div>
                <dt>Voice Provider</dt>
                <dd>
                  {estimate.tts_provider} (${estimate.estimated_tts_usd.toFixed(2)})
                </dd>
              </div>
              <div className="cost-total">
                <dt>Total Estimated Cost</dt>
                <dd>${estimate.estimated_total_usd.toFixed(2)}</dd>
              </div>
            </dl>
            <p className="muted small-note">{estimate.note}</p>
            <div className="actions">
              <button
                type="button"
                className="btn-primary"
                onClick={handleConfirmGenerate}
              >
                Confirm &amp; Generate
              </button>
              <button
                type="button"
                className="btn-secondary"
                onClick={() => setShowConfirm(false)}
              >
                Cancel
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
