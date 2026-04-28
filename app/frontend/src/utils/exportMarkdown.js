import { toTime } from "./format";

/**
 * Build a full human-readable Markdown session report from all frontend state.
 *
 * @param {object} data
 * @param {string}  data.personaName
 * @param {string}  data.skillDesc
 * @param {string}  data.status
 * @param {string}  data.elapsed
 * @param {Array}   data.blocks
 * @param {Array}   data.analysis
 * @param {Array}   data.research
 * @param {Array}   data.debate
 * @param {Array}   data.verdicts
 * @param {object|null} data.latestKnowledge
 * @param {Array}   data.knowledgeHistory
 * @param {Array}   data.brainUpdates
 * @param {Array}   data.reflections
 * @param {Array}   data.liveTranscript  - speaker-grouped transcript
 * @returns {string} Markdown document
 */
export function generateSessionMarkdown(data) {
  const {
    personaName,
    skillDesc,
    status,
    elapsed,
    blocks,
    analysis,
    research,
    debate,
    verdicts,
    latestKnowledge,
    knowledgeHistory,
    brainUpdates,
    reflections,
    liveTranscript
  } = data;

  const lines = [];
  const hr = "\n---\n";

  // ── Header ────────────────────────────────────────────────
  lines.push("# 📋 Clinical Session Report");
  lines.push("");
  lines.push(`> **Exported:** ${new Date().toLocaleString()}`);
  lines.push(`> **Session Duration:** ${elapsed || "N/A"}`);
  lines.push(`> **Connection Status:** ${status || "unknown"}`);
  lines.push("");
  lines.push("## 🧠 Active Persona");
  lines.push("");
  lines.push(`**Name:** ${personaName || "N/A"}`);
  lines.push(`**Skill Profile:** ${skillDesc || "N/A"}`);
  lines.push(hr);

  // ── Helper look-ups ───────────────────────────────────────
  const findByBlock = (arr, id) => (arr || []).find((x) => x.block_id === id);

  // ── Block-centric pipeline output ─────────────────────────
  // Sort blocks chronologically (oldest first) for the report
  const sortedBlocks = [...(blocks || [])].reverse();

  if (sortedBlocks.length) {
    lines.push("## 📑 Pipeline Output — Block by Block");
    lines.push("");
    lines.push(`_Total blocks processed: **${sortedBlocks.length}**_`);
    lines.push("");

    for (const block of sortedBlocks) {
      const bid = block.block_id;
      lines.push(`### Block \`${bid}\``);
      lines.push("");
      lines.push(
        `⏱ **Time range:** ${toTime(block.start_ts)} → ${toTime(block.end_ts)}`
      );
      lines.push("");

      // Transcript content
      lines.push("#### Transcript");
      lines.push("");
      lines.push(sanitizeText(block.content) || "_No transcript content._");
      lines.push("");

      // Analysis
      const a = findByBlock(analysis, bid);
      lines.push("#### Semantic Analysis");
      lines.push("");
      lines.push(sanitizeText(a?.analysis) || "_No analysis recorded._");
      lines.push("");

      // Research
      const r = findByBlock(research, bid);
      lines.push("#### Clinical Research");
      lines.push("");
      lines.push(sanitizeText(r?.research) || "_No research recorded._");
      lines.push("");

      // Skeptic
      const s = findByBlock(debate, bid);
      lines.push("#### Skeptic Debate");
      lines.push("");
      lines.push(sanitizeText(s?.skepticism) || "_No skeptic review recorded._");
      lines.push("");

      // Verdict
      const v = findByBlock(verdicts, bid);
      lines.push("#### ✅ Verdict");
      lines.push("");
      if (v) {
        lines.push(sanitizeText(v.verdict) || "_No verdict text._");
        lines.push("");

        if (v.metrics) {
          lines.push("**Scoring Metrics:**");
          lines.push("");
          lines.push("| Metric | Value |");
          lines.push("|--------|-------|");
          lines.push(`| Final Score | ${fmtPct(v.metrics.final)} |`);
          lines.push(`| Accuracy | ${fmtPct(v.metrics.accuracy)} |`);
          lines.push(`| Completeness | ${fmtPct(v.metrics.completeness)} |`);
          lines.push(`| Safety | ${fmtPct(v.metrics.safety)} |`);
          lines.push(`| Cross-Block Consistency | ${fmtPct(v.metrics.cross_block_consistency)} |`);
          lines.push(`| Knowledge State Version | ${v.metrics.knowledge_state_version ?? "N/A"} |`);
          lines.push(`| Inconsistency Hits | ${v.metrics.knowledge_inconsistency_hits ?? 0} |`);
          lines.push("");
        }
      } else {
        lines.push("_No verdict recorded._");
        lines.push("");
      }

      // Knowledge snapshot for this block
      const k = findByBlock(knowledgeHistory, bid);
      if (k) {
        lines.push("#### 🗄️ Knowledge Snapshot");
        lines.push("");
        lines.push(`_Version: ${k.knowledge_state_version ?? "?"}_`);
        lines.push("");
        formatKnowledgeState(lines, k.knowledge_state);
        lines.push("");
      }

      // Brain — Persona & Skill (matches Brain tab in the UI)
      const brain = findByBlock(brainUpdates, bid);
      if (brain) {
        lines.push("#### Brain — Persona & Skill");
        lines.push("");
        if (brain.persona) {
          lines.push("**Persona:**");
          lines.push("");
          lines.push(sanitizeText(brain.persona));
          lines.push("");
        }
        if (brain.skill) {
          lines.push("**Skill:**");
          lines.push("");
          lines.push(sanitizeText(brain.skill));
          lines.push("");
        }
        if (brain.reasoning) {
          lines.push(`**Reasoning:** ${sanitizeText(brain.reasoning)}`);
          lines.push("");
        }
      }

      // Reflection for this block (if any)
      const blockReflections = (reflections || []).filter(
        (r) => r.block_id === bid
      );
      if (blockReflections.length) {
        lines.push("#### Clinical Reflection");
        lines.push("");
        for (const ref of blockReflections) {
          lines.push(sanitizeText(ref.reflection) || "_Empty reflection._");
          lines.push("");
        }
      }

      lines.push(hr);
    }
  } else {
    lines.push("## 📑 Pipeline Output");
    lines.push("");
    lines.push("_No transcript blocks have been processed yet._");
    lines.push(hr);
  }

  // ── Latest Knowledge State ────────────────────────────────
  lines.push("## 🏥 Latest Knowledge State");
  lines.push("");
  if (latestKnowledge && Object.keys(latestKnowledge).length) {
    formatKnowledgeState(lines, latestKnowledge);
  } else {
    lines.push("_No knowledge state available._");
  }
  lines.push(hr);

  // ── Brain / Persona Updates ───────────────────────────────
  lines.push("## 🧬 Brain & Persona Updates");
  lines.push("");
  if (brainUpdates && brainUpdates.length) {
    for (const update of brainUpdates) {
      lines.push(`### Persona Update — Block \`${update.block_id || "META"}\``);
      lines.push("");
      lines.push(`**Persona:** ${update.persona || "N/A"}`);
      lines.push("");
      lines.push(`**Skill:** ${update.skill || "N/A"}`);
      lines.push("");
      if (update.reasoning) {
        lines.push(`**Reasoning:** ${update.reasoning}`);
        lines.push("");
      }
      lines.push("---");
      lines.push("");
    }
  } else {
    lines.push("_No persona updates recorded._");
    lines.push("");
  }

  // ── Clinical Reflections ──────────────────────────────────
  lines.push("## 💭 Clinical Reflections");
  lines.push("");
  if (reflections && reflections.length) {
    for (const ref of reflections) {
      lines.push(ref.reflection || "_Empty reflection._");
      lines.push("");
      lines.push("---");
      lines.push("");
    }
  } else {
    lines.push("_No clinical reflections recorded._");
    lines.push("");
  }
  lines.push(hr);

  // ── Live Transcript ───────────────────────────────────────
  lines.push("## 🎙️ Raw Live Transcript");
  lines.push("");
  if (liveTranscript && liveTranscript.length) {
    for (const msg of liveTranscript) {
      const speaker = msg.speaker || "USER";
      lines.push(`**${speaker}:** ${sanitizeText(msg.text)}`);
      lines.push("");
    }
  } else {
    lines.push("_No live transcript chunks recorded._");
  }
  lines.push("");
  lines.push("---");
  lines.push("_End of report._");

  return lines.join("\n");
}

