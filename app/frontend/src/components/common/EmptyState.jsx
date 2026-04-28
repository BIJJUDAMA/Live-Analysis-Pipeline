export default function EmptyState({ children, large = false }) {
  return <div className={large ? "emptyLarge" : "empty"}>{children}</div>;
}
