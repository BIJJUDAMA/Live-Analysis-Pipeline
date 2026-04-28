import { Database, Activity, GitBranch } from "lucide-react";
import Card from "../common/Card";
import EmptyState from "../common/EmptyState";
import KnowledgeGraph from "../common/KnowledgeGraph";

export default function KnowledgePanel({ latestKnowledge, knowledgeHistory, onOpenModal }) {
  const currentKnowledge = latestKnowledge || {};
  
  return (
    <>
      <div style={{ marginBottom: '20px' }}>
        <div style={{ fontSize: '10px', color: '#888', marginBottom: '8px', letterSpacing: '0.1em', fontWeight: 'bold' }}>
          3D CLINICAL KNOWLEDGE GRAPH
        </div>
        <KnowledgeGraph data={currentKnowledge} />
      </div>

      <Card
        className="accentKnowledge"
        title="LATEST VITALS & STATE"
        subtitle="Current physiological snapshot"
      >
        <div style={{ display: 'flex', flexWrap: 'wrap', gap: '10px', marginBottom: '15px' }}>
           {Object.entries(currentKnowledge.measurements || {}).length > 0 ? (
             Object.entries(currentKnowledge.measurements).map(([key, val]) => (
               <div key={key} className="vitalItem" style={{ minWidth: '80px' }}>
                  <span className="vitalLabel">{key.toUpperCase()}</span>
                  <span className="vitalValue">{val}</span>
               </div>
             ))
           ) : (
             <div style={{ fontSize: '11px', color: '#666', fontStyle: 'italic' }}>No active measurements.</div>
           )}
        </div>

        {(currentKnowledge.inconsistencies || []).length > 0 && (
          <div style={{ background: 'rgba(239, 68, 68, 0.1)', borderLeft: '3px solid #ef4444', padding: '10px', borderRadius: '4px' }}>
            <div style={{ color: '#ef4444', fontSize: '11px', fontWeight: 'bold', marginBottom: '4px' }}>DETECTED INCONSISTENCIES</div>
            <ul style={{ margin: 0, paddingLeft: '20px', color: '#ef4444', fontSize: '11px' }}>
              {currentKnowledge.inconsistencies.map((inc, i) => <li key={i}>{inc}</li>)}
            </ul>
          </div>
        )}
      </Card>

      {knowledgeHistory.length ? (
        knowledgeHistory.map((item) => (
          <Card
            key={item.block_id}
            className="accentKnowledge"
            title={`SNAPSHOT: ${item.block_id}`}
            subtitle={`Version ${item.knowledge_state_version || 0}`}
            onClick={() =>
              onOpenModal(
                `Knowledge Snapshot ${item.block_id}`,
                `### State Detail\n\`\`\`json\n${JSON.stringify(item.knowledge_state || {}, null, 2)}\n\`\`\``
              )
            }
          />
        ))
      ) : (
        <EmptyState>No historical snapshots.</EmptyState>
      )}
    </>
  );
}
