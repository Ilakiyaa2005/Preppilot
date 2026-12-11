"use strict";

const state = {
  appState: null,
  currentQuestion: null,
  currentStage: 1,
  intakeSelections: {},
  intakeQuestions: [],
  activeTab: "coach",
};

const REQUIREMENTS = [
  {
    title: "1. Ask Before Assuming",
    desc: "Vague requests trigger 3 short follow-up chips + free-text input and skip remembered answers on Session 2+.",
    tab: "coach",
    action: () => document.getElementById("checkIntakeBtn").focus(),
  },
  {
    title: "2. Guide Step by Step (5-Stage Stepper + Rubric)",
    desc: "Walks through Self-introduction, Technical basics, Projects deep-dive, HR questions, and Mock interview with 4-point scoring & hints.",
    tab: "coach",
    action: () => document.getElementById("stagePracticeCard").scrollIntoView({ behavior: "smooth" }),
  },
  {
    title: "3. Learn From Feedback + Live Learner DNA",
    desc: "Feedback tags run deterministic rules, store caused_by_event_ids, animate DNA sliders, and change subsequent prompts.",
    tab: "coach",
    action: () => document.getElementById("dnaSliders").scrollIntoView({ behavior: "smooth" }),
  },
  {
    title: "4. Session 5 Visibly Differs From Session 1",
    desc: "Side-by-side comparison on the exact same question showing length, difficulty, style, clarifying questions & 'Why?' chips.",
    tab: "diff",
    action: null,
  },
  {
    title: "5. Agent Tools (.ics Calendar & .md Notes Export)",
    desc: "Builds a daily study plan and exports valid RFC 5545 .ics calendar and Markdown summary files.",
    tab: "roadmap",
    action: null,
  },
  {
    title: "6. Safety, Offline Fallback & Audit Proof",
    desc: "Input sanitization, injection defense, automatic mock fallback, event log, feedback ledger, and pytest summary.",
    tab: "proof",
    action: null,
  },
];

async function api(url, options = {}) {
  const res = await fetch(url, {
    headers: { "Content-Type": "application/json" },
    ...options,
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: "Request failed" }));
    throw new Error(err.detail || "Request failed");
  }
  const ct = res.headers.get("content-type") || "";
  if (ct.includes("application/json")) {
    return res.json();
  }
  return res.text();
}

function showToast(msg) {
  const el = document.getElementById("toast");
  el.textContent = msg;
  el.classList.remove("hidden");
  clearTimeout(showToast._timer);
  showToast._timer = setTimeout(() => el.classList.add("hidden"), 3200);
}

function useLiveAi() {
  return Boolean(document.getElementById("liveAiToggle").checked);
}

function switchTab(tabName) {
  state.activeTab = tabName;
  document.querySelectorAll(".tab").forEach((btn) => {
    const isTarget = btn.dataset.tab === tabName;
    btn.classList.toggle("active", isTarget);
    btn.setAttribute("aria-selected", String(isTarget));
  });
  document.querySelectorAll(".tab-panel").forEach((panel) => {
    panel.classList.toggle("active", panel.id === `panel-${tabName}`);
  });
  if (tabName === "diff") loadDiff();
  if (tabName === "progress") loadProgress();
  if (tabName === "proof") loadProof();
}

function renderTopBar(data) {
  document.getElementById("studentNameInput").value = data.student.first_name;
  document.getElementById("sessionPill").textContent = `Session ${data.session.session_no}`;
  document.getElementById("welcomeText").textContent = data.welcome_banner;

  const badge = document.getElementById("modeBadge");
  if (data.offline_mode) {
    badge.textContent = "Offline mode";
    badge.className = "badge badge-offline";
    badge.title = data.fallback_reason || "Running in deterministic mock mode";
  } else {
    badge.textContent = "Live Gemini";
    badge.className = "badge badge-live";
    badge.title = "Connected to Gemini API";
  }
}

