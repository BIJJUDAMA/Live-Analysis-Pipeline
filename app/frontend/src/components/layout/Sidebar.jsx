import { TABS } from "../../constants/tabs";

export default function Sidebar({ personaName, skillDesc, activeTab, onTabChange, children }) {
  return (
    <aside className="sidebar">
      <div className="persona">
        <div className="personaName">{personaName}</div>
        <div className="skill">{skillDesc || "Skill instructions update per block."}</div>
      </div>

      <div className="tabs">
        {TABS.map((tab) => (
          <button
            key={tab.key}
            className={activeTab === tab.key ? "tab active" : "tab"}
            onClick={() => onTabChange(tab.key)}
          >
            {tab.label}
          </button>
        ))}
      </div>

      <div className="panel">{children}</div>
    </aside>
  );
}
