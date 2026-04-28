import Card from "../common/Card";
import EmptyState from "../common/EmptyState";

export default function AnalysisPanel({ analysis, onOpenModal }) {
  if (!analysis.length) return <EmptyState>No analysis yet.</EmptyState>;

  return analysis.map((item) => (
    <Card
      key={item.block_id}
      className="accentAnalysis"
      title={`ANALYSIS ${item.block_id}`}
      markdown={item.analysis}
      onClick={() => onOpenModal(`Analysis ${item.block_id}`, item.analysis)}
    />
  ));
}