function renderDna(profile, feedbackEvents) {
  const evMap = new Map((feedbackEvents || []).map((e) => [e.id, e]));
  const meta = profile._meta || {};

  function describeCause(key, fallback) {
    const causes = (meta[key] && meta[key].caused_by_event_ids) || [];
    const numeric = causes.filter((id) => typeof id === "number" && evMap.has(id));
    if (numeric.length > 0) {
      const lastTag = evMap.get(numeric[numeric.length - 1]).tag;
      return `Changed because you tapped '${lastTag}' (${numeric.map((i) => "#" + i).join(", ")})`;
    }
    if (causes.includes("manual_edit")) return "Edited manually by you";
    if (causes.includes("intake")) return "Set during intake";
    return fallback;
  }

  const lenMap = { short: 22, medium: 55, long: 92 };
  document.getElementById("dnaValLength").textContent = profile.answer_length;
  document.getElementById("dnaFillLength").style.width = `${lenMap[profile.answer_length] || 55}%`;
  document.getElementById("dnaWhyLength").textContent = describeCause("answer_length", "Default balanced length");

  const diff = Number(profile.difficulty || 2);
  document.getElementById("dnaValDifficulty").textContent = `${diff} / 5`;
  document.getElementById("dnaFillDifficulty").style.width = `${diff * 20}%`;
  document.getElementById("dnaWhyDifficulty").textContent = describeCause("difficulty", "Baseline level 2");

  const stylePct = profile.explanation_style === "example-first" ? 86 : 24;
  document.getElementById("dnaValStyle").textContent = profile.explanation_style;
  document.getElementById("dnaFillStyle").style.width = `${stylePct}%`;
  document.getElementById("dnaWhyStyle").textContent = describeCause("explanation_style", "Default theory-first");

  const paceMap = { slow: 24, normal: 55, fast: 90 };
  document.getElementById("dnaValPace").textContent = profile.pace;
  document.getElementById("dnaFillPace").style.width = `${paceMap[profile.pace] || 55}%`;
  document.getElementById("dnaWhyPace").textContent = describeCause("pace", "Normal steady pace");

  // Sync manual edit form
  document.getElementById("editLength").value = profile.answer_length;
  document.getElementById("editDifficulty").value = diff;
  document.getElementById("editStyle").value = profile.explanation_style;
  document.getElementById("editPace").value = profile.pace;

  // Memory list
  const known = profile.known_answers || {};
  const askedCount = (known.asked_question_ids || []).length;
  const weakList = (profile.weak_topics || []).join(", ") || "Evaluating...";
  const items = [
    ["Target role", known.target_role || "Not set yet"],
    ["Days left", known.days_left ? `${known.days_left} days` : "Not set yet"],
    ["Initial weak spot", known.weakest_area || "Not set yet"],
    ["Measured weak topics", weakList],
    ["Questions practiced", `${askedCount} completed`],
  ];
  document.getElementById("memoryList").innerHTML = items
    .map(([k, v]) => `<li><span class="muted-text">${k}</span><strong>${escapeHtml(String(v))}</strong></li>`)
    .join("");
}

function renderStepper(data) {
  const completed = new Set(data.completed_stages || []);
  const current = state.currentStage || data.current_stage || 1;
  document.getElementById("stageProgressLabel").textContent = `Stage ${current} of 5`;
  const stepperEl = document.getElementById("stageStepper");
  stepperEl.innerHTML = data.stages
    .map((s) => {
      const cls = completed.has(s.stage) ? "completed" : s.stage === current ? "active" : "";
      const mark = completed.has(s.stage) ? "✓ " : "";
      return `
        <button class="step-item ${cls}" type="button" data-stage="${s.stage}">
          <span class="step-num">${mark}Stage ${s.stage}</span>
          <span class="step-name">${escapeHtml(s.name)}</span>
        </button>
      `;
    })
    .join("");

  stepperEl.querySelectorAll(".step-item").forEach((btn) => {
    btn.addEventListener("click", () => {
      const st = Number(btn.dataset.stage);
      loadStageQuestion(st);
    });
  });
}

