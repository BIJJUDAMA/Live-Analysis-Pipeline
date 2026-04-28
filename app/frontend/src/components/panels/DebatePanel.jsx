import Card from "../common/Card";
import EmptyState from "../common/EmptyState";

export default function DebatePanel({ debate, onOpenModal }) {
  if (!debate.length) return <EmptyState>No skeptical events yet.</EmptyState>;

  return debate.map((item) => (
    <Card
      key={item.block_id}
      className="accentDebate"
      title={`SKEPTIC ${item.block_id}`}
      markdown={item.skepticism}
      onClick={() => onOpenModal(`Debate ${item.block_id}`, item.skepticism)}
    />
  ));
}
