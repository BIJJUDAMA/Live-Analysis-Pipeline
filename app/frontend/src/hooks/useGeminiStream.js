import { useEffect, useState } from "react";
import { dedupeByKey } from "../utils/collection";

export function useGeminiStream() {
  const [status, setStatus] = useState("");
  const [liveChunks, setLiveChunks] = useState([]);
  const [blocks, setBlocks] = useState([]);
  const [analysis, setAnalysis] = useState([]);
  const [research, setResearch] = useState([]);
  const [debate, setDebate] = useState([]);
  const [verdicts, setVerdicts] = useState([]);
  const [knowledgeHistory, setKnowledgeHistory] = useState([]);
  const [latestKnowledge, setLatestKnowledge] = useState(null);
  const [brainUpdates, setBrainUpdates] = useState([]);
  const [reflections, setReflections] = useState([]);
  const [eventLog, setEventLog] = useState([]);
  const [personaName, setPersonaName] = useState("Waiting For Persona...");
  const [skillDesc, setSkillDesc] = useState("");

  useEffect(() => {
    const sse = new EventSource("/v1/gemini/stream");

    const pushLog = (eventType, payload) => {
      setEventLog((prev) => [{ eventType, payload, ts: Date.now() }, ...prev].slice(0, 300));
    };

    const parse = (raw, eventType) => {
      try {
        const data = JSON.parse(raw);
        pushLog(eventType, data);
        return data;
      } catch {
        pushLog(eventType, raw);
        return null;
      }
    };

    sse.addEventListener("chunk", (e) => {
      const data = parse(e.data, "chunk");
      if (!data) return;
      setLiveChunks((prev) => [...prev.slice(-299), data]);
    });

    sse.addEventListener("block", (e) => {
      const data = parse(e.data, "block");
      if (!data) return;
      setBlocks((prev) => dedupeByKey([data, ...prev], "block_id"));
    });

    sse.addEventListener("analysis", (e) => {
      const data = parse(e.data, "analysis");
      if (!data) return;
      setAnalysis((prev) => dedupeByKey([data, ...prev], "block_id"));
    });

    sse.addEventListener("research", (e) => {
      const data = parse(e.data, "research");
      if (!data) return;
      setResearch((prev) => dedupeByKey([data, ...prev], "block_id"));
    });

    sse.addEventListener("skeptic", (e) => {
      const data = parse(e.data, "skeptic");
      if (!data) return;
      setDebate((prev) => dedupeByKey([data, ...prev], "block_id"));
    });

    sse.addEventListener("verdict", (e) => {
      const data = parse(e.data, "verdict");
      if (!data) return;
      setVerdicts((prev) => dedupeByKey([data, ...prev], "block_id"));
    });

    sse.addEventListener("knowledge", (e) => {
      const data = parse(e.data, "knowledge");
      if (!data) return;
      setLatestKnowledge(data.knowledge_state || null);
      setKnowledgeHistory((prev) => dedupeByKey([data, ...prev], "block_id"));
    });

    sse.addEventListener("prompt_update", (e) => {
      const data = parse(e.data, "prompt_update");
      if (!data) return;
      if (data.type === "reflection_event") {
        setReflections((prev) => [data, ...prev].slice(0, 100));
      } else {
        setBrainUpdates((prev) => [data, ...prev].slice(0, 100));
        if (data.persona) setPersonaName(String(data.persona).split("\n")[0].replace(/^#+\s*/, ""));
        if (data.skill) setSkillDesc(String(data.skill).split("\n")[0].replace(/^#+\s*/, ""));
      }
    });

    sse.addEventListener("status", (e) => {
      const data = parse(e.data, "status");
      if (!data) return;
      setStatus(data.status || "");
    });

    sse.onerror = () => setStatus("reconnecting...");
    sse.onopen = () => setStatus("connected");

    return () => sse.close();
  }, []);

  return {
    status,
    setStatus,
    liveChunks,
    blocks,
    analysis,
    research,
    debate,
    verdicts,
    knowledgeHistory,
    latestKnowledge,
    brainUpdates,
    reflections,
    eventLog,
    personaName,
    skillDesc
  };
}