function renderRoadmap(roadmap) {
  document.getElementById("roadmapSummary").textContent = roadmap.summary || "";
  document.getElementById("roadmapStages").innerHTML = (roadmap.stages || [])
    .map(
      (s) => `
      <div class="roadmap-stage-card ${s.status === "active" ? "active" : ""}">
        <div class="muted-text">Stage ${s.stage} · ${escapeHtml(s.status)}</div>
        <strong>${escapeHtml(s.name)}</strong>
        <p class="muted-text mt-4">${escapeHtml(s.goal)}</p>
      </div>
    `
    )
    .join("");

  document.getElementById("roadmapDailyBody").innerHTML = (roadmap.daily_plan || [])
    .map(
      (d) => `
      <tr>
        <td>Day ${d.day}</td>
        <td>${escapeHtml(d.date)}</td>
        <td>${escapeHtml(d.stage_name)}</td>
        <td><strong>${escapeHtml(d.focus)}</strong></td>
        <td>${escapeHtml(d.task)}</td>
        <td>${d.duration_minutes}m</td>
      </tr>
    `
    )
    .join("");
}

function applyState(data) {
  state.appState = data;
  state.currentStage = data.current_stage || 1;
  renderTopBar(data);
  renderDna(data.profile, data.feedback_events);
  renderStepper(data);
  renderRoadmap(data.roadmap);
}

async function refreshState() {
  const data = await api("/api/state");
  applyState(data);
  return data;
}

async function checkIntake(message) {
  const res = await api("/api/intake/check", {
    method: "POST",
    body: JSON.stringify({ message }),
  });
  const skippedEl = document.getElementById("skippedBanner");
  if (res.skipped_count > 0) {
    skippedEl.textContent = res.skipped_message;
    skippedEl.classList.remove("hidden");
  } else {
    skippedEl.classList.add("hidden");
  }

  const wrap = document.getElementById("intakeQuestionsWrap");
  const list = document.getElementById("intakeQuestionsList");
  state.intakeQuestions = res.questions || [];
  state.intakeSelections = {};

  if (res.needs_clarification && state.intakeQuestions.length > 0) {
    wrap.classList.remove("hidden");
    list.innerHTML = state.intakeQuestions
      .map(
        (q) => `
        <div class="intake-q-block" data-key="${q.key}">
          <div class="intake-q-title">${escapeHtml(q.prompt)}</div>
          <div class="chip-row">
            ${q.chips.map((c) => `<button type="button" class="chip intake-chip" data-key="${q.key}" data-val="${escapeHtml(c)}">${escapeHtml(c)}</button>`).join("")}
          </div>
          <input type="text" class="intake-free" data-key="${q.key}" placeholder="Or type your own..." />
        </div>
      `
      )
      .join("");

    list.querySelectorAll(".intake-chip").forEach((chip) => {
      chip.addEventListener("click", () => {
        const k = chip.dataset.key;
        const v = chip.dataset.val;
        state.intakeSelections[k] = v;
        list.querySelectorAll(`.intake-chip[data-key="${k}"]`).forEach((c) => c.classList.toggle("selected", c === chip));
        const inputEl = list.querySelector(`.intake-free[data-key="${k}"]`);
        if (inputEl) inputEl.value = v;
      });
    });

    list.querySelectorAll(".intake-free").forEach((inp) => {
      inp.addEventListener("input", () => {
        state.intakeSelections[inp.dataset.key] = inp.value;
      });
    });
  } else {
    wrap.classList.add("hidden");
    showToast(res.skipped_count > 0 ? res.skipped_message : "Plan ready!");
    await loadStageQuestion(1);
  }
}

async function submitIntake() {
  const payload = {
    first_name: document.getElementById("studentNameInput").value.trim() || "Student",
    use_live_ai: useLiveAi(),
    ...state.intakeSelections,
  };
  const data = await api("/api/intake/submit", {
    method: "POST",
    body: JSON.stringify(payload),
  });
  document.getElementById("intakeQuestionsWrap").classList.add("hidden");
  applyState(data);
  showToast("5-stage roadmap calibrated!");
  await loadStageQuestion(1);
}

