export default function WorkspaceLoading() {
  return <main className="urban-overview space-y-4" aria-busy="true" aria-label="Loading workspace">
    <div className="urban-skeleton min-h-64"><span /><span /></div>
    <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
      {[1, 2, 3, 4].map((id) => <div className="urban-skeleton" key={id}><span /><span /></div>)}
    </div>
  </main>;
}
