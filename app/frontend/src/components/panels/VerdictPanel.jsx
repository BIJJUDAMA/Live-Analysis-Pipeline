import { Activity, ShieldAlert } from "lucide-react";
import {
  LineChart,
  Line,
  XAxis,
  YAxis,
  Tooltip,
  CartesianGrid,
  ResponsiveContainer
} from "recharts";
import Card from "../common/Card";
import EmptyState from "../common/EmptyState";
import MetricBar from "../common/MetricBar";

function buildTrend(verdicts) {
  return [...verdicts].reverse().map((item, index) => ({
    idx: index + 1,
    final: Number(item.metrics?.final || 0),
    safety: Number(item.metrics?.safety || 0),
    xblock: Number(item.metrics?.cross_block_consistency || 0)
  }));
}

export default function VerdictPanel({ verdicts, onOpenModal }) {
  if (!verdicts.length) return <EmptyState>No verdicts yet.</EmptyState>;

  const trend = buildTrend(verdicts);

  return (
    <>
      <Card
        className="accentVerdict"
        title="VERDICT TREND"
        subtitle="Final, Safety, and Cross-Block Consistency over recent blocks"
      >
        <div className="chartWrap">
          <Activity size={14} />
          <div className="chartLabel">Metric trajectory</div>
        </div>
        <div className="lineChartContainer">
          <ResponsiveContainer width="100%" height={170}>
            <LineChart data={trend} margin={{ top: 10, right: 8, left: -18, bottom: 0 }}>
              <CartesianGrid strokeDasharray="3 3" stroke="#2a303a" />
              <XAxis dataKey="idx" tick={{ fill: "#93a0b2", fontSize: 10 }} />
              <YAxis domain={[0, 1]} tick={{ fill: "#93a0b2", fontSize: 10 }} />
              <Tooltip
                formatter={(value) => (Number(value || 0) * 100).toFixed(0)}
                contentStyle={{ background: "#0f1319", border: "1px solid #2a303a" }}
                labelStyle={{ color: "#e2e8f0" }}
              />
              <Line type="monotone" dataKey="final" stroke="#f4b400" strokeWidth={2} dot={false} />
              <Line type="monotone" dataKey="safety" stroke="#34d399" strokeWidth={1.5} dot={false} />
              <Line type="monotone" dataKey="xblock" stroke="#60a5fa" strokeWidth={1.5} dot={false} />
            </LineChart>
          </ResponsiveContainer>
        </div>
      </Card>

      {verdicts.map((item) => (
        <Card
          key={item.block_id}
          className="accentVerdict"
          title={`VERDICT ${item.block_id}`}
          markdown={item.verdict}
          onClick={() => onOpenModal(`Verdict ${item.block_id}`, item.verdict)}
        >
          <div className="metricsContainer">
            <MetricBar label="FINAL" value={item.metrics?.final} />
            <MetricBar label="ACCURACY" value={item.metrics?.accuracy} />
            <MetricBar label="COMPLETE" value={item.metrics?.completeness} />
            <MetricBar label="SAFETY" value={item.metrics?.safety} />
            <MetricBar label="X-BLOCK" value={item.metrics?.cross_block_consistency} />
          </div>
          <div className="metaLine">
            <ShieldAlert size={12} style={{ verticalAlign: "text-top", marginRight: "4px" }} />
            K-State v{item.metrics?.knowledge_state_version || 0} | Inconsistency Hits:{" "}
            {item.metrics?.knowledge_inconsistency_hits || 0}
          </div>
        </Card>
      ))}
    </>
  );
}