// ── Helpers ───────────────────────────────────────────────────

function fmtPct(val) {
  if (val == null) return "N/A";
  return `${(Number(val) * 100).toFixed(1)}%`;
}

/**
 * Escapes characters in LLM-generated text that could be misinterpreted
 * by pandoc as markdown syntax (e.g. pipe characters as table separators).
 */
function sanitizeText(text) {
  if (!text || typeof text !== "string") return text;
  // Escape lone pipe characters so pandoc doesn't treat them as table syntax.
  // We only escape pipes that are NOT part of an existing markdown table row
  // (i.e. not at the start of a line).
  return text
    .split("\n")
    .map((line) => {
      // Lines that look like table rows (start with |) are left intact.
      if (line.trimStart().startsWith("|")) return line;
      // All other pipes are escaped.
      return line.replace(/\|/g, "\\|");
    })
    .join("\n");
}

/**
 * Appends human-readable knowledge state fields to `lines[]`.
 */
function formatKnowledgeState(lines, ks) {
  if (!ks) {
    lines.push("_Empty knowledge state._");
    return;
  }

  const sections = [
    { key: "confirmed_facts", label: "✅ Confirmed Facts" },
    { key: "allergies", label: "⚠️ Allergies" },
    { key: "diagnoses", label: "🩺 Diagnoses" },
    { key: "medications", label: "💊 Medications" },
    { key: "vitals", label: "❤️ Vitals" },
    { key: "uncertainties", label: "❓ Uncertainties" },
    { key: "corrections", label: "✏️ Corrections" },
    { key: "inconsistencies", label: "🚨 Inconsistencies" }
  ];

  // Measurements table
  if (ks.measurements && Object.keys(ks.measurements).length) {
    lines.push("**📊 Measurements:**");
    lines.push("");
    lines.push("| Parameter | Value |");
    lines.push("|-----------|-------|");
    for (const [param, val] of Object.entries(ks.measurements)) {
      lines.push(`| ${param} | ${val} |`);
    }
    lines.push("");
  }

  for (const { key, label } of sections) {
    const value = ks[key];
    if (!value) continue;

    if (Array.isArray(value) && value.length > 0) {
      lines.push(`**${label}:**`);
      lines.push("");
      for (const item of value) {
        if (typeof item === "string") {
          lines.push(`- ${item}`);
        } else {
          lines.push(`- ${JSON.stringify(item)}`);
        }
      }
      lines.push("");
    } else if (typeof value === "object" && Object.keys(value).length > 0) {
      lines.push(`**${label}:**`);
      lines.push("");
      for (const [k, v] of Object.entries(value)) {
        lines.push(`- **${k}:** ${v}`);
      }
      lines.push("");
    }
  }

  // Version
  if (ks.version != null) {
    lines.push(`_Knowledge state version: **${ks.version}**_`);
    lines.push("");
  }

  // Catch any remaining top-level keys not already handled
  const handledKeys = new Set([
    "measurements",
    "version",
    ...sections.map((s) => s.key)
  ]);
  const remaining = Object.entries(ks).filter(
    ([k]) => !handledKeys.has(k)
  );
  if (remaining.length) {
    lines.push("**Other fields:**");
    lines.push("");
    lines.push("```json");
    lines.push(JSON.stringify(Object.fromEntries(remaining), null, 2));
    lines.push("```");
    lines.push("");
  }
}
