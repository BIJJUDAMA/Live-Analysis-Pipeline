import { Download } from "lucide-react";
import EmptyState from "../common/EmptyState";

export default function MainWorkspace({
  status,
  elapsed,
  transcript,
  isRunning,
  onStart,
  onStop,
  onExport
}) {
  return (
    <main className="main">
      <header className="header">
        <div className="statusWrap">
          <div className={status === "connected" ? "dot connected" : "dot"} />
          <div>{status || "disconnected"}</div>
        </div>
        <div className="headerRight">
          <div className="timer">{elapsed}</div>
          <div className="exportGroup">
            <button className="exportBtn" onClick={onExport} title="Export session report as Markdown">
              <Download size={14} />
              <span>Markdown</span>
            </button>
            <button className="exportBtn pdfBtn" onClick={() => onExport("pdf")} title="Export session report as PDF">
              <Download size={14} />
              <span>PDF</span>
            </button>
          </div>
        </div>
      </header>

      <section className="feed">
        {transcript.length ? (
          transcript.map((msg, idx) => (
            <div key={`${msg.ts || idx}-${idx}`} className={`message ${msg.speaker === "GEMINI" ? "assistant" : "user"}`}>
              <div className="messageHead">{msg.speaker || "USER"}</div>
              <div className="bubble">{msg.text}</div>
            </div>
          ))
        ) : (
          <EmptyState large>
            Start recording to begin streaming transcription and internal state updates.
          </EmptyState>
        )}
      </section>

      <footer className="controls">
        {!isRunning ? (
          <button className="primaryBtn" onClick={onStart}>Begin Session</button>
        ) : (
          <button className="dangerBtn" onClick={onStop}>End Session</button>
        )}
      </footer>
    </main>
  );
}
