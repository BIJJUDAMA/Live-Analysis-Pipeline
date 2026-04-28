import { markdownHtml } from "../../utils/markdown";

export default function Card({ title, subtitle, markdown, onClick, className = "", children }) {
  return (
    <article className={`card ${className}`} onClick={onClick}>
      <div className="tag">{title}</div>
      {subtitle ? <div className="subtitle">{subtitle}</div> : null}
      {markdown ? <div className="markdown" dangerouslySetInnerHTML={markdownHtml(markdown)} /> : null}
      {children}
    </article>
  );
}
