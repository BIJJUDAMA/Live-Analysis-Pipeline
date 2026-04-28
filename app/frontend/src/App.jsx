import { useCallback, useMemo, useState } from "react";
import MainWorkspace from "./components/layout/MainWorkspace";
import Sidebar from "./components/layout/Sidebar";
import Modal from "./components/common/Modal";
import BlockInspector from "./components/common/BlockInspector";
import PanelRouter from "./components/panels/PanelRouter";
import { useAudioCapture } from "./hooks/useAudioCapture";
import { useGeminiStream } from "./hooks/useGeminiStream";
import { useSessionTimer } from "./hooks/useSessionTimer";
import { groupChunksBySpeaker } from "./utils/collection";
import { generateSessionMarkdown } from "./utils/exportMarkdown";
import { downloadMarkdownFile } from "./utils/downloadFile";
import { downloadPdfFromMarkdown } from "./utils/exportPdf";

export default function App() {
  const [activeTab, setActiveTab] = useState("blocks");
  const [modal, setModal] = useState({ open: false, title: "", markdown: "" });
  const [inspectorBlockId, setInspectorBlockId] = useState(null);

  const stream = useGeminiStream();
  const { sessionStart, isRunning, startAudio, stopAudio } = useAudioCapture({
    onStopped: () => stream.setStatus("")
  });
  const elapsed = useSessionTimer(sessionStart);

  const groupedLiveTranscript = useMemo(
    () => groupChunksBySpeaker(stream.liveChunks, 120),
    [stream.liveChunks]
  );

  const openModal = (title, markdown) =>
    setModal({ open: true, title, markdown: String(markdown || "") });
  const closeModal = () => setModal({ open: false, title: "", markdown: "" });

  const handleExport = useCallback((format = "md") => {
    const md = generateSessionMarkdown({
      personaName: stream.personaName,
      skillDesc: stream.skillDesc,
      status: stream.status,
      elapsed,
      blocks: stream.blocks,
      analysis: stream.analysis,
      research: stream.research,
      debate: stream.debate,
      verdicts: stream.verdicts,
      latestKnowledge: stream.latestKnowledge,
      knowledgeHistory: stream.knowledgeHistory,
      brainUpdates: stream.brainUpdates,
      reflections: stream.reflections,
      liveTranscript: groupedLiveTranscript
    });
    const ts = new Date().toISOString().replace(/[:.]/g, "-").slice(0, 19);
    
    if (format === "pdf") {
      downloadPdfFromMarkdown(md, `session-report-${ts}.pdf`);
    } else {
      downloadMarkdownFile(md, `session-report-${ts}.md`);
    }
  }, [stream, elapsed, groupedLiveTranscript]);

  return (
    <div className="app">
      <Modal
        open={modal.open}
        title={modal.title}
        markdown={modal.markdown}
        onClose={closeModal}
      />

      {inspectorBlockId && (
        <BlockInspector
          blockId={inspectorBlockId}
          onClose={() => setInspectorBlockId(null)}
          transcriptBlocks={stream.blocks}
          analysisHistory={stream.analysis}
          researchHistory={stream.research}
          skepticHistory={stream.debate}
          verdictHistory={stream.verdicts}
          knowledgeHistory={stream.knowledgeHistory}
          brainHistory={stream.reflections}
          eventLogs={stream.eventLog}
        />
      )}

      <Sidebar
        personaName={stream.personaName}
        skillDesc={stream.skillDesc}
        activeTab={activeTab}
        onTabChange={setActiveTab}
      >
        <PanelRouter
          activeTab={activeTab}
          blocks={stream.blocks}
          analysis={stream.analysis}
          research={stream.research}
          debate={stream.debate}
          verdicts={stream.verdicts}
          latestKnowledge={stream.latestKnowledge}
          knowledgeHistory={stream.knowledgeHistory}
          brainUpdates={stream.brainUpdates}
          reflections={stream.reflections}
          eventLog={stream.eventLog}
          onOpenModal={openModal}
          onInspectBlock={setInspectorBlockId}
        />
      </Sidebar>

      <MainWorkspace
        status={stream.status}
        elapsed={elapsed}
        transcript={groupedLiveTranscript}
        isRunning={isRunning}
        onStart={startAudio}
        onStop={stopAudio}
        onExport={handleExport}
      />
    </div>
  );
}
