import Card from "../common/Card";
import EmptyState from "../common/EmptyState";
import { toLocalTime } from "../../utils/format";

export default function EventsPanel({ eventLog, onOpenModal }) {
  if (!eventLog.length) return <EmptyState>No raw events yet.</EmptyState>;

  return eventLog.map((item, idx) => (
    <Card
      key={`${item.eventType}-${idx}`}
      className="accentEvents"
      title={`${item.eventType.toUpperCase()} EVENT`}
      subtitle={toLocalTime(item.ts)}
      markdown={`\`\`\`json\n${JSON.stringify(item.payload, null, 2)}\n\`\`\``}
      onClick={() =>
        onOpenModal(
          `${item.eventType} event`,
          `\`\`\`json\n${JSON.stringify(item.payload, null, 2)}\n\`\`\``
        )
      }
    />
  ));
}