async function loadStageQuestion(stageNo) {
  state.currentStage = stageNo;
  const data = await api(`/api/stage/question?stage=${stageNo}`);
  state.currentQuestion = data.question;

  document.getElementById("activeStageBadge").textContent = `Stage ${data.stage} · ${data.stage_info.name}`;
  document.getElementById("questionTopicTitle").textContent = data.question.topic;
  document.getElementById("questionDiffPill").textContent = `Difficulty ${data.question.difficulty}/5`;
  document.getElementById("questionText").textContent = data.question.question;
  document.getElementById("hintBox").textContent = data.question.hint;
  document.getElementById("hintBox").classList.add("hidden");
  document.getElementById("hintToggleBtn").textContent = "Show hint";
  document.getElementById("evalResult").classList.add("hidden");
  document.getElementById("feedbackAck").classList.add("hidden");
  document.getElementById("answerInput").value = "";
  document.getElementById("charCountLabel").textContent = "0 / 1200 chars";

  if (state.appState) {
    renderStepper(state.appState);
  }
}

async function submitAnswer() {
  const answerText = document.getElementById("answerInput").value.trim();
  if (!answerText) {
    showToast("Please write a short interview answer first.");
    return;
  }
  if (!state.currentQuestion) {
    await loadStageQuestion(state.currentStage);
  }

  const skel = document.getElementById("evalSkeleton");
  const evalEl = document.getElementById("evalResult");
  skel.classList.remove("hidden");
  evalEl.classList.add("hidden");

  try {
    const res = await api("/api/stage/answer", {
      method: "POST",
      body: JSON.stringify({
        stage: state.currentStage,
        question_id: state.currentQuestion.id,
        answer_text: answerText,
        use_live_ai: useLiveAi(),
      }),
    });

    const ev = res.evaluation;
    const snap = ev.profile_snapshot || {};
    document.getElementById("evalAdaptBadges").innerHTML = `
      <span class="badge badge-indigo">${escapeHtml(snap.answer_length || "medium")}</span>
      <span class="badge badge-muted">Difficulty ${snap.difficulty || 2}/5</span>
      <span class="badge badge-muted">${escapeHtml(snap.explanation_style || "theory-first")}</span>
    `;

    const scores = ev.scores || {};
    document.getElementById("rubricGrid").innerHTML = ["clarity", "structure", "relevance", "confidence"]
      .map((k) => {
        const val = Number(scores[k] || 2);
        return `
          <div class="rubric-item">
            <div class="rubric-name"><span>${k}</span><span>${val}/4</span></div>
            <div class="rubric-bar"><div class="rubric-bar-fill" style="width:${val * 25}%"></div></div>
          </div>
        `;
      })
      .join("");

    document.getElementById("coachReplyBox").textContent = ev.coach_reply;
    document.getElementById("tipBox").textContent = `Improvement tip: ${ev.tip}`;

    evalEl.classList.remove("hidden");
    await refreshState();
  } finally {
    skel.classList.add("hidden");
  }
}

async function sendFeedback(tag, sentiment = "") {
  const note = document.getElementById("feedbackNoteInput").value.trim();
  const res = await api("/api/feedback", {
    method: "POST",
    body: JSON.stringify({
      stage: state.currentStage,
      tag,
      sentiment,
      note,
    }),
  });
  document.getElementById("feedbackNoteInput").value = "";
  const ack = document.getElementById("feedbackAck");
  if (res.changes && res.changes.length > 0) {
    const msg = res.changes.map((c) => `${c.key}: ${c.from} → ${c.to} (${c.reason})`).join("; ");
    ack.textContent = `Profile updated: ${msg}`;
    showToast(`Learner DNA updated (${res.changes[0].key} → ${res.changes[0].to})`);
  } else {
    ack.textContent = `Recorded feedback '${tag}' (event #${res.event.id}).`;
    showToast(`Recorded '${tag}'`);
  }
  ack.classList.remove("hidden");
  await refreshState();
}

