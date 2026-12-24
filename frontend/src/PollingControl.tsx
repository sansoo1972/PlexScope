export default function PollingControl({
  interval,
  save,
  disabled,
}: {
  interval: number;
  save: (value: number) => Promise<void>;
  disabled: boolean;
}) {
  return (
    <label
      className="polling-control"
      title="App-wide polling, aligned to clock boundaries and saved across restarts."
    >
      Polling{' '}
      <select
        aria-label="Polling interval"
        value={interval}
        disabled={disabled}
        onChange={(event) => void save(Number(event.target.value))}
      >
        <option value={5}>Every 5 seconds</option>
        <option value={10}>Every 10 seconds</option>
        <option value={15}>Every 15 seconds</option>
        <option value={30}>Every 30 seconds</option>
        <option value={60}>Every minute (:00)</option>
        <option value={300}>Every 5 minutes</option>
      </select>
    </label>
  );
}
