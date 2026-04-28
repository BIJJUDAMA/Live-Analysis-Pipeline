export default function MetricBar({ label, value }) {
  const pct = Math.max(0, Math.min(100, Math.round(Number(value || 0) * 100)));
  return (
    <div className="metricRow">
      <div className="metricLabel">{label}</div>
      <div className="metricBarBg">
        <div className="metricBarFill" style={{ width: `${pct}%` }} />
      </div>
      <div className="metricValue">{pct}</div>
    </div>
  );
}
