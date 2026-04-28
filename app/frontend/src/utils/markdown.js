import { marked } from "marked";

export function markdownHtml(text) {
  return { __html: marked.parse(String(text || "")) };
}
