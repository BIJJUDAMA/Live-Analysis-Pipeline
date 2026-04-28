import AnalysisPanel from "./AnalysisPanel";
import BlocksPanel from "./BlocksPanel";
import BrainPanel from "./BrainPanel";
import DebatePanel from "./DebatePanel";
import EventsPanel from "./EventsPanel";
import KnowledgePanel from "./KnowledgePanel";
import ResearchPanel from "./ResearchPanel";
import VerdictPanel from "./VerdictPanel";

export default function PanelRouter({
  activeTab,
  blocks,
  analysis,
  research,
  debate,
  verdicts,
  latestKnowledge,
  knowledgeHistory,
  brainUpdates,
  reflections,
  eventLog,
  onOpenModal,
  onInspectBlock
}) {
  switch (activeTab) {
    case "blocks":
      return <BlocksPanel blocks={blocks} onOpenModal={onOpenModal} onInspectBlock={onInspectBlock} />;
    case "analysis":
      return <AnalysisPanel analysis={analysis} onOpenModal={onOpenModal} />;
    case "research":
      return <ResearchPanel research={research} onOpenModal={onOpenModal} />;
    case "debate":
      return <DebatePanel debate={debate} onOpenModal={onOpenModal} />;
    case "verdict":
      return <VerdictPanel verdicts={verdicts} onOpenModal={onOpenModal} />;
    case "knowledge":
      return (
        <KnowledgePanel
          latestKnowledge={latestKnowledge}
          knowledgeHistory={knowledgeHistory}
          onOpenModal={onOpenModal}
        />
      );
    case "brain":
      return (
        <BrainPanel
          brainUpdates={brainUpdates}
          reflections={reflections}
          onOpenModal={onOpenModal}
        />
      );
    case "events":
    default:
      return <EventsPanel eventLog={eventLog} onOpenModal={onOpenModal} />;
  }
}
