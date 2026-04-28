import React, { useMemo } from 'react';
import ForceGraph3D from 'react-force-graph-3d';

export default function KnowledgeGraph({ data }) {
  const graphData = useMemo(() => {
    if (!data || !data.entities) return { nodes: [], links: [] };

    const nodes = data.entities.map(e => ({
      id: e.id,
      name: e.label,
      type: e.type,
      color: e.type === 'confirmed' ? '#22c55e' : (e.type === 'contradicted' ? '#ef4444' : '#f59e0b')
    }));

    const links = (data.relationships || []).map(r => ({
      source: r.source,
      target: r.target,
      label: r.type
    }));

    return { nodes, links };
  }, [data]);

  return (
    <div style={{ width: '100%', height: '400px', background: '#0a0a0a', borderRadius: '8px', overflow: 'hidden', border: '1px solid #333' }}>
      <ForceGraph3D
        graphData={graphData}
        nodeLabel="name"
        nodeColor={node => node.color}
        linkColor={() => '#444'}
        linkDirectionalArrowLength={3.5}
        linkDirectionalArrowRelPos={1}
        linkCurvature={0.25}
        backgroundColor="#0a0a0a"
        showNavInfo={false}
      />
    </div>
  );
}
