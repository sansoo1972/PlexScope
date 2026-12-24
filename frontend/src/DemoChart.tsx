import {
  Area,
  AreaChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';

const history = [
  2, 1, 1, 0, 1, 2, 3, 2, 4, 6, 5, 4, 3, 5, 8, 7, 6, 9, 8, 6, 5, 4, 3, 2,
].map((streams, hour) => ({
  hour: `${hour.toString().padStart(2, '0')}:00`,
  streams,
}));

export default function DemoChart() {
  return (
    <>
      <div className="chart-legend">
        <span /> Concurrent streams <strong>Demo data</strong>
      </div>
      <div className="chart">
        <ResponsiveContainer width="100%" height="100%">
          <AreaChart
            data={history}
            margin={{ top: 12, right: 12, left: -28, bottom: 0 }}
          >
            <defs>
              <linearGradient id="amber" x1="0" y1="0" x2="0" y2="1">
                <stop offset="0%" stopColor="#e9ad56" stopOpacity={0.3} />
                <stop offset="100%" stopColor="#e9ad56" stopOpacity={0} />
              </linearGradient>
            </defs>
            <CartesianGrid
              vertical={false}
              stroke="var(--line)"
              strokeDasharray="3 5"
            />
            <XAxis
              dataKey="hour"
              interval={5}
              tickLine={false}
              axisLine={false}
              tick={{ fill: 'var(--muted)', fontSize: 11 }}
            />
            <YAxis
              allowDecimals={false}
              tickLine={false}
              axisLine={false}
              tick={{ fill: 'var(--muted)', fontSize: 11 }}
            />
            <Tooltip
              contentStyle={{
                background: 'var(--surface)',
                border: '1px solid var(--line)',
                borderRadius: 8,
                color: 'var(--text)',
              }}
            />
            <Area
              isAnimationActive={false}
              type="monotone"
              dataKey="streams"
              stroke="#e9ad56"
              strokeWidth={2.5}
              fill="url(#amber)"
            />
          </AreaChart>
        </ResponsiveContainer>
      </div>
      <div className="chart-footer">
        <span>
          PEAK CONCURRENCY <strong>9 streams</strong>
        </span>
        <span>
          BUSIEST HOUR <strong>17:00</strong>
        </span>
        <span className="demo-caption">Fictional example</span>
      </div>
    </>
  );
}