async function loadDiff() {
  const qid = document.getElementById("diffQuestionSelect").value || "q10";
  const d = await api(`/api/diff?question_id=${encodeURIComponent(qid)}`);
  document.getElementById("diffQuestionText").textContent = `Benchmark Question (${d.question.topic}): "${d.question.question}"`;

  const metrics = [
    {
      title: "Coach Response Length",
      vals: `${d.session_1.word_count} words → ${d.session_5.word_count} words`,
      why: d.reasons.length,
    },
    {
      title: "Difficulty Calibration",
      vals: `Level ${d.session_1.difficulty}/5 → Level ${d.session_5.difficulty}/5`,
      why: d.reasons.difficulty,
    },
    {
      title: "Explanation Style",
      vals: `${d.session_1.explanation_style} → ${d.session_5.explanation_style}`,
      why: d.reasons.style,
    },
    {
      title: "Clarifying Questions Asked",
      vals: `${d.session_1.clarifying_questions} asked → ${d.session_5.clarifying_questions} asked`,
      why: d.reasons.clarifying,
    },
  ];

  document.getElementById("diffMetricsGrid").innerHTML = metrics
    .map(
      (m) => `
      <div class="diff-metric-card">
        <div class="diff-metric-title">${escapeHtml(m.title)}</div>
        <div class="diff-metric-vals">${escapeHtml(m.vals)}</div>
        <div class="why-chip">Why? ${escapeHtml(m.why)}</div>
      </div>
    `
    )
    .join("");

  document.getElementById("diffS1Meta").textContent = `${d.session_1.word_count} words · L${d.session_1.difficulty}/5`;
  document.getElementById("diffS1Reply").textContent = d.session_1.coach_reply;
  document.getElementById("diffS5Meta").textContent = `${d.session_5.word_count} words · L${d.session_5.difficulty}/5`;
  document.getElementById("diffS5Reply").textContent = d.session_5.coach_reply;
}

async function loadProgress() {
  const data = await api("/api/progress");
  const sessions = data.sessions || [];
  const rubricWrap = document.getElementById("rubricChartWrap");
  const lengthWrap = document.getElementById("lengthChartWrap");

  if (sessions.length === 0) {
    rubricWrap.innerHTML = `<p class="muted-text">Answer a stage question or click "Play 5 sessions" to plot score trends.</p>`;
    lengthWrap.innerHTML = `<p class="muted-text">Coach response word counts will appear here.</p>`;
    return;
  }

  rubricWrap.innerHTML = renderSvgLineChart(
    sessions.map((s) => ({ label: `S${s.session_no}`, val: s.avg_rubric })),
    4,
    "#4f46e5",
    "/4"
  );
  const maxWords = Math.max(80, ...sessions.map((s) => s.avg_coach_words));
  lengthWrap.innerHTML = renderSvgBarChart(
    sessions.map((s) => ({ label: `S${s.session_no}`, val: s.avg_coach_words })),
    maxWords,
    "#10b981",
    "w"
  );
}

function renderSvgLineChart(points, maxY, color, unit) {
  const w = 360;
  const h = 165;
  const pad = 28;
  const plotW = w - pad * 2;
  const plotH = h - pad * 2;
  const stepX = points.length > 1 ? plotW / (points.length - 1) : 0;

  const coords = points.map((p, idx) => {
    const x = points.length === 1 ? w / 2 : pad + idx * stepX;
    const y = pad + plotH - (Math.min(maxY, p.val) / maxY) * plotH;
    return { x, y, ...p };
  });

  const polyline = coords.map((c) => `${c.x.toFixed(1)},${c.y.toFixed(1)}`).join(" ");
  const dots = coords
    .map(
      (c) => `
      <circle cx="${c.x}" cy="${c.y}" r="4.5" fill="${color}" />
      <text x="${c.x}" y="${c.y - 9}" text-anchor="middle" font-size="10" fill="#0f172a" font-weight="600">${c.val}${unit}</text>
      <text x="${c.x}" y="${h - 6}" text-anchor="middle" font-size="10" fill="#64748b">${c.label}</text>
    `
    )
    .join("");

  return `
    <svg viewBox="0 0 ${w} ${h}" width="100%" height="165" role="img" aria-label="Score trend chart">
      <line x1="${pad}" y1="${pad + plotH}" x2="${w - pad}" y2="${pad + plotH}" stroke="#cbd5e1" stroke-width="1" />
      ${coords.length > 1 ? `<polyline fill="none" stroke="${color}" stroke-width="2.5" points="${polyline}" />` : ""}
      ${dots}
    </svg>
  `;
}

