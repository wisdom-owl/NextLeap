/** Shows what may rule the user out. They can still apply. */
export function Dealbreakers({ reasons }: { reasons: string[] }) {
  if (reasons.length === 0) return null;
  return (
    <div className="notice warning">
      <h4>May rule you out</h4>
      <ul>
        {reasons.map((reason) => (
          <li key={reason}>{reason}</li>
        ))}
      </ul>
    </div>
  );
}
