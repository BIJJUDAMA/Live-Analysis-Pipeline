import Card from "../common/Card";
import EmptyState from "../common/EmptyState";

export default function ResearchPanel({ research, onOpenModal }) {
  if (!research.length) return <EmptyState>No research yet.</EmptyState>;

  return research.map((item) => (
    <Card
      key={item.block_id}
      className="accentResearch"
      title={`RESEARCH ${item.block_id}`}
      markdown={item.research}
      onClick={() => onOpenModal(`Research ${item.block_id}`, item.research)}
    />
  ));
}