function renderSvgBarChart(points, maxY, color, unit) {
  const w = 360;
  const h = 165;
  const pad = 28;
  const plotW = w - pad * 2;
  const plotH = h - pad * 2;
  const barSlot = plotW / points.length;
  const barW = Math.min(38, barSlot * 0.6);

  const bars = points
    .map((p, idx) => {
      const barH = Math.max(6, (p.val / maxY) * plotH);
      const x = pad + idx * barSlot + (barSlot - barW) / 2;
      const y = pad + plotH - barH;
      return `
        <rect x="${x}" y="${y}" width="${barW}" height="${barH}" rx="6" fill="${color}" opacity="0.88" />
        <text x="${x + barW / 2}" y="${y - 6}" text-anchor="middle" font-size="10" fill="#0f172a" font-weight="600">${p.val}${unit}</text>
        <text x="${x + barW / 2}" y="${h - 6}" text-anchor="middle" font-size="10" fill="#64748b">${p.label}</text>
      `;
    })
    .join("");

  return `
    <svg viewBox="0 0 ${w} ${h}" width="100%" height="165" role="img" aria-label="Word count trend chart">
      <line x1="${pad}" y1="${pad + plotH}" x2="${w - pad}" y2="${pad + plotH}" stroke="#cbd5e1" stroke-width="1" />
      ${bars}
    </svg>
  `;
}

async function loadProof() {
  const data = await api("/api/proof");
  document.getElementById("ledgerBody").innerHTML = (data.ledger || [])
    .map(
      (row) => `
      <tr>
        <td><strong>${escapeHtml(row.profile_key)}</strong></td>
        <td>${escapeHtml(JSON.stringify(row.current_value))}</td>
        <td>${(row.trigger_tags || []).length ? escapeHtml(row.trigger_tags.join(", ")) : "—"}</td>
        <td>${(row.caused_by_event_ids || []).length ? escapeHtml(row.caused_by_event_ids.join(", ")) : "default"}</td>
      </tr>
    `
    )
    .join("");

  const logEl = document.getElementById("eventLogList");
  const events = data.event_log || [];
  logEl.innerHTML = events.length
    ? events
        .map(
          (ev) => `
          <div class="event-row">
            <div>
              <span class="badge badge-muted">S${ev.session_no} · ${escapeHtml(ev.step_type)}</span>
              <strong>${escapeHtml(ev.tool_name || "agent")}</strong> — ${escapeHtml(ev.summary)}
            </div>
            <span class="muted-text">#${ev.id}</span>
          </div>
        `
        )
        .join("")
    : `<p class="muted-text">No events logged yet.</p>`;

  document.getElementById("testSummaryPre").textContent =
    data.test_results_summary || "Run `pytest -v > docs/test_results.txt` to inspect test results here.";
}

function renderRequirements() {
  const el = document.getElementById("requirementsList");
  el.innerHTML = REQUIREMENTS.map(
    (req, idx) => `
      <div class="req-item">
        <div>
          <div class="req-title">✅ ${escapeHtml(req.title)}</div>
          <div class="req-desc">${escapeHtml(req.desc)}</div>
        </div>
        <button class="btn btn-outline btn-sm show-me-btn" data-idx="${idx}" type="button">Show me</button>
      </div>
    `
  ).join("");

  el.querySelectorAll(".show-me-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      const req = REQUIREMENTS[Number(btn.dataset.idx)];
      switchTab(req.tab);
      if (req.action) setTimeout(req.action, 80);
    });
  });
}

function escapeHtml(str) {
  return String(str)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}

