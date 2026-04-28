import { markdownHtml } from "../../utils/markdown";

export default function Modal({ open, title, markdown, onClose }) {
  if (!open) return null;

  return (
    <div className="modalOverlay" onClick={onClose}>
      <div className="modal" onClick={(e) => e.stopPropagation()}>
        <div className="modalHeader">
          <h2>{title}</h2>
          <button onClick={onClose}>Close</button>
        </div>
        <div className="modalBody" dangerouslySetInnerHTML={markdownHtml(markdown)} />
      </div>
    </div>
  );
}
