import { FileText, Search, Shield, Scale, Database, Brain, Activity, MessageSquare } from 'lucide-react';
import Card from './Card';
import { markdownHtml } from "../../utils/markdown";

export default function BlockInspector({ 
  blockId, 
  onClose,
  transcriptBlocks = [],
  analysisHistory = [],
  researchHistory = [],
  skepticHistory = [],
  verdictHistory = [],
  knowledgeHistory = [],
  brainHistory = [],
  eventLogs = []
}) {
  if (!blockId) return null;

  const transcript = transcriptBlocks.find(b => b.block_id === blockId);
  const analysis = analysisHistory.find(b => b.block_id === blockId);
  const research = researchHistory.find(b => b.block_id === blockId);
  const skeptic = skepticHistory.find(b => b.block_id === blockId);
  const verdict = verdictHistory.find(b => b.block_id === blockId);
  const knowledge = knowledgeHistory.find(b => b.block_id === blockId);
  const brain = brainHistory.find(b => b.block_id === blockId);
  const relatedEvents = eventLogs.filter(e => e.block_id === blockId);

  const sections = [
    { title: 'Transcript', icon: <MessageSquare size={14} />, content: transcript?.content, color: '#3b82f6' },
    { title: 'Semantic Analysis', icon: <FileText size={14} />, content: analysis?.analysis, color: '#8b5cf6' },
    { title: 'Clinical Research', icon: <Search size={14} />, content: research?.research, color: '#06b6d4' },
    { title: 'Skeptic Debate', icon: <Shield size={14} />, content: skeptic?.skepticism, color: '#f59e0b' },
    { title: 'Final Verdict', icon: <Scale size={14} />, content: verdict?.verdict, color: '#10b981' },
    { title: 'Knowledge State', icon: <Database size={14} />, content: knowledge ? JSON.stringify(knowledge.knowledge_state, null, 2) : null, color: '#f43f5e', isCode: true },
    { title: 'Brain Activity', icon: <Brain size={14} />, content: brain?.memory_reflection, color: '#ec4899' },
  ];

  return (
    <div className="inspectorOverlay">
      <div className="inspectorContainer">
        <div className="inspectorHeader">
          <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
            <Activity size={20} color="#3b82f6" />
            <h2 style={{ margin: 0, fontSize: '18px', letterSpacing: '0.05em' }}>BLOCK INSPECTOR: {blockId}</h2>
          </div>
          <button className="closeButton" onClick={onClose}>&times;</button>
        </div>

        <div className="inspectorBody">
          <div className="inspectorGrid">
            {sections.map((section, idx) => (
              <div key={idx} className="inspectorSection" style={{ borderLeft: `3px solid ${section.color}` }}>
                <div className="sectionHeader" style={{ color: section.color }}>
                  {section.icon}
                  <span>{section.title.toUpperCase()}</span>
                </div>
                <div className="sectionContent">
                  {section.content ? (
                    section.isCode ? (
                      <pre className="codeBlock">{section.content}</pre>
                    ) : (
                      <div className="textContent markdown" dangerouslySetInnerHTML={markdownHtml(section.content)} />
                    )
                  ) : (
                    <div className="emptyContent">No data recorded for this block yet.</div>
                  )}
                </div>
              </div>
            ))}
          </div>

          <div className="eventsTimeline">
             <div className="sectionHeader" style={{ color: '#888', marginBottom: '10px' }}>
                <Activity size={14} />
                <span>SYSTEM EVENTS TIMELINE</span>
             </div>
             {relatedEvents.length > 0 ? (
               relatedEvents.map((evt, i) => (
                 <div key={i} className="eventRow">
                    <span className="eventTime">{new Date(evt.ts * 1000).toLocaleTimeString()}</span>
                    <span className="eventType" style={{ color: evt.type.includes('error') ? '#ef4444' : '#888' }}>
                      {evt.type.toUpperCase()}
                    </span>
                    <span className="eventMsg">{evt.message || evt.agent_name || 'Processed'}</span>
                 </div>
               ))
             ) : (
               <div className="emptyContent">No events logged for this block.</div>
             )}
          </div>
        </div>
      </div>
      
      <style>{`
        .inspectorOverlay {
          position: fixed;
          top: 0;
          left: 0;
          right: 0;
          bottom: 0;
          background: rgba(0,0,0,0.85);
          backdrop-filter: blur(10px);
          z-index: 10000;
          display: flex;
          align-items: center;
          justify-content: center;
          padding: 40px;
        }
        .inspectorContainer {
          width: 100%;
          max-width: 1200px;
          height: 100%;
          background: #0a0a0a;
          border: 1px solid #333;
          border-radius: 12px;
          display: flex;
          flex-direction: column;
          overflow: hidden;
          box-shadow: 0 20px 50px rgba(0,0,0,0.5);
        }
        .inspectorHeader {
          padding: 20px;
          border-bottom: 1px solid #222;
          display: flex;
          justify-content: space-between;
          align-items: center;
          background: rgba(255,255,255,0.02);
        }
        .closeButton {
          background: none;
          border: none;
          color: #666;
          font-size: 32px;
          cursor: pointer;
          transition: color 0.2s;
        }
        .closeButton:hover { color: #fff; }
        .inspectorBody {
          flex: 1;
          overflow-y: auto;
          padding: 20px;
        }
        .inspectorGrid {
          display: grid;
          grid-template-columns: repeat(auto-fit, minmax(400px, 1fr));
          gap: 20px;
          margin-bottom: 30px;
        }
        .inspectorSection {
          background: #111;
          border-radius: 8px;
          padding: 15px;
          display: flex;
          flex-direction: column;
        }
        .sectionHeader {
          display: flex;
          align-items: center;
          gap: 8px;
          font-size: 11px;
          font-weight: bold;
          letter-spacing: 0.1em;
          margin-bottom: 12px;
        }
        .sectionContent {
          font-size: 13px;
          line-height: 1.6;
          color: #ccc;
          max-height: 300px;
          overflow-y: auto;
        }
        .codeBlock {
          margin: 0;
          font-family: 'JetBrains Mono', monospace;
          font-size: 11px;
          color: #888;
          background: #050505;
          padding: 10px;
          border-radius: 4px;
        }
        .textContent {
          white-space: pre-wrap;
        }
        .emptyContent {
          color: #444;
          font-style: italic;
          font-size: 12px;
        }
        .eventsTimeline {
          background: #111;
          border-radius: 8px;
          padding: 20px;
          border-top: 2px solid #333;
        }
        .eventRow {
          display: flex;
          gap: 15px;
          font-size: 11px;
          padding: 8px 0;
          border-bottom: 1px solid #222;
        }
        .eventTime { color: #555; width: 80px; }
        .eventType { font-weight: bold; width: 120px; }
        .eventMsg { color: #aaa; flex: 1; }
      `}</style>
    </div>
  );
}