async function init() {
  // Tabs + keyboard navigation
  document.querySelectorAll(".tab").forEach((tab) => {
    tab.addEventListener("click", () => switchTab(tab.dataset.tab));
  });

  document.getElementById("studentNameInput").addEventListener("change", async (e) => {
    const res = await api("/api/student", {
      method: "POST",
      body: JSON.stringify({ first_name: e.target.value || "Student" }),
    });
    e.target.value = res.student.first_name;
    document.getElementById("welcomeText").textContent = res.welcome_banner;
    showToast(`Saved student name: ${res.student.first_name}`);
  });

  document.getElementById("newSessionBtn").addEventListener("click", async () => {
    const data = await api("/api/session/start", { method: "POST" });
    applyState(data);
    switchTab("coach");
    if (data.intake && data.intake.skipped_count > 0) {
      const sk = document.getElementById("skippedBanner");
      sk.textContent = data.intake.skipped_message;
      sk.classList.remove("hidden");
    }
    showToast(`Started Session ${data.session.session_no}`);
    await loadStageQuestion(1);
  });

  document.getElementById("quickVagueBtn").addEventListener("click", () => {
    const inp = document.getElementById("intakeMessageInput");
    inp.value = "help me prepare for interviews";
    checkIntake(inp.value);
  });

  document.getElementById("checkIntakeBtn").addEventListener("click", () => {
    checkIntake(document.getElementById("intakeMessageInput").value);
  });

  document.getElementById("submitIntakeBtn").addEventListener("click", submitIntake);
  document.getElementById("loadQuestionBtn").addEventListener("click", () => loadStageQuestion(state.currentStage));

  document.getElementById("hintToggleBtn").addEventListener("click", () => {
    const box = document.getElementById("hintBox");
    const isHidden = box.classList.toggle("hidden");
    document.getElementById("hintToggleBtn").textContent = isHidden ? "Show hint" : "Hide hint";
  });

  document.getElementById("answerInput").addEventListener("input", (e) => {
    document.getElementById("charCountLabel").textContent = `${e.target.value.length} / 1200 chars`;
  });

  document.getElementById("submitAnswerBtn").addEventListener("click", submitAnswer);

  document.getElementById("nextStageBtn").addEventListener("click", () => {
    const next = Math.min(5, state.currentStage + 1);
    loadStageQuestion(next);
  });

  document.querySelectorAll("#feedbackBar .chip").forEach((chip) => {
    chip.addEventListener("click", () => {
      sendFeedback(chip.dataset.tag, chip.dataset.sentiment || "");
    });
  });

  document.getElementById("toggleEditProfileBtn").addEventListener("click", () => {
    document.getElementById("profileEditForm").classList.toggle("hidden");
  });

  document.getElementById("profileEditForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    await api("/api/profile", {
      method: "PUT",
      body: JSON.stringify({
        answer_length: document.getElementById("editLength").value,
        difficulty: Number(document.getElementById("editDifficulty").value),
        explanation_style: document.getElementById("editStyle").value,
        pace: document.getElementById("editPace").value,
      }),
    });
    document.getElementById("profileEditForm").classList.add("hidden");
    showToast("Profile updated manually");
    await refreshState();
  });

  document.getElementById("resetProfileBtn").addEventListener("click", async () => {
    await api("/api/profile/reset", { method: "POST" });
    showToast("Learner profile reset to defaults");
    await refreshState();
  });

  document.getElementById("playSimBtn").addEventListener("click", async () => {
    const btn = document.getElementById("playSimBtn");
    btn.disabled = true;
    btn.textContent = "Playing 5 sessions...";
    try {
      const data = await api("/api/simulator/run", {
        method: "POST",
        body: JSON.stringify({ use_live_ai: useLiveAi() }),
      });
      applyState(data);
      switchTab("diff");
      showToast("Arun completed 5 sessions — opening Session Diff");
    } finally {
      btn.disabled = false;
      btn.textContent = "Play 5 sessions";
    }
  });

  document.getElementById("resetDemoBtn").addEventListener("click", async () => {
    const data = await api("/api/simulator/reset", { method: "POST" });
    applyState(data);
    document.getElementById("skippedBanner").classList.add("hidden");
    document.getElementById("intakeQuestionsWrap").classList.add("hidden");
    switchTab("coach");
    await loadStageQuestion(1);
    showToast("Demo reset to Session 1");
  });

  document.getElementById("diffQuestionSelect").addEventListener("change", loadDiff);

  renderRequirements();
  await refreshState();
  await loadStageQuestion(state.currentStage || 1);
}

init().catch((err) => {
  console.error(err);
  showToast(err.message || "Error loading PrepPilot");
});
