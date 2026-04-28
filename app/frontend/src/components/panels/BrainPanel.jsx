import Card from "../common/Card";
import EmptyState from "../common/EmptyState";

export default function BrainPanel({ brainUpdates, reflections, onOpenModal }) {
  const noPersona = !brainUpdates.length;
  const noReflections = !reflections.length;

  return (
    <>
      {noPersona ? (
        <EmptyState>No persona updates yet.</EmptyState>
      ) : (
        brainUpdates.map((item, idx) => (
          <Card
            key={`${item.block_id || "meta"}-${idx}`}
            className="accentBrain"
            title={`PERSONA ${item.block_id || "META"}`}
            subtitle={item.reasoning || ""}
            markdown={`### Persona\n${item.persona || ""}\n\n### Skill\n${item.skill || ""}`}
            onClick={() =>
              onOpenModal(
                `Persona ${item.block_id || "META"}`,
                `### Persona\n${item.persona || ""}\n\n### Skill\n${item.skill || ""}\n\n### Reasoning\n${item.reasoning || ""}`
              )
            }
          />
        ))
      )}

      {noReflections
        ? null
        : reflections.map((item, idx) => (
            <Card
              key={`reflection-${idx}`}
              className="accentReflection"
              title="CLINICAL REFLECTION"
              markdown={item.reflection}
              onClick={() => onOpenModal("Clinical Reflection", item.reflection)}
            />
          ))}
    </>
  );
}
