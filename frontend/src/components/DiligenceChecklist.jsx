export default function DiligenceChecklist({ items }) {
  if (items.length === 0) {
    return <p className="empty-note">No diligence pointers generated.</p>;
  }

  return (
    <ol className="checklist">
      {items.map((item, i) => (
        <li key={i}>{item}</li>
      ))}
    </ol>
  );
}
