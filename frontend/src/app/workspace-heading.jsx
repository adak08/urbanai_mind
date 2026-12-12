export default function WorkspaceHeading({ title, description, icon: Icon, children }) {
  return <header className="urban-workspace-heading">
    <div className="urban-workspace-heading-copy">
      {Icon && <span className="urban-workspace-icon"><Icon size={22} strokeWidth={1.7} /></span>}
      <div><h1>{title}</h1>{description && <p>{description}</p>}</div>
    </div>
    {children}
  </header>;
}
