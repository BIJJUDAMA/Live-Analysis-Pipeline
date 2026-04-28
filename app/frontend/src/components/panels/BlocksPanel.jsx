import Card from "../common/Card";
import EmptyState from "../common/EmptyState";
import { toTime } from "../../utils/format";

export default function BlocksPanel({ blocks, onOpenModal, onInspectBlock }) {
  if (!blocks.length) return <EmptyState>No transcript blocks yet.</EmptyState>;

  return blocks.map((item) => (
    <Card
      key={item.block_id}
      className="accentBlock"
      title={`BLOCK ${item.block_id}`}
      subtitle={`${toTime(item.start_ts)} - ${toTime(item.end_ts)}`}
      markdown={item.content}
      onClick={() => onInspectBlock(item.block_id)}
    />
  ));
}
